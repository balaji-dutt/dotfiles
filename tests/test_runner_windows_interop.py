"""Exercise the runner's Windows step supervision through WSL2 interop.

This is Windows evidence from a \\\\wsl.localhost checkout, not from a native Windows checkout.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import textwrap
import time
import unittest
import uuid
from pathlib import Path

from tests.support.powershell import is_wsl, powershell_path


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "assets" / "run-tests.py"
PY = shutil.which("py.exe")
TASKLIST = shutil.which("tasklist.exe")
TASKKILL = shutil.which("taskkill.exe")
WINDOWS_EVENTS = textwrap.dedent("""
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.OpenEventW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]

    def hold_event(name):
        handle = kernel32.CreateEventW(None, True, False, name)
        if not handle:
            raise OSError(ctypes.get_last_error(), f"CreateEventW {name}")
        return handle

    def event_exists(name):
        handle = kernel32.OpenEventW(0x00100000, False, name)
        if handle:
            kernel32.CloseHandle(handle)
            return True
        return False
""")


@unittest.skipUnless(is_wsl() and PY and TASKLIST and TASKKILL, "WSL2 with Windows Python interop is required")
class RunnerWindowsInteropTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="runner-windows-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "tests").mkdir()
        (self.root / "configs").mkdir()
        self.pid_files: list[Path] = []
        self.addCleanup(self.stop_recorded_processes)

    def windows(self, path: Path) -> str:
        return powershell_path(path, PY)

    def pid_file(self, name: str) -> Path:
        path = self.root / name
        self.pid_files.append(path)
        return path

    def alive(self, pid: int) -> bool:
        listing = subprocess.run(
            [TASKLIST, "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
        )
        return f'"{pid}"' in listing.stdout

    def stop_recorded_processes(self) -> None:
        for path in self.pid_files:
            if path.exists():
                pid = int(path.read_text(encoding="utf-8").strip())
                if self.alive(pid):
                    subprocess.run([TASKKILL, "/PID", str(pid), "/F"], check=False,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)

    def assert_gone(self, pid: int, label: str, timeout: float = 15) -> None:
        deadline = time.monotonic() + timeout
        while self.alive(pid):
            if time.monotonic() >= deadline:
                self.fail(f"{label} process {pid} survived")
            time.sleep(0.5)

    def live_events(self, *names: str) -> list[str]:
        probe = WINDOWS_EVENTS + "import json, sys\nprint(json.dumps([n for n in sys.argv[1:] if event_exists(n)]))\n"
        result = subprocess.run([PY, "-3", "-c", probe, *names], check=True, text=True,
                                stdout=subprocess.PIPE, timeout=30)
        return json.loads(result.stdout)

    def wait_for(self, path: Path, timeout: float = 30) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if path.exists() and path.read_text(encoding="utf-8").strip():
                return int(path.read_text(encoding="utf-8").strip())
            time.sleep(0.2)
        self.fail(f"{path.name} was not written")

    def test_runner_kills_owned_tree_and_records_outcomes(self) -> None:
        step_pid, grandchild_pid = self.pid_file("step.pid"), self.pid_file("grandchild.pid")
        sentinel_pid = self.pid_file("sentinel.pid")
        (self.root / "tests" / "hang.py").write_text(textwrap.dedent(f"""
            import os, pathlib, subprocess, sys, time
            grandchild = (
                "import os, pathlib, sys, time; "
                "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); "
                "time.sleep(120)"
            )
            marker = pathlib.Path({self.windows(grandchild_pid)!r})
            subprocess.Popen([sys.executable, "-c", grandchild, str(marker)])
            deadline = time.monotonic() + 15
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            pathlib.Path({self.windows(step_pid)!r}).write_text(str(os.getpid()))
            time.sleep(120)
        """), encoding="utf-8")
        (self.root / "tests" / "ok.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        registry = self.root / "configs" / "test-suites.json"
        registry.write_text(json.dumps({
            "$schema": "./schemas/test-suites.v2.schema.json",
            "schema_version": 2,
            "capabilities": {},
            "steps": [
                {"id": "a-hang", "suites": ["fast"], "argv": ["{python}", "{repo}/tests/hang.py"],
                 "covers": ["tests/hang.py"], "timeout_seconds": 20},
                {"id": "b-missing", "suites": ["fast"], "argv": ["{repo}/tests/missing-tool.exe"],
                 "covers": ["tests/ok.py"]},
                {"id": "c-ok", "suites": ["fast"], "argv": ["{python}", "{repo}/tests/ok.py"],
                 "covers": ["tests/ok.py"]},
            ],
        }), encoding="utf-8")
        sentinel = subprocess.Popen(
            [PY, "-3", "-c",
             f"import os, pathlib, time; pathlib.Path({self.windows(sentinel_pid)!r})"
             ".write_text(str(os.getpid())); time.sleep(120)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(sentinel.wait, 30)
        self.addCleanup(sentinel.kill)
        sentinel_windows_pid = self.wait_for(sentinel_pid)

        report = self.root / "report.json"
        result = subprocess.run(
            [PY, "-3", self.windows(RUNNER), "--repo-root", self.windows(self.root),
             "--registry", self.windows(registry), "fast", "--jobs", "1", "--case-report",
             "--report-file", self.windows(report)],
            check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180,
        )

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["state"], "complete")
        steps = {step["id"]: step for step in payload["steps"]}
        self.assertEqual((steps["a-hang"]["outcome"], steps["a-hang"]["reason"]),
                         ("timeout", "timeout after 20 seconds"))
        self.assertEqual(steps["a-hang"]["termination"]["kind"], "timeout")
        self.assertIsNone(steps["a-hang"]["termination"]["cleanup_error"])
        self.assertEqual(steps["b-missing"]["outcome"], "launch_error")
        self.assertEqual(steps["c-ok"]["outcome"], "passed")

        for path in (step_pid, grandchild_pid):
            self.assert_gone(self.wait_for(path, timeout=1), path.name)
        self.assertTrue(self.alive(sentinel_windows_pid), "unrelated Windows process was stopped")

    def test_parallel_timeout_stops_only_its_own_tree(self) -> None:
        step_pid, grandchild_pid = self.pid_file("step.pid"), self.pid_file("grandchild.pid")
        sentinel_pid = self.pid_file("sentinel.pid")
        witnessed = self.root / "peer-witnessed-kill"
        token = uuid.uuid4().hex
        step_event, grandchild_event = f"Local\\runner-{token}-step", f"Local\\runner-{token}-grandchild"
        (self.root / "tests" / "hang.py").write_text(WINDOWS_EVENTS + textwrap.dedent(f"""
            import os, pathlib, subprocess, sys, time
            held = hold_event({step_event!r})
            grandchild = {WINDOWS_EVENTS!r} + (
                "import os, pathlib, sys, time\\n"
                "held = hold_event(sys.argv[2])\\n"
                "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\\n"
                "time.sleep(120)\\n"
            )
            marker = pathlib.Path({self.windows(grandchild_pid)!r})
            subprocess.Popen([sys.executable, "-c", grandchild, str(marker), {grandchild_event!r}])
            deadline = time.monotonic() + 15
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            pathlib.Path({self.windows(step_pid)!r}).write_text(str(os.getpid()))
            time.sleep(120)
        """), encoding="utf-8")
        (self.root / "tests" / "peer.py").write_text(WINDOWS_EVENTS + textwrap.dedent(f"""
            import pathlib, sys, time
            names = ({step_event!r}, {grandchild_event!r})
            started = pathlib.Path({self.windows(step_pid)!r})
            deadline = time.monotonic() + 30
            while not started.exists():
                if time.monotonic() >= deadline:
                    sys.exit(3)
                time.sleep(0.1)
            if not all(event_exists(name) for name in names):
                sys.exit(4)
            deadline = time.monotonic() + 45
            while any(event_exists(name) for name in names):
                if time.monotonic() >= deadline:
                    sys.exit(5)
                time.sleep(0.2)
            pathlib.Path({self.windows(witnessed)!r}).write_text("a-hang stopped while b-peer ran")
        """), encoding="utf-8")
        registry = self.root / "configs" / "test-suites.json"
        registry.write_text(json.dumps({
            "$schema": "./schemas/test-suites.v2.schema.json",
            "schema_version": 2,
            "capabilities": {},
            "steps": [
                {"id": "a-hang", "suites": ["fast"], "argv": ["{python}", "{repo}/tests/hang.py"],
                 "covers": ["tests/hang.py"], "timeout_seconds": 15},
                {"id": "b-peer", "suites": ["fast"], "argv": ["{python}", "{repo}/tests/peer.py"],
                 "covers": ["tests/peer.py"], "timeout_seconds": 90},
            ],
        }), encoding="utf-8")
        sentinel = subprocess.Popen(
            [PY, "-3", "-c",
             f"import os, pathlib, time; pathlib.Path({self.windows(sentinel_pid)!r})"
             ".write_text(str(os.getpid())); time.sleep(180)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(sentinel.wait, 30)
        self.addCleanup(sentinel.kill)
        sentinel_windows_pid = self.wait_for(sentinel_pid)

        report = self.root / "parallel-report.json"
        result = subprocess.run(
            [PY, "-3", self.windows(RUNNER), "--repo-root", self.windows(self.root),
             "--registry", self.windows(registry), "fast", "--jobs", "2", "--case-report",
             "--report-file", self.windows(report)],
            check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180,
        )

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual((payload["state"], payload["context"]["jobs"]), ("complete", 2))
        steps = {step["id"]: step for step in payload["steps"]}
        self.assertEqual((steps["a-hang"]["outcome"], steps["a-hang"]["reason"]),
                         ("timeout", "timeout after 15 seconds"))
        self.assertEqual(steps["a-hang"]["termination"],
                         {"kind": "timeout", "exit_code": None, "signal": None, "cleanup_error": None})
        self.assertEqual(steps["b-peer"]["outcome"], "passed", result.stdout + result.stderr)
        self.assertEqual(steps["b-peer"]["termination"],
                         {"kind": "exited", "exit_code": 0, "signal": None, "cleanup_error": None})
        self.assertTrue(witnessed.exists(), "b-peer did not see a-hang's tree stop while it ran")
        self.assertEqual(self.live_events(step_event, grandchild_event), [])
        for path in (step_pid, grandchild_pid):
            self.assert_gone(self.wait_for(path, timeout=1), path.name)
        self.assertTrue(self.alive(sentinel_windows_pid), "unrelated Windows process was stopped")

    def test_orphaned_pipe_holder_is_reported_without_hanging(self) -> None:
        orphan_pid = self.pid_file("orphan.pid")
        (self.root / "tests" / "orphan.py").write_text(textwrap.dedent(f"""
            import pathlib, subprocess, sys, time
            sleeper = (
                "import os, pathlib, sys, time; "
                "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); "
                "time.sleep(120)"
            )
            marker = pathlib.Path({self.windows(orphan_pid)!r})
            subprocess.Popen([sys.executable, "-c", sleeper, str(marker)])
            deadline = time.monotonic() + 15
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            print("parent exiting", flush=True)
        """), encoding="utf-8")
        registry = self.root / "configs" / "test-suites.json"
        registry.write_text(json.dumps({
            "$schema": "./schemas/test-suites.v2.schema.json",
            "schema_version": 2,
            "capabilities": {},
            "steps": [{"id": "orphan", "suites": ["fast"], "argv": ["{python}", "{repo}/tests/orphan.py"],
                       "covers": ["tests/orphan.py"], "timeout_seconds": 20}],
        }), encoding="utf-8")
        report = self.root / "orphan-report.json"
        started = time.monotonic()
        result = subprocess.run(
            [PY, "-3", self.windows(RUNNER), "--repo-root", self.windows(self.root),
             "--registry", self.windows(registry), "fast", "--jobs", "1", "--case-report",
             "--report-file", self.windows(report)],
            check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        )
        self.assertLess(time.monotonic() - started, 90)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        step = json.loads(report.read_text(encoding="utf-8"))["steps"][0]
        self.assertEqual(step["outcome"], "timeout")
        self.assertIn("step output did not drain", step["termination"]["cleanup_error"])
        self.assertTrue(self.alive(self.wait_for(orphan_pid, timeout=1)),
                        "the orphan should be out of taskkill's reach; cleanup stops it")


if __name__ == "__main__":
    unittest.main()
