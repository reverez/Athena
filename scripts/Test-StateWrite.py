"""Offline tests for hermeslab.paths.write_json: atomic replace with a bounded sharing-violation retry."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch

TMP = Path(tempfile.mkdtemp(prefix="hermeslab-statewrite-test-"))
os.environ["HERMESLAB_STATE"] = str(TMP / "state")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hermeslab import paths  # noqa: E402

passed, failed = 0, []


def check(note, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print("PASS", note)
    else:
        failed.append(note)
        print("FAIL", note, detail)


def leftovers(d):
    return sorted(p.name for p in d.glob("*.tmp"))


d = TMP / "w"
d.mkdir()
target = d / "session.json"
real_replace = os.replace

# transient sharing violations are retried and the write lands
calls = []


def flaky(src, dst):
    calls.append(1)
    if len(calls) <= 2:
        raise PermissionError(13, "sharing violation")
    return real_replace(src, dst)


with patch.object(paths.os, "replace", flaky), patch.object(paths.time, "sleep", lambda s: None):
    paths.write_json(target, {"status": "ready"})
check("two sharing violations then success", len(calls) == 3 and json.loads(target.read_text())["status"] == "ready"
      and leftovers(d) == [], (calls, leftovers(d)))

# a persistent violation is raised after the bounded attempts; the old file stays and no temp file is left
calls.clear()
sleeps = []


def always(src, dst):
    calls.append(1)
    raise PermissionError(13, "sharing violation")


try:
    with patch.object(paths.os, "replace", always), patch.object(paths.time, "sleep", sleeps.append):
        paths.write_json(target, {"status": "stopped"})
    raised = False
except PermissionError:
    raised = True
check("a persistent violation raises after REPLACE_ATTEMPTS", raised and len(calls) == paths.REPLACE_ATTEMPTS,
      (raised, len(calls)))
check("the retry waits at most about 0.3 s in all", 0 < sum(sleeps) <= 0.35, sum(sleeps))
check("the previous content survives a failed write", json.loads(target.read_text())["status"] == "ready")
check("no temporary file is left after a failed write", leftovers(d) == [], leftovers(d))

# other errors are not retried
calls.clear()


def missing(src, dst):
    calls.append(1)
    raise FileNotFoundError(2, "gone")


try:
    with patch.object(paths.os, "replace", missing), patch.object(paths.time, "sleep", lambda s: None):
        paths.write_json(target, {"status": "x"})
    raised = False
except FileNotFoundError:
    raised = True
check("other errors are raised at once", raised and len(calls) == 1 and leftovers(d) == [], (raised, calls))

# two threads writing the same file never share a temporary file
errors = []


def writer(n):
    try:
        for i in range(40):
            paths.write_json(target, {"writer": n, "i": i, "pad": "x" * 2000})
    except Exception as e:  # noqa: BLE001
        errors.append(repr(e))


threads = [threading.Thread(target=writer, args=(n,)) for n in (1, 2)]
for t in threads:
    t.start()
for t in threads:
    t.join()
final = json.loads(target.read_text())
check("concurrent writers in one process: no error, a complete final object, no temporary files",
      not errors and final["i"] == 39 and len(final["pad"]) == 2000 and leftovers(d) == [], (errors[:2], leftovers(d)))

# Windows: a reader holding the file open makes os.replace fail; write_json waits it out
if os.name == "nt":
    paths.write_json(target, {"status": "ready"})
    opened, release = threading.Event(), threading.Event()

    def reader():
        with open(target, encoding="utf-8") as f:
            opened.set()
            release.wait(2)
            f.read()

    t = threading.Thread(target=reader)
    t.start()
    opened.wait(2)
    probe = d / "probe.json"
    probe.write_text("{}", encoding="utf-8")
    try:
        real_replace(probe, target)
        premise = False
    except PermissionError:
        premise = True
    probe.unlink(missing_ok=True)
    check("premise: os.replace onto an open file is a sharing violation on Windows", premise)
    threading.Timer(0.08, release.set).start()
    started = time.monotonic()
    paths.write_json(target, {"status": "stopped"})
    took = time.monotonic() - started
    t.join()
    check("write_json succeeds once the reader closes the file", json.loads(target.read_text())["status"] == "stopped"
          and took < 0.5 and leftovers(d) == [], (took, leftovers(d)))
else:
    print("SKIP Windows sharing-violation checks (not Windows)")

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} state-write checks passed")
sys.exit(1 if failed else 0)
