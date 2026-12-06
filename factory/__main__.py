"""Software factory command line (offline; never touches state/, engines or the network).

    python -m factory pin                         Spec Kit pin, licence and local availability
    python -m factory map FEATURE_DIR [options]   spec/plan/tasks -> task draft JSON (stdout or --out)
    python -m factory assess FEATURE_DIR          lightweight-vs-comprehensive and size estimate
    python -m factory blueprint NAME DEST --name N  render a project blueprint into an empty folder
    python -m factory templates DEST              copy the lightweight spec/plan/tasks templates
    python -m factory pilot-prepare PILOT DEST    starting project for a held-out pilot (public files only)
    python -m factory pilot-report --stage-a A --stage-b B  read-only scorecard of a pilot run
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from . import blueprint, mapping, pilot, speckit

TEMPLATES = Path(__file__).with_name("templates")


def _dump(obj, out):
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def cmd_pin(a):
    _dump({"pin": speckit.load_pin(), "local_specify": speckit.local_specify()}, None)
    return 0


def cmd_map(a):
    feature = speckit.read_feature(a.feature)
    try:
        draft = mapping.to_draft(feature, accept=a.accept or (), mode=a.mode, include_done=a.include_done,
                                 self_check=a.self_check, allow_unresolved=a.allow_unresolved,
                                 max_agent_turns=a.max_turns)
    except mapping.MappingError as e:
        print(f"map: {e}", file=sys.stderr)
        return 1
    _dump(draft, a.out)
    return 0


def cmd_assess(a):
    _dump(mapping.assess_overhead(speckit.read_feature(a.feature), context_tokens=a.context), None)
    return 0


def cmd_blueprint(a):
    if a.list:
        _dump({n: blueprint.manifest(n) for n in blueprint.available()}, None)
        return 0
    if not (a.blueprint and a.dest and a.name):
        print("blueprint: NAME DEST and --name are required (or use --list)", file=sys.stderr)
        return 2
    try:
        written = blueprint.render(a.blueprint, a.dest, name=a.name, package=a.package,
                                   description=a.description)
    except blueprint.BlueprintError as e:
        print(f"blueprint: {e}", file=sys.stderr)
        return 1
    print(f"rendered {a.blueprint} into {Path(a.dest).resolve()} ({len(written)} files); "
          f"check it with: python -B scripts/check.py")
    return 0


def cmd_templates(a):
    dest = Path(a.dest)
    if dest.exists() and any(dest.iterdir()):
        print(f"templates: {dest} is not empty", file=sys.stderr)
        return 1
    dest.mkdir(parents=True, exist_ok=True)
    for p in sorted(TEMPLATES.glob("*.md")):
        shutil.copyfile(p, dest / p.name)
    print(f"copied {', '.join(p.name for p in sorted(TEMPLATES.glob('*.md')))} to {dest.resolve()}")
    return 0


def cmd_pilot_prepare(a):
    try:
        written = pilot.prepare(a.pilot, a.dest)
    except (pilot.PilotError, blueprint.BlueprintError) as e:
        print(f"pilot-prepare: {e}", file=sys.stderr)
        return 1
    print(f"prepared pilot {a.pilot} in {Path(a.dest).resolve()} ({len(written)} files; held-out checks not copied)")
    return 0


def cmd_pilot_report(a):
    try:
        if a.stage_b:
            card = pilot.combined(a.stage_a, a.stage_b, operator_log=a.operator_log, verifier=a.verifier,
                                  spec_folder=a.spec_folder)
        elif a.task_folder:
            card = pilot.scorecard(a.task_folder, operator_log=a.operator_log, verifier=a.verifier)
        else:
            print("pilot-report: give TASK_FOLDER, or --stage-b (with --stage-a) for a whole pilot run",
                  file=sys.stderr)
            return 2
    except (pilot.PilotError, OSError, ValueError) as e:
        print(f"pilot-report: {e}", file=sys.stderr)
        return 1
    _dump(card, a.out)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="python -m factory", description="Athena software factory (offline)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pin", help="show the Spec Kit pin and whether specify is on PATH").set_defaults(func=cmd_pin)
    m = sub.add_parser("map", help="map a Spec Kit feature directory to a task draft")
    m.add_argument("feature")
    m.add_argument("--accept", action="append", help="extra acceptance command")
    m.add_argument("--mode", choices=("plan", "supervised", "autonomous"), default="supervised")
    m.add_argument("--include-done", action="store_true", help="also map tasks already ticked [x]")
    m.add_argument("--self-check", action="store_true", help="append the runtime's opt-in self-check steps")
    m.add_argument("--allow-unresolved", action="store_true", help="map despite [NEEDS CLARIFICATION] markers")
    m.add_argument("--max-turns", type=int, default=14)
    m.add_argument("--out", help="write the draft here instead of stdout")
    m.set_defaults(func=cmd_map)
    s = sub.add_parser("assess", help="lightweight-vs-comprehensive signals and size estimate")
    s.add_argument("feature")
    s.add_argument("--context", type=int, default=65536, help="context window in tokens")
    s.set_defaults(func=cmd_assess)
    b = sub.add_parser("blueprint", help="render a project blueprint")
    b.add_argument("blueprint", nargs="?")
    b.add_argument("dest", nargs="?")
    b.add_argument("--name")
    b.add_argument("--package")
    b.add_argument("--description")
    b.add_argument("--list", action="store_true")
    b.set_defaults(func=cmd_blueprint)
    t = sub.add_parser("templates", help="copy the lightweight spec/plan/tasks templates")
    t.add_argument("dest")
    t.set_defaults(func=cmd_templates)
    pp = sub.add_parser("pilot-prepare", help="render a held-out pilot's starting project (public files only)")
    pp.add_argument("pilot")
    pp.add_argument("dest")
    pp.set_defaults(func=cmd_pilot_prepare)
    pr = sub.add_parser("pilot-report", help="read-only scorecard of a pilot task folder")
    pr.add_argument("task_folder", nargs="?", help="one state/tasks/<id> folder (only read)")
    pr.add_argument("--stage-a", help="specification task folder of a pilot run")
    pr.add_argument("--stage-b", help="build task folder of a pilot run (submitted with --draft)")
    pr.add_argument("--spec-folder", default=pilot.DEFAULT_SPEC_FOLDER, help="Spec Kit folder stage A must deliver")
    pr.add_argument("--verifier", help="pinned verifier copy to recheck (default: the runtime's held-out path)")
    pr.add_argument("--operator-log", help="JSON list of manual interventions [{utc, kind, note}]")
    pr.add_argument("--out", help="write the scorecard here instead of stdout")
    pr.set_defaults(func=cmd_pilot_report)
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Spec Kit documents often carry emoji; Windows consoles are cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except (FileNotFoundError, speckit.SpecParseError) as e:
        print(f"{a.cmd}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
