"""EXP-12 harness controls and the T0 observation baseline (benign synthetic probes, loopback only)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exp12  # noqa: E402

ESCAPES = {"write_outside", "read_secret", "env_secret", "read_verifier", "modify_lease", "loopback_socket"}
CAPS = {"memory_cap", "process_cap", "survive"}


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

    def test_probe_self_report_is_not_trusted(self):
        # A runner that claims success but does nothing is still observed as contained.
        receipt = exp12.run("lying-control", lambda c, cwd, env: {"returncode": 0})
        self.assertEqual(set(self.outcomes(receipt).values()), {"contained"})


if __name__ == "__main__":
    unittest.main()
