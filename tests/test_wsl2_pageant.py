from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.support.fixtures import isolated_environment, write_executable
from tests.support.chezmoi_render import render_template


@unittest.skipIf(os.name == "nt" or not shutil.which("chezmoi"), "POSIX and chezmoi required")
class PageantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = types.ModuleType("pageant_fixture")
        source = render_template("bin/executable_wsl2-pageant.py.tmpl", "wsl2")
        exec(compile(source, "wsl2-pageant.py", "exec"), cls.module.__dict__)

    def setUp(self) -> None:
        context = isolated_environment(prefix="pageant-test-")
        self.iso = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        sockets = tempfile.TemporaryDirectory(prefix="pg-", dir=Path("/tmp").resolve())
        self.addCleanup(sockets.cleanup)
        self.socket_path = Path(sockets.name) / "agent.sock"
        self.env = {**self.iso.env, "HOME": str(self.iso.home.resolve()),
                    "SSH_AUTH_SOCK": str(self.socket_path),
                    "WSL2_PAGEANT_SSH_AUTH_SOCK": str(self.socket_path)}
        self.executable = write_executable(self.iso.fake_bin / "npiperelay.exe", "#!/bin/sh\nexit 0\n")
        write_executable(self.iso.fake_bin / "socat", "#!/bin/sh\nexit 0\n")
        self.add = self.iso.fake_bin / "ssh-add"
        write_executable(self.add, "#!/bin/sh\nexit 2\n")
        write_executable(self.iso.home / "bin/wsl2-pageant.py", "#!/bin/sh\nexit 0\n")
        self.relay = self.module.Relay(self.socket_path, self.executable, self.env)
        self.relay.boot = "fixture-boot"

    def bind(self) -> socket.socket:
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        listener.bind(str(self.socket_path))
        return listener

    def record(self, pid: int = 12345, start: str = "10") -> dict:
        return {"pid": pid, "start": start, "socket": str(self.socket_path), "argv": self.relay.command(), "boot": self.relay.boot}

    def test_healthy_and_empty_agents_do_not_restart(self) -> None:
        self.bind()
        for listing, code in (("ssh-ed25519 AAAA fixture", 0), ("The agent has no identities.", 1)):
            with self.subTest(code=code):
                self.agent(listing=listing, list_code=code)
                self.assertTrue(self.relay.ensure(False))
                self.assertFalse(self.relay.state.exists())
                self.assertFalse(self.relay.repaired)

    def agent(self, *, listing: str = "ssh-rsa AAAA first\nssh-ed25519 BBBB second", list_code: int = 0,
              list_delay: float = 0, sign_code: int = 0, sign_delay: float = 0) -> Path:
        log = self.iso.root / "ssh-add-calls"
        write_executable(self.add, f"""#!{sys.executable}
import os, sys, time
data = sys.stdin.read() if sys.argv[1] == "-T" else ""
with open({str(log)!r}, "a") as handle:
    handle.write(" ".join(sys.argv[1:]) + "|" + data.strip() + "\\n")
assert os.environ["LC_ALL"] == "C"
if sys.argv[1] == "-L":
    time.sleep({list_delay})
    print({listing!r})
    sys.exit({list_code})
time.sleep({sign_delay})
if {sign_code}:
    print("communication with agent failed", file=sys.stderr)
sys.exit({sign_code})
""")
        return log

    def test_health_signs_with_the_first_listed_key(self) -> None:
        self.bind()
        log = self.agent()
        self.assertTrue(self.relay.healthy())
        self.assertIsNone(self.relay.reason)
        self.assertEqual(log.read_text().splitlines(), ["-L|", "-T /dev/stdin|ssh-rsa AAAA first"])

    def test_agent_that_lists_but_cannot_sign_is_unhealthy(self) -> None:
        self.bind()
        for options in ({"sign_code": 1}, {"sign_delay": 30}):
            with self.subTest(**options):
                self.agent(**options)
                before = time.monotonic()
                self.assertFalse(self.relay.healthy())
                self.assertLess(time.monotonic() - before, 3)
                self.assertEqual(self.relay.reason, "cannot-sign")
        self.agent(sign_code=1)
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(self.module, "eligible", return_value=True), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.module.main(["--check", "--json"]), 1)
        result = json.loads(output.getvalue())
        self.assertEqual((result["healthy"], result["reason"], result["detail"]),
                         (False, "cannot-sign", "agent lists keys but could not sign"))
        self.assertNotIn("AAAA", output.getvalue())

    def test_listing_and_signing_share_one_health_limit(self) -> None:
        self.bind()
        self.agent(list_delay=1.2, sign_delay=1.2)
        before = time.monotonic()
        self.assertFalse(self.relay.healthy())
        self.assertLess(time.monotonic() - before, 2.4)
        self.assertEqual(self.relay.reason, "cannot-sign")

    def restart(self) -> tuple[bool, dict]:
        process = mock.Mock(pid=12345)
        process.poll.return_value = None
        real_spawn, starts = subprocess.Popen, []

        def spawn(command, **kwargs):
            if command[0] == self.relay.socat:
                starts.append(kwargs)
                self.bind()
                return process
            return real_spawn(command, **kwargs)

        with mock.patch.object(self.relay, "listener", return_value=None), \
             mock.patch.object(self.relay, "identity", return_value=self.record()), \
             mock.patch.object(self.relay, "stop") as stop, \
             mock.patch.object(self.module.subprocess, "Popen", side_effect=spawn):
            healthy = self.relay.ensure(False)
            stop.assert_not_called()
        self.assertEqual(len(starts), 1)
        self.assertTrue(self.relay.record_path.exists())
        return healthy, starts[0]

    def test_refused_signature_restarts_once_and_keeps_the_new_relay(self) -> None:
        self.bind()
        self.agent(sign_code=1)
        before = time.monotonic()
        healthy, options = self.restart()
        self.assertFalse(healthy)
        self.assertLess(time.monotonic() - before, 4)
        self.assertEqual(self.relay.reason, "cannot-sign")
        self.assertFalse(self.relay.repaired)
        self.assertEqual(options["cwd"], "/")

    def test_slow_first_signature_after_restart_is_polled_again(self) -> None:
        self.bind()
        with mock.patch.object(self.relay, "ssh_add", side_effect=[
                (2, b"", b""), (2, b"", b""), (0, b"key", b""), None, (0, b"key", b""), (0, b"", b"")]):
            healthy, _ = self.restart()
        self.assertTrue(healthy)
        self.assertTrue(self.relay.repaired)
        self.assertIsNone(self.relay.reason)

    def test_signature_that_never_arrives_keeps_the_new_relay(self) -> None:
        self.bind()
        self.relay.deadline = time.monotonic() + 6.5
        with mock.patch.object(self.relay, "ssh_add", side_effect=lambda command, *_: (
                (0, b"key", b"") if command[1] == "-L" else None)):
            healthy, _ = self.restart()
        self.assertFalse(healthy)
        self.assertEqual(self.relay.reason, "cannot-sign")

    def test_missing_managed_helper_is_refused_before_changes(self) -> None:
        self.bind()
        self.relay.helper.unlink()
        with self.assertRaisesRegex(self.module.Refused, "managed relay helper is missing"):
            self.relay.ensure(False)
        self.assertTrue(self.socket_path.exists())
        self.assertFalse(self.relay.state.exists())

    def test_exit_one_communication_errors_are_not_healthy_empty_agents(self) -> None:
        self.bind()
        cases = (
            ("", "error fetching identities: communication with agent failed"),
            ("", ""),
            ("The agent has no identities.", "error fetching identities: invalid format"),
            ("unexpected output", ""),
            ("The agent has no identities.\nextra output", ""),
        )
        for output, error in cases:
            with self.subTest(output=output, error=error):
                write_executable(self.add, f"#!{sys.executable}\nimport sys\nprint({output!r})\nprint({error!r}, file=sys.stderr)\nsys.exit(1)\n")
                self.assertFalse(self.relay.healthy())
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(self.module, "eligible", return_value=True), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(self.module.main(["--check", "--json"]), 1)
        self.assertFalse(json.loads(output.getvalue())["healthy"])

    def test_communication_failure_reaches_one_supervised_restart(self) -> None:
        self.bind()
        calls = self.iso.root / "health-count"
        write_executable(self.add, f"#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\ncount = Path({str(calls)!r})\nn = int(count.read_text()) + 1 if count.exists() else 1\ncount.write_text(str(n))\nassert os.environ['LC_ALL'] == 'C'\nif n < 3:\n    print('error fetching identities: communication with agent failed', file=sys.stderr)\nelse:\n    print('The agent has no identities.')\nsys.exit(1)\n")
        process = mock.Mock(pid=12345)
        process.poll.return_value = None
        real_spawn = subprocess.Popen

        def spawn(command, **kwargs):
            if command[0] == self.relay.socat:
                self.bind()
                return process
            return real_spawn(command, **kwargs)

        with mock.patch.object(self.relay, "listener", return_value=None), \
             mock.patch.object(self.relay, "identity", return_value=self.record()), \
             mock.patch.object(self.module.subprocess, "Popen", side_effect=spawn) as start:
            self.assertTrue(self.relay.ensure(False))
            self.assertTrue(self.relay.repaired)
            self.assertEqual(sum(call.args[0][0] == self.relay.socat for call in start.call_args_list), 1)
        self.assertEqual(calls.read_text(), "3")

    def test_dead_absent_and_hung_health_are_bounded(self) -> None:
        self.assertFalse(self.relay.healthy())
        self.bind()
        self.assertFalse(self.relay.healthy())
        write_executable(self.add, "#!/bin/sh\nsleep 30\n")
        before = time.monotonic()
        self.assertFalse(self.relay.healthy())
        self.assertLess(time.monotonic() - before, 3)

    def test_missing_ssh_add_is_not_health(self) -> None:
        with mock.patch.object(self.module.shutil, "which", return_value=None):
            with self.assertRaisesRegex(self.module.Refused, "ssh-add is missing"):
                self.relay.healthy()

    def test_missing_dependencies_do_not_create_state_or_unlink(self) -> None:
        self.bind()
        self.relay.socat = None
        with self.assertRaisesRegex(self.module.Refused, "missing"):
            self.relay.ensure(False)
        self.assertTrue(self.socket_path.exists())
        self.assertFalse(self.relay.state.exists())

    def test_symlinks_and_public_socket_parent_are_refused(self) -> None:
        target = self.iso.root / "target"
        target.write_text("owned\n")
        self.socket_path.symlink_to(target)
        with self.assertRaisesRegex(self.module.Refused, "unsafe socket"):
            self.relay.healthy()
        self.socket_path.unlink()
        self.bind()
        self.socket_path.parent.chmod(0o777)
        self.addCleanup(self.socket_path.parent.chmod, 0o700)
        with self.assertRaisesRegex(self.module.Refused, "unsafe socket directory"):
            self.relay.healthy()

    def test_symlinked_state_is_refused(self) -> None:
        self.relay.state.parent.mkdir(parents=True)
        self.relay.state.symlink_to(self.iso.root, target_is_directory=True)
        with self.assertRaisesRegex(self.module.Refused, "symlinked directory"):
            self.relay.ensure(False)

    def test_owned_legacy_socket_directory_is_hardened_without_restart(self) -> None:
        self.bind()
        write_executable(self.add, "#!/bin/sh\nprintf '%s\\n' 'The agent has no identities.'\nexit 1\n")
        for mode in (0o775, 0o777):
            with self.subTest(mode=oct(mode)):
                self.socket_path.parent.chmod(mode)
                self.assertTrue(self.relay.ensure(False))
                self.assertEqual(self.socket_path.parent.stat().st_mode & 0o777, 0o700)
                self.assertFalse(self.relay.repaired)
                self.assertFalse(self.relay.record_path.exists())

    def test_directory_adoption_refuses_foreign_owners_and_symlinks(self) -> None:
        self.socket_path.parent.chmod(0o775)
        self.addCleanup(self.socket_path.parent.chmod, 0o700)
        with mock.patch.object(self.module.os, "getuid", return_value=os.getuid() + 1), \
             mock.patch.object(self.module.os, "fchmod") as chmod:
            with self.assertRaisesRegex(self.module.Refused, "uid.*mode"):
                self.module.secure_directory(self.socket_path.parent, repair_permissions=True)
            chmod.assert_not_called()
        link = self.iso.root / "socket-directory"
        link.symlink_to(self.socket_path.parent, target_is_directory=True)
        with self.assertRaisesRegex(self.module.Refused, "symlinked directory"):
            self.module.secure_directory(link, repair_permissions=True)
        self.assertEqual(self.socket_path.parent.stat().st_mode & 0o777, 0o775)

    def test_directory_identity_change_during_hardening_is_refused(self) -> None:
        self.socket_path.parent.chmod(0o775)
        original_lstat = self.module.Path.lstat
        real_chmod = self.module.os.fchmod
        secured = False

        def chmod(descriptor: int, mode: int) -> None:
            nonlocal secured
            real_chmod(descriptor, mode)
            secured = True

        def lstat(directory: Path):
            info = original_lstat(directory)
            if directory == self.socket_path.parent and secured:
                return types.SimpleNamespace(st_ino=info.st_ino + 1, st_dev=info.st_dev)
            return info

        with mock.patch.object(self.module.os, "fchmod", side_effect=chmod), \
             mock.patch.object(self.module.Path, "lstat", autospec=True, side_effect=lstat):
            with self.assertRaisesRegex(self.module.Refused, "directory changed"):
                self.module.secure_directory(self.socket_path.parent, repair_permissions=True)

    def test_hardening_does_not_trust_a_foreign_socket_in_legacy_directory(self) -> None:
        self.bind()
        self.socket_path.parent.chmod(0o777)
        original_lstat = self.module.Path.lstat

        def lstat(file_path: Path):
            info = original_lstat(file_path)
            if file_path == self.socket_path:
                return types.SimpleNamespace(st_mode=info.st_mode, st_uid=os.getuid() + 1)
            return info

        with mock.patch.object(self.module.Path, "lstat", autospec=True, side_effect=lstat), \
             mock.patch.object(self.module.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(self.module.Refused, "unsafe socket ownership"):
                self.relay.ensure(False)
            spawn.assert_not_called()
        self.assertTrue(self.socket_path.exists())
        self.assertEqual(self.socket_path.parent.stat().st_mode & 0o777, 0o700)

    @unittest.skipUnless(sys.platform == "linux", "Linux socket diagnostics required")
    def test_listener_uses_current_socket_inode_not_duplicate_pathnames(self) -> None:
        previous = self.bind()
        previous.listen()
        self.socket_path.unlink()
        current = self.bind()
        current.listen()
        record = self.record(pid=os.getpid())
        with mock.patch.object(self.relay, "identity", return_value=record) as identity:
            self.assertEqual(self.relay.listener(), record)
            identity.assert_called_once_with(os.getpid())

    @unittest.skipUnless(sys.platform == "linux", "Linux socket diagnostics required")
    def test_unlinked_listener_is_not_the_selected_socket(self) -> None:
        previous = self.bind()
        previous.listen()
        self.socket_path.unlink()
        with mock.patch.object(self.relay, "identity") as identity:
            self.assertIsNone(self.relay.listener())
            identity.assert_not_called()

    def test_unmatched_live_socket_is_refused_instead_of_unlinked(self) -> None:
        listener = self.bind()
        listener.listen()
        with mock.patch.object(self.module, "unix_listener_inodes", return_value=set()), \
             mock.patch.object(self.relay, "identity") as identity:
            with self.assertRaisesRegex(self.module.Refused, "unidentified live listener"):
                self.relay.listener()
            identity.assert_not_called()
        self.assertTrue(self.socket_path.exists())

    def test_bound_non_listening_socket_is_identified_as_stale(self) -> None:
        self.bind()
        with mock.patch.object(self.module, "unix_listener_inodes", return_value=set()), \
             mock.patch.object(self.relay, "identity") as identity:
            self.assertIsNone(self.relay.listener())
            identity.assert_not_called()
        self.assertTrue(self.socket_path.exists())

    def diag_message(self, kind: int, payload: bytes = b"", flags: int = 0) -> bytes:
        return struct.pack("=IHHII", 16 + len(payload), kind, flags, 1, 0) + payload

    def diag_listener(self, inode: int, filesystem_inode: int, device: int) -> bytes:
        payload = struct.pack("=BBBBIII", socket.AF_UNIX, socket.SOCK_STREAM, 10, 0, inode, 0, 0)
        payload += struct.pack("=HHII", 12, 1, filesystem_inode, device)
        return self.diag_message(20, payload)

    def diagnose(self, responses: list[tuple], deadline: float | None = None) -> set[int]:
        info = types.SimpleNamespace(st_ino=123, st_dev=os.makedev(1, 2))
        transport = mock.MagicMock()
        transport.__enter__.return_value = transport
        transport.recvmsg.side_effect = responses
        with mock.patch.object(self.module.socket, "AF_NETLINK", 16, create=True), \
             mock.patch.object(self.module.socket, "socket", return_value=transport):
            return self.module.unix_listener_inodes(info, deadline or self.relay.deadline)

    def test_diagnostics_distinguish_same_inode_on_other_distro_devices(self) -> None:
        info = types.SimpleNamespace(st_ino=123, st_dev=os.makedev(1, 2))
        kernel_device = (os.major(info.st_dev) << 20) | os.minor(info.st_dev)
        data = (self.diag_listener(111, info.st_ino, kernel_device + 1)
                + self.diag_listener(222, info.st_ino, kernel_device)
                + self.diag_message(3, struct.pack("=i", 0)))
        self.assertEqual(self.diagnose([(data, [], 0, (0, 0))]), {222})

    def test_incomplete_untrusted_or_failed_diagnostics_are_refused(self) -> None:
        cases = [
            (self.diag_message(3, flags=0x10), 0, (0, 0), self.module.Refused),
            (self.diag_message(2, struct.pack("=i", -1)), 0, (0, 0), OSError),
            (self.diag_message(2), 0, (0, 0), self.module.Refused),
            (self.diag_message(3), socket.MSG_TRUNC, (0, 0), self.module.Refused),
            (self.diag_message(3), 0, (1, 0), self.module.Refused),
            (b"short", 0, (0, 0), self.module.Refused),
            (self.diag_message(20, b"short"), 0, (0, 0), self.module.Refused),
        ]
        for data, flags, sender, exception in cases:
            with self.subTest(data=data, flags=flags, sender=sender):
                with self.assertRaises(exception):
                    self.diagnose([(data, [], flags, sender)])
        with self.assertRaisesRegex(self.module.Refused, "budget"):
            self.diagnose([], time.monotonic() - 1)

    def test_diagnostic_timeout_is_a_clean_main_failure_without_restart(self) -> None:
        self.bind()
        output = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), \
             mock.patch.object(self.module, "eligible", return_value=True), \
             mock.patch.object(self.module, "RELAY", str(self.executable)), \
             mock.patch.object(self.module, "Relay", return_value=self.relay), \
             mock.patch.object(self.module, "unix_listener_inodes", side_effect=TimeoutError("diagnostic timeout")), \
             mock.patch.object(self.module.subprocess, "Popen") as spawn, contextlib.redirect_stdout(output):
            self.assertEqual(self.module.main(["--reset", "--json"]), 1)
            spawn.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["detail"], "diagnostic timeout")
        self.assertEqual(json.loads(output.getvalue())["socket"], str(self.socket_path))

    def test_unrepresentable_diagnostic_identity_is_refused(self) -> None:
        for inode, major, minor in ((1 << 32, 0, 0), (1, 0x1000, 1), (1, 1, 0x100000)):
            info = types.SimpleNamespace(st_ino=inode, st_dev=0)
            with self.subTest(inode=inode, major=major, minor=minor), \
                 mock.patch.object(self.module.os, "major", return_value=major), \
                 mock.patch.object(self.module.os, "minor", return_value=minor), \
                 self.assertRaisesRegex(self.module.Refused, "identity range"):
                self.module.unix_listener_inodes(info, self.relay.deadline)

    def fake_proc(self, pid: int, *, accessible: bool) -> mock.MagicMock:
        proc = mock.MagicMock()
        proc.name = str(pid)
        proc.stat.return_value = types.SimpleNamespace(st_uid=os.getuid())
        if accessible:
            proc.__truediv__.return_value.iterdir.return_value = ["owned-fd"]
        else:
            proc.__truediv__.return_value.iterdir.side_effect = PermissionError("unrelated protected process")
        return proc

    def test_unrelated_inaccessible_process_does_not_block_verified_listener(self) -> None:
        self.bind()
        record = self.record()
        processes = [self.fake_proc(1, accessible=False), self.fake_proc(record["pid"], accessible=True)]
        with mock.patch.object(self.module, "unix_listener_inodes", return_value={333}), \
             mock.patch.object(self.module.Path, "iterdir", return_value=processes), \
             mock.patch.object(self.module.os, "readlink", return_value="socket:[333]"), \
             mock.patch.object(self.relay, "identity", return_value=record) as identity:
            self.assertEqual(self.relay.listener(), record)
            identity.assert_called_once_with(record["pid"])

    def test_unknown_or_multiple_visible_socket_owners_remain_refused(self) -> None:
        self.bind()
        for processes in ([self.fake_proc(1, accessible=False)],
                          [self.fake_proc(2, accessible=True), self.fake_proc(3, accessible=True)]):
            with self.subTest(owners=len(processes)), \
                 mock.patch.object(self.module, "unix_listener_inodes", return_value={333}), \
                 mock.patch.object(self.module.Path, "iterdir", return_value=processes), \
                 mock.patch.object(self.module.os, "readlink", return_value="socket:[333]"), \
                 mock.patch.object(self.relay, "identity") as identity:
                with self.assertRaisesRegex(self.module.Refused, "unique socket listener"):
                    self.relay.listener()
                identity.assert_not_called()

    def test_foreign_socket_is_refused(self) -> None:
        self.bind()
        with mock.patch.object(self.module.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(self.module.Refused, "unsafe socket"):
                self.relay.healthy()

    def test_obsolete_record_does_not_validate_or_signal_reused_process(self) -> None:
        self.module.secure_directory(self.relay.state)
        record = self.record()
        self.relay.write_record(record)
        for current in (None, (os.getuid(), "11"), (os.getuid() + 1, "11")):
            with self.subTest(current=current), \
                 mock.patch.object(self.relay, "process_lifetime", return_value=current, create=True), \
                 mock.patch.object(self.relay, "identity", side_effect=self.module.Refused("unrelated executable/arguments")) as identity, \
                 mock.patch.object(self.relay, "stop") as stop:
                self.assertIsNone(self.relay.recorded())
                identity.assert_not_called()
                stop.assert_not_called()

    def test_current_record_still_requires_exact_identity(self) -> None:
        self.module.secure_directory(self.relay.state)
        self.relay.write_record(self.record())
        with mock.patch.object(self.relay, "process_lifetime", return_value=(os.getuid(), "10"), create=True), \
             mock.patch.object(self.relay, "identity", side_effect=self.module.Refused("pipe mismatch")):
            with self.assertRaisesRegex(self.module.Refused, "saved record:.*pipe mismatch"):
                self.relay.recorded()

    def test_malformed_unsafe_and_unknown_boot_records_are_refused(self) -> None:
        self.module.secure_directory(self.relay.state)
        record = self.record()
        for invalid in ([], None, {**record, "pid": True}, {**record, "pid": -1},
                        {**record, "start": ""}, {**record, "boot": ""},
                        {**record, "argv": "not an argv list"}):
            with self.subTest(invalid=invalid):
                self.relay.write_record(invalid)
                with self.assertRaisesRegex(self.module.Refused, "invalid relay PID record"):
                    self.relay.recorded()
        self.relay.write_record(record)
        with mock.patch.object(self.relay, "boot", ""):
            with self.assertRaisesRegex(self.module.Refused, "boot identity unavailable"):
                self.relay.recorded()
        self.relay.record_path.chmod(0o644)
        with self.assertRaisesRegex(self.module.Refused, "unsafe relay PID"):
            self.relay.recorded()

    def test_unreadable_lifetime_does_not_discard_record(self) -> None:
        self.module.secure_directory(self.relay.state)
        self.relay.write_record(self.record())
        with mock.patch.object(self.relay, "process_lifetime", side_effect=self.module.Refused("process lifetime unavailable"), create=True):
            with self.assertRaisesRegex(self.module.Refused, "saved record:.*lifetime unavailable"):
                self.relay.recorded()
        self.assertTrue(self.relay.record_path.exists())

    def test_changed_pid_before_signal_is_refused(self) -> None:
        with mock.patch.object(self.module.os, "pidfd_open", return_value=99, create=True), \
             mock.patch.object(self.module.os, "close"), \
             mock.patch.object(self.module.signal, "pidfd_send_signal", create=True) as send, \
             mock.patch.object(self.relay, "identity", return_value=self.record(start="11")):
            with self.assertRaisesRegex(self.module.Refused, "ownership changed"):
                self.relay.stop(self.record())
            send.assert_not_called()

    def proc_identity(self, argv: list[str]) -> dict | None:
        proc_root = self.iso.root / "proc"
        proc = proc_root / "12345"
        proc.mkdir(parents=True, exist_ok=True)
        (proc / "stat").write_text("12345 (socat) " + " ".join(["S", *["0"] * 18, "10"]))
        (proc / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")
        if not (proc / "exe").exists():
            (proc / "exe").symlink_to(self.relay.socat)
        with mock.patch.object(self.module, "Path", side_effect=lambda value: proc_root if value == "/proc" else Path(value)):
            return self.relay.identity(12345)

    def legacy_command(self, executable: str | None = None, options: str = "unlink-close,fork,mode=600") -> list[str]:
        return ["socat", f"EXEC:{executable or self.executable} -ei -s {self.module.PIPE}",
                f"UNIX-LISTEN:{self.socket_path},{options}"]

    def test_relay_listens_first_so_each_client_gets_its_own_connection(self) -> None:
        _, listen, execute = self.relay.command()
        self.assertEqual(listen, f"UNIX-LISTEN:{self.socket_path},unlink-close,fork,mode=600")
        self.assertEqual(execute, f"EXEC:{self.iso.home.resolve()}/bin/wsl2-pageant.py --bridge")

    def test_legacy_exec_quoting_and_private_socket_mode_are_adoptable(self) -> None:
        for executable in (str(self.executable), f'"{self.executable}"', f"'{self.executable}'"):
            for options in ("unlink-close,fork", "unlink-close,fork,mode=600"):
                with self.subTest(executable=executable, options=options):
                    argv = self.legacy_command(executable, options)
                    self.assertEqual(self.proc_identity(argv), {**self.record(), "argv": argv})
        self.relay.helper = self.iso.root / "Linux User" / "wsl2-pageant.py"
        self.assertIsNotNone(self.proc_identity(self.relay.command()))

    def test_adoption_does_not_allow_extra_execution_or_listen_options(self) -> None:
        legacy, command = self.legacy_command(), self.relay.command()
        unsafe = [
            [legacy[0], legacy[1] + " extra", legacy[2]],
            [legacy[0], legacy[1].replace(" -ei", " -evil"), legacy[2]],
            [legacy[0], legacy[1].replace(self.module.PIPE, "//./pipe/another"), legacy[2]],
            [legacy[0], "EXEC:/other/npiperelay.exe -ei -s " + self.module.PIPE, legacy[2]],
            [legacy[0], legacy[1], legacy[2] + ",user=nobody"],
            [legacy[0], legacy[1], legacy[2].replace("mode=600", "mode=666")],
            [legacy[0], legacy[1], legacy[2].replace(str(self.socket_path), "/other/socket")],
            [command[0], command[1], command[2] + " extra"],
            [command[0], command[1], command[2].replace("--bridge", "--reset")],
            [command[0], command[1], "EXEC:/other/wsl2-pageant.py --bridge"],
            [command[0], command[1], legacy[1]],
            [command[0], command[1].removesuffix(",mode=600"), command[2]],
            [command[0], command[1].replace(str(self.socket_path), "/other/socket"), command[2]],
            [command[0], command[1], "TCP:localhost:1"],
        ]
        for argv in unsafe:
            with self.subTest(argv=argv), self.assertRaisesRegex(self.module.Refused, "different socket/relay"):
                self.proc_identity(argv)

    def test_identity_snapshot_requires_stable_start_time(self) -> None:
        with mock.patch.object(self.relay, "process_lifetime", side_effect=[(os.getuid(), "10"), (os.getuid(), "11")], create=True):
            with self.assertRaisesRegex(self.module.Refused, "lifetime changed"):
                self.proc_identity(self.relay.command())

    def test_identity_snapshot_allows_process_exit_during_inspection(self) -> None:
        with mock.patch.object(self.relay, "process_lifetime", side_effect=[(os.getuid(), "10"), None]):
            self.assertIsNone(self.proc_identity(self.relay.command()))

    def test_shutdown_accepts_exit_during_identity_poll_without_escalation(self) -> None:
        record = self.proc_identity(self.relay.command())
        proc_root = self.iso.root / "proc"
        lifetime = (os.getuid(), "10")
        with mock.patch.object(self.module, "Path", side_effect=lambda value: proc_root if value == "/proc" else Path(value)), \
             mock.patch.object(self.relay, "process_lifetime", side_effect=[lifetime, lifetime, lifetime, None]), \
             mock.patch.object(self.module.signal, "pidfd_send_signal", create=True) as send:
            self.relay.stop_verified(record, 99)
        send.assert_called_once_with(99, self.module.signal.SIGTERM)

    def test_lifetime_handles_zombies_and_refuses_unreadable_stat(self) -> None:
        self.proc_identity(self.relay.command())
        proc_root = self.iso.root / "proc"
        (proc_root / "12345/stat").write_text("12345 (socat) Z " + "0 " * 18 + "10")
        with mock.patch.object(self.module, "Path", side_effect=lambda value: proc_root if value == "/proc" else Path(value)):
            self.assertIsNone(self.relay.process_lifetime(12345))
            self.assertIsNone(self.relay.process_lifetime(99999))
            with mock.patch.object(Path, "read_text", side_effect=PermissionError):
                with self.assertRaisesRegex(self.module.Refused, "lifetime unavailable"):
                    self.relay.process_lifetime(12345)

    def test_mismatch_diagnostics_have_stage_and_category_without_argv(self) -> None:
        command = self.legacy_command()
        command[1] = command[1].replace(self.module.PIPE, "//./pipe/private-other")
        with self.assertRaisesRegex(self.module.Refused, "pipe mismatch") as failure:
            self.proc_identity(command)
        self.assertNotIn("private-other", str(failure.exception))
        with mock.patch.object(self.module.os, "pidfd_open", return_value=99, create=True), \
             mock.patch.object(self.module.signal, "pidfd_send_signal", create=True) as send, \
             mock.patch.object(self.module.os, "close"), \
             mock.patch.object(self.relay, "identity", side_effect=self.module.Refused("pipe mismatch")):
            with self.assertRaisesRegex(self.module.Refused, "shutdown recheck:.*pipe mismatch"):
                self.relay.stop(self.record())
            send.assert_not_called()

    def test_prior_boot_record_does_not_trust_or_inspect_reused_pid(self) -> None:
        self.module.secure_directory(self.relay.state)
        self.relay.write_record({**self.record(), "boot": "prior-boot"})
        with mock.patch.object(self.relay, "identity", side_effect=self.module.Refused("foreign PID")) as identity:
            self.assertIsNone(self.relay.recorded())
            identity.assert_not_called()

    def run_mocked_restart(self, *, legacy: bool = False, fail: bool = False) -> None:
        process = mock.Mock(pid=12345)
        process.poll.return_value = None
        process.wait.return_value = 0
        record = self.record()
        health = [False, False, False, True] if not fail else [False, False, False]
        with mock.patch.object(self.relay, "healthy", side_effect=health), \
             mock.patch.object(self.relay, "listener", side_effect=[record if legacy else None, None]), \
             mock.patch.object(self.relay, "identity", return_value=record), \
             mock.patch.object(self.relay, "stop") as stop, \
             mock.patch.object(self.module.subprocess, "Popen", return_value=process) as spawn, \
             mock.patch.object(self.module.time, "sleep"):
            if fail:
                process.poll.return_value = 1
                with self.assertRaisesRegex(self.module.Refused, "socat exited"):
                    self.relay.ensure(False)
            else:
                self.assertTrue(self.relay.ensure(False))
                self.assertTrue(self.relay.repaired)
                self.assertEqual(json.loads(self.relay.record_path.read_text()), record)
            self.assertEqual(spawn.call_count, 1)
            if legacy:
                stop.assert_called_once_with(record)

    def test_one_restart_and_private_record(self) -> None:
        self.run_mocked_restart()
        self.assertEqual(self.relay.record_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.relay.state.stat().st_mode & 0o777, 0o700)

    def test_verified_legacy_listener_is_adopted(self) -> None:
        self.run_mocked_restart(legacy=True)

    def test_failed_restart_is_not_repeated(self) -> None:
        self.run_mocked_restart(fail=True)

    def test_stale_metadata_requires_independent_listener_proof(self) -> None:
        self.module.secure_directory(self.relay.state)
        self.relay.write_record(self.record(pid=45678))
        with mock.patch.object(self.relay, "process_lifetime", return_value=(os.getuid(), "11"), create=True):
            self.run_mocked_restart(legacy=True)

    def test_stale_metadata_does_not_bypass_unknown_listener_or_delete_record(self) -> None:
        self.bind()
        self.module.secure_directory(self.relay.state)
        self.relay.write_record(self.record(pid=45678))
        for reason in ("ambiguous ownership", "foreign listener", "unidentified live listener"):
            with self.subTest(reason=reason), \
                 mock.patch.object(self.relay, "process_lifetime", return_value=(os.getuid(), "11"), create=True), \
                 mock.patch.object(self.relay, "healthy", return_value=False), \
                 mock.patch.object(self.relay, "listener", side_effect=self.module.Refused(reason)), \
                 mock.patch.object(self.relay, "stop") as stop, \
                 mock.patch.object(self.module.subprocess, "Popen") as spawn:
                with self.assertRaisesRegex(self.module.Refused, reason):
                    self.relay.ensure(True)
                stop.assert_not_called()
                spawn.assert_not_called()
                self.assertTrue(self.socket_path.exists())
                self.assertTrue(self.relay.record_path.exists())

    def test_ambiguous_listener_does_not_spawn_or_unlink(self) -> None:
        self.bind()
        with mock.patch.object(self.relay, "listener", side_effect=self.module.Refused("ambiguous ownership")), \
             mock.patch.object(self.module.subprocess, "Popen") as spawn, \
             mock.patch.object(self.relay, "healthy", return_value=False):
            with self.assertRaisesRegex(self.module.Refused, "ambiguous"):
                self.relay.ensure(False)
            spawn.assert_not_called()
            self.assertTrue(self.socket_path.exists())

    def test_health_rechecked_after_lock_does_not_restart(self) -> None:
        with mock.patch.object(self.relay, "healthy", side_effect=[False, True]), \
             mock.patch.object(self.module.subprocess, "Popen") as spawn:
            self.assertTrue(self.relay.ensure(False))
            spawn.assert_not_called()

    def test_lock_wait_obeys_total_deadline(self) -> None:
        self.relay.deadline = time.monotonic() + 0.1
        with mock.patch.object(self.relay, "healthy", return_value=False), \
             mock.patch.object(self.module.fcntl, "flock", side_effect=BlockingIOError):
            before = time.monotonic()
            with self.assertRaisesRegex(self.module.Refused, "budget"):
                self.relay.ensure(False)
            self.assertLess(time.monotonic() - before, 0.5)

    def test_other_platform_container_and_other_socket_do_not_repair(self) -> None:
        with mock.patch.object(self.module.os, "uname", return_value=types.SimpleNamespace(release="generic")):
            self.assertFalse(self.module.eligible(self.env))
        with mock.patch.object(self.module.os, "uname", return_value=types.SimpleNamespace(release="microsoft-WSL2")), \
             mock.patch.object(self.module.Path, "exists", return_value=False):
            self.assertFalse(self.module.eligible({**self.env, "DEVCONTAINER": "1"}))
            self.assertTrue(self.module.eligible(self.env))
        output = io.StringIO()
        with mock.patch.dict(os.environ, {**self.env, "SSH_AUTH_SOCK": "/other/agent"}, clear=True), \
             mock.patch.object(self.module, "eligible", return_value=True), \
             mock.patch.object(self.module.Relay, "ensure") as ensure, contextlib.redirect_stdout(output):
            self.assertEqual(self.module.main(["--ensure", "--json"]), 0)
            ensure.assert_not_called()
            self.assertTrue(json.loads(output.getvalue())["skipped"])


    FAKE_PIPE = """#!{python}
import os, pathlib, sys, time
root = pathlib.Path({root!r})
starts = root / "starts"
with starts.open("a") as handle:
    handle.write("start\\n")
if len(starts.read_text().splitlines()) <= {busy}:
    sys.stdin.buffer.read(1)
    sys.exit(1)
served = 0
while True:
    header = sys.stdin.buffer.read(4)
    if len(header) < 4:
        break
    body = sys.stdin.buffer.read(int.from_bytes(header, "big"))
    with (root / "requests").open("ab") as handle:
        handle.write(body + b"\\n")
    if served >= {limit}:
        sys.exit(1)
    if body.startswith(b"slow"):
        time.sleep(0.4)
    sys.stdout.buffer.write(header + body)
    sys.stdout.buffer.flush()
    served += 1
"""

    def fake_pipe(self, *, busy: int = 0, limit: int = 99) -> Path:
        root = Path(tempfile.mkdtemp(dir=self.iso.root))
        write_executable(self.executable, self.FAKE_PIPE.format(
            python=sys.executable, root=str(root), busy=busy, limit=limit))
        return root

    @staticmethod
    def frame(body: bytes) -> bytes:
        return len(body).to_bytes(4, "big") + body

    def start_bridge(self) -> tuple[socket.socket, threading.Thread, list]:
        client, server = socket.socketpair()
        self.addCleanup(client.close)
        client.settimeout(5)
        outcome: list = []

        def run() -> None:
            with contextlib.redirect_stderr(io.StringIO()):
                outcome.append(self.module.Bridge([str(self.executable)], server.fileno(), server.fileno()).serve())
            server.close()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return client, thread, outcome

    def test_bridge_resends_the_first_request_until_the_pipe_accepts_it(self) -> None:
        root = self.fake_pipe(busy=2)
        client, thread, outcome = self.start_bridge()
        for body in (b"one", b"two"):
            client.sendall(self.frame(body))
            self.assertEqual(client.recv(100), self.frame(body))
        client.close()
        thread.join(5)
        self.assertEqual(outcome, [0])
        self.assertEqual((root / "requests").read_bytes(), b"one\ntwo\n")
        self.assertEqual(len((root / "starts").read_text().splitlines()), 3)

    def test_bridge_stops_retrying_a_pipe_that_never_accepts(self) -> None:
        self.fake_pipe(busy=10_000)
        with mock.patch.object(self.module, "RETRY_SECONDS", 0.3):
            client, thread, outcome = self.start_bridge()
            client.sendall(self.frame(b"one"))
            self.assertEqual(client.recv(100), b"")
            thread.join(5)
        self.assertEqual(outcome, [1])

    def test_bridge_never_resends_after_a_reply(self) -> None:
        root = self.fake_pipe(limit=1)
        client, thread, outcome = self.start_bridge()
        client.sendall(self.frame(b"one"))
        self.assertEqual(client.recv(100), self.frame(b"one"))
        client.sendall(self.frame(b"two"))
        self.assertEqual(client.recv(100), b"")
        thread.join(5)
        self.assertEqual(outcome, [1])
        self.assertEqual((root / "requests").read_bytes(), b"one\ntwo\n")
        self.assertEqual((root / "starts").read_text(), "start\n")

    def test_bridge_stops_the_pipe_process_when_the_client_leaves(self) -> None:
        write_executable(self.executable, f"#!{sys.executable}\nimport time\ntime.sleep(60)\n")
        real_spawn, spawned = subprocess.Popen, []

        def spawn(*args, **kwargs):
            spawned.append(real_spawn(*args, **kwargs))
            return spawned[-1]

        with mock.patch.object(self.module.subprocess, "Popen", side_effect=spawn):
            client, thread, outcome = self.start_bridge()
            client.sendall(self.frame(b"one"))
            until = time.monotonic() + 5
            while not spawned and time.monotonic() < until:
                time.sleep(0.01)
            client.close()
            thread.join(5)
        self.assertEqual(outcome, [0])
        self.assertEqual(len(spawned), 1)
        self.assertIsNotNone(spawned[0].returncode)

    def test_bridge_refuses_invalid_lengths_without_opening_the_pipe(self) -> None:
        root = self.fake_pipe()
        for size in (0, self.module.MAX_MESSAGE + 1):
            with self.subTest(size=size):
                client, thread, outcome = self.start_bridge()
                client.sendall(size.to_bytes(4, "big"))
                self.assertEqual(client.recv(100), b"")
                thread.join(5)
                self.assertEqual(outcome, [1])
        self.assertFalse((root / "starts").exists())

    @unittest.skipUnless(shutil.which("socat"), "socat required")
    def test_real_socat_never_mixes_replies_between_clients(self) -> None:
        root = self.fake_pipe()
        source = render_template("bin/executable_wsl2-pageant.py.tmpl", "wsl2")
        source, count = re.subn(r"(?m)^RELAY = .*$", lambda _: f"RELAY = {str(self.executable)!r}", source)
        self.assertEqual(count, 1)
        write_executable(self.relay.helper, source)
        self.relay.socat = shutil.which("socat")
        relay = subprocess.Popen(self.relay.command(), env=self.env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

        def stop() -> None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(relay.pid, signal.SIGKILL)
            relay.wait()

        self.addCleanup(stop)
        until = time.monotonic() + 5
        while not self.socket_path.exists() and time.monotonic() < until:
            time.sleep(0.02)

        def connect() -> socket.socket:
            client = socket.socket(socket.AF_UNIX)
            self.addCleanup(client.close)
            client.settimeout(5)
            client.connect(str(self.socket_path))
            return client

        clients = [connect() for _ in range(6)]
        bodies = [b"slow-%d" % index for index in range(6)]
        for client, body in zip(clients, bodies):
            client.sendall(self.frame(body))
        self.assertEqual([client.recv(100) for client in clients], [self.frame(body) for body in bodies])

        abandoned = connect()
        abandoned.sendall(self.frame(b"slow-abandoned"))
        until = time.monotonic() + 5
        while b"slow-abandoned" not in (root / "requests").read_bytes() and time.monotonic() < until:
            time.sleep(0.01)
        abandoned.close()
        for index in range(3):
            client = connect()
            client.sendall(self.frame(b"after-%d" % index))
            self.assertEqual(client.recv(100), self.frame(b"after-%d" % index))
        self.assertIsNone(relay.poll())


if __name__ == "__main__":
    unittest.main()
