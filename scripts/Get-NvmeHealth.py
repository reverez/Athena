"""Read-only NVMe SMART / Health Information log (log page 0x02) through IOCTL_STORAGE_QUERY_PROPERTY.

Opens \\\\.\\PhysicalDriveN with zero access rights (query only), so no admin rights are needed on
drivers that permit it. Prints JSON. Never writes to the device. If the query is refused, prints the
Windows error and exits 2 instead of guessing values.
"""
import argparse
import ctypes
import datetime
import json
import struct
import sys
from ctypes import wintypes

IOCTL_STORAGE_QUERY_PROPERTY = 0x2D1400
StorageDeviceProtocolSpecificProperty = 50
PropertyStandardQuery = 0
ProtocolTypeNvme = 3
NVMeDataTypeLogPage = 2
LOG_PAGE_SMART = 0x02
LOG_BYTES = 512

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = ctypes.c_void_p
k32.DeviceIoControl.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]


NVMeDataTypeIdentify = 1
IDENTIFY_CONTROLLER = 1
IDENTIFY_BYTES = 4096


def read_smart(drive):
    return _query(drive, NVMeDataTypeLogPage, LOG_PAGE_SMART, 0xFFFFFFFF, LOG_BYTES)


def _query(drive, data_type, request, sub, length):
    h = k32.CreateFileW(f"\\\\.\\PhysicalDrive{drive}", 0, 3, None, 3, 0, None)
    if h in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFile failed")
    try:
        # STORAGE_PROPERTY_QUERY header (PropertyId, QueryType) + STORAGE_PROTOCOL_SPECIFIC_DATA (40 bytes)
        proto = struct.pack("<IIIIIIIIII", ProtocolTypeNvme, data_type, request,
                            sub, 40, length, 0, 0, 0, 0)
        query = struct.pack("<II", StorageDeviceProtocolSpecificProperty, PropertyStandardQuery) + proto
        size = len(query) + length
        buf = ctypes.create_string_buffer(query, size)
        got = wintypes.DWORD()
        if not k32.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, buf, size, buf, size, ctypes.byref(got), None):
            raise OSError(ctypes.get_last_error(), "DeviceIoControl failed")
        raw = buf.raw
        # STORAGE_PROTOCOL_DATA_DESCRIPTOR: Version, Size, then the 40-byte protocol data at offset 8
        data_offset, data_len = struct.unpack_from("<II", raw, 8 + 16)
        log = raw[8 + data_offset: 8 + data_offset + data_len]
        if len(log) < min(200, length):
            raise OSError(0, f"short log page ({len(log)} bytes)")
        return log
    finally:
        k32.CloseHandle(h)


def u128(b):
    return int.from_bytes(b, "little")


def parse(log):
    kelvin = struct.unpack_from("<H", log, 1)[0]
    duw, dur = u128(log[48:64]), u128(log[32:48])
    sensors = [struct.unpack_from("<H", log, 200 + 2 * i)[0] for i in range(8)]
    return {
        "critical_warning_bits": log[0],
        "composite_temperature_c": kelvin - 273 if kelvin else None,
        "available_spare_pct": log[3], "available_spare_threshold_pct": log[4],
        "percentage_used": log[5],
        "data_units_read": dur, "data_units_written": duw,
        "host_read_bytes": dur * 512000, "host_written_bytes": duw * 512000,
        "host_written_tb": round(duw * 512000 / 1e12, 3),
        "host_read_commands": u128(log[64:80]), "host_write_commands": u128(log[80:96]),
        "power_cycles": u128(log[112:128]), "power_on_hours": u128(log[128:144]),
        "unsafe_shutdowns": u128(log[144:160]), "media_errors": u128(log[160:176]),
        "error_log_entries": u128(log[176:192]),
        "warning_temp_minutes": struct.unpack_from("<I", log, 192)[0],
        "critical_temp_minutes": struct.unpack_from("<I", log, 196)[0],
        "temperature_sensors_c": [s - 273 for s in sensors if s],
        "note": "NVMe 1.x SMART log page 0x02; data units are 1000 x 512-byte units (host-level, not NAND writes)",
    }


def snapshot(drive=0):
    out = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(), "drive": drive}
    try:
        out.update(parse(read_smart(drive)), ok=True)
    except OSError as e:
        out.update(ok=False, error=f"{e.args[0]}: {e.args[1] if len(e.args) > 1 else ''}",
                   note="NVMe health log unavailable to this process; values not guessed")
        return out
    # The Identify Controller query (NVMeDataTypeIdentify through this IOCTL) was removed on
    # 2026-12-05: on this laptop it returned zeroed data and the user reported the machine crashing
    # every time it ran. Never re-add it. Temperature thresholds are not read; none are guessed.
    out["controller"] = {"note": "identify query disabled after crashes on this machine; thresholds unknown"}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--drive", type=int, default=0)
    ap.add_argument("--allow-raw-nvme-query", action="store_true",
                    help="required: this sends a raw NVMe protocol query to the storage driver. The SMART log "
                         "query ran once without incident, but a related identify query crashed this laptop; "
                         "only run with the user's explicit agreement")
    a = ap.parse_args()
    if not a.allow_raw_nvme_query:
        raise SystemExit("Refusing: raw NVMe queries are disabled on this machine pending the user's agreement")
    s = snapshot(a.drive)
    print(json.dumps(s, indent=2))
    sys.exit(0 if s["ok"] else 2)
