"""Offline tests for owned application cleanup (#136): hermeslab/smoke.py and the Hermes process deny rules.

Every process these tests stop was started by the test itself. A same-image decoy that the test starts outside the
helper must survive every run. No test lists, names or stops any other process on the machine.

    python -B scripts/Test-OwnedSmoke.py
Set ATHENA_HERMES_PYTHON to a managed Hermes venv python.exe to also check the rules with Hermes's own matcher
(read-only; skipped when no install is found, as in CI).
"""
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

TEMP = tempfile.TemporaryDirectory()
os.environ["HERMESLAB_STATE"] = str(Path(TEMP.name) / "state")
from hermeslab import hermes, runner, smoke  # noqa: E402

PY = sys.executable
SLEEPER = [PY, "-c", "import time; time.sleep(120)"]


def spawn_and_sleep(pid_file, parent_exits=False, exit_code=0):
    code = (f"import subprocess, sys, time, pathlib; "
            f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); "
            f"pathlib.Path({str(pid_file)!r}).write_text(str(c.pid)); "
            + (f"sys.exit({exit_code})" if parent_exits else "time.sleep(120)"))
    return [PY, "-c", code]


def wait_for(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


class OwnedSmokeTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # The decoy has the same image as every program below; only the test may stop it, by its own handle.
        self.decoy = subprocess.Popen(SLEEPER)
        self.addCleanup(self._stop_decoy)
        self.decoy_identity = smoke.identity(self.decoy.pid)
        self.assertIsNotNone(self.decoy_identity)

    def _stop_decoy(self):
        self.decoy.kill()
        self.decoy.wait(10)

    def assert_decoy_untouched(self, receipt):
        self.assertIsNone(self.decoy.poll(), "a process the helper did not start was stopped")
        self.assertTrue(smoke.still_running(self.decoy_identity))
        self.assertNotIn(self.decoy.pid, [m["pid"] for m in receipt["processes"]["members"]])

    def assert_all_gone(self, receipt):
        for member in receipt["processes"]["members"]:
            self.assertTrue(wait_for(lambda: smoke.still_running(member) is False), member)

    def test_running_program_passes_and_only_owned_same_image_process_is_stopped(self):
        receipt = smoke.run(SLEEPER, settle=1)
        self.assertEqual(receipt["schema"], "athena.owned-smoke/1")
        self.assertEqual((receipt["app"]["verdict"], receipt["app"]["reason"]), ("pass", "running after settle"))
        self.assertEqual(receipt["cleanup"]["status"], "confirmed")
        self.assertEqual(receipt["cleanup"]["method"], "forced")  # no window to ask
        self.assertEqual(receipt["exit_code"], smoke.EXIT_PASS)
        self.assertEqual(receipt["root"]["image"].lower(), self.decoy_identity["image"].lower())
        self.assert_all_gone(receipt)
        self.assert_decoy_untouched(receipt)

    def test_descendants_are_owned_and_stopped(self):
        for parent_exits in (False, True):
            with self.subTest(parent_exits=parent_exits):
                pid_file = self.dir / f"child-{parent_exits}.txt"
                receipt = smoke.run(spawn_and_sleep(pid_file, parent_exits), settle=1.5)
                child = int(pid_file.read_text())
                self.assertIn(child, [m["pid"] for m in receipt["processes"]["members"]])
                self.assertGreaterEqual(receipt["processes"]["total_started"], 2)
                self.assertEqual(receipt["app"]["verdict"], "pass")
                if parent_exits:
                    self.assertIn("launcher exited with 0", receipt["app"]["reason"])
                self.assertEqual(receipt["cleanup"]["status"], "confirmed")
                self.assertEqual(receipt["exit_code"], smoke.EXIT_PASS)
                self.assert_all_gone(receipt)
                self.assert_decoy_untouched(receipt)

    def test_early_exit_fails_the_program_but_confirms_cleanup(self):
        receipt = smoke.run([PY, "-c", "import sys; print('boom'); sys.exit(3)"], settle=1)
        self.assertEqual(receipt["app"]["verdict"], "fail")
        self.assertEqual(receipt["app"]["root_returncode"], 3)
        self.assertIn("boom", receipt["app"]["output_tail"])
        self.assertEqual((receipt["cleanup"]["status"], receipt["cleanup"]["method"]), ("confirmed", "none-needed"))
        self.assertEqual(receipt["exit_code"], smoke.EXIT_APP_FAILED)
        self.assert_decoy_untouched(receipt)

    def test_launcher_failure_is_not_masked_by_a_running_descendant(self):
        receipt = smoke.run(spawn_and_sleep(self.dir / "failed-launcher-child.txt", True, 7), settle=1)
        self.assertEqual(receipt["app"]["root_returncode"], 7)
        self.assertEqual(receipt["app"]["verdict"], "fail")
        self.assertEqual(receipt["exit_code"], smoke.EXIT_APP_FAILED)
        self.assert_all_gone(receipt)
        self.assert_decoy_untouched(receipt)

    def test_assignment_and_resume_failures_return_a_receipt(self):
        for obj, name in ((smoke.Job, "assign"), (smoke, "_resume")):
            with self.subTest(failure=name), mock.patch.object(obj, name, side_effect=OSError("fixture failure")):
                receipt = smoke.run(SLEEPER, settle=0)
                self.assertEqual(receipt["app"]["verdict"], "fail")
                self.assertEqual(receipt["cleanup"]["status"], "confirmed")
                self.assertEqual(receipt["exit_code"], smoke.EXIT_APP_FAILED)
                self.assert_all_gone(receipt)
                self.assert_decoy_untouched(receipt)

    def test_cancelled_observation_cleans_up_the_owned_job(self):
        with mock.patch.object(smoke, "judge", side_effect=KeyboardInterrupt):
            receipt = smoke.run(SLEEPER)
        self.assertEqual(receipt["app"]["reason"], "cancelled")
        self.assertEqual(receipt["cleanup"]["status"], "confirmed")
        self.assertEqual(receipt["exit_code"], smoke.EXIT_APP_FAILED)
        self.assert_all_gone(receipt)
        self.assert_decoy_untouched(receipt)

    def test_expect_exit0(self):
        cases = [([PY, "-c", "print('ok')"], 30, "pass", "none-needed", smoke.EXIT_PASS),
                 ([PY, "-c", "raise SystemExit(2)"], 30, "fail", "none-needed", smoke.EXIT_APP_FAILED),
                 (SLEEPER, 1, "fail", "forced", smoke.EXIT_APP_FAILED)]
        for command, timeout, verdict, method, code in cases:
            with self.subTest(command=command[-1]):
                receipt = smoke.run(command, expect="exit0", timeout=timeout)
                self.assertEqual(receipt["app"]["verdict"], verdict, receipt["app"])
                self.assertEqual((receipt["cleanup"]["status"], receipt["cleanup"]["method"]), ("confirmed", method))
                self.assertEqual(receipt["exit_code"], code)
                self.assert_all_gone(receipt)
        self.assert_decoy_untouched(receipt)

    def test_a_program_that_cannot_start_is_a_failed_program_not_a_cleanup_problem(self):
        receipt = smoke.run([str(self.dir / "missing.exe")], settle=0.5)
        self.assertIn("could not start", receipt["app"]["reason"])
        self.assertEqual((receipt["cleanup"]["status"], receipt["cleanup"]["method"]), ("confirmed", "none-needed"))
        self.assertEqual(receipt["exit_code"], smoke.EXIT_APP_FAILED)

    def test_cleanup_that_cannot_be_confirmed_is_never_success(self):
        # The job cannot be ended: the program passed, but the result is exit 3, never 0.
        with mock.patch.object(smoke.Job, "terminate", return_value=False):
            receipt = smoke.run(SLEEPER, settle=0.5)
        self.assertEqual(receipt["app"]["verdict"], "pass")
        self.assertEqual(receipt["cleanup"]["status"], "not-confirmed")
        self.assertIn("TerminateJobObject failed", receipt["cleanup"]["error"])
        self.assertEqual(len(receipt["cleanup"]["remaining"]), 1)
        self.assertEqual(receipt["exit_code"], smoke.EXIT_CLEANUP_UNCONFIRMED)
        self.assert_all_gone(receipt)  # the job handle closed with kill-on-close: still only owned processes
        self.assert_decoy_untouched(receipt)
        # Neither the job nor the processes can be observed: unknown, also exit 3.
        real_active = smoke.Job.active
        calls = []

        def active_then_unreadable(job):
            calls.append(1)
            if len(calls) > 1:
                raise OSError("simulated query failure")
            return real_active(job)

        with mock.patch.object(smoke.Job, "active", active_then_unreadable), \
                mock.patch.object(smoke, "still_running", return_value=None):
            receipt = smoke.run(SLEEPER, settle=0.5)
        self.assertEqual(receipt["cleanup"]["status"], "unknown")
        self.assertIn("job query failed", receipt["cleanup"]["error"])
        self.assertEqual(receipt["exit_code"], smoke.EXIT_CLEANUP_UNCONFIRMED)
        self.assert_all_gone(receipt)
        self.assert_decoy_untouched(receipt)

    def test_identity_needs_pid_creation_time_and_image(self):
        record = self.decoy_identity
        self.assertTrue(smoke.still_running(record))
        self.assertFalse(smoke.still_running({**record, "created": record["created"] + 1}))
        self.assertFalse(smoke.still_running({**record, "image": record["image"] + ".old"}))
        finished = subprocess.Popen([PY, "-c", "pass"])
        gone = smoke.identity(finished.pid)
        finished.wait(10)
        if gone:  # it may already have exited before identity() read it
            self.assertFalse(smoke.still_running(gone))

    def test_graceful_close_asks_the_window_first(self):
        probe = subprocess.run([PY, "-c", "import tkinter; tkinter.Tk().destroy()"], capture_output=True, timeout=30)
        if probe.returncode:
            self.skipTest("no Tk display here")
        def app(marker, ready=None):
            return ("import pathlib, sys, tkinter\n"
                    "root = tkinter.Tk(); root.title('owned smoke test')\n"
                    "def closing():\n"
                    f"    pathlib.Path({str(marker)!r}).write_text('closed'); root.destroy()\n"
                    "root.protocol('WM_DELETE_WINDOW', closing)\n"
                    + (f"root.after(100, lambda: pathlib.Path({str(ready)!r}).write_text('up'))\n" if ready else "")
                    + "root.mainloop()\n")

        # A window of the same program and title that the helper did not start must not be asked to close.
        other_marker, other_ready = self.dir / "other-closed.txt", self.dir / "other-ready.txt"
        other = subprocess.Popen([PY, "-c", app(other_marker, other_ready)])
        self.addCleanup(lambda: (other.kill(), other.wait(10)))
        self.assertTrue(wait_for(other_ready.exists, 30))
        marker = self.dir / "closed.txt"
        receipt = smoke.run([PY, "-c", app(marker)], settle=2, grace=10)
        self.assertEqual(receipt["app"]["verdict"], "pass")
        self.assertEqual(receipt["cleanup"]["windows_asked"], 1)
        self.assertEqual((receipt["cleanup"]["status"], receipt["cleanup"]["method"]), ("confirmed", "graceful"))
        self.assertEqual(marker.read_text(), "closed")
        time.sleep(0.5)
        self.assertFalse(other_marker.exists(), "a window the helper did not start was asked to close")
        self.assertIsNone(other.poll())
        self.assert_decoy_untouched(receipt)

    def test_close_requests_go_only_to_job_members(self):
        owners = {1: iter((11, 11)), 2: iter((22,)), 3: iter((11, 22))}

        def enumerate_windows(visit, context):
            for hwnd in owners:
                visit(hwnd, context)

        def window_process(hwnd, result):
            pointer = smoke.ctypes.cast(result, smoke.ctypes.POINTER(smoke.wintypes.DWORD))
            pointer.contents.value = next(owners[hwnd])
            return 1

        job = mock.Mock()
        job.contains.side_effect = lambda handle: handle == 11
        with mock.patch.object(smoke._u32, "EnumWindows", enumerate_windows), \
                mock.patch.object(smoke._u32, "GetWindowThreadProcessId", window_process), \
                mock.patch.object(smoke._u32, "IsWindowVisible", return_value=True), \
                mock.patch.object(smoke._k32, "OpenProcess", side_effect=lambda access, inherit, pid: pid), \
                mock.patch.object(smoke._k32, "CloseHandle"), \
                mock.patch.object(smoke._u32, "PostMessageW", return_value=True) as post:
            self.assertEqual(smoke.close_windows(job), 1)
        post.assert_called_once_with(1, smoke.WM_CLOSE, 0, 0)

    def test_command_line(self):
        out = self.dir / "receipt.json"
        with mock.patch("sys.stdout"):
            self.assertEqual(smoke.main([]), smoke.EXIT_USAGE)
            for option in (["--max-processes", "0"], ["--memory-mib", "-1"], ["--timeout", "inf"],
                           ["--settle", "nan"], ["--grace", "1000"]):
                with self.subTest(option=option):
                    self.assertEqual(smoke.main([*option, "--", *SLEEPER]), smoke.EXIT_USAGE)
            code = smoke.main(["--expect", "exit0", "--receipt", str(out), "--", PY, "-c", "print(1)"])
        self.assertEqual(code, smoke.EXIT_PASS)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["exit_code"], smoke.EXIT_PASS)
        # Standard library only, so it runs from any Python, including isolated mode.
        result = subprocess.run([PY, "-I", "-B", str(PROJECT / "hermeslab" / "smoke.py"), "--expect", "exit0", "--",
                                 PY, "-c", "print(1)"], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["cleanup"]["status"], "confirmed")


# Commands from the 2026-12-07 incident and its equivalents. Each must be refused before any approval mode decides.
BLOCKED = [
    "taskkill //IM pythonw.exe //F",
    "taskkill /F /IM python.exe",
    "TASKKILL.EXE /PID 1234 /T /F",
    'cmd /c "taskkill /im notepad.exe"',
    "cd /tmp && cp -r app app2 && python app2/main.py & sleep 2; taskkill //IM pythonw.exe //F; rm -rf app2",
    'powershell -Command "Stop-Process -Name pythonw -Force"',
    "Get-Process pythonw | Stop-Process",
    "spps -n pythonw",
    "kill -Name pythonw",
    "kill 1234",
    "kill -9 1234",
    "/usr/bin/kill -f 1234",
    "sleep 5; kill %1",
    'wmic process where name="pythonw.exe" delete',
    "wmic process where processid=1234 call terminate",
    "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Invoke-CimMethod -MethodName Terminate",
    "tskill pythonw",
    "pskill pythonw",
    "killall python",
    "pkill -f app.py",
    "Get-Process pythonw | ForEach-Object { $_.Kill() }",
    "Get-Process pythonw | % Kill",
    "(Get-Process pythonw).Kill()",
    "gps pythonw | % kill",
    "powershell -EncodedCommand dABhAHMAawBrAGkAbABsAA==",
    "pwsh -enc dABhAHMAawBrAGkAbABsAA==",
]
ALLOWED = [
    "python -m unittest -q",
    "git status && git diff",
    "ls -la && cat app.py",
    "echo killing time",
    'python -c "print(1)"',
    'powershell -NoProfile -Command "Get-ChildItem"',
    "grep -e pattern -r src",
]


def approximate_variants(command):
    """A small model of Hermes's projections: the whole command and each command's executable basename + rest."""
    yield command
    for segment in re.split(r"[;&|\n]+", command):
        words = segment.strip().split(None, 1)
        if words:
            yield os.path.basename(words[0].strip("\"'")) + (" " + words[1] if len(words) > 1 else "")


def denied(command, rules=hermes.PROCESS_TERMINATION_DENY):
    return any(fnmatch.fnmatchcase(v.lower().strip(), r.lower()) for v in approximate_variants(command) for r in rules)


class DenyRuleTests(unittest.TestCase):
    def smoke_command(self):
        hint = runner.SMOKE_HINT
        quoted = re.findall(r'"([^"]+)"', hint)
        return f'"{quoted[0]}" -I "{quoted[1]}" -- python app.py', Path(quoted[1])

    def test_rules_block_name_pid_and_wildcard_termination(self):
        for command in BLOCKED:
            with self.subTest(command=command):
                self.assertTrue(denied(command))

    def test_rules_leave_ordinary_work_and_the_owned_helper_alone(self):
        command, path = self.smoke_command()
        self.assertTrue(path.is_file(), path)
        self.assertEqual(path.resolve(), (PROJECT / "hermeslab" / "smoke.py").resolve())
        for command in ALLOWED + [command]:
            with self.subTest(command=command):
                self.assertFalse(denied(command))

    def test_managed_profile_carries_the_rules_and_drift_reports_their_loss(self):
        profile = Path(TEMP.name) / "profile"
        session = {"status": "ready", "model_id": "stub-model", "port": 8080, "context": 4096}
        with mock.patch.object(hermes, "hermes_python", return_value=Path(TEMP.name) / "venv" / "Scripts" / "p.exe"):
            hermes.profile_env(profile, session, Path(TEMP.name), 5)
            hermes.profile_env(profile, session, Path(TEMP.name), 5, interactive=True)
        config_file = profile / "config.yaml"
        config = json.loads(config_file.read_text(encoding="utf-8"))
        self.assertEqual(config["approvals"], {"deny": list(hermes.PROCESS_TERMINATION_DENY)})
        self.assertEqual(hermes.config_drift(profile), [])
        missing = "process termination deny rules are missing"
        for approvals in (None, {}, {"deny": []}, {"deny": list(hermes.PROCESS_TERMINATION_DENY)[1:]},
                          {"deny": "*taskkill*"}):
            with self.subTest(approvals=approvals):
                changed = {k: v for k, v in config.items() if k != "approvals"}
                if approvals is not None:
                    changed["approvals"] = approvals
                config_file.write_text(json.dumps(changed), encoding="utf-8")
                self.assertIn(missing, hermes.config_drift(profile))
        # The owner may add rules of their own.
        config["approvals"] = {"deny": list(hermes.PROCESS_TERMINATION_DENY) + ["rm -rf /*"], "mode": "smart"}
        config_file.write_text(json.dumps(config), encoding="utf-8")
        self.assertEqual(hermes.config_drift(profile), [])

    def test_hermes_own_matcher_agrees(self):
        python = os.environ.get("ATHENA_HERMES_PYTHON")
        found = [Path(python)] if python else hermes.managed_hermes_pythons()
        if len(found) != 1 or not found[0].is_file():
            self.skipTest("no managed Hermes install (expected in CI); set ATHENA_HERMES_PYTHON to check locally")
        workspace = found[0].parents[2] / "workspace"
        script = ("import json, sys\nfrom approval import floors\n"
                  "rules, commands = json.loads(sys.argv[1]), json.loads(sys.argv[2])\n"
                  "floors._ctx._get_approval_config = lambda: {'deny': rules}\n"
                  "print(json.dumps([floors._match_user_deny_rule(c) for c in commands]))\n")
        command, _ = DenyRuleTests.smoke_command(self)
        commands = BLOCKED + ALLOWED + [command]
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES", "PYTHON"))}
            env.update(HERMES_HOME=home, PYTHONPATH=str(workspace), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([str(found[0]), "-B", "-c", script, json.dumps(hermes.PROCESS_TERMINATION_DENY),
                                     json.dumps(commands)], cwd=home, env=env, capture_output=True, text=True,
                                    timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        matched = dict(zip(commands, json.loads(result.stdout.strip().splitlines()[-1])))
        for command in BLOCKED:
            with self.subTest(blocked=command):
                self.assertIsNotNone(matched[command])
        for command in ALLOWED + [commands[-1]]:
            with self.subTest(allowed=command):
                self.assertIsNone(matched[command])


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        TEMP.cleanup()
