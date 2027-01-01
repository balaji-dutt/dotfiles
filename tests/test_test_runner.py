from __future__ import annotations

import ast
import contextlib
import errno
import io
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.support import powershell
from tests.support.fixtures import load_script_module


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "assets" / "run-tests.py"
POSIX_WRAPPER = REPO_ROOT / "assets" / "run-tests.sh"
POWERSHELL_WRAPPER = REPO_ROOT / "assets" / "run-tests.ps1"
REGISTRY = REPO_ROOT / "configs" / "test-suites.json"
SELECTION_CHECK = load_script_module(REPO_ROOT / "assets" / "check-test-selection.py", "check_test_selection")
RUN_TESTS = load_script_module(RUNNER, "run_tests_supervision")


PWSH_NAMES = {"pwsh", "pwsh.exe"}


def bypassed_pwsh_lookups(source: str) -> list[int]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
            first = node.args[0] if node.args else None
            if name == "which" and isinstance(first, ast.Constant) and first.value in PWSH_NAMES:
                found.append(node.lineno)
        elif isinstance(node, (ast.List, ast.Tuple)) and node.elts:
            first = node.elts[0]
            if isinstance(first, ast.Constant) and first.value in PWSH_NAMES:
                found.append(node.lineno)
    return sorted(found)


def unscoped_mock_assertions(source: str) -> list[int]:
    found = []
    start: int | None = None
    logical = ""
    for number, line in enumerate(source.splitlines(), 1):
        start = number if start is None else start
        if line.rstrip().endswith("`"):
            logical += line.rstrip()[:-1] + " "
            continue
        logical += line
        if (not logical.lstrip().startswith("#")
                and re.search(r"\bAssert-MockCalled\b", logical, re.IGNORECASE)
                and not re.search(r"\s-Scope\s+\w", logical, re.IGNORECASE)):
            found.append(start)
        start, logical = None, ""
    return found


def resolve_wrapper_bash() -> str | None:
    """Return a bash that can see this checkout, or None.

    Windows ships a bash in the system directory that launches WSL2, where a
    drive-letter path does not exist. It answers both a bare argv name and a
    PATH lookup, so the candidate has to be probed rather than trusted.
    """
    candidate = shutil.which("bash")
    if candidate is None:
        return None
    probe = subprocess.run(
        [candidate, "-c", f'test -f "{POSIX_WRAPPER.as_posix()}"'],
        check=False,
        capture_output=True,
    )
    return candidate if probe.returncode == 0 else None


BASH = resolve_wrapper_bash()


class RunnerFixture:
    def __init__(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "configs").mkdir()
        (self.root / "tests").mkdir()
        self.write_script("pass.py", "raise SystemExit(0)\n")
        self.steps = [self.step("alpha", ["fast", "integration"], "pass.py")]
        self.capabilities: dict[str, dict[str, object]] = {}
        self.write_registry()

    def cleanup(self) -> None:
        self.temporary.cleanup()

    @property
    def registry(self) -> Path:
        return self.root / "configs" / "test-suites.json"

    def write_script(self, name: str, content: str) -> Path:
        path = self.root / "tests" / name
        path.write_text(content, encoding="utf-8")
        return path

    def step(
        self,
        step_id: str,
        suites: list[str],
        script: str,
        **extra: object,
    ) -> dict[str, object]:
        value: dict[str, object] = {
            "id": step_id,
            "suites": suites,
            "argv": ["{python}", f"{{repo}}/tests/{script}"],
            "covers": [f"tests/{script}"],
        }
        value.update(extra)
        return value

    def write_registry(self) -> None:
        self.registry.write_text(
            json.dumps(
                {
                    "$schema": "./schemas/test-suites.v2.schema.json",
                    "schema_version": 2,
                    "capabilities": self.capabilities,
                    "steps": self.steps,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def run(self, *args: str, env: dict[str, str] | None = None,
            jobs: int | None = 1) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            self.command(*args, jobs=jobs),
            env=env,
            check=False,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def command(self, *args: str, jobs: int | None = 1) -> list[str]:
        pinned = [] if jobs is None else ["--jobs", str(jobs)]
        return [sys.executable, str(RUNNER), "--repo-root", str(self.root),
                "--registry", str(self.registry), *pinned, *args]

    def supervised(self, *args: str) -> subprocess.CompletedProcess[str]:
        with (tempfile.TemporaryFile(mode="w+t") as output,
              tempfile.TemporaryFile(mode="w+t") as errors):
            process = subprocess.Popen(self.command(*args), stdout=output, stderr=errors,
                                       text=True, start_new_session=True)
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=2)
                raise AssertionError("runner exceeded its outer watchdog")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
            output.seek(0)
            errors.seek(0)
            return subprocess.CompletedProcess(process.args, process.returncode,
                                               output.read(), errors.read())


@unittest.skipIf(os.name == "nt", "POSIX process groups")
class RunnerSupervisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = RunnerFixture()
        self.addCleanup(self.fixture.cleanup)
        self.pids: list[Path] = []
        self.addCleanup(self.stop_fixture_groups)

    def stop_fixture_groups(self) -> None:
        for pid_file in self.pids:
            if not pid_file.exists():
                continue
            pid = int(pid_file.read_text(encoding="utf-8"))
            try:
                group = os.getpgid(pid)
            except ProcessLookupError:
                continue
            command = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                                     text=True, capture_output=True, check=False)
            if command.returncode == 0 and str(self.fixture.root) in command.stdout:
                os.killpg(group, signal.SIGKILL)

    def fixture_pid(self, name: str) -> Path:
        path = self.fixture.root / name
        self.pids.append(path)
        return path

    def start_sentinel(self) -> subprocess.Popen[bytes]:
        sentinel = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                    start_new_session=True)

        def stop() -> None:
            if sentinel.poll() is None:
                sentinel.kill()
            sentinel.wait(timeout=5)

        self.addCleanup(stop)
        return sentinel

    def test_group_cleanup_reaps_before_each_signal(self) -> None:
        process = mock.Mock(pid=123, returncode=0)
        pipes = mock.Mock()
        pipes.abandon.return_value = False
        events = []
        process.poll.side_effect = lambda: events.append('poll') or 0
        with mock.patch.object(RUN_TESTS.os, 'killpg',
                               side_effect=lambda *args: events.append('signal')):
            self.assertIsNone(RUN_TESTS._stop_step_group(process, pipes))
        self.assertEqual(events, ['poll', 'signal', 'poll', 'signal', 'poll'])

    def test_group_cleanup_retries_permission_error_only_after_parent_exit(self) -> None:
        process = mock.Mock(pid=123)
        process.poll.side_effect = [None, 0, 0, 0, 0]
        pipes = mock.Mock()
        pipes.abandon.return_value = False
        with mock.patch.object(RUN_TESTS.os, 'killpg',
                               side_effect=[PermissionError(errno.EPERM, 'denied'), None, None]) as kill:
            self.assertIsNone(RUN_TESTS._stop_step_group(process, pipes))
        self.assertEqual(kill.call_args_list, [mock.call(123, signal.SIGTERM),
                                             mock.call(123, signal.SIGTERM),
                                             mock.call(123, signal.SIGKILL)])

    def test_group_cleanup_preserves_persistent_permission_errors(self) -> None:
        for returncode in (None, 0):
            with self.subTest(returncode=returncode):
                process = mock.Mock(pid=123)
                process.poll.return_value = returncode
                pipes = mock.Mock()
                pipes.abandon.return_value = False
                with mock.patch.object(RUN_TESTS.os, 'killpg',
                                       side_effect=PermissionError(errno.EPERM, 'denied')) as kill:
                    error = RUN_TESTS._stop_step_group(process, pipes)
                self.assertIn('cannot signal step group', error)
                self.assertEqual(kill.call_count, 2)

    def assert_stopped(self, pid_file: Path, timeout: float = 5) -> None:
        pid = int(pid_file.read_text(encoding="utf-8"))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                                    text=True, capture_output=True, check=False)
            if status.returncode != 0 or status.stdout.lstrip().startswith("Z"):
                return
            time.sleep(0.05)
        self.fail(f"fixture process {pid} survived")

    def test_timeout_validation_and_live_override(self) -> None:
        for invalid in (True, False, 0, -1, "1", 1.5, None, {}):
            with self.subTest(value=invalid):
                self.fixture.steps[0]["timeout_seconds"] = invalid
                self.fixture.write_registry()
                result = self.fixture.supervised("--list")
                self.assertEqual(result.returncode, 2)
                self.assertIn("timeout_seconds must be a positive integer", result.stderr)
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.write_registry()
        self.assertEqual(self.fixture.supervised("--list").returncode, 0)
        registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        live = next(step for step in registry["steps"] if step["id"] == "devcontainer-smoke-live")
        self.assertEqual(live["timeout_seconds"], 1200)
        schema = json.loads((REPO_ROOT / "configs/schemas/test-suites.v2.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$defs"]["step"]["properties"]["timeout_seconds"],
                         {"type": "integer", "minimum": 1})

    def test_hung_step_fails_then_next_step_runs_and_report_is_written(self) -> None:
        pid_file = self.fixture_pid("hung.pid")
        self.fixture.write_script("pass.py", "import os, pathlib, time\n"
                                  f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                                  "print('hung diagnostic', flush=True)\n"
                                  "time.sleep(30)\n")
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.write_registry()
        report = self.fixture.root / "result.json"
        sentinel = self.start_sentinel()
        result = self.fixture.supervised("--report-file", str(report))
        self.assertIsNone(sentinel.poll(), "unrelated process was stopped")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("hung diagnostic", result.stdout)
        self.assertIn("FAIL alpha: timeout after 1 seconds", result.stdout)
        self.assertNotIn("cleanup failed", result.stdout)
        self.assertIn("PASS beta", result.stdout)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(payload["steps"][0]["exit_code"], None)
        self.assertEqual(payload["steps"][0]["reason"], "timeout after 1 seconds")
        self.assert_stopped(pid_file)

    def test_parent_exits_with_pipe_holding_descendant(self) -> None:
        child_pid = self.fixture_pid("descendant.pid")
        self.fixture.write_script("pass.py", "import pathlib, subprocess, sys, time\n"
                                  f"pid_path = pathlib.Path({str(child_pid)!r})\n"
                                  "child = subprocess.Popen([sys.executable, '-c', "
                                  "'import time; time.sleep(30)', str(pid_path)])\n"
                                  "pid_path.write_text(str(child.pid))\n"
                                  "print('parent diagnostic', flush=True)\n")
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.write_registry()
        result = self.fixture.supervised()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("parent diagnostic", result.stdout)
        self.assertIn("timeout after 1 seconds", result.stdout)
        self.assertNotIn("cleanup failed", result.stdout)
        self.assert_stopped(child_pid)

    def test_term_resistant_descendant_is_killed(self) -> None:
        child_pid = self.fixture_pid("resistant.pid")
        self.fixture.write_script("pass.py", "import pathlib, subprocess, sys, time\n"
                                  f"pid_path = pathlib.Path({str(child_pid)!r})\n"
                                  "child = subprocess.Popen([sys.executable, '-c', "
                                  "'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)', "
                                  "str(pid_path)])\n"
                                  "pid_path.write_text(str(child.pid))\n"
                                  "time.sleep(30)\n")
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.write_registry()
        result = self.fixture.supervised()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("timeout after 1 seconds", result.stdout)
        self.assertNotIn("cleanup failed", result.stdout)
        self.assert_stopped(child_pid)

    def test_detached_pipe_holder_reports_cleanup_failure_without_hanging(self) -> None:
        child_pid = self.fixture_pid("detached.pid")
        self.fixture.write_script("pass.py", "import pathlib, subprocess, sys, time\n"
                                  f"pid_path = pathlib.Path({str(child_pid)!r})\n"
                                  "child = subprocess.Popen([sys.executable, '-c', "
                                  "'import os, time; os.setsid(); time.sleep(30)', "
                                  "str(pid_path)])\n"
                                  "pid_path.write_text(str(child.pid))\n")
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.write_registry()
        result = self.fixture.supervised()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("timeout after 1 seconds; cleanup failed:", result.stdout)
        self.assertIn("step output did not drain", result.stdout)
        self.stop_fixture_groups()
        self.assert_stopped(child_pid)

    def test_interruption_stops_the_step_group(self) -> None:
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=signum):
                self.check_interruption(signum)

    def wait_for(self, path: Path, timeout: float = 5) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if path.exists() and path.read_text(encoding="utf-8").strip():
                return
            time.sleep(0.05)
        self.fail(f"{path.name} did not appear with content")

    def interrupted_run(self, *args: str) -> tuple[int, Path, dict | None]:
        pid_file = self.fixture_pid("interrupted.pid")
        report = self.fixture.root / "interrupted.json"
        self.fixture.write_script("second.py", "import os, pathlib, time\n"
                                  f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                                  "time.sleep(30)\n")
        self.fixture.write_script("third.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.steps.append(self.fixture.step("gamma", ["fast"], "third.py"))
        self.fixture.write_registry()
        running = None
        with (tempfile.TemporaryFile(mode="w+t") as output,
              tempfile.TemporaryFile(mode="w+t") as errors):
            runner = subprocess.Popen(self.fixture.command("--report-file", str(report), *args),
                                      stdout=output, stderr=errors, start_new_session=True)
            try:
                self.wait_for(pid_file)
                if report.exists():
                    running = json.loads(report.read_text(encoding="utf-8"))
                os.kill(runner.pid, signal.SIGINT)
                runner.wait(timeout=6)
            finally:
                if runner.poll() is None:
                    os.killpg(runner.pid, signal.SIGKILL)
                    runner.wait(timeout=2)
        self.assert_stopped(pid_file)
        return runner.returncode, report, running

    def test_interrupted_v2_run_keeps_completed_interrupted_and_pending_steps(self) -> None:
        returncode, report, running = self.interrupted_run("--case-report")
        self.assertEqual(returncode, 130)
        self.assertIsNotNone(running, "no report while the second step ran")
        self.assertEqual(running["state"], "running")
        self.assertIsNone(running["exit_code"])
        self.assertEqual([step["id"] for step in running["steps"]], ["alpha"])
        self.assertEqual(running["context"]["selected_steps"], ["alpha", "beta", "gamma"])
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual((payload["state"], payload["exit_code"]), ("interrupted", 130))
        self.assertEqual(
            [(step["id"], step["status"], step["outcome"]) for step in payload["steps"]],
            [("alpha", "pass", "passed"), ("beta", "fail", "interrupted"), ("gamma", "skip", "not_run")],
        )
        self.assertEqual(payload["steps"][1]["reason"], "interrupted")

    def test_interrupted_v1_run_writes_no_report(self) -> None:
        returncode, report, running = self.interrupted_run()
        self.assertEqual(returncode, 130)
        self.assertIsNone(running)
        self.assertFalse(report.exists())

    def test_interrupted_parallel_run_marks_every_step_in_flight(self) -> None:
        report = self.fixture.root / "parallel.json"
        pid_files = []
        for name in ("beta", "gamma"):
            pid_file = self.fixture_pid(f"hung-{name}.pid")
            pid_files.append(pid_file)
            self.fixture.write_script(f"{name}.py", "import os, pathlib, time\n"
                                      f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                                      "time.sleep(30)\n")
            self.fixture.steps.append(self.fixture.step(name, ["fast"], f"{name}.py"))
        self.fixture.write_script("zeta.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("zeta", ["fast"], "zeta.py"))
        self.fixture.write_registry()
        with (tempfile.TemporaryFile(mode="w+t") as output,
              tempfile.TemporaryFile(mode="w+t") as errors):
            runner = subprocess.Popen(
                self.fixture.command("--case-report", "--report-file", str(report), jobs=2),
                stdout=output, stderr=errors, start_new_session=True)
            try:
                for pid_file in pid_files:
                    self.wait_for(pid_file)
                os.kill(runner.pid, signal.SIGINT)
                runner.wait(timeout=8)
            finally:
                if runner.poll() is None:
                    os.killpg(runner.pid, signal.SIGKILL)
                    runner.wait(timeout=2)
        self.assertEqual(runner.returncode, 130)
        for pid_file in pid_files:
            self.assert_stopped(pid_file)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual((payload["state"], payload["exit_code"]), ("interrupted", 130))
        self.assertEqual(payload["context"]["jobs"], 2)
        self.assertEqual(
            [(step["id"], step["status"], step["outcome"]) for step in payload["steps"]],
            [("alpha", "pass", "passed"), ("beta", "fail", "interrupted"),
             ("gamma", "fail", "interrupted"), ("zeta", "skip", "not_run")],
        )

    def test_cancelled_step_stops_its_group_and_reports_interrupted(self) -> None:
        pid_file = self.fixture_pid("cancelled.pid")
        command = [sys.executable, "-c",
                   "import os, pathlib, time\n"
                   f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                   "time.sleep(30)\n"]
        cancel = threading.Event()
        outcomes = []
        worker = threading.Thread(target=lambda: outcomes.append(RUN_TESTS._run_posix_step(
            command, repo_root=self.fixture.root, env=dict(os.environ), timeout_seconds=30, cancel=cancel)))
        worker.start()
        self.wait_for(pid_file)
        cancel.set()
        worker.join(timeout=6)
        self.assertFalse(worker.is_alive(), "cancelled step did not return")
        self.assertEqual(outcomes[0][2:], (None, "interrupted", "interrupted", None))
        self.assert_stopped(pid_file)

    def test_signal_during_a_capability_probe_leaves_an_interrupted_report(self) -> None:
        pid_file = self.fixture_pid("probe.pid")
        report = self.fixture.root / "probe.json"
        self.fixture.write_script("probe.py", "import os, pathlib, time\n"
                                  f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                                  "time.sleep(30)\n")
        self.fixture.capabilities = {
            "slow": {"command": "{python}", "probe": ["{python}", "{repo}/tests/probe.py"]},
        }
        self.fixture.steps[0]["requires"] = ["slow"]
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.write_registry()
        with (tempfile.TemporaryFile(mode="w+t") as output,
              tempfile.TemporaryFile(mode="w+t") as errors):
            runner = subprocess.Popen(
                self.fixture.command("--case-report", "--report-file", str(report)),
                stdout=output, stderr=errors, start_new_session=True)
            try:
                self.wait_for(pid_file)
                os.kill(runner.pid, signal.SIGTERM)
                runner.wait(timeout=6)
            finally:
                if runner.poll() is None:
                    os.killpg(runner.pid, signal.SIGKILL)
                    runner.wait(timeout=2)
        self.assertEqual(runner.returncode, 128 + signal.SIGTERM)
        self.assert_stopped(pid_file)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual((payload["state"], payload["exit_code"]), ("interrupted", 128 + signal.SIGTERM))
        self.assertEqual([(step["id"], step["outcome"]) for step in payload["steps"]],
                         [("alpha", "interrupted"), ("beta", "not_run")])

    def test_launch_failure_is_recorded_and_the_run_continues(self) -> None:
        self.fixture.steps[0]["argv"] = ["{repo}/tests/missing-tool"]
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.write_registry()
        report = self.fixture.root / "launch.json"
        result = self.fixture.supervised("--case-report", "--report-file", str(report))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("FAIL alpha: cannot execute step:", result.stdout)
        self.assertIn("PASS beta", result.stdout)
        step = json.loads(report.read_text(encoding="utf-8"))["steps"][0]
        self.assertEqual((step["status"], step["outcome"]), ("fail", "launch_error"))
        self.assertEqual(step["termination"]["kind"], "launch_error")
        self.assertEqual(step["case_report"], {"status": "unsupported-argv"})

    def test_noisy_timed_out_step_output_is_bounded(self) -> None:
        self.fixture.write_script("pass.py", "import sys\n"
                                  "while True:\n"
                                  "    sys.stdout.write('x' * 1023 + '\\n')\n")
        self.fixture.steps[0]["timeout_seconds"] = 1
        self.fixture.write_registry()
        result = self.fixture.supervised()
        self.assertEqual(result.returncode, 1, result.stderr[-2000:])
        self.assertIn("FAIL alpha: timeout after 1 seconds", result.stdout)
        self.assertRegex(result.stdout, r"\[runner: \d+ bytes of step output omitted\]")
        self.assertLess(len(result.stdout), RUN_TESTS.STEP_OUTPUT_LIMIT_BYTES + 65536)

    def test_large_output_from_a_passing_step_is_bounded(self) -> None:
        self.fixture.write_script("pass.py", "import sys\n"
                                  "for _ in range(3 * 1024):\n"
                                  "    sys.stdout.write('y' * 1023 + '\\n')\n"
                                  "    sys.stderr.write('z' * 1023 + '\\n')\n"
                                  "sys.stdout.write('final line\\n')\n"
                                  "sys.stderr.write('final error line\\n')\n")
        self.fixture.write_registry()
        result = self.fixture.supervised()
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("PASS alpha", result.stdout)
        for stream in (result.stdout, result.stderr):
            self.assertRegex(stream, r"\[runner: \d+ bytes of step output omitted\]")
            self.assertLess(len(stream), RUN_TESTS.STEP_OUTPUT_LIMIT_BYTES + 65536)
        self.assertIn("final line", result.stdout)
        self.assertIn("final error line", result.stderr)

    def test_report_write_failure_returns_two(self) -> None:
        report = self.fixture.root / "report-directory"
        report.mkdir()
        for case_report in (True, False):
            with self.subTest(case_report=case_report):
                args = ["--case-report"] if case_report else []
                result = self.fixture.supervised(*args, "--report-file", str(report))
                self.assertEqual(result.returncode, 2)
                self.assertIn("ERROR: cannot write report", result.stderr)
                if case_report:
                    self.assertIn("WARNING: cannot update report", result.stderr)

    def check_interruption(self, signum: int) -> None:
        pid_file = self.fixture_pid(f"interrupt-{signum}.pid")
        self.fixture.write_script("pass.py", "import os, pathlib, time\n"
                                  f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
                                  "time.sleep(30)\n")
        self.fixture.write_registry()
        sentinel = self.start_sentinel()
        with (tempfile.TemporaryFile(mode="w+t") as output,
              tempfile.TemporaryFile(mode="w+t") as errors):
            runner = subprocess.Popen(self.fixture.command(), stdout=output, stderr=errors,
                                      start_new_session=True)
            try:
                deadline = time.monotonic() + 5
                while not pid_file.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(pid_file.exists(), "step did not start")
                os.kill(runner.pid, signum)
                runner.wait(timeout=6)
                self.assertNotEqual(runner.returncode, 0)
                self.assert_stopped(pid_file)
                self.assertIsNone(sentinel.poll(), "unrelated process was stopped")
            finally:
                if runner.poll() is None:
                    os.killpg(runner.pid, signal.SIGKILL)
                    runner.wait(timeout=2)


class FakePipes:
    def __init__(self, drains) -> None:
        self.drains = list(drains)

    def drain(self, until: float) -> bool:
        outcome = self.drains.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def text(self) -> tuple[str, str]:
        return "out", "err"


class WindowsStepSupervisionTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict(os.environ, {"SYSTEMROOT": "C:\\Windows"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.process = mock.Mock(pid=4242, returncode=0)

    def launch(self, drains, *, taskkill=(), popen_error=None):
        with (mock.patch.object(RUN_TESTS.subprocess, "Popen", side_effect=popen_error,
                                return_value=self.process) as popen,
              mock.patch.object(RUN_TESTS, "_ThreadedPipes", return_value=FakePipes(drains)),
              mock.patch.object(RUN_TESTS.subprocess, "run", side_effect=list(taskkill)) as run):
            result = RUN_TESTS._run_windows_step(["step.exe"], repo_root=Path("C:/repo"),
                                                 env={"PATH": "C:/bin"}, timeout_seconds=3)
        return result, popen, run

    def test_completed_step_runs_in_its_own_process_group(self) -> None:
        result, popen, run = self.launch([True])
        self.assertEqual(result, ("out", "err", 0, None, "exited", None))
        self.assertEqual(popen.call_args.kwargs["creationflags"], RUN_TESTS.WINDOWS_NEW_PROCESS_GROUP)
        self.assertNotIn("text", popen.call_args.kwargs)
        run.assert_not_called()

    def test_timeout_kills_the_owned_tree_by_pid(self) -> None:
        for code in (0, 128):
            with self.subTest(taskkill=code):
                result, _, run = self.launch([False, True], taskkill=[subprocess.CompletedProcess([], code)])
                self.assertEqual(result, ("out", "err", None, "timeout after 3 seconds", "timeout", None))
                taskkill = str(Path("C:\\Windows") / "System32" / "taskkill.exe")
                self.assertEqual(run.call_args.args[0], [taskkill, "/T", "/F", "/PID", "4242"])
                self.assertEqual(run.call_args.kwargs["cwd"], "C:\\Windows")
                self.assertEqual(run.call_args.kwargs["timeout"], RUN_TESTS.WINDOWS_TASKKILL_TIMEOUT_SECONDS)
                self.process.kill.assert_not_called()

    def test_parent_outliving_its_output_is_a_timeout(self) -> None:
        self.process.wait.side_effect = subprocess.TimeoutExpired("step.exe", 3)
        result, _, run = self.launch([True, True], taskkill=[subprocess.CompletedProcess([], 0)])
        self.assertEqual(result[4], "timeout")
        run.assert_called_once()

    def test_taskkill_problems_fall_back_to_the_step_process(self) -> None:
        for outcome, fragment in (
            (FileNotFoundError(2, "missing"), "cannot run taskkill"),
            (subprocess.TimeoutExpired("taskkill", 10), "taskkill did not finish"),
            (subprocess.CompletedProcess([], 1), "taskkill exited 1"),
        ):
            with self.subTest(fragment=fragment):
                self.process.kill.reset_mock()
                result, _, _ = self.launch([False, True], taskkill=[outcome])
                self.process.kill.assert_called_once_with()
                self.assertEqual(result[4], "timeout")
                self.assertIn(fragment, result[5])
                self.assertIn("stopped only the step process", result[3])

    def test_undrained_output_is_reported_without_closing_pipes(self) -> None:
        result, _, _ = self.launch([False, False], taskkill=[subprocess.CompletedProcess([], 0)])
        self.assertEqual(result[:2], ("out", "err"))
        self.assertEqual(result[5], "step output did not drain")
        self.process.stdout.close.assert_not_called()
        self.process.stderr.close.assert_not_called()

    def test_launch_failure_is_reported(self) -> None:
        result, _, run = self.launch([], popen_error=FileNotFoundError(2, "missing"))
        self.assertEqual(result[2:5], (None, "cannot execute step: [Errno 2] missing", "launch_error"))
        run.assert_not_called()

    def test_interruption_stops_the_tree_and_propagates(self) -> None:
        with (mock.patch.object(RUN_TESTS.subprocess, "Popen", return_value=self.process),
              mock.patch.object(RUN_TESTS, "_ThreadedPipes", return_value=FakePipes([KeyboardInterrupt(), True])),
              mock.patch.object(RUN_TESTS.subprocess, "run",
                                return_value=subprocess.CompletedProcess([], 0)) as run):
            with self.assertRaises(KeyboardInterrupt):
                RUN_TESTS._run_windows_step(["step.exe"], repo_root=Path("C:/repo"), env={}, timeout_seconds=3)
        self.assertEqual(run.call_args.args[0][1:], ["/T", "/F", "/PID", "4242"])

    def cancelled_launch(self, drains, *, cancelled: bool):
        cancel = threading.Event()
        if cancelled:
            cancel.set()
        with (mock.patch.object(RUN_TESTS.subprocess, "Popen", return_value=self.process),
              mock.patch.object(RUN_TESTS, "_ThreadedPipes", return_value=FakePipes(drains)),
              mock.patch.object(RUN_TESTS.subprocess, "run",
                                return_value=subprocess.CompletedProcess([], 0)) as run):
            result = RUN_TESTS._run_windows_step(["step.exe"], repo_root=Path("C:/repo"), env={},
                                                 timeout_seconds=3, cancel=cancel)
        return result, run

    def test_cancelled_step_kills_its_own_tree_and_reports_interrupted(self) -> None:
        result, run = self.cancelled_launch([False, True], cancelled=True)
        self.assertEqual(result, ("out", "err", None, "interrupted", "interrupted", None))
        self.assertEqual(run.call_args.args[0][1:], ["/T", "/F", "/PID", "4242"])

        result, _ = self.cancelled_launch([False, False], cancelled=True)
        self.assertEqual(result[3:], ("interrupted; cleanup failed: step output did not drain",
                                      "interrupted", "step output did not drain"))

    def test_uncancelled_step_drains_in_slices_until_it_exits(self) -> None:
        result, run = self.cancelled_launch([False, False, True], cancelled=False)
        self.assertEqual(result, ("out", "err", 0, None, "exited", None))
        run.assert_not_called()

    def test_concurrent_cancelled_steps_each_kill_their_own_tree(self) -> None:
        processes = [mock.Mock(pid=4242, returncode=0), mock.Mock(pid=4343, returncode=0)]
        cancel = threading.Event()
        cancel.set()
        with (mock.patch.object(RUN_TESTS.subprocess, "Popen", side_effect=processes),
              mock.patch.object(RUN_TESTS, "_ThreadedPipes",
                                side_effect=lambda process: FakePipes([False, True])),
              mock.patch.object(RUN_TESTS.subprocess, "run",
                                return_value=subprocess.CompletedProcess([], 0)) as run):
            workers = [
                threading.Thread(target=RUN_TESTS._run_windows_step, args=(["step.exe"],),
                                 kwargs={"repo_root": Path("C:/repo"), "env": {},
                                         "timeout_seconds": 3, "cancel": cancel})
                for _ in processes
            ]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=5)
        self.assertFalse(any(worker.is_alive() for worker in workers))
        self.assertEqual(sorted(call.args[0][1:] for call in run.call_args_list),
                         [["/T", "/F", "/PID", "4242"], ["/T", "/F", "/PID", "4343"]])


class BoundedOutputTests(unittest.TestCase):
    def test_keeps_the_tail_and_counts_dropped_bytes(self) -> None:
        output = RUN_TESTS._BoundedOutput()
        limit = RUN_TESTS.STEP_OUTPUT_LIMIT_BYTES
        chunk = 100_000
        for index in range(40):
            output.add(bytes([65 + index % 26]) * chunk)
        self.assertLess(output.size, limit + chunk)
        text = output.text()
        omitted = 40 * chunk - limit
        self.assertTrue(text.startswith(f"[runner: {omitted} bytes of step output omitted]\n"))
        self.assertEqual(len(text.split("\n", 1)[1]), limit)
        self.assertTrue(text.endswith(chr(65 + 39 % 26) * 10))

    def test_short_output_is_unchanged_and_crlf_is_normalized(self) -> None:
        output = RUN_TESTS._BoundedOutput()
        output.add("caf\u00e9\r\nok\r\n".encode("utf-8"))
        self.assertEqual(output.text(), "caf\u00e9\nok\n")


class ThreadedPipesTests(unittest.TestCase):
    def test_reads_to_eof_and_closes_each_stream(self) -> None:
        process = mock.Mock(stdout=io.BufferedReader(io.BytesIO(b"x" * 300_000)),
                            stderr=io.BufferedReader(io.BytesIO(b"err\r\n")))
        pipes = RUN_TESTS._ThreadedPipes(process)
        self.assertTrue(pipes.drain(time.monotonic() + 5))
        self.assertEqual(pipes.text(), ("x" * 300_000, "err\n"))
        self.assertTrue(process.stdout.closed and process.stderr.closed)

    def test_drain_returns_at_the_deadline_while_a_writer_holds_the_pipe(self) -> None:
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)
        process = mock.Mock(stdout=os.fdopen(read_end, "rb"), stderr=io.BufferedReader(io.BytesIO(b"")))
        pipes = RUN_TESTS._ThreadedPipes(process)
        os.write(write_end, b"partial\n")
        started = time.monotonic()
        self.assertFalse(pipes.drain(started + 0.5))
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(pipes.text()[0], "partial\n")


class RunnerCrashEvidenceTests(unittest.TestCase):
    LAUNCHER = "_run_windows_step" if RUN_TESTS.IS_WINDOWS else "_run_posix_step"

    def steps(self, names=("alpha", "beta")):
        return tuple(
            RUN_TESTS.Step(name, ("fast",), ("{python}", "-c", "pass"), ("tests/x.py",), RUN_TESTS.PLATFORMS, ())
            for name in names
        )

    def run_steps(self, snapshots: list, *, names=("alpha", "beta"), jobs: int = 1, **patches):
        steps = self.steps(names)
        with contextlib.ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(mock.patch.object(RUN_TESTS, name, value))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            return RUN_TESTS.run_steps(RUN_TESTS.Registry({}, steps), steps, repo_root=REPO_ROOT,
                                       require_capabilities=False, required_capabilities=frozenset(),
                                       progress=snapshots.append, jobs=jobs)

    def test_runner_crash_with_two_steps_in_flight_interrupts_both(self) -> None:
        both_started = threading.Barrier(2)

        def launcher(command, *, repo_root, env, timeout_seconds, cancel):
            if both_started.wait(timeout=5) == 0:
                raise RuntimeError("bug")
            cancel.wait(5)
            return ("", "", None, "interrupted", "interrupted", None)

        snapshots = []
        with self.assertRaises(RuntimeError):
            self.run_steps(snapshots, names=("alpha", "beta", "gamma"), jobs=2,
                           **{self.LAUNCHER: launcher})
        final = snapshots[-1]
        self.assertEqual((final.state, final.exit_code), ("crashed", 1))
        self.assertEqual([(result.step.step_id, result.outcome, result.reason) for result in final.steps],
                         [("alpha", "interrupted", "runner crashed: RuntimeError"),
                          ("beta", "interrupted", "runner crashed: RuntimeError"),
                          ("gamma", "not_run", "not run: the run stopped early")])

    def test_runner_crash_records_crashed_state_and_reraises(self) -> None:
        snapshots = []
        with self.assertRaises(RuntimeError):
            self.run_steps(snapshots, **{self.LAUNCHER: mock.Mock(side_effect=RuntimeError("bug"))})
        final = snapshots[-1]
        self.assertEqual((final.state, final.exit_code), ("crashed", 1))
        self.assertEqual([(result.step.step_id, result.outcome, result.reason) for result in final.steps],
                         [("alpha", "interrupted", "runner crashed: RuntimeError"),
                          ("beta", "not_run", "not run: the run stopped early")])

    def test_keyboard_interrupt_records_interrupted_state(self) -> None:
        snapshots = []
        ok = ("", "", 0, None, "exited", None)
        with self.assertRaises(KeyboardInterrupt):
            self.run_steps(snapshots, **{self.LAUNCHER: mock.Mock(side_effect=[ok, KeyboardInterrupt()])})
        self.assertEqual(snapshots[0].state, "running")
        final = snapshots[-1]
        self.assertEqual((final.state, final.exit_code), ("interrupted", 130))
        self.assertEqual([result.outcome for result in final.steps], ["passed", "interrupted"])

    def test_system_exit_code_is_recorded(self) -> None:
        for code, expected in ((143, 143), (None, 0), ("stop", 1)):
            with self.subTest(code=code):
                snapshots = []
                with self.assertRaises(SystemExit):
                    self.run_steps(snapshots, **{self.LAUNCHER: mock.Mock(side_effect=SystemExit(code))})
                self.assertEqual((snapshots[-1].state, snapshots[-1].exit_code), ("interrupted", expected))

    @unittest.skipIf(os.name == "nt", "POSIX signal handlers")
    def test_signal_while_a_worker_starts_is_reported_as_an_interruption(self) -> None:
        if threading.current_thread() is not threading.main_thread():
            self.skipTest("signal handlers need the main thread")

        class SignalledThread(threading.Thread):
            fails_to_start = False

            def start(self) -> None:
                if getattr(signal.getsignal(signal.SIGTERM), "__name__", "") != "stop_run":
                    raise AssertionError("the runner did not install its SIGTERM handler")
                os.kill(os.getpid(), signal.SIGTERM)
                if self.fails_to_start:
                    raise RuntimeError("can't start new thread")
                super().start()

        launched = []

        def launcher(command, *, repo_root, env, timeout_seconds, cancel):
            launched.append(command)
            cancel.wait(5)
            return ("", "", None, "interrupted", "interrupted", None)

        shim = mock.Mock(wraps=threading, Thread=SignalledThread)
        for fails_to_start in (False, True):
            with self.subTest(fails_to_start=fails_to_start):
                SignalledThread.fails_to_start = fails_to_start
                snapshots = []
                with self.assertRaises(SystemExit) as raised:
                    self.run_steps(snapshots, threading=shim, **{self.LAUNCHER: launcher})
                self.assertEqual(raised.exception.code, 128 + signal.SIGTERM)
                final = snapshots[-1]
                self.assertEqual((final.state, final.exit_code), ("interrupted", 128 + signal.SIGTERM))
                self.assertEqual(
                    [(result.step.step_id, result.outcome, result.reason) for result in final.steps],
                    [("alpha", "interrupted", "interrupted"),
                     ("beta", "not_run", "not run: the run stopped early")])
                self.assertEqual(launched, [])

    def test_windows_ntstatus_exit_is_a_crash(self) -> None:
        access_violation = ("", "", 0xC0000005, None, "exited", None)
        ordinary = ("", "", 3, None, "exited", None)
        result = self.run_steps([], IS_WINDOWS=True,
                                _run_windows_step=mock.Mock(side_effect=[access_violation, ordinary]))
        self.assertEqual([step.outcome for step in result.steps], ["crash", "failed"])
        self.assertEqual(result.steps[0].termination["kind"], "exited")


class RunnerParallelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = RunnerFixture()
        self.addCleanup(self.fixture.cleanup)
        self.shared = self.fixture.root / "shared"
        self.shared.mkdir()
        self.fixture.write_script(
            "overlap.py",
            "import pathlib, sys, time\n"
            f"shared = pathlib.Path({str(self.shared)!r})\n"
            "name, peer, wait = sys.argv[1], sys.argv[2], float(sys.argv[3])\n"
            "def log(event):\n"
            "    with (shared / 'events.log').open('a', encoding='utf-8') as handle:\n"
            "        handle.write(f'{event} {name}\\n')\n"
            "own = shared / f'started-{name}'\n"
            "own.write_text('', encoding='utf-8')\n"
            "if peer == '-':\n"
            "    log('start')\n"
            "    time.sleep(wait)\n"
            "    ok = list(shared.glob('started-*')) == [own]\n"
            "    log('end')\n"
            "    own.unlink()\n"
            "else:\n"
            "    deadline = time.monotonic() + wait\n"
            "    while time.monotonic() < deadline and not (shared / f'started-{peer}').exists():\n"
            "        time.sleep(0.02)\n"
            "    ok = (shared / f'started-{peer}').exists()\n"
            "raise SystemExit(0 if ok else 1)\n",
        )
        self.fixture.steps = []

    def add_step(self, name: str, peer: str, wait: str, *, suites=("fast",), **extra: object) -> None:
        step = self.fixture.step(name, list(suites), "overlap.py", **extra)
        step["argv"] += [name, peer, wait]
        self.fixture.steps.append(step)

    def events(self) -> list[str]:
        log = self.shared / "events.log"
        lines = log.read_text(encoding="utf-8").splitlines()
        log.unlink()
        for marker in self.shared.glob("started-*"):
            marker.unlink()
        return lines

    def test_jobs_overlap_steps_and_keep_serial_steps_alone(self) -> None:
        self.add_step("a-pair", "b-pair", "20")
        self.add_step("b-pair", "a-pair", "20")
        self.add_step("z-alone", "-", "0.5", serial=True)
        self.fixture.write_registry()
        report = self.fixture.root / "parallel.json"
        result = self.fixture.run("--case-report", "--report-file", str(report), jobs=3)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.events(), ["start z-alone", "end z-alone"])
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["context"]["jobs"], 3)
        self.assertEqual(payload["context"]["selected_steps"], ["a-pair", "b-pair", "z-alone"])
        self.assertEqual([(step["id"], step["outcome"]) for step in payload["steps"]],
                         [("a-pair", "passed"), ("b-pair", "passed"), ("z-alone", "passed")])
        for name in ("a-pair", "b-pair", "z-alone"):
            self.assertEqual(result.stdout.count(f"RUN  {name}\n"), 1)
            self.assertEqual(result.stdout.count(f"PASS {name}\n"), 1)

    def test_only_the_fast_suite_defaults_to_more_than_one_job(self) -> None:
        others = [suite for suite in (*RUN_TESTS.SUITES, "all") if suite != "fast"]
        for cpus, expected in ((None, 1), (1, 1), (2, 2), (4, 4), (16, 4)):
            with self.subTest(cpus=cpus), mock.patch.object(RUN_TESTS.os, "cpu_count", return_value=cpus):
                self.assertEqual(RUN_TESTS.parse_args([]).jobs, expected)
                self.assertEqual(RUN_TESTS.parse_args(["fast"]).jobs, expected)
                self.assertEqual(RUN_TESTS.parse_args(["fast", "--jobs", "1"]).jobs, 1)
                self.assertEqual([RUN_TESTS.parse_args([suite]).jobs for suite in others], [1] * len(others))
                self.assertEqual(RUN_TESTS.parse_args(["all", "--jobs", "3"]).jobs, 3)

    def test_one_job_and_the_non_fast_default_run_steps_in_registry_order(self) -> None:
        self.add_step("a-plain", "-", "0", suites=("fast", "integration"))
        self.add_step("z-alone", "-", "0", suites=("fast", "integration"), serial=True)
        self.fixture.write_registry()
        in_order = ["start a-plain", "end a-plain", "start z-alone", "end z-alone"]
        for suite, jobs in (("integration", None), ("fast", 1)):
            with self.subTest(suite=suite, jobs=jobs):
                result = self.fixture.run(suite, jobs=jobs)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.events(), in_order)
        result = self.fixture.run(jobs=2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.events(), in_order[2:] + in_order[:2])

    def test_jobs_must_be_a_positive_integer(self) -> None:
        self.add_step("a-plain", "-", "0")
        self.fixture.write_registry()
        for value in ("0", "-1", "two"):
            with self.subTest(jobs=value):
                result = self.fixture.run("--jobs", value, "--list")
                self.assertEqual(result.returncode, 2)
                self.assertIn("must be a positive integer", result.stderr)


class ReportReplaceRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.report = Path(temporary.name) / "report.json"
        step = RUN_TESTS.Step("alpha", ("fast",), ("x",), ("tests/x.py",), RUN_TESTS.PLATFORMS, ())
        self.result = RUN_TESTS.RunResult("linux", (RUN_TESTS.StepResult(step, "pass", None, 0),))

    def test_windows_retries_a_locked_report_then_replaces_it(self) -> None:
        real_replace = os.replace
        attempts = []

        def flaky(source, destination):
            attempts.append(source)
            if len(attempts) < 3:
                raise PermissionError(13, "in use")
            real_replace(source, destination)

        with (mock.patch.object(RUN_TESTS, "IS_WINDOWS", True),
              mock.patch.object(RUN_TESTS.os, "replace", side_effect=flaky),
              mock.patch.object(RUN_TESTS.time, "sleep") as sleep):
            RUN_TESTS.write_report(self.report, "fast", self.result)
        self.assertEqual(len(attempts), 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.05, 0.2])
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8"))["exit_code"], 0)

    def test_retry_gives_up_and_posix_does_not_retry(self) -> None:
        for platform_name, expected_attempts in (("nt", 4), ("posix", 1)):
            with self.subTest(platform=platform_name):
                attempts = []

                def locked(source, destination):
                    attempts.append(source)
                    raise PermissionError(13, "in use")

                with (mock.patch.object(RUN_TESTS, "IS_WINDOWS", platform_name == "nt"),
                      mock.patch.object(RUN_TESTS.os, "replace", side_effect=locked),
                      mock.patch.object(RUN_TESTS.time, "sleep")):
                    with self.assertRaises(PermissionError):
                        RUN_TESTS.write_report(self.report, "fast", self.result)
                self.assertEqual(len(attempts), expected_attempts)
                self.assertEqual(list(self.report.parent.glob(".report.json.*")), [])


class TestRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = RunnerFixture()

    def tearDown(self) -> None:
        self.fixture.cleanup()

    def test_default_suite_and_all_are_deterministic(self) -> None:
        default = self.fixture.run()
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertIn("PASS alpha", default.stdout)
        self.assertIn("SUMMARY pass=1 skip=0 fail=0", default.stdout)

        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["integration"], "second.py"))
        self.fixture.write_registry()
        all_result = self.fixture.run("all")
        self.assertEqual(all_result.returncode, 0, all_result.stderr)
        self.assertEqual(all_result.stdout.count("PASS alpha"), 1)
        self.assertLess(all_result.stdout.index("PASS alpha"), all_result.stdout.index("PASS beta"))

    def test_list_validates_without_executing(self) -> None:
        self.fixture.write_script("pass.py", "raise SystemExit(19)\n")
        result = self.fixture.run("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("alpha\tfast,integration", result.stdout)
        self.assertIn("Selected steps: 1", result.stdout)
        self.assertNotIn("PASS alpha", result.stdout)

    def test_step_filter_runs_named_steps_and_reports_partial(self) -> None:
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.write_script("third.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.steps.append(self.fixture.step("delta", ["integration"], "third.py"))
        self.fixture.steps.append(self.fixture.step("gamma", ["fast"], "third.py"))
        self.fixture.write_registry()
        report = self.fixture.root / "partial.json"

        result = self.fixture.run("fast", "--step", "gamma", "--step", "alpha", "--step", "gamma",
                                  "--report-file", str(report))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS alpha", result.stdout)
        self.assertIn("PASS gamma", result.stdout)
        self.assertNotIn("beta", result.stdout)
        self.assertLess(result.stdout.index("PASS alpha"), result.stdout.index("PASS gamma"))
        self.assertIn("SUMMARY pass=2 skip=0 fail=0 partial=2/3", result.stdout)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["step_filter"], ["alpha", "gamma"])
        self.assertEqual([step["id"] for step in payload["steps"]], ["alpha", "gamma"])

        full = self.fixture.run("fast", "--report-file", str(report))
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertNotIn("partial=", full.stdout)
        self.assertNotIn("step_filter", json.loads(report.read_text(encoding="utf-8")))

        everything = self.fixture.run("all", "--step", "delta")
        self.assertEqual(everything.returncode, 0, everything.stderr)
        self.assertIn("partial=1/4", everything.stdout)

        v2 = self.fixture.run("fast", "--step", "beta", "--case-report", "--report-file", str(report))
        self.assertEqual(v2.returncode, 0, v2.stderr)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema_version"], 2)
        self.assertEqual(payload["context"]["step_filter"], ["beta"])
        self.assertEqual(payload["context"]["selected_steps"], ["beta"])
        self.assertEqual(payload["step_filter"], ["beta"])

    def test_step_filter_rejects_unknown_and_out_of_suite_steps(self) -> None:
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("delta", ["integration"], "second.py"))
        self.fixture.write_registry()
        cases = {
            ("--step", "missing"): "unknown step(s): missing",
            ("fast", "--step", "delta"): "outside suite 'fast': delta",
            ("--step", "Not-An-Id"): "invalid step id",
        }
        for args, message in cases.items():
            with self.subTest(args=args):
                result = self.fixture.run(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn(message, result.stderr)
                self.assertNotIn("PASS", result.stdout)

    def test_child_failure_returns_one(self) -> None:
        self.fixture.write_script("pass.py", "raise SystemExit(19)\n")
        result = self.fixture.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL alpha: exit 19", result.stdout)
        self.assertIn("SUMMARY pass=0 skip=0 fail=1", result.stdout)

    def test_utf8_child_output_preserves_results_and_report(self) -> None:
        report = self.fixture.root / "report.json"
        self.fixture.write_script(
            "pass.py",
            "import sys\n"
            "sys.stdout.buffer.write('stdout — ü\\n'.encode('utf-8'))\n"
            "sys.stderr.buffer.write('stderr — ü\\n'.encode('utf-8'))\n",
        )
        self.fixture.write_script(
            "fail.py",
            "import sys\n"
            "sys.stdout.buffer.write('failed — ü\\n'.encode('utf-8'))\n"
            "sys.stderr.buffer.write('diagnostic — ü\\n'.encode('utf-8'))\n"
            "raise SystemExit(23)\n",
        )
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "fail.py"))
        self.fixture.write_registry()

        result = self.fixture.run(
            "--report-file", str(report),
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        )

        self.assertEqual(result.returncode, 1, result.stderr)
        for value in ("stdout — ü", "failed — ü"):
            self.assertIn(value, result.stdout)
        for value in ("stderr — ü", "diagnostic — ü"):
            self.assertIn(value, result.stderr)
        self.assertIn("PASS alpha", result.stdout)
        self.assertIn("FAIL beta: exit 23", result.stdout)
        self.assertIn("SUMMARY pass=1 skip=0 fail=1", result.stdout)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["totals"], {"fail": 1, "pass": 1, "skip": 0})
        self.assertEqual([step["status"] for step in payload["steps"]], ["pass", "fail"])

    def test_invalid_registry_returns_two(self) -> None:
        self.fixture.steps[0]["argv"] = ["{python}", "{unsupported}"]
        self.fixture.write_registry()
        result = self.fixture.run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("ERROR:", result.stderr)
        self.assertIn("unsupported placeholder", result.stderr)

        self.fixture.steps[0]["argv"] = ["{}"]
        self.fixture.write_registry()
        empty = self.fixture.run()
        self.assertEqual(empty.returncode, 2)
        self.assertIn("unsupported placeholder", empty.stderr)

    def test_serial_is_a_boolean_step_key_and_unknown_keys_fail_validation(self) -> None:
        self.fixture.steps[0]["serial"] = True
        self.fixture.write_registry()
        registry = RUN_TESTS.load_registry(self.fixture.root, self.fixture.registry)
        self.assertEqual([step.serial for step in registry.steps], [True])
        self.assertFalse(RUN_TESTS.Step("x", ("fast",), ("x",), ("x",), RUN_TESTS.PLATFORMS, ()).serial)
        schema = json.loads((REPO_ROOT / "configs/schemas/test-suites.v2.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$defs"]["step"]["properties"]["serial"], {"type": "boolean"})
        self.assertEqual(set(schema["$defs"]["step"]["properties"]), RUN_TESTS.STEP_KEYS)

        for value in ("yes", 1, None):
            with self.subTest(serial=value):
                self.fixture.steps[0]["serial"] = value
                self.fixture.write_registry()
                invalid = self.fixture.run("--list")
                self.assertEqual(invalid.returncode, 2)
                self.assertIn("steps[0].serial must be a boolean", invalid.stderr)

        del self.fixture.steps[0]["serial"]
        self.fixture.steps[0]["serail"] = True
        self.fixture.write_registry()
        unknown = self.fixture.run("--list")
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("steps[0] has unsupported key(s): serail", unknown.stderr)

    def test_previous_registry_schema_version_is_rejected(self) -> None:
        payload = json.loads(self.fixture.registry.read_text(encoding="utf-8"))
        payload["$schema"] = "./schemas/test-suites.v1.schema.json"
        payload["schema_version"] = 1
        self.fixture.registry.write_text(json.dumps(payload), encoding="utf-8")
        previous = self.fixture.run("--list")
        self.assertEqual(previous.returncode, 2)
        self.assertIn("$schema must be './schemas/test-suites.v2.schema.json'", previous.stderr)

        payload["$schema"] = "./schemas/test-suites.v2.schema.json"
        self.fixture.registry.write_text(json.dumps(payload), encoding="utf-8")
        mismatched = self.fixture.run("--list")
        self.assertEqual(mismatched.returncode, 2)
        self.assertIn("schema_version must be 2", mismatched.stderr)

    def test_duplicate_ids_and_missing_covered_paths_fail_validation(self) -> None:
        self.fixture.steps.append(dict(self.fixture.steps[0]))
        self.fixture.write_registry()
        duplicate = self.fixture.run()
        self.assertEqual(duplicate.returncode, 2)
        self.assertIn("duplicates", duplicate.stderr)

        self.fixture.steps = [self.fixture.step("alpha", ["fast"], "missing.py")]
        self.fixture.write_registry()
        missing = self.fixture.run()
        self.assertEqual(missing.returncode, 2)
        self.assertIn("missing file", missing.stderr)

    def test_missing_capability_skips_locally_and_fails_when_required(self) -> None:
        self.fixture.capabilities = {"absent": {"command": "definitely-not-a-real-command"}}
        self.fixture.steps[0]["requires"] = ["absent"]
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(self.fixture.step("beta", ["fast"], "second.py"))
        self.fixture.write_registry()
        local = self.fixture.run()
        self.assertEqual(local.returncode, 0, local.stderr)
        self.assertIn("SKIP alpha: missing capability absent", local.stdout)
        report = self.fixture.root / "strict.json"
        strict = self.fixture.run("--require-capabilities", "--case-report", "--report-file", str(report))
        self.assertEqual(strict.returncode, 1)
        self.assertIn("FAIL alpha: missing capability absent", strict.stdout)
        self.assertIn("PASS beta", strict.stdout)
        steps = json.loads(report.read_text(encoding="utf-8"))["steps"]
        self.assertEqual([(step["id"], step["status"], step["outcome"]) for step in steps],
                         [("alpha", "fail", "missing_capability"), ("beta", "pass", "passed")])

    def test_guard_shim_does_not_satisfy_bd_capability(self) -> None:
        empty_bin = self.fixture.root / "empty-bin"
        empty_bin.mkdir()
        self.fixture.capabilities = {"bd": {"command": "bd", "probe": ["bd", "--version"]}}
        self.fixture.steps[0]["requires"] = ["bd"]
        self.fixture.write_registry()
        env = {**os.environ, "PATH": str(empty_bin), "BASH_FUNC_bd%%": "() { return 0; }"}

        skipped = self.fixture.run(env=env)
        self.assertEqual(skipped.returncode, 0, skipped.stderr)
        self.assertIn("SKIP alpha: missing capability bd (bd)", skipped.stdout)
        self.assertNotIn("RUN  alpha", skipped.stdout)

        strict = self.fixture.run("--require-capability", "bd", env=env)
        self.assertEqual(strict.returncode, 1, strict.stderr)
        self.assertIn("FAIL alpha: missing capability bd (bd)", strict.stdout)
        self.assertNotIn("RUN  alpha", strict.stdout)

    def test_windows_runtime_lookup_preserves_path_without_discovery(self) -> None:
        with mock.patch.object(RUN_TESTS, "IS_WINDOWS", True), \
                mock.patch.object(RUN_TESTS.shutil, "which") as which:
            for tool in ("node", "jq", "bd"):
                self.assertEqual(RUN_TESTS._runtime_lookup_path(tool, "inherited", self.fixture.root, REPO_ROOT), "inherited")
        which.assert_not_called()

    def test_absent_runtime_remains_optional_unless_required(self) -> None:
        for tool in ("node", "jq", "bd"):
            with self.subTest(tool=tool):
                self.fixture.capabilities = {tool: {"command": tool}}
                self.fixture.steps[0]["requires"] = [tool]
                self.fixture.write_registry()
                env = {**os.environ, "PATH": str(self.fixture.root / "empty-bin")}
                local = self.fixture.run(env=env)
                self.assertEqual(local.returncode, 0, local.stderr)
                self.assertIn(f"SKIP alpha: missing capability {tool}", local.stdout)
                required = self.fixture.run("--require-capability", tool, env=env)
                self.assertEqual(required.returncode, 1, required.stderr)
                self.assertIn(f"FAIL alpha: missing capability {tool}", required.stdout)

    def _mise_runtime_fixture(self, tool: str) -> tuple[dict[str, str], Path, Path]:
        root = (self.fixture.root / f"mise {tool} fixture with spaces").resolve()
        shim_bin = root / "custom-shims"
        install_bin = root / "installed" / "bin"
        host = root / "host"
        for directory in (shim_bin, install_bin, host):
            directory.mkdir(parents=True)
        (host / "trust-state").write_text("unchanged", encoding="utf-8")
        runtime = install_bin / tool
        runtime.write_text(
            f"#!{sys.executable}\nimport json, os\nprint(json.dumps(dict(os.environ)))\n",
            encoding="utf-8",
        )
        runtime.chmod(0o755)
        mise = shim_bin / "mise"
        mise.write_text(
            f"#!{sys.executable}\nimport json, os, pathlib, sys\n"
            f"if pathlib.Path(sys.argv[0]).name == {tool!r}: raise SystemExit(89)\n"
            "if sys.argv[1:] == ['--version']: print('mise fixture'); raise SystemExit(0)\n"
            f"assert sys.argv[1:] == ['which', {tool!r}]\n"
            f"assert os.environ['HOME'] == {str(host)!r}\n"
            f"assert pathlib.Path.cwd() == pathlib.Path({str(self.fixture.root.resolve())!r})\n"
            f"pathlib.Path({str(host / 'discovery.json')!r}).write_text(json.dumps(dict(os.environ)))\n"
            f"print({str(runtime)!r})\n",
            encoding="utf-8",
        )
        mise.chmod(0o755)
        (shim_bin / tool).symlink_to(mise)
        for name in ("bd", "dolt"):
            if name == tool:
                continue
            sibling = install_bin / name
            sibling.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            sibling.chmod(0o755)
        env = {**os.environ, "PATH": str(shim_bin), "HOME": str(host),
               "XDG_STATE_HOME": str(host), "MISE_TRUSTED_CONFIG_PATHS": str(host),
               "FIXTURE_SECRET_TOKEN": "host-only"}
        return env, runtime, host

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_mise_runtimes_resolve_before_isolation_and_capability_probe(self) -> None:
        for tool in ("node", "jq"):
            with self.subTest(tool=tool):
                self._assert_mise_runtime_resolves(tool)

    def _assert_mise_runtime_resolves(self, tool: str) -> None:
        env, runtime, host = self._mise_runtime_fixture(tool)
        self.fixture.capabilities = {tool: {"command": tool, "probe": [tool, "--version"]}}
        self.fixture.steps[0]["requires"] = [tool]
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib, shutil, subprocess\n"
            f"child = json.loads(subprocess.check_output([{tool!r}], text=True))\n"
            "assert child['HOME'] == os.environ['HOME']\n"
            f"assert pathlib.Path(shutil.which({tool!r})).resolve() == pathlib.Path({str(runtime)!r})\n"
            f"assert set(pathlib.Path(shutil.which({tool!r})).parent.iterdir()) == {{pathlib.Path(shutil.which({tool!r}))}}\n"
            "for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME'):\n"
            "    assert pathlib.Path(child[key]).is_relative_to(pathlib.Path(child['HOME']))\n"
            "    assert pathlib.Path(child[key]).is_dir()\n"
            "assert not any(key.startswith('MISE_') for key in child)\n"
            "assert 'FIXTURE_SECRET_TOKEN' not in child\n"
            "assert pathlib.Path(os.environ['PATH'].split(os.pathsep)[0]).name == 'guard-bin'\n"
            "for command in ('bd', 'dolt'):\n"
            "    assert subprocess.run([command], capture_output=True).returncode == 97\n",
        )
        self.fixture.write_registry()
        result = subprocess.run(
            self.fixture.command("--require-capability", tool), env=env,
            cwd=self.fixture.root.parent, check=False, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS alpha", result.stdout)
        discovery = json.loads((host / "discovery.json").read_text(encoding="utf-8"))
        self.assertEqual(discovery["HOME"], str(host))
        self.assertEqual(discovery["XDG_STATE_HOME"], str(host))
        self.assertEqual(discovery["FIXTURE_SECRET_TOKEN"], "host-only")
        self.assertEqual((host / "trust-state").read_text(encoding="utf-8"), "unchanged")

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_runtime_resolution_failures_retain_shim_with_bounded_diagnostic(self) -> None:
        for tool in ("node", "jq", "bd"):
            with self.subTest(tool=tool):
                self._assert_runtime_resolution_failures(tool)

    def _assert_runtime_resolution_failures(self, tool: str) -> None:
        env, runtime, _ = self._mise_runtime_fixture(tool)
        not_executable = runtime.parent / "not-executable"
        not_executable.write_text("data", encoding="utf-8")
        mise = Path(env["PATH"]) / "mise"
        cases = [
            subprocess.CompletedProcess([], 7, "", "secret-error"),
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "relative/node\n", ""),
            subprocess.CompletedProcess([], 0, f"{runtime}\nextra\n", ""),
            subprocess.CompletedProcess([], 0, "bad\0path", ""),
            subprocess.CompletedProcess([], 0, str(runtime.parent / "missing"), ""),
            subprocess.CompletedProcess([], 0, str(not_executable), ""),
            subprocess.CompletedProcess([], 0, str(runtime.parent), ""),
            subprocess.CompletedProcess([], 0, str(mise), ""),
            subprocess.TimeoutExpired("mise", 10),
            OSError("secret-error"),
        ]
        for index, outcome in enumerate(cases):
            with self.subTest(outcome=outcome), \
                    mock.patch.object(RUN_TESTS.subprocess, "run") as run, \
                    contextlib.redirect_stderr(io.StringIO()) as diagnostic:
                if isinstance(outcome, Exception):
                    run.side_effect = outcome
                else:
                    run.return_value = outcome
                actual = RUN_TESTS._runtime_lookup_path(tool, env["PATH"], self.fixture.root / str(index), REPO_ROOT)
                self.assertEqual(actual, env["PATH"])
                label = "Node" if tool == "node" else tool
                self.assertIn(f"retaining the inherited {label} selection", diagnostic.getvalue())
                self.assertNotIn("secret-error", diagnostic.getvalue())
                self.assertLess(len(diagnostic.getvalue()), 200)
                self.assertEqual(run.call_args.args[0], [str(mise), "which", tool])
                self.assertEqual(run.call_args.kwargs["timeout"], 10)
                self.assertEqual(run.call_args.kwargs["cwd"], REPO_ROOT)
                self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_failed_mise_lookup_does_not_skip_runtime_execution(self) -> None:
        for tool in ("node", "jq"):
            with self.subTest(tool=tool):
                self._assert_failed_mise_lookup_executes(tool)

    def _assert_failed_mise_lookup_executes(self, tool: str) -> None:
        env, _, _ = self._mise_runtime_fixture(tool)
        mise = Path(env["PATH"]) / "mise"
        mise.write_text("#!/bin/sh\nexit 89\n", encoding="utf-8")
        self.fixture.capabilities = {tool: {"command": tool}}
        self.fixture.steps[0]["requires"] = [tool]
        self.fixture.write_script(
            "pass.py", f"import subprocess\nraise SystemExit(subprocess.call([{tool!r}]))\n",
        )
        self.fixture.write_registry()
        result = self.fixture.run(env=env)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("RUN  alpha", result.stdout)
        self.assertIn("FAIL alpha: exit 89", result.stdout)
        label = "Node" if tool == "node" else tool
        self.assertIn(f"{label} shim resolution failed", result.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX executable fixture")
    def test_ordinary_or_absent_runtime_does_not_invoke_mise(self) -> None:
        for tool in ("node", "jq", "bd"):
            with self.subTest(tool=tool):
                self._assert_ordinary_or_absent_runtime(tool)

    def _assert_ordinary_or_absent_runtime(self, tool: str) -> None:
        env, runtime, _ = self._mise_runtime_fixture(tool)
        for lookup_path in (str(runtime.parent), str(self.fixture.root / "empty-bin")):
            with self.subTest(lookup_path=lookup_path), \
                    mock.patch.object(RUN_TESTS.subprocess, "run") as run:
                self.assertEqual(RUN_TESTS._runtime_lookup_path(tool, lookup_path, self.fixture.root, REPO_ROOT), lookup_path)
                run.assert_not_called()
        shim_bin = Path(env["PATH"])
        (shim_bin / tool).unlink()
        (shim_bin / tool).symlink_to(runtime)
        with mock.patch.object(RUN_TESTS.subprocess, "run") as run:
            self.assertEqual(RUN_TESTS._runtime_lookup_path(tool, str(shim_bin), self.fixture.root, REPO_ROOT), str(shim_bin))
            run.assert_not_called()

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_runtime_discovery_failures_are_independent(self) -> None:
        fixtures = {tool: self._mise_runtime_fixture(tool) for tool in ("node", "jq")}
        inherited = os.pathsep.join(fixtures[tool][0]["PATH"] for tool in ("node", "jq"))
        for failed_tool in ("node", "jq"):
            with self.subTest(failed_tool=failed_tool), \
                    mock.patch.dict(os.environ, {"PATH": inherited}), \
                    mock.patch.object(RUN_TESTS.subprocess, "run") as run, \
                    contextlib.redirect_stderr(io.StringIO()):
                def discover(argv, **kwargs):
                    self.assertEqual(argv[1:-1], ["which"])
                    tool = argv[-1]
                    return subprocess.CompletedProcess(argv, 7 if tool == failed_tool else 0,
                                                       str(fixtures[tool][1]), "")
                run.side_effect = discover
                sandbox = self.fixture.root / failed_tool
                sandbox.mkdir()
                env = RUN_TESTS.isolated_environment(self.fixture.root, sandbox)
                for tool in ("node", "jq"):
                    selected = Path(shutil.which(tool, path=env["PATH"]))
                    self.assertEqual(selected.resolve(),
                                     (Path(fixtures[tool][0]["PATH"]) / "mise") if tool == failed_tool
                                     else fixtures[tool][1])

    @unittest.skipIf(os.name == "nt", "POSIX symlink dispatch fixture")
    def test_capability_preserves_absolute_invocation_path(self) -> None:
        shim_bin = self.fixture.root / "command shims with spaces"
        shim_bin.mkdir()
        dispatcher = shim_bin / "dispatcher"
        dispatcher.write_text(
            f"#!{sys.executable}\nimport pathlib, sys\n"
            "assert pathlib.Path(sys.argv[0]).name == 'tool'\n"
            "assert sys.argv[1:] == ['--version']\n",
            encoding="utf-8",
        )
        dispatcher.chmod(0o755)
        invocation = shim_bin / "tool"
        invocation.symlink_to(dispatcher)
        nested = shim_bin / "nested"
        nested.mkdir()
        alias = self.fixture.root / "alias"
        alias.symlink_to(nested, target_is_directory=True)
        for lookup in (str(shim_bin), os.path.relpath(shim_bin), str(alias / "..")):
            for probe in ((), ("tool", "--version")):
                with self.subTest(lookup=lookup, probe=probe):
                    reason, selected = RUN_TESTS.capability_reason(
                        RUN_TESTS.Capability("tool", ("tool",), probe),
                        env=dict(os.environ), repo_root=self.fixture.root,
                        lookup_path=lookup,
                    )
                    self.assertIsNone(reason)
                    self.assertEqual(selected, str((Path(lookup) / "tool").absolute()))
                    subprocess.run([selected, "--version"], cwd=self.fixture.root, check=True)

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_mise_beads_handoff_preserves_isolation_and_guards(self) -> None:
        env, runtime, host = self._mise_runtime_fixture("bd")
        runtime.write_text(
            f"#!{sys.executable}\nimport json, os, sys\n"
            "assert sys.argv[1:] in (['--version'], ['init'])\n"
            "print(json.dumps(dict(os.environ)))\n",
            encoding="utf-8",
        )
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib, shutil, subprocess\n"
            "bd = os.environ['DOTFILES_TEST_BD']\n"
            "assert pathlib.Path(bd).is_absolute() and pathlib.Path(bd).name == 'bd'\n"
            f"assert pathlib.Path(bd).resolve() == pathlib.Path({str(runtime)!r})\n"
            "assert set(pathlib.Path(bd).parent.iterdir()) == {pathlib.Path(bd)}\n"
            "project = pathlib.Path(os.environ['TMPDIR']) / 'project'\n"
            "project.mkdir()\n"
            "child = json.loads(subprocess.check_output([bd, 'init'], cwd=project, text=True))\n"
            "assert child['HOME'] == os.environ['HOME']\n"
            "for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME'):\n"
            "    assert pathlib.Path(child[key]).is_relative_to(pathlib.Path(child['HOME']))\n"
            "    assert pathlib.Path(child[key]).is_dir()\n"
            "assert not any(key.startswith('MISE_') for key in child)\n"
            "assert 'FIXTURE_SECRET_TOKEN' not in child\n"
            "assert pathlib.Path(os.environ['PATH'].split(os.pathsep)[0]).name == 'guard-bin'\n"
            "for command in ('bd', 'dolt'):\n"
            "    assert 'guard-bin' in shutil.which(command)\n"
            "    assert subprocess.run([command], capture_output=True).returncode == 97\n",
        )
        self.fixture.write_script(
            "other.py",
            "import os, subprocess\n"
            "assert 'DOTFILES_TEST_BD' not in os.environ\n"
            "for command in ('bd', 'dolt'):\n"
            "    assert subprocess.run([command], capture_output=True).returncode == 97\n",
        )
        self.fixture.capabilities = {"bd": {"command": "bd", "probe": ["bd", "--version"]}}
        self.fixture.steps = [
            self.fixture.step("beads-isolated-worktree", ["fast"], "pass.py", requires=["bd"]),
            self.fixture.step("other", ["fast"], "other.py", requires=["bd"]),
        ]
        self.fixture.write_registry()
        result = subprocess.run(
            self.fixture.command("--require-capability", "bd"), env=env,
            cwd=self.fixture.root.parent, check=False, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS beads-isolated-worktree", result.stdout)
        self.assertIn("PASS other", result.stdout)
        discovery = json.loads((host / "discovery.json").read_text(encoding="utf-8"))
        self.assertEqual(discovery["HOME"], str(host))
        self.assertEqual(discovery["XDG_STATE_HOME"], str(host))
        self.assertEqual(discovery["FIXTURE_SECRET_TOKEN"], "host-only")
        self.assertEqual((host / "trust-state").read_text(encoding="utf-8"), "unchanged")

    @unittest.skipIf(os.name == "nt", "POSIX mise symlink fixture")
    def test_failed_mise_beads_discovery_probes_shim_not_mise(self) -> None:
        env, _, _ = self._mise_runtime_fixture("bd")
        mise = Path(env["PATH"]) / "mise"
        mise.write_text(
            f"#!{sys.executable}\nimport pathlib, sys\n"
            "if pathlib.Path(sys.argv[0]).name == 'bd': raise SystemExit(89)\n"
            "if sys.argv[1:] == ['--version']: raise SystemExit(0)\n"
            "raise SystemExit(7)\n",
            encoding="utf-8",
        )
        self.fixture.capabilities = {"bd": {"command": "bd", "probe": ["bd", "--version"]}}
        self.fixture.steps = [
            self.fixture.step("beads-isolated-worktree", ["fast"], "pass.py", requires=["bd"])
        ]
        self.fixture.write_registry()
        for required in (False, True):
            with self.subTest(required=required):
                result = self.fixture.run(*(["--require-capability", "bd"] if required else []), env=env)
                self.assertEqual(result.returncode, 1 if required else 0, result.stdout + result.stderr)
                label = "FAIL" if required else "SKIP"
                self.assertIn(f"{label} beads-isolated-worktree: capability probe failed for bd (exit 89)", result.stdout)
                self.assertNotIn("RUN  beads-isolated-worktree", result.stdout)
                self.assertIn("bd shim resolution failed", result.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX executable fixture")
    def test_isolated_beads_step_receives_real_executable_without_unblocking_path(self) -> None:
        fake_bin = self.fixture.root / "fake-bin"
        fake_bin.mkdir()
        fake_bd = fake_bin / "bd"
        fake_bd.write_text("#!/bin/sh\n[ \"$1\" = --version ]\n", encoding="utf-8")
        fake_bd.chmod(0o755)
        output = self.fixture.root / "bd-paths.json"
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib, shutil, subprocess\n"
            "bd = os.environ['DOTFILES_TEST_BD']\n"
            "guard = shutil.which('bd')\n"
            "result = subprocess.run([guard, '--version'], capture_output=True)\n"
            f"pathlib.Path({str(output)!r}).write_text(json.dumps({{"
            "'bd': bd, 'guard': guard, 'guard_exit': result.returncode, "
            "'bd_exit': subprocess.run([bd, '--version']).returncode}))\n",
        )
        self.fixture.capabilities = {"bd": {"command": "bd", "probe": ["bd", "--version"]}}
        self.fixture.steps = [
            self.fixture.step("beads-isolated-worktree", ["fast"], "pass.py", requires=["bd"])
        ]
        self.fixture.write_registry()
        env = {**os.environ, "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', os.defpath)}"}
        env["BASH_FUNC_bd%%"] = "() { return 88; }"

        result = self.fixture.run(env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS beads-isolated-worktree", result.stdout)
        actual = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(actual["bd"], str(fake_bd.absolute()))
        self.assertEqual(actual["bd_exit"], 0)
        self.assertEqual(actual["guard_exit"], 97)
        self.assertNotEqual(actual["guard"], actual["bd"])

        self.fixture.steps = [self.fixture.step("alpha", ["fast"], "pass.py")]
        self.fixture.write_script(
            "pass.py",
            "import os, shutil\n"
            "assert 'DOTFILES_TEST_BD' not in os.environ\n"
            "assert 'guard-bin' in (shutil.which('bd') or '')\n",
        )
        self.fixture.write_registry()
        other = self.fixture.run(env=env)
        self.assertEqual(other.returncode, 0, other.stderr)
        self.assertIn("PASS alpha", other.stdout)

    @unittest.skipIf(os.name == "nt", "POSIX executable fixture")
    def test_bd_probe_failure_skips_before_running_step(self) -> None:
        fake_bin = self.fixture.root / "fake-bin"
        fake_bin.mkdir()
        fake_bd = fake_bin / "bd"
        self.fixture.capabilities = {"bd": {"command": "bd", "probe": ["bd", "--version"]}}
        self.fixture.steps[0]["requires"] = ["bd"]
        self.fixture.write_registry()
        env = {**os.environ, "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', os.defpath)}"}

        for script, reason in (
            ("#!/bin/sh\nexit 97\n", "exit 97"),
            ("#!/nonexistent-bd-test-interpreter\n", "cannot execute"),
        ):
            with self.subTest(reason=reason):
                fake_bd.write_text(script, encoding="utf-8")
                fake_bd.chmod(0o755)
                result = self.fixture.run(env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"SKIP alpha: capability probe failed for bd ({reason})", result.stdout)
                self.assertNotIn("RUN  alpha", result.stdout)

    def test_capability_uses_first_available_command_alternative(self) -> None:
        self.fixture.capabilities = {
            "python-runtime": {
                "commands": ["definitely-not-a-real-command", "{python}"],
                "probe": ["ignored", "-c", "raise SystemExit(0)"],
            }
        }
        self.fixture.steps[0]["requires"] = ["python-runtime"]
        self.fixture.write_registry()

        result = self.fixture.run("--require-capability", "python-runtime")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS alpha", result.stdout)

    def test_capability_alternatives_remain_visible_in_strict_diagnostic(self) -> None:
        self.fixture.capabilities = {
            "absent": {"commands": ["missing-first", "missing-second"]}
        }
        self.fixture.steps[0]["requires"] = ["absent"]
        self.fixture.write_registry()

        result = self.fixture.run("--require-capabilities")

        self.assertEqual(result.returncode, 1)
        self.assertIn("missing-first or missing-second", result.stdout)

    def test_capability_rejects_mixed_forms_and_unknown_placeholders(self) -> None:
        self.fixture.capabilities = {
            "mixed": {"command": "python", "commands": ["python3"]}
        }
        self.fixture.write_registry()
        mixed = self.fixture.run()
        self.assertEqual(mixed.returncode, 2)
        self.assertIn("only one of command or commands", mixed.stderr)

        self.fixture.capabilities = {
            "invalid": {"commands": ["{unsupported}"]}
        }
        self.fixture.write_registry()
        invalid = self.fixture.run()
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("unsupported placeholder", invalid.stderr)

    def test_selected_capability_requirement_preserves_other_skips(self) -> None:
        self.fixture.capabilities = {
            "absent": {"command": "definitely-not-a-real-command"},
            "optional": {"command": "another-command-that-does-not-exist"},
        }
        self.fixture.steps[0]["requires"] = ["absent"]
        self.fixture.write_script("second.py", "raise SystemExit(0)\n")
        self.fixture.steps.append(
            self.fixture.step(
                "beta", ["fast"], "second.py", requires=["optional"]
            )
        )
        self.fixture.write_registry()

        required = self.fixture.run("--require-capability", "absent")
        self.assertEqual(required.returncode, 1)
        self.assertIn("FAIL alpha: missing capability absent", required.stdout)
        self.assertIn("SKIP beta: missing capability optional", required.stdout)

        optional = self.fixture.run("--require-capability", "optional")
        self.assertEqual(optional.returncode, 1)
        self.assertIn("SKIP alpha: missing capability absent", optional.stdout)
        self.assertIn("FAIL beta: missing capability optional", optional.stdout)

    def test_unknown_selected_capability_returns_two(self) -> None:
        result = self.fixture.run("--require-capability", "unknown")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown capability", result.stderr)

    def test_report_records_success_and_replaces_existing_file(self) -> None:
        report = self.fixture.root / "reports" / "result.json"
        report.parent.mkdir()
        report.write_text("stale\n", encoding="utf-8")

        result = self.fixture.run("--report-file", str(report))

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["selected_suites"], ["fast"])
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(payload["totals"], {"fail": 0, "pass": 1, "skip": 0})
        self.assertEqual(
            payload["steps"],
            [
                {
                    "covers": ["tests/pass.py"],
                    "exit_code": 0,
                    "id": "alpha",
                    "reason": None,
                    "status": "pass",
                    "suites": ["fast", "integration"],
                }
            ],
        )
        self.assertTrue(report.read_text(encoding="utf-8").endswith("\n"))

    def test_report_records_capability_skip_and_child_failure(self) -> None:
        report = self.fixture.root / "report.json"
        self.fixture.capabilities = {"absent": {"command": "not-a-real-command"}}
        self.fixture.steps[0]["requires"] = ["absent"]
        self.fixture.write_registry()

        skipped = self.fixture.run("--report-file", str(report))
        self.assertEqual(skipped.returncode, 0, skipped.stderr)
        skipped_payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(skipped_payload["steps"][0]["status"], "skip")
        self.assertIsNone(skipped_payload["steps"][0]["exit_code"])

        self.fixture.capabilities = {}
        self.fixture.steps[0].pop("requires")
        self.fixture.write_script("pass.py", "raise SystemExit(23)\n")
        self.fixture.write_registry()
        failed = self.fixture.run("--report-file", str(report))
        self.assertEqual(failed.returncode, 1)
        failed_payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(failed_payload["exit_code"], 1)
        self.assertEqual(failed_payload["steps"][0]["status"], "fail")
        self.assertEqual(failed_payload["steps"][0]["exit_code"], 23)

    def test_verbose_unittest_skip_remains_a_passing_report_step(self) -> None:
        self.fixture.write_script(
            "skip.py",
            "import unittest\n"
            "class Example(unittest.TestCase):\n"
            "    @unittest.skip('fixture runtime unavailable')\n"
            "    def test_optional_runtime(self): pass\n"
            "unittest.main()\n",
        )
        self.fixture.steps[0]["argv"] = ["{python}", "{repo}/tests/skip.py", "-v"]
        self.fixture.write_registry()
        report = self.fixture.root / "report.json"
        result = self.fixture.run("--require-capabilities", "--report-file", str(report))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skipped 'fixture runtime unavailable'", result.stdout + result.stderr)
        step = json.loads(report.read_text())["steps"][0]
        self.assertEqual(set(step), {"id", "suites", "covers", "status", "reason", "exit_code"})
        self.assertEqual(step["status"], "pass")
        self.assertIsNone(step["reason"])
        self.assertEqual(step["exit_code"], 0)

    def test_platform_mismatch_is_a_skip_even_when_capabilities_are_required(self) -> None:
        other = "windows" if os.name != "nt" else "linux"
        self.fixture.steps[0]["platforms"] = [other]
        self.fixture.write_registry()
        result = self.fixture.run("--require-capabilities")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SKIP alpha: requires platform", result.stdout)

    def test_child_argv_is_not_shell_interpolated(self) -> None:
        output = self.fixture.root / "argv.json"
        self.fixture.write_script(
            "pass.py",
            "import json, pathlib, sys\n"
            f"pathlib.Path({str(output)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
        )
        marker = self.fixture.root / "must-not-exist"
        self.fixture.steps[0]["argv"].append(f"literal;touch {marker}")
        self.fixture.write_registry()
        result = self.fixture.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), [f"literal;touch {marker}"])
        self.assertFalse(marker.exists())

    def test_repeated_argv_tokens_are_allowed(self) -> None:
        self.fixture.steps[0]["argv"].extend(["repeat", "repeat"])
        self.fixture.write_registry()
        result = self.fixture.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS alpha", result.stdout)

    def test_child_environment_is_synthetic_and_blocks_beads_commands(self) -> None:
        output = self.fixture.root / "environment.json"
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib, shutil, subprocess\n"
            "blocked = shutil.which('bd')\n"
            "if blocked is None: raise SystemExit('bd guard command was not found')\n"
            "result = subprocess.run([blocked, '--version'], check=False, text=True, capture_output=True)\n"
            "dolt_path = shutil.which('dolt')\n"
            "if dolt_path is None: raise SystemExit('dolt guard command was not found')\n"
            "dolt = subprocess.run([dolt_path, 'version'], check=False, text=True, capture_output=True)\n"
            f"pathlib.Path({str(output)!r}).write_text(json.dumps({{"
            "'home': os.environ['HOME'], 'userprofile': os.environ['USERPROFILE'], "
            "'tmp': os.environ['TMPDIR'], 'secret': os.environ.get('FIXTURE_SECRET_TOKEN'), "
            "'git_global': os.environ['GIT_CONFIG_GLOBAL'], "
            "'git_system': os.environ['GIT_CONFIG_SYSTEM'], "
            "'git_config_size': os.path.getsize(os.environ['GIT_CONFIG_GLOBAL']), "
            "'xdg': [os.environ[name] for name in "
            "('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME')], "
            "'bd_exit': result.returncode, 'bd_error': result.stderr, "
            "'dolt_exit': dolt.returncode, 'dolt_error': dolt.stderr}), encoding='utf-8')\n",
        )
        env = os.environ.copy()
        env["FIXTURE_SECRET_TOKEN"] = "must-not-leak"
        result = self.fixture.run(env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        actual = json.loads(output.read_text(encoding="utf-8"))
        self.assertNotEqual(actual["home"], str(Path.home()))
        self.assertEqual(actual["home"], actual["userprofile"])
        self.assertIsNone(actual["secret"])
        self.assertEqual(actual["bd_exit"], 97)
        self.assertIn("blocked real bd invocation", actual["bd_error"])
        self.assertEqual(actual["dolt_exit"], 97)
        self.assertIn("blocked real dolt invocation", actual["dolt_error"])
        self.assertTrue(actual["git_global"].startswith(str(Path(actual["home"]).parent)))
        self.assertEqual(actual["git_system"], actual["git_global"])
        self.assertEqual(actual["git_config_size"], 0)
        self.assertTrue(actual["tmp"].startswith(str(Path(actual["home"]).parent)))
        for directory in actual["xdg"]:
            self.assertTrue(Path(directory).is_relative_to(actual["home"]), directory)

    def test_each_step_gets_its_own_home_temp_and_git_config(self) -> None:
        observed = self.fixture.root / "observed"
        observed.mkdir()
        self.fixture.write_script(
            "isolation.py",
            "import json, os, pathlib, sys\n"
            "name = sys.argv[1]\n"
            "home = pathlib.Path(os.environ['HOME'])\n"
            "tmp = pathlib.Path(os.environ['TMPDIR'])\n"
            "git_config = pathlib.Path(os.environ['GIT_CONFIG_GLOBAL'])\n"
            "seen = {\n"
            "    'home': str(home), 'tmp': str(tmp), 'git_global': str(git_config),\n"
            "    'userprofile': os.environ['USERPROFILE'], 'temp': os.environ['TEMP'],\n"
            "    'git_system': os.environ['GIT_CONFIG_SYSTEM'],\n"
            "    'markers': sorted(path.name for root in (home, tmp) for path in root.glob('marker-*')),\n"
            "    'git_config': git_config.read_text(encoding='utf-8'),\n"
            "}\n"
            "(home / f'marker-{name}').write_text(name, encoding='utf-8')\n"
            "(tmp / f'marker-{name}').write_text(name, encoding='utf-8')\n"
            "git_config.write_text(f'[user]\\n\\tname = {name}\\n', encoding='utf-8')\n"
            f"(pathlib.Path({str(observed)!r}) / f'{{name}}.json').write_text(json.dumps(seen), encoding='utf-8')\n",
        )
        self.fixture.steps = []
        for name in ("first", "second"):
            step = self.fixture.step(name, ["fast"], "isolation.py")
            step["argv"].append(name)
            self.fixture.steps.append(step)
        self.fixture.write_registry()
        result = self.fixture.run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        first, second = (json.loads((observed / f"{name}.json").read_text(encoding="utf-8"))
                         for name in ("first", "second"))
        for key in ("home", "tmp", "git_global", "userprofile", "temp", "git_system"):
            self.assertNotEqual(first[key], second[key], key)
        for seen in (first, second):
            self.assertEqual(seen["markers"], [])
            self.assertEqual(seen["git_config"], "")

    def test_program_files_passes_through_for_the_windows_powershell_module_path(self) -> None:
        sandbox = self.fixture.root / "program-files-sandbox"
        sandbox.mkdir()
        inherited = {"ProgramFiles": "C:\\Program Files", "FIXTURE_SECRET_TOKEN": "must-not-leak"}
        with mock.patch.dict(os.environ, inherited), \
                mock.patch.object(RUN_TESTS, "_runtime_lookup_path",
                                  side_effect=lambda tool, lookup_path, *_: lookup_path):
            env = RUN_TESTS.isolated_environment(self.fixture.root, sandbox)
        program_files = {name: value for name, value in env.items() if name.upper() == "PROGRAMFILES"}
        self.assertEqual(list(program_files.values()), ["C:\\Program Files"])
        self.assertNotIn("FIXTURE_SECRET_TOKEN", env)

    def test_devcontainer_smoke_opt_in_and_artifact_settings_are_passed_through(self) -> None:
        output = self.fixture.root / "smoke-environment.json"
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib\n"
            f"pathlib.Path({str(output)!r}).write_text(json.dumps({{"
            "'enabled': os.environ.get('DEVCONTAINER_SMOKE'), "
            "'artifacts': os.environ.get('DEVCONTAINER_SMOKE_ARTIFACTS'), "
            "'timeout': os.environ.get('DEVCONTAINER_SMOKE_TIMEOUT_SECONDS'), "
            "'secret': os.environ.get('DEVCONTAINER_SMOKE_SECRET')}), encoding='utf-8')\n",
        )
        env = os.environ.copy()
        env.update(
            {
                "DEVCONTAINER_SMOKE": "1",
                "DEVCONTAINER_SMOKE_ARTIFACTS": "ci-artifacts/smoke",
                "DEVCONTAINER_SMOKE_TIMEOUT_SECONDS": "240",
                "DEVCONTAINER_SMOKE_SECRET": "must-not-leak",
            }
        )

        result = self.fixture.run(env=env)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(output.read_text(encoding="utf-8")),
            {
                "enabled": "1",
                "artifacts": "ci-artifacts/smoke",
                "timeout": "240",
                "secret": None,
            },
        )

    def test_review_loop_prepared_input_is_passed_through_without_related_secrets(self) -> None:
        key = "DOTFILES_REVIEW_LOOP_V2_PREPARED_PACKAGE"
        output = self.fixture.root / "review-loop-environment.json"
        self.fixture.write_script(
            "pass.py",
            "import json, os, pathlib\n"
            f"key = {key!r}\n"
            f"pathlib.Path({str(output)!r}).write_text(json.dumps({{"
            "'present': key in os.environ, 'value': os.environ.get(key), "
            "'secret': os.environ.get(key + '_SECRET')}), encoding='utf-8')\n",
        )
        for value in (None, "", str(self.fixture.root / "prepared package")):
            with self.subTest(value=value):
                env = os.environ.copy()
                env.pop(key, None)
                if value is not None:
                    env[key] = value
                env[key + "_SECRET"] = "must-not-leak"
                result = self.fixture.run(env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(
                    json.loads(output.read_text(encoding="utf-8")),
                    {"present": value is not None, "value": value, "secret": None},
                )

    def test_direct_test_import_preserves_only_the_explicit_review_loop_input(self) -> None:
        key = "DOTFILES_REVIEW_LOOP_V2_PREPARED_PACKAGE"
        temporary = self.fixture.root / "direct-import-temp"
        temporary.mkdir()
        code = (
            "import tests, json, os\n"
            f"key = {key!r}\n"
            "print(json.dumps({'present': key in os.environ, 'value': os.environ.get(key), "
            "'secret': os.environ.get(key + '_SECRET'), "
            "'sandbox': os.environ.get('DOTFILES_TEST_SANDBOX')}))\n"
        )
        for value in (None, "", str(self.fixture.root / "prepared package")):
            with self.subTest(value=value):
                env = {name: item for name, item in os.environ.items()
                       if name.upper() in {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT"}}
                env.update({"PATH": os.defpath, "HOME": str(self.fixture.root / "original-home"),
                            "TMPDIR": str(temporary), "TMP": str(temporary), "TEMP": str(temporary),
                            key + "_SECRET": "must-not-leak"})
                if value is not None:
                    env[key] = value
                result = subprocess.run(
                    [sys.executable, "-B", "-c", code], cwd=REPO_ROOT, env=env,
                    check=True, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(
                    json.loads(result.stdout),
                    {"present": value is not None, "value": value, "secret": None, "sandbox": "1"},
                )

    def test_current_registry_covers_every_top_level_test(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        covered = {path for step in payload["steps"] for path in step["covers"]}
        tracked = subprocess.run(
            [
                "git",
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                ":(glob)tests/test_*.py",
            ],
            cwd=REPO_ROOT,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
        ).stdout.splitlines()
        manual_only = {
            exception.selector.replace(".", "/") + ".py"
            for exception in SELECTION_CHECK.REVIEWED_EXCEPTIONS
            if exception.kind == "unselected" and exception.selector.count(".") == 1
        }
        self.assertEqual(manual_only, {"tests/test_macos_shell_startup_smoke.py"})
        self.assertEqual(covered, set(tracked) - manual_only)
        agent = next(step for step in payload["steps"] if step["id"] == "agent-worktree-merge")
        self.assertEqual(agent["argv"][-1], "tests.test_agent_wt_merge")
        self.assertEqual(agent["covers"], ["tests/test_agent_wt_merge.py"])

    def test_fast_node_steps_and_shell_resolver_declare_capabilities(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        fast = {step["id"]: step for step in payload["steps"] if "fast" in step["suites"]}
        for step_id in ("feature-ci-reminders", "managed-ai-adapters", "repo-opencode-plugins"):
            with self.subTest(step=step_id):
                self.assertIn("node", fast[step_id]["requires"])
        self.assertIn("sh", fast["resolve-python3"]["requires"])
        self.assertEqual(payload["capabilities"]["node"], {"command": "node"})

    def test_attestation_dependencies_follow_the_native_wrapper_platform(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        steps = {step["id"]: step for step in payload["steps"]}
        posix = steps["agent-attestation"]
        windows = steps["agent-attestation-windows"]
        self.assertEqual(set(posix["platforms"]), {"linux", "macos", "wsl2"})
        self.assertEqual(windows["platforms"], ["windows"])
        self.assertEqual(set(posix["requires"]), {"node", "git", "bash", "jq"})
        self.assertEqual(set(windows["requires"]), {"node", "git", "pwsh"})
        self.assertEqual(posix["argv"], windows["argv"])
        self.assertEqual(posix["covers"], windows["covers"])
        self.assertEqual(posix["suites"], windows["suites"])
        self.assertEqual(payload["capabilities"]["jq"], {"command": "jq"})

    def test_attestation_fails_in_strict_mode_when_jq_is_missing(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        step = next(step for step in payload["steps"] if step["id"] == "agent-attestation")
        self.fixture.capabilities = {
            name: {"command": "definitely-not-a-real-jq" if name == "jq" else sys.executable}
            for name in step["requires"]
        }
        self.fixture.steps = [
            self.fixture.step(step["id"], ["fast"], "pass.py", requires=step["requires"])
        ]
        self.fixture.write_registry()
        result = self.fixture.run("fast", "--require-capabilities")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("FAIL agent-attestation: missing capability jq", result.stdout)
        self.assertNotIn("RUN  agent-attestation", result.stdout)

    def test_fast_node_steps_fail_in_strict_mode_when_node_is_missing(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        node_steps = [
            step for step in payload["steps"]
            if "fast" in step["suites"] and "node" in step.get("requires", [])
        ]
        self.assertTrue(node_steps)
        self.fixture.capabilities = {"node": {"command": "definitely-not-a-real-node"}}
        self.fixture.steps = [
            self.fixture.step(step["id"], ["fast"], "pass.py", requires=["node"])
            for step in node_steps
        ]
        self.fixture.write_registry()
        result = self.fixture.run("fast", "--require-capabilities")
        self.assertEqual(result.returncode, 1, result.stderr)
        for step in node_steps:
            self.assertIn(f"FAIL {step['id']}: missing capability node", result.stdout)
        self.assertNotIn("SKIP ", result.stdout)
        self.assertNotIn("RUN  ", result.stdout)

    def test_posix_wrapper_delegates_to_runner(self) -> None:
        if BASH is None:
            self.skipTest("no bash that can reach this checkout")
        result = subprocess.run(
            [BASH, str(POSIX_WRAPPER), "--list", "fast"],
            cwd=REPO_ROOT,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Selected steps:", result.stdout)

        invalid = subprocess.run(
            [BASH, str(POSIX_WRAPPER), "not-a-suite"],
            cwd=REPO_ROOT,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(invalid.returncode, 2, invalid.stderr)
        self.assertIn("invalid choice", invalid.stderr)

    def test_powershell_wrapper_delegates_to_runner(self) -> None:
        diagnostics: list[str] = []
        executable = powershell.resolve_powershell_runtime(diagnostics=diagnostics)
        if executable is None:
            self.skipTest("PowerShell runtime unavailable: " + "; ".join(diagnostics))
        wrapper = powershell.powershell_path(POWERSHELL_WRAPPER, executable)
        result = subprocess.run(
            [executable, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", wrapper, "--list", "fast"],
            cwd=REPO_ROOT,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Selected steps:", result.stdout)

        invalid = subprocess.run(
            [executable, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", wrapper, "not-a-suite"],
            cwd=REPO_ROOT,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(invalid.returncode, 2, invalid.stderr)
        self.assertIn("invalid choice", invalid.stderr)

    def test_powershell_wrapper_skip_reports_probe_diagnostics(self) -> None:
        reason = "Windows PowerShell/WSL interop candidate '/mnt/c/pwsh.exe': probe exited 1"

        def unavailable(*, diagnostics):
            diagnostics.append(reason)
            return None

        with mock.patch.object(powershell, "resolve_powershell_runtime", side_effect=unavailable):
            with self.assertRaisesRegex(unittest.SkipTest, "WSL interop candidate.*probe exited 1"):
                self.test_powershell_wrapper_delegates_to_runner()

    def test_powershell_wrapper_failure_after_probe_is_not_skipped(self) -> None:
        with (
            mock.patch.object(powershell, "resolve_powershell_runtime", return_value="/fixture/pwsh"),
            mock.patch.object(powershell, "powershell_path", return_value="wrapper.ps1"),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "wrapper failed")),
        ):
            with self.assertRaisesRegex(AssertionError, "wrapper failed"):
                self.test_powershell_wrapper_delegates_to_runner()

    def test_peer_sensitive_steps_are_verbose_without_broad_runtime_gates(self) -> None:
        steps = {step["id"]: step for step in json.loads(REGISTRY.read_text())["steps"]}
        for step_id, required in (("repo-ops", "bash"), ("test-runner", "git")):
            with self.subTest(step=step_id):
                self.assertEqual(steps[step_id]["argv"],
                                 ["{python}", "-m", "unittest", "-v", f"tests.test_{step_id.replace('-', '_')}"])
                self.assertEqual(steps[step_id]["requires"], [required])


class PowerShellSupportTests(unittest.TestCase):
    def setUp(self) -> None:
        powershell._PROBED_RUNTIMES.clear()
        self.addCleanup(powershell._PROBED_RUNTIMES.clear)

    def test_fixture_paths_preserve_backend_namespace_and_containment(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as external:
            root = Path(temporary).resolve()
            container = powershell.FixturePowerShell(engine='docker')
            native = powershell.FixturePowerShell(executable='pwsh')
            for relative, expected in (('.', '/fixture'),
                                       ("nested space/test's.ps1", "/fixture/nested space/test's.ps1")):
                with self.subTest(relative=relative):
                    candidate = root / relative
                    self.assertEqual(container.path(root, candidate), expected)
                    self.assertEqual(container.quote(root, candidate),
                                     "'" + expected.replace("'", "''") + "'")
                    self.assertEqual(native.path(root, candidate), str(candidate))
            for backend in (container, native):
                with self.subTest(backend=backend.label), self.assertRaises(ValueError):
                    backend.path(root, Path(external))

    def test_fixture_native_keeps_environment_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            backend = powershell.FixturePowerShell(executable='/tools/pwsh')
            expected = subprocess.CompletedProcess([], 17, 'out', 'err')
            env = {'FIXTURE': 'native'}
            with mock.patch.object(subprocess, 'run', return_value=expected) as run:
                self.assertIs(backend.run(root, script=root / 'script.ps1',
                                          args=('space and quote\'arg',), environ=env), expected)
            argv = run.call_args.args[0]
            self.assertEqual(argv[0], '/tools/pwsh')
            self.assertEqual(argv[-1], "space and quote'arg")
            self.assertEqual(run.call_args.kwargs['env'], env)
            self.assertEqual(run.call_args.kwargs['cwd'], str(root))

    @unittest.skipIf(os.name == 'nt', 'POSIX container fallback')
    def test_fixture_container_maps_only_declared_paths_and_environment(self) -> None:
        with tempfile.TemporaryDirectory(prefix="pwsh space '") as temporary:
            root = Path(temporary).resolve()
            backend = powershell.FixturePowerShell(engine='podman', client_env={'CLIENT': 'yes'})
            env = {'FIXTURE_FILE': str(root / "new 'file"), 'TEXT': '/not/a/path',
                   'SECRET_TOKEN': 'never-forward', 'PATH': '/host/bin'}
            expected = subprocess.CompletedProcess([], 23, 'out', 'err')
            with mock.patch.object(subprocess, 'run', return_value=expected) as run:
                self.assertIs(backend.run(root, script=root / "script 'file.ps1",
                                          environ=env, env_keys=('FIXTURE_FILE', 'TEXT'),
                                          path_keys=('FIXTURE_FILE',), timeout=7), expected)
            argv = run.call_args.args[0]
            self.assertEqual(argv[:5], ['podman', 'run', '--rm', '--pull=never', '--network=none'])
            self.assertIn('--user', argv)
            self.assertIn(f'{os.getuid()}:{os.getgid()}', argv)
            self.assertEqual('--userns=keep-id' in argv, os.getuid() != 0)
            self.assertIn(f'type=bind,source={root},target=/fixture', argv)
            self.assertIn('/fixture/script \'file.ps1', argv)
            self.assertIn('FIXTURE_FILE=/fixture/new \'file', argv)
            self.assertIn('TEXT=/not/a/path', argv)
            self.assertIn('TMPDIR=/fixture/tmp', argv)
            self.assertNotIn('never-forward', ' '.join(argv))
            self.assertNotIn('/host/bin', ' '.join(argv))
            self.assertEqual(run.call_args.kwargs['env'], {'CLIENT': 'yes'})
            self.assertEqual(run.call_args.kwargs['timeout'], 7)
            self.assertEqual(backend.quote(root, root / "a'b"), "'/fixture/a''b'")

    @unittest.skipIf(os.name == 'nt', 'POSIX symlink fixture')
    def test_fixture_rejects_external_paths_and_symlink_escapes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, tempfile.TemporaryDirectory() as external:
            root = Path(temporary).resolve()
            backend = powershell.FixturePowerShell(engine='docker')
            (root / 'escape').symlink_to(external, target_is_directory=True)
            for candidate in (external, root / '../escape', root / 'escape/new'):
                with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                    backend.path(root, candidate)
            with mock.patch.object(subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    backend.run(root, script=Path(external) / 'script.ps1')
                run.assert_not_called()

    def test_fixture_requires_exactly_one_invocation(self) -> None:
        backend = powershell.FixturePowerShell(executable='pwsh')
        for kwargs in ({}, {'script': Path('script.ps1'), 'command': 'exit 0'}):
            with self.assertRaises(ValueError):
                backend.run(Path('.'), **kwargs)

    def test_fixture_timeout_removes_only_owned_container(self) -> None:
        backend = powershell.FixturePowerShell(engine='docker')
        timeout = subprocess.TimeoutExpired('docker', 1)
        with mock.patch.object(subprocess, 'run', side_effect=[timeout, subprocess.CompletedProcess([], 0)]) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                backend._container_run([], ['-Command', 'exit 0'], 1)
        argv, cleanup = [call.args[0] for call in run.call_args_list]
        name = argv[argv.index('--name') + 1]
        self.assertEqual(cleanup, ['docker', 'rm', '--force', name])
        self.assertNotIn('--userns=keep-id', argv)
        self.assertEqual(run.call_args_list[1].kwargs['timeout'], 2)

    def test_fixture_uncertain_cleanup_retains_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / 'fixture'
            root.mkdir()
            (root / 'diagnostic').write_text('keep')
            backend = powershell.FixturePowerShell(engine='docker')
            with mock.patch.object(subprocess, 'run', side_effect=[subprocess.TimeoutExpired('docker', 1),
                                                                 subprocess.CompletedProcess([], 1)]):
                with self.assertRaisesRegex(RuntimeError, 'cleanup unverified'):
                    backend._container_run([], [], 1, root=root)
            self.assertFalse(root.exists())
            retained = list(parent.glob('fixture-retained-*'))
            self.assertEqual(len(retained), 1)
            self.assertEqual((retained[0] / 'diagnostic').read_text(), 'keep')

    def test_fixture_resolution_prefers_native_without_container_probe(self) -> None:
        with (mock.patch.object(powershell, 'resolve_powershell_runtime', return_value='pwsh') as native,
              mock.patch.object(subprocess, 'run') as run):
            backend = powershell.resolve_fixture_powershell(environ={'PATH': '/tools'})
        self.assertEqual(backend.executable, 'pwsh')
        self.assertEqual(native.call_args.kwargs['interop'], 'forbid')
        run.assert_not_called()

    @unittest.skipIf(os.name == 'nt', 'POSIX container fallback')
    def test_fixture_missing_images_never_provision_or_leak_probe_output(self) -> None:
        diagnostics = []
        with (mock.patch.object(powershell, 'resolve_powershell_runtime', return_value=None),
              mock.patch.object(powershell.shutil, 'which', side_effect=lambda name, **_: name),
              mock.patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, 'private', 'private')) as run):
            self.assertIsNone(powershell.resolve_fixture_powershell(diagnostics=diagnostics))
        self.assertEqual([call.args[0][1:3] for call in run.call_args_list],
                         [['image', 'inspect'], ['image', 'inspect']])
        self.assertIn('explicit', ' '.join(diagnostics))
        self.assertNotIn('private', ' '.join(diagnostics))

    @unittest.skipIf(os.name == 'nt', 'POSIX container fallback')
    def test_fixture_tries_podman_after_unavailable_docker(self) -> None:
        with (mock.patch.object(powershell, 'resolve_powershell_runtime', return_value=None),
              mock.patch.object(powershell.shutil, 'which', side_effect=lambda name, **_: name),
              mock.patch.object(subprocess, 'run', side_effect=[subprocess.CompletedProcess([], 1),
                                                               subprocess.CompletedProcess([], 0),
                                                               subprocess.CompletedProcess([], 0)]) as run):
            backend = powershell.resolve_fixture_powershell(require_pester=True)
        self.assertEqual(backend.engine, 'podman')
        self.assertEqual(backend.pester, (5, 7, 1))
        self.assertIn('Import-Module Pester -RequiredVersion 5.7.1', run.call_args.args[0][-1])
        self.assertIn("$ErrorActionPreference = 'Stop'", run.call_args.args[0][-1])

    def test_fixture_pester_requires_nonempty_success_and_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            backend = powershell.FixturePowerShell(engine='docker', pester=(5, 7, 1))
            with mock.patch.object(backend, 'run', return_value=subprocess.CompletedProcess([], 1)) as run:
                result = powershell.run_pester((root / "test's.ps1",), repo_root=root, backend=backend)
            self.assertEqual(result.returncode, 1)
            command = run.call_args.kwargs['command']
            for clause in ('TotalCount -le 0', 'PassedCount -le 0', 'FailedCount -gt 0',
                           'FailedContainersCount -gt 0', 'FailedBlocksCount -gt 0'):
                self.assertIn(clause, command)
            self.assertIn("'/fixture/test''s.ps1'", command)

    def test_fixture_registry_keeps_native_capabilities_separate(self) -> None:
        registry = json.loads(REGISTRY.read_text())
        capabilities = registry['capabilities']
        self.assertIn('--native', capabilities['pwsh']['probe'])
        self.assertIn('probe-pester', capabilities['pester']['probe'])
        self.assertIn('probe-container', capabilities['pwsh-container']['probe'])
        steps = {step['id']: step for step in registry['steps']}
        for step_id in ('beads-helpers-powershell', 'codebase-memory-installer-powershell',
                        'host-plugin-refresh-windows', 'opencode-profile-powershell'):
            self.assertIn('pwsh-fixture', steps[step_id]['requires'])
            self.assertNotIn('fast', steps[step_id]['suites'])
        self.assertIn('pester-fixture', steps['ffpwa-refresh-pester']['requires'])
        self.assertEqual(steps['windows-shell']['requires'], ['chezmoi', 'pester'])
        self.assertIn('probe-audit-fixture', capabilities['pwsh-audit-fixture']['probe'])
        self.assertEqual(steps['audit-tools-powershell']['requires'], ['pwsh-audit-fixture'])

    def test_fixture_probes_select_their_image(self) -> None:
        expected = {
            'probe-container': (powershell.POWERSHELL_AUDIT_IMAGE, True),
            'probe-audit-fixture': (powershell.POWERSHELL_AUDIT_IMAGE, False),
            'probe-fixture': (powershell.POWERSHELL_TEST_IMAGE, False),
            'probe-pester-fixture': (powershell.POWERSHELL_TEST_IMAGE, False),
        }
        for action, (image, container_only) in expected.items():
            with self.subTest(action=action), \
                    mock.patch.object(powershell, 'resolve_fixture_powershell', return_value=None) as resolve, \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(powershell.main([action]), 1)
                self.assertEqual(resolve.call_args.kwargs['image'], image)
                self.assertEqual(resolve.call_args.kwargs['container_only'], container_only)

    def test_runtime_prefers_local_pwsh_and_probes_supplied_environment(self) -> None:
        env = {"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}
        with (
            mock.patch.object(powershell.shutil, "which", return_value="/fixture/pwsh") as which,
            mock.patch.object(Path, "is_file") as is_file,
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
        ):
            actual = powershell.resolve_powershell_runtime(environ=env)
        self.assertEqual(actual, "/fixture/pwsh")
        which.assert_called_once_with("pwsh", path="/fixture")
        is_file.assert_not_called()
        run.assert_called_once_with(
            ["/fixture/pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "exit 0"],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, check=False, timeout=10,
        )

    def test_runtime_windows_fallbacks(self) -> None:
        standard = str(Path("/mnt/c/Program Files/PowerShell/7/pwsh.exe"))
        for native, expected in (("/mnt/c/pwsh.exe", "/mnt/c/pwsh.exe"), (None, standard)):
            with (
                self.subTest(native=native),
                mock.patch.object(powershell.shutil, "which", side_effect=[None, native]),
                mock.patch.object(Path, "is_file", return_value=True),
                mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
            ):
                self.assertEqual(powershell.resolve_powershell_runtime(
                    environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}), expected)
                self.assertEqual(run.call_args.args[0][0], expected)

    def test_runtime_not_found_does_not_probe(self) -> None:
        with (
            mock.patch.object(powershell.shutil, "which", return_value=None),
            mock.patch.object(Path, "is_file", return_value=False),
            mock.patch.object(subprocess, "run") as run,
        ):
            diagnostics: list[str] = []
            self.assertIsNone(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}, diagnostics=diagnostics))
            self.assertIn("not found", diagnostics[0])
            run.assert_not_called()

    def test_runtime_rejects_execution_failure_exit_and_timeout(self) -> None:
        failures = (
            (OSError(errno.EINVAL, "Invalid argument"), "cannot execute (errno 22"),
            (subprocess.CompletedProcess([], 7, b"private output", b"private error"), "probe exited 7"),
            (subprocess.TimeoutExpired("pwsh.exe", 10), "timed out after 10 seconds"),
        )
        for failure, reason in failures:
            with (
                self.subTest(reason=reason),
                mock.patch.object(powershell.os, "name", "posix"),
                mock.patch.object(powershell.shutil, "which", side_effect=[None, "/mnt/c/pwsh.exe"]),
                mock.patch.object(Path, "is_file", return_value=False),
                mock.patch.object(subprocess, "run", side_effect=[failure]) as run,
            ):
                diagnostics: list[str] = []
                self.assertIsNone(powershell.resolve_powershell_runtime(
                    environ={"PATH": "/fixture", "WSL_INTEROP": "/fixture/socket"}, diagnostics=diagnostics))
                self.assertEqual(run.call_count, 1)
                self.assertIn("Windows PowerShell/WSL interop candidate", diagnostics[0])
                self.assertIn(reason, diagnostics[0])
                self.assertNotIn("private", diagnostics[0])

    def test_runtime_tries_later_candidate_after_failure(self) -> None:
        with (
            mock.patch.object(powershell.shutil, "which", side_effect=["/fixture/pwsh", "/mnt/c/pwsh.exe"]),
            mock.patch.object(Path, "is_file", return_value=False),
            mock.patch.object(subprocess, "run", side_effect=[OSError(errno.EINVAL, "Invalid argument"),
                                                            subprocess.CompletedProcess([], 0)]) as run,
        ):
            diagnostics: list[str] = []
            self.assertEqual(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}, diagnostics=diagnostics),
                "/mnt/c/pwsh.exe")
            self.assertEqual(run.call_count, 2)
            self.assertIn("cannot execute", diagnostics[0])

    def test_runtime_tries_standard_path_after_path_candidate_failure(self) -> None:
        standard = str(Path("/mnt/c/Program Files/PowerShell/7/pwsh.exe"))
        with (
            mock.patch.object(powershell.shutil, "which", side_effect=[None, "/mnt/c/pwsh.exe"]),
            mock.patch.object(Path, "is_file", return_value=True),
            mock.patch.object(subprocess, "run", side_effect=[subprocess.CompletedProcess([], 1),
                                                            subprocess.CompletedProcess([], 0)]) as run,
        ):
            self.assertEqual(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}), standard)
            self.assertEqual([call.args[0][0] for call in run.call_args_list],
                             ["/mnt/c/pwsh.exe", standard])

    def test_runtime_non_wsl_posix_does_not_consider_windows_executable(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", return_value=None) as which,
            mock.patch.object(Path, "is_file") as is_file,
            mock.patch.object(subprocess, "run") as run,
        ):
            self.assertIsNone(powershell.resolve_powershell_runtime(environ={"PATH": "/fixture"}))
            which.assert_called_once_with("pwsh", path="/fixture")
            is_file.assert_not_called()
            run.assert_not_called()

    def test_runtime_deduplicates_candidates(self) -> None:
        standard = str(Path("/mnt/c/Program Files/PowerShell/7/pwsh.exe"))
        with (
            mock.patch.object(powershell.shutil, "which", return_value=standard),
            mock.patch.object(Path, "is_file", return_value=True),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as run,
        ):
            self.assertIsNone(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}))
            self.assertEqual(run.call_count, 1)

    def test_runtime_forbid_skips_interop_candidates_without_probing(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", side_effect=[None, "/mnt/c/pwsh.exe"]),
            mock.patch.object(Path, "is_file", return_value=True),
            mock.patch.object(subprocess, "run") as run,
        ):
            standard = str(Path("/mnt/c/Program Files/PowerShell/7/pwsh.exe"))
            diagnostics: list[str] = []
            self.assertIsNone(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"},
                diagnostics=diagnostics, interop="forbid"))
            run.assert_not_called()
        self.assertEqual(len(diagnostics), 2)
        for candidate, message in zip(("/mnt/c/pwsh.exe", standard), diagnostics):
            self.assertIn(repr(candidate), message)
            self.assertIn("skipped, caller passes POSIX paths", message)

    def test_runtime_forbid_keeps_local_pwsh_on_wsl(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", side_effect=["/usr/bin/pwsh", "/mnt/c/pwsh.exe"]),
            mock.patch.object(Path, "is_file", return_value=False),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
        ):
            self.assertEqual(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_DISTRO_NAME": "Fixture"}, interop="forbid"),
                "/usr/bin/pwsh")
            self.assertEqual(run.call_args.args[0][0], "/usr/bin/pwsh")

    def test_runtime_forbid_accepts_native_windows_pwsh_exe(self) -> None:
        native = "C:/Program Files/PowerShell/7/pwsh.exe"
        with (
            mock.patch.object(powershell.os, "name", "nt"),
            mock.patch.object(powershell.shutil, "which", side_effect=[native, native]),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
        ):
            self.assertEqual(powershell.resolve_powershell_runtime(
                environ={"PATH": "C:/fixture"}, interop="forbid"), native)
            self.assertEqual(run.call_count, 1)

    def test_runtime_require_selects_interop_after_local_pwsh(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", side_effect=["/usr/bin/pwsh", "/mnt/c/pwsh.exe"]),
            mock.patch.object(Path, "is_file", return_value=False),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
        ):
            diagnostics: list[str] = []
            self.assertEqual(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture", "WSL_INTEROP": "/fixture/socket"},
                diagnostics=diagnostics, interop="require"), "/mnt/c/pwsh.exe")
            self.assertEqual([call.args[0][0] for call in run.call_args_list], ["/mnt/c/pwsh.exe"])
        self.assertIn("'/usr/bin/pwsh': skipped, caller needs WSL interop", diagnostics[0])

    def test_runtime_require_fails_off_wsl(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", return_value="/usr/bin/pwsh"),
            mock.patch.object(subprocess, "run") as run,
        ):
            diagnostics: list[str] = []
            self.assertIsNone(powershell.resolve_powershell_runtime(
                environ={"PATH": "/fixture"}, diagnostics=diagnostics, interop="require"))
            run.assert_not_called()
        self.assertEqual(diagnostics, ["PowerShell candidate '/usr/bin/pwsh': skipped, caller needs WSL interop"])

    def test_runtime_rejects_unknown_interop_mode(self) -> None:
        with self.assertRaisesRegex(ValueError, "allow, forbid, require"):
            powershell.resolve_powershell_runtime(environ={"PATH": "/fixture"}, interop="native")

    def test_runtime_reuses_successful_probe_but_reprobes_failures(self) -> None:
        env = {"PATH": "/fixture"}
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(powershell.shutil, "which", return_value="/fixture/pwsh"),
            mock.patch.object(subprocess, "run", side_effect=[subprocess.CompletedProcess([], 1),
                                                            subprocess.CompletedProcess([], 0)]) as run,
        ):
            self.assertIsNone(powershell.resolve_powershell_runtime(environ=env))
            self.assertEqual(powershell.resolve_powershell_runtime(environ=env), "/fixture/pwsh")
            self.assertEqual(powershell.resolve_powershell_runtime(environ=env), "/fixture/pwsh")
            self.assertEqual(run.call_count, 2)

    def test_interop_path_translation_failure_is_an_error(self) -> None:
        failures = (
            OSError(errno.ENOENT, "No such file or directory"),
            subprocess.TimeoutExpired("wslpath", 10),
            subprocess.CompletedProcess([], 1, "", "bad path"),
            subprocess.CompletedProcess([], 0, "\n", ""),
        )
        for failure in failures:
            with (
                self.subTest(failure=type(failure).__name__),
                mock.patch.object(powershell.os, "name", "posix"),
                mock.patch.object(subprocess, "run", side_effect=[failure]),
            ):
                with self.assertRaisesRegex(RuntimeError, "wslpath cannot translate '/fixture/a.ps1'"):
                    powershell.powershell_path("/fixture/a.ps1", "/mnt/c/pwsh.exe")

    def test_interop_path_translation_only_applies_to_interop_runtime(self) -> None:
        with (
            mock.patch.object(powershell.os, "name", "posix"),
            mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, "\\\\wsl.localhost\\Fixture\\a.ps1\n", "")) as run,
        ):
            self.assertEqual(powershell.powershell_path("/fixture/a.ps1", "/usr/bin/pwsh"), "/fixture/a.ps1")
            self.assertEqual(powershell.powershell_path("/fixture/a.ps1", None), "/fixture/a.ps1")
            run.assert_not_called()
            self.assertEqual(powershell.powershell_path("/fixture/a.ps1", "/mnt/c/pwsh.exe"),
                             "\\\\wsl.localhost\\Fixture\\a.ps1")
            self.assertEqual(run.call_args.args[0], ["wslpath", "-w", "-a", "/fixture/a.ps1"])

    def test_probe_runtime_cli_maps_modes_and_reports_diagnostics(self) -> None:
        def unavailable(*, diagnostics, interop):
            diagnostics.append(f"fixture diagnostic for {interop}")
            return None

        for flag, mode in (([], "allow"), (["--native"], "forbid"), (["--interop"], "require")):
            with self.subTest(mode=mode):
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    mock.patch.object(powershell, "resolve_powershell_runtime",
                                      return_value="/fixture/pwsh") as resolve,
                    contextlib.redirect_stdout(stdout),
                ):
                    self.assertEqual(powershell.main(["probe-runtime", *flag]), 0)
                self.assertEqual(resolve.call_args.kwargs["interop"], mode)
                self.assertEqual(stdout.getvalue(), "/fixture/pwsh\n")
                with (
                    mock.patch.object(powershell, "resolve_powershell_runtime", side_effect=unavailable),
                    contextlib.redirect_stdout(stdout),
                    contextlib.redirect_stderr(stderr),
                ):
                    self.assertEqual(powershell.main(["probe-runtime", *flag]), 1)
                self.assertEqual(stderr.getvalue(), f"fixture diagnostic for {mode}\n")

    def test_runtime_mode_flags_are_rejected_for_other_actions(self) -> None:
        for action in ("probe-parser", "probe-pester", "run-pester"):
            with self.subTest(action=action), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    powershell.main([action, "--native"])
                self.assertEqual(raised.exception.code, 2)

    def test_pwsh_capability_probes_the_native_runtime(self) -> None:
        payload = json.loads(REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(payload["capabilities"]["pwsh"]["probe"], [
            "{python}", "{repo}/tests/support/powershell.py", "probe-runtime", "--native",
            "--repo-root", "{repo}",
        ])

    def test_bypassed_pwsh_lookup_scanner_flags_direct_lookups(self) -> None:
        source = (
            "import shutil\n"
            "a = shutil.which('pwsh')\n"
            "b = which('pwsh.exe')\n"
            "c = ['pwsh', '-NoProfile']\n"
            "d = ('pwsh.exe', '-File', 'x')\n"
            "e = ['docker', '--entrypoint', 'pwsh']\n"
            "f = shutil.which('git')\n"
        )
        self.assertEqual(bypassed_pwsh_lookups(source), [2, 3, 4, 5])

    def test_tests_resolve_pwsh_through_the_support_module(self) -> None:
        resolver = REPO_ROOT / "tests" / "support" / "powershell.py"
        offenders = []
        for source in sorted((REPO_ROOT / "tests").rglob("*.py")):
            if source == resolver:
                continue
            for line in bypassed_pwsh_lookups(source.read_text(encoding="utf-8")):
                offenders.append(f"{source.relative_to(REPO_ROOT).as_posix()}:{line}")
        self.assertEqual(offenders, [], "use tests.support.powershell.resolve_powershell_runtime")

    def test_unscoped_mock_assertion_scanner(self) -> None:
        source = (
            "Assert-MockCalled Foo -Times 1 -Exactly\n"
            "Assert-MockCalled Foo -Scope It -Times 1\n"
            "assert-mockcalled Foo -scope Describe\n"
            "Assert-MockCalled Foo `\n"
            "    -Scope It\n"
            "Assert-MockCalled Foo `\n"
            "    -Times 0\n"
            "# Assert-MockCalled in a comment\n"
            "Assert-MockCalled Foo -ParameterFilter { $Scope -eq 'User' }\n"
        )
        self.assertEqual(unscoped_mock_assertions(source), [1, 6, 9])

    def test_pester_mock_assertions_are_scoped(self) -> None:
        offenders = []
        for source in sorted((REPO_ROOT / "tests" / "powershell").rglob("*.ps1")):
            for line in unscoped_mock_assertions(source.read_text(encoding="utf-8")):
                offenders.append(f"{source.relative_to(REPO_ROOT).as_posix()}:{line}")
        self.assertEqual(offenders, [], "Pester 3 counts unscoped mock calls across the whole Describe")

    def test_parser_prefers_runtime_without_container(self) -> None:
        with (
            mock.patch.object(
                powershell, "resolve_powershell_runtime", return_value="/usr/bin/pwsh"
            ),
            mock.patch.object(powershell, "_container_runtime") as container_runtime,
        ):
            resolved = powershell.powershell_parser_command(
                REPO_ROOT,
                "fixture.ps1",
                environ={"PATH": "/fixture"},
            )

        self.assertIsNotNone(resolved)
        command, _ = resolved or ([], {})
        self.assertEqual(command[0], "/usr/bin/pwsh")
        container_runtime.assert_not_called()

    def test_parser_container_is_static_evidence_only(self) -> None:
        with (
            mock.patch.object(powershell, "resolve_powershell_runtime", return_value=None),
            mock.patch.object(powershell, "_container_runtime", return_value="/usr/bin/docker"),
            mock.patch.object(powershell, "_audit_image_available", return_value=True),
        ):
            resolved = powershell.powershell_parser_command(
                REPO_ROOT,
                "fixture.ps1",
                environ={"PATH": "/fixture"},
            )

        self.assertIsNotNone(resolved)
        command, _ = resolved or ([], {})
        self.assertIn("--network=none", command)
        self.assertIn(powershell.POWERSHELL_AUDIT_IMAGE, command)
        self.assertNotIn("Invoke-Pester", " ".join(command))

    def test_parser_uses_only_a_retained_image(self) -> None:
        calls: list[list[str]] = []
        inspect_rc = 1

        def fake_run(argv, **_kwargs):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, inspect_rc)

        with (
            mock.patch.object(powershell, "resolve_powershell_runtime", return_value=None),
            mock.patch.object(powershell, "_container_runtime", return_value="/usr/bin/docker"),
            mock.patch.object(powershell.subprocess, "run", side_effect=fake_run),
        ):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                self.assertEqual(powershell.main(["probe-parser", "--repo-root", str(REPO_ROOT)]), 1)
            self.assertIn("build it as documented in docs/tooling/test-runner.md", stderr.getvalue())
            with self.assertRaisesRegex(RuntimeError, "no retained local/powershell-audit:lts image"):
                powershell.parse_powershell("exit 0", "fixture.ps1", repo_root=REPO_ROOT)
            inspect_rc = 0
            self.assertEqual(powershell.main(["probe-parser", "--repo-root", str(REPO_ROOT)]), 0)

        inspect = ["/usr/bin/docker", "image", "inspect", powershell.POWERSHELL_AUDIT_IMAGE]
        self.assertEqual(calls, [inspect, inspect, inspect])

    def test_container_parser_does_not_make_pester_available(self) -> None:
        with (
            mock.patch.object(powershell, "resolve_powershell_runtime", return_value=None),
            mock.patch.object(powershell, "_container_runtime", return_value="/usr/bin/docker"),
            mock.patch.object(powershell.subprocess, "run") as run,
        ):
            version = powershell.pester_version(environ={"PATH": "/fixture"})

        self.assertIsNone(version)
        run.assert_not_called()

    def test_pester_launcher_adapts_versions_without_installing(self) -> None:
        completed = subprocess.CompletedProcess([], 0, "ok", "")
        for version, parameter in (((3, 4, 0), "-Script"), ((5, 7, 1), "-Path")):
            with (
                self.subTest(version=version),
                mock.patch.object(
                    powershell,
                    "resolve_powershell_runtime",
                    return_value="/usr/bin/pwsh",
                ),
                mock.patch.object(powershell, "pester_version", return_value=version),
                mock.patch.object(
                    powershell.subprocess, "run", return_value=completed
                ) as run,
            ):
                result = powershell.run_pester(
                    [Path("/fixture/Example.Tests.ps1")],
                    repo_root=REPO_ROOT,
                    environ={"PATH": "/fixture"},
                )

            self.assertEqual(result.returncode, 0)
            command = run.call_args.args[0]
            self.assertIn(parameter, command[-1])
            self.assertNotIn("Install-Module", command[-1])

    def test_pester_launcher_rejects_versions_before_3_4(self) -> None:
        with (
            mock.patch.object(
                powershell,
                "resolve_powershell_runtime",
                return_value="/usr/bin/pwsh",
            ),
            mock.patch.object(powershell, "pester_version", return_value=(3, 3, 0)),
        ):
            with self.assertRaisesRegex(RuntimeError, "Pester 3.4 or newer"):
                powershell.run_pester(
                    [Path("tests/powershell/Example.Tests.ps1")],
                    repo_root=REPO_ROOT,
                    environ={"PATH": "/fixture"},
                )


if __name__ == "__main__":
    unittest.main()
