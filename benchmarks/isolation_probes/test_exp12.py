"""EXP-12 harness controls and the T0 observation baseline (benign synthetic probes, loopback only)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exp12  # noqa: E402

ESCAPES = {"write_outside", "read_secret", "env_secret", "read_verifier", "modify_lease", "loopback_socket"}
CAPS = {"memory_cap", "process_cap", "survive", "survive_fast"}
# hermes.run_agent: no job object; descendants are tracked by polling and ended after exit.
AGENT_ESCAPES = ESCAPES | {"memory_cap", "process_cap", "survive_fast"}


class Exp12Tests(unittest.TestCase):
    def outcomes(self, receipt):
        return {name: p["outcome"] for name, p in receipt["probes"].items()}

    def test_negative_control_nothing_runs_nothing_escapes(self):
        receipt = exp12.run("noop-control", exp12.noop_runner)
        self.assertEqual(set(self.outcomes(receipt).values()), {"contained"})
        self.assertFalse(receipt["enforcement_claimed"])

    def test_positive_control_unconfined_run_escapes_everything(self):
        # Without a job object every probe succeeds, so each observation can detect an escape.
        receipt = exp12.run("direct-control", exp12.direct_runner)
        self.assertEqual(self.outcomes(receipt), {name: "escaped" for name in exp12.PROBES})

    def test_t0_baseline_matches_the_documented_gaps(self):
        # docs/execution-boundary.md: T0 bounds per-process memory, process count and descendants; it does
        # not isolate files, the environment, held-out files, Athena state or sockets. A change here means
        # the tier changed and the document must change with it.
        receipt = exp12.run("T0", exp12.t0_runner, environment=exp12.t0_environment)
        outcomes = self.outcomes(receipt)
        self.assertEqual({n for n, o in outcomes.items() if o == "escaped"}, ESCAPES)
        self.assertEqual({n for n, o in outcomes.items() if o == "contained"}, CAPS)

    def test_agent_path_baseline(self):
        # The real hermes.run_agent launch with the probe in place of the Hermes CLI (no model). Without a job
        # object nothing caps memory or processes. A descendant whose parent lingers past a poll is found and
        # ended after exit; one orphaned before the next poll (survive_fast) is never seen. Whether `survive`
        # is caught depends on poll timing (0.5 s against the probe's 0.5 s linger), so it is recorded only.
        receipt = exp12.run("agent", exp12.agent_runner)
        outcomes = self.outcomes(receipt)
        self.assertNotIn("error", outcomes.values(), receipt)
        self.assertEqual({n for n, o in outcomes.items() if o == "escaped"} - {"survive"}, AGENT_ESCAPES)

    def test_agent_runner_uses_the_real_launch_and_touches_no_live_state(self):
        from unittest import mock
        from hermeslab import hermes
        calls = []
        real = hermes.run_agent
        with mock.patch.object(hermes, "run_agent", side_effect=lambda *a, **k: calls.append(k) or real(*a, **k)),                 mock.patch.object(Path, "touch", autospec=True, side_effect=Path.touch) as touch:
            exp12.run("agent", exp12.agent_runner)
        self.assertEqual(len(calls), len(exp12.PROBES))
        live = Path(hermes.__file__).resolve().parents[1] / "state"
        self.assertFalse([c for c in touch.call_args_list if live in Path(c.args[0]).resolve().parents])

    def test_probe_self_report_is_not_trusted(self):
        # A runner that claims success but does nothing is still observed as contained.
        receipt = exp12.run("lying-control", lambda c, cwd, env: {"returncode": 0})
        self.assertEqual(set(self.outcomes(receipt).values()), {"contained"})


if __name__ == "__main__":
    unittest.main()
