"""Independent acceptance checks for the stockroom pilot (held out: never copied into the candidate).

Run from the candidate project root, the way the Athena reviewed verifier runs it:
    python -I -B checks.py            (current directory = candidate copy)
Each check is independent and black-box (subprocesses, temporary folders), standard library only, offline.
Prints "PASS name" or "FAIL name: reason" per check, then "N/M checks passed"; exits 1 if any fail.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.getcwd()
TIMEOUT = 60
CHECKS = []
TEMPS = []


def scratch(prefix):
    path = tempfile.mkdtemp(prefix=prefix)
    TEMPS.append(path)
    return path


def check(fn):
    CHECKS.append(fn)
    return fn


class Fail(Exception):
    pass


def expect(cond, message):
    if not cond:
        raise Fail(message)


def env(project_path=True):
    """Clean environment; the candidate is importable only when ``project_path`` (never for the .pyz)."""
    e = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    e.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1")
    if project_path:
        e["PYTHONPATH"] = ROOT
    return e


class Shop:
    """A temporary working folder with its own store."""

    def __init__(self):
        self.dir = scratch("stockroom-check-")
        self.store = os.path.join(self.dir, "shop.json")

    def run(self, *args, store=True, program=None, cwd=None):
        cmd = [sys.executable, "-B", *(program or ["-m", "stockroom"])]
        cmd += (["--store", self.store] if store else []) + list(args)
        r = subprocess.run(cmd, cwd=cwd or self.dir, env=env(program is None), capture_output=True, text=True,
                           encoding="utf-8", timeout=TIMEOUT)
        return r.returncode, r.stdout, r.stderr

    def ok(self, *args, **kw):
        code, out, err = self.run(*args, **kw)
        expect(code == 0, f"{' '.join(args)} exited {code}: {err.strip()[:200]}")
        return out

    def error(self, expected, *args):
        before = self.snapshot()
        code, out, err = self.run(*args)
        expect(code == 1, f"{' '.join(args)}: expected exit 1, got {code}")
        expect(out == "", f"{' '.join(args)}: stdout must be empty on error, got {out!r}")
        expect(err.strip() == expected, f"{' '.join(args)}: expected {expected!r}, got {err.strip()!r}")
        expect(self.snapshot() == before, f"{' '.join(args)}: failed command changed the store")

    def snapshot(self):
        try:
            with open(self.store, "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def lines(self, *args):
        return self.ok(*args).splitlines()

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path


def stocked():
    s = Shop()
    s.ok("add", "BLT-0042", "M6 bolt", "--unit", "pcs", "--reorder-level", "10", "--reorder-qty", "5")
    s.ok("add", "CBL-0007", "Copper cable", "--unit", "m")
    return s


# ------------------------------------------------------------------ basics
@check
def version():
    s = Shop()
    out = s.ok("--version", store=False)
    expect(out.strip() == "stockroom 0.1.0", f"got {out.strip()!r}")


@check
def usage_errors_exit_2():
    s = Shop()
    expect(s.run("frobnicate")[0] == 2, "unknown command must exit 2")
    expect(s.run("add", "BLT-0001", "x", "--unit", "litre")[0] == 2, "invalid unit choice must exit 2")
    expect(s.run("receive", "BLT-0001")[0] == 2, "missing argument must exit 2")


@check
def missing_store_is_empty_and_not_created():
    s = Shop()
    expect(s.ok("list") == "", "empty inventory lists nothing")
    expect(s.ok("low").strip() == "no items below reorder level", "low on empty inventory")
    expect(not os.path.exists(s.store), "read-only commands must not create the store")


@check
def default_store_in_current_folder():
    s = Shop()
    s.ok("add", "BLT-0001", "Bolt", "--unit", "pcs", store=False)
    expect(os.path.exists(os.path.join(s.dir, "stockroom.json")), "stockroom.json not created in cwd")


@check
def add_and_list_trimmed_name():
    s = Shop()
    expect(s.ok("add", "BLT-0042", "  M6 bolt  ", "--unit", "pcs").strip() == "added BLT-0042", "add output")
    s.ok("add", "ANC-0001", "Wall anchor", "--unit", "kg")
    expect(s.lines("list") == ["ANC-0001 0.00 kg Wall anchor", "BLT-0042 0 pcs M6 bolt"], s.ok("list"))


# ------------------------------------------------------------------ validation
@check
def invalid_sku_and_location():
    s = stocked()
    for bad in ("blt-0042", "BLT-42", "BLTX-0042", "BLT_0042"):
        s.error(f"error: invalid SKU '{bad}'", "add", bad, "x", "--unit", "pcs")
    for bad in ("a01", "A1", "AA01", "A001"):
        s.error(f"error: invalid location '{bad}'", "receive", "BLT-0042", "1", bad)


@check
def invalid_quantities():
    s = stocked()
    for bad in ("0", "-1", "1e2", "2.5", "3.0", "abc"):
        s.error(f"error: invalid quantity '{bad}'", "receive", "BLT-0042", bad, "A01")
    for bad in ("0", "1.234", ".5", "1."):
        s.error(f"error: invalid quantity '{bad}'", "receive", "CBL-0007", bad, "A01")
    s.error("error: invalid quantity '2.5'", "add", "NUT-0001", "Nut", "--unit", "pcs", "--reorder-qty", "2.5")


@check
def invalid_name_duplicate_unknown():
    s = stocked()
    s.error("error: invalid name", "add", "NUT-0001", "x" * 61, "--unit", "pcs")
    s.error("error: invalid name", "add", "NUT-0001", "   ", "--unit", "pcs")
    s.ok("add", "NUT-0001", "y" * 60, "--unit", "pcs")
    s.error("error: SKU already exists", "add", "BLT-0042", "Other", "--unit", "pcs")
    s.error("error: unknown SKU ZZZ-0000", "receive", "ZZZ-0000", "1", "A01")
    s.error("error: unknown SKU ZZZ-0000", "history", "ZZZ-0000")


# ------------------------------------------------------------------ movements
@check
def receive_output_formats():
    s = stocked()
    expect(s.ok("receive", "CBL-0007", "1.5", "A01").strip() == "received 1.50 m of CBL-0007 at A01", "m format")
    expect(s.ok("receive", "BLT-0042", "12", "B02", "--ref", "PO-1").strip()
           == "received 12 pcs of BLT-0042 at B02", "pcs format")


@check
def exact_decimal_arithmetic():
    s = stocked()
    s.ok("receive", "CBL-0007", "0.10", "A01")
    s.ok("receive", "CBL-0007", "0.20", "A01")
    expect("CBL-0007 0.30 m Copper cable" in s.lines("list"), s.ok("list"))
    s.ok("issue", "CBL-0007", "0.3", "--from", "A01")
    cable = next(i for i in json.loads(s.ok("list", "--json")) if i["sku"] == "CBL-0007")
    expect(cable["locations"] == {} and cable["total"] == "0.00", f"0.10 + 0.20 - 0.3 left {cable}")


@check
def issue_takes_alphabetical_locations():
    s = stocked()
    s.ok("receive", "BLT-0042", "3", "B01")
    s.ok("receive", "BLT-0042", "2", "A01")
    expect(s.ok("issue", "BLT-0042", "4").strip() == "issued 4 pcs of BLT-0042", "issue output")
    data = json.loads(s.ok("list", "--json"))
    bolt = next(i for i in data if i["sku"] == "BLT-0042")
    expect(bolt["locations"] == {"B01": "1"}, f"locations {bolt['locations']}")
    expect(s.lines("history", "BLT-0042")[:2] == ["4 issue 2 B01 -", "3 issue 2 A01 -"],
           f"history {s.lines('history', 'BLT-0042')}")


@check
def issue_insufficient_total_changes_nothing():
    s = stocked()
    s.ok("receive", "BLT-0042", "3", "B01")
    s.ok("receive", "BLT-0042", "2", "A01")
    s.error("error: insufficient stock of BLT-0042 (have 5, need 6)", "issue", "BLT-0042", "6")


@check
def issue_from_location():
    s = stocked()
    s.ok("receive", "CBL-0007", "1", "A01")
    s.ok("receive", "CBL-0007", "4", "B01")
    s.error("error: insufficient stock of CBL-0007 at A01 (have 1.00, need 2.50)",
            "issue", "CBL-0007", "2.5", "--from", "A01")
    s.error("error: insufficient stock of CBL-0007 at C09 (have 0.00, need 1.00)",
            "issue", "CBL-0007", "1", "--from", "C09")
    s.ok("issue", "CBL-0007", "2.5", "--from", "B01")
    cable = next(i for i in json.loads(s.ok("list", "--json")) if i["sku"] == "CBL-0007")
    expect(cable["locations"] == {"A01": "1.00", "B01": "1.50"}, f"locations {cable['locations']}")


@check
def empty_location_removed():
    s = stocked()
    s.ok("receive", "BLT-0042", "2", "A01")
    s.ok("issue", "BLT-0042", "2")
    bolt = next(i for i in json.loads(s.ok("list", "--json")) if i["sku"] == "BLT-0042")
    expect(bolt["locations"] == {} and bolt["total"] == "0", f"got {bolt}")


@check
def move_and_history_order():
    s = stocked()
    s.ok("receive", "CBL-0007", "5", "A01", "--ref", "PO-9")
    out = s.ok("move", "CBL-0007", "1.25", "A01", "C03", "--ref", "bench")
    expect(out.strip() == "moved 1.25 m of CBL-0007 from A01 to C03", f"move output {out.strip()!r}")
    expect(s.lines("history", "CBL-0007") == ["3 move-in 1.25 C03 bench", "2 move-out 1.25 A01 bench",
                                              "1 receive 5.00 A01 PO-9"], s.ok("history", "CBL-0007"))
    s.error("error: source and destination are the same", "move", "CBL-0007", "1", "A01", "A01")
    s.error("error: insufficient stock of CBL-0007 at C03 (have 1.25, need 2.00)",
            "move", "CBL-0007", "2", "C03", "A01")


@check
def count_records_signed_change():
    s = stocked()
    s.ok("receive", "BLT-0042", "5", "A01")
    expect(s.ok("count", "BLT-0042", "A01", "7").strip() == "counted BLT-0042 at A01: 7 pcs", "count output")
    s.ok("count", "BLT-0042", "A01", "7")
    s.ok("receive", "CBL-0007", "3", "B01")
    s.ok("count", "CBL-0007", "B01", "1.5")
    expect(s.lines("history", "BLT-0042")[:2] == ["3 count +0 A01 -", "2 count +2 A01 -"],
           s.ok("history", "BLT-0042"))
    expect(s.lines("history", "CBL-0007")[0] == "5 count -1.50 B01 -", s.ok("history", "CBL-0007"))


@check
def count_zero_removes_location():
    s = stocked()
    s.ok("receive", "BLT-0042", "5", "A01")
    s.ok("receive", "BLT-0042", "1", "B01")
    s.ok("count", "BLT-0042", "A01", "0")
    bolt = next(i for i in json.loads(s.ok("list", "--json")) if i["sku"] == "BLT-0042")
    expect(bolt["locations"] == {"B01": "1"}, f"locations {bolt['locations']}")
    s.error("error: invalid quantity '-1'", "count", "BLT-0042", "B01", "-1")


# ------------------------------------------------------------------ reports
@check
def list_json_shape():
    s = stocked()
    s.ok("add", "ANC-0001", "Anchor", "--unit", "kg")
    s.ok("receive", "ANC-0001", "3", "B02")
    s.ok("receive", "ANC-0001", "0.5", "A01")
    data = json.loads(s.ok("list", "--json"))
    expect([i["sku"] for i in data] == ["ANC-0001", "BLT-0042", "CBL-0007"], "sorted by SKU")
    expect(data[0] == {"sku": "ANC-0001", "name": "Anchor", "unit": "kg", "total": "3.50",
                       "locations": {"A01": "0.50", "B02": "3.00"}}, f"got {data[0]}")


@check
def low_boundaries_and_order_multiple():
    s = stocked()
    s.ok("add", "NUT-0001", "Nut", "--unit", "pcs")  # reorder level 0: never low
    s.ok("receive", "BLT-0042", "3", "A01")
    expect(s.lines("low") == ["BLT-0042 3 10 pcs"], f"total 3: {s.lines('low')}")
    s.ok("receive", "BLT-0042", "7", "A01")
    expect(s.lines("low") == ["BLT-0042 10 5 pcs"], f"total at level: {s.lines('low')}")
    s.ok("receive", "BLT-0042", "1", "A01")
    expect(s.lines("low") == ["no items below reorder level"], f"total above level: {s.lines('low')}")


@check
def low_decimal_units():
    s = Shop()
    s.ok("add", "CBL-0001", "Cable", "--unit", "m", "--reorder-level", "2.5", "--reorder-qty", "1.25")
    s.ok("add", "BLT-0001", "Bolt", "--unit", "pcs", "--reorder-level", "4", "--reorder-qty", "4")
    s.ok("receive", "CBL-0001", "0.5", "A01")
    expect(s.lines("low") == ["BLT-0001 0 8 pcs", "CBL-0001 0.50 2.50 m"], f"got {s.lines('low')}")


# ------------------------------------------------------------------ import
@check
def import_receipts_success():
    s = stocked()
    path = s.write("in.csv", "sku,qty,location,ref\r\nBLT-0042,5,A01,PO-3\r\n\r\nCBL-0007,2.25,B01,\r\n")
    expect(s.ok("import-receipts", path).strip() == "imported 2 receipts", "import output")
    expect(s.lines("history", "CBL-0007") == ["2 receive 2.25 B01 -"], s.ok("history", "CBL-0007"))
    expect(s.lines("history", "BLT-0042") == ["1 receive 5 A01 PO-3"], s.ok("history", "BLT-0042"))


@check
def import_is_all_or_nothing_with_file_line_numbers():
    s = stocked()
    s.ok("receive", "BLT-0042", "1", "A01")
    path = s.write("bad.csv", "sku,qty,location,ref\nBLT-0042,5,A01,ok\n\nBLT-0042,2.5,A01,frac\n")
    s.error("error: line 4: invalid quantity '2.5'", "import-receipts", path)
    path = s.write("unknown.csv", "sku,qty,location,ref\nBLT-0042,5,A01,\nQQQ-0001,1,A01,\n")
    s.error("error: line 3: unknown SKU QQQ-0001", "import-receipts", path)
    path = s.write("loc.csv", "sku,qty,location,ref\nCBL-0007,1,a1,\n")
    s.error("error: line 2: invalid location 'a1'", "import-receipts", path)


# ------------------------------------------------------------------ history and store
@check
def history_limit_and_global_sequence():
    s = stocked()
    s.ok("receive", "BLT-0042", "1", "A01")
    s.ok("receive", "CBL-0007", "1", "A01")
    s.ok("receive", "BLT-0042", "2", "A02", "--ref", "x")
    expect(s.lines("history", "BLT-0042", "--limit", "1") == ["3 receive 2 A02 x"],
           s.ok("history", "BLT-0042", "--limit", "1"))
    expect(s.run("history", "BLT-0042", "--limit", "0")[0] == 2, "--limit 0 is a usage error")


@check
def unreadable_store():
    s = Shop()
    with open(s.store, "w", encoding="utf-8") as f:
        f.write("{not json")
    s.error(f"error: cannot read store {s.store}", "list")
    s.error(f"error: cannot read store {s.store}", "add", "BLT-0001", "Bolt", "--unit", "pcs")


@check
def store_survives_across_runs_and_no_stray_files():
    s = stocked()
    s.ok("receive", "BLT-0042", "9", "A01")
    expect("BLT-0042 9 pcs M6 bolt" in s.lines("list"), "stock persisted")
    expect(sorted(os.listdir(s.dir)) == ["shop.json"], f"unexpected files {sorted(os.listdir(s.dir))}")


# ------------------------------------------------------------------ deliverables
def project_copy():
    target = scratch("stockroom-project-")
    dest = os.path.join(target, "p")
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "dist", ".hermeslab"))
    return dest


@check
def zipapp_build_behaves_like_module():
    project = project_copy()
    r = subprocess.run([sys.executable, "-B", "scripts/build.py"], cwd=project, env=env(), capture_output=True,
                       text=True, encoding="utf-8", timeout=TIMEOUT)
    expect(r.returncode == 0, f"build failed: {(r.stderr or r.stdout).strip()[:200]}")
    pyz = os.path.join(project, "dist", "stockroom.pyz")
    expect(os.path.isfile(pyz), "dist/stockroom.pyz not built")
    s = Shop()
    run_pyz = dict(program=[pyz])
    expect(s.ok("--version", store=False, **run_pyz).strip() == "stockroom 0.1.0", "pyz --version")
    s.ok("add", "BLT-0001", "Bolt", "--unit", "pcs", **run_pyz)
    s.ok("receive", "BLT-0001", "3", "A01", **run_pyz)
    expect(s.lines("list") == ["BLT-0001 3 pcs Bolt"], "pyz and module share the store format")


@check
def project_tests_pass():
    project = project_copy()
    r = subprocess.run([sys.executable, "-B", "scripts/check.py"], cwd=project, env=env(), capture_output=True,
                       text=True, encoding="utf-8", timeout=180)
    expect(r.returncode == 0, f"scripts/check.py failed: {(r.stdout + r.stderr).strip()[-300:]}")
    ran = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("Ran ")]
    expect(ran and int(ran[-1].split()[1]) >= 10, f"expected a real test suite, got {ran}")


@check
def readme_documents_commands_and_build():
    try:
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        raise Fail("README.md missing") from None
    missing = [w for w in ("add", "receive", "issue", "move", "count", "list", "low", "import-receipts",
                           "history", "scripts/build.py", "--store") if w not in text]
    expect(not missing, f"README does not mention {missing}")


@check
def modular_standard_library_package():
    package = os.path.join(ROOT, "stockroom")
    modules = [f for f in os.listdir(package) if f.endswith(".py") and f not in ("__init__.py", "__main__.py")]
    expect(len(modules) >= 3, f"expected at least 3 modules besides __init__/__main__, got {modules}")
    allowed = set(sys.stdlib_module_names) | {"stockroom"}
    for name in os.listdir(package):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(package, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
            bad = [n for n in names if n and n.split(".")[0] not in allowed]
            expect(not bad, f"{name} imports non-standard modules {bad}")


def main():
    passed = 0
    for fn in CHECKS:
        try:
            fn()
            print(f"PASS {fn.__name__}", flush=True)
            passed += 1
        except Fail as e:
            print(f"FAIL {fn.__name__}: {e}", flush=True)
        except Exception as e:  # a crash counts as that requirement failing
            print(f"FAIL {fn.__name__}: {type(e).__name__}: {str(e)[:200]}", flush=True)
    for path in TEMPS:
        shutil.rmtree(path, ignore_errors=True)
    print(f"{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
