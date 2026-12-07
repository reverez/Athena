"""Build, or check, the reviewed inputs of the D1 pilot pack `d1-schema-index` from Git. Offline; runs nothing.

    python benchmarks/selfdev_pilot_packs/d1_schema_index/build.py --repo . [--write]

Without --write it regenerates every input in memory and fails if a committed file differs. The source manifest
comes from the same Git capture the pilot uses (selfdev_git_export.export.capture) at the pack's base commit.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for extra in (ROOT, ROOT / "benchmarks/selfdev_git_export", ROOT / "benchmarks/selfdev_taskpack"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from export import capture  # noqa: E402
from taskpack import SCHEMA, pack_digest  # noqa: E402
from draft import build_reviewed_draft  # noqa: E402

BASE_SHA = "e8ee0dfeef9fb16cf2bf74567edc8adca26964b4"    # integration/selfdev-candidate checkpoint
STABLE_SHA = "9a3f14d2f4410e9d78ac2e21cd363797e36fd835"  # main the candidate is built on
WRITABLE = ["docs/runtime-interfaces.md"]
SOURCE = sorted([
    "benchmarks/isolation_probes/exp12.py",
    "benchmarks/selfdev_git_export/export.py",
    "benchmarks/selfdev_pipeline/pilot.py",
    "benchmarks/selfdev_pipeline/pipeline.py",
    "benchmarks/selfdev_settlement/settlement.py",
    "benchmarks/selfdev_taskpack/taskpack.py",
    "docs/runtime-interfaces.md",
    "factory/scope_audit.py",
    "factory/scope_history.py",   # no identifiers: the agent must read, not guess from names
    "factory/scope_inspect.py",
    "factory/scope_plan.py",
    "factory/scope_receipts.py",
    "factory/scope_task.py",      # no identifiers
    "hermeslab/experiments/ledger.py",  # hermeslab.* identifiers: excluded by the objective
    "hermeslab/experiments/spec.py",    # hermeslab.* identifiers: excluded by the objective
])
CHECK_ID = "schema-section-present"
REGISTRY = {CHECK_ID: [
    "python", "-B", "-c",
    "import pathlib,sys; t=pathlib.Path('docs/runtime-interfaces.md').read_text(encoding='utf-8'); "
    "sys.exit(0 if t.splitlines().count('## Receipt schema identifiers') == 1 else 1)"]}
OBJECTIVE = (
    "In docs/runtime-interfaces.md, add one new section at the very end of the file, headed exactly "
    "'## Receipt schema identifiers'. Under the heading write one short introductory sentence, then one Markdown "
    "table, and nothing after the table. Every table line starts with '|'; the header row is "
    "'| Identifier | Defined in | Purpose |' and the next line is a separator such as '|---|---|---|'. Add exactly "
    "one row for every schema identifier in the provided source files: a string literal that begins with "
    "'athena.' and is used as the schema value of a receipt or record. In each row put the identifier in one "
    "backtick code span, the repository-relative path of the file that defines it, with forward slashes, in one "
    "backtick code span, and as the purpose one plain sentence of at least three words and at most 200 "
    "characters, without '|', links or code blocks and without repeating the identifier, saying what that receipt "
    "or record holds, taken from the defining code. Do not change, reorder or remove any existing text of the "
    "document.")
EXCLUSIONS = [
    "Identifiers that begin with 'hermeslab.' are out of scope.",
    "Edit no file other than docs/runtime-interfaces.md, and create no new files.",
    "No external links and no claims of live validation or measured results.",
    "Describe only what the defining code shows; do not invent verification steps or guarantees.",
]
BUDGET = {"target_minutes": 20, "hard_minutes": 30, "attempts": 1, "attended": True, "network": False,
          "apply_to_source": False}
MAX_AGENT_TURNS = 10
REVIEWER_ID = "lead-self-review"  # replace with the independent reviewer's id before the owner go


def dump(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def build(repo, git="git"):
    exported = capture(repo, git, BASE_SHA, SOURCE)
    pack = {"schema": SCHEMA, "issue": 28, "milestone": "m1", "claim": "lead-selfdev-pilot-d1",
            "base_sha": BASE_SHA, "stable_sha": STABLE_SHA, "lane": "D1", "objective": OBJECTIVE,
            "exclusions": EXCLUSIONS, "source_sha256": exported["source_sha256"], "writable_paths": WRITABLE,
            "public_check_ids": [CHECK_ID], "budget": BUDGET}
    pack_sha256 = pack_digest(pack)
    verifier = (HERE / "verifier" / "checks.py").read_bytes()
    private = {"manifest_sha256": pack_sha256, "evaluator_sha256": hashlib.sha256(verifier).hexdigest(),
               "reviewer_id": REVIEWER_ID}
    policy = {"source_paths": SOURCE, "writable_paths": WRITABLE, "check_ids": [CHECK_ID],
              "max_agent_turns": MAX_AGENT_TURNS}
    registry_sha256 = pack_digest(REGISTRY)
    reviewed = build_reviewed_draft(
        pack, exported["files"], expected_pack_sha256=pack_sha256, allowed_source_paths=SOURCE,
        allowed_writable_paths=WRITABLE, allowed_check_ids=[CHECK_ID], private_reference=private,
        check_registry=REGISTRY, expected_registry_sha256=registry_sha256, max_agent_turns=MAX_AGENT_TURNS)
    pins = {"pack_sha256": pack_sha256, "registry_sha256": registry_sha256,
            "evaluator_sha256": private["evaluator_sha256"], "draft_sha256": reviewed["draft_sha256"],
            "source_receipt_sha256": exported["receipt_sha256"], "base_sha": BASE_SHA}
    return {"pack.json": dump(pack), "policy.json": dump(policy), "registry.json": dump(REGISTRY),
            "private_reference.json": dump(private), "pins.json": dump(pins)}, exported


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--git", default="git")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    git = args.git if Path(args.git).is_absolute() else shutil.which(args.git)
    outputs, _ = build(str(Path(args.repo).resolve()), git)
    stale = []
    for name, data in outputs.items():
        path = HERE / name
        if args.write:
            path.write_bytes(data)
        elif not path.is_file() or path.read_bytes() != data:
            stale.append(name)
    if stale:
        print("stale:", ", ".join(stale))
        return 1
    print(outputs["pins.json"].decode("ascii"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
