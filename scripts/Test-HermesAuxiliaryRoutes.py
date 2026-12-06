"""Every auxiliary task the installed Hermes can route is pinned to the local model (#63).

Fixture cases always run. The installed-Hermes check reads the managed Hermes sources statically (no import, no
model) and fails if any auxiliary task would be left on provider "auto"; without an installed Hermes (CI) it is
reported as SKIPPED, never as a pass. Run it after every Hermes install or upgrade:

    python -B scripts/Test-HermesAuxiliaryRoutes.py [--workspace <Hermes workspace>]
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
    (root / "agent" / "broken.py").write_text("def (:\n", encoding="utf-8")  # unparseable files are skipped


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
        check("a fixture covered by the routes has nothing unrouted", hermes.unrouted_auxiliary_tasks(root) == [])

        upgraded = Path(tmp) / "upgraded"
        fixture(upgraded, extra_call='call(task="brand_new_task")')
        check("a task added by an upgrade is reported as unrouted",
              hermes.unrouted_auxiliary_tasks(upgraded) == ["brand_new_task"], hermes.unrouted_auxiliary_tasks(upgraded))
        try:
            hermes.installed_auxiliary_tasks(Path(tmp) / "missing")
            refused = False
        except FileNotFoundError:
            refused = True
        check("a directory that is not a Hermes source tree is refused", refused)

    check("routes are unique", len(set(hermes.AUXILIARY_ROUTES)) == len(hermes.AUXILIARY_ROUTES))

    try:
        workspace = Path(a.workspace) if a.workspace else hermes.hermes_workspace()
    except RuntimeError as e:
        workspace = None
        print(f"SKIPPED installed Hermes route coverage: {e}")
    if workspace is not None:
        tasks = hermes.installed_auxiliary_tasks(workspace)
        missing = hermes.unrouted_auxiliary_tasks(workspace)
        check(f"installed Hermes: all {len(tasks)} auxiliary tasks are pinned to the local model", not missing,
              f"unrouted: {missing}")
        stale = sorted(set(hermes.AUXILIARY_ROUTES) - tasks)
        if stale:
            print(f"NOTE routes not used by the installed Hermes (harmless; review on upgrade): {stale}")

    print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
