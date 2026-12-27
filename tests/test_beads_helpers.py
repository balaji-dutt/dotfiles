"""Regression tests for Beads shell dispatch and sync safety guards."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from tests.support.fixtures import write_executable
from tests.support.powershell import resolve_powershell_runtime


ROOT = Path(__file__).resolve().parents[1]
PWSH = resolve_powershell_runtime(interop="forbid")
SHELL_HELPERS = {
    "bash": ROOT / "dot_local/share/beads-helpers.bash",
    "zsh": ROOT / "dot_local/share/beads-helpers.zsh",
}


class BeadsShellDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.temp = Path(self.temp_dir.name)
        self.bin_dir = self.temp / "bin"
        self.bin_dir.mkdir()
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        subprocess.run(
            ["git", "init", "--quiet", str(self.repo)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.other_repo = self.temp / "other"
        self.other_repo.mkdir()
        subprocess.run(
            ["git", "init", "--quiet", str(self.other_repo)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.log = self.temp / "calls.log"
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'native:%s\n' "$*" >> "$BD_TEST_LOG"
            printf 'native:%s\n' "$*"
            exit "${BD_TEST_NATIVE_EXIT:-0}"
            """, dedent=True,
        )
        assets = self.repo / "assets"
        assets.mkdir()
        (self.repo / ".beads").mkdir()
        (self.repo / ".beads/metadata.json").write_text(
            '{"dolt_database":"dots"}\n', encoding="utf-8"
        )
        write_executable(
            assets / "beads-sync.sh",
            """
            #!/bin/sh
            printf 'sync:%s\n' "$*" >> "$BD_TEST_LOG"
            exit "${BD_TEST_SYNC_EXIT:-0}"
            """, dedent=True,
        )
        self.env = os.environ.copy()
        self.env.update(
            {
                "PATH": f"{self.bin_dir}{os.pathsep}{self.env['PATH']}",
                "BD_TEST_LOG": str(self.log),
                "BD_FILTER_AUTO_IMPORT_NOISE": "0",
            }
        )

    def run_wrapper(
        self,
        shell: str,
        *args: str,
        cwd: Path | None = None,
        env_updates: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = self.env.copy()
        if env_updates:
            env.update(env_updates)
        return subprocess.run(
            [
                shell,
                "-c",
                'source "$1"; shift; bd "$@"',
                "beads-helper-test",
                str(SHELL_HELPERS[shell]),
                *args,
            ],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_direct(self, shell: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                shell,
                "-c",
                'source "$1"; shift; command bd "$@"',
                "beads-helper-test",
                str(SHELL_HELPERS[shell]),
                *args,
            ],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def read_log(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()

    def clear_log(self) -> None:
        self.log.unlink(missing_ok=True)

    def test_pull_and_push_redirect_in_bash_and_zsh(self) -> None:
        for shell in SHELL_HELPERS:
            for action in ("pull", "push"):
                with self.subTest(shell=shell, action=action):
                    self.clear_log()
                    result = self.run_wrapper(shell, "dolt", action)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f"redirecting `bd dolt {action}`", result.stderr)
                    self.assertEqual(self.read_log(), [f"sync:{action}"])

    def test_sync_exit_code_is_propagated(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell):
                self.clear_log()
                result = self.run_wrapper(
                    shell,
                    "dolt",
                    "push",
                    env_updates={"BD_TEST_SYNC_EXIT": "23"},
                )
                self.assertEqual(result.returncode, 23)
                self.assertEqual(self.read_log(), ["sync:push"])

    def test_redirect_refuses_extra_and_global_arguments(self) -> None:
        cases = (("dolt", "push", "--force"), ("--quiet", "dolt", "pull"))
        for shell in SHELL_HELPERS:
            for args in cases:
                with self.subTest(shell=shell, args=args):
                    self.clear_log()
                    result = self.run_wrapper(shell, *args)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("refusing redirected", result.stderr)
                    self.assertEqual(self.read_log(), [])

    def test_directory_selectors_choose_the_sync_repo(self) -> None:
        selectors = (("-C", str(self.repo)), (f"--directory={self.repo}",))
        for shell in SHELL_HELPERS:
            for selector in selectors:
                with self.subTest(shell=shell, selector=selector):
                    self.clear_log()
                    result = self.run_wrapper(
                        shell,
                        *selector,
                        "dolt",
                        "pull",
                        cwd=self.other_repo,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.read_log(), ["sync:pull"])

    def test_other_dolt_commands_pass_through(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell):
                self.clear_log()
                result = self.run_wrapper(shell, "dolt", "status")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("native:dolt status", result.stdout)
                self.assertEqual(self.read_log(), ["native:dolt status"])

    def test_pull_and_push_pass_through_without_sync_asset(self) -> None:
        for shell in SHELL_HELPERS:
            for action in ("pull", "push"):
                with self.subTest(shell=shell, action=action):
                    self.clear_log()
                    result = self.run_wrapper(
                        shell, "dolt", action, cwd=self.other_repo
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.read_log(), [f"native:dolt {action}"])

    def test_command_bd_bypasses_the_wrapper(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell):
                self.clear_log()
                result = self.run_direct(shell, "dolt", "push")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("redirecting", result.stderr)
                self.assertEqual(self.read_log(), ["native:dolt push"])

    def test_create_arguments_are_unchanged_and_snapshot_once(self) -> None:
        cases = (
            (("create", "No owner"), "native:create No owner"),
            (
                ("create", "Explicit owner", "--assignee", "someone"),
                "native:create Explicit owner --assignee someone",
            ),
        )
        for shell in SHELL_HELPERS:
            for args, native_call in cases:
                with self.subTest(shell=shell, args=args):
                    self.clear_log()
                    result = self.run_wrapper(shell, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        self.read_log(), [native_call, "sync:snapshot --if-due"]
                    )
                    self.assertNotIn("balaji", "\n".join(self.read_log()))

    def test_global_options_preserve_posix_shell_parity(self) -> None:
        observed: dict[str, tuple[int, list[str]]] = {}
        for shell in SHELL_HELPERS:
            self.clear_log()
            result = self.run_wrapper(
                shell,
                "--actor",
                "OpenCode",
                "update",
                "dots-1",
                "--title",
                "value with spaces",
            )
            observed[shell] = (result.returncode, self.read_log())

        self.assertEqual(observed["bash"], observed["zsh"])
        self.assertEqual(
            observed["bash"],
            (
                0,
                [
                    "native:--actor OpenCode update dots-1 --title value with spaces",
                    "sync:snapshot --if-due",
                ],
            ),
        )

    def test_bd_1_3_global_flags_are_parsed(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell, case="value flag before dolt pull"):
                self.clear_log()
                result = self.run_wrapper(shell, "--format", "json", "dolt", "pull")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("refusing redirected `bd dolt pull`", result.stderr)
                self.assertEqual(self.read_log(), [])
            for flags in (
                ("--format", "json"),
                ("--database", "dots"),
                ("--mem-profile", "heap.out"),
                ("--no-color",),
                ("--ignore-schema-skew",),
                ("--cpu-profile",),
            ):
                with self.subTest(shell=shell, flags=flags):
                    self.clear_log()
                    result = self.run_wrapper(shell, *flags, "update", "dots-1")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        self.read_log(),
                        [f"native:{' '.join(flags)} update dots-1", "sync:snapshot --if-due"],
                    )

    def test_bd_sync_is_refused(self) -> None:
        for shell in SHELL_HELPERS:
            for args in (("sync",), ("--actor", "Claude", "sync", "--yes")):
                with self.subTest(shell=shell, args=args):
                    self.clear_log()
                    result = self.run_wrapper(shell, *args)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("refusing `bd sync`", result.stderr)
                    self.assertIn("assets/beads-sync.sh pull", result.stderr)
                    self.assertEqual(self.read_log(), [])
            with self.subTest(shell=shell, case="other repo"):
                self.clear_log()
                result = self.run_wrapper(shell, "sync", cwd=self.other_repo)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("command bd sync", result.stderr)
                self.assertEqual(self.read_log(), [])
            with self.subTest(shell=shell, case="help"):
                self.clear_log()
                result = self.run_wrapper(shell, "sync", "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["native:sync --help"])

    def test_native_calls_set_no_remote_adopt(self) -> None:
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'adopt:%s\n' "${BD_NO_REMOTE_ADOPT-unset}" >> "$BD_TEST_LOG"
            """, dedent=True,
        )
        self.env.pop("BD_NO_REMOTE_ADOPT", None)
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell):
                self.clear_log()
                result = self.run_wrapper(shell, "list")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["adopt:1"])
                self.clear_log()
                result = self.run_direct(shell, "list")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["adopt:unset"])

    def test_mutation_classifier_distinguishes_mixed_commands(self) -> None:
        writes = (
            ("update", "dots-1", "--title", "changed"),
            ("comments", "add", "dots-1", "note"),
            ("dep", "add", "dots-1", "dots-2"),
            ("label", "remove", "dots-1", "old"),
            ("restore", "snapshot.jsonl", "--apply"),
            ("remember", "fact"),
            ("heartbeat", "dots-1"),
            ("unclaim", "dots-1"),
            ("conflicts", "resolve", "dots-1"),
            ("events", "prune"),
            ("kv", "set", "key", "value"),
            ("kv", "clear", "key"),
            ("provenance", "record", "--issue", "dots-1"),
        )
        reads = (
            ("list",),
            ("show", "dots-1"),
            ("comments", "dots-1"),
            ("dep", "list", "dots-1"),
            ("label", "list-all"),
            ("epic", "status", "dots-1"),
            ("gate", "show", "dots-1"),
            ("merge-slot", "check", "dots-1"),
            ("todo", "list", "dots-1"),
            ("restore", "snapshot.jsonl"),
            ("conflicts", "list"),
            ("events", "tail"),
            ("kv", "get", "key"),
            ("provenance", "log", "dots-1"),
        )
        for shell in SHELL_HELPERS:
            for args in writes:
                with self.subTest(shell=shell, kind="write", args=args):
                    self.clear_log()
                    result = self.run_wrapper(shell, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.read_log()[-1], "sync:snapshot --if-due")
                    self.assertEqual(len(self.read_log()), 2)
            for args in reads:
                with self.subTest(shell=shell, kind="read", args=args):
                    self.clear_log()
                    result = self.run_wrapper(shell, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.read_log(), [f"native:{' '.join(args)}"])

    def test_snapshot_hook_skips_failure_help_hook_opt_out_and_other_db(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell, case="native failure"):
                self.clear_log()
                result = self.run_wrapper(
                    shell, "update", "dots-1", env_updates={"BD_TEST_NATIVE_EXIT": "31"}
                )
                self.assertEqual(result.returncode, 31)
                self.assertEqual(self.read_log(), ["native:update dots-1"])

            for name, env_updates in (
                ("hook", {"BD_GIT_HOOK": "1"}),
                ("opt out", {"BD_AUTO_SNAPSHOT": "0"}),
            ):
                with self.subTest(shell=shell, case=name):
                    self.clear_log()
                    result = self.run_wrapper(
                        shell, "update", "dots-1", env_updates=env_updates
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.read_log(), ["native:update dots-1"])

            with self.subTest(shell=shell, case="help"):
                self.clear_log()
                result = self.run_wrapper(shell, "update", "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["native:update --help"])

            with self.subTest(shell=shell, case="snapshot failure"):
                self.clear_log()
                result = self.run_wrapper(
                    shell, "update", "dots-1", env_updates={"BD_TEST_SYNC_EXIT": "44"}
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("snapshot failed", result.stderr)

            with self.subTest(shell=shell, case="other database"):
                self.clear_log()
                metadata = self.repo / ".beads/metadata.json"
                metadata.write_text('{"dolt_database":"other"}\n', encoding="utf-8")
                try:
                    result = self.run_wrapper(shell, "update", "other-1")
                finally:
                    metadata.write_text('{"dolt_database":"dots"}\n', encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["native:update other-1"])

    def test_direct_mutation_bypasses_snapshot_wrapper(self) -> None:
        for shell in SHELL_HELPERS:
            with self.subTest(shell=shell):
                self.clear_log()
                result = self.run_direct(shell, "update", "dots-1")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.read_log(), ["native:update dots-1"])


class BeadsLauncherTests(unittest.TestCase):
    def test_bare_launcher_delegates_arguments_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir) / "repo with spaces"
            assets = repo / "assets"
            assets.mkdir(parents=True)
            launcher = assets / "beads-sync"
            shutil.copy2(ROOT / "assets/beads-sync", launcher)
            log = Path(temp_dir) / "calls.log"
            write_executable(
                assets / "beads-sync.sh",
                r"""
                #!/bin/sh
                {
                  printf '%s\n' "$#"
                  printf '%s\n' "$@"
                } > "$BEADS_LAUNCHER_TEST_LOG"
                printf 'delegated stdout\n'
                printf 'delegated stderr\n' >&2
                exit 23
                """, dedent=True,
            )
            env = os.environ.copy()
            env.update(
                {
                    "PATH": f"{assets}{os.pathsep}{env['PATH']}",
                    "BEADS_LAUNCHER_TEST_LOG": str(log),
                }
            )

            result = subprocess.run(
                ["beads-sync", "status", "--dry-run", "value with spaces"],
                cwd=repo,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 23, result.stderr)
            self.assertEqual(result.stdout, "delegated stdout\n")
            self.assertEqual(result.stderr, "delegated stderr\n")
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(),
                ["3", "status", "--dry-run", "value with spaces"],
            )


class BeadsSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.temp = Path(self.temp_dir.name)
        self.repo = self.temp / "repo"
        (self.repo / "assets").mkdir(parents=True)
        (self.repo / ".beads").mkdir()
        (self.repo / ".beads/metadata.json").write_text(
            '{"dolt_database":"dots"}\n', encoding="utf-8"
        )
        shutil.copy2(ROOT / "assets/beads-sync.sh", self.repo / "assets/beads-sync.sh")
        self.bin_dir = self.temp / "bin"
        self.bin_dir.mkdir()
        self.log = self.temp / "calls.log"
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'bd:%s\n' "$*" >> "$BD_TEST_LOG"
            if [ "$1" != export ]; then exit 0; fi
            mode="${BD_TEST_EXPORT_MODE:-success}"
            [ "$mode" != fail ] || exit 17
            shift
            output=""
            while [ "$#" -gt 0 ]; do
              if [ "$1" = -o ]; then output="$2"; shift 2; else shift; fi
            done
            case "$mode" in
              success) printf '%s\n' '{"id":"dots-1"}' '{"id":"dots-2"}' > "$output" ;;
              invalid) printf '%s\n' '{not-json}' > "$output" ;;
              empty) : > "$output" ;;
            esac
            """, dedent=True,
        )
        self.root = self.temp / "share"
        self.root.mkdir()
        self.cache = self.temp / "cache"
        self.env = os.environ.copy()
        self.env.update(
            {
                "PATH": f"{self.bin_dir}{os.pathsep}{self.env['PATH']}",
                "BD_TEST_LOG": str(self.log),
                "BD_SNAPSHOT_ROOT": str(self.root),
                "BD_SNAPSHOT_MACHINE": "Work Station/Ubuntu-24.04",
                "BD_SNAPSHOT_INTERVAL_SECONDS": "600",
                "BD_SNAPSHOT_RETENTION": "10",
                "BD_SNAPSHOT_DEADLINE_SECONDS": "2",
                "XDG_CACHE_HOME": str(self.cache),
            }
        )

    def run_sync(
        self, *args: str, env_updates: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        env = self.env.copy()
        if env_updates:
            env.update(env_updates)
        return subprocess.run(
            [str(self.repo / "assets/beads-sync.sh"), *args],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def snapshots(self) -> list[Path]:
        return sorted(self.root.glob("beads-snapshots/dots/*/*.jsonl"))

    def clear_attempt_marker(self) -> None:
        for marker in self.cache.glob("beads-snapshots/*.attempt"):
            marker.unlink()

    def test_forced_snapshot_normalizes_machine_and_validates_export(self) -> None:
        result = self.run_sync("snapshot")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SNAPSHOT:", result.stdout)
        snapshots = self.snapshots()
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].parent.name, "work-station-ubuntu-24.04")
        self.assertRegex(snapshots[0].name, r"^dots-work-station-ubuntu-24\.04-.*-2\.jsonl$")
        self.assertEqual(len(snapshots[0].read_text(encoding="utf-8").splitlines()), 2)
        calls = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("bd:export --all -o "))
        self.assertFalse(Path(calls[0].removeprefix("bd:export --all -o ")).exists())

    def test_due_snapshot_throttles_before_export_and_at_destination(self) -> None:
        first = self.run_sync("snapshot", "--if-due")
        self.assertEqual(first.returncode, 0, first.stderr)
        first_calls = self.log.read_text(encoding="utf-8").splitlines()

        second = self.run_sync("snapshot", "--if-due")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("attempt is still inside", second.stderr)
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(), first_calls)

        self.clear_attempt_marker()
        third = self.run_sync("snapshot", "--if-due")
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertIn("newest snapshot is still inside", third.stdout)
        self.assertEqual(len(self.snapshots()), 1)
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 2)

    def test_retention_prunes_only_completed_snapshots_for_this_machine(self) -> None:
        other_dir = self.root / "beads-snapshots/dots/another-machine"
        other_dir.mkdir(parents=True)
        other_snapshot = other_dir / "dots-another-machine-old-1.jsonl"
        other_snapshot.write_text('{"id":"other-1"}\n', encoding="utf-8")

        for _ in range(3):
            result = self.run_sync(
                "snapshot", env_updates={"BD_SNAPSHOT_RETENTION": "2"}
            )
            self.assertEqual(result.returncode, 0, result.stderr)

        own = list(
            (self.root / "beads-snapshots/dots/work-station-ubuntu-24.04").glob(
                "*.jsonl"
            )
        )
        self.assertEqual(len(own), 2)
        self.assertTrue(other_snapshot.exists())
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_export_failures_never_publish_and_due_mode_preserves_success(self) -> None:
        for mode in ("fail", "invalid", "empty"):
            with self.subTest(mode=mode, forced=True):
                result = self.run_sync(
                    "snapshot", env_updates={"BD_TEST_EXPORT_MODE": mode}
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.snapshots())

            self.clear_attempt_marker()
            with self.subTest(mode=mode, forced=False):
                result = self.run_sync(
                    "snapshot",
                    "--if-due",
                    env_updates={"BD_TEST_EXPORT_MODE": mode},
                )
                self.assertEqual(result.returncode, 0)
                self.assertIn("no snapshot published", result.stderr)
                self.assertFalse(self.snapshots())
            self.clear_attempt_marker()

    def test_worker_lock_recovery_and_hard_deadline(self) -> None:
        machine_dir = self.root / "beads-snapshots/dots/work-station-ubuntu-24.04"
        lock_dir = machine_dir / ".snapshot.lock"
        lock_dir.mkdir(parents=True)

        blocked = self.run_sync("snapshot")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("already active", blocked.stderr)
        self.assertFalse(self.snapshots())

        old = time.time() - 1201
        os.utime(lock_dir, (old, old))
        recovered = self.run_sync("snapshot")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(len(self.snapshots()), 1)
        self.assertFalse(lock_dir.exists())

        self.clear_attempt_marker()
        started = time.monotonic()
        timed_out = self.run_sync(
            "snapshot",
            env_updates={
                "BD_SNAPSHOT_DEADLINE_SECONDS": "1",
                "BD_SNAPSHOT_TEST_DELAY_SECONDS": "5",
            },
        )
        elapsed = time.monotonic() - started
        self.assertEqual(timed_out.returncode, 124)
        self.assertLess(elapsed, 3)
        self.assertIn("exceeded 1s deadline", timed_out.stderr)
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_missing_root_and_automatic_opt_out_are_safe(self) -> None:
        missing = self.temp / "missing-share"
        forced = self.run_sync(
            "snapshot", env_updates={"BD_SNAPSHOT_ROOT": str(missing)}
        )
        self.assertNotEqual(forced.returncode, 0)
        self.assertIn("snapshot root is unavailable", forced.stderr)

        self.clear_attempt_marker()
        automatic = self.run_sync(
            "snapshot",
            "--if-due",
            env_updates={"BD_SNAPSHOT_ROOT": str(missing)},
        )
        self.assertEqual(automatic.returncode, 0)
        self.assertIn("automatic Beads JSONL snapshot skipped", automatic.stderr)

        self.clear_attempt_marker()
        before = len(self.log.read_text(encoding="utf-8").splitlines())
        disabled = self.run_sync(
            "snapshot", "--if-due", env_updates={"BD_AUTO_SNAPSHOT": "0"}
        )
        self.assertEqual(disabled.returncode, 0, disabled.stderr)
        self.assertIn("disabled", disabled.stderr)
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), before)

    def stub_macos_identity(self, scutil_body: str) -> None:
        self.env.pop("BD_SNAPSHOT_MACHINE", None)
        self.env.pop("WSL_DISTRO_NAME", None)
        self.assertEqual(self.env["BD_SNAPSHOT_ROOT"], str(self.root))
        write_executable(self.bin_dir / "uname", "#!/bin/sh\necho Darwin\n")
        write_executable(
            self.bin_dir / "hostname",
            """
            #!/bin/sh
            if [ "$1" = -s ]; then echo foo; else echo foo.clients.example; fi
            """, dedent=True,
        )
        write_executable(self.bin_dir / "scutil", scutil_body, dedent=True)

    def test_macos_machine_uses_local_hostname(self) -> None:
        self.stub_macos_identity(
            """
            #!/bin/sh
            [ "$1 $2" = "--get LocalHostName" ] || exit 1
            echo Balajis-M4-MacBook-Pro
            """
        )

        result = self.run_sync("snapshot")

        self.assertEqual(result.returncode, 0, result.stderr)
        snapshots = self.snapshots()
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].parent.name, "balajis-m4-macbook-pro-macos")
        self.assertRegex(snapshots[0].name, r"^dots-balajis-m4-macbook-pro-macos-.*\.jsonl$")

    def test_macos_machine_falls_back_to_hostname_when_scutil_fails(self) -> None:
        self.stub_macos_identity("#!/bin/sh\nexit 1\n")

        result = self.run_sync("snapshot")

        self.assertEqual(result.returncode, 0, result.stderr)
        snapshots = self.snapshots()
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].parent.name, "foo.clients.example-macos")


class BeadsSyncRemoteGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.temp = Path(self.temp_dir.name)
        self.repo = self.temp / "repo"
        (self.repo / "assets").mkdir(parents=True)
        (self.repo / ".beads").mkdir()
        (self.repo / ".beads/metadata.json").write_text(
            '{"dolt_database":"test","dolt_server_host":"127.0.0.1",'
            '"dolt_server_user":"root"}',
            encoding="utf-8",
        )
        (self.repo / ".beads/dolt-server.port").write_text("3307\n", encoding="utf-8")
        self.bin_dir = self.temp / "bin"
        self.bin_dir.mkdir()
        self.log = self.temp / "calls.log"
        self.env = os.environ.copy()
        self.env.update(
            {
                "PATH": f"{self.bin_dir}{os.pathsep}{self.env['PATH']}",
                "BD_TEST_LOG": str(self.log),
                "BEADS_DOLT_SERVER_PORT": "3307",
            }
        )

    def install_failing_tools(self) -> None:
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'bd:%s\n' "$*" >> "$BD_TEST_LOG"
            exit 0
            """, dedent=True,
        )
        write_executable(
            self.bin_dir / "dolt",
            """
            #!/bin/sh
            printf 'dolt:%s\n' "$*" >> "$BD_TEST_LOG"
            exit 19
            """, dedent=True,
        )

    def read_calls(self) -> list[str]:
        if not self.log.exists():
            return []
        return self.log.read_text(encoding="utf-8").splitlines()

    def test_posix_server_verbs_fail_loudly_before_side_effects(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.sh", self.repo / "assets/beads-sync.sh")
        self.install_failing_tools()

        for action in ("status", "clean", "pull", "push"):
            with self.subTest(action=action):
                self.log.unlink(missing_ok=True)
                result = subprocess.run(
                    [str(self.repo / "assets/beads-sync.sh"), action],
                    cwd=self.repo,
                    env=self.env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(
                    "Dolt server is unavailable at 127.0.0.1:3307",
                    result.stderr,
                )
                calls = self.read_calls()
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0].startswith("dolt:"))
                self.assertIn("--host 127.0.0.1 --port 3307", calls[0])
                self.assertIn("select 1;", calls[0])

    def test_posix_init_dry_run_does_not_probe_server(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.sh", self.repo / "assets/beads-sync.sh")
        self.install_failing_tools()
        env = self.env.copy()
        env["BD_SYNC_REMOTE"] = "ssh://example.invalid/private"

        result = subprocess.run(
            [str(self.repo / "assets/beads-sync.sh"), "init", "--dry-run"],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_calls(), [])

    def test_posix_push_refuses_missing_remote_before_bd_calls(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.sh", self.repo / "assets/beads-sync.sh")
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'bd:%s\n' "$*" >> "$BD_TEST_LOG"
            exit 0
            """, dedent=True,
        )
        write_executable(
            self.bin_dir / "dolt",
            """
            #!/bin/sh
            printf 'dolt:%s\n' "$*" >> "$BD_TEST_LOG"
            printf 'name\n'
            exit 0
            """, dedent=True,
        )

        result = subprocess.run(
            [str(self.repo / "assets/beads-sync.sh"), "push", "--backup"],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("no Dolt remote configured; refusing push", result.stderr)
        calls = self.log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any(line.startswith("dolt:") for line in calls))
        self.assertFalse(any(line.startswith("bd:") for line in calls))

    def test_posix_pull_and_push_snapshot_before_server_restart(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.sh", self.repo / "assets/beads-sync.sh")
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'bd:%s\n' "$*" >> "$BD_TEST_LOG"
            if [ "$1" = export ]; then
              shift
              while [ "$#" -gt 0 ]; do
                if [ "$1" = -o ]; then
                  printf '%s\n' '{"id":"test-1"}' > "$2"
                  break
                fi
                shift
              done
            fi
            exit 0
            """, dedent=True,
        )
        write_executable(
            self.bin_dir / "dolt",
            """
            #!/bin/sh
            printf 'dolt:%s\n' "$*" >> "$BD_TEST_LOG"
            case "$*" in
              *dolt_remotes*) printf 'name\norigin\n' ;;
              *active_branch*) printf 'branch\nmain\n' ;;
              *dolt_status*) printf 'table_name,is_ignored\n' ;;
            esac
            exit 0
            """, dedent=True,
        )
        share = self.temp / "share"
        share.mkdir()
        env = self.env.copy()
        env.update(
            {
                "BD_SNAPSHOT_ROOT": str(share),
                "BD_SNAPSHOT_MACHINE": "test-host",
                "XDG_CACHE_HOME": str(self.temp / "cache"),
            }
        )

        for action in ("pull", "push"):
            with self.subTest(action=action):
                self.log.unlink(missing_ok=True)
                result = subprocess.run(
                    [
                        str(self.repo / "assets/beads-sync.sh"),
                        action,
                        "--backup",
                    ],
                    cwd=self.repo,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = self.log.read_text(encoding="utf-8").splitlines()
                export_index = next(
                    index for index, call in enumerate(calls) if call.startswith("bd:export")
                )
                stop_index = calls.index("bd:dolt stop")
                self.assertLess(export_index, stop_index)

    @unittest.skipUnless(PWSH, "native pwsh is not available")
    def test_powershell_push_refuses_missing_remote_before_bd_calls(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.ps1", self.repo / "assets/beads-sync.ps1")
        (self.repo / ".beads/dolt/test").mkdir(parents=True)
        write_executable(
            self.bin_dir / "bd",
            """
            #!/bin/sh
            printf 'bd:%s\n' "$*" >> "$BD_TEST_LOG"
            exit 0
            """, dedent=True,
        )
        write_executable(
            self.bin_dir / "dolt",
            """
            #!/bin/sh
            printf 'dolt:%s\n' "$*" >> "$BD_TEST_LOG"
            printf 'name\n'
            exit 0
            """, dedent=True,
        )

        result = subprocess.run(
            [
                PWSH,
                "-NoProfile",
                "-File",
                str(self.repo / "assets/beads-sync.ps1"),
                "push",
                "-Backup",
            ],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("no Dolt remote configured; refusing push", result.stderr)
        calls = self.log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any(line.startswith("dolt:") for line in calls))
        self.assertFalse(any(line.startswith("bd:") for line in calls))

    @unittest.skipUnless(PWSH, "native pwsh is not available")
    def test_powershell_server_verbs_fail_loudly_before_side_effects(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.ps1", self.repo / "assets/beads-sync.ps1")
        (self.repo / ".beads/dolt/test").mkdir(parents=True)
        self.install_failing_tools()

        for action in ("status", "clean", "pull", "push"):
            with self.subTest(action=action):
                self.log.unlink(missing_ok=True)
                result = subprocess.run(
                    [
                        PWSH,
                        "-NoProfile",
                        "-File",
                        str(self.repo / "assets/beads-sync.ps1"),
                        action,
                    ],
                    cwd=self.repo,
                    env=self.env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(
                    "Dolt server is unavailable at 127.0.0.1:3307",
                    result.stderr,
                )
                calls = self.read_calls()
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0].startswith("dolt:"))
                self.assertIn("--host 127.0.0.1 --port 3307", calls[0])
                self.assertIn("select 1;", calls[0])

    @unittest.skipUnless(PWSH, "native pwsh is not available")
    def test_powershell_init_dry_run_does_not_probe_server(self) -> None:
        shutil.copy2(ROOT / "assets/beads-sync.ps1", self.repo / "assets/beads-sync.ps1")
        self.install_failing_tools()
        env = self.env.copy()
        env["BD_SYNC_REMOTE"] = "ssh://example.invalid/private"

        result = subprocess.run(
            [
                PWSH,
                "-NoProfile",
                "-File",
                str(self.repo / "assets/beads-sync.ps1"),
                "init",
                "-DryRun",
            ],
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_calls(), [])


class PowerShellBeadsDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from tests.support.powershell import require_fixture_powershell
        cls.backend = require_fixture_powershell()

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.temp = Path(self.temp_dir.name)
        self.profile = self.temp / 'profile.ps1'
        self.profile.write_text(
            (ROOT / 'private_Documents/PowerShell/Microsoft.PowerShell_profile.ps1').read_text(),
            encoding='utf-8',
        )
        self.bin_dir = self.temp / "bin"
        self.bin_dir.mkdir()
        self.repo = self.temp / "repo"
        (self.repo / "assets").mkdir(parents=True)
        subprocess.run(
            ["git", "init", "--quiet", str(self.repo)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.other_repo = self.temp / "other"
        self.other_repo.mkdir()
        subprocess.run(
            ["git", "init", "--quiet", str(self.other_repo)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.log = self.temp / "calls.log"
        (self.repo / ".beads").mkdir()
        (self.repo / ".beads/metadata.json").write_text(
            '{"dolt_database":"dots"}\n', encoding="utf-8"
        )
        (self.bin_dir / "bd.ps1").write_text(
            "Add-Content -LiteralPath $env:BD_TEST_LOG -Value "
            "('native:' + ($args -join ' '))\n"
            "exit [int]$env:BD_TEST_NATIVE_EXIT\n",
            encoding="utf-8",
        )
        (self.repo / "assets/beads-sync.ps1").write_text(
            "param([string]$Action)\n"
            "Add-Content -LiteralPath $env:BD_TEST_LOG -Value ('sync:' + $Action)\n"
            "exit [int]$env:BD_TEST_SYNC_EXIT\n",
            encoding="utf-8",
        )
        self.env = os.environ.copy()
        self.env.update(
            {
                "PATH": f"{self.bin_dir}{os.pathsep}{self.env['PATH']}",
                "HOME": str(self.temp / "home"),
                "USERPROFILE": str(self.temp / "home"),
                "BD_TEST_LOG": str(self.log),
                "BD_TEST_SYNC_EXIT": "0",
                "BD_TEST_NATIVE_EXIT": "0",
            }
        )

    def run_wrapper(self, *args: str) -> subprocess.CompletedProcess[str]:
        encoded_args = self.encode_arguments(args)
        command = (
            f". {self.backend.quote(self.temp, self.profile)}; "
            f"$callArgs = @({encoded_args}); bd @callArgs; exit $global:LASTEXITCODE"
        )
        return self.run_command(command)

    def encode_arguments(self, args: tuple[str, ...]) -> str:
        translated = []
        for index, arg in enumerate(args):
            if index and args[index - 1] == '-C':
                arg = self.backend.path(self.temp, arg)
            elif arg.startswith('--directory='):
                arg = '--directory=' + self.backend.path(self.temp, arg.split('=', 1)[1])
            translated.append("'" + arg.replace("'", "''") + "'")
        return ','.join(translated)

    def run_command(self, command: str) -> subprocess.CompletedProcess[str]:
        return self.backend.run(
            self.temp, cwd=self.repo, command=command, environ=self.env,
            env_keys=('HOME', 'USERPROFILE', 'BD_TEST_LOG', 'BD_TEST_SYNC_EXIT',
                      'BD_TEST_NATIVE_EXIT', 'BD_NO_REMOTE_ADOPT'),
            path_keys=('HOME', 'USERPROFILE', 'BD_TEST_LOG'),
        )

    def read_calls(self, result: subprocess.CompletedProcess[str]) -> list[str]:
        self.assertTrue(
            self.log.exists(),
            f"calls.log was not written (rc={result.returncode}):\n{result.stdout}{result.stderr}",
        )
        return self.log.read_text(encoding="utf-8").splitlines()

    def run_direct(self, *args: str) -> subprocess.CompletedProcess[str]:
        encoded_args = self.encode_arguments(args)
        command = (
            f". {self.backend.quote(self.temp, self.profile)}; "
            "$nativeBd = (Get-Command bd -CommandType Application, ExternalScript | "
            "Select-Object -First 1).Source; "
            f"$callArgs = @({encoded_args}); & $nativeBd @callArgs; exit $global:LASTEXITCODE"
        )
        return self.run_command(command)

    def test_redirect_and_status_propagation(self) -> None:
        self.env["BD_TEST_SYNC_EXIT"] = "19"
        result = self.run_wrapper("dolt", "push")
        self.assertEqual(result.returncode, 19, result.stderr)
        self.assertIn("redirecting", result.stderr)
        self.assertEqual(self.read_calls(result), ["sync:push"])

    def test_rejection_and_passthrough(self) -> None:
        result = self.run_wrapper("dolt", "pull", "--force")
        self.assertEqual(result.returncode, 2)
        self.assertIn("refusing redirected", result.stderr)
        self.assertFalse(self.log.exists())

        result = self.run_wrapper("dolt", "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_calls(result), ["native:dolt status"])

    def test_direct_native_resolution_bypasses_the_wrapper(self) -> None:
        result = self.run_direct("dolt", "push")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("redirecting", result.stderr)
        self.assertEqual(self.read_calls(result), ["native:dolt push"])

    def test_mutation_snapshot_preserves_native_exit_and_arguments(self) -> None:
        self.env["BD_TEST_SYNC_EXIT"] = "27"
        result = self.run_wrapper("create", "No owner")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("automatic Beads JSONL snapshot failed", result.stderr)
        self.assertEqual(
            self.read_calls(result),
            ["native:create No owner", "sync:snapshot"],
        )

        self.log.unlink(missing_ok=True)
        result = self.run_direct("update", "dots-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.read_calls(result),
            ["native:update dots-1"],
        )

    def test_bd_1_3_flags_sync_refusal_and_new_verbs(self) -> None:
        result = self.run_wrapper("--format", "json", "dolt", "pull")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("refusing redirected", result.stderr)
        self.assertFalse(self.log.exists())

        for args in (("sync",), ("--actor", "Claude", "sync")):
            with self.subTest(args=args):
                result = self.run_wrapper(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("refusing `bd sync`", result.stderr)
                self.assertIn("beads-sync.ps1", result.stderr)
                self.assertFalse(self.log.exists())

        result = self.run_wrapper("sync", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_calls(result), ["native:sync --help"])

        self.env["BD_TEST_SYNC_EXIT"] = "0"
        for args in (
            ("--no-color", "update", "dots-1"),
            ("--format", "json", "heartbeat", "dots-1"),
            ("kv", "set", "key", "value"),
            ("conflicts", "resolve", "dots-1"),
        ):
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                result = self.run_wrapper(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    self.read_calls(result),
                    [f"native:{' '.join(args)}", "sync:snapshot"],
                )

    def test_native_call_sets_and_restores_no_remote_adopt(self) -> None:
        (self.bin_dir / "bd.ps1").write_text(
            "Add-Content -LiteralPath $env:BD_TEST_LOG -Value "
            "('adopt:' + $env:BD_NO_REMOTE_ADOPT)\n",
            encoding="utf-8",
        )
        self.env.pop("BD_NO_REMOTE_ADOPT", None)
        encoded = (
            f". {self.backend.quote(self.temp, self.profile)}; "
            "bd list; Add-Content -LiteralPath $env:BD_TEST_LOG "
            "-Value ('after:' + [string]$env:BD_NO_REMOTE_ADOPT)"
        )
        result = self.run_command(encoded)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read_calls(result), ["adopt:1", "after:"])

    def test_directory_selectors_and_other_repo_passthrough(self) -> None:
        for selector in (("-C", str(self.repo)), (f"--directory={self.repo}",)):
            with self.subTest(selector=selector):
                self.log.unlink(missing_ok=True)
                result = self.run_wrapper(*selector, "dolt", "pull")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    self.read_calls(result),
                    ["sync:pull"],
                )

        self.log.unlink(missing_ok=True)
        result = self.run_wrapper("-C", str(self.other_repo), "dolt", "push")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.read_calls(result),
            [f"native:-C {self.backend.path(self.temp, self.other_repo)} dolt push"],
        )


if __name__ == "__main__":
    unittest.main()
