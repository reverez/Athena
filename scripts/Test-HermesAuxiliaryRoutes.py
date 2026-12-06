"""Every auxiliary task the installed Hermes can route is pinned to the local model (#63).

Fixture cases always run. The installed-Hermes gate reads the managed Hermes sources statically (no import, no
model). It fails if any auxiliary task would be left on provider "auto", if any possibly task-bearing source could
not be read or parsed (incomplete scan), or if the managed install is ambiguous or not a Hermes source tree. Only
the absence of any managed install (CI) is reported as SKIPPED, never as a pass. Run it after every Hermes install
or upgrade, before the upgraded Hermes is used:

    python -B scripts/Test-HermesAuxiliaryRoutes.py [--workspace <Hermes workspace>]

Scope: static configuration coverage only. Plugin tasks registered at runtime and dynamically built task names are
not discovered, and route pinning is not network egress enforcement (#11).
"""
import argparse
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hermeslab import hermes  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        failures.append(name)


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    return False


def fixture(root: Path, extra_call=""):
    (root / "hermes_cli").mkdir(parents=True)
    (root / "agent").mkdir()
    (root / "hermes_cli" / "config_defaults.py").write_text(
        'def _aux(t, **k):\n    return {"timeout": t, **k}\n\n'
        'DEFAULT_CONFIG = {"auxiliary": {"transient_retries": 2, "stream_only_base_urls": [],\n'
        '                                "vision": _aux(1), "review": {"provider": "auto"}}}\n', encoding="utf-8")
    (root / "hermes_cli" / "main_provider_setup.py").write_text(
        '_AUX_TASKS: list[tuple[str, str, str]] = [("curator", "Curator", "skill review")]\n', encoding="utf-8")
    (root / "agent" / "calls.py").write_text(
        '"""Mentions aux_task="docstring_only" in prose, which is not a call."""\n'
        'def go(call, hook):\n'
        '    call(task="vision")\n'
        '    hook(aux_task="cache_warm")\n'
        '    call(task="__reset__")\n'
        f'    {extra_call or "pass"}\n', encoding="utf-8")
    (root / "agent" / "broken.py").write_text("def (:\n", encoding="utf-8")  # names no task: not a coverage gap


def installed_gate(workspace: Path):
    """The installed-Hermes gate: True only for a complete scan with every task pinned; prints why otherwise."""
    try:
        tasks = hermes.installed_auxiliary_tasks(workspace)
    except (hermes.IncompleteAuxiliaryScan, FileNotFoundError) as e:
        print(f"  installed gate: {type(e).__name__}: {e}")
        return False
    missing = sorted(tasks - set(hermes.AUXILIARY_ROUTES))
    if missing:
        print(f"  installed gate: unrouted: {missing}")
        return False
    print(f"  installed gate: all {len(tasks)} auxiliary tasks pinned, scan complete")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", help="Hermes source tree (default: the managed install of this checkout)")
    a = ap.parse_args(argv)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ws"
        fixture(root)
        found = hermes.installed_auxiliary_tasks(root)
        check("defaults, registry and call sites are all discovered",
              found == {"vision", "review", "curator", "cache_warm"}, sorted(found))
        check("settings, docstrings and __sentinel__ names are not tasks",
              not found & {"transient_retries", "stream_only_base_urls", "docstring_only", "__reset__"}, sorted(found))
        check("an unparseable file that names no task does not make the scan incomplete",
              hermes.scan_auxiliary_tasks(root)["incomplete"] == [])
        check("a fixture covered by the routes has nothing unrouted", hermes.unrouted_auxiliary_tasks(root) == [])

        upgraded = Path(tmp) / "upgraded"
        fixture(upgraded, extra_call='call(task="brand_new_task")')
        check("a task added by an upgrade is reported as unrouted",
              hermes.unrouted_auxiliary_tasks(upgraded) == ["brand_new_task"], hermes.unrouted_auxiliary_tasks(upgraded))

        gap = Path(tmp) / "gap"
        fixture(gap)
        (gap / "agent" / "half_upgraded.py").write_text('call(task="hidden_task"\n', encoding="utf-8")
        (gap / "agent" / "binary.py").write_bytes(b"\xff\xfe\x00task=\x81")
        scan = hermes.scan_auxiliary_tasks(gap)
        check("malformed or unreadable sources make the scan incomplete",
              sorted(p for p, _ in scan["incomplete"]) == ["agent/binary.py", "agent/half_upgraded.py"],
              scan["incomplete"])
        check("an incomplete scan cannot report full coverage",
              raises(lambda: hermes.unrouted_auxiliary_tasks(gap), hermes.IncompleteAuxiliaryScan))
        check("a directory that is not a Hermes source tree is refused",
              raises(lambda: hermes.installed_auxiliary_tasks(Path(tmp) / "missing"), FileNotFoundError))
        check("the installed gate fails on an incomplete scan", installed_gate(gap) is False)
        check("the installed gate fails on a tree that is not Hermes", installed_gate(Path(tmp) / "missing") is False)
        check("the installed gate fails on an unrouted task", installed_gate(upgraded) is False)
        check("the installed gate passes a complete, covered scan", installed_gate(root) is True)

    check("routes are unique", len(set(hermes.AUXILIARY_ROUTES)) == len(hermes.AUXILIARY_ROUTES))

    workspace = Path(a.workspace) if a.workspace else None
    if workspace is None:
        installs = hermes.managed_hermes_pythons()
        if not installs:
            print("SKIPPED installed Hermes route coverage: no managed Hermes install (expected in CI)")
        elif len(installs) > 1:
            check("exactly one managed Hermes install", False, [str(p) for p in installs])
        else:
            workspace = installs[0].parents[2] / "workspace"
    if workspace is not None:
        check("installed Hermes: complete scan and every auxiliary task pinned to the local model",
              installed_gate(workspace))
        try:
            stale = sorted(set(hermes.AUXILIARY_ROUTES) - hermes.installed_auxiliary_tasks(workspace))
        except (hermes.IncompleteAuxiliaryScan, FileNotFoundError):
            stale = []
        if stale:
            print(f"NOTE routes not used by the installed Hermes (harmless; review on upgrade): {stale}")

    print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
