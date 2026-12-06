"""Show or clear the inference recovery barrier (state/recovery-required.json).

A supervised run writes the barrier when it cannot prove its cleanup. While it exists, hermeslab.lease.acquire()
refuses, so no session, benchmark or experiment can start inference. Inspect the machine first (Task Manager or
`hermeslab status`), end any leftover process yourself, then clear. Clearing refuses while a process recorded in
the barrier, or any inference engine, is still running. No inference, no process is terminated by this script.

Run: python -B scripts/Clear-InferenceRecovery.py            (show)
     python -B scripts/Clear-InferenceRecovery.py --clear    (clear after inspection)
Exit: 0 no barrier / cleared, 1 barrier present (show), 2 clear refused.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import lease  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--clear", action="store_true")
    a = ap.parse_args(argv)
    marker = lease.recovery_required()
    if marker is None:
        print("no recovery barrier")
        return 0
    print(json.dumps(marker, indent=2, default=str))
    if not a.clear:
        return 1
    try:
        cleared = lease.clear_recovery()
    except RuntimeError as e:
        print(f"refused: {e}")
        return 2
    print(f"cleared at {cleared['cleared']}; record kept next to the lease")
    return 0


if __name__ == "__main__":
    sys.exit(main())
