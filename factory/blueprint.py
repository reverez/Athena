"""Render a project blueprint (factory/blueprints/<name>) into a new, empty directory.

Templates use ``{{variable}}`` placeholders; files ending in ``.tmpl`` lose that suffix, a path segment
``__package__`` becomes the package name and ``gitignore.tmpl`` becomes ``.gitignore``. Rendering is
pure file copying: no network, no installs, no commands run.
"""
import json
import keyword
import re
import sys
from pathlib import Path

BLUEPRINTS = Path(__file__).with_name("blueprints")
VAR_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
NAME_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
DEVICE_RE = re.compile(r"con|prn|aux|nul|com[1-9\u00b9\u00b2\u00b3]|lpt[1-9\u00b9\u00b2\u00b3]")
STDLIB_NAMES = {module.casefold() for module in sys.stdlib_module_names}


class BlueprintError(ValueError):
    pass


def available():
    return sorted(p.name for p in BLUEPRINTS.iterdir() if (p / "blueprint.json").is_file())


def manifest(name):
    path = BLUEPRINTS / name / "blueprint.json"
    if not path.is_file():
        raise BlueprintError(f"unknown blueprint {name!r}; available: {', '.join(available())}")
    return json.loads(path.read_text(encoding="utf-8"))


def variables(name, package=None, description=None):
    if not NAME_RE.fullmatch(name or ""):
        raise BlueprintError(f"name {name!r} must be lowercase letters/digits separated by single hyphens")
    package = package or name.replace("-", "_")
    if not package.isidentifier() or keyword.iskeyword(package) or package != package.lower():
        raise BlueprintError(f"package {package!r} is not a valid lowercase Python identifier")
    if DEVICE_RE.fullmatch(name) or DEVICE_RE.fullmatch(package):
        raise BlueprintError("project and package names must not be reserved Windows device names")
    if package.casefold() in STDLIB_NAMES:
        raise BlueprintError(f"package name {package!r} would shadow a standard-library module")
    if package in ("test", "tests", "scripts", "factory", "hermeslab"):
        raise BlueprintError(f"package name {package!r} would shadow a project or test directory")
    description = (description or f"{name} command-line tool").replace("\n", " ").strip()
    if '"' in description or "\\" in description or "{{" in description:
        raise BlueprintError("description may not contain double quotes, backslashes or '{{'")
    return {"name": name, "package": package, "description": description}


def _target(rel, values):
    parts = [values["package"] if p == "__package__" else p for p in rel.parts]
    if parts[-1] == "gitignore.tmpl":
        parts[-1] = ".gitignore"
    elif parts[-1].endswith(".tmpl"):
        parts[-1] = parts[-1][:-len(".tmpl")]
    return Path(*parts)


def render(blueprint, dest, **kw):
    """Render ``blueprint`` into ``dest`` (created; must not exist or be empty). Returns written paths."""
    src = BLUEPRINTS / blueprint
    manifest(blueprint)
    values = variables(**kw)
    dest = Path(dest)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise BlueprintError(f"destination {dest} exists and is not an empty directory")
    written = []
    for path in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = path.relative_to(src)
        if rel.name == "blueprint.json" or "__pycache__" in rel.parts:
            continue
        text = path.read_text(encoding="utf-8")
        missing = sorted(set(VAR_RE.findall(text)) - set(values))
        if missing:
            raise BlueprintError(f"{rel}: unknown template variables {missing}")
        out = dest / _target(rel, values)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(VAR_RE.sub(lambda m: values[m.group(1)], text), encoding="utf-8", newline="\n")
        written.append(out)
    return written
