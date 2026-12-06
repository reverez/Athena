"""Native engine launch/stop for the verified models. Commands mirror the verified benchmark arms."""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

import psutil

from . import ownership
from .paths import ROOT, STRATA_RUNTIME

ENGINE_NAMES = ("strata.exe", "inferssd-server.exe", "inferssd.exe")


def engines_running():
    out = []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in ENGINE_NAMES:
            out.append({"pid": p.pid, "name": p.info["name"]})
    return out


def strata_stop_is_owned(records):
    """The port-based Strata stop is safe only when every visible engine belongs to this arm."""
    running = engines_running()
    owned = {r["pid"] for r in records if ownership.alive(r)}
    return bool(running) and all(p["pid"] in owned and p["name"].lower() == "strata.exe" for p in running)


def port_free(port):
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def cap_working_set(pid, gib):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.SetProcessWorkingSetSizeEx.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x0100, False, pid)  # PROCESS_SET_QUOTA
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not kernel.SetProcessWorkingSetSizeEx(handle, 1 << 20, gib << 30, 0x0004):  # hard max
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def loopback_opener():
    """Use the caller's fixed loopback destination without proxies or redirects."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def models_endpoint(port, timeout=3):
    with loopback_opener().open(f"http://127.0.0.1:{port}/v1/models", timeout=timeout) as r:
        return json.load(r)


class Engine:
    """One owned engine. start() returns when /v1/models answers; stop() cleans up owned processes."""

    def __init__(self, model_key, spec, context, port, ram_budget_gib=None, log_dir: Path = None):
        self.key, self.spec, self.context, self.port = model_key, spec, context, port
        self.ram_budget_gib = ram_budget_gib
        self.log_dir = log_dir
        self.owned = {}          # pid -> owner record
        self.launcher = None     # Popen
        self.capped = set()
        self.model_id = None
        self.env = None
        self._stop_cmd = None    # set by start(); stop() must also work when start() refused before launching
        self._cwd = None

    # ------------------------------------------------------------------ commands
    def _qwen(self):
        launch = [sys.executable, str(STRATA_RUNTIME / "control" / "strata.py"), "launch"]
        env = dict(os.environ, STRATA_COMPONENTS_DIR=str(STRATA_RUNTIME), STRATA_REQUIRE_SIGNED_COMPONENTS="1",
                   LOCALAPPDATA=str(ROOT / "config" / "strata-state" / "local-appdata"))
        cmd = launch + [
            "--model-path", str(ROOT / self.spec["path"]), "--model", "iq3_xxs", "--data-dir", str(ROOT / "models"),
            "--context", str(self.context), "--vision", "off", "--mtp", "off", "--drafting", self.spec.get("drafting", "dflash2"),
            "--parallel", "1", "--tune", "skip", "--access", "local", "--port", str(self.port), "--gpu", "0",
            "--set", "conversation-cache-mib=0", "--no-tui", "--output", "json", "--yes"]
        kv = self.spec.get("kv", {}).get(str(self.context))
        if kv:
            cmd += ["--kv", kv]
        if self.ram_budget_gib:
            cmd += ["--set", f"resident-budget-gib={self.ram_budget_gib}"]
        stop = launch + ["--stop", "--port", str(self.port), "--no-tui"]
        return cmd, env, STRATA_RUNTIME / "control", stop

    def _gemma(self):
        exes = list((ROOT / "runtimes").rglob("inferssd.exe"))
        if len(exes) != 1:
            raise RuntimeError(f"expected one installed InferSSD runtime, found {len(exes)}")
        pkg = exes[0].parent.parent
        state = ROOT / "config" / "runtime-state"
        env = dict(os.environ, INFERSSD_HOME=str(state / "inferssd-home"), LOCALAPPDATA=str(state / "local-appdata"),
                   INFERSSD_RESOURCES=str(pkg / "engine-resources.json"))
        cmd = [str(exes[0]), "serve", "-m", str(ROOT / self.spec["path"]), "--resources", env["INFERSSD_RESOURCES"],
               "--host", "127.0.0.1", "--port", str(self.port), "--context", str(self.context), "--prompt-cache-mib", "64"]
        return cmd, env, ROOT, None

    # ------------------------------------------------------------------ lifecycle
    def _track(self, cap=True):
        if self.launcher is not None and self.launcher.poll() is None:
            try:
                root = psutil.Process(self.launcher.pid)
                self.owned.setdefault(root.pid, ownership.identity(root))
                ownership.collect_descendants(root, self.owned)
            except psutil.Error:
                pass
        for rec in list(self.owned.values()):
            proc = ownership.still_ours(rec)
            if proc is not None:
                ownership.collect_descendants(proc, self.owned)
        if cap and self.key == "qwen-flash-next" and self.ram_budget_gib:
            for pid, rec in self.owned.items():
                key = (pid, rec["create_time"])
                if rec["name"] == "strata.exe" and key not in self.capped and ownership.alive(rec):
                    cap_working_set(pid, self.ram_budget_gib + 8)
                    self.capped.add(key)

    def engine_alive(self):
        return any(r["name"].lower() in ENGINE_NAMES and ownership.alive(r) for r in self.owned.values())

    def start(self, tick=None, timeout=480):
        """Launch and wait for readiness. tick() is called about twice a second (supervision hook)."""
        if not port_free(self.port):
            raise RuntimeError(f"port {self.port} is in use")
        if engines_running():
            raise RuntimeError(f"an inference engine is already running: {engines_running()}")
        cmd, env, cwd, self._stop_cmd = self._qwen() if self.spec["engine"] == "strata" else self._gemma()
        self.env, self._cwd = env, cwd
        log = (self.log_dir / "launch.log").open("w", encoding="utf-8") if self.log_dir else subprocess.DEVNULL
        flags = subprocess.CREATE_NO_WINDOW
        self.launcher = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=flags)
        deadline = time.monotonic() + timeout
        while True:
            self._track()
            if tick:
                tick("launch")
            if self.spec["engine"] == "strata" and self.launcher.poll() not in (None, 0):
                raise RuntimeError(f"strata launch exited {self.launcher.returncode}")
            if self.spec["engine"] == "inferssd" and self.launcher.poll() is not None:
                raise RuntimeError(f"inferssd exited {self.launcher.returncode}")
            try:
                data = models_endpoint(self.port)
                self.model_id = data["data"][0]["id"]
                if self.spec["engine"] == "inferssd" or self.launcher.poll() == 0:
                    self._track()
                    return self.model_id
            except (OSError, ValueError, KeyError, IndexError):
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"engine not ready within {timeout} s")
            time.sleep(0.5)

    def healthy(self):
        try:
            models_endpoint(self.port, timeout=5)
            return True
        except (OSError, ValueError):
            return False

    def stop(self):
        report = {"stop_command": None}
        try:
            self._track(cap=False)
            if self._stop_cmd and strata_stop_is_owned(self.owned.values()):
                try:
                    r = subprocess.run(self._stop_cmd, env=self.env, cwd=self._cwd, capture_output=True, text=True,
                                       timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
                    report["stop_command"] = r.returncode
                except (subprocess.TimeoutExpired, OSError) as e:
                    report["stop_command"] = repr(e)
        finally:
            report.update(ownership.terminate_owned(list(self.owned.values())))
        report["engines_after"] = engines_running()
        report["port_free_after"] = port_free(self.port)
        if self.log_dir and self.spec["engine"] == "strata":
            label = f"{self.context // 1024}k"
            base = ROOT / "config" / "strata-state" / "local-appdata" / "Strata"
            for src, name in ((base / "launch" / f"iq3_xxs-{label}.engine.log", "engine.log"),
                              (base / "runtime" / f"launch-iq3_xxs-{label}.server.log", "server.log")):
                try:
                    if src.exists() and src.stat().st_mtime > time.time() - 7 * 86400:
                        shutil.copyfile(src, self.log_dir / name)
                except OSError:
                    pass
        return report
