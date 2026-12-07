"""Real Git-object contract tests in synthetic temporary repositories only."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from export import ExportError, capture


class GitExportTests(unittest.TestCase):
    def setUp(self):
        self.git = shutil.which("git")
        self.assertIsNotNone(self.git, "Git is required for this contract test")
        self.git = str(Path(self.git).resolve())
        self.tmp = tempfile.TemporaryDirectory(prefix="athena-export-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_TERMINAL_PROMPT="0")
        self.run_git("init", "-q", "--object-format=sha1")
        self.run_git("config", "core.autocrlf", "false")
        self.run_git("config", "user.name", "Synthetic Fixture")
        self.run_git("config", "user.email", "fixture@example.invalid")
        self.run_git("config", "commit.gpgsign", "false")
        self.put("docs/example.md", b"original\n")
        self.put("utils/helper.py", b"def f(): return 1\n")
        self.put("state/local.txt", b"must not export\n")
        self.run_git("add", ".")
        self.commit = self.commit_now()

    def run_git(self, *args, data=None):
        proc = subprocess.run([self.git, "-C", str(self.repo), *args], input=data,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                              env=self.env, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace"))
        return proc.stdout

    def put(self, name, raw):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def commit_now(self):
        self.run_git("commit", "-qm", "synthetic fixture revision")
        return self.run_git("rev-parse", "HEAD").strip().decode("ascii")

    def export(self, paths, commit=None):
        return capture(self.repo, self.git, commit or self.commit, paths)

    def test_exact_allowlist_and_digest(self):
        out = self.export(["utils/helper.py", "docs/example.md"])
        self.assertEqual(out["files"], {"docs/example.md": b"original\n",
                                      "utils/helper.py": b"def f(): return 1\n"})
        self.assertEqual(out["source_sha256"]["docs/example.md"],
                         hashlib.sha256(b"original\n").hexdigest())
        self.assertEqual(out["receipt"]["base_sha"], self.commit)
        self.assertFalse(out["execution_authorized"])
        self.assertEqual(out, self.export(["docs/example.md", "utils/helper.py"]))

    def test_dirty_worktree_index_and_new_head_do_not_change_pin(self):
        self.put("docs/example.md", b"staged\n")
        self.run_git("add", "docs/example.md")
        self.put("docs/example.md", b"unstaged\n")
        self.put("docs/untracked.md", b"private untracked\n")
        self.assertEqual(self.export(["docs/example.md"])["files"]["docs/example.md"], b"original\n")
        new = self.commit_now()
        self.assertEqual(self.export(["docs/example.md"], new)["files"]["docs/example.md"], b"staged\n")
        self.assertEqual(self.export(["docs/example.md"])["files"]["docs/example.md"], b"original\n")
        with self.assertRaises(ExportError):
            self.export(["docs/untracked.md"], new)

    def test_missing_directory_and_bad_commit_ref(self):
        for name in ("docs/missing.md", "docs"):
            with self.subTest(name=name), self.assertRaises(ExportError):
                self.export([name])
        for pin in ("HEAD", self.commit[:8], "0"*40):
            with self.subTest(pin=pin), self.assertRaises(ExportError):
                self.export(["docs/example.md"], pin)
        blob = self.run_git("rev-parse", f"{self.commit}:docs/example.md").strip().decode()
        with self.assertRaises(ExportError):
            self.export(["docs/example.md"], blob)

    def test_path_controls(self):
        for paths in (["../example.md"], ["docs\\example.md"], ["C:/example.md"],
                      ["docs/.env"], ["docs/AUX.txt"], ["state/local.txt"],
                      ["docs/example.md", "DOCS/EXAMPLE.MD"],
                      ["docs/example.md", "docs/example.md/sub.txt"]):
            with self.subTest(paths=paths), self.assertRaises(ExportError):
                self.export(paths)

    def test_symlink_and_gitlink_tree_modes_refused_without_checkout(self):
        oid = self.run_git("hash-object", "-w", "--stdin", data=b"docs/example.md").strip().decode()
        self.run_git("update-index", "--add", "--cacheinfo", f"120000,{oid},link.txt")
        self.run_git("update-index", "--add", "--cacheinfo", f"160000,{self.commit},submodule")
        new = self.commit_now()
        for name in ("link.txt", "submodule"):
            with self.subTest(name=name), self.assertRaises(ExportError):
                self.export([name], new)

    def test_oversized_and_binary_committed_blobs(self):
        for name, raw in (("large.txt", b"x"*262145), ("embedded-nul.txt", b"a\x00b"),
                          ("invalid.txt", b"\xff")):
            self.put(name, raw)
        self.run_git("add", "large.txt", "embedded-nul.txt", "invalid.txt")
        new = self.commit_now()
        for name in ("large.txt", "embedded-nul.txt", "invalid.txt"):
            with self.subTest(name=name), self.assertRaises(ExportError):
                self.export([name], new)

    def test_inherited_git_directory_override_is_ignored(self):
        with patch.dict(os.environ, {"GIT_DIR": str(self.repo / "does-not-exist"),
                                    "GIT_WORK_TREE": str(self.repo / "does-not-exist")}):
            out = self.export(["docs/example.md"])
        self.assertEqual(out["files"]["docs/example.md"], b"original\n")

    def test_export_does_not_mutate_git_or_workspace(self):
        before = self.run_git("status", "--porcelain=v1", "--untracked-files=all")
        head = self.run_git("rev-parse", "HEAD")
        self.export(["docs/example.md"])
        self.assertEqual(self.run_git("status", "--porcelain=v1", "--untracked-files=all"), before)
        self.assertEqual(self.run_git("rev-parse", "HEAD"), head)


class CaseDirectoryTests(unittest.TestCase):
    def test_case_variant_directories_are_refused(self):
        from export import approved_paths
        self.assertEqual(approved_paths(["docs/a.md", "docs/b.md"]), ["docs/a.md", "docs/b.md"])
        with self.assertRaisesRegex(ExportError, "case-aliased source directory"):
            approved_paths(["Docs/a.md", "docs/b.md"])
        with self.assertRaisesRegex(ExportError, "case-aliased source directory"):
            approved_paths(["a/B/x.md", "a/b/y.md"])


if __name__ == "__main__":
    unittest.main()
