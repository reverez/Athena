"""Spec Kit document parsing and mapping onto the task contract (offline fixtures only)."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from factory import __main__ as cli
from factory import contract, mapping, speckit
from factory.tests import NoNetwork
from hermeslab import runner

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
WORDFREQ = FIXTURES / "speckit-wordfreq"
UPSTREAM = FIXTURES / "speckit-upstream-shape"


def by_id(draft):
    return {s["id"]: s for s in draft["steps"]}


class Parsing(NoNetwork):
    def test_upstream_shape_tasks(self):
        f = speckit.read_feature(UPSTREAM)
        ids = [t.id for t in f.tasks]
        self.assertEqual(ids, [f"T00{i}" for i in range(1, 9)])  # T900/T999 example lines ignored
        t = {t.id: t for t in f.tasks}
        self.assertTrue(t["T001"].done)
        self.assertTrue(t["T005"].parallel)
        self.assertEqual(t["T005"].story, "US1")
        self.assertEqual(t["T006"].depends_on, ["T005"])
        self.assertEqual(t["T002"].files, ["tests/data/sample.csv"])
        self.assertTrue(t["T006"].phase.startswith("Phase 3: User Story 1"))
        self.assertEqual(t["T006"].description, "Add the import command to catalogue/cli.py (depends on T005)")

    def test_spec_and_plan(self):
        f = speckit.read_feature(UPSTREAM)
        self.assertEqual(f.title, "Reading list import")
        self.assertEqual([r[0] for r in f.requirements], ["FR-001", "FR-002", "FR-003", "SC-001"])
        self.assertEqual(len(f.scenarios), 3)
        self.assertEqual(f.stories[0], (1, "Import a CSV reading list", "P1"))
        self.assertEqual(f.technical_context["Testing"], "unittest")
        self.assertEqual(f.acceptance, [])
        self.assertEqual((f.unresolved, f.placeholders), ([], []))

    def test_task_paths_keep_windows_directories_and_quoted_spaces(self):
        tasks = speckit.parse_tasks(
            "- [ ] T001 Edit src\\pkg\\main.py, `feature files/run.py`, and\n"
            '  "native tools\\build.ps1". Also see https://example.test/readme.md.\n'
            "- [ ] T002 Update docs/design.md.\n"
        )
        self.assertEqual(tasks[0].files, ["feature files/run.py", "native tools/build.ps1", "src/pkg/main.py"])
        self.assertEqual(tasks[1].files, ["docs/design.md"])

    def test_rejects_recognised_paths_outside_the_project(self):
        for path in (r"C:\temp\outside.py", r"\root\outside.py", r"..\scripts\outside.py",
                     r'"C:\external folder\tool.py"'):
            with self.subTest(path=path), self.assertRaisesRegex(speckit.SpecParseError, "project-relative"):
                speckit.parse_tasks(f"- [ ] T001 Edit {path}.")

    def test_lightweight_acceptance_section(self):
        f = speckit.read_feature(WORDFREQ)
        self.assertEqual(f.acceptance, ["python -B -m unittest discover -s tests -t . -v",
                                        "python -B scripts/check.py"])

    def test_wrapped_acceptance_command(self):
        _, _, commands = speckit.parse_plan(
            "## Acceptance Commands\n"
            "- `python -B\n"
            "  -m unittest`\n"
            "- `python -B scripts/check.py`\n"
            "## Notes\n"
        )
        self.assertEqual(commands, ["python -B -m unittest", "python -B scripts/check.py"])

    def test_missing_document(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                speckit.read_feature(d)


class Mapping(NoNetwork):
    def test_wordfreq_draft(self):
        d = mapping.to_draft(speckit.read_feature(WORDFREQ))
        self.assertEqual(contract.validate_draft(d), [])
        steps = by_id(d)
        self.assertEqual([s["id"] for s in d["steps"]],
                         ["inspect", "t002", "t003", "t004", "t005", "verify", "deliver"])
        self.assertNotIn("t001", steps)  # ticked task: already done
        self.assertEqual(steps["t002"]["depends_on"], ["inspect"])
        self.assertEqual(steps["t003"]["depends_on"], ["t002"])  # [P] tasks share the sequential gate
        self.assertEqual(steps["t004"]["depends_on"], ["t002"])
        self.assertEqual(steps["t005"]["depends_on"], ["t003", "t004"])
        self.assertEqual(steps["verify"]["fixes"], "t005")
        self.assertEqual(steps["t004"]["allowed_files"], ["word_stats/cli.py"])
        self.assertTrue(all(s.get("from_decompose") for s in d["steps"] if s["kind"] == "agent"))
        self.assertEqual(d["workflow"], "project")
        self.assertEqual(len(d["acceptance"]), 2)
        self.assertIn("FR-002: Output MUST be ordered by descending count, then alphabetically.", d["criteria"])

    def test_upstream_requires_acceptance_then_maps(self):
        f = speckit.read_feature(UPSTREAM)
        with self.assertRaisesRegex(mapping.MappingError, "no acceptance commands"):
            mapping.to_draft(f)
        d = mapping.to_draft(f, accept=["python -B -m unittest"])
        steps = by_id(d)
        self.assertEqual(steps["t002"]["depends_on"], ["inspect"])  # T001 done; phase 1 had no gate
        self.assertEqual(steps["t003"]["depends_on"], ["t002"])
        self.assertEqual(steps["t004"]["depends_on"], ["t003"])
        self.assertEqual(steps["t005"]["depends_on"], ["t003"])
        self.assertEqual(steps["t006"]["depends_on"], ["t004", "t005"])
        self.assertEqual(steps["verify"]["depends_on"], ["t008"])

    def test_include_done_and_self_check(self):
        d = mapping.to_draft(speckit.read_feature(WORDFREQ), include_done=True, self_check=True)
        ids = [s["id"] for s in d["steps"]]
        self.assertEqual(ids[:2], ["inspect", "t001"])
        self.assertEqual(ids[-3:], ["selfcheck", "recheck", "deliver"])
        self.assertTrue(by_id(d)["selfcheck"]["self_check"])

    def test_supervised_mode_hits_existing_decomposition_gate(self):
        d = mapping.to_draft(speckit.read_feature(WORDFREQ))
        task = {"mode": "supervised", "approved_gates": []}
        first = by_id(d)["t002"]
        self.assertEqual(runner.gate(task, first), "decomposition")
        self.assertIsNone(runner.gate({**task, "approved_gates": ["decomposition"]}, first))
        self.assertEqual(runner.gate({"mode": "plan", "approved_gates": []}, first), "plan")

    def test_runner_scheduling_order(self):
        d = mapping.to_draft(speckit.read_feature(WORDFREQ))
        task = {"steps": json.loads(json.dumps(d["steps"]))}
        order = []
        while (s := runner.ready_step(task)) is not None:
            order.append(s["id"])
            s["status"] = "done"
        self.assertEqual(order, [s["id"] for s in d["steps"]])

    def _feature_dir(self, tasks_md, spec_extra="", plan_extra=""):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name)
        (p / "spec.md").write_text("# Feature Specification: X\n\n- **FR-001**: MUST work\n" + spec_extra,
                                   encoding="utf-8")
        (p / "plan.md").write_text("# Implementation Plan: X\n\n## Acceptance Commands\n\n- `python -V`\n"
                                   + plan_extra, encoding="utf-8")
        (p / "tasks.md").write_text(tasks_md, encoding="utf-8")
        return p

    def test_rejections(self):
        cases = [
            ("## Phase 1: A\n\n- [ ] T001 a\n- [ ] T001 b\n", "duplicate task ids"),
            ("## Phase 1: A\n\n- [ ] T001 a (depends on T009)\n", "unknown task"),
            ("## Phase 1: A\n\n- [ ] T001 a (depends on T002)\n- [ ] T002 b\n", "comes later"),
            ("## Phase 1: A\n\n- [x] T001 a\n", "no open tasks"),
            ("just prose\n", "no open tasks"),
        ]
        for tasks_md, msg in cases:
            with self.subTest(msg=msg):
                with self.assertRaisesRegex(mapping.MappingError, msg):
                    mapping.to_draft(speckit.read_feature(self._feature_dir(tasks_md)))

    def test_checked_tasks_cannot_hide_an_impossible_dependency(self):
        cycle = (
            "## Phase 1: A\n"
            "- [x] T001 first (depends on T002)\n"
            "- [x] T002 second\n"
            "- [ ] T003 continue\n"
        )
        with self.assertRaisesRegex(mapping.MappingError, "T001 depends on T002, which comes later"):
            mapping.to_draft(speckit.read_feature(self._feature_dir(cycle)))

    def test_wrapped_requirements_and_scenarios_reach_runtime_criteria(self):
        spec = (
            "- **FR-002**: Export data,\n"
            "  including non-ASCII filenames.\n"
            "  - Preserve the original file.\n"
            "- **FR-003**:\n"
            "  Exit 1 on invalid input.\n\n"
            "1. **Given** UTF-8 input,\n"
            "   **When** export runs,\n"
            "   **Then** preserve accented characters.\n"
            "2. **Given** a malformed file, **When** export runs, **Then** exit 1.\n\n"
            "An unrelated paragraph.\n"
        )
        feature_dir = self._feature_dir("- [ ] T001 Edit main.py\n", spec_extra=spec)
        draft = mapping.to_draft(speckit.read_feature(feature_dir))
        self.assertEqual(draft["criteria"], [
            "FR-001: MUST work",
            "FR-002: Export data, including non-ASCII filenames. - Preserve the original file.",
            "FR-003: Exit 1 on invalid input.",
            "Given UTF-8 input, When export runs, Then preserve accented characters.",
            "Given a malformed file, When export runs, Then exit 1.",
        ])

    def test_unresolved_clarification_blocks_unless_allowed(self):
        p = self._feature_dir("## Phase 1: A\n\n- [ ] T001 a\n",
                              spec_extra="- **FR-002**: MUST use [NEEDS CLARIFICATION: which format?]\n")
        f = speckit.read_feature(p)
        with self.assertRaisesRegex(mapping.MappingError, "unresolved clarifications"):
            mapping.to_draft(f)
        self.assertEqual(contract.validate_draft(mapping.to_draft(f, allow_unresolved=True)), [])

    def test_blank_templates_are_rejected(self):
        f = speckit.read_feature(Path(cli.TEMPLATES))
        with self.assertRaisesRegex(mapping.MappingError, "placeholders"):
            mapping.to_draft(f)

    def test_html_comments_are_ignored(self):
        p = self._feature_dir("## Phase 1: A\n\n<!--\n- [ ] T005 sample\n-->\n- [ ] T001 real\n")
        self.assertEqual([t.id for t in speckit.read_feature(p).tasks], ["T001"])


class Overhead(NoNetwork):
    def test_assess(self):
        light = mapping.assess_overhead(speckit.read_feature(WORDFREQ))
        heavy = mapping.assess_overhead(speckit.read_feature(UPSTREAM))
        self.assertFalse(light["signals"]["new_external_dependency"])
        self.assertFalse(heavy["signals"]["new_external_dependency"])  # "none (standard library csv)"
        self.assertEqual(heavy["recommendation"], "comprehensive")
        self.assertLess(light["spec_doc_share_of_context"], 0.05)

    def test_lightweight_templates_smaller_than_pinned_upstream(self):
        pin = speckit.load_pin()
        ours = sum(len(p.read_text(encoding="utf-8")) for p in Path(cli.TEMPLATES).glob("*.md"))
        upstream = sum(pin["template_sizes_chars"].values())
        self.assertLess(ours, upstream / 3)


class Cli(NoNetwork):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_map_to_file_and_stdout(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "draft.json"
            code, _, _ = self.run_cli("map", str(WORDFREQ), "--out", str(target))
            self.assertEqual(code, 0)
            self.assertEqual(contract.validate_draft(json.loads(target.read_text(encoding="utf-8"))), [])
        code, out, _ = self.run_cli("map", str(WORDFREQ), "--mode", "plan")
        self.assertEqual((code, json.loads(out)["mode"]), (0, "plan"))

    def test_map_error_exit(self):
        code, out, err = self.run_cli("map", str(UPSTREAM))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("no acceptance commands", err)
        code, _, err = self.run_cli("map", str(FIXTURES / "missing"))
        self.assertEqual(code, 1)
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)
            for name in ("spec.md", "plan.md"):
                (target / name).write_text((WORDFREQ / name).read_text(encoding="utf-8"), encoding="utf-8")
            (target / "tasks.md").write_text("- [ ] T001 Edit ../outside.py\n", encoding="utf-8")
            code, out, err = self.run_cli("map", str(target))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("needs a project-relative file path", err)

    def test_pin_never_installs(self):
        code, out, _ = self.run_cli("pin")
        data = json.loads(out)
        self.assertEqual((code, data["pin"]["version"], data["pin"]["license"]), (0, "1.4.8", "MIT"))
        self.assertTrue(data["pin"]["install_requires_approval"])
        self.assertIn("present", data["local_specify"])

    def test_templates_copy(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, _ = self.run_cli("templates", d)
            self.assertEqual(code, 0)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["plan.md", "spec.md", "tasks.md"])
            code, _, err = self.run_cli("templates", d)
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
