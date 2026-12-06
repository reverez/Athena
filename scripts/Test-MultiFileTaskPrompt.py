"""Offline tests for the Hermes multi-file runner's prompt selection (build_prompt). No model, no Hermes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("runner", ROOT / "scripts" / "Test-HermesMultiFileTask.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

passed, failed = 0, []
PY = "C:/Python312/python.exe"
# sha256 of prompt v2 for package "ledger", test_ledger.py, 14 turns and PY, computed from the inline prompt
# before it moved into build_prompt (2026-12-06). Prompt v2 must not change without a new version.
V2_SHA256 = "4e0d9d91ee4024272fa8a37a64ff4c790dbaa5fdb56198d136710fed6dda76ca"
REPAIR = {"package": "ledger", "public_test_file": "test_ledger.py", "editable": ["ledger/a.py", "ledger/b.py"]}


def check(note, cond, detail=""):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(f"{note} {detail}")


def refused(meta):
    try:
        runner.build_prompt(meta, 14, PY)
    except SystemExit:
        return True
    return False


prompt, version = runner.build_prompt(REPAIR, 14, PY)
check("repair prompt is byte-identical to prompt v2", hashlib.sha256(prompt.encode()).hexdigest() == V2_SHA256
      and version == 2, version)
check("an explicit repair kind gives the same prompt", runner.build_prompt({**REPAIR, "prompt": "repair"}, 14, PY)
      == (prompt, 2))

ANALYSIS = {"package": "ingest", "public_test_file": "test_analysis.py", "editable": ["analysis.json"],
            "prompt": "analysis"}
text, version = runner.build_prompt(ANALYSIS, 12, PY)
check("analysis prompt version", version == "analysis-1", version)
check("analysis prompt names the answers file, package, test file and turn budget",
      all(s in text for s in ("analysis.json", "ingest/", "test_analysis.py", "at most 12 tool calls")))
check("analysis prompt is not the repair wording", "Fix the disposable" not in text and "complete source" not in text)
check("analysis prompt forbids other files", "Do not change or create any file other than analysis.json" in text)
check("analysis needs exactly one answers file", refused({**ANALYSIS, "editable": ["analysis.json", "x.json"]}))
check("analysis answers file name is validated", refused({**ANALYSIS, "editable": ["../analysis.json"]})
      and refused({**ANALYSIS, "editable": ["ingest/run.py"]}))
check("unknown prompt kind refused", refused({**REPAIR, "prompt": "freestyle"}))
check("invalid package refused", refused({**REPAIR, "package": "Ledger; rm"}))

tasks = sorted(p for p in (ROOT / "benchmarks" / "multifile").iterdir() if (p / "task.json").is_file())
built = {}
for t in tasks:
    meta = json.loads((t / "task.json").read_text(encoding="utf-8"))
    try:
        built[t.name] = runner.build_prompt(meta, int(meta.get("max_turns", 14)), PY)[1]
    except SystemExit as e:
        built[t.name] = f"refused: {e}"
check("every repository task builds a prompt", tasks and all(v in (2, "analysis-1") for v in built.values()), built)
check("analysis tasks are exactly those that ask for it",
      all((v == "analysis-1") == (json.loads((ROOT / "benchmarks" / "multifile" / k / "task.json").read_text(
          encoding="utf-8")).get("prompt") == "analysis") for k, v in built.items()), built)

for note in failed:
    print("FAIL", note)
print(f"{passed}/{passed + len(failed)} prompt checks passed")
sys.exit(1 if failed else 0)
