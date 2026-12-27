from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = REPO_ROOT / "assets" / "git-template-hook-sync.py"
SPEC = importlib.util.spec_from_file_location("git_template_hook_sync", HELPER_PATH)
assert SPEC and SPEC.loader
hook_sync = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = hook_sync
SPEC.loader.exec_module(hook_sync)


class GitTemplateHookSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.environment = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.home),
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.template_hooks = self.base / "template" / "hooks"
        self.template_hooks.mkdir(parents=True)
        self.write_source("pre-commit", "#!/bin/sh\nexit 0\n")
        self.repos = self.base / "repos"
        self.repos.mkdir()

    def git(self, repo: Path, *arguments: str) -> str:
        process = subprocess.run(
            ["git", "-C", str(repo), *arguments],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return process.stdout.strip()

    def init_repo(self, name: str = "project") -> Path:
        repo = self.repos / name
        repo.mkdir()
        self.git(repo, "init", "--quiet")
        return repo

    def write_source(self, name: str, content: str) -> Path:
        source = self.template_hooks / name
        source.write_text(content, encoding="utf-8")
        source.chmod(0o755)
        return source

    def run_sync(self, *roots: Path) -> tuple[int, str, str]:
        arguments = ["--template-hooks-dir", str(self.template_hooks)]
        for root in roots or (self.repos,):
            arguments.extend(("--repo-root", str(root)))
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            return_code = hook_sync.main(arguments)
        return return_code, stdout.getvalue(), stderr.getvalue()

    def hooks_dir(self, repo: Path) -> Path:
        return Path(
            self.git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        ) / "hooks"

    def test_run_git_forces_deterministic_diagnostics(self) -> None:
        completed = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with mock.patch.object(
            hook_sync.subprocess, "run", return_value=completed
        ) as run_mock:
            hook_sync.run_git(self.repos, ["status"])

        environment = run_mock.call_args.kwargs["env"]
        self.assertEqual(environment["LC_ALL"], "C")
        self.assertEqual(environment["HOME"], str(self.home))

    def manifest(self, repo: Path) -> dict[str, str]:
        manifest_path = self.hooks_dir(repo) / hook_sync.MANIFEST_NAME
        return json.loads(manifest_path.read_text(encoding="utf-8"))["hooks"]

    def legacy_coauthor_hook(self, model: str = "GPT-5.2") -> str:
        current = (
            REPO_ROOT
            / "private_dot_config/git/template/hooks/executable_prepare-commit-msg"
        ).read_text(encoding="utf-8")
        message_guard = (
            'if [ ! -f "$msgfile" ]; then\n'
            '  echo "ERROR: commit message file does not exist: $msgfile" >&2\n'
            '  exit 1\n'
            'fi\n\n'
        )
        self.assertEqual(current.count(message_guard), 1)
        return current.replace(message_guard, "").replace("GPT-5.5", model)

    def test_initial_seed_preserves_unrelated_hook_and_executable_mode(self) -> None:
        repo = self.init_repo()
        hooks_dir = self.hooks_dir(repo)
        unrelated = hooks_dir / "commit-msg"
        unrelated.write_text("custom\n", encoding="utf-8")

        return_code, output, errors = self.run_sync()

        installed = hooks_dir / "pre-commit"
        self.assertEqual(return_code, 0)
        self.assertIn("installed managed hook", output)
        self.assertEqual(errors, "")
        self.assertEqual(installed.read_text(encoding="utf-8"), "#!/bin/sh\nexit 0\n")
        if os.name != "nt":
            self.assertTrue(installed.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "custom\n")
        self.assertIn("pre-commit", self.manifest(repo))

    def test_identical_hook_is_adopted_and_second_run_is_idempotent(self) -> None:
        repo = self.init_repo()
        destination = self.hooks_dir(repo) / "pre-commit"
        destination.write_bytes((self.template_hooks / "pre-commit").read_bytes())
        destination.chmod(0o644)

        first_code, first_output, _ = self.run_sync()
        manifest_path = self.hooks_dir(repo) / hook_sync.MANIFEST_NAME
        first_mtime = manifest_path.stat().st_mtime_ns
        second_code, second_output, second_errors = self.run_sync()

        self.assertEqual(first_code, 0)
        self.assertIn("adopted existing managed hook", first_output)
        if os.name != "nt":
            self.assertTrue(destination.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(second_code, 0)
        self.assertNotIn("installed managed hook", second_output)
        self.assertNotIn("adopted existing managed hook", second_output)
        self.assertEqual(second_errors, "")
        self.assertEqual(manifest_path.stat().st_mtime_ns, first_mtime)

    def test_owned_hooks_update_and_retire(self) -> None:
        repo = self.init_repo()
        self.write_source("prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        self.assertEqual(self.run_sync()[0], 0)
        destination = self.hooks_dir(repo) / "pre-commit"

        self.write_source("pre-commit", "#!/bin/sh\nexit 1\n")
        (self.template_hooks / "prepare-commit-msg").unlink()
        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertEqual(errors, "")
        self.assertIn("updated managed hook", output)
        self.assertIn("removed retired managed hook", output)
        self.assertEqual(destination.read_text(encoding="utf-8"), "#!/bin/sh\nexit 1\n")
        self.assertFalse((self.hooks_dir(repo) / "prepare-commit-msg").exists())

    def test_modified_owned_hook_is_preserved_and_relinquished(self) -> None:
        repo = self.init_repo()
        self.assertEqual(self.run_sync()[0], 0)
        destination = self.hooks_dir(repo) / "pre-commit"
        destination.write_text("local edit\n", encoding="utf-8")
        (self.template_hooks / "pre-commit").unlink()
        self.write_source("commit-msg", "#!/bin/sh\nexit 0\n")

        return_code, _, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("preserving modified retired hook", errors)
        self.assertEqual(destination.read_text(encoding="utf-8"), "local edit\n")
        self.assertNotIn("pre-commit", self.manifest(repo))

    def test_unknown_same_name_hook_is_preserved(self) -> None:
        repo = self.init_repo()
        destination = self.hooks_dir(repo) / "pre-commit"
        destination.write_text("custom hook\n", encoding="utf-8")

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("conflicts=1", output)
        self.assertIn("preserving unknown same-name hook", errors)
        self.assertEqual(destination.read_text(encoding="utf-8"), "custom hook\n")
        self.assertFalse((self.hooks_dir(repo) / hook_sync.MANIFEST_NAME).exists())

    def test_exact_legacy_coauthor_hooks_update_without_manifest(self) -> None:
        digests = {
            "GPT-5.2": "1657db92d4cce73ce39d2b0d4634b68099858f6e98a0b2fd9951e67776ca288e",
            "GPT-5.5": "9ca6ec19cb5d7e442d26fd13ce628d9833e24b5a88bb4081d98f55ab16c2eeb1",
        }
        source = self.write_source("prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        for model, digest in digests.items():
            with self.subTest(model=model):
                repo = self.init_repo(model)
                destination = self.hooks_dir(repo) / source.name
                destination.write_bytes(self.legacy_coauthor_hook(model).encode("utf-8"))
                destination.chmod(0o644)
                self.assertEqual(hook_sync.sha256(destination), digest)

                first_code, first_output, first_errors = self.run_sync(repo)
                manifest_path = self.hooks_dir(repo) / hook_sync.MANIFEST_NAME
                first_mtime = manifest_path.stat().st_mtime_ns
                second_code, second_output, second_errors = self.run_sync(repo)

                self.assertEqual(first_code, 0)
                self.assertEqual(first_errors, "")
                self.assertIn("updated managed hook", first_output)
                self.assertIn("conflicts=0", first_output)
                self.assertEqual(destination.read_bytes(), source.read_bytes())
                if os.name != "nt":
                    self.assertTrue(destination.stat().st_mode & stat.S_IXUSR)
                self.assertEqual(self.manifest(repo)[source.name], hook_sync.sha256(source))
                self.assertEqual(second_code, 0)
                self.assertEqual(second_errors, "")
                self.assertNotIn("updated managed hook", second_output)
                self.assertEqual(manifest_path.stat().st_mtime_ns, first_mtime)

                self.write_source(source.name, "#!/bin/sh\nexit 1\n")
                third_code, third_output, third_errors = self.run_sync(repo)
                self.assertEqual(third_code, 0)
                self.assertEqual(third_errors, "")
                self.assertIn("updated managed hook", third_output)
                self.assertEqual(destination.read_bytes(), source.read_bytes())
                self.write_source(source.name, "#!/bin/sh\nexit 0\n")

    def test_modified_legacy_coauthor_hook_is_preserved(self) -> None:
        self.write_source("prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        for model in ("GPT-5.2", "GPT-5.5"):
            with self.subTest(model=model):
                repo = self.init_repo(model)
                destination = self.hooks_dir(repo) / "prepare-commit-msg"
                content = self.legacy_coauthor_hook(model) + "exit 0\n"
                destination.write_bytes(content.encode("utf-8"))

                return_code, output, errors = self.run_sync(repo)

                self.assertEqual(return_code, 0)
                self.assertIn("conflicts=1", output)
                self.assertIn("preserving unknown same-name hook", errors)
                self.assertEqual(destination.read_text(encoding="utf-8"), content)
                self.assertNotIn("prepare-commit-msg", self.manifest(repo))

    def test_legacy_digest_is_scoped_to_hook_name(self) -> None:
        repo = self.init_repo()
        destination = self.hooks_dir(repo) / "pre-commit"
        content = self.legacy_coauthor_hook()
        destination.write_bytes(content.encode("utf-8"))

        return_code, _, errors = self.run_sync(repo)

        self.assertEqual(return_code, 0)
        self.assertIn("preserving unknown same-name hook", errors)
        self.assertEqual(destination.read_text(encoding="utf-8"), content)
        self.assertFalse((self.hooks_dir(repo) / hook_sync.MANIFEST_NAME).exists())

    def test_symlink_to_legacy_hook_is_preserved(self) -> None:
        repo = self.init_repo()
        self.write_source("prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        external = self.base / "external-hook"
        content = self.legacy_coauthor_hook()
        external.write_bytes(content.encode("utf-8"))
        destination = self.hooks_dir(repo) / "prepare-commit-msg"
        try:
            destination.symlink_to(external)
        except OSError as exc:
            self.skipTest(f"file symlinks are unavailable: {exc}")

        return_code, _, errors = self.run_sync(repo)

        self.assertEqual(return_code, 0)
        self.assertIn("preserving unknown symlinked hook", errors)
        self.assertTrue(destination.is_symlink())
        self.assertEqual(external.read_text(encoding="utf-8"), content)
        self.assertNotIn("prepare-commit-msg", self.manifest(repo))

    def test_failed_legacy_update_does_not_record_ownership(self) -> None:
        repo = self.init_repo()
        (self.template_hooks / "pre-commit").unlink()
        self.write_source("prepare-commit-msg", "#!/bin/sh\nexit 0\n")
        destination = self.hooks_dir(repo) / "prepare-commit-msg"
        content = self.legacy_coauthor_hook()
        destination.write_bytes(content.encode("utf-8"))

        with mock.patch.object(hook_sync, "copy_hook", side_effect=OSError("disk full")):
            return_code, output, errors = self.run_sync(repo)

        self.assertEqual(return_code, 1)
        self.assertIn("failures=1", output)
        self.assertIn("ERROR: synchronizing hooks", errors)
        self.assertEqual(destination.read_text(encoding="utf-8"), content)
        self.assertFalse((self.hooks_dir(repo) / hook_sync.MANIFEST_NAME).exists())

    def test_worktrees_sharing_a_common_hooks_dir_are_reconciled_once(self) -> None:
        repo = self.init_repo()
        (repo / "tracked").write_text("content\n", encoding="utf-8")
        self.git(repo, "add", "tracked")
        self.git(
            repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "initial",
        )
        worktree = self.repos / "linked"
        self.git(repo, "worktree", "add", "--quiet", "-b", "linked", str(worktree))

        with mock.patch.object(
            hook_sync, "sync_hooks", wraps=hook_sync.sync_hooks
        ) as sync_mock:
            return_code, _, _ = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertEqual(sync_mock.call_count, 1)

    def test_managed_template_hooks_path_is_migrated_after_seeding(self) -> None:
        repo = self.init_repo()
        self.git(repo, "config", "--local", "core.hooksPath", str(self.template_hooks))

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertEqual(errors, "")
        self.assertIn("cleared managed template hooks path", output)
        self.assertEqual(
            subprocess.run(
                ["git", "-C", str(repo), "config", "--local", "--get", "core.hooksPath"],
                check=False,
            ).returncode,
            1,
        )
        self.assertTrue((self.hooks_dir(repo) / "pre-commit").exists())

    def test_missing_beads_hooks_path_is_migrated(self) -> None:
        repo = self.init_repo()
        self.git(repo, "config", "--local", "core.hooksPath", ".beads/hooks")

        return_code, output, _ = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("cleared missing .beads/hooks path", output)
        self.assertEqual(
            subprocess.run(
                ["git", "-C", str(repo), "config", "--local", "--get", "core.hooksPath"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode,
            1,
        )

    def test_valid_custom_hooks_path_is_preserved(self) -> None:
        repo = self.init_repo()
        custom_hooks = repo / ".custom-hooks"
        custom_hooks.mkdir()
        custom = custom_hooks / "pre-commit"
        custom.write_text("custom\n", encoding="utf-8")
        self.git(repo, "config", "--local", "core.hooksPath", str(custom_hooks))

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("preserving custom core.hooksPath", errors)
        self.assertIn(str(custom_hooks), errors)
        self.assertEqual(custom.read_text(encoding="utf-8"), "custom\n")
        self.assertFalse((self.hooks_dir(repo) / "pre-commit").exists())
        self.assertIn("installed=0", output)

    def test_symlinked_default_hooks_directory_is_preserved(self) -> None:
        repo = self.init_repo()
        hooks_dir = self.hooks_dir(repo)
        actual_hooks = hooks_dir.with_name("external-hooks")
        hooks_dir.rename(actual_hooks)
        try:
            hooks_dir.symlink_to(actual_hooks, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"directory symlinks are unavailable: {exc}")

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("preserving symlinked Git hooks directory", errors)
        self.assertIn("failures=0", output)
        self.assertFalse((actual_hooks / "pre-commit").exists())

    def test_non_object_manifest_is_ignored_safely(self) -> None:
        repo = self.init_repo()
        manifest_path = self.hooks_dir(repo) / hook_sync.MANIFEST_NAME
        manifest_path.write_text("[]\n", encoding="utf-8")

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("ignoring invalid hook ownership manifest", errors)
        self.assertIn("installed managed hook", output)
        self.assertIn("pre-commit", self.manifest(repo))

    def test_dubious_ownership_is_a_concise_info_skip(self) -> None:
        valid = self.init_repo("valid")
        rejected = self.repos / "rejected"
        rejected_hooks = rejected / ".git" / "hooks"
        rejected_hooks.mkdir(parents=True)
        sentinel = rejected_hooks / "custom-hook"
        sentinel.write_text("untouched\n", encoding="utf-8")
        diagnostic = (
            f"fatal: detected dubious ownership in repository at '{rejected}'\n"
            "To add an exception for this directory, call:\n\n"
            f"\tgit config --global --add safe.directory {rejected}"
        )
        actual_run_git = hook_sync.run_git

        def reject_untrusted_repo(repo: Path, arguments: list[str]) -> hook_sync.GitResult:
            if repo == rejected:
                return hook_sync.GitResult(128, "", diagnostic)
            return actual_run_git(repo, arguments)

        with mock.patch.object(hook_sync, "run_git", side_effect=reject_untrusted_repo):
            return_code, output, errors = self.run_sync()

        skip_lines = [
            line
            for line in output.splitlines()
            if "skipping repository rejected by Git safe.directory" in line
        ]
        combined_output = output + errors
        self.assertEqual(return_code, 0)
        self.assertEqual(
            skip_lines,
            [f"INFO: skipping repository rejected by Git safe.directory: {rejected}"],
        )
        self.assertNotIn("fatal: detected dubious ownership", combined_output)
        self.assertNotIn("To add an exception", combined_output)
        self.assertNotIn("git config --global --add safe.directory", combined_output)
        self.assertEqual(errors, "")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "untouched\n")
        self.assertFalse((rejected_hooks / "pre-commit").exists())
        self.assertFalse((rejected_hooks / hook_sync.MANIFEST_NAME).exists())
        self.assertTrue((self.hooks_dir(valid) / "pre-commit").exists())
        self.assertIn("failures=0", output)

    def test_invalid_repo_warns_without_failing_other_repos(self) -> None:
        self.init_repo("valid")
        invalid = self.repos / "invalid"
        (invalid / ".git").mkdir(parents=True)

        return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 0)
        self.assertIn("WARNING:", errors)
        self.assertIn("resolving --git-common-dir", errors)
        self.assertNotIn("skipping repository rejected by Git safe.directory", output)
        self.assertIn("failures=0", output)

    def test_real_sync_error_fails_the_run(self) -> None:
        self.init_repo()
        with mock.patch.object(
            hook_sync, "sync_hooks", side_effect=OSError("disk full")
        ):
            return_code, output, errors = self.run_sync()

        self.assertEqual(return_code, 1)
        self.assertIn("ERROR: synchronizing hooks", errors)
        self.assertIn("failures=1", output)

    def run_supervised(
        self, *roots: Path, stalled: Path | None = None
    ) -> tuple[int, str, str]:
        real_command = hook_sync.root_command
        real_sync_root = hook_sync.sync_root

        def command(template_hooks_dir: Path, root: Path) -> list[str]:
            if root == stalled:
                return [sys.executable, "-c", "import time; time.sleep(60)"]
            return real_command(template_hooks_dir, root)

        def sync_root(template_hooks_dir: Path, root: Path, timeout: float) -> int:
            return real_sync_root(
                template_hooks_dir, root, 1 if root == stalled else timeout
            )

        arguments = ["--template-hooks-dir", str(self.template_hooks)]
        arguments.extend(("--root-timeout", "60"))
        for root in roots:
            arguments.extend(("--repo-root", str(root)))
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
            mock.patch.object(hook_sync, "root_command", side_effect=command),
            mock.patch.object(hook_sync, "sync_root", side_effect=sync_root),
        ):
            return_code = hook_sync.main(arguments)
        return return_code, stdout.getvalue(), stderr.getvalue()

    def test_stalled_root_is_skipped_and_later_roots_sync(self) -> None:
        repo = self.init_repo()
        stalled = self.base / "stalled"

        with mock.patch.object(
            hook_sync, "stop_child", wraps=hook_sync.stop_child
        ) as stop:
            return_code, output, errors = self.run_supervised(
                stalled, self.repos, stalled=stalled
            )

        self.assertEqual(return_code, 0)
        self.assertIn(f"INFO: scanning {stalled}", output)
        self.assertIn(f"INFO: scanning {self.repos}", output)
        self.assertIn(f"WARNING: skipping {stalled}: no response after 1s", errors)
        self.assertNotIn("is still blocked", errors)
        stop.assert_called_once()
        self.assertIsNotNone(stop.call_args.args[0].returncode)
        self.assertTrue((self.hooks_dir(repo) / "pre-commit").is_file())

    def test_real_sync_error_fails_a_supervised_run(self) -> None:
        broken = self.base / "broken"
        broken.mkdir()
        self.git(broken, "init", "--quiet")
        hooks_dir = self.hooks_dir(broken)
        for hook in hooks_dir.glob("*"):
            hook.unlink()
        if hooks_dir.exists():
            hooks_dir.rmdir()
        hooks_dir.write_text("not a directory", encoding="utf-8")
        repo = self.init_repo()

        return_code, _output, errors = self.run_supervised(broken, self.repos)

        self.assertEqual(return_code, 1)
        self.assertNotIn("skipping", errors)
        self.assertTrue((self.hooks_dir(repo) / "pre-commit").is_file())

    def test_unkillable_child_does_not_block_the_run(self) -> None:
        child = mock.Mock(pid=4242)
        child.wait.side_effect = subprocess.TimeoutExpired("scan", 1)
        with (
            mock.patch.object(hook_sync.subprocess, "Popen", return_value=child),
            mock.patch.object(hook_sync.os, "killpg", create=True) as kill_group,
            mock.patch.object(
                hook_sync.signal, "SIGKILL", signal.SIGTERM, create=True
            ),
        ):
            return_code, _output, errors = self.run_supervised(self.repos)

        self.assertEqual(return_code, 0)
        kill_group.assert_called_once_with(4242, signal.SIGTERM)
        self.assertIn("process 4242 is still blocked", errors)
        self.assertEqual(child.wait.call_count, 2)
        for call in child.wait.call_args_list:
            self.assertIsNotNone(call.kwargs["timeout"])

    def test_interrupt_stops_the_active_child(self) -> None:
        children: list[subprocess.Popen[bytes]] = []

        class InterruptedPopen(subprocess.Popen):
            def wait(self, timeout: float | None = None) -> int:
                if self not in children:
                    children.append(self)
                    raise KeyboardInterrupt
                return super().wait(timeout=timeout)

        with mock.patch.object(hook_sync.subprocess, "Popen", InterruptedPopen):
            with self.assertRaises(KeyboardInterrupt):
                self.run_supervised(self.repos, stalled=self.repos)

        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].returncode)

    def test_root_timeout_must_be_positive_and_finite(self) -> None:
        for value in ("0", "-1", "inf", "nan", "soon"):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    hook_sync.parse_args(
                        ["--template-hooks-dir", "hooks", "--root-timeout", value]
                    )
                self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
