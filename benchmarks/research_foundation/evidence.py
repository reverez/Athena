"""Compatibility entry point for the original research fixture tests and CLI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hermeslab.research.evidence import SCHEMA, validate, render_summary, strict_object, reject_constant, main

if __name__ == "__main__":
    raise SystemExit(main())
