"""Offline experiment tooling. Nothing here runs a proposer, an evaluator or inference.

  python -m hermeslab.experiments validate SPEC.json     check the spec and its pins against the files
  python -m hermeslab.experiments pin DIR                print the tree hash to pin a baseline or evaluator
  python -m hermeslab.experiments verify RUN_DIR         check a ledger's hash chain; print its decision digest
"""
import argparse
import json
import sys

from . import hashing, ledger, spec


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m hermeslab.experiments", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate").add_argument("spec")
    sub.add_parser("pin").add_argument("dir")
    sub.add_parser("verify").add_argument("run_dir")
    a = ap.parse_args(argv)
    if a.cmd == "pin":
        print(hashing.tree_hash(a.dir))
        return 0
    if a.cmd == "validate":
        try:
            r = spec.load(a.spec)
        except spec.SpecError as e:
            print("\n".join(f"ERROR {x}" for x in e.errors))
            return 1
        problems = []
        for key, d in (("baseline", r["baseline_dir"]), ("evaluator", r["evaluator_dir"])):
            h = hashing.tree_hash(d)
            if h != r["spec"][key]["hash"]:
                problems.append(f"{key} tree hash {h} does not match pin {r['spec'][key]['hash']}")
        print("\n".join(f"ERROR {x}" for x in problems) or f"OK {r['spec']['id']} spec_hash={r['spec_hash']}")
        return 1 if problems else 0
    path = f"{a.run_dir}/ledger.jsonl"
    status = ledger.verify_status(path)
    problems = status["problems"]
    records, _ = ledger._read(path) if not problems or "torn" in problems[-1] else ([], b"")
    print(json.dumps({"ledger": path, "ok": not problems, "integrity": status["integrity"], "problems": problems,
                      "records": len(records),
                      "decision_digest": ledger.decision_digest(records) if records else None}, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
