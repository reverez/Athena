"""Show or clear the machine-wide inference recovery barrier or stale lease.

A supervised run writes the barrier when it cannot prove its cleanup. While it exists, hermeslab.lease.acquire()
refuses, so no session, benchmark or experiment can start inference. Inspect the machine first (Task Manager or
`hermeslab status`), end any leftover process yourself, then clear. Clearing refuses while a process recorded in
the barrier, any inference engine, or a port from the interrupted run is still in use. This script
does not start inference or terminate processes.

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
    try:
        status = lease.inspect()
        if not status["barrier"] and not status["stale"]:
            print("no recovery barrier or stale lease")
            return 0
        print(json.dumps(status, indent=2, default=str))
        if not a.clear:
            return 1
        cleared = lease.clear_recovery() if status["barrier"] else lease.clear_stale()
        if cleared is None:
            print("refused: authority changed or could not be verified")
            return 2
    except (OSError, RuntimeError, ValueError) as e:
        print(f"refused: {e}")
        return 2
    print("inference recovery cleared")
    return 0


if __name__ == "__main__":
    sys.exit(main())
