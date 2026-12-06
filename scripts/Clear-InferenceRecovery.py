"""Inspect the machine-wide inference recovery state and clear a verified record."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import recovery  # noqa: E402
from hermeslab.paths import DEFAULT_PORT  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--inspected", help="the token shown by the recovery inspection")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        info = recovery.inspect(port=args.port)
        if not info["present"]:
            print("no recovery barrier or stale lease")
            return 0
        print(json.dumps(info, indent=2))
        print(recovery.instructions(info))
        if not args.clear:
            return 1
        if recovery.clear(args.inspected, port=args.port) is None:
            print("refused: recovery state changed")
            return 2
    except (OSError, RuntimeError, TypeError, ValueError) as e:
        print(f"refused: {e}")
        return 2
    print("inference recovery cleared")
    return 0


if __name__ == "__main__":
    sys.exit(main())
