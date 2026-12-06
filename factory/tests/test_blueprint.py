"""Render the python-cli blueprint into scratch space and run its own checks there (offline)."""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from factory import blueprint
from factory.tests import NoNetwork

TIMEOUT = 180


def clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    return env


class Render(NoNetwork):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="factory-blueprint-")
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "word-stats"

    def test_available_and_manifest(self):
        self.assertIn("python-cli", blueprint.available())
        m = blueprint.manifest("python-cli")
        self.assertEqual((m["network"], m["third_party_dependencies"]), (False, []))

    def test_rendered_tree(self):
        written = blueprint.render("python-cli", self.dest, name="word-stats", description="Count words")
        rel = sorted(p.relative_to(self.dest).as_posix() for p in written)
        self.assertEqual(rel, [".gitignore", "README.md", "pyproject.toml", "scripts/check.py",
                               "tests/__init__.py", "tests/test_cli.py", "tests/test_core.py",
                               "word_stats/__init__.py", "word_stats/__main__.py", "word_stats/cli.py",
                               "word_stats/core.py"])
        for p in written:
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("{{", text, p)
            if p.suffix == ".py":
                ast.parse(text, filename=str(p))
        pyproject = (self.dest / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('dependencies = []', pyproject)
        self.assertIn('word-stats = "word_stats.cli:main"', pyproject)

    def test_only_standard_library_imports(self):
        written = blueprint.render("python-cli", self.dest, name="word-stats")
        stdlib = set(sys.stdlib_module_names) | {"word_stats"}
        for p in written:
            if p.suffix != ".py":
                continue
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module]
                for n in names:
                    self.assertIn(n.split(".")[0], stdlib, f"{p.name} imports {n}")

    def test_refuses_bad_input(self):
        for kw in ({"name": "Bad_Name"}, {"name": "x", "package": "class"}, {"name": "tests"},
                   {"name": "ok", "description": 'has "quote"'}):
            with self.subTest(kw=kw), self.assertRaises(blueprint.BlueprintError):
                blueprint.render("python-cli", self.dest, **kw)
        with self.assertRaises(blueprint.BlueprintError):
            blueprint.render("no-such-blueprint", self.dest, name="x")
        self.dest.mkdir()
        (self.dest / "keep.txt").write_text("existing", encoding="utf-8")
        with self.assertRaisesRegex(blueprint.BlueprintError, "not an empty directory"):
            blueprint.render("python-cli", self.dest, name="word-stats")
        self.assertEqual([p.name for p in self.dest.iterdir()], ["keep.txt"])


    def test_rejects_standard_library_and_windows_device_names_before_rendering(self):
        names = ({"name": "json"}, {"name": "tool", "package": "argparse"},
                 {"name": "con", "package": "tool"}, {"name": "tool", "package": "lpt9"})
        for name in names:
            with self.subTest(name=name), self.assertRaisesRegex(blueprint.BlueprintError,
                                                                "standard-library|Windows device"):
                blueprint.render("python-cli", self.dest, **name)
            self.assertFalse(self.dest.exists())


class ScratchSmoke(unittest.TestCase):
    """Clean scratch build: render, run the generated quality gate and the program, all offline."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="factory-smoke-")
        cls.dest = Path(cls.tmp.name) / "word-stats"
        blueprint.render("python-cli", cls.dest, name="word-stats", description="Count words")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_py(self, *args, stdin=None):
        return subprocess.run([sys.executable, *args], cwd=self.dest, input=stdin, capture_output=True,
                              text=True, encoding="utf-8", env=clean_env(), timeout=TIMEOUT)

    def test_generated_check_passes(self):
        r = self.run_py("-B", "scripts/check.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("CHECK PASSED", r.stdout)
        self.assertIn("Ran 10 tests", r.stderr)

    def test_program_runs(self):
        r = self.run_py("-B", "-m", "word_stats", "stats", "--json", stdin="alpha beta\ngamma\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [{"file": "-", "lines": 2, "words": 3, "chars": 17}])
        r = self.run_py("-B", "-m", "word_stats", "stats", "missing.txt")
        self.assertEqual(r.returncode, 1)
        r = self.run_py("-B", "-m", "word_stats", "bogus")
        self.assertEqual(r.returncode, 2)

    def test_check_leaves_no_bytecode(self):
        r = self.run_py("-B", "scripts/check.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        stray = [p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*")
                 if p.suffix == ".pyc" or p.name == "__pycache__"]
        self.assertEqual(stray, [])

if __name__ == "__main__":
    unittest.main()
