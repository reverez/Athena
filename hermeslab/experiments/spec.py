"""Versioned experiment spec (``hermeslab.experiment/1``): load, validate and resolve.

The spec is the contract a run is bound to. Its canonical hash is written into the ledger header and checked
again on resume, so a run can never continue under a different spec. Unknown keys are errors: a typo must not
silently disable a gate or a budget. Relative paths resolve against the spec file's directory.
"""
import json
import math
import re
from pathlib import Path

from . import hashing

SCHEMA = "hermeslab.experiment/1"
SUPPORTED_SCHEMAS = (SCHEMA,)
SEARCH_STRATEGIES = ("sequential",)  # tree/evolutionary/optuna are later strategies (workflows.md section 2)
GATE_OPS = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b,
            "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}
PLACEHOLDERS = ("{python}", "{evaluator}", "{candidate}", "{seed}", "{result}")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

TOP_KEYS = {"schema", "id", "parent", "question", "hypothesis", "hypothesis_space", "baseline", "permitted_paths",
            "prohibited_paths", "metrics", "gates", "evaluator", "seeds", "acceptance", "budget", "search", "stop",
            "retention", "notes"}
REQUIRED = ("schema", "id", "question", "hypothesis", "baseline", "permitted_paths", "metrics", "gates",
            "evaluator", "seeds", "acceptance", "budget", "search", "stop", "retention")
SECTION_KEYS = {
    "baseline": ({"path", "hash"}, {"path", "hash"}),
    "metrics": ({"primary", "direction", "secondary"}, {"primary", "direction"}),
    "evaluator": ({"path", "hash", "command", "timeout_s", "memory_mib", "max_processes"},
                  {"path", "hash", "command", "timeout_s"}),
    "seeds": ({"search", "reproduction"}, {"search", "reproduction"}),
    "acceptance": ({"statistic", "min_improvement_pct"}, {"statistic", "min_improvement_pct"}),
    "budget": ({"iterations", "evaluations", "wall_s", "inference_requests"},
               {"iterations", "evaluations", "wall_s", "inference_requests"}),
    "stop": ({"max_consecutive_crashes", "target", "on_scope_violation"}, {"max_consecutive_crashes"}),
    "retention": ({"candidate_trees", "receipts"}, {"candidate_trees", "receipts"}),
}


class SpecError(ValueError):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("invalid experiment spec: " + "; ".join(self.errors))


def glob_regex(pattern):
    """Path glob: ``**`` spans directories, ``*`` and ``?`` stay within one path segment."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$", re.IGNORECASE)  # Windows paths are case-insensitive


def matches(path, patterns):
    return any(glob_regex(p).match(path) for p in patterns)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _safe_rel(p):
    return isinstance(p, str) and p and not p.startswith(("/", "\\")) and ":" not in p and ".." not in Path(p).parts


def validate(spec):
    """Return a list of error strings; empty means valid. Pure: touches no files."""
    errs = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    if spec.get("schema") not in SUPPORTED_SCHEMAS:
        errs.append(f"schema must be one of {SUPPORTED_SCHEMAS}, got {spec.get('schema')!r}")
    errs += [f"unknown key {k!r}" for k in sorted(set(spec) - TOP_KEYS)]
    errs += [f"missing {k!r}" for k in REQUIRED if k not in spec]
    for section, (allowed, required) in SECTION_KEYS.items():
        v = spec.get(section)
        if section not in spec:
            continue
        if not isinstance(v, dict):
            errs.append(f"{section} must be an object")
            continue
        errs += [f"{section}: unknown key {k!r}" for k in sorted(set(v) - allowed)]
        errs += [f"{section}: missing {k!r}" for k in sorted(required - set(v))]
    if errs:
        return errs

    if not ID_RE.match(str(spec["id"])):
        errs.append("id must be a lowercase slug (a-z, 0-9, '.', '_', '-'), at most 64 chars")
    if spec.get("parent") is not None and not isinstance(spec["parent"], str):
        errs.append("parent must be null or an experiment id")
    for k in ("question", "hypothesis"):
        if not isinstance(spec[k], str) or not spec[k].strip():
            errs.append(f"{k} must be a non-empty string")

    for k in ("baseline", "evaluator"):
        sec = spec[k]
        if not isinstance(sec["path"], str) or not sec["path"]:
            errs.append(f"{k}.path must be a non-empty string")
        if not (isinstance(sec["hash"], str) and re.fullmatch(r"[0-9a-f]{64}", sec["hash"])):
            errs.append(f"{k}.hash must be a sha256 hex digest (pin it with: python -m hermeslab.experiments pin)")

    permitted, prohibited = spec["permitted_paths"], spec.get("prohibited_paths", [])
    for name, pats in (("permitted_paths", permitted), ("prohibited_paths", prohibited)):
        if not isinstance(pats, list) or not all(isinstance(p, str) and _safe_rel(p) for p in pats):
            errs.append(f"{name} must be a list of relative globs without '..'")
    if isinstance(permitted, list) and not permitted:
        errs.append("permitted_paths must name at least one path the candidate may change")

    m = spec["metrics"]
    if not isinstance(m["primary"], str) or not m["primary"]:
        errs.append("metrics.primary must name a metric")
    if m["direction"] not in ("minimize", "maximize"):
        errs.append("metrics.direction must be 'minimize' or 'maximize'")
    if not isinstance(m.get("secondary", []), list) or not all(isinstance(s, str) for s in m.get("secondary", [])):
        errs.append("metrics.secondary must be a list of metric names")

    gates = spec["gates"]
    if not isinstance(gates, list) or not gates:
        errs.append("gates must be a non-empty list: correctness gates always run before the metric counts")
    else:
        for i, g in enumerate(gates):
            if not (isinstance(g, dict) and set(g) == {"metric", "op", "value"} and isinstance(g["metric"], str)
                    and g["op"] in GATE_OPS and (_num(g["value"]) or isinstance(g["value"], (str, bool)))):
                errs.append(f"gates[{i}] must be {{metric, op in {sorted(GATE_OPS)}, value}}")

    ev = spec["evaluator"]
    cmd = ev["command"]
    if not (isinstance(cmd, list) and cmd and all(isinstance(c, str) for c in cmd)):
        errs.append("evaluator.command must be a non-empty list of strings")
    else:
        joined = " ".join(cmd)
        for ph in ("{candidate}", "{result}"):
            if ph not in joined:
                errs.append(f"evaluator.command must pass {ph}")
        for token in re.findall(r"\{[^}]*\}", joined):
            if token not in PLACEHOLDERS:
                errs.append(f"evaluator.command: unknown placeholder {token}")
    if not (_num(ev["timeout_s"]) and ev["timeout_s"] > 0):
        errs.append("evaluator.timeout_s must be a positive number")
    for k in ("memory_mib", "max_processes"):
        if k in ev and not _pos_int(ev[k]):
            errs.append(f"evaluator.{k} must be a positive integer")

    seeds = spec["seeds"]
    for k in ("search", "reproduction"):
        s = seeds[k]
        if not (isinstance(s, list) and s and all(isinstance(x, int) and not isinstance(x, bool) for x in s)
                and len(set(s)) == len(s)):
            errs.append(f"seeds.{k} must be a non-empty list of distinct integers")
    if not errs and set(seeds["search"]) & set(seeds["reproduction"]):
        errs.append("seeds.reproduction must be fresh: no overlap with seeds.search")

    acc = spec["acceptance"]
    if acc["statistic"] not in ("median", "mean"):
        errs.append("acceptance.statistic must be 'median' or 'mean'")
    if not (_num(acc["min_improvement_pct"]) and acc["min_improvement_pct"] >= 0):
        errs.append("acceptance.min_improvement_pct must be a number >= 0")

    b = spec["budget"]
    for k in ("iterations", "evaluations"):
        if not _pos_int(b[k]):
            errs.append(f"budget.{k} must be a positive integer")
    if not (_num(b["wall_s"]) and b["wall_s"] > 0):
        errs.append("budget.wall_s must be a positive number")
    if not (isinstance(b["inference_requests"], int) and not isinstance(b["inference_requests"], bool)
            and b["inference_requests"] >= 0):
        errs.append("budget.inference_requests must be an integer >= 0")
    if not errs:
        need = 2 * len(seeds["search"]) + 2 * len(seeds["reproduction"])
        if b["evaluations"] < need:
            errs.append(f"budget.evaluations must cover baseline, one candidate and reproduction (>= {need})")

    if spec["search"] not in SEARCH_STRATEGIES:
        errs.append(f"search must be one of {SEARCH_STRATEGIES} in v1")

    st = spec["stop"]
    if not _pos_int(st["max_consecutive_crashes"]):
        errs.append("stop.max_consecutive_crashes must be a positive integer")
    if st.get("target") is not None and not _num(st["target"]):
        errs.append("stop.target must be null or a number")
    if st.get("on_scope_violation", "stop") not in ("stop", "continue"):
        errs.append("stop.on_scope_violation must be 'stop' or 'continue'")

    r = spec["retention"]
    if r["candidate_trees"] not in ("kept", "all", "none"):
        errs.append("retention.candidate_trees must be 'kept', 'all' or 'none'")
    if r["receipts"] != "all":
        errs.append("retention.receipts must be 'all' (receipts are never discarded)")
    return errs


def resolve(spec, spec_dir):
    """Validated spec plus absolute paths. Checks the evaluator lies outside the candidate's write scope."""
    errs = validate(spec)
    if errs:
        raise SpecError(errs)
    spec_dir = Path(spec_dir).resolve()
    baseline = (spec_dir / spec["baseline"]["path"]).resolve()
    evaluator = (spec_dir / spec["evaluator"]["path"]).resolve()
    if not baseline.is_dir():
        errs.append(f"baseline.path {baseline} is not a directory")
    if not evaluator.is_dir():
        errs.append(f"evaluator.path {evaluator} is not a directory")
    if baseline == evaluator or baseline in evaluator.parents or evaluator in baseline.parents:
        errs.append("evaluator.path must not overlap the baseline tree (the candidate's write scope)")
    if errs:
        raise SpecError(errs)
    return {"spec": spec, "spec_hash": hashing.json_hash(spec), "spec_dir": spec_dir,
            "baseline_dir": baseline, "evaluator_dir": evaluator}


def load(path):
    path = Path(path)
    try:
        spec = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise SpecError([f"cannot read {path}: {e}"]) from None
    return resolve(spec, path.parent)


def gate_results(gates, metrics):
    """[{metric, op, value, actual, passed}] for one evaluation. A missing or mistyped metric fails its gate."""
    out = []
    for g in gates:
        actual = metrics.get(g["metric"]) if isinstance(metrics, dict) else None
        try:
            expected = g["value"]
            compatible = (_num(actual) and _num(expected)) or (
                type(actual) is type(expected) and isinstance(expected, (bool, str)))
            ok = compatible and bool(GATE_OPS[g["op"]](actual, expected))
        except TypeError:
            ok = False
        out.append({**g, "actual": actual, "passed": ok})
    return out
