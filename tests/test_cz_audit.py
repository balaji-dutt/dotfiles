from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from tests.support.fixtures import init_git_repository, isolated_environment, write_executable
from tests.support.powershell import POWERSHELL_AUDIT_IMAGE, require_fixture_powershell


REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_calls(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    calls: list[list[str]] = []
    current: list[str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line == "CALL":
            current = []
        elif line == "END" and current is not None:
            calls.append(current)
            current = None
        elif current is not None and line.startswith("ARG="):
            current.append(line[4:])
    return calls


def _write_fake_chezmoi(fake_bin: Path) -> None:
    write_executable(
        fake_bin / "chezmoi",
        r"""#!/bin/sh
{
  printf '%s\n' CALL
  for argument do printf 'ARG=%s\n' "$argument"; done
  printf '%s\n' END
} >>"$AUDIT_CALL_LOG"

command_name=
target_argument=
take_target=0
output_argument=
take_output=0
for argument do
  if [ "$take_target" = 1 ]; then target_argument=$argument; take_target=0; fi
  if [ "$take_output" = 1 ]; then output_argument=$argument; take_output=0; fi
  case "$argument" in
    source-path|managed|execute-template|doctor|diff|apply) command_name=$argument ;;
    target-path) command_name=target-path; take_target=1 ;;
    --output) take_output=1 ;;
  esac
done

case "$command_name" in
  source-path) printf '%s\n' "$AUDIT_SOURCE_DIR" ;;
  target-path)
    if [ -z "$target_argument" ]; then
      printf '%s\n' "$AUDIT_TARGET_DIR"
    elif [ "${target_argument##*/}" = dot_managed ]; then
      printf '%s\n' "$AUDIT_TARGET_DIR/managed-target"
    else
      printf '%s/%s\n' "$AUDIT_TARGET_DIR" "${target_argument##*/}"
    fi
    ;;
  managed) printf '%s\n' "${AUDIT_MANAGED:-}" ;;
  execute-template)
    [ -z "${AUDIT_TEMPLATE_WARNING:-}" ] || printf '%s\n' "$AUDIT_TEMPLATE_WARNING" >&2
    if [ -n "${AUDIT_TEMPLATE_FILE:-}" ]; then
      if [ -n "$output_argument" ]; then
        cp -- "$AUDIT_TEMPLATE_FILE" "$output_argument" || exit 98
      else
        cat -- "$AUDIT_TEMPLATE_FILE"
      fi
    else
      printf '%s\n' "${AUDIT_TEMPLATE_OUTPUT:-# rendered}"
    fi
    exit "${AUDIT_TEMPLATE_RC:-0}"
    ;;
  doctor)
    [ -z "${AUDIT_DOCTOR_OUTPUT:-}" ] || printf '%s\n' "$AUDIT_DOCTOR_OUTPUT" >&2
    exit "${AUDIT_DOCTOR_RC:-0}"
    ;;
esac
""",
    )
    (fake_bin / "chezmoi.cmd").write_text(
        r"""@echo off
setlocal EnableExtensions EnableDelayedExpansion
>>"%AUDIT_CALL_LOG%" echo CALL
set "command_name="
set "target_argument="
set "take_target=0"
set "output_argument="
set "take_output=0"
:arguments
if "%~1"=="" goto dispatch
>>"%AUDIT_CALL_LOG%" echo ARG=%~1
if "!take_target!"=="1" (
  set "target_argument=%~1"
  set "take_target=0"
)
if "!take_output!"=="1" (
  set "output_argument=%~1"
  set "take_output=0"
)
if "%~1"=="--output" set "take_output=1"
if "%~1"=="source-path" set "command_name=source-path"
if "%~1"=="target-path" (
  set "command_name=target-path"
  set "take_target=1"
)
if "%~1"=="managed" set "command_name=managed"
if "%~1"=="execute-template" set "command_name=execute-template"
if "%~1"=="doctor" set "command_name=doctor"
if "%~1"=="diff" set "command_name=diff"
if "%~1"=="apply" set "command_name=apply"
shift
goto arguments
:dispatch
>>"%AUDIT_CALL_LOG%" echo END
if "!command_name!"=="source-path" echo %AUDIT_SOURCE_DIR%
if "!command_name!"=="target-path" (
  if "!target_argument!"=="" (
    echo %AUDIT_TARGET_DIR%
  ) else if "!target_argument:~-11!"=="dot_managed" (
    echo %AUDIT_TARGET_DIR%\managed-target
  ) else (
    for %%F in ("!target_argument!") do echo %AUDIT_TARGET_DIR%\%%~nxF
  )
)
if "!command_name!"=="managed" echo %AUDIT_MANAGED%
if "!command_name!"=="execute-template" (
  if defined AUDIT_TEMPLATE_WARNING 1>&2 echo %AUDIT_TEMPLATE_WARNING%
  if defined AUDIT_TEMPLATE_FILE (
    if defined output_argument (
      copy /b "%AUDIT_TEMPLATE_FILE%" "!output_argument!" >nul
      if errorlevel 1 exit /b 98
    ) else type "%AUDIT_TEMPLATE_FILE%"
  ) else echo # rendered
  if defined AUDIT_TEMPLATE_RC exit /b %AUDIT_TEMPLATE_RC%
)
if "!command_name!"=="doctor" (
  if not "%AUDIT_DOCTOR_OUTPUT%"=="" 1>&2 echo %AUDIT_DOCTOR_OUTPUT%
  if not "%AUDIT_DOCTOR_RC%"=="" exit /b %AUDIT_DOCTOR_RC%
)
exit /b 0
""",
        encoding="utf-8",
    )


class CzAuditFixture:
    def setUp(self) -> None:
        super().setUp()
        self._fixture_context = isolated_environment(prefix="cz-audit-test-")
        self.fixture = self._fixture_context.__enter__()
        self.addCleanup(self._fixture_context.__exit__, None, None, None)
        self.repo = self.fixture.root / "repo with spaces"
        init_git_repository(self.repo, env=self.fixture.env)
        assets = self.repo / "assets"
        assets.mkdir(parents=True)
        for name in ("cz-audit.sh", "cz-audit.ps1", "cz-audit.env"):
            shutil.copy2(REPO_ROOT / "assets" / name, assets / name)
        self.source = self.repo / "source with spaces"
        self.target = self.fixture.root / "target with spaces"
        self.source.mkdir()
        self.target.mkdir()
        self.call_log = self.fixture.root / "chezmoi-calls.log"
        _write_fake_chezmoi(self.fixture.fake_bin)
        self.env = dict(self.fixture.env)
        if os.name == "nt":
            audit_path = self.fixture.env.get("PATH", os.defpath)
        else:
            audit_path = f"{self.fixture.fake_bin}{os.pathsep}/usr/bin{os.pathsep}/bin"
        self.env.update(
            {
                "AUDIT_CALL_LOG": str(self.call_log),
                "AUDIT_MANAGED": "managed-target",
                "AUDIT_SOURCE_DIR": str(self.source),
                "AUDIT_TARGET_DIR": str(self.target),
                "CHEZMOI_SOURCE_DIR": str(self.source),
                "CZ_AUDIT_LOGDIR": str(self.fixture.root / "audit logs"),
                "PATH": audit_path,
            }
        )

    def write_ansible_fake(self, name: str) -> None:
        script = self.fixture.fake_bin / name
        write_executable(
            script,
            r"""#!/bin/sh
{
  printf '%s\n' CALL
  for argument do printf 'ARG=%s\n' "$argument"; done
  printf '%s\n' END
} >>"$AUDIT_ANSIBLE_LOG"
[ "${1:-}" != image ] || exit 0
syntax=0
for argument do
  [ "$argument" != --syntax-check ] || syntax=1
  last=$argument
done
if [ "$syntax" = 1 ]; then
  cp -- "$last" "$AUDIT_WRAPPER_LOG" || exit 98
  printf '%s\n' 'fixture syntax diagnostic'
  exit "${AUDIT_SYNTAX_RC:-0}"
fi
printf '%s\n' 'fixture lint diagnostic'
exit "${AUDIT_LINT_RC:-0}"
""",
        )
        if os.name == "nt":
            python_script = script.with_suffix(".py")
            python_script.write_text(
                "import os, pathlib, shutil, sys\n"
                "args = sys.argv[1:]\n"
                "with open(os.environ['AUDIT_ANSIBLE_LOG'], 'a', encoding='utf-8') as log:\n"
                "    log.write('CALL\\n' + ''.join('ARG=' + a + '\\n' for a in args) + 'END\\n')\n"
                "if args[0] == 'image': sys.exit(0)\n"
                "syntax = '--syntax-check' in args\n"
                "if syntax: shutil.copyfile(args[-1], os.environ['AUDIT_WRAPPER_LOG'])\n"
                "print('fixture syntax diagnostic' if syntax else 'fixture lint diagnostic')\n"
                "sys.exit(int(os.environ.get('AUDIT_SYNTAX_RC' if syntax else 'AUDIT_LINT_RC', '0')))\n",
                encoding="utf-8",
            )
            script.with_suffix(".cmd").write_text(
                f'@"{sys.executable}" "{python_script}" %*\r\n@exit /b %ERRORLEVEL%\r\n',
                encoding="utf-8",
            )

    def prepare_ansible(self, *, runtime: str | None = None) -> None:
        self.ansible_log = self.fixture.root / "ansible-calls.log"
        self.wrapper_log = self.fixture.root / "wrapper.yml"
        self.env.update({
            "AUDIT_ANSIBLE_LOG": str(self.ansible_log),
            "AUDIT_WRAPPER_LOG": str(self.wrapper_log),
        })
        self.write_ansible_fake(runtime or "ansible-playbook")
        self.write_ansible_fake("ansible-lint")

    def assert_ansible_cleanup(self) -> None:
        scratch = self.repo / ".cz-audit"
        self.assertEqual(list(scratch.iterdir()) if scratch.exists() else [], [])
        self.assertFalse(any(
            "apply" in call or "diff" in call for call in _read_calls(self.call_log)
        ))

class AnsibleAuditCases:
    def test_ansible_task_dispatch_and_lint_subject(self) -> None:
        self.prepare_ansible()
        for relsrc in ("ansible/tasks/example.yml", "ansible/tasks/sub dir/it's a task.yaml"):
            with self.subTest(relsrc=relsrc):
                task = self.repo / relsrc
                task.parent.mkdir(parents=True, exist_ok=True)
                content = "- name: Example\n  ansible.builtin.debug:\n    msg: example\n"
                task.write_text(content, encoding="utf-8")
                result = self.run_audit("check", ".\\" + relsrc.replace("/", "\\"))
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = _read_calls(self.ansible_log)
                syntax_call, lint_call = calls[-2:]
                wrapper = syntax_call[-1]
                self.assertNotEqual(wrapper, relsrc)
                self.assertFalse(Path(wrapper).is_absolute())
                self.assertIn("--syntax-check", syntax_call)
                text = self.wrapper_log.read_text(encoding="utf-8-sig")
                self.assertIn("hosts: localhost", text)
                self.assertIn("gather_facts: false", text)
                self.assertIn("ansible.builtin.import_tasks:", text)
                quoted = text.split("file:", 1)[1].strip()
                self.assertTrue(quoted.startswith("'") and quoted.endswith("'"), quoted)
                imported = quoted[1:-1].replace("''", "'")
                self.assertEqual((self.repo / wrapper).parent.joinpath(imported).resolve(), task.resolve())
                self.assertEqual(lint_call[-1], relsrc)
                self.assertEqual(task.read_text(encoding="utf-8"), content)
                self.assert_ansible_cleanup()

    def test_ansible_playbooks_stay_direct(self) -> None:
        self.prepare_ansible()
        for relsrc in (
            "ansible/wsl-playbook.yml", "ansible/tasks-example.yml",
            "ansible/Tasks/example.yml", "ansible/tasks/example.YML",
        ):
            with self.subTest(relsrc=relsrc):
                playbook = self.repo / relsrc
                playbook.parent.mkdir(parents=True, exist_ok=True)
                playbook.write_text("- hosts: localhost\n  tasks: []\n", encoding="utf-8")
                result = self.run_audit("check", relsrc)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(_read_calls(self.ansible_log)[-2], ["-i", "localhost,", "--syntax-check", relsrc])
                self.assertFalse((self.repo / ".cz-audit").exists())
                self.assert_ansible_cleanup()

    def test_ansible_container_task_dispatch(self) -> None:
        for runtime in ("docker", "podman"):
            with self.subTest(runtime=runtime):
                self.prepare_ansible(runtime=runtime)
                task = self.repo / "ansible/tasks/example.yml"
                task.parent.mkdir(parents=True, exist_ok=True)
                task.write_text("- ansible.builtin.debug: {}\n", encoding="utf-8")
                result = self.run_audit("check", "ansible/tasks/example.yml")
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = _read_calls(self.ansible_log)
                syntax = [call for call in calls if "--syntax-check" in call][-1]
                self.assertIn("local/ansible-syntax:repo", syntax)
                self.assertIn("/work", syntax)
                self.assertTrue(any(arg.endswith(":/work") for arg in syntax))
                self.assertNotIn("-t", syntax)
                self.assertNotEqual(syntax[-1], "ansible/tasks/example.yml")
                self.assertIn("ansible.builtin.import_tasks:", self.wrapper_log.read_text(encoding="utf-8-sig"))
                self.assert_ansible_cleanup()
                for suffix in ("", ".cmd", ".py"):
                    (self.fixture.fake_bin / (runtime + suffix)).unlink(missing_ok=True)

    def test_ansible_syntax_failures_and_cleanup(self) -> None:
        self.prepare_ansible()
        task = self.repo / "ansible/tasks/example.yml"
        task.parent.mkdir(parents=True)
        task.write_text("- ansible.builtin.debug: {}\n", encoding="utf-8")
        for rc in (2, 127):
            for strict in ("0", "1"):
                with self.subTest(rc=rc, strict=strict):
                    self.env.update({"AUDIT_SYNTAX_RC": str(rc), "CZ_AUDIT_STRICT": strict})
                    result = self.run_audit("check", "ansible/tasks/example.yml")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("fixture syntax diagnostic", result.stderr)
                    self.assertTrue(all("--syntax-check" in call for call in _read_calls(self.ansible_log)))
                    self.assert_ansible_cleanup()

    def test_ansible_task_lint_advisory_and_strict(self) -> None:
        self.prepare_ansible()
        task = self.repo / "ansible/tasks/example.yml"
        task.parent.mkdir(parents=True)
        task.write_text("- ansible.builtin.debug: {}\n", encoding="utf-8")
        self.env["AUDIT_LINT_RC"] = "3"
        advisory = self.run_audit("check", "ansible/tasks/example.yml")
        self.assertEqual(advisory.returncode, 0, advisory.stderr)
        self.assertIn("ANSIBLE_LINT found issues (advisory)", advisory.stderr)
        self.env["CZ_AUDIT_STRICT_ANSIBLE_LINT"] = "1"
        strict = self.run_audit("check", "ansible/tasks/example.yml")
        self.assertNotEqual(strict.returncode, 0)
        self.assertIn("fixture lint diagnostic", strict.stderr)
        self.assert_ansible_cleanup()

    def test_ansible_wrapper_creation_failure_blocks_validation(self) -> None:
        self.prepare_ansible()
        task = self.repo / "ansible/tasks/example.yml"
        task.parent.mkdir(parents=True)
        task.write_text("- ansible.builtin.debug: {}\n", encoding="utf-8")
        scratch = self.repo / ".cz-audit"
        scratch.write_text("not a directory\n", encoding="utf-8")
        result = self.run_audit("check", "ansible/tasks/example.yml")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(_read_calls(self.ansible_log), [])
        self.assertEqual(scratch.read_text(encoding="utf-8"), "not a directory\n")

    def test_ansible_cleanup_preserves_other_invocations(self) -> None:
        self.prepare_ansible()
        task = self.repo / "ansible/tasks/example.yml"
        task.parent.mkdir(parents=True)
        task.write_text("- ansible.builtin.debug: {}\n", encoding="utf-8")
        other = self.repo / ".cz-audit/ansible.other/playbook.yml"
        other.parent.mkdir(parents=True)
        other.write_text("other invocation\n", encoding="utf-8")
        for rc in (0, 2):
            with self.subTest(rc=rc):
                self.env["AUDIT_SYNTAX_RC"] = str(rc)
                result = self.run_audit("check", "ansible/tasks/example.yml")
                self.assertEqual(result.returncode == 0, rc == 0, result.stderr)
                self.assertEqual(list(other.parent.parent.iterdir()), [other.parent])
                self.assertEqual(other.read_text(encoding="utf-8"), "other invocation\n")


class CzAuditPosixTests(CzAuditFixture, AnsibleAuditCases, unittest.TestCase):
    def test_real_ansible_task_syntax_without_execution(self) -> None:
        validator = shutil.which("ansible-playbook")
        if validator:
            command = [validator]
        else:
            runtime = shutil.which("docker") or shutil.which("podman")
            image = "local/ansible-syntax:repo"
            if not runtime or subprocess.run(
                [runtime, "image", "inspect", image],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            ).returncode:
                self.skipTest("local Ansible and retained syntax image are unavailable")
            command = [runtime, "run", "--rm", "--network", "none", "-v", f"{self.repo}:/work", "-w", "/work", image, "ansible-playbook"]

        self.prepare_ansible()
        write_executable(
            self.fixture.fake_bin / "ansible-playbook",
            "#!/bin/sh\nexec " + shlex.join(command) + ' "$@"\n',
        )
        task = self.repo / "ansible/tasks/sub dir/it's a task.yaml"
        task.parent.mkdir(parents=True)
        sentinel = self.repo / "must-not-exist"
        sentinel_path = str(sentinel) if validator else "/work/must-not-exist"
        child = task.parent / "child.yml"
        child.write_text(
            "- name: Do not execute\n"
            "  ansible.builtin.copy:\n"
            "    content: unexpected execution\n"
            f"    dest: '{sentinel_path.replace(chr(39), chr(39) * 2)}'\n",
            encoding="utf-8",
        )
        cases = (
            ("- ansible.builtin.debug:\n    msg: '{{ runtime_only_variable }}'\n", True),
            ("- ansible.builtin.import_tasks: child.yml\n", True),
            ("- name: [broken YAML\n", False),
            ("- name: Unknown action\n  nonexistent_audit_module: {}\n", False),
        )
        for content, valid in cases:
            with self.subTest(content=content):
                task.write_text(content, encoding="utf-8")
                result = self.run_audit("check", task.relative_to(self.repo).as_posix())
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                if not valid:
                    self.assertIn(task.name, result.stderr)
                self.assertEqual(task.read_text(encoding="utf-8"), content)
                self.assertFalse(sentinel.exists())
                self.assert_ansible_cleanup()

        child.write_text("- nonexistent_audit_module: {}\n", encoding="utf-8")
        task.write_text("- ansible.builtin.import_tasks: child.yml\n", encoding="utf-8")
        result = self.run_audit("check", task.relative_to(self.repo).as_posix())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(child.name, result.stderr)
        self.assertFalse(sentinel.exists())
        self.assert_ansible_cleanup()

    def run_audit(
        self, command: str, relsrc: str, *, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/bash", "assets/cz-audit.sh", command, relsrc],
            cwd=self.repo,
            env=env or self.env,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def test_classification_normalization_and_precedence(self) -> None:
        (self.source / "dot_managed").write_text("managed\n", encoding="utf-8")
        (self.source / ".chezmoiscripts").mkdir()
        (self.source / ".chezmoiscripts" / "hook.sh.tmpl").write_text(
            "#!/bin/bash\n", encoding="utf-8"
        )
        cases = {
            r".\docs\guide.md": "docs:docs/guide.md",
            "/.chezmoiignore.tmpl": "chezmoi-config:.chezmoiignore.tmpl",
            ".chezmoiscripts/hook.sh.tmpl": "chezmoiscript:.chezmoiscripts/hook.sh.tmpl",
            "dot_managed": f"managed:{self.target}/managed-target",
            "ansible/site.yml": "ansible:ansible/site.yml",
            "assets/tool.py": "assets:assets/tool.py",
            "configs/tool.toml": "configs:configs/tool.toml",
            "README.md": "docs:README.md",
            "other.file": "repo:other.file",
        }
        for relsrc, expected in cases.items():
            with self.subTest(relsrc=relsrc):
                result = self.run_audit("classify", relsrc)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    def test_managed_check_uses_only_dry_run_apply(self) -> None:
        (self.source / "dot_managed").write_text("managed\n", encoding="utf-8")
        result = self.run_audit("check", "dot_managed")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = _read_calls(self.call_log)
        apply_calls = [call for call in calls if "apply" in call]
        self.assertEqual(len(apply_calls), 1)
        self.assertIn("--dry-run", apply_calls[0])
        self.assertEqual(len([call for call in calls if "diff" in call]), 1)
        self.assertIn("INFO: Classification: managed:", result.stderr)

    def test_peer_env_hint_follows_probe_results(self) -> None:
        (self.source / "dot_managed").write_text("managed\n", encoding="utf-8")
        write_executable(
            self.fixture.fake_bin / "python3",
            f'#!/bin/sh\nexec "{sys.executable}" "$@"\n',
        )
        probe = json.dumps(
            {
                "peers": {
                    "wsl2": {"status": "reachable", "restricted": True, "platform": "wsl2"},
                    "macos": {"status": "unreachable", "restricted": None, "platform": "macos"},
                    "loose": {"status": "reachable", "restricted": False, "platform": "linux"},
                }
            }
        )
        write_executable(
            self.repo / "assets" / "peer-env",
            "#!/bin/sh\n[ \"$1\" = probe ] || exit 2\n"
            'if [ -n "${AUDIT_PEER_PAYLOAD:-}" ]; then printf \'%s\\n\' "$AUDIT_PEER_PAYLOAD"; exit 0; fi\n'
            f"printf '%s\\n' '{probe}'\n",
        )
        without_config = self.run_audit("check", "dot_managed")
        self.assertEqual(without_config.returncode, 0, without_config.stderr)
        self.assertNotIn("peer-env:", without_config.stderr)

        config = self.fixture.home / ".config" / "dotfiles" / "peer-envs.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"schema_version": 1, "peers": {}}\n', encoding="utf-8")
        result = self.run_audit("check", "dot_managed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "INFO: peer-env: wsl2 reachable; run ./assets/peer-env audit all dot_managed",
            result.stderr,
        )
        self.assertIn(
            "INFO: peer-env: wsl2 reachable; run ./assets/peer-env test all fast",
            result.stderr,
        )
        self.assertIn(
            'INFO: peer-env: macos unreachable; report "not verified on macos: peer unreachable"',
            result.stderr,
        )
        self.assertIn(
            'INFO: peer-env: loose reachable (unrestricted); report "not verified on linux: '
            'peer unreachable (unrestricted key)"; only the owner sets allow_unrestricted',
            result.stderr,
        )
        self.assertNotIn("loose reachable; run", result.stderr)

        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "note.md").write_text("# note\n", encoding="utf-8")
        self.assertNotIn("peer-env:", self.run_audit("check", "docs/note.md").stderr)
        (self.repo / "AGENTS.md").write_text("# rules\n", encoding="utf-8")
        self.assertNotIn("peer-env:", self.run_audit("check", "AGENTS.md").stderr)

        disabled = self.run_audit("check", "dot_managed", env={**self.env, "CZ_AUDIT_PEER_ENV": "0"})
        self.assertNotIn("peer-env:", disabled.stderr)

        (self.repo / "AppData").mkdir()
        (self.repo / "AppData" / "settings.json").write_text("{}\n", encoding="utf-8")
        (self.repo / "assets" / "fixture.ps1").write_text("Write-Output 'fixture'\n", encoding="utf-8")
        write_executable(self.fixture.fake_bin / "pwsh", "#!/bin/sh\ncat >/dev/null\nexit 0\n")
        with_windows = json.dumps(
            {
                "peers": {
                    "wsl2": {"status": "reachable", "restricted": True, "platform": "wsl2"},
                    "win": {"status": "reachable", "restricted": True, "platform": "windows"},
                    "win2": {"status": "serve-missing", "restricted": None, "platform": "windows"},
                }
            }
        )
        for relsrc in ("assets/fixture.ps1", "AppData/settings.json"):
            with self.subTest(relsrc=relsrc):
                self.assertNotIn("peer-env:", self.run_audit("check", relsrc).stderr)
                hinted = self.run_audit(
                    "check", relsrc, env={**self.env, "AUDIT_PEER_PAYLOAD": with_windows}
                )
                self.assertEqual(hinted.returncode, 0, hinted.stderr)
                self.assertIn(
                    f"INFO: peer-env: win, wsl2 reachable; run ./assets/peer-env audit all {relsrc}",
                    hinted.stderr,
                )
                self.assertIn(
                    'INFO: peer-env: win2 serve-missing; report "not verified on windows: peer unreachable"',
                    hinted.stderr,
                )

        failing = write_executable(self.fixture.root / "failing-peer-env", "#!/bin/sh\nexit 2\n")
        failed = self.run_audit(
            "check", "dot_managed", env={**self.env, "CZ_AUDIT_PEER_ENV_CMD": str(failing)}
        )
        self.assertEqual(failed.returncode, 0, failed.stderr)
        self.assertIn(
            'INFO: peer-env: probe failed (exit 2); report "not verified on other platforms: '
            'peer-env probe failed"',
            failed.stderr,
        )

    def test_peer_env_hint_skips_a_python3_that_does_not_run(self) -> None:
        (self.source / "dot_managed").write_text("managed\n", encoding="utf-8")
        write_executable(self.fixture.fake_bin / "python3", "#!/bin/sh\nexit 49\n")
        write_executable(
            self.fixture.fake_bin / "python",
            f'#!/bin/sh\nexec "{sys.executable}" "$@"\n',
        )
        probe = json.dumps(
            {"peers": {"win": {"status": "reachable", "restricted": True, "platform": "windows"}}}
        )
        write_executable(
            self.repo / "assets" / "peer-env",
            "#!/bin/sh\n" f"printf '%s\\n' '{probe}'\n",
        )
        config = self.fixture.home / ".config" / "dotfiles" / "peer-envs.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"schema_version": 1, "peers": {}}\n', encoding="utf-8")
        result = self.run_audit("check", "dot_managed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "INFO: peer-env: win reachable; run ./assets/peer-env audit all dot_managed",
            result.stderr,
        )

    def test_template_config_renders_and_never_applies(self) -> None:
        (self.source / ".chezmoiignore.tmpl").write_text("{{ true }}\n", encoding="utf-8")
        result = self.run_audit("check", ".chezmoiignore.tmpl")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = _read_calls(self.call_log)
        self.assertTrue(any("execute-template" in call for call in calls))
        self.assertTrue(any("doctor" in call for call in calls))
        self.assertFalse(any("apply" in call for call in calls))
        self.assertIn("INFO: Template renders OK", result.stderr)

    def test_advisory_output_is_logged_and_per_check_strict_wins(self) -> None:
        script = self.repo / "assets" / "fixture.sh"
        script.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        write_executable(
            self.fixture.fake_bin / "shellcheck",
            "#!/bin/sh\nprintf '%s\\n' 'fixture shellcheck finding' >&2\nexit 3\n",
        )
        result = self.run_audit("check", "assets/fixture.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("INFO: SHELLCHECK found issues (advisory)", result.stderr)
        logs = list((self.fixture.root / "audit logs").glob("SHELLCHECK.*.log"))
        self.assertEqual(len(logs), 1)
        self.assertIn("fixture shellcheck finding", logs[0].read_text(encoding="utf-8"))

        strict_env = dict(self.env)
        strict_env["CZ_AUDIT_STRICT_SHELLCHECK"] = "1"
        strict = self.run_audit("check", "assets/fixture.sh", env=strict_env)
        self.assertEqual(strict.returncode, 3)
        self.assertIn("fixture shellcheck finding", strict.stderr)

        override_env = dict(strict_env)
        override_env.update({"CZ_AUDIT_STRICT": "1", "CZ_AUDIT_STRICT_SHELLCHECK": "0"})
        overridden = self.run_audit("check", "assets/fixture.sh", env=override_env)
        self.assertEqual(overridden.returncode, 0, overridden.stderr)

    def test_required_powershell_parser_fails_when_unavailable(self) -> None:
        hook = self.repo / ".chezmoiscripts" / "hook.ps1"
        hook.parent.mkdir()
        hook.write_text("Write-Output 'ok'\n", encoding="utf-8")
        tools = self.fixture.root / "required-tools"
        tools.mkdir()
        for command in ("cp", "dirname", "grep", "mkdir", "mktemp", "rm", "tr"):
            resolved = shutil.which(command)
            if resolved is None:
                self.fail(f"required fixture command is unavailable: {command}")
            (tools / command).symlink_to(resolved)
        grep_command = os.readlink(tools / "grep")
        write_executable(
            self.fixture.fake_bin / "grep",
            "#!/bin/sh\n"
            "case \"$*\" in\n"
            "  *'/proc/sys/kernel/osrelease'*) exit 1 ;;\n"
            "esac\n"
            f"exec {shlex.quote(grep_command)} \"$@\"\n",
        )
        unavailable_env = dict(self.env)
        write_executable(self.fixture.fake_bin / "grep", "#!/bin/sh\nexit 1\n")
        unavailable_env["PATH"] = f"{self.fixture.fake_bin}{os.pathsep}{tools}"
        result = self.run_audit("check", ".chezmoiscripts/hook.ps1", env=unavailable_env)
        self.assertEqual(result.returncode, 127)
        self.assertIn("pwsh and docker/podman are unavailable", result.stderr)

    def test_explicit_and_auto_detected_source_directories_prefix_calls(self) -> None:
        explicit = self.run_audit("classify", "docs/guide.md")
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        self.assertIn("INFO: CHEZMOI_SOURCE_DIR override:", explicit.stderr)
        self.assertTrue(all(call[:2] == ["--source", str(self.source)] for call in _read_calls(self.call_log)))

        self.call_log.unlink()
        configured = self.fixture.root / "configured source"
        configured.mkdir()
        auto_env = dict(self.env)
        auto_env.pop("CHEZMOI_SOURCE_DIR")
        auto_env["AUDIT_SOURCE_DIR"] = str(configured)
        auto = self.run_audit("classify", "docs/guide.md", env=auto_env)
        self.assertEqual(auto.returncode, 0, auto.stderr)
        resolved_repo = str(self.repo.resolve())
        self.assertIn(f"INFO: CHEZMOI_SOURCE_DIR auto-detected: {resolved_repo}", auto.stderr)
        calls = _read_calls(self.call_log)
        self.assertNotIn("--source", calls[0])
        self.assertTrue(all(call[:2] == ["--source", resolved_repo] for call in calls[1:]))


class CzAuditParserSelectionTests(CzAuditFixture, unittest.TestCase):
    run_audit = CzAuditPosixTests.run_audit

    def test_wsl_host_launch_probe_and_parser_failure_do_not_mask_each_other(self) -> None:
        audit = self.repo / "assets/cz-audit.sh"
        audit.write_text(audit.read_text().replace(
            '[[ -r /proc/sys/kernel/osrelease ]] || return 1', ':', 1
        ))
        hook = self.repo / ".chezmoiscripts/hook.ps1"
        hook.parent.mkdir()
        hook.write_text("Write-Output 'fixture'\n", encoding="utf-8")
        tools = self.fixture.root / "parser-tools"
        tools.mkdir()
        for command in ("cat", "cp", "dirname", "mkdir", "mktemp", "rm", "tr"):
            resolved = shutil.which(command)
            self.assertIsNotNone(resolved, command)
            (tools / command).symlink_to(resolved)
        host = self.fixture.fake_bin / "pwsh.exe"
        real_grep = shutil.which("grep")
        self.assertIsNotNone(real_grep)
        write_executable(self.fixture.fake_bin / "grep", '#!/bin/sh\n'
                         '[ "$*" != "-qi microsoft /proc/sys/kernel/osrelease" ] || exit 0\n'
                         f'exec {shlex.quote(real_grep)} "$@"\n')
        write_executable(
            self.fixture.fake_bin / "timeout",
            '#!/bin/sh\n[ "$1" = 10 ] || exit 99\nshift\n'
            '[ "$1" = "$AUDIT_HOST_PWSH" ] || exit 126\nexec "$@"\n',
        )
        write_executable(host, '#!/bin/sh\ncase "$*" in *"exit 0"*) exit "$AUDIT_HOST_RC";; esac\n'
                         'cat >"$AUDIT_PARSER_INPUT"\necho fixture-parser-diagnostic >&2\nexit "$AUDIT_PARSER_RC"\n')
        write_executable(
            self.fixture.fake_bin / "docker",
            '#!/bin/sh\n[ "$1" != image ] || exit 0\nprintf "%s\\n" "$@" >"$AUDIT_CONTAINER_CALL"\n'
            'cat >"$AUDIT_PARSER_INPUT"\necho fixture-parser-diagnostic >&2\nexit "$AUDIT_PARSER_RC"\n',
        )
        self.env.update({
            "PATH": f"{self.fixture.fake_bin}{os.pathsep}{tools}",
            "AUDIT_HOST_PWSH": str(host),
            "AUDIT_PARSER_INPUT": str(self.fixture.root / "parser-input"),
            "AUDIT_CONTAINER_CALL": str(self.fixture.root / "container-call"),
        })
        container_call = Path(self.env["AUDIT_CONTAINER_CALL"])
        for host_rc, parser_rc in ((126, 0), (126, 1), (0, 1)):
            with self.subTest(host_rc=host_rc, parser_rc=parser_rc):
                container_call.unlink(missing_ok=True)
                self.env.update(AUDIT_HOST_RC=str(host_rc), AUDIT_PARSER_RC=str(parser_rc))
                result = self.run_audit("check", ".chezmoiscripts/hook.ps1")
                self.assertEqual(result.returncode == 0, parser_rc == 0, result.stderr)
                self.assertEqual(container_call.exists(), host_rc != 0, result.stderr)
                self.assertEqual(Path(self.env["AUDIT_PARSER_INPUT"]).read_text(), hook.read_text())
                if parser_rc:
                    self.assertIn("fixture-parser-diagnostic", result.stderr)


class CzAuditPowerShellTests(CzAuditFixture, AnsibleAuditCases, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.backend = require_fixture_powershell(image=POWERSHELL_AUDIT_IMAGE)

    def run_audit(
        self, command: str, relsrc: str, *, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        child_env = dict(env or self.env)
        paths = ('AUDIT_CALL_LOG', 'AUDIT_SOURCE_DIR', 'AUDIT_TARGET_DIR',
                 'CHEZMOI_SOURCE_DIR', 'CZ_AUDIT_LOGDIR', 'HOME', 'TMPDIR',
                 'AUDIT_ANSIBLE_LOG', 'AUDIT_WRAPPER_LOG', 'AUDIT_TEMPLATE_FILE',
                 'AUDIT_SHELLCHECK_INPUT')
        return self.backend.run(
            self.fixture.root, cwd=self.repo, script=self.repo / 'assets/cz-audit.ps1',
            args=(command, relsrc), environ=child_env, path_keys=paths,
            env_keys=(*paths, 'AUDIT_MANAGED', 'AUDIT_TEMPLATE_OUTPUT',
                      'AUDIT_DOCTOR_OUTPUT', 'AUDIT_DOCTOR_RC', 'CZ_AUDIT_STRICT_CHEZMOI_DOCTOR',
                      'AUDIT_SYNTAX_RC', 'AUDIT_LINT_RC', 'CZ_AUDIT_STRICT',
                       'CZ_AUDIT_STRICT_ANSIBLE_LINT', 'AUDIT_TEMPLATE_RC',
                       'CZ_AUDIT_STRICT_SHELLCHECK', 'AUDIT_TEMPLATE_WARNING'),
        )

    def test_repo_shell_template_renders_before_syntax_and_lint(self) -> None:
        relsrc = 'private_dot_config/opencode/opencode-profile.sh.tmpl'
        source = self.source / relsrc
        source.parent.mkdir(parents=True)
        render = self.fixture.root / 'rendered input.sh'
        lint_input = self.fixture.root / 'shellcheck input.sh'
        self.env.update(AUDIT_TEMPLATE_FILE=str(render), AUDIT_SHELLCHECK_INPUT=str(lint_input))
        write_executable(
            self.fixture.fake_bin / 'shellcheck',
            '#!/bin/sh\ncp -- "$1" "$AUDIT_SHELLCHECK_INPUT"\n'
            'printf "%s\\n" "fixture shellcheck finding"\nexit "${AUDIT_LINT_RC:-0}"\n',
        )
        if os.name == 'nt':
            checker = self.fixture.fake_bin / 'shellcheck.py'
            checker.write_text(
                'import os, shutil, sys\n'
                'shutil.copyfile(sys.argv[1], os.environ["AUDIT_SHELLCHECK_INPUT"])\n'
                'print("fixture shellcheck finding")\n'
                'sys.exit(int(os.environ.get("AUDIT_LINT_RC", "0")))\n', encoding='utf-8',
            )
            checker.with_suffix('.cmd').write_text(
                f'@"{sys.executable}" "{checker}" %*\r\n@exit /b %ERRORLEVEL%\r\n', encoding='utf-8',
            )
        other = self.repo / '.cz-audit/other-owner'
        other.parent.mkdir()
        other.write_text('preserved', encoding='utf-8')
        invalid_raw = '{{- if and (eq .chezmoi.os "windows") true }}\n{{ end }}\n'
        valid_render = b'#!/bin/bash\nprintf executed > must-not-exist\n'
        cases = (
            (invalid_raw, valid_render, '0', '0', '0', '', True, True),
            (invalid_raw, valid_render, '0', '0', '0', 'if then', True, True),
            (invalid_raw, '#!/bin/bash\n# café\n:\n\n'.encode(), '0', '0', '0', '', True, True),
            (invalid_raw, b'#!/bin/bash\n:', '0', '0', '0', '', True, True),
            ('# {{ .value }}\n', b'if then\n', '0', '0', '0', '', False, False),
            (invalid_raw, b'if true; then\r\n:\r\nfi\r\n', '0', '0', '0', '', False, False),
            (invalid_raw, valid_render, '7', '0', '0', '', False, False),
            (invalid_raw, valid_render, '0', '3', '0', '', True, True),
            (invalid_raw, valid_render, '0', '3', '1', '', False, True),
        )
        for raw, rendered, render_rc, lint_rc, strict, warning, success, linted in cases:
            with self.subTest(render_rc=render_rc, lint_rc=lint_rc, strict=strict, rendered=rendered, warning=warning):
                source.write_bytes(raw.encode())
                render.write_bytes(rendered)
                self.call_log.unlink(missing_ok=True)
                lint_input.unlink(missing_ok=True)
                self.env.update(AUDIT_TEMPLATE_RC=render_rc, AUDIT_LINT_RC=lint_rc,
                                CZ_AUDIT_STRICT_SHELLCHECK=strict, AUDIT_TEMPLATE_WARNING=warning)
                result = self.run_audit('check', relsrc)
                self.assertEqual(result.returncode == 0, success, result.stderr)
                calls = _read_calls(self.call_log)
                renders = [call for call in calls if 'execute-template' in call]
                self.assertEqual(len(renders), 1, calls)
                self.assertEqual(renders[0][:2], ['--source', self.backend.path(self.fixture.root, self.source)])
                self.assertEqual(renders[0][3:5], ['-f', self.backend.path(self.fixture.root, source)])
                self.assertEqual(renders[0][-2], '--output')
                output_path = renders[0][-1]
                self.assertTrue(output_path.endswith('/rendered.sh') or output_path.endswith('\\rendered.sh'))
                self.assertFalse(any('apply' in call or 'diff' in call for call in calls))
                self.assertEqual(lint_input.exists(), linted)
                if linted:
                    self.assertEqual(lint_input.read_bytes(), rendered)
                if lint_rc == '3' and strict == '0':
                    log = self.fixture.root / 'audit logs/SHELLCHECK.private_dot_config_opencode_opencode-profile.sh.tmpl.log'
                    self.assertIn('fixture shellcheck finding', log.read_text(encoding='utf-8-sig'))
                self.assertEqual(source.read_bytes(), raw.encode())
                self.assertEqual(render.read_bytes(), rendered)
                self.assertEqual(list(other.parent.iterdir()), [other])
                self.assertEqual(other.read_text(encoding='utf-8'), 'preserved')
                self.assertFalse((self.repo / 'must-not-exist').exists())

        raw_script = self.repo / relsrc.removesuffix('.tmpl')
        raw_script.parent.mkdir(parents=True)
        raw_script.write_bytes(valid_render)
        self.call_log.unlink()
        self.env.update(AUDIT_TEMPLATE_RC='7', AUDIT_LINT_RC='0', CZ_AUDIT_STRICT_SHELLCHECK='0')
        result = self.run_audit('check', relsrc.removesuffix('.tmpl'))
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = _read_calls(self.call_log)
        self.assertFalse(any('execute-template' in call or 'apply' in call or 'diff' in call for call in calls))
        self.assertEqual(lint_input.read_bytes(), valid_render)
        self.assertEqual(raw_script.read_bytes(), valid_render)
        self.assertEqual(list(other.parent.iterdir()), [other])
        self.assertFalse((self.repo / 'must-not-exist').exists())

    def test_classification_normalization_matches_posix_contract(self) -> None:
        cases = {
            r".\docs\guide.md": "docs:docs/guide.md",
            r"\.chezmoi.toml.tmpl": "chezmoi-config:.chezmoi.toml.tmpl",
            r".chezmoiscripts\hook.ps1": "chezmoiscript:.chezmoiscripts/hook.ps1",
            "assets/tool.py": "assets:assets/tool.py",
            "README.md": "docs:README.md",
        }
        for relsrc, expected in cases.items():
            with self.subTest(relsrc=relsrc):
                result = self.run_audit("classify", relsrc)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), expected)

    def test_managed_check_uses_only_dry_run_apply(self) -> None:
        (self.source / "dot_managed").write_text("managed\n", encoding="utf-8")
        result = self.run_audit("check", "dot_managed")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = _read_calls(self.call_log)
        apply_calls = [call for call in calls if "apply" in call]
        self.assertEqual(len(apply_calls), 1)
        self.assertIn("--dry-run", apply_calls[0])
        self.assertEqual(len([call for call in calls if "diff" in call]), 1)

    def test_in_process_parser_reports_invalid_powershell(self) -> None:
        hook = self.repo / ".chezmoiscripts" / "hook.ps1"
        hook.parent.mkdir()
        hook.write_text("Write-Output 'unterminated\n", encoding="utf-8")
        result = self.run_audit("check", ".chezmoiscripts/hook.ps1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ERROR: .chezmoiscripts/hook.ps1", result.stderr)

    def test_doctor_advisory_logging_and_strict_failure(self) -> None:
        (self.source / ".chezmoiignore").write_text("fixture\n", encoding="utf-8")
        advisory_env = dict(self.env)
        advisory_env.update({"AUDIT_DOCTOR_OUTPUT": "fixture doctor warning", "AUDIT_DOCTOR_RC": "4"})
        result = self.run_audit("check", ".chezmoiignore", env=advisory_env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("INFO: CHEZMOI_DOCTOR found issues (advisory)", result.stderr)
        logs = list((self.fixture.root / "audit logs").glob("CHEZMOI_DOCTOR.*.log"))
        self.assertEqual(len(logs), 1)
        self.assertIn("fixture doctor warning", logs[0].read_text(encoding="utf-8-sig"))

        strict_env = dict(advisory_env)
        strict_env["CZ_AUDIT_STRICT_CHEZMOI_DOCTOR"] = "1"
        strict = self.run_audit("check", ".chezmoiignore", env=strict_env)
        self.assertNotEqual(strict.returncode, 0)
        self.assertIn("fixture doctor warning", strict.stderr)

    @unittest.skipUnless(os.name == 'nt', 'native Windows Python reminder invocation')
    def test_native_peer_reminders_are_executable_and_nonblocking(self) -> None:
        config = self.fixture.home / '.config/dotfiles/peer-envs.json'
        config.parent.mkdir(parents=True)
        config.write_text('{}', encoding='utf-8')
        helper = self.repo / "assets/peer 'fixture.py"
        helper.write_text(
            "import os,sys\nprint(os.environ.get('AUDIT_PEER_PAYLOAD', '{}'))\n"
            "sys.exit(int(os.environ.get('AUDIT_PEER_CODE', '0')))\n", encoding='utf-8')
        env = dict(self.env, CZ_AUDIT_PEER_ENV_CMD=str(helper))
        payload = {'schema_version': 1, 'peers': {
            'macos': {'platform': 'macos', 'status': 'reachable', 'restricted': True},
            'wsl2': {'platform': 'wsl2', 'status': 'auth-failed', 'restricted': None},
            'linux': {'platform': 'linux', 'status': 'reachable', 'restricted': False},
            'win': {'platform': 'windows', 'status': 'serve-missing', 'restricted': None}}}
        env['AUDIT_PEER_PAYLOAD'] = json.dumps(payload)
        result = self.run_audit('check', "assets/a 'quoted.py", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("'./assets/peer-env' audit all 'assets/a ''quoted.py'", result.stderr)
        self.assertIn("'./assets/peer-env' test all fast", result.stderr)
        self.assertIn('not verified on wsl2: peer unreachable', result.stderr)
        self.assertIn('not verified on windows: peer unreachable', result.stderr)
        self.assertIn('not verified on linux: peer unreachable (unrestricted key)', result.stderr)
        self.assertIn('run & ', result.stderr)

        for command, relsrc in [('classify', 'assets/tool.py'), ('dryrun-if-managed', 'assets/tool.py'),
                                ('check', 'docs/guide.md'), ('check', 'AGENTS.md'),
                                ('check', 'private_Library/file'), ('check', 'AppData/file')]:
            with self.subTest(command=command, relsrc=relsrc):
                silent = self.run_audit(command, relsrc, env=env)
                self.assertEqual(silent.returncode, 0, silent.stderr)
                self.assertNotIn('INFO: peer-env:', silent.stderr)
        for extension in ('.ps1', '.ps1.tmpl'):
            script = self.repo / ('assets/fixture' + extension)
            script.write_text("Write-Output 'fixture'\n", encoding='utf-8')
            silent = self.run_audit('check', 'assets/' + script.name, env=env)
            self.assertEqual(silent.returncode, 0, silent.stderr)
            self.assertNotIn('INFO: peer-env:', silent.stderr)

        disabled = self.run_audit('check', 'assets/tool.py', env=dict(env, CZ_AUDIT_PEER_ENV='0'))
        self.assertNotIn('INFO: peer-env:', disabled.stderr)
        for code, output, expected in [('3', json.dumps({'schema_version': 1, 'peers': {}}), 'no peer configured'),
                                       ('2', '{}', 'peer-env probe failed'),
                                       ('0', 'not json', 'peer-env probe failed'),
                                       ('0', '{"schema_version":1,"peers":[]}', 'peer-env probe failed')]:
            with self.subTest(code=code, output=output):
                failure = self.run_audit('check', 'assets/tool.py', env=dict(env, AUDIT_PEER_CODE=code, AUDIT_PEER_PAYLOAD=output))
                self.assertEqual(failure.returncode, 0, failure.stderr)
                self.assertIn(expected, failure.stderr)
        invalid = self.repo / '.chezmoiscripts/hook.ps1'
        invalid.parent.mkdir()
        invalid.write_text("'unterminated\n", encoding='utf-8')
        failed = self.run_audit('check', '.chezmoiscripts/hook.ps1', env=env)
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn('INFO: peer-env:', failed.stderr)
        config.unlink()
        silent = self.run_audit('check', 'assets/tool.py', env=env)
        self.assertNotIn('INFO: peer-env:', silent.stderr)


if __name__ == "__main__":
    unittest.main()
