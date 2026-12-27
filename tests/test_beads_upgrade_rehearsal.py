from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "assets/beads-upgrade-rehearsal.py"


def load_module() -> Any:
    spec = importlib.util.spec_from_file_location("beads_upgrade_rehearsal", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


REHEARSAL = load_module()
POSIX_ONLY = unittest.skipIf(os.name == "nt", "the rehearsal runs on linux and macOS only")
SLEEPER = "import time; time.sleep(600)"

FAKE_BD = """#!/bin/sh
beads="$PWD/.beads"
echo "$*" >> "$beads/bd.log"
case "$1 $2" in
  "dolt stop")
    [ -e "$beads/refuse-stop" ] && exit 1
    [ -e "$beads/ignore-stop" ] && exit 0
    if [ -f "$beads/dolt-server.pid" ]; then
      pid="$(cat "$beads/dolt-server.pid")"
      case "$pid" in
        ''|??????????*|*[!0-9]*|0*|1) ;;
        *) kill "$pid" 2>/dev/null ;;
      esac
      rm -f "$beads/dolt-server.pid"
    fi
    ;;
  "dolt start")
    [ -e "$beads/refuse-start" ] && exit 1
    if [ -f "$beads/foreign-pid" ]; then
      cp "$beads/foreign-pid" "$beads/dolt-server.pid"
    else
      code='import time; time.sleep(600)'
      [ -e "$beads/stubborn" ] && code="import signal, sys; signal.signal(signal.SIGTERM, signal.SIG_IGN); open(sys.argv[1] + '/.beads/stubborn-ready', 'w').close(); $code"
      "$FAKE_PYTHON" -c "$code" "$PWD" >/dev/null 2>&1 &
      echo $! > "$beads/dolt-server.pid"
      echo $! >> "$beads/spawned"
    fi
    cat "$beads/next-port" > "$beads/dolt-server.port"
    ;;
  "list --limit")
    [ -e "$beads/refuse-list" ] && exit 1
    [ -f "$beads/dolt-server.pid" ] || exit 1
    ;;
esac
exit 0
"""

FAKE_DOLT = """#!/bin/sh
case "$1 $2" in
  "remote -v")
    [ -f remotes.txt ] && cat remotes.txt
    ;;
  "remote remove")
    [ -e sticky ] && exit 0
    grep -v "^$3 " remotes.txt > remotes.tmp
    mv remotes.tmp remotes.txt
    ;;
  *)
    echo "count(*)"
    cat "$PWD/.beads/remote-count" 2>/dev/null || echo 0
    ;;
esac
exit 0
"""


def write_script(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


def gone(pid: int, timeout: float = 10.0) -> bool:
    """True once a process that is not this test's child has exited."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.1)
    return False


def kill_test_sleeper(pid_text: str, owner: Path) -> bool:
    """Kill only a pid above 1 that ps shows running this module's sleeper for `owner`.

    A pid file can hold anything, and a negative or zero pid passed to kill
    signals every process the user owns or the whole process group.
    """
    if not (pid_text.isascii() and pid_text.isdigit()) or pid_text.startswith("0"):
        return False
    pid = int(pid_text)
    if pid <= 1 or pid == os.getpid():
        return False
    shown = subprocess.run(
        ["ps", "-ww", "-o", "command=", "-p", str(pid)],
        check=False, capture_output=True, text=True,
    )
    if shown.returncode != 0 or SLEEPER not in shown.stdout or str(owner) not in shown.stdout:
        return False
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGKILL)
    return True


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="beads-rehearsal-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.spawned: list[subprocess.Popen[bytes]] = []
        self.addCleanup(self.reap)

    def reap(self) -> None:
        for process in self.spawned:
            with contextlib.suppress(OSError):
                process.kill()
            process.wait()

    def spawn(self, *extra: str) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(600)", *extra]
        )
        self.spawned.append(process)
        return process

    def kill_recorded_server(self, beads: Path) -> None:
        recorded: list[str] = []
        for name in ("dolt-server.pid", "spawned"):
            with contextlib.suppress(OSError):
                recorded += (beads / name).read_text(encoding="utf-8").split()
        for pid in recorded:
            kill_test_sleeper(pid, self.root)


class ComparisonTests(unittest.TestCase):
    def test_exports_flag_lost_changed_and_dropped_data_but_not_added_fields(self) -> None:
        before = {
            "a-1": {"id": "a-1", "title": "one", "notes": "n"},
            "a-2": {"id": "a-2", "title": "two"},
            "a-3": {"id": "a-3", "title": "three"},
        }
        after = {
            "a-1": {"id": "a-1", "title": "ONE", "extra": 1},
            "a-2": {"id": "a-2", "title": "two", "extra": 2},
            "a-4": {"id": "a-4", "title": "four"},
        }

        problems, added = REHEARSAL.compare_exports(before, after)

        self.assertEqual(added, 2)
        self.assertEqual(
            problems,
            [
                "a-3 is missing after the upgrade",
                "a-4 appeared after the upgrade",
                'a-1.notes was dropped (was "n")',
                'a-1.title changed: "one" -> "ONE"',
            ],
        )
        self.assertEqual(REHEARSAL.compare_exports(before, dict(before)), ([], 0))

        many = {f"a-{n}": {"id": f"a-{n}"} for n in range(60)}
        capped, _ = REHEARSAL.compare_exports(many, {})
        self.assertEqual(len(capped), 41)
        self.assertEqual(capped[-1], "... 20 more difference(s)")

    def test_rows_flag_missing_and_shrunk_tables_only(self) -> None:
        losses, gains = REHEARSAL.compare_rows(
            {"issues": 5, "events": 9, "gone": 1, "same": 2},
            {"issues": 4, "events": 12, "same": 2, "fresh": 0},
        )
        self.assertEqual(losses, ["table gone is gone", "issues shrank from 5 to 4 rows"])
        self.assertEqual(gains, ["table fresh is new", "events grew from 9 to 12 rows"])

    def test_export_loader_rejects_records_without_an_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.jsonl"
            path.write_text('{"id": "a-1"}\n\n{"id": "a-2", "k": 1}\n', encoding="utf-8")
            self.assertEqual(sorted(REHEARSAL.load_export(path)), ["a-1", "a-2"])
            path.write_text('{"title": "no id"}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "line 1 is not an issue record"):
                REHEARSAL.load_export(path)

    def test_bd_json_shapes_are_unwrapped(self) -> None:
        record = {"id": "a-1"}
        for payload in (record, [record], {"schema_version": 1, "data": [record]},
                        {"schema_version": 1, "data": record}):
            self.assertEqual(REHEARSAL.unwrap(payload), record)

    def test_expected_foreign_keys_come_from_beads_sync(self) -> None:
        keys = REHEARSAL.expected_clone_local_fks()
        self.assertIn("events.fk_events_issue", keys)
        self.assertTrue(all(key.count(".") == 1 for key in keys))


CONSENT_TEXT = (
    "Error: failed to open database: schema version mismatch: database is at v66, "
    "binary expects v74; bd does not migrate a database without explicit consent — "
    "run `bd migrate schema` in that workspace to migrate"
)


def reply(returncode: int = 0, stdout: str = "", stderr: str = "") -> Any:
    return REHEARSAL.Completed(["bd"], returncode, stdout, stderr, 0.5)


class ScriptedScratch:
    """Stands in for Scratch: answers bd calls in order and records each one."""

    def __init__(self, replies: list[Any], scalars: list[str] | None = None) -> None:
        self.replies = list(replies)
        self.scalars = list(scalars or [])
        self.calls: list[tuple[str, ...]] = []

    def bd(self, *args: str, **_kwargs: Any) -> Any:
        self.calls.append(args)
        return self.replies.pop(0)

    def bd_from(self, label: str, *args: str, **_kwargs: Any) -> Any:
        self.calls.append((f"from:{label}", *args))
        return self.replies.pop(0)

    def scalar(self, _query: str) -> str:
        return self.scalars.pop(0)


class ConsentedMigrationTests(unittest.TestCase):
    LIST = ("list", "--limit", "1", "--json")

    def setUp(self) -> None:
        self.report = REHEARSAL.Report()
        silence = mock.patch("sys.stdout", io.StringIO())
        silence.start()
        self.addCleanup(silence.stop)

    def test_a_store_the_proposed_bd_opens_is_not_migrated(self) -> None:
        scratch = ScriptedScratch([reply()])
        opened = REHEARSAL.open_proposed(scratch, self.report)
        self.assertEqual(opened.returncode, 0)
        self.assertEqual(scratch.calls, [self.LIST])
        self.assertEqual(self.report.checks, [])
        self.assertNotIn("migration_needs_consent", self.report.facts)

    def test_a_consent_refusal_is_answered_with_bd_migrate_schema(self) -> None:
        for stream in ("stdout", "stderr"):
            with self.subTest(stream=stream):
                report = REHEARSAL.Report()
                scratch = ScriptedScratch(
                    [reply(1, **{stream: CONSENT_TEXT}), reply(), reply(stdout="[]")]
                )
                opened = REHEARSAL.open_proposed(scratch, report)
                self.assertEqual(opened.returncode, 0)
                self.assertEqual(scratch.calls, [self.LIST, ("migrate", "schema"), self.LIST])
                self.assertTrue(report.facts["migration_needs_consent"])
                self.assertEqual(
                    [(check["name"], check["status"]) for check in report.checks],
                    [("bd migrate schema migrates the copy", "PASS")],
                )

    def test_a_failed_migration_is_a_failed_check_and_the_store_stays_closed(self) -> None:
        scratch = ScriptedScratch(
            [reply(1, stderr=CONSENT_TEXT), reply(1, stderr="migration 0073 failed")]
        )
        opened = REHEARSAL.open_proposed(scratch, self.report)
        self.assertEqual(opened.returncode, 1)
        self.assertEqual(scratch.calls, [self.LIST, ("migrate", "schema")])
        self.assertTrue(self.report.failed)
        self.assertIn("migration 0073 failed", self.report.checks[0]["detail"])

    def test_any_other_failure_to_open_is_not_treated_as_consent(self) -> None:
        for text in (
            "connection refused",
            "schema version mismatch: database is at v74, binary knows up to v66 "
            "(8 migrations ahead); do not run `bd migrate schema` with this bd",
        ):
            with self.subTest(text=text):
                scratch = ScriptedScratch([reply(1, stderr=text)])
                opened = REHEARSAL.open_proposed(scratch, self.report)
                self.assertEqual(opened.returncode, 1)
                self.assertEqual(scratch.calls, [self.LIST])
        self.assertEqual(self.report.checks, [])

    def test_a_stale_recorded_version_is_stamped_with_bd_migrate_once(self) -> None:
        current = ScriptedScratch([], scalars=["1.4.0"])
        REHEARSAL.stamp_version(current, self.report, "1.4.0")
        self.assertEqual(current.calls, [])
        self.assertEqual(self.report.checks, [])

        stale = ScriptedScratch([reply()], scalars=["1.3.4", "1.4.0"])
        REHEARSAL.stamp_version(stale, self.report, "1.4.0")
        self.assertEqual(stale.calls, [("migrate",)])
        self.assertTrue(self.report.facts["version_needs_bd_migrate"])
        self.assertFalse(self.report.failed)

        stuck_report = REHEARSAL.Report()
        stuck = ScriptedScratch([reply()], scalars=["1.3.4", "1.3.4"])
        REHEARSAL.stamp_version(stuck, stuck_report, "1.4.0")
        self.assertNotIn("version_needs_bd_migrate", stuck_report.facts)

    def test_a_failing_bd_migrate_is_a_failed_check(self) -> None:
        scratch = ScriptedScratch([reply(1, stderr="remote-migrate gate")], scalars=["1.3.4"])
        REHEARSAL.stamp_version(scratch, self.report, "1.4.0")
        self.assertTrue(self.report.failed)
        self.assertIn("remote-migrate gate", self.report.checks[0]["detail"])
        self.assertNotIn("version_needs_bd_migrate", self.report.facts)

    def test_the_installed_bd_is_tried_against_the_migrated_copy(self) -> None:
        refusal = "schema version mismatch: database is at v74, binary knows up to v66"
        for answer, outcome in (
            (reply(), "opens"),
            (reply(1, stdout=refusal), "refused"),
            (reply(124, stderr="timed out after 900s"), "error"),
        ):
            with self.subTest(outcome=outcome):
                report = REHEARSAL.Report()
                scratch = ScriptedScratch([answer])
                REHEARSAL.report_old_client(scratch, report, "1.3.4")
                self.assertEqual(scratch.calls, [("from:current", *self.LIST)])
                self.assertEqual(report.facts["installed_bd_on_migrated_store"], outcome)
                self.assertEqual(report.checks, [])


class PassScratch:
    """Stands in for Scratch through a whole proposed pass and logs each step in order."""

    def __init__(self, consent: bool, recorded: str, schema: str) -> None:
        self.migrated = not consent
        self.recorded = recorded
        self.schema = schema
        self.log: list[str] = []

    def start_server(self) -> None:
        self.log.append("start")

    def bd(self, *args: str, **_kwargs: Any) -> Any:
        self.log.append(" ".join(args))
        if args[0] == "list" and not self.migrated:
            return reply(1, stderr=CONSENT_TEXT)
        if args == ("migrate", "schema"):
            self.migrated = True
        elif args == ("migrate",):
            self.recorded = "1.4.0"
        elif args[0] == "version":
            return reply(stdout='{"version": "1.4.0"}')
        return reply()

    def bd_from(self, label: str, *args: str, **_kwargs: Any) -> Any:
        self.log.append(f"from:{label} " + " ".join(args))
        return reply(1, stderr="schema version mismatch: database is at v74")

    def scalar(self, _query: str) -> str:
        return self.recorded

    def run(self, argv: list[str], **_kwargs: Any) -> Any:
        self.log.append("run " + argv[-1])
        return reply()

    def snapshot(self, export_to: Path) -> dict[str, Any]:
        self.log.append("snapshot")
        export_to.write_text('{"id": "a-1", "title": "one"}\n', encoding="utf-8")
        return {
            "bd_version": self.recorded, "schema_version": self.schema,
            "rows": {"issues": 1}, "foreign_keys": [],
        }


class ProposedPassOrderTests(TempCase):
    BEFORE = {"bd_version": "1.3.4", "schema_version": "66", "rows": {"issues": 1},
              "foreign_keys": []}

    def run_pass(self, scratch: PassScratch) -> Any:
        report = REHEARSAL.Report()
        (self.root / "baseline.jsonl").write_text(
            '{"id": "a-1", "title": "one"}\n', encoding="utf-8"
        )
        with mock.patch.object(REHEARSAL, "write_probe"), \
                mock.patch.object(REHEARSAL, "expected_clone_local_fks", return_value=set()), \
                contextlib.redirect_stdout(io.StringIO()):
            REHEARSAL.proposed_pass(
                scratch, report, self.BEFORE, {"bd": "1.4.0", "dolt": "2.7.7"}, self.root
            )
        return report

    def statuses(self, report: Any) -> dict[str, str]:
        return {check["name"]: check["status"] for check in report.checks}

    def test_a_consented_migration_is_stamped_before_the_data_is_compared(self) -> None:
        scratch = PassScratch(consent=True, recorded="1.3.4", schema="74")
        report = self.run_pass(scratch)
        self.assertFalse(report.failed, report.checks)
        self.assertLess(scratch.log.index("migrate"), scratch.log.index("snapshot"))
        self.assertEqual(scratch.log.count("snapshot"), 1)
        self.assertEqual(scratch.log[-1], "from:current list --limit 1 --json")
        statuses = self.statuses(report)
        self.assertEqual(statuses["bd migrate schema migrates the copy"], "PASS")
        self.assertEqual(statuses["bd migrate records the proposed version"], "PASS")
        self.assertEqual(statuses["store records the proposed bd version"], "PASS")
        self.assertTrue(report.facts["schema_moved"])
        self.assertTrue(report.facts["version_needs_bd_migrate"])
        self.assertEqual(report.facts["installed_bd_on_migrated_store"], "refused")

    def test_without_a_consent_refusal_a_stale_version_stays_a_failure(self) -> None:
        scratch = PassScratch(consent=False, recorded="1.3.4", schema="66")
        report = self.run_pass(scratch)
        self.assertNotIn("migrate", scratch.log)
        self.assertEqual(self.statuses(report)["store records the proposed bd version"], "FAIL")
        self.assertFalse(report.facts["schema_moved"])
        self.assertFalse([step for step in scratch.log if step.startswith("from:")])

    def test_any_other_failure_to_open_fails_the_run_and_stops_it(self) -> None:
        scratch = PassScratch(consent=False, recorded="1.3.4", schema="66")
        refused = reply(1, stderr="connection refused")
        with mock.patch.object(scratch, "bd", return_value=refused) as bd:
            report = self.run_pass(scratch)
        self.assertTrue(report.failed)
        self.assertEqual(self.statuses(report), {"proposed bd opens the store": "FAIL"})
        bd.assert_called_once_with("list", "--limit", "1", "--json")
        self.assertNotIn("snapshot", scratch.log)

    def test_an_upgrade_without_a_migration_runs_no_extra_bd_commands(self) -> None:
        scratch = PassScratch(consent=False, recorded="1.4.0", schema="66")
        report = self.run_pass(scratch)
        self.assertFalse(report.failed, report.checks)
        self.assertNotIn("migrate", scratch.log)
        self.assertFalse([step for step in scratch.log if step.startswith("from:")])
        self.assertNotIn("migration_needs_consent", report.facts)


class CopyTests(TempCase):
    def make_source(self) -> Path:
        beads = self.root / "live" / ".beads"
        database = beads / "dolt" / "dots" / ".dolt"
        (database / "noms").mkdir(parents=True)
        (database / "noms" / "manifest").write_text("data", encoding="utf-8")
        (database / "sql-server.info").write_text("123:3306", encoding="utf-8")
        (database / "git-remote-cache" / "abc").mkdir(parents=True)
        (database / "git-remote-cache" / "abc" / "config").write_text("url", encoding="utf-8")
        for name, text in (
            ("metadata.json", "{}"), ("config.yaml", "a: b"), (".local_version", "1.3.2"),
            ("config.local.yaml", "sync.remote: secret"), ("dolt-server.pid", "1"),
            ("in-progress-claude.json", "{}"),
        ):
            (beads / name).write_text(text, encoding="utf-8")
        return beads

    def test_copy_takes_the_database_and_state_files_and_nothing_private(self) -> None:
        beads = self.make_source()
        target = self.root / "copy" / ".beads"

        REHEARSAL.copy_beads(beads, target)

        copied = sorted(
            path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()
        )
        self.assertEqual(
            copied,
            [".local_version", "config.yaml", "dolt/dots/.dolt/noms/manifest", "metadata.json"],
        )

    @POSIX_ONLY
    def test_copy_refuses_a_database_reached_through_a_symlink(self) -> None:
        beads = self.make_source()
        (beads / "dolt" / "dots" / ".dolt" / "linked").symlink_to(self.root)
        with self.assertRaisesRegex(REHEARSAL.Refused, "is a symlink"):
            REHEARSAL.copy_beads(beads, self.root / "copy" / ".beads")
        self.assertFalse((self.root / "copy").exists())

    def test_restore_points_are_pruned_only_for_the_same_project(self) -> None:
        beads = self.make_source()
        project = beads.parent
        state = self.root / "state"
        manifest = {"project": str(project), "database": "dots"}
        first = REHEARSAL.take_restore_point(project, state, "20260101T000000Z-1", manifest)
        points = state / "restore-points"
        other = points / "other-project"
        other.mkdir()
        (other / REHEARSAL.RESTORE_MARKER).write_text(
            json.dumps({"project": "/somewhere/else"}), encoding="utf-8"
        )
        unmarked = points / "unmarked"
        unmarked.mkdir()
        (unmarked / "keep-me").write_text("x", encoding="utf-8")
        second = REHEARSAL.take_restore_point(project, state, "20260102T000000Z-2", manifest)

        REHEARSAL.prune_restore_points(state, second, project)

        self.assertEqual(
            sorted(path.name for path in points.iterdir()),
            ["20260102T000000Z-2", "other-project", "unmarked"],
        )
        self.assertFalse(first.exists())
        marker = json.loads((second / REHEARSAL.RESTORE_MARKER).read_text(encoding="utf-8"))
        self.assertTrue(marker["complete"])
        self.assertTrue((second / ".beads" / "dolt" / "dots" / ".dolt" / "noms" / "manifest").is_file())

    def test_an_untrusted_copy_is_discarded_and_other_directories_are_left_alone(self) -> None:
        beads = self.make_source()
        project = beads.parent
        state = self.root / "state"
        stamp = "20260101T000000Z-1"
        taken = REHEARSAL.take_restore_point(
            project, state, stamp, {"project": str(project), "taken": stamp}
        )
        points = state / "restore-points"
        for name, marker in (
            ("foreign", {"project": "/somewhere/else", "taken": "foreign"}),
            ("another-run", {"project": str(project), "taken": "20250101T000000Z-9"}),
        ):
            (points / name).mkdir()
            (points / name / REHEARSAL.RESTORE_MARKER).write_text(
                json.dumps(marker), encoding="utf-8"
            )
        (points / "unmarked").mkdir()

        for target in sorted(points.iterdir()) + [points / "absent"]:
            REHEARSAL.discard_untrusted_copy(target, project)

        self.assertFalse(taken.exists())
        self.assertEqual(
            sorted(path.name for path in points.iterdir()),
            ["another-run", "foreign", "unmarked"],
        )

    @POSIX_ONLY
    def test_a_copy_taken_while_the_server_came_back_leaves_no_restore_point(self) -> None:
        beads = self.make_source()
        project = beads.parent
        (beads / "metadata.json").write_text(
            json.dumps({"dolt_mode": "server", "dolt_database": "dots"}), encoding="utf-8"
        )
        state = self.root / "state"
        tool = self.root / "tool"
        tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        tool.chmod(0o755)

        copies: list[int] = []

        @contextlib.contextmanager
        def restarted_mid_copy(*args: Any) -> Any:
            del args
            yield
            copies.append(len(list((state / "restore-points").iterdir())))
            raise REHEARSAL.Refused("the live Dolt server started again during the copy")

        arguments = REHEARSAL.build_parser().parse_args(
            ["--bd", "1.3.4", "--dolt", "2.7.3", "--project", str(project), "--stop-server",
             "--state-dir", str(state), "--toolchain-dir", str(self.root / "cache")]
        )
        toolchain = mock.Mock()
        toolchain.require_version.side_effect = lambda value, name: value
        toolchain.install.return_value = tool
        toolchain.ToolchainError = RuntimeError
        toolchain.TOOLS = {"bd": object(), "dolt": object()}
        with mock.patch.object(REHEARSAL, "load_helper", return_value=toolchain), \
                mock.patch.object(REHEARSAL, "resolve_installed", return_value=tool), \
                mock.patch.object(REHEARSAL, "tool_version", return_value="1.3.2"), \
                mock.patch.object(REHEARSAL, "live_server_stopped", restarted_mid_copy), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(REHEARSAL.Refused, "started again during the copy"):
                REHEARSAL.rehearse(arguments, REHEARSAL.Report())

        self.assertEqual(copies, [1])
        self.assertEqual(list((state / "restore-points").iterdir()), [])

    def test_metadata_must_describe_a_local_server_mode_database(self) -> None:
        beads = self.make_source()
        project = beads.parent
        good = {"dolt_mode": "server", "dolt_database": "dots", "dolt_server_host": "127.0.0.1"}
        (beads / "metadata.json").write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(REHEARSAL.read_metadata(project), ("dots", "root"))
        self.assertEqual(REHEARSAL.find_project(project), project)

        for change, message in (
            ({"dolt_mode": "embedded"}, "not in Dolt server mode"),
            ({"dolt_server_host": "db.example.com"}, "non-local Dolt server"),
            ({"dolt_database": "dots; drop"}, "unexpected dolt_database"),
            ({"dolt_server_user": "root'--"}, "unexpected dolt_database or dolt_server_user"),
            ({"dolt_database": "absent"}, "no Dolt database named absent"),
        ):
            with self.subTest(change=change):
                (beads / "metadata.json").write_text(
                    json.dumps({**good, **change}), encoding="utf-8"
                )
                with self.assertRaisesRegex(REHEARSAL.Refused, message):
                    REHEARSAL.read_metadata(project)

        with self.assertRaisesRegex(REHEARSAL.Refused, "no .beads/dolt under"):
            REHEARSAL.find_project(self.root)


@POSIX_ONLY
class LiveServerTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.project = self.root / "live"
        self.beads = self.project / ".beads"
        self.beads.mkdir(parents=True)
        (self.beads / "next-port").write_text("3307\n", encoding="utf-8")
        self.bd = write_script(self.root / "bd", FAKE_BD)
        self.report = REHEARSAL.Report()
        environment = mock.patch.dict(os.environ, {"FAKE_PYTHON": sys.executable})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.kill_recorded_server, self.beads)
        waits = mock.patch.object(REHEARSAL, "LIVE_STOP_WAIT", 1.5)
        waits.start()
        self.addCleanup(waits.stop)

    def start_live(self) -> subprocess.Popen[bytes]:
        server = self.spawn(str(self.project))
        (self.beads / "dolt-server.pid").write_text(f"{server.pid}\n", encoding="utf-8")
        return server

    def held(self, allow: bool = True) -> Any:
        return REHEARSAL.live_server_stopped(self.project, self.bd, allow, self.report)

    def commands(self) -> list[str]:
        log = self.beads / "bd.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def quiet(self) -> Any:
        return contextlib.redirect_stdout(io.StringIO())

    def test_running_server_is_not_stopped_without_permission(self) -> None:
        server = self.start_live()
        with self.assertRaisesRegex(REHEARSAL.Refused, "rerun with --stop-server"):
            with self.held(allow=False):
                self.fail("the body must not run")
        self.assertIsNone(server.poll())
        self.assertEqual(self.commands(), [])

    def test_server_is_down_during_the_copy_and_back_afterwards(self) -> None:
        server = self.start_live()
        with self.quiet(), self.held():
            self.assertIsNone(REHEARSAL.server_pid(self.beads))
            self.assertIsNotNone(server.wait(timeout=10))
        self.assertIsNotNone(REHEARSAL.server_pid(self.beads))
        self.assertEqual(self.commands(), ["dolt stop", "dolt start", "list --limit 1"])
        self.assertEqual(
            [(check["name"], check["status"]) for check in self.report.checks],
            [("live Dolt server restarted and answering", "PASS")],
        )

    def test_server_is_restarted_when_the_copy_fails_or_is_interrupted(self) -> None:
        for error in (OSError("disk full"), KeyboardInterrupt(), SystemExit(143)):
            with self.subTest(error=type(error).__name__):
                self.kill_recorded_server(self.beads)
                self.start_live()
                with self.quiet(), self.assertRaises(type(error)):
                    with self.held():
                        raise error
                self.assertIsNotNone(REHEARSAL.server_pid(self.beads))

    def test_a_server_that_will_not_stop_is_left_running_and_reported(self) -> None:
        server = self.start_live()
        (self.beads / "ignore-stop").write_text("", encoding="utf-8")
        with self.quiet(), self.assertRaisesRegex(REHEARSAL.Refused, "could not stop the live"):
            with self.held():
                self.fail("the body must not run")
        self.assertIsNone(server.poll())
        self.assertEqual(REHEARSAL.server_pid(self.beads), server.pid)
        self.assertEqual(self.commands(), ["dolt stop", "list --limit 1"])

    def test_a_server_restarted_by_another_session_invalidates_the_copy(self) -> None:
        self.start_live()
        with self.quiet(), self.assertRaisesRegex(REHEARSAL.Refused, "started again during"):
            with self.held():
                subprocess.run([str(self.bd), "dolt", "start"], cwd=self.project, check=True)
        self.assertIsNotNone(REHEARSAL.server_pid(self.beads))

    def test_a_stopped_server_is_copied_as_is_and_not_started(self) -> None:
        with self.held(allow=False):
            pass
        self.assertEqual(self.commands(), [])
        self.assertEqual(self.report.checks, [])

    def test_a_failed_restart_is_a_failed_check_with_the_manual_command(self) -> None:
        self.start_live()
        (self.beads / "refuse-start").write_text("", encoding="utf-8")
        with self.quiet(), self.held():
            pass
        self.assertTrue(self.report.failed)
        self.assertTrue(self.report.facts["live_restart_failed"])
        self.assertIn("bd dolt start", self.report.checks[0]["detail"])

    def test_termination_signals_are_held_off_while_the_server_restarts(self) -> None:
        self.start_live()
        before = {number: signal.getsignal(number) for number in REHEARSAL.TERMINATION_SIGNALS}
        seen: list[dict[int, Any]] = []
        real_run = REHEARSAL.run

        def watching(argv: list[str], **kwargs: Any) -> Any:
            if argv[1:] == ["dolt", "start"]:
                seen.append({n: signal.getsignal(n) for n in REHEARSAL.TERMINATION_SIGNALS})
                self.assertTrue(kwargs.get("detached"))
            return real_run(argv, **kwargs)

        with mock.patch.object(REHEARSAL, "run", watching), self.quiet(), \
                self.assertRaises(OSError):
            with self.held():
                raise OSError("copy failed")
        self.assertEqual(
            seen, [{number: signal.SIG_IGN for number in REHEARSAL.TERMINATION_SIGNALS}]
        )
        self.assertEqual(
            {n: signal.getsignal(n) for n in REHEARSAL.TERMINATION_SIGNALS}, before
        )
        self.assertIsNotNone(REHEARSAL.server_pid(self.beads))

    def test_detached_commands_get_default_signals_in_their_own_session(self) -> None:
        probe = (
            "import os, signal; print(os.getsid(0) == os.getpid(), "
            "signal.getsignal(signal.SIGTERM) is signal.SIG_DFL, "
            "signal.getsignal(signal.SIGHUP) is signal.SIG_DFL)"
        )
        for number in (signal.SIGHUP, signal.SIGTERM):
            self.addCleanup(signal.signal, number, signal.signal(number, signal.SIG_IGN))
        environment = dict(os.environ)
        detached = REHEARSAL.run(
            [sys.executable, "-c", probe], cwd=self.root, env=environment, detached=True
        )
        attached = REHEARSAL.run([sys.executable, "-c", probe], cwd=self.root, env=environment)
        self.assertEqual(detached.stdout.split(), ["True", "True", "True"])
        self.assertEqual(attached.stdout.split(), ["False", "False", "False"])

    def test_a_restarted_server_that_does_not_answer_is_a_failed_check(self) -> None:
        self.start_live()
        (self.beads / "refuse-list").write_text("", encoding="utf-8")
        with self.quiet(), self.held():
            pass
        self.assertIsNotNone(REHEARSAL.server_pid(self.beads))
        self.assertTrue(self.report.facts["live_restart_failed"])

    def test_only_a_missing_process_counts_as_stopped(self) -> None:
        probe = self.root / "probe"
        probe.mkdir()
        pid_file = probe / "dolt-server.pid"
        pid_file.write_text("4242\n", encoding="utf-8")
        for error, expected in (
            (None, 4242),
            (PermissionError(), 4242),
            (ProcessLookupError(), None),
            (OSError("other"), None),
        ):
            with self.subTest(error=error), \
                    mock.patch.object(REHEARSAL.os, "kill", side_effect=error) as kill:
                self.assertEqual(REHEARSAL.server_pid(probe), expected)
                kill.assert_called_once_with(4242, 0)
        for text in ("", "not a pid", "0", "1", "-1", "12 34"):
            with self.subTest(text=text), mock.patch.object(REHEARSAL.os, "kill") as kill:
                pid_file.write_text(text, encoding="utf-8")
                self.assertIsNone(REHEARSAL.server_pid(probe))
                kill.assert_not_called()
        pid_file.unlink()

    def test_test_cleanup_never_signals_a_pid_it_cannot_identify(self) -> None:
        bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(bystander.wait)
        self.addCleanup(bystander.kill)
        sleeper = self.spawn(str(self.root))
        elsewhere = self.spawn("/some/other/test/run")
        with mock.patch.object(os, "kill") as kill:
            for text in ("-1", "0", "1", "00", "01", f"0{sleeper.pid}", "", "abc", "12 34",
                         "+5", "9" * 40, str(os.getpid()), str(bystander.pid),
                         str(elsewhere.pid)):
                with self.subTest(text=text):
                    self.assertFalse(kill_test_sleeper(text, self.root))
            kill.assert_not_called()
            self.assertTrue(kill_test_sleeper(str(sleeper.pid), self.root))
            kill.assert_called_once_with(sleeper.pid, signal.SIGKILL)

    def test_the_stand_in_bd_never_signals_an_unsafe_pid(self) -> None:
        signalling = 'kill "$pid" 2>/dev/null'
        self.assertEqual(FAKE_BD.count("kill "), 1)
        self.assertIn(
            "      case \"$pid\" in\n"
            "        ''|??????????*|*[!0-9]*|0*|1) ;;\n"
            f"        *) {signalling} ;;\n",
            FAKE_BD,
        )
        printing = write_script(
            self.root / "printing-bd", FAKE_BD.replace(signalling, 'echo "WOULD_KILL $pid"')
        )
        self.assertNotIn("kill ", printing.read_text(encoding="utf-8"))

        def stop(text: str) -> str:
            (self.beads / "dolt-server.pid").write_text(text, encoding="utf-8")
            done = subprocess.run(
                [str(printing), "dolt", "stop"], cwd=self.project, check=False,
                capture_output=True, text=True,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertFalse((self.beads / "dolt-server.pid").exists())
            return done.stdout.strip()

        for text in ("0", "00", "01", "1", "-1", "-0", "", "abc", "1 2", "+7", "4294967295",
                     "9" * 20):
            with self.subTest(text=text):
                self.assertEqual(stop(text), "")
        self.assertEqual(stop("4242\n"), "WOULD_KILL 4242")

    def test_a_stale_pid_file_counts_as_a_stopped_server(self) -> None:
        finished = self.spawn()
        finished.kill()
        finished.wait()
        (self.beads / "dolt-server.pid").write_text(f"{finished.pid}\n", encoding="utf-8")
        with self.held(allow=False):
            pass
        self.assertEqual(self.commands(), [])


@POSIX_ONLY
class ScratchServerTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.run_dir = self.root / "run"
        self.scratch = REHEARSAL.Scratch(self.run_dir, "dots", "root", 3306)
        self.scratch.beads.mkdir(parents=True)
        (self.scratch.beads / "next-port").write_text("40123\n", encoding="utf-8")
        self.scratch.use(
            "test", write_script(self.root / "bd", FAKE_BD), write_script(self.root / "dolt", FAKE_DOLT)
        )
        environment = mock.patch.dict(os.environ, {"FAKE_PYTHON": sys.executable})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.kill_recorded_server, self.scratch.beads)
        waits = mock.patch.object(REHEARSAL, "SCRATCH_STOP_WAIT", 5.0)
        waits.start()
        self.addCleanup(waits.stop)
        original = self.scratch.env
        self.scratch.env = lambda: {**original(), "FAKE_PYTHON": sys.executable}  # type: ignore[method-assign]

    def test_environment_is_private_and_carries_no_live_settings(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"BEADS_DOLT_SERVER_PORT": "26647", "BEADS_DOLT_CLI_DIR": "/live",
             "DOLT_ROOT_PATH": "/live", "SSH_AUTH_SOCK": "/live.sock"},
        ):
            env = REHEARSAL.Scratch(self.run_dir, "dots", "root", None)
            env.bin = self.scratch.bin
            values = env.env()
        self.assertEqual(values["HOME"], str(self.run_dir / "home"))
        self.assertEqual(
            values["PATH"], os.pathsep.join((str(self.scratch.bin), "/usr/bin", "/bin"))
        )
        self.assertNotIn("FAKE_PYTHON", values)
        self.assertEqual(values["BD_NO_REMOTE_ADOPT"], "1")
        self.assertEqual(values["BD_DISABLE_METRICS"], "1")
        self.assertFalse([key for key in values if key.startswith(("BEADS_", "DOLT_", "SSH_"))])
        self.assertEqual(
            sorted(path.name for path in self.scratch.bin.iterdir() if path.name in ("bd", "dolt")),
            ["bd", "dolt"],
        )

    def test_another_pair_of_binaries_runs_in_the_same_private_environment(self) -> None:
        other = write_script(
            self.root / "other-bd",
            '#!/bin/sh\nprintf \'%s|%s|%s\' "other $*" "$HOME" "${BEADS_DOLT_SERVER_PORT:-unset}"\n',
        )
        self.scratch.use("other", other, self.root / "dolt")
        self.scratch.bin = self.run_dir / "bin-test"
        with mock.patch.dict(os.environ, {"BEADS_DOLT_SERVER_PORT": "26647"}):
            done = self.scratch.bd_from("other", "list", "--json")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, f"other list --json|{self.run_dir / 'home'}|unset")
        self.assertEqual(self.scratch.bin, self.run_dir / "bin-test")

    def test_started_server_is_stopped_even_when_bd_cannot_stop_it(self) -> None:
        self.scratch.start_server()
        pid = self.scratch.pid
        self.assertIsNotNone(pid)
        self.assertTrue(self.scratch.stop_server())
        self.assertTrue(gone(pid))

        self.scratch.start_server()
        pid = self.scratch.pid
        (self.scratch.beads / "ignore-stop").write_text("", encoding="utf-8")
        self.assertTrue(self.scratch.stop_server())
        self.assertTrue(gone(pid))
        self.assertIsNone(self.scratch.pid)

    def test_a_server_ignoring_sigterm_is_killed(self) -> None:
        (self.scratch.beads / "stubborn").write_text("", encoding="utf-8")
        (self.scratch.beads / "ignore-stop").write_text("", encoding="utf-8")
        self.scratch.start_server()
        pid = self.scratch.pid
        deadline = time.monotonic() + 15
        while not (self.scratch.beads / "stubborn-ready").exists():
            self.assertLess(time.monotonic(), deadline, "the stubborn server never became ready")
            time.sleep(0.05)
        with mock.patch.object(REHEARSAL, "SCRATCH_STOP_WAIT", 1.5):
            self.assertTrue(self.scratch.stop_server())
        self.assertTrue(gone(pid))

    def test_a_server_that_is_not_the_scratch_one_is_refused_and_left_alone(self) -> None:
        foreign = self.spawn("/some/other/project")
        (self.scratch.beads / "foreign-pid").write_text(f"{foreign.pid}\n", encoding="utf-8")
        with self.assertRaisesRegex(REHEARSAL.Refused, "could not be shown to serve"):
            self.scratch.start_server()
        self.assertIsNone(self.scratch.pid)
        self.assertTrue(self.scratch.stop_server())
        with self.assertRaises(subprocess.TimeoutExpired):
            foreign.wait(timeout=0.5)
        self.assertNotIn(
            "dolt stop", (self.scratch.beads / "bd.log").read_text(encoding="utf-8")
        )

    def test_the_live_port_is_refused_even_for_a_scratch_process(self) -> None:
        (self.scratch.beads / "next-port").write_text("3306\n", encoding="utf-8")
        with self.assertRaisesRegex(REHEARSAL.Refused, "live port 3306; it was stopped"):
            self.scratch.start_server()
        self.assertIsNone(self.scratch.pid)
        started = int((self.scratch.beads / "spawned").read_text(encoding="utf-8").split()[-1])
        self.assertTrue(gone(started))

    def test_a_server_left_by_a_failed_start_command_is_still_stopped(self) -> None:
        bd = self.root / "bd"
        bd.write_text(
            FAKE_BD.replace('    cat "$beads/next-port" > "$beads/dolt-server.port"',
                            '    cat "$beads/next-port" > "$beads/dolt-server.port"\n    exit 124'),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(REHEARSAL.Refused, "did not start"):
            self.scratch.start_server()
        self.assertIsNone(self.scratch.pid)
        started = int((self.scratch.beads / "spawned").read_text(encoding="utf-8").split()[-1])
        self.assertTrue(gone(started))

    def test_a_failing_ps_never_counts_as_the_server_being_gone(self) -> None:
        self.scratch.start_server()
        pid = self.scratch.pid
        (self.scratch.beads / "ignore-stop").write_text("", encoding="utf-8")
        with mock.patch.object(REHEARSAL, "SCRATCH_STOP_WAIT", 0.6), \
                mock.patch.object(self.scratch, "is_scratch_server", return_value=None):
            self.assertFalse(self.scratch.stop_server())
        self.assertEqual(self.scratch.pid, pid)
        self.assertFalse(gone(pid, timeout=0.3))
        self.assertTrue(self.scratch.stop_server())
        self.assertTrue(gone(pid))

        with mock.patch.object(self.scratch, "is_scratch_server", return_value=None):
            with self.assertRaisesRegex(REHEARSAL.Refused, "could not be shown to serve"):
                self.scratch.start_server()
        self.assertIsNone(self.scratch.pid)

    def test_a_remote_appearing_after_start_stops_the_server_and_refuses(self) -> None:
        (self.scratch.beads / "remote-count").write_text("1\n", encoding="utf-8")
        with self.assertRaisesRegex(REHEARSAL.Refused, "reports 1 Dolt remote"):
            self.scratch.start_server()
        self.assertIsNone(self.scratch.pid)
        started = int((self.scratch.beads / "spawned").read_text(encoding="utf-8").split()[-1])
        self.assertTrue(gone(started))

    def test_remotes_are_removed_and_a_surviving_remote_is_refused(self) -> None:
        database = self.scratch.beads / "dolt" / "dots"
        (database / ".dolt").mkdir(parents=True)
        (self.scratch.beads / "dolt" / ".doltcfg").mkdir()
        remotes = database / "remotes.txt"
        remotes.write_text("origin git+ssh://host/repo {}\nbackup file:///x {}\n", encoding="utf-8")
        dolt = self.root / "dolt"

        REHEARSAL.strip_remotes(dolt, self.scratch.beads, self.scratch.env())
        self.assertEqual(remotes.read_text(encoding="utf-8"), "")

        remotes.write_text("origin git+ssh://host/repo {}\n", encoding="utf-8")
        (database / "sticky").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(REHEARSAL.Refused, "still has a Dolt remote"):
            REHEARSAL.strip_remotes(dolt, self.scratch.beads, self.scratch.env())

        (database / ".dolt" / "sql-server.info").write_text("1:3306", encoding="utf-8")
        with self.assertRaisesRegex(REHEARSAL.Refused, "running server's state file"):
            REHEARSAL.strip_remotes(dolt, self.scratch.beads, self.scratch.env())


class MainTests(TempCase):
    def run_main(self, *argv: str, error: BaseException | None = None) -> tuple[int, str, str]:
        def rehearse(args: Any, report: Any) -> None:
            del args
            report.facts["run_dir"] = str(self.root)
            if error is not None:
                raise error
            report.record("a check", True)

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(REHEARSAL, "rehearse", rehearse), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = REHEARSAL.main(list(argv))
        return code, stdout.getvalue(), stderr.getvalue()

    def restore_signals(self) -> None:
        for number in (signal.SIGTERM, getattr(signal, "SIGHUP", signal.SIGTERM)):
            self.addCleanup(signal.signal, number, signal.getsignal(number))

    def test_arguments_must_name_the_proposed_versions(self) -> None:
        for argv in ((), ("--bd", "1.3.4"), ("--dolt", "2.7.3")):
            with self.subTest(argv=argv):
                code, _, stderr = self.run_main(*argv)
                self.assertEqual(code, 2)
                self.assertIn("pass --ref, or both --bd and --dolt", stderr)

    @POSIX_ONLY
    def test_malformed_versions_are_refused_before_anything_is_touched(self) -> None:
        self.restore_signals()
        for argv in (
            ("--bd", "../escape", "--dolt", "2.7.3"),
            ("--bd", "1.3.4", "--dolt", "v2.7.3"),
            ("--ref=--upload-pack=x",),
        ):
            with self.subTest(argv=argv):
                stdout, stderr = io.StringIO(), io.StringIO()
                with mock.patch.object(REHEARSAL, "find_project", side_effect=AssertionError), \
                        contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = REHEARSAL.main([*argv, "--state-dir", str(self.root / "state")])
                self.assertEqual(code, 2, stderr.getvalue())
                self.assertRegex(stderr.getvalue(), "invalid (bd|dolt) version|refusing git ref")
                self.assertFalse((self.root / "state").exists())

    @POSIX_ONLY
    def test_exit_codes_and_report_for_pass_refusal_and_crash(self) -> None:
        self.restore_signals()
        cases = (
            (None, 0, "PASS", "RESULT: PASS"),
            (REHEARSAL.Refused("no thanks"), 2, "FAIL", "ERROR: no thanks"),
            (ValueError("bad int"), 1, "FAIL", "unexpected failure: ValueError: bad int"),
            (KeyboardInterrupt(), 130, "FAIL", "ERROR: interrupted"),
            (SystemExit(143), 143, "FAIL", "ERROR: terminated (exit 143)"),
        )
        for error, expected, result, text in cases:
            with self.subTest(error=error):
                (self.root / "report.json").unlink(missing_ok=True)
                code, stdout, stderr = self.run_main("--ref", "HEAD", error=error)
                self.assertEqual(code, expected)
                self.assertIn(text, stdout + stderr)
                self.assertNotIn("Traceback", stderr)
                report = json.loads((self.root / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["result"], result)

    @POSIX_ONLY
    def test_a_refusal_after_a_failed_check_exits_one(self) -> None:
        self.restore_signals()

        def rehearse(args: Any, report: Any) -> None:
            del args
            report.record("live Dolt server restarted and answering", False, "down")
            raise REHEARSAL.Refused("stopping here")

        with mock.patch.object(REHEARSAL, "rehearse", rehearse), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(REHEARSAL.main(["--ref", "HEAD"]), 1)

    @POSIX_ONLY
    def test_termination_signals_unwind_through_cleanup_and_still_report(self) -> None:
        self.restore_signals()
        for number in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number.name):
                (self.root / "report.json").unlink(missing_ok=True)
                before = signal.getsignal(number)
                unwound: list[str] = []

                def rehearse(args: Any, report: Any, number: int = number) -> None:
                    del args
                    report.facts["run_dir"] = str(self.root)
                    try:
                        os.kill(os.getpid(), number)
                        time.sleep(5)
                    finally:
                        unwound.append("finally ran")

                stderr = io.StringIO()
                with mock.patch.object(REHEARSAL, "rehearse", rehearse), \
                        contextlib.redirect_stdout(io.StringIO()), \
                        contextlib.redirect_stderr(stderr):
                    code = REHEARSAL.main(["--ref", "HEAD"])
                self.assertEqual(code, 128 + number)
                self.assertEqual(unwound, ["finally ran"])
                self.assertIn(f"terminated (exit {128 + number})", stderr.getvalue())
                report = json.loads((self.root / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["result"], "FAIL")
                self.assertIs(signal.getsignal(number), before)


if __name__ == "__main__":
    unittest.main()
