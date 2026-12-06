"""Hash-pinned evaluator that runs outside the candidate's write scope.

The evaluator is a directory the spec pins by tree hash. It is never copied into a candidate workspace; the
candidate only ever changes its own copy of the baseline, and the proposer never sees the evaluator path. Before
each evaluation the evaluator tree must match its pin (otherwise nothing runs); after each evaluation it is hashed
again, so a candidate whose code tampers with the evaluator while being evaluated is caught and the run stops.

Execution goes through an executor. The default reuses ``hermeslab.sandbox.run`` (Windows job object: memory and
process caps, kill-on-close, timeout, credential-free environment, network proxies pointed at a dead port). That
bounds resources; it is not filesystem isolation, which is why the post-run hash check exists (see
docs/experiment-engine.md, limitations).
"""
import json
import math
import shutil
import sys
from pathlib import Path

from . import hashing


class EvaluatorTampered(RuntimeError):
    """The evaluator tree does not match its pin before an evaluation; nothing was run."""


def sandbox_executor(command, cwd, timeout_s, memory_mib, max_processes, log_path):
    """Default executor: the runtime's bounded runner, imported lazily (Windows-only module)."""
    from hermeslab import sandbox
    r = sandbox.run(command, cwd=str(cwd), timeout=timeout_s, memory_mib=memory_mib, max_processes=max_processes,
                    network=False, log_path=str(log_path))
    return {"returncode": r.get("returncode"), "timed_out": bool(r.get("timed_out")),
            "cancelled": bool(r.get("cancelled")), "seconds": r.get("seconds")}


def _metric_ok(v):
    return isinstance(v, (bool, str)) or (isinstance(v, (int, float)) and math.isfinite(v))


class Evaluator:
    def __init__(self, resolved, run_dir, executor=None):
        self.spec = resolved["spec"]
        self.dir = resolved["evaluator_dir"]
        self.pin = self.spec["evaluator"]["hash"]
        self.run_dir = Path(run_dir)
        self.executor = executor or sandbox_executor
        ev = self.spec["evaluator"]
        self.timeout_s = ev["timeout_s"]
        self.memory_mib = ev.get("memory_mib", 2048)
        self.max_processes = ev.get("max_processes", 16)

    def current_hash(self):
        return hashing.tree_hash(self.dir)

    def check_pin(self):
        h = self.current_hash()
        if h != self.pin:
            raise EvaluatorTampered(f"evaluator tree hash {h} does not match pin {self.pin}")
        return h

    def command(self, candidate_dir, seed, result_path):
        subs = {"{python}": sys.executable, "{evaluator}": str(self.dir), "{candidate}": str(candidate_dir),
                "{seed}": str(seed), "{result}": str(result_path)}
        out = []
        for part in self.spec["evaluator"]["command"]:
            for k, v in subs.items():
                part = part.replace(k, v)
            out.append(part)
        return out

    def evaluate(self, candidate_dir, seed, label, remaining_wall, ordinal):
        """One bounded evaluation. Returns a JSON-safe dict with status ok | crash | tampered.

        Paths in the returned record are relative to the run directory so ledgers from different machines or
        directories compare equal.
        """
        if remaining_wall() <= 0:
            return None
        before = self.check_pin()
        evals = self.run_dir / "evals"
        stem = f"e{ordinal:06d}-{label}-s{seed}"
        scratch = evals / f"scratch-{stem}"
        result_path = evals / f"{stem}.result.json"
        log_path = evals / f"{stem}.log"
        if result_path.exists() or log_path.exists():
            raise RuntimeError("evaluation receipt already exists; refusing to overwrite evidence")
        scratch.mkdir(parents=True)
        try:
            command = self.command(candidate_dir, seed, result_path)
            timeout = min(self.timeout_s, remaining_wall())
            if timeout <= 0:
                return None
            r = self.executor(command, scratch, timeout, self.memory_mib, self.max_processes, log_path)
        except Exception as e:  # an executor failure is a crash of this evaluation, not of the engine
            r = {"returncode": None, "timed_out": False, "cancelled": False, "seconds": None,
                 "error": f"{type(e).__name__}: {e}"}
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        after = self.current_hash()
        rec = {"seed": seed, "evaluation": ordinal, "returncode": r.get("returncode"), "timed_out": bool(r.get("timed_out")),
               "evaluator_hash_before": before, "evaluator_hash_after": after,
               "log": log_path.relative_to(self.run_dir).as_posix(),
               "timing": {"seconds": r.get("seconds")}}
        if r.get("error"):
            rec["error"] = r["error"]
        if after != self.pin:
            return {**rec, "status": "tampered", "reason": "evaluator tree changed during evaluation"}
        if r.get("timed_out") or r.get("cancelled"):
            return {**rec, "status": "crash", "reason": "timeout" if r.get("timed_out") else "cancelled"}
        if r.get("returncode") != 0:
            return {**rec, "status": "crash", "reason": rec.get("error") or f"exit code {r.get('returncode')}"}
        try:
            data = json.loads(result_path.read_text(encoding="utf-8-sig"))
            metrics = data["metrics"]
            if not (isinstance(metrics, dict) and metrics and all(_metric_ok(v) for v in metrics.values())):
                raise ValueError("metrics must be a non-empty object of finite numbers, booleans or strings")
        except (OSError, ValueError, KeyError, TypeError) as e:
            return {**rec, "status": "crash", "reason": f"invalid result file: {type(e).__name__}: {e}"}
        return {**rec, "status": "ok", "metrics": metrics}
