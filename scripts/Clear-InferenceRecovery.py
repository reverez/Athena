"""Show or clear the inference recovery barrier (state/recovery-required.json).

A supervised run or the session daemon writes the barrier when it cannot prove its cleanup. While it exists,
hermeslab.lease.acquire() refuses, so no session, benchmark or experiment can start inference, and `hermeslab start`
refuses with these steps. Inspect first (this script without --clear), end any leftover process yourself, then
clear with the token shown. Clearing refuses while a recorded owner, any inference engine, a live lease holder, a
live session daemon or engine process is running, or the session port is busy. Nothing is terminated here.

Run: python -B scripts/Clear-InferenceRecovery.py                                   (inspect)
     python -B scripts/Clear-InferenceRecovery.py --clear --inspected <token>       (clear after inspection)
Exit: 0 no barrier / cleared, 1 barrier present (inspect), 2 clear refused.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import recovery  # noqa: E402
from hermeslab.paths import DEFAULT_PORT  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--inspected", help="the token shown by the inspection (the barrier's created time)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = ap.parse_args(argv)
    info = recovery.inspect(port=a.port)
    if not info["present"]:
        print("no recovery barrier")
        return 0
    print(json.dumps(info, indent=2, default=str))
    print()
    print(recovery.instructions(info))
    if not a.clear:
        return 1
    if not a.inspected:
        print("refused: --clear needs --inspected <token> from the inspection above")
        return 2
    try:
        cleared = recovery.clear(a.inspected, port=a.port)
    except recovery.ClearRefused as e:
        print(f"refused: {e}")
        return 2
    print(f"cleared at {cleared['cleared']}; record kept next to the lease")
    return 0


if __name__ == "__main__":
    sys.exit(main())
