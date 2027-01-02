from __future__ import annotations

import os
import base64
import fnmatch
import json
import re
import runpy
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support.fixtures import isolated_environment, init_git_repository, run_git, write_executable
from tests.support.opencode_compat_assets import ATTESTATION_SUPPORT, FILES as COMPAT_FILES
from tests.support.chezmoi_render import CHEZMOI, render_template


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = (
    REPO_ROOT
    / "private_Documents/development/container-dotfiles/devcontainers"
    / "gitlab.com/servers-homelab/homelab-IaC/dot_devcontainer"
)
COMMON = RUNTIME_DIR / "devcontainer-common.sh"
BBK_VERSION = re.search(r'^\s*fork_version="([^"]+)"$', COMMON.read_text(encoding="utf-8"), re.MULTILINE).group(1)
BBK_SHA = re.search(r'^\s*expected_sha="([0-9a-f]{64})"$', COMMON.read_text(encoding="utf-8"), re.MULTILINE).group(1)
BBK_MARKER = f".cache/dotfiles/better-beads-kanban-vsix/v{BBK_VERSION}.installed"
POST_CREATE = RUNTIME_DIR / "postCreate.sh"
POST_START = RUNTIME_DIR / "postStart.sh"
POST_ATTACH = RUNTIME_DIR / "postAttach.sh"
DEVCONTAINER_CONFIG = RUNTIME_DIR / "devcontainer.json.tmpl"
PROMPTFOO_SOURCE = RUNTIME_DIR.parent / "configs/promptfoo-runtime"
BASH = shutil.which("bash")
UNSLOP_SKILLS = (
    "unslop", "unslop-commit", "unslop-file", "unslop-file-voice",
    "unslop-help", "unslop-reasoning", "unslop-review",
)
CONTAINER_DOTFILES = REPO_ROOT / "private_Documents/development/container-dotfiles/dotfiles"
MANAGED_COMPAT_FILES = COMPAT_FILES + ATTESTATION_SUPPORT
NPM_PACKAGES = RUNTIME_DIR.parent / "configs/npm_packages.txt"
CONTAINER_INSTALLER = CONTAINER_DOTFILES / "install.sh.tmpl"


def synthetic_agent_key(comment: str = "bitbucket-avggeek-2019", seed: int = 1) -> str:
    kind = b"ssh-ed25519"
    blob = len(kind).to_bytes(4, "big") + kind + (32).to_bytes(4, "big") + bytes([seed]) * 32
    return "ssh-ed25519 " + base64.b64encode(blob).decode() + " " + comment


@unittest.skipUnless(os.name != "nt" and BASH, "POSIX bash is required")
class DevcontainerLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment_context = isolated_environment(prefix="devcontainer-lifecycle-")
        self.fixture = self.environment_context.__enter__()
        self.addCleanup(self.environment_context.__exit__, None, None, None)
        self.env = dict(self.fixture.env)

    def run_bash(
        self,
        script: str,
        *args: str,
        env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [BASH or "bash", "-c", script, "bash", *args],
            cwd=cwd or self.fixture.root,
            env=self.env if env is None else env,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def assert_success(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_opencode_materializes_compat_and_preserves_local_dependencies(self) -> None:
        source = self.fixture.root / "compat source"
        target = self.fixture.root / "compat target"
        state_dir = self.fixture.root / "compat state"
        for relative in MANAGED_COMPAT_FILES:
            destination = source / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(
                CONTAINER_DOTFILES / "private_dot_config/opencode" / relative,
                destination,
            )
        shutil.copytree(
            CONTAINER_DOTFILES / "private_dot_config/opencode/attestation",
            source / "attestation",
            dirs_exist_ok=True,
        )
        dependency = "compat/auth-choice/node_modules/fixture/index.js"
        source_dependency = source / dependency
        source_dependency.parent.mkdir(parents=True)
        source_dependency.write_bytes(b"source dependency\n")
        source_only = source / "compat/auth-choice/node_modules/source-only/index.js"
        source_only.parent.mkdir(parents=True)
        source_only.write_bytes(b"must not materialize\n")
        local_files = {
            dependency: b"target-local dependency\n",
            "compat/auth-choice/local-only.txt": b"unmanaged auth file\n",
            "compat/dcp-output/local-only.txt": b"unmanaged DCP file\n",
            "attestation/local-only.txt": b"unmanaged attestation file\n",
            "attestation/shared/local-only.txt": b"unmanaged shared file\n",
        }
        for relative, payload in local_files.items():
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(payload)
        script = (
            'set -e; source "$1"; '
            'materialize_opencode_managed_assets_from "$2" "$3" "$4"'
        )
        args = (str(COMMON), str(source), str(target), str(state_dir))
        env = dict(
            self.env,
            OPENCODE_MANAGED_BACKUP_ROOT=str(self.fixture.root / "compat backups"),
        )
        manifest_path = state_dir / "managed-assets.tsv"

        def materialize() -> bytes:
            self.assert_success(self.run_bash(script, *args, env=env))
            manifest = manifest_path.read_bytes()
            self.assertNotIn(b"node_modules", manifest)
            for relative, payload in local_files.items():
                self.assertEqual((target / relative).read_bytes(), payload)
            self.assertFalse((target / "compat/auth-choice/node_modules/source-only").exists())
            self.assertFalse((target / "attestation/sources.mjs").exists())
            return manifest

        manifest = materialize()
        self.assertEqual(
            {line[2:] for line in manifest.decode().splitlines() if line.startswith("f\t")},
            set(MANAGED_COMPAT_FILES),
        )
        self.assertEqual(
            {line[2:] for line in manifest.decode().splitlines() if line.startswith("d\t")},
            {ancestor.as_posix() for relative in MANAGED_COMPAT_FILES for ancestor in Path(relative).parents if ancestor.as_posix() != "."},
        )
        for relative in MANAGED_COMPAT_FILES:
            installed = target / relative
            self.assertTrue(installed.is_file(), relative)
            self.assertFalse(installed.is_symlink(), relative)
            self.assertEqual(installed.read_bytes(), (source / relative).read_bytes())
        self.assertEqual(materialize(), manifest)
        updated, stale = "compat/auth-choice/compat.mjs", "compat/auth-choice/auth/server.js"
        (source / updated).write_bytes(b"updated fixture\n")
        (source / stale).unlink()
        manifest = materialize()
        self.assertEqual((target / updated).read_bytes(), b"updated fixture\n")
        self.assertFalse((target / stale).exists())
        self.assertNotIn(f"f\t{stale}\n".encode(), manifest)
        self.assertEqual(materialize(), manifest)
        shutil.rmtree(source / "compat")
        shutil.rmtree(source / "attestation")
        self.assertEqual(materialize(), b"")
        for relative in MANAGED_COMPAT_FILES:
            self.assertFalse((target / relative).exists(), relative)
        self.assertEqual(materialize(), b"")

    def test_opencode_preserves_conflicting_attestation_directories(self) -> None:
        for relative in ("attestation", "attestation/shared"):
            for kind in ("symlink", "file"):
                with self.subTest(relative=relative, kind=kind):
                    case = self.fixture.root / f"conflict-{relative.replace('/', '-')}-{kind}"
                    source, target, foreign = case / "source", case / "target", case / "foreign"
                    for support in ATTESTATION_SUPPORT:
                        destination = source / support
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(CONTAINER_DOTFILES / "private_dot_config/opencode" / support, destination)
                    (source / "AGENTS.md").write_bytes(b"incoming agent instructions\n")
                    target.mkdir(parents=True)
                    (target / "AGENTS.md").write_bytes(b"existing agent instructions\n")
                    conflict = target / relative
                    conflict.parent.mkdir(parents=True, exist_ok=True)
                    foreign.mkdir()
                    witness = foreign / "keep.txt"
                    witness.write_bytes(b"unmanaged content\n")
                    if kind == "symlink":
                        conflict.symlink_to(foreign, target_is_directory=True)
                    else:
                        conflict.write_bytes(b"unmanaged file\n")
                    script = 'set -e; source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"'
                    args = (str(COMMON), str(source), str(target), str(case / "state"))
                    result = self.run_bash(script, *args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("attestation directory must be a real directory", result.stderr)
                    self.assertEqual((target / "AGENTS.md").read_bytes(), b"existing agent instructions\n")
                    self.assertEqual(witness.read_bytes(), b"unmanaged content\n")
                    if kind == "symlink":
                        self.assertTrue(conflict.is_symlink())
                        self.assertEqual(conflict.resolve(), foreign.resolve())
                    else:
                        self.assertEqual(conflict.read_bytes(), b"unmanaged file\n")
                    shutil.rmtree(source / "attestation")
                    self.assertNotEqual(self.run_bash(script, *args).returncode, 0)
                    self.assertEqual(witness.read_bytes(), b"unmanaged content\n")
                    if kind == "symlink":
                        self.assertTrue(conflict.is_symlink())
                    else:
                        self.assertEqual(conflict.read_bytes(), b"unmanaged file\n")

    def test_opencode_attestation_conflicts_block_stale_cleanup(self) -> None:
        for relative in ("attestation", "attestation/shared"):
            with self.subTest(relative=relative):
                case = self.fixture.root / relative.replace("/", "-")
                source, target, foreign = case / "source", case / "target", case / "foreign"
                for support in ATTESTATION_SUPPORT:
                    destination = source / support
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(CONTAINER_DOTFILES / "private_dot_config/opencode" / support, destination)
                script = 'set -e; source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"'
                args = (str(COMMON), str(source), str(target), str(case / "state"))
                self.assert_success(self.run_bash(script, *args))
                conflict = target / relative
                shutil.rmtree(conflict)
                foreign.mkdir()
                witnesses = ("approvals.mjs", "commands.mjs", "shared/records.mjs", "keep.txt")
                for name in witnesses:
                    destination = foreign / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(b"foreign content\n")
                conflict.symlink_to(foreign, target_is_directory=True)
                shutil.rmtree(source / "attestation")
                result = self.run_bash(script, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("attestation directory must be a real directory", result.stderr)
                self.assertTrue(conflict.is_symlink())
                for name in witnesses:
                    self.assertEqual((foreign / name).read_bytes(), b"foreign content\n")

    def run_claude_installer(
        self, *, conditional: bool = False, **overrides: str,
    ) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        calls_file = self.fixture.root / "claude-calls.jsonl"
        calls_file.write_text("", encoding="utf-8")
        program = f"#!{sys.executable}\n" + r'''
import json
import os
import sys
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["CLAUDE_CALLS"], "a", encoding="utf-8") as stream:
    stream.write(json.dumps([name, *args]) + "\n")

def fail_at(stage):
    if os.environ.get("FAIL_AT") == stage:
        sys.stderr.write("fixture failure: " + stage + "\n")
        sys.exit(42)

repo = "https://downloads.claude.ai/claude-code/apt/latest"
version = os.environ["CLAUDE_CODE_VERSION"]
if name == "sudo":
    if args == ["install", "-d", "-m", "0755", "/etc/apt/keyrings"]:
        fail_at("key-directory")
    elif args[0] == "tee":
        target = args[1]
        assert target in ("/etc/apt/keyrings/claude-code.asc", "/etc/apt/sources.list.d/claude-code.list")
        payload = sys.stdin.read()
        fail_at("key-write" if target.endswith(".asc") else "source-write")
        if target.endswith(".list"):
            assert payload == "deb [signed-by=/etc/apt/keyrings/claude-code.asc] " + repo + " latest main\n"
        (Path(os.environ["CLAUDE_FIXTURE_ROOT"]) / Path(target).name).write_text(payload)
    elif args == ["chmod", "0644", "/etc/apt/keyrings/claude-code.asc"]:
        fail_at("key-permissions")
    elif args == ["apt-get", "update"]:
        fail_at("apt-update")
    elif args == ["apt-get", "install", "-y", "claude-code=" + version + "-1"]:
        fail_at("apt-install")
    else:
        raise AssertionError(args)
elif name == "curl":
    assert args == ["-fsSL", "https://downloads.claude.ai/keys/claude-code.asc"]
    fail_at("key-download")
    print("fixture signing key")
elif name == "dpkg":
    assert args == ["--print-architecture"]
    fail_at("architecture")
    print(os.environ.get("ARCH", "arm64"))
elif name == "apt-cache":
    arch = os.environ.get("ARCH", "arm64")
    assert args == ["madison", "claude-code:" + arch]
    fail_at("apt-cache")
    versions = os.environ.get("APT_VERSIONS", "claude-code | " + version + "-1 | " + repo + " latest/main " + arch + " Packages")
    print(versions if os.environ.get("APT_INDEX_ARCH", arch) == arch else "")
elif name == "npm":
    if args == ["list", "-g", "@anthropic-ai/claude-code"]:
        sys.exit(0 if os.environ.get("NPM_PRESENT", "1") == "1" else 1)
    assert args == ["uninstall", "-g", "@anthropic-ai/claude-code"]
    assert "CI" not in os.environ
    fail_at("npm-uninstall")
elif name == "dpkg-query":
    assert args == ["-W", "-f=${Version}", "claude-code"]
    print(os.environ.get("INSTALLED_VERSION", version + "-1"))
    fail_at("package-verify")
elif name == "claude":
    assert args == ["--version"]
    print(os.environ.get("CLI_VERSION", version + " (Claude Code)"))
    fail_at("cli-verify")
else:
    raise AssertionError(name)
'''
        for name in ("sudo", "curl", "dpkg", "apt-cache", "npm", "dpkg-query", "claude"):
            write_executable(self.fixture.fake_bin / name, program)
        env = {
            **self.env, "CLAUDE_CODE_VERSION": "2.1.312", "CI": "1",
            "CLAUDE_CALLS": str(calls_file), "CLAUDE_FIXTURE_ROOT": str(self.fixture.root),
            **overrides,
        }
        invocation = "install_claude_code_apt_package"
        if conditional:
            invocation = 'if install_claude_code_apt_package; then exit 0; else exit 1; fi'
        result = self.run_bash(
            'source "$1"; '
            'command() { if [[ "${NO_NPM:-0}" == 1 && "$*" == "-v npm" ]]; then return 1; fi; builtin command "$@"; }; '
            + invocation,
            str(POST_CREATE), env=env,
        )
        calls = [json.loads(line) for line in calls_file.read_text().splitlines()]
        return result, calls

    def test_claude_apt_installer_checks_native_pin_before_npm_removal(self) -> None:
        for arch in ("arm64", "amd64"):
            for _ in range(2):
                with self.subTest(arch=arch):
                    result, calls = self.run_claude_installer(ARCH=arch)
                    self.assert_success(result)
                    ordered = [
                        ["sudo", "apt-get", "update"],
                        ["apt-cache", "madison", f"claude-code:{arch}"],
                        ["npm", "uninstall", "-g", "@anthropic-ai/claude-code"],
                        ["sudo", "apt-get", "install", "-y", "claude-code=2.1.312-1"],
                        ["dpkg-query", "-W", "-f=${Version}", "claude-code"],
                        ["claude", "--version"],
                    ]
                    self.assertEqual([call for call in calls if call in ordered], ordered)
                    self.assertIn("installed from Anthropic apt", result.stdout)

    def test_claude_apt_installer_rejects_invalid_version_before_mutation(self) -> None:
        for version in ("", "2.1", "2.1.312-1", "2.1.312;true", "2.1.312 extra", "02.1.312"):
            with self.subTest(version=version):
                result, calls = self.run_claude_installer(CLAUDE_CODE_VERSION=version)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ERROR: CLAUDE_CODE_VERSION", result.stderr)
                self.assertEqual(calls, [])

    def test_claude_apt_installer_preserves_npm_when_pin_is_unavailable(self) -> None:
        for versions in ("", "claude-code | 2.1.3150-1 | fixture arm64 Packages",
                         "claude-code | 2.1.315-2 | fixture arm64 Packages",
                         "claude-code | 2.1.312-1 | fixture arm64 Packages"):
            with self.subTest(versions=versions):
                result, calls = self.run_claude_installer(
                    CLAUDE_CODE_VERSION="2.1.315", APT_VERSIONS=versions,
                )
                self.assertNotEqual(result.returncode, 0)
                for expected in ("2.1.315-1", "arm64", "https://downloads.claude.ai/claude-code/apt/latest", "Available"):
                    self.assertIn(expected, result.stderr)
                self.assertFalse(any(call[0] == "npm" or call[:3] == ["sudo", "apt-get", "install"] for call in calls))
                self.assertNotIn("installed from Anthropic apt", result.stdout)
        result, calls = self.run_claude_installer(ARCH="arm64", APT_INDEX_ARCH="amd64")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(["apt-cache", "madison", "claude-code:arm64"], calls)
        self.assertFalse(any(call[0] == "npm" or call[:3] == ["sudo", "apt-get", "install"] for call in calls))

    def test_claude_apt_installer_propagates_setup_and_lookup_failures(self) -> None:
        stages = ("architecture", "key-directory", "key-download", "key-write", "key-permissions",
                  "source-write", "apt-update", "apt-cache")
        for conditional in (False, True):
            for stage in stages:
                with self.subTest(conditional=conditional, stage=stage):
                    result, calls = self.run_claude_installer(conditional=conditional, FAIL_AT=stage)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(any(call[0] in ("npm", "dpkg-query", "claude") for call in calls))
                    self.assertNotIn(["sudo", "apt-get", "install", "-y", "claude-code=2.1.312-1"], calls)
                    if stage == "apt-cache":
                        self.assertIn("Could not query", result.stderr)
                        self.assertNotIn("is unavailable", result.stderr)
                    self.assertNotIn("installed from Anthropic apt", result.stdout)
        result, calls = self.run_claude_installer(ARCH="")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, [["dpkg", "--print-architecture"]])

    def test_claude_apt_installer_never_reports_failed_install_or_verification_as_success(self) -> None:
        for conditional in (False, True):
            for overrides in (
                {"FAIL_AT": "apt-install"}, {"FAIL_AT": "package-verify"}, {"FAIL_AT": "cli-verify"},
                {"INSTALLED_VERSION": "2.1.312-2"}, {"INSTALLED_VERSION": ""},
                {"CLI_VERSION": "2.1.3120 (Claude Code)"}, {"CLI_VERSION": "2.1.312-beta"}, {"CLI_VERSION": ""},
            ):
                with self.subTest(conditional=conditional, overrides=overrides):
                    result, calls = self.run_claude_installer(conditional=conditional, **overrides)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("installed from Anthropic apt", result.stdout)
                    if overrides.get("FAIL_AT") == "apt-install":
                        self.assertFalse(any(call[0] in ("dpkg-query", "claude") for call in calls))

    def test_claude_apt_installer_handles_absent_npm_and_warns_on_cleanup_failure(self) -> None:
        for overrides in ({"NPM_PRESENT": "0"}, {"NO_NPM": "1"}, {"FAIL_AT": "npm-uninstall"}):
            with self.subTest(overrides=overrides):
                result, calls = self.run_claude_installer(**overrides)
                self.assert_success(result)
                if "FAIL_AT" in overrides:
                    self.assertIn("WARN: npm uninstall", result.stderr)
                else:
                    self.assertNotIn(["npm", "uninstall", "-g", "@anthropic-ai/claude-code"], calls)

    def test_claude_renovate_extracts_only_installable_debian_revisions(self) -> None:
        load_json = runpy.run_path(str(REPO_ROOT / "assets/check-ai-tooling.py"))["load_json"]
        config = load_json(REPO_ROOT / "renovate.json5", jsonc=True)
        relative = DEVCONTAINER_CONFIG.relative_to(REPO_ROOT).as_posix()
        extracted = []
        for manager in config["customManagers"]:
            if not any(re.search(pattern[1:-1], relative) for pattern in manager["managerFilePatterns"]):
                continue
            for expression in manager["matchStrings"]:
                expression = re.sub(r"\(\?<([A-Za-z_]+)>", r"(?P<\1>", expression)
                for match in re.finditer(expression, DEVCONTAINER_CONFIG.read_text()):
                    if match.groupdict().get("depName") in ("claude-code", "@anthropic-ai/claude-code"):
                        extracted.append(match.groupdict())
        self.assertEqual(len(extracted), 1)
        dependency = extracted[0]
        self.assertEqual(dependency["datasource"], "deb")
        self.assertEqual(dependency["depName"], "claude-code")
        version = dependency["currentValue"]
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        expression = re.sub(r"\(\?<([A-Za-z_]+)>", r"(?P<\1>", dependency["extractVersion"])
        self.assertEqual(re.fullmatch(expression, version + "-1").group("version"), version)
        for invalid in (version, version + "-2", version + "-10", version + "-1extra", "v" + version + "-1"):
            self.assertIsNone(re.fullmatch(expression, invalid), invalid)

    def test_claude_renovate_policy_is_scoped_and_retains_patch_automerge(self) -> None:
        load_json = runpy.run_path(str(REPO_ROOT / "assets/check-ai-tooling.py"))["load_json"]
        config = load_json(REPO_ROOT / "renovate.json5", jsonc=True)
        relative = DEVCONTAINER_CONFIG.relative_to(REPO_ROOT).as_posix()

        def effective_policy(dep_name: str, datasource: str, update_type: str, file_name: str = relative) -> dict:
            selectors = {"matchManagers": "custom.regex", "matchDepNames": dep_name,
                         "matchDatasources": datasource, "matchUpdateTypes": update_type, "matchFileNames": file_name}
            effective = {key: value for key, value in config.items() if key != "packageRules"}
            for rule in config["packageRules"]:
                self.assertFalse({key for key in rule if key.startswith("match")} - selectors.keys())
                if all(key not in rule or any(
                    re.search(pattern[1:-1], value) if pattern.startswith("/") and pattern.endswith("/")
                    else fnmatch.fnmatchcase(value, pattern) for pattern in rule[key]
                ) for key, value in selectors.items()):
                    effective.update(rule)
            return effective

        for update_type in ("patch", "minor", "major"):
            policy = effective_policy("claude-code", "deb", update_type)
            self.assertEqual(policy["registryUrls"], ["https://downloads.claude.ai/claude-code/apt/latest?suite=latest&components=main&binaryArch=arm64"])
            self.assertEqual(policy["versioning"], "semver")
            self.assertEqual(policy["minimumReleaseAgeBehaviour"], "timestamp-optional")
            self.assertEqual(policy["minimumReleaseAge"], "7 days")
            self.assertEqual(policy["automerge"], update_type == "patch")
            self.assertIsNone(policy.get("groupName"))
            if update_type == "patch":
                self.assertEqual(policy["automergeType"], "pr")
                self.assertTrue(policy["platformAutomerge"])
            uv_policy = effective_policy("uv", "pypi", update_type)
            self.assertEqual(uv_policy["groupName"], f"fast moving tools ({update_type})")
            self.assertNotIn("minimumReleaseAgeBehaviour", uv_policy)
            self.assertEqual(uv_policy["minimumReleaseAge"], "7 days")
        for dep_name, datasource, file_name in (("claude-code", "npm", relative),
                                                ("claude-code", "deb", "unrelated.json"),
                                                ("other", "deb", relative)):
            policy = effective_policy(dep_name, datasource, "patch", file_name)
            self.assertNotIn("registryUrls", policy)
            self.assertNotIn("minimumReleaseAgeBehaviour", policy)

    def generated_sset(self) -> Path:
        result = self.run_bash('source "$1"; install_sset_helper', str(POST_START))
        self.assert_success(result)
        helper = self.fixture.home / ".local/bin/sset"
        self.assertNotIn("pkill -f", helper.read_text())
        return helper

    def agent_fixture(self, platform: str = "wsl2") -> tuple[Path, dict[str, str]]:
        if not shutil.which("ssh") or not shutil.which("ssh-keygen"):
            self.skipTest("OpenSSH config evaluation and public-key validation are required")
        real_ssh = shutil.which("ssh")
        if not real_ssh:
            self.skipTest("OpenSSH is required")
        write_executable(self.fixture.fake_bin / "ssh", f"#!{sys.executable}\n"
            "import os, sys\n"
            "args = sys.argv[1:]\n"
            "if '-F' not in args: args = ['-F', os.path.join(os.environ['HOME'], '.ssh/config')] + args\n"
            f"os.execv({real_ssh!r}, [{real_ssh!r}] + args)\n")
        directory = tempfile.TemporaryDirectory(prefix="container-agent-", dir=Path("/tmp").resolve())
        self.addCleanup(directory.cleanup)
        parent = Path(directory.name)
        sock = parent / "agent.sock"
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        listener.bind(str(sock))
        sock.chmod(0o600)
        npiperelay = write_executable(self.fixture.fake_bin / "npiperelay.exe", "#!/bin/sh\nexit 99\n")
        env = {**self.env, "SSH_AUTH_SOCK": str(sock), "WSL_NPIPERELAY_PATH": str(npiperelay),
               "AGENT_KEYS": "ssh-ed25519 AAAAFIXTURE root_terraform_ansible\n" + synthetic_agent_key(),
               "AGENT_PROBE_RC": "0", "AGENT_PROBE_STDOUT": "", "AGENT_PROBE_STDERR": ""}
        env.pop("ORBSTACK_HOST_SSH_AUTH_SOCK", None)
        if platform == "macos":
            env["ORBSTACK_HOST_SSH_AUTH_SOCK"] = str(sock)
        write_executable(self.fixture.fake_bin / "ssh-add", f"#!{sys.executable}\n"
            "import os, sys\n"
            "if sys.argv[1] == '-l':\n"
            "    assert os.environ['LC_ALL'] == 'C'\n"
            "    sys.stdout.write(os.environ['AGENT_PROBE_STDOUT'])\n"
            "    sys.stderr.write(os.environ['AGENT_PROBE_STDERR'])\n"
            "    sys.exit(int(os.environ['AGENT_PROBE_RC']))\n"
            "if os.environ['AGENT_PROBE_RC'] == '1': sys.exit(1)\n"
            "sys.stderr.write(os.environ.get('AGENT_LIST_STDERR', ''))\n"
            "print(os.environ['AGENT_KEYS'])\n"
            "sys.exit(int(os.environ.get('AGENT_LIST_RC', '0')))\n")
        write_executable(self.fixture.fake_bin / "timeout", '#!/bin/sh\nshift\nexec "$@"\n')
        write_executable(self.fixture.fake_bin / "sleep", "#!/bin/sh\nexit 0\n")
        write_executable(self.fixture.fake_bin / "socat", "#!/bin/sh\nexit 99\n")
        return sock, env

    def test_sset_consumes_host_socket_without_directory_or_process_mutation(self) -> None:
        helper = self.generated_sset()
        sock, env = self.agent_fixture()
        sock.parent.chmod(0o500)
        self.addCleanup(sock.parent.chmod, 0o700)
        forbidden = self.fixture.root / "mutations"
        for tool in ("pkill", "setsid", "nohup", "socat"):
            write_executable(self.fixture.fake_bin / tool,
                             f"#!/bin/sh\nprintf '%s\\n' '{tool}' >> '{forbidden}'\nexit 99\n")
        for tool in ("chmod", "mkdir", "rm"):
            executable = shutil.which(tool)
            write_executable(self.fixture.fake_bin / tool, f"#!/bin/sh\n"
                f"for arg do if [ \"$arg\" = '{sock.parent}' ] || [ \"$arg\" = '{sock}' ]; then "
                f"printf '%s\\n' '{tool}' >> '{forbidden}'; exit 99; fi; done\n"
                f'exec "{executable}" "$@"\n')
        original = sock.stat().st_ino
        result = self.run_bash('"$1"', str(helper), env=env)
        self.assert_success(result)
        self.assertEqual(sock.stat().st_ino, original)
        self.assertEqual(stat.S_IMODE(sock.parent.stat().st_mode), 0o500)
        self.assertFalse(forbidden.exists())
        self.assertIn("AAAAFIXTURE", (self.fixture.home / ".ssh/root_terraform_ansible.pub").read_text())

    def test_sset_readiness_classifies_empty_and_communication_failures_without_key_loss(self) -> None:
        helper = self.generated_sset()
        sock, env = self.agent_fixture()
        key_file = self.fixture.home / ".ssh/root_terraform_ansible.pub"
        key_file.parent.mkdir(parents=True)
        cases = ((0, "", "", True), (1, "The agent has no identities.\n", "", True),
                 (1, "", "communication with agent failed", False),
                 (1, "The agent has no identities.\n", "invalid format", False),
                 (1, "unexpected private output", "", False), (124, "", "", False))
        for rc, output, errors, healthy in cases:
            with self.subTest(rc=rc, output=output):
                key_file.write_text("existing-key\n")
                result = self.run_bash('"$1"', str(helper), env={**env, "AGENT_PROBE_RC": str(rc),
                    "AGENT_PROBE_STDOUT": output, "AGENT_PROBE_STDERR": errors})
                self.assertEqual(result.returncode == 0, healthy and rc == 0, result.stderr)
                self.assertNotIn("unexpected private output", result.stderr)
                self.assertNotIn("AAAAFIXTURE", result.stderr + result.stdout)
                if healthy and rc == 0:
                    self.assertIn("AAAAFIXTURE", key_file.read_text())
                    self.assertEqual(stat.S_IMODE(key_file.stat().st_mode), 0o600)
                else:
                    self.assertEqual(key_file.read_text(), "existing-key\n")
                    if healthy:
                        self.assertIn("has no keys", result.stderr)
                        self.assertNotIn("did not become ready", result.stderr)
                    else:
                        self.assertIn("host", result.stderr)
                self.assertTrue(sock.exists())

    def test_sset_macos_empty_agent_probe_remains_usable(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture("macos")
        result = self.run_bash('"$1"', str(helper), env={**env, "AGENT_PROBE_RC": "1",
            "AGENT_PROBE_STDOUT": "The agent has no identities.\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no keys", result.stderr)
        self.assertNotIn("did not become ready", result.stderr)

    def test_sset_git_selection_is_exact_order_independent_and_atomic(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture()
        expected = synthetic_agent_key()
        others = [synthetic_agent_key(f"other-{i}", i + 2) for i in range(6)]
        others += [synthetic_agent_key("bitbucket-avggeek-2019-decoy", 8),
                   "ssh-ed25519 AAAAFIXTURE terraform-ansible"]
        target = self.fixture.home / ".ssh/public_averagegeek_2019-ed25519.pub"
        for keys in (others + [expected], [expected] + list(reversed(others)),
                     others + [expected, expected]):
            with self.subTest(keys=keys):
                previous = target.stat().st_ino if target.exists() else None
                result = self.run_bash('"$1"', str(helper), env={**env, "AGENT_KEYS": "\n".join(keys)})
                self.assert_success(result)
                self.assertEqual(target.read_text(), expected + "\n")
                self.assertNotEqual(target.stat().st_ino, previous)
                self.assertNotIn(expected.split()[1], result.stdout + result.stderr)
                self.assertIn("terraform-ansible", (target.parent / "root_terraform_ansible.pub").read_text())
        for relpath, mode in (("", 0o700), ("config.d", 0o700), ("config", 0o600),
                              ("config.d/dotfiles-git.conf", 0o600), (target.name, 0o600)):
            self.assertEqual(stat.S_IMODE((target.parent / relpath).stat().st_mode), mode)
        self.assertEqual(list(target.parent.glob(".sset-*")), [])

    def test_sset_git_failures_preserve_selector_without_blocking_ansible(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture()
        target = self.fixture.home / ".ssh/public_averagegeek_2019-ed25519.pub"
        target.parent.mkdir()
        original = synthetic_agent_key() + "\n"
        failures = ("", synthetic_agent_key("prefix-bitbucket-avggeek-2019"),
                    synthetic_agent_key() + "\n" + synthetic_agent_key(seed=9),
                    "ssh-ed25519 invalid bitbucket-avggeek-2019",
                    "ssh-ed25519 " + base64.b64encode(b"\0\0\0\x0bssh-ed25519invalid").decode()
                    + " bitbucket-avggeek-2019")
        for keys in failures:
            with self.subTest(keys=keys):
                target.write_text(original)
                inode = target.stat().st_ino
                result = self.run_bash('"$1"', str(helper), env={**env, "AGENT_KEYS":
                    "ssh-ed25519 AAAAFIXTURE root_terraform_ansible\n" + keys})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(target.read_text(), original)
                self.assertEqual(target.stat().st_ino, inode)
                self.assertIn("exact comment", result.stderr)
                self.assertNotIn("AAAAFIXTURE", result.stderr + result.stdout)
                self.assertIn("AAAAFIXTURE", (target.parent / "root_terraform_ansible.pub").read_text())
        for rc in (1, 2, 124):
            with self.subTest(list_rc=rc):
                result = self.run_bash('"$1"', str(helper), env={**env, "AGENT_LIST_RC": str(rc),
                    "AGENT_LIST_STDERR": "PRIVATE-AGENT-DIAGNOSTIC"})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(target.read_text(), original)
                self.assertNotIn("PRIVATE-AGENT-DIAGNOSTIC", result.stderr + result.stdout)

    def test_sset_git_config_is_scoped_idempotent_and_detects_additive_identities(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture()
        config = self.fixture.home / ".ssh/config"
        config.parent.mkdir()
        unrelated = "Host example.test\n    User other\nHost github-balajidutt\n    User alternate\n"
        config.write_text(unrelated)
        self.assert_success(self.run_bash('"$1"', str(helper), env=env))
        installed = config.read_text()
        self.assertTrue(installed.endswith(unrelated))
        self.assert_success(self.run_bash('"$1"', str(helper), env=env))
        self.assertEqual(config.read_text(), installed)
        for host in ("gitlab", "gitlab.com", "github", "github.com", "example.test", "github-balajidutt", "bitbucket.org"):
            result = subprocess.run(["ssh", "-G", "-F", str(config), host], env=env,
                                    capture_output=True, text=True, check=False)
            self.assert_success(result)
            values = dict(line.split(" ", 1) for line in result.stdout.splitlines())
            if host in ("gitlab", "gitlab.com", "github", "github.com"):
                self.assertEqual(values["hostname"], host if "." in host else host + ".com")
                self.assertEqual(values["user"], "git")
                self.assertEqual(values["identitiesonly"], "yes")
                self.assertEqual(values["identityfile"], "~/.ssh/public_averagegeek_2019-ed25519.pub")
            else:
                self.assertNotIn("public_averagegeek", result.stdout)
                if host == "example.test":
                    self.assertEqual(values["user"], "other")
                if host == "github-balajidutt":
                    self.assertEqual(values["user"], "alternate")
        config.write_text(installed + "Host gitlab.com\n    IdentityFile /tmp/other.pub\n")
        result = self.run_bash('"$1"', str(helper), env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("conflicting SSH config", result.stderr)
        self.assertIn("IdentityFile /tmp/other.pub", config.read_text())

    def test_sset_git_config_installs_when_agent_empty_and_refuses_unsafe_paths(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture()
        ssh_dir = self.fixture.home / ".ssh"
        empty = self.run_bash('"$1"', str(helper), env={**env, "AGENT_PROBE_RC": "1",
            "AGENT_PROBE_STDOUT": "The agent has no identities.\n"})
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("IdentitiesOnly yes", (ssh_dir / "config.d/dotfiles-git.conf").read_text())
        protected = self.fixture.root / "protected"
        protected.write_text("untouched\n")
        for relpath in ("config", "public_averagegeek_2019-ed25519.pub", "root_terraform_ansible.pub",
                        "config.d/dotfiles-git.conf", "config.d", "."):
            with self.subTest(relpath=relpath):
                candidate = ssh_dir if relpath == "." else ssh_dir / relpath
                saved = self.fixture.root / "saved"
                if candidate.exists():
                    candidate.rename(saved)
                candidate.symlink_to(protected)
                result = self.run_bash('"$1"', str(helper), env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(protected.read_text(), "untouched\n")
                candidate.unlink()
                if saved.exists():
                    saved.rename(candidate)
        fragment = ssh_dir / "config.d/dotfiles-git.conf"
        fragment.write_text("unmanaged config\n")
        result = self.run_bash('"$1"', str(helper), env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(fragment.read_text(), "unmanaged config\n")

    def test_sset_selector_write_failures_are_independent_and_preserve_old_files(self) -> None:
        helper = self.generated_sset()
        _, env = self.agent_fixture()
        self.assert_success(self.run_bash('"$1"', str(helper), env=env))
        ssh_dir = self.fixture.home / ".ssh"
        (self.fixture.root / "sitecustomize.py").write_text(
            "import os\n"
            "original = os.replace\n"
            "def replace(source, destination, *args, **kwargs):\n"
            "    if str(destination).endswith(os.environ.get('FAIL_SELECTOR', 'never')):\n"
            "        raise OSError('simulated write failure')\n"
            "    return original(source, destination, *args, **kwargs)\n"
            "os.replace = replace\n")
        git = ssh_dir / "public_averagegeek_2019-ed25519.pub"
        ansible = ssh_dir / "root_terraform_ansible.pub"
        for failed, healthy in ((git, ansible), (ansible, git)):
            with self.subTest(failed=failed.name):
                old = failed.read_text()
                inode = failed.stat().st_ino
                healthy.write_text("stale\n")
                result = self.run_bash('"$1"', str(helper), env={**env,
                    "PYTHONPATH": str(self.fixture.root), "FAIL_SELECTOR": failed.name})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(failed.read_text(), old)
                self.assertEqual(failed.stat().st_ino, inode)
                self.assertNotEqual(healthy.read_text(), "stale\n")
                self.assertEqual(list(ssh_dir.glob(".sset-*")), [])
        git.unlink()
        os.mkfifo(git)
        result = self.run_bash('"$1"', str(helper), env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(stat.S_ISFIFO(git.lstat().st_mode))
        git.unlink()
        protected = self.fixture.root / "protected-key"
        protected.write_text("untouched\n")
        os.link(protected, git)
        result = self.run_bash('"$1"', str(helper), env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(protected.read_text(), "untouched\n")

    def test_lifecycle_scripts_are_source_safe_and_dispatchable(self) -> None:
        cases = (
            (POST_CREATE, "post_create", "postCreate.log"),
            (POST_START, "post_start", "postStart.log"),
            (POST_ATTACH, "post_attach", "postAttach.log"),
        )
        for source, prefix, log_name in cases:
            with self.subTest(source=source.name):
                log_path = self.fixture.root / log_name
                env = dict(self.env)
                env["LOG_FILE"] = str(log_path)
                result = self.run_bash(
                    r'''
before="$-"
source "$1"
after="$-"
[[ "$before" == "$after" ]] || exit 10
declare -F "${2}_main" "${2}_dispatch" >/dev/null || exit 11
eval "${2}_main() { printf '%s\\n' \"safe-dispatch:\$1\"; return 23; }"
set +e
"${2}_dispatch" "path with spaces"
rc=$?
set -e
[[ "$rc" -eq 23 ]] || exit 12
''',
                    str(source),
                    prefix,
                    env=env,
                )
                self.assert_success(result)
                self.assertIn("safe-dispatch:path with spaces", result.stdout)
                self.assertFalse(log_path.exists())

    def test_lifecycle_scripts_reject_a_failed_common_helper_source(self) -> None:
        for source in (POST_CREATE, POST_START, POST_ATTACH):
            with self.subTest(source=source.name):
                runtime = self.fixture.root / source.stem
                runtime.mkdir()
                copied = runtime / source.name
                shutil.copy2(source, copied)
                (runtime / "devcontainer-common.sh").write_text(
                    "return 31\n", encoding="utf-8"
                )
                sourced = self.run_bash(
                    'set +e; source "$1"; rc=$?; [[ "$rc" -eq 1 ]]', str(copied)
                )
                self.assert_success(sourced)
                self.assertIn("Failed to source shared devcontainer helper", sourced.stderr)
                direct = subprocess.run(
                    [BASH or "bash", str(copied)],
                    cwd=self.fixture.root,
                    env=self.env,
                    check=False,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                self.assertEqual(direct.returncode, 1, direct.stdout + direct.stderr)
                self.assertIn("Failed to source shared devcontainer helper", direct.stderr)

    def make_bbk_cli(self, *, modern: bool = False) -> Path:
        root = self.fixture.home / ".vscode-server"
        relative = (
            "cli/servers/Stable-test/server/bin/code-server" if modern
            else "bin/test/bin/code-server"
        )
        return write_executable(
            root / relative,
            "#!/usr/bin/env python3\n"
            "import os, pathlib, sys\n"
            "state = pathlib.Path(os.environ['BBK_STATE'])\n"
            "log = pathlib.Path(os.environ['BBK_CLI_LOG'])\n"
            "with log.open('a') as handle: handle.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "args = sys.argv[1:]\n"
            "if os.environ.get('BBK_BROKEN') == '1': raise SystemExit(2)\n"
            "installed = state.read_text().splitlines() if state.exists() else []\n"
            "if args[0] == '--list-extensions':\n"
            "    if os.environ.get('BBK_FAIL_LIST') == '1': raise SystemExit(2)\n"
            "    if os.environ.get('BBK_FAIL_LIST_AFTER_INSTALL') == '1' and "
            f"'balaji-dutt.better-beads-kanban@{BBK_VERSION}' in installed: raise SystemExit(2)\n"
            "    print('\\n'.join(installed))\n"
            "elif args[0] == '--uninstall-extension':\n"
            "    state.write_text('\\n'.join(line for line in installed "
            "if not line.startswith(args[1] + '@')) + '\\n')\n"
            "elif args[0] == '--install-extension':\n"
            "    if os.environ.get('BBK_FAIL_INSTALL') == '1': raise SystemExit(2)\n"
            "    state.write_text('\\n'.join(installed + "
            f"['balaji-dutt.better-beads-kanban@{BBK_VERSION}']) + '\\n')\n"
            "else: raise SystemExit(3)\n",
        )

    def bbk_env(self) -> dict[str, str]:
        env = dict(self.env)
        env.pop("VSCODE_AGENT_FOLDER", None)
        env.update({
            "BBK_STATE": str(self.fixture.root / "extensions.txt"),
            "BBK_CLI_LOG": str(self.fixture.root / "cli.log"),
            "LOG_FILE": str(self.fixture.root / "postAttach.log"),
        })
        return env

    def make_bbk_download_tools(self) -> None:
        write_executable(
            self.fixture.fake_bin / "curl",
            "#!/usr/bin/env python3\n"
            "import os, pathlib, sys\n"
            "with open(os.environ['BBK_CURL_LOG'], 'a') as handle: handle.write('called\\n')\n"
            "pathlib.Path(sys.argv[sys.argv.index('-o') + 1]).write_text("
            "os.environ.get('BBK_PAYLOAD', 'good'))\n",
        )
        write_executable(
            self.fixture.fake_bin / "sha256sum",
            "#!/usr/bin/env python3\n"
            "import pathlib, sys\n"
            "value = pathlib.Path(sys.argv[1]).read_text()\n"
            f"digest = '{BBK_SHA}' "
            "if value == 'good' else '0' * 64\n"
            "print(digest, sys.argv[1])\n",
        )

    def test_bbk_skips_without_server_even_with_code_on_path(self) -> None:
        write_executable(
            self.fixture.fake_bin / "code",
            "#!/bin/sh\nprintf 'bad code invoked' >&2\nexit 1\n",
        )
        env = self.bbk_env()
        result = self.run_bash('source "$1"; install_better_beads_kanban_vscode_extension',
                               str(COMMON), env=env)
        self.assert_success(result)
        self.assertIn("VS Code Server CLI not found", result.stdout)
        self.assertNotIn("bad code invoked", result.stderr)
        self.assertFalse((self.fixture.home / ".cache/dotfiles").exists())

    def test_bbk_skips_broken_server_without_mutation(self) -> None:
        self.make_bbk_cli(modern=True)
        env = self.bbk_env() | {"BBK_BROKEN": "1"}
        result = self.run_bash('source "$1"; install_better_beads_kanban_vscode_extension',
                               str(COMMON), env=env)
        self.assert_success(result)
        self.assertIn("Server CLI is not ready", result.stdout)
        self.assertFalse((self.fixture.home / ".cache/dotfiles").exists())
        self.assertEqual((self.fixture.root / "cli.log").read_text().splitlines(),
                         ["--list-extensions --show-versions"])

    def test_bbk_install_removes_conflicts_and_is_idempotent(self) -> None:
        self.make_bbk_cli(modern=True)
        self.make_bbk_download_tools()
        env = self.bbk_env() | {"BBK_CURL_LOG": str(self.fixture.root / "curl.log")}
        state = self.fixture.root / "extensions.txt"
        state.write_text("davidcforbes.beads-kanban@1.0\n"
                         "balaji-dutt.beads-kanban-bd-fixes@2.0\n")
        first = self.run_bash('source "$1"; install_better_beads_kanban_vscode_extension',
                              str(COMMON), env=env)
        second = self.run_bash('source "$1"; install_better_beads_kanban_vscode_extension',
                               str(COMMON), env=env)
        self.assert_success(first)
        self.assert_success(second)
        self.assertIn("Installed Better Beads Kanban VSIX", first.stdout)
        self.assertIn("already installed", second.stdout)
        self.assertEqual(state.read_text().strip(), f"balaji-dutt.better-beads-kanban@{BBK_VERSION}")
        self.assertEqual((self.fixture.home / BBK_MARKER).read_text().strip(), BBK_SHA)
        self.assertEqual((self.fixture.root / "curl.log").read_text().splitlines(), ["called"])
        calls = (self.fixture.root / "cli.log").read_text().splitlines()
        self.assertEqual(sum("--install-extension" in call for call in calls), 1)
        self.assertEqual(sum("--uninstall-extension" in call for call in calls), 4)

    def test_bbk_rejects_bad_checksum_and_attach_remains_nonblocking(self) -> None:
        self.make_bbk_cli()
        self.make_bbk_download_tools()
        env = self.bbk_env() | {"BBK_CURL_LOG": str(self.fixture.root / "curl.log"),
                                "BBK_PAYLOAD": "bad"}
        result = self.run_bash('bash "$1"', str(POST_ATTACH), env=env)
        self.assert_success(result)
        self.assertIn("checksum mismatch", result.stdout)
        self.assertIn("continuing attachment", result.stdout)
        self.assertFalse((self.fixture.root / "extensions.txt").exists())
        self.assertFalse((self.fixture.home / BBK_MARKER).exists())

    def test_bbk_failed_install_does_not_write_marker(self) -> None:
        self.make_bbk_cli()
        self.make_bbk_download_tools()
        env = self.bbk_env() | {"BBK_CURL_LOG": str(self.fixture.root / "curl.log"),
                                "BBK_FAIL_INSTALL": "1"}
        result = self.run_bash('bash "$1"', str(POST_ATTACH), env=env)
        self.assert_success(result)
        self.assertIn("continuing attachment", result.stdout)
        self.assertFalse((self.fixture.home / BBK_MARKER).exists())

    def test_bbk_failed_post_install_list_does_not_write_marker(self) -> None:
        self.make_bbk_cli()
        self.make_bbk_download_tools()
        env = self.bbk_env() | {"BBK_CURL_LOG": str(self.fixture.root / "curl.log"),
                                "BBK_FAIL_LIST_AFTER_INSTALL": "1"}
        result = self.run_bash('bash "$1"', str(POST_ATTACH), env=env)
        self.assert_success(result)
        self.assertIn("Failed listing VS Code extensions", result.stdout)
        self.assertIn("continuing attachment", result.stdout)
        self.assertFalse((self.fixture.home / BBK_MARKER).exists())

    def test_load_opencode_env_preserves_allexport_state(self) -> None:
        config_dir = self.fixture.home / ".config" / "opencode"
        config_dir.mkdir(parents=True)
        (config_dir / "opencode.env").write_text(
            "LIFECYCLE_EXPORTED=present\n", encoding="utf-8"
        )
        for initial, expected in (("set +a", "off"), ("set -a", "on")):
            with self.subTest(initial=expected):
                result = self.run_bash(
                    f'''
{initial}
source "$1"
load_opencode_env_file
case $- in *a*) state=on ;; *) state=off ;; esac
printf '%s:%s:%s\n' "$state" "$LIFECYCLE_EXPORTED" "$(printenv LIFECYCLE_EXPORTED)"
''',
                    str(COMMON),
                )
                self.assert_success(result)
                self.assertEqual(result.stdout.strip(), f"{expected}:present:present")

    def test_git_safe_directories_are_filtered_sorted_and_idempotent(self) -> None:
        workspace = self.fixture.root / "workspace with spaces"
        workspace.mkdir()
        safe_file = self.fixture.root / "persistent data" / "git" / "safe-dirs"
        safe_file.parent.mkdir(parents=True)
        subprocess.run(
            ["git", "config", "--file", str(safe_file), "--add", "safe.directory", "*"],
            check=True,
            env=self.env,
        )
        subprocess.run(
            [
                "git",
                "config",
                "--file",
                str(safe_file),
                "--add",
                "safe.directory",
                "/existing/path",
            ],
            check=True,
            env=self.env,
        )
        result = self.run_bash(
            'source "$1"; ensure_git_safe_directories "$2/" "$3"; cp "$3" "$4"; ensure_git_safe_directories "$2" "$3"; cmp -s "$3" "$4"',
            str(COMMON),
            str(workspace),
            str(safe_file),
            str(self.fixture.root / "first-safe-dirs"),
        )
        self.assert_success(result)
        values = subprocess.run(
            ["git", "config", "--file", str(safe_file), "--get-all", "safe.directory"],
            check=True,
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
        ).stdout.splitlines()
        self.assertEqual(
            values,
            sorted(
                {
                    "/existing/path",
                    str(workspace),
                    str(workspace / ".git"),
                    str(workspace / "worktrees" / "*"),
                }
            ),
        )

    def run_aoe_storage(self, legacy: Path, config: Path, prelude: str = "") -> subprocess.CompletedProcess[str]:
        return self.run_bash(
            'source "$1"; ' + prelude + '\nif initialize_agent_of_empires_storage "$2" "$3"; then exit 0; else exit $?; fi',
            str(COMMON), str(legacy), str(config),
        )

    def test_agent_of_empires_migration_and_state_survive_repeated_runs(self) -> None:
        legacy = self.fixture.root / "persistent data" / "agent-of-empires"
        config = self.fixture.home / ".config" / "agent-of-empires"
        legacy.mkdir(parents=True)
        config.mkdir(parents=True)
        (legacy / "profiles/default").mkdir(parents=True)
        (legacy / "profiles/default/sessions.json").write_text('{"sessions": []}\n')
        (legacy / ".hidden").write_text("hidden\n")
        (legacy / "state.toml").write_text("legacy\n")
        (legacy / "state.toml").chmod(0o600)
        (legacy / "profiles").chmod(0o700)
        outside = self.fixture.root / "outside"
        outside.write_text("never copy or modify\n")
        (legacy / "reference").symlink_to(outside)
        self.assert_success(self.run_aoe_storage(legacy, config))
        self.assertFalse(config.is_symlink())
        descriptor = os.open(config, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        os.close(descriptor)
        self.assertEqual((config / "profiles/default/sessions.json").read_bytes(), (legacy / "profiles/default/sessions.json").read_bytes())
        self.assertEqual((config / ".hidden").read_text(), "hidden\n")
        self.assertEqual(stat.S_IMODE((config / "profiles").stat().st_mode), 0o700)
        self.assertEqual(os.readlink(config / "reference"), str(outside))
        (config / "state.toml").write_text("new state\n")
        self.assert_success(self.run_aoe_storage(legacy, config))
        self.assertEqual((config / "state.toml").read_text(), "new state\n")
        self.assertEqual((legacy / "state.toml").read_text(), "legacy\n")
        self.assertEqual(outside.read_text(), "never copy or modify\n")
        self.assertEqual(stat.S_IMODE((config / "state.toml").stat().st_mode), 0o600)
        self.assertFalse((config / ".dotfiles-aoe-migration-pending").exists())

    def test_agent_of_empires_fresh_state_is_private_and_missing_only(self) -> None:
        legacy = self.fixture.root / "missing"
        config = self.fixture.root / "mounted"
        config.mkdir()
        self.assert_success(self.run_aoe_storage(legacy, config))
        self.assertEqual((config / "state.toml").read_text(), "has_seen_welcome = true\n")
        self.assertEqual(stat.S_IMODE((config / "state.toml").stat().st_mode), 0o600)
        (config / "state.toml").write_text("owned by AoE\n")
        self.assert_success(self.run_aoe_storage(legacy, config))
        self.assertEqual((config / "state.toml").read_text(), "owned by AoE\n")
        (config / "state.toml").unlink()
        self.assert_success(self.run_aoe_storage(legacy, config))
        self.assertEqual((config / "state.toml").read_text(), "has_seen_welcome = true\n")

    def test_agent_of_empires_rejects_ambiguous_or_unsafe_storage(self) -> None:
        for case in ("symlink-root", "file-root", "missing-root", "nonempty", "pending", "bad-marker", "symlink-marker", "symlink-legacy", "file-legacy", "special-file", "overlap", "reserved"):
            with self.subTest(case=case):
                base = self.fixture.root / case
                legacy, config = base / "legacy", base / "config"
                legacy.mkdir(parents=True)
                config.mkdir()
                (legacy / "state.toml").write_text("retain\n")
                if case == "symlink-root":
                    config.rmdir()
                    config.symlink_to(legacy)
                    with self.assertRaises(OSError):
                        os.open(config, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                elif case == "file-root":
                    config.rmdir()
                    config.write_text("keep\n")
                elif case == "missing-root":
                    config.rmdir()
                elif case in ("nonempty", "pending", "bad-marker"):
                    name = {"nonempty": "sessions.json", "pending": ".dotfiles-aoe-migration-pending", "bad-marker": ".dotfiles-aoe-storage-v1"}[case]
                    (config / name).write_text("keep\n")
                elif case == "symlink-marker":
                    (config / ".dotfiles-aoe-storage-v1").symlink_to(legacy / "state.toml")
                elif case == "symlink-legacy":
                    real = base / "real"
                    legacy.rename(real)
                    legacy.symlink_to(real)
                elif case == "file-legacy":
                    (legacy / "state.toml").unlink()
                    legacy.rmdir()
                    legacy.write_text("keep\n")
                elif case == "special-file":
                    os.mkfifo(legacy / "socket-like")
                elif case == "overlap":
                    config = legacy
                elif case == "reserved":
                    (legacy / ".dotfiles-aoe-storage.lock").write_text("keep\n")
                result = self.run_aoe_storage(legacy, config)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("ERROR: AoE storage", result.stderr)
                if legacy.is_dir():
                    self.assertEqual((legacy / "state.toml").read_text(), "retain\n")
                else:
                    self.assertEqual(legacy.read_text(), "keep\n")
                self.assertNotIn("retain\n", result.stderr)

    def test_agent_of_empires_copy_failure_and_corruption_remain_incomplete(self) -> None:
        for failure in ("copy", "verification", "state"):
            with self.subTest(failure=failure):
                base = self.fixture.root / failure
                legacy, config = base / "legacy", base / "config"
                legacy.mkdir(parents=True)
                config.mkdir()
                (legacy / "sessions.json").write_text("private sessions\n")
                injection = {
                    "copy": 'shutil.copy2=lambda *a, **kw: (_ for _ in ()).throw(OSError("private copy failure"))',
                    "verification": 'shutil.copy2=lambda src, dst, **kw: pathlib.Path(dst).write_text("corrupt")',
                    "state": 'original=os.open; os.open=lambda p, *a, **kw: (_ for _ in ()).throw(OSError("private state failure")) if str(p).endswith("state.toml") else original(p, *a, **kw)',
                }[failure]
                prelude = "python3() { command python3 -c 'import sys, shutil, pathlib, os; sys.argv=sys.argv[1:]; " + injection + "; exec(sys.stdin.read())' \"$@\"; }"
                result = self.run_aoe_storage(legacy, config, prelude)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("private", result.stderr)
                self.assertTrue((config / ".dotfiles-aoe-migration-pending").exists())
                self.assertFalse((config / ".dotfiles-aoe-storage-v1").exists())
                self.assertEqual((legacy / "sessions.json").read_text(), "private sessions\n")
                self.assertNotEqual(self.run_aoe_storage(legacy, config).returncode, 0)

    def test_agent_of_empires_concurrent_initialization_refuses_without_copy(self) -> None:
        import fcntl
        config = self.fixture.root / "mounted"
        config.mkdir()
        with (config / ".dotfiles-aoe-storage.lock").open("wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_aoe_storage(self.fixture.root / "missing", config)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([item.name for item in config.iterdir()], [".dotfiles-aoe-storage.lock"])

    def test_agent_of_empires_mount_and_ownership_precede_initialization(self) -> None:
        config = self.fixture.root / "mounted"
        config.mkdir()
        for failure in ("mount", "ownership", "none"):
            with self.subTest(failure=failure):
                result = self.run_bash(
                    '''source "$1"
sudo() { printf 'ownership\n'; [[ "$FAIL" != ownership ]]; }
initialize_agent_of_empires_storage() { printf 'initialize\n'; }
mountpoint() { printf 'mount\n'; [[ "$FAIL" != mount ]]; }
if ensure_agent_of_empires_storage "$2" "$3"; then exit 0; else exit $?; fi''',
                    str(COMMON), str(self.fixture.root / "missing"), str(config),
                    env={**self.env, "FAIL": failure},
                )
                expected = {"mount": ["mount"], "ownership": ["mount", "ownership"], "none": ["mount", "ownership", "initialize"]}[failure]
                self.assertEqual(result.stdout.splitlines(), expected)
                self.assertEqual(result.returncode == 0, failure == "none")
        result = self.run_bash(
            'source "$1"; if ensure_agent_of_empires_storage "$2" "$3"; then exit 0; else exit $?; fi',
            str(COMMON), str(self.fixture.root / "missing"), str(config),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rebuild", result.stderr)
        self.assertEqual(list(config.iterdir()), [])

    def test_agent_of_empires_lifecycle_failure_stops_conditional_phases(self) -> None:
        for source, phase in ((POST_CREATE, "post_create_persistence_phase"), (POST_START, "post_start_persistence_phase"), (POST_START, "post_start_runtime_configuration")):
            with self.subTest(phase=phase):
                result = self.run_bash(
                    '''source "$1"
step() { :; }; done_step() { :; }; mkdir() { :; }
ensure_claude_persistence_links() { :; }
install_claude_managed_asset_links() { :; }
register_claude_mcp_servers() { :; }
retire_mnemo_persistence_link() { :; }
ensure_agent_of_empires_storage() { return 42; }
ensure_opencode_persistence_links() { printf 'unexpected\n'; }
ensure_beads_persistence_mounts() { printf 'unexpected\n'; }
post_start_optional_integrations_phase() { printf 'unexpected\n'; }
post_start_materialization_phase() { printf 'unexpected\n'; }
if "$2" /fixture; then exit 0; else exit $?; fi''',
                    str(source), phase,
                )
                self.assertEqual(result.returncode, 42, result.stderr)
                self.assertNotIn("unexpected", result.stdout)

    @unittest.skipUnless(CHEZMOI, "chezmoi is required")
    def test_agent_of_empires_mount_is_shared_by_macos_and_wsl_renderings(self) -> None:
        def configure(data: dict[str, object]) -> None:
            data.update(CERTFILES_RAW="", CERTPATH="/fixture/keys")
        for platform in ("macos", "wsl2"):
            with self.subTest(platform=platform):
                text = render_template(str(DEVCONTAINER_CONFIG.relative_to(REPO_ROOT)), platform, configure)
                self.assertRegex(text, r'"source": "homelab-iac-aoe-data-volume",\s*"target": "/home/vscode/.config/agent-of-empires",\s*"type": "volume"')
                self.assertIn('"source": "homelab-iac-data-volume"', text)

    def test_opencode_links_migrate_partial_state_and_stale_nested_link(self) -> None:
        persistent = self.fixture.root / "persistent data" / "opencode"
        config_home = self.fixture.root / "xdg config"
        cache_home = self.fixture.root / "xdg cache"
        data_home = self.fixture.root / "xdg data"
        state_home = self.fixture.root / "xdg state"
        old_config = config_home / "opencode"
        old_config.mkdir(parents=True)
        (old_config / "legacy.json").write_text("legacy\n", encoding="utf-8")
        (persistent / "config").mkdir(parents=True)
        (persistent / "config" / "kept.json").write_text("kept\n", encoding="utf-8")
        os.symlink(persistent / "config", old_config / "config")
        (cache_home / "opencode").parent.mkdir(parents=True)
        (cache_home / "opencode").write_text("conflict\n", encoding="utf-8")

        result = self.run_bash(
            'source "$1"; ensure_opencode_persistence_links "$2" "$3" "$4" "$5" "$6"; ensure_opencode_persistence_links "$2" "$3" "$4" "$5" "$6"',
            str(COMMON),
            str(persistent),
            str(config_home),
            str(cache_home),
            str(data_home),
            str(state_home),
        )
        self.assert_success(result)
        expected_links = {
            config_home / "opencode": persistent / "config",
            cache_home / "opencode": persistent / "cache",
            data_home / "opencode": persistent / "share",
            state_home / "opencode": persistent / "state",
        }
        for link, target in expected_links.items():
            self.assertTrue(link.is_symlink(), link)
            self.assertEqual(os.readlink(link), str(target))
        self.assertEqual((persistent / "config" / "legacy.json").read_text(), "legacy\n")
        self.assertEqual((persistent / "config" / "kept.json").read_text(), "kept\n")
        self.assertFalse((persistent / "config" / "config").exists())

    def test_claude_links_migrate_config_and_home_file_idempotently(self) -> None:
        persistent = self.fixture.root / "persistent data" / "claude"
        config = self.fixture.home / ".claude"
        home_config = self.fixture.home / ".claude.json"
        config.mkdir()
        (config / "settings.json").write_text("{}\n", encoding="utf-8")
        home_config.write_text('{"theme":"dark"}\n', encoding="utf-8")
        result = self.run_bash(
            'source "$1"; ensure_claude_persistence_links "$2" "$3" "$4"; ensure_claude_persistence_links "$2" "$3" "$4"',
            str(COMMON),
            str(persistent),
            str(config),
            str(home_config),
        )
        self.assert_success(result)
        self.assertTrue(config.is_symlink())
        self.assertEqual(os.readlink(config), str(persistent / "config"))
        self.assertTrue(home_config.is_symlink())
        self.assertEqual(os.readlink(home_config), str(persistent / ".claude.json"))
        self.assertEqual((persistent / "config" / "settings.json").read_text(), "{}\n")

    def test_opencode_materialization_handles_conflicts_modes_stale_and_symlinks(self) -> None:
        source = self.fixture.root / "managed source"
        target = self.fixture.root / "managed target"
        state_dir = self.fixture.root / "managed state"
        backup = self.fixture.root / "backups"
        (source / "agents").mkdir(parents=True)
        (source / "AGENTS.md").write_text("managed\n", encoding="utf-8")
        executable = source / "agents" / "worker.sh"
        executable.write_text("#!/bin/sh\n", encoding="utf-8")
        executable.chmod(0o755)
        target.mkdir()
        (target / "AGENTS.md").mkdir()
        (target / "AGENTS.md" / "unmanaged").write_text("keep\n", encoding="utf-8")
        env = dict(self.env)
        env["OPENCODE_MANAGED_BACKUP_ROOT"] = str(backup)
        first = self.run_bash(
            'source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"',
            str(COMMON),
            str(source),
            str(target),
            str(state_dir),
            env=env,
        )
        self.assert_success(first)
        self.assertEqual((target / "AGENTS.md").read_text(), "managed\n")
        self.assertTrue(os.access(target / "agents" / "worker.sh", os.X_OK))
        self.assertEqual(len(list(backup.rglob("unmanaged"))), 1)

        executable.unlink()
        (source / "agents" / "replacement.md").write_text("replacement\n", encoding="utf-8")
        second = self.run_bash(
            'source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"',
            str(COMMON),
            str(source),
            str(target),
            str(state_dir),
            env=env,
        )
        self.assert_success(second)
        self.assertFalse((target / "agents" / "worker.sh").exists())
        self.assertTrue((target / "agents" / "replacement.md").is_file())
        os.symlink(source / "AGENTS.md", source / "tui.json")
        rejected = self.run_bash(
            'source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"',
            str(COMMON),
            str(source),
            str(target),
            str(state_dir),
            env=env,
        )
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("source symlinks are not supported", rejected.stderr)

    def test_claude_managed_directory_decodes_and_materializes_modes(self) -> None:
        source = self.fixture.root / "claude source"
        target = self.fixture.root / "claude target"
        source.mkdir()
        executable = source / "executable_hook.sh"
        executable.write_text("#!/bin/sh\n", encoding="utf-8")
        normal = source / "dot_config.json"
        normal.write_text("{}\n", encoding="utf-8")
        result = self.run_bash(
            'source "$1"; materialize_claude_managed_dir "$2" "$3"; materialize_claude_managed_dir "$2" "$3"',
            str(COMMON),
            str(source),
            str(target),
        )
        self.assert_success(result)
        self.assertTrue((target / "hook.sh").is_file())
        self.assertFalse((target / "hook.sh").is_symlink())
        self.assertEqual(stat.S_IMODE((target / "hook.sh").stat().st_mode), 0o755)
        self.assertTrue((target / ".config.json").is_symlink())
        self.assertEqual(os.readlink(target / ".config.json"), str(normal))

    def test_claude_installer_provisions_skills_and_preserves_local_content(self) -> None:
        for index, root in enumerate((REPO_ROOT, CONTAINER_DOTFILES)):
            with self.subTest(source=root):
                source = self.fixture.root / f"claude source {index}"
                home = self.fixture.root / f"claude home {index}"
                target = home / ".claude" / "skills"
                backup = self.fixture.root / f"claude backups {index}"
                for name in UNSLOP_SKILLS:
                    shutil.copytree(root / "dot_claude/skills" / name, source / "skills" / name)
                shutil.copy2(root / "dot_claude/settings-base.json", source / "settings-base.json")
                (target / "local-only").mkdir(parents=True)
                (target / "local-only/SKILL.md").write_text("local\n", encoding="utf-8")
                (target / "unslop-commit").mkdir()
                (target / "unslop-commit/SKILL.md").write_text("conflict\n", encoding="utf-8")
                env = dict(self.env, HOME=str(home), CLAUDE_MANAGED_BACKUP_ROOT=str(backup))
                script = '''
set -e
source "$1"
fixture_source="$2"
claude_managed_source_dir() { printf '%s\\n' "$fixture_source"; }
install_claude_managed_asset_links
install_claude_managed_asset_links
'''
                self.assert_success(self.run_bash(script, str(COMMON), str(source), env=env))
                settings_path = home / ".claude/settings.json"
                self.assertTrue(settings_path.is_file())
                self.assertFalse(settings_path.is_symlink())
                settings = json.loads(settings_path.read_text(encoding="utf-8"))
                self.assertIn("permissions", settings)
                self.assertIn("hooks", settings)
                self.assertFalse(settings["extraKnownMarketplaces"]["plannotator"]["autoUpdate"])
                self.assertFalse(target.is_symlink())
                for name in UNSLOP_SKILLS:
                    self.assertTrue((target / name).is_symlink())
                    self.assertEqual((target / name / "SKILL.md").read_bytes(),
                                     (source / "skills" / name / "SKILL.md").read_bytes())
                nested = Path("unslop-file/scripts/cli.py")
                self.assertEqual((target / nested).read_bytes(), (source / "skills" / nested).read_bytes())
                (source / "skills/unslop-commit/SKILL.md").write_text("updated\n", encoding="utf-8")
                self.assertEqual((target / "unslop-commit/SKILL.md").read_text(), "updated\n")
                self.assertEqual((target / "local-only/SKILL.md").read_text(), "local\n")
                backups = list(backup.rglob("SKILL.md"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_text(), "conflict\n")

    def test_claude_installer_keeps_skills_when_source_is_missing(self) -> None:
        skill = self.fixture.home / ".claude/skills/unslop-commit/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("keep\n", encoding="utf-8")
        result = self.run_bash(
            'set -e; source "$1"; claude_managed_source_dir() { return 1; }; install_claude_managed_asset_links',
            str(COMMON),
        )
        self.assert_success(result)
        self.assertIn("WARN: Claude managed source not found", result.stderr)
        self.assertEqual(skill.read_text(), "keep\n")

    def write_plannotator_stubs(self, installed: str | None, update_rc: int = 0) -> Path:
        home = self.fixture.home
        (home / ".config/dotfiles/versions").mkdir(parents=True)
        (home / ".config/dotfiles/versions/plannotator").write_text("0.27.22", encoding="utf-8")
        write_executable(home / ".local/bin/plannotator", "#!/bin/sh\necho 'plannotator 0.27.22'\n")
        state = self.fixture.root / "claude-plugin-version"
        if installed is not None:
            state.write_text(installed, encoding="utf-8")
        log = self.fixture.root / "claude.log"
        write_executable(self.fixture.fake_bin / "claude", f'''#!/usr/bin/env bash
state="{state}"
printf '%s\\n' "$*" >> "{log}"
case "$*" in
  "plugin marketplace list --json")
    echo '[{{"name": "plannotator", "ref": "v0.27.22"}}]' ;;
  "plugin list --json")
    if [[ -f "$state" ]]; then
      printf '[{{"id": "plannotator@plannotator", "version": "%s", "enabled": true}}]\\n' "$(<"$state")"
    else
      echo '[]'
    fi ;;
  "plugin marketplace update plannotator") ;;
  "plugin update plannotator@plannotator --scope user")
    [[ {update_rc} -eq 0 ]] || exit {update_rc}
    printf '0.27.22' > "$state" ;;
  "plugin install plannotator@plannotator --scope user")
    printf '0.27.22' > "$state" ;;
  *) exit 99 ;;
esac
''')
        return log

    def test_plannotator_sync_updates_a_stale_installed_plugin(self) -> None:
        log = self.write_plannotator_stubs("0.19.21")
        result = self.run_bash('source "$1"; sync_container_claude_plannotator', str(COMMON))
        self.assert_success(result)
        self.assertEqual(result.stderr, "")
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertIn("plugin marketplace update plannotator", calls)
        self.assertLess(
            calls.index("plugin marketplace update plannotator"),
            calls.index("plugin update plannotator@plannotator --scope user"),
        )
        self.assertNotIn("plugin install plannotator@plannotator --scope user", calls)

    def test_plannotator_sync_leaves_a_current_plugin_alone(self) -> None:
        log = self.write_plannotator_stubs("0.27.22")
        result = self.run_bash('source "$1"; sync_container_claude_plannotator', str(COMMON))
        self.assert_success(result)
        calls = log.read_text(encoding="utf-8").splitlines()
        self.assertFalse([call for call in calls if "update" in call or "install" in call], calls)

    def test_plannotator_sync_reports_a_failed_update(self) -> None:
        self.write_plannotator_stubs("0.19.21", update_rc=1)
        result = self.run_bash('source "$1"; sync_container_claude_plannotator', str(COMMON))
        self.assertEqual(result.returncode, 1)
        self.assertIn("WARN: Claude Plannotator plugin update failed.", result.stderr)

    def test_both_persistence_phases_install_claude_assets(self) -> None:
        for source, phase in ((POST_CREATE, "post_create_persistence_phase"),
                              (POST_START, "post_start_persistence_phase")):
            with self.subTest(source=source):
                result = self.run_bash(
                    'source "$1"; declare -f "$2"', str(source), phase,
                )
                self.assert_success(result)
                self.assertRegex(result.stdout, r"(?m)^\s*install_claude_managed_asset_links\s*;?$")

    def test_opencode_materializes_unslop_skills_and_preserves_local_content(self) -> None:
        source = self.fixture.root / "opencode source"
        target = self.fixture.root / "opencode target"
        state_dir = self.fixture.root / "opencode state"
        for name in UNSLOP_SKILLS:
            shutil.copytree(CONTAINER_DOTFILES / "private_dot_config/opencode/skills" / name,
                            source / "skills" / name)
        local_skill = target / "skills/local-only/SKILL.md"
        local_skill.parent.mkdir(parents=True)
        local_skill.write_text("local\n", encoding="utf-8")
        script = 'set -e; source "$1"; materialize_opencode_managed_assets_from "$2" "$3" "$4"'
        args = (str(COMMON), str(source), str(target), str(state_dir))
        self.assert_success(self.run_bash(script, *args))
        manifest = (state_dir / "managed-assets.tsv").read_bytes()
        self.assert_success(self.run_bash(script, *args))
        self.assertEqual((state_dir / "managed-assets.tsv").read_bytes(), manifest)
        for name in UNSLOP_SKILLS:
            installed = target / "skills" / name / "SKILL.md"
            self.assertFalse(installed.is_symlink())
            self.assertEqual(installed.read_bytes(), (source / "skills" / name / "SKILL.md").read_bytes())
        nested = Path("skills/unslop-file/scripts/cli.py")
        self.assertFalse((target / nested).is_symlink())
        self.assertEqual((target / nested).read_bytes(), (source / nested).read_bytes())
        (source / "skills/unslop-commit/SKILL.md").write_text("updated\n", encoding="utf-8")
        self.assert_success(self.run_bash(script, *args))
        self.assertEqual((target / "skills/unslop-commit/SKILL.md").read_text(), "updated\n")
        self.assertEqual(local_skill.read_text(), "local\n")

    def test_post_create_helpers_handle_git_env_profiles_and_mnemo(self) -> None:
        repository = init_git_repository(self.fixture.root / "seed repository", env=self.env)
        (repository / "tracked.txt").write_text("tracked\n", encoding="utf-8")
        run_git(repository, "add", "tracked.txt", env=self.env)
        run_git(repository, "commit", "-m", "seed", env=self.env)
        workspace = self.fixture.root / "workspace with spaces"
        workspace.mkdir()
        env_source = self.fixture.root / "opencode source.env"
        env_target = self.fixture.root / "persistent data" / "opencode.env"
        env_source.write_text("TOKEN=synthetic\nOPENCODE_PROFILE=new\n", encoding="utf-8")
        env_target.parent.mkdir(parents=True)
        env_target.write_text(
            'OLD=1\nOPENCODE_PROFILES="defaults work"\nOPENCODE_PROFILE=defaults\n',
            encoding="utf-8",
        )
        mnemo_target = self.fixture.root / "persistent data" / "mnemo"
        mnemo_link = self.fixture.home / ".mnemo"
        mnemo_target.mkdir(parents=True)
        os.symlink(mnemo_target, mnemo_link)
        result = self.run_bash(
            '''
source "$1"
bootstrap_local_git_metadata "$2" "$3"
install_opencode_env_file "$4" "$5"
retire_mnemo_persistence_link "$6" "$7"
retire_mnemo_persistence_link "$6" "$7"
[[ "$(trim_whitespace '  value  ')" == value ]]
[[ "$(npm_package_name_from_spec '@scope/pkg@1.2.3')" == '@scope/pkg' ]]
''',
            str(POST_CREATE),
            str(workspace),
            str(repository / ".git"),
            str(env_source),
            str(env_target),
            str(mnemo_link),
            str(mnemo_target),
        )
        self.assert_success(result)
        self.assertTrue((workspace / ".git" / "HEAD").is_file())
        self.assertIn('OPENCODE_PROFILES="defaults work"', env_target.read_text())
        self.assertIn("OPENCODE_PROFILE=defaults", env_target.read_text())
        self.assertNotIn("OPENCODE_PROFILE=new", env_target.read_text())
        self.assertEqual(stat.S_IMODE(env_target.stat().st_mode), 0o600)
        self.assertFalse(mnemo_link.exists())

    def homelab_npm_tool_specs(self) -> list[str]:
        entries = NPM_PACKAGES.read_text(encoding="utf-8").splitlines()
        specs = []
        for name in ("pnpm", "markdownlint-cli2"):
            matching = [entry for entry in entries if entry.split("@", 1)[0] == name]
            self.assertEqual(len(matching), 1, (name, matching))
            self.assertRegex(matching[0], rf"^{re.escape(name)}@\d+\.\d+\.\d+$")
            specs.append(matching[0])
        return specs

    def test_homelab_npm_tools_install_globally_without_script_approvals(self) -> None:
        specs = self.homelab_npm_tool_specs()
        npm_log = self.fixture.root / "npm-args.jsonl"
        write_executable(self.fixture.fake_bin / "npm", f"#!{sys.executable}\n"
                         "import json, os, sys\n"
                         "with open(os.environ['NPM_ARG_LOG'], 'a') as log:\n"
                         "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n")
        result = self.run_bash(
            'set -e; source "$1"; shift; for spec do install_global_npm_package "$spec"; done',
            str(POST_CREATE), *specs,
            env={**self.env, "NPM_ARG_LOG": str(npm_log)},
        )
        self.assert_success(result)
        self.assertEqual(
            [json.loads(line) for line in npm_log.read_text(encoding="utf-8").splitlines()],
            [["install", "-g", spec] for spec in specs],
        )

    def test_renovate_extracts_homelab_npm_tools(self) -> None:
        specs = self.homelab_npm_tool_specs()
        load_json = runpy.run_path(str(REPO_ROOT / "assets/check-ai-tooling.py"))["load_json"]
        config = load_json(REPO_ROOT / "renovate.json5", jsonc=True)
        relative = NPM_PACKAGES.relative_to(REPO_ROOT).as_posix()
        text = NPM_PACKAGES.read_text(encoding="utf-8")
        occurrences = []
        for manager in config["customManagers"]:
            if manager["customType"] != "regex" or not any(
                re.search(pattern[1:-1], relative) for pattern in manager["managerFilePatterns"]
            ):
                continue
            for expression in manager["matchStrings"]:
                pattern = re.sub(r"\(\?<([A-Za-z_]+)>", r"(?P<\1>", expression)
                for match in re.finditer(pattern, text):
                    if match.groupdict().get("depName") in ("pnpm", "markdownlint-cli2"):
                        occurrences.append((match.group("depName"), match.group("currentValue"),
                                            manager.get("datasourceTemplate")))
        self.assertCountEqual(occurrences, [(*spec.split("@"), "npm") for spec in specs])

    def test_global_npm_install_timing_preserves_failures(self) -> None:
        fake_bin = self.fixture.root / "fake bin"
        fake_bin.mkdir()
        npm_log = self.fixture.root / "npm-args.log"
        fake_npm = fake_bin / "npm"
        fake_npm.write_text(
            """#!/bin/sh
printf '%s\n' "$*" >>"$NPM_ARG_LOG"
case "$*" in
  *fail-package*) exit 37 ;;
esac
""",
            encoding="utf-8",
        )
        fake_npm.chmod(0o755)
        env = dict(self.env)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["NPM_ARG_LOG"] = str(npm_log)

        result = self.run_bash(
            r'''
source "$1"
install_global_npm_package '@opencode-ai/sdk@1.18.21'
set +e
install_global_npm_package 'fail-package@1.0.0'
rc=$?
set -e
[[ "$rc" -eq 37 ]]
''',
            str(POST_CREATE),
            env=env,
        )
        self.assert_success(result)
        self.assertEqual(
            npm_log.read_text(encoding="utf-8").splitlines(),
            [
                "install -g @opencode-ai/sdk@1.18.21",
                "install -g fail-package@1.0.0",
            ],
        )
        self.assertRegex(
            result.stdout,
            r"\[npm\] finish package=fail-package@1\.0\.0 status=37 elapsed_seconds=\d+",
        )

    def test_prepare_npm_cache_honors_override_and_is_idempotent(self) -> None:
        cache_dir = self.fixture.root / "persistent data" / "npm cache"
        env = dict(self.env)
        env["npm_config_cache"] = str(cache_dir)
        result = self.run_bash(
            r'''
source "$1"
prepare_npm_cache
prepare_npm_cache
printf '%s\n' "$npm_config_cache"
''',
            str(POST_CREATE),
            env=env,
        )
        self.assert_success(result)
        self.assertEqual(result.stdout.strip(), str(cache_dir))
        self.assertTrue(cache_dir.is_dir())
        self.assertEqual(stat.S_IMODE(cache_dir.stat().st_mode), 0o700)

    def test_promptfoo_runtime_install_uses_lockfile_and_omits_optional(self) -> None:
        fake_bin = self.fixture.root / "fake bin"
        fake_bin.mkdir()
        source_dir = self.fixture.root / "runtime source"
        runtime_dir = self.fixture.root / "runtime target"
        source_dir.mkdir()
        (source_dir / "package.json").write_text('{"private":true}\n', encoding="utf-8")
        (source_dir / "package-lock.json").write_text(
            """{
  "lockfileVersion": 3,
  "packages": {
    "node_modules/@libsql/linux-arm64-gnu": {
      "version": "0.5.29",
      "optional": true
    },
    "node_modules/@libsql/linux-x64-gnu": {
      "version": "0.5.29",
      "optional": true
    }
  }
}
""",
            encoding="utf-8",
        )
        npm_log = self.fixture.root / "npm.log"
        (fake_bin / "npm").write_text(
            """#!/bin/sh
printf 'cwd=%s args=%s CI=%s\n' "$PWD" "$*" "${CI-unset}" >>"$NPM_LOG"
""",
            encoding="utf-8",
        )
        (fake_bin / "npm").chmod(0o755)
        env = dict(self.env)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["NPM_LOG"] = str(npm_log)
        env["CI"] = "1"

        result = self.run_bash(
            r'''
source "$1"
install_promptfoo_runtime "$2" "$3"
''',
            str(POST_CREATE),
            str(source_dir),
            str(runtime_dir),
            env=env,
        )
        self.assert_success(result)
        self.assertEqual(
            (runtime_dir / "package.json").read_text(encoding="utf-8"),
            '{"private":true}\n',
        )
        self.assertEqual(
            (runtime_dir / "package-lock.json").read_text(encoding="utf-8"),
            (source_dir / "package-lock.json").read_text(encoding="utf-8"),
        )
        self.assertEqual(stat.S_IMODE(runtime_dir.stat().st_mode), 0o700)
        npm_lines = npm_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(npm_lines), 2)
        self.assertEqual(
            npm_lines[0],
            f"cwd={runtime_dir} args=ci --omit=optional --timing CI=unset",
        )
        self.assertRegex(
            npm_lines[1],
            rf"^cwd={re.escape(str(runtime_dir))} args=install --no-save "
            r"--omit=optional @libsql/linux-(?:arm64|x64)-gnu@0\.5\.29 CI=unset$",
        )
        self.assertNotIn("--allow-scripts", "\n".join(npm_lines))
        self.assertRegex(
            result.stdout,
            r"\[npm\] finish package=promptfoo-runtime status=0 elapsed_seconds=\d+",
        )

    def test_promptfoo_runtime_is_a_required_independent_phase(self) -> None:
        post_create = POST_CREATE.read_text(encoding="utf-8")
        global_step = 'step "Install global npm packages from '
        runtime_step = 'step "Install lockfile-backed Promptfoo runtime"'

        self.assertIn(
            'source_dir="${1:-/tmp/host-homelab-configs/promptfoo-runtime}"',
            post_create,
        )
        self.assertNotIn("npm_package_belongs_to_promptfoo_runtime", post_create)
        self.assertNotIn("promptfoo_runtime_requested", post_create)
        self.assertLess(post_create.index(global_step), post_create.index(runtime_step))
        runtime_phase = post_create[post_create.index(runtime_step) :]
        self.assertIn("install_promptfoo_runtime\n", runtime_phase)
        self.assertIn("verify_promptfoo_runtime\n", runtime_phase)

    def test_promptfoo_runtime_source_is_delivered_by_configs_mount(self) -> None:
        devcontainer = DEVCONTAINER_CONFIG.read_text(encoding="utf-8")
        mount = (
            "source=${localEnv:HOME}/Documents/development/dotfiles/"
            "private_Documents/development/container-dotfiles/devcontainers/"
            "gitlab.com/servers-homelab/homelab-IaC/configs,"
            "target=/tmp/host-homelab-configs,type=bind,readonly"
        )

        self.assertIn(mount, devcontainer)
        self.assertTrue((PROMPTFOO_SOURCE / "package.json").is_file())
        self.assertTrue((PROMPTFOO_SOURCE / "package-lock.json").is_file())

    def write_git_mkver(self, version: str) -> None:
        write_executable(
            self.fixture.fake_bin / "git-mkver",
            f"#!/bin/sh\nprintf 'git-mkver - v%s\\n' '{version}'\nexit 1\n",
        )

    def run_git_mkver_installer(
        self, *, unpacks: str | None, version: str | None = None
    ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
        source = CONTAINER_INSTALLER.read_text(encoding="utf-8")
        start = source.index("git_mkver_cli_version() {")
        functions = source[start : source.index("install_git_mkver_gh || echo", start)]
        log = self.fixture.root / "installer.log"
        log.write_text("", encoding="utf-8")
        write_executable(self.fixture.fake_bin / "mkver", "#!/bin/sh\nexit 1\n")
        env = dict(self.env)
        env.pop("GIT_MKVER_VERSION", None)
        if version is not None:
            env["GIT_MKVER_VERSION"] = version
        env["INSTALLER_LOG"] = str(log)
        env["FAKE_GIT_MKVER"] = str(self.fixture.fake_bin / "git-mkver")
        env["UNPACKS"] = unpacks or ""
        result = self.run_bash(
            """set -euo pipefail
need_cmd() { command -v "$1" >/dev/null 2>&1; }
uname() { echo x86_64; }
curl() {
  printf 'curl %s\\n' "$*" >>"$INSTALLER_LOG"
  case "$*" in *api.github.com*) echo '{"tag_name":"v9.9.9"}'; return ;; esac
  [ -n "$UNPACKS" ]
}
jq() { cat >/dev/null; echo v9.9.9; }
as_root() {
  printf 'root %s\\n' "$*" >>"$INSTALLER_LOG"
  case "$*" in
    "tar "*)
      [ -n "$UNPACKS" ] || return 1
      printf '#!/bin/sh\\necho "git-mkver - v%s"\\nexit 1\\n' "$UNPACKS" >"$FAKE_GIT_MKVER"
      chmod 0755 "$FAKE_GIT_MKVER" ;;
  esac
}
""" + functions + "\ninstall_git_mkver_gh || exit 1\n",
            env=env,
        )
        return result, log.read_text(encoding="utf-8").splitlines()

    def test_git_mkver_installer_replaces_other_versions_with_the_pin(self) -> None:
        self.write_git_mkver("2.0.0")
        result, calls = self.run_git_mkver_installer(unpacks="1.3.0")
        self.assert_success(result)
        downloads = [call for call in calls if call.startswith("curl ")]
        self.assertEqual(len(downloads), 1, calls)
        self.assertIn("/releases/download/v1.3.0/git-mkver-linux-x86_64-1.3.0.tar.gz", downloads[0])
        self.assertIn("git-mkver installed: 1.3.0", result.stdout)

    def test_git_mkver_installer_skips_the_pinned_version(self) -> None:
        self.write_git_mkver("1.3.0")
        result, calls = self.run_git_mkver_installer(unpacks="1.3.0")
        self.assert_success(result)
        self.assertEqual(calls, [])
        self.assertIn("1.3.0 already installed; skipping", result.stdout)

    def test_git_mkver_installer_resolves_latest_only_when_requested(self) -> None:
        self.write_git_mkver("1.3.0")
        result, calls = self.run_git_mkver_installer(unpacks="9.9.9", version="latest")
        self.assert_success(result)
        self.assertIn("api.github.com", calls[0])
        self.assertIn("/v9.9.9/git-mkver-linux-x86_64-9.9.9.tar.gz", calls[1])

    def test_git_mkver_installer_reports_a_version_mismatch(self) -> None:
        self.write_git_mkver("2.0.0")
        result, _ = self.run_git_mkver_installer(unpacks="2.0.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("wanted: 1.3.0, got: 2.0.0", result.stdout)

    def test_git_mkver_installer_reports_a_failed_download(self) -> None:
        self.write_git_mkver("2.0.0")
        result, _ = self.run_git_mkver_installer(unpacks=None)
        self.assertEqual(result.returncode, 1)
        self.assertIn("wanted: 1.3.0, got: 2.0.0", result.stdout)

    def test_devcontainer_config_disables_user_env_probe(self) -> None:
        devcontainer = DEVCONTAINER_CONFIG.read_text(encoding="utf-8")

        self.assertRegex(devcontainer, r'(?m)^\s*"userEnvProbe": "none",?$')

    def test_promptfoo_runtime_install_rejects_missing_owned_inputs(self) -> None:
        fake_bin = self.fixture.root / "fake bin"
        fake_bin.mkdir()
        missing_source = self.fixture.root / "missing runtime source"
        runtime_dir = self.fixture.root / "runtime target"
        npm_log = self.fixture.root / "npm.log"
        (fake_bin / "npm").write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >>\"$NPM_LOG\"\n",
            encoding="utf-8",
        )
        (fake_bin / "npm").chmod(0o755)
        env = dict(self.env)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["NPM_LOG"] = str(npm_log)

        result = self.run_bash(
            'source "$1"; install_promptfoo_runtime "$2" "$3"',
            str(POST_CREATE),
            str(missing_source),
            str(runtime_dir),
            env=env,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Promptfoo runtime manifest or lockfile is missing", result.stderr)
        self.assertFalse(runtime_dir.exists())
        self.assertFalse(npm_log.exists())

    def test_promptfoo_runtime_install_rejects_missing_platform_binding(self) -> None:
        fake_bin = self.fixture.root / "fake bin"
        fake_bin.mkdir()
        source_dir = self.fixture.root / "runtime source"
        runtime_dir = self.fixture.root / "runtime target"
        source_dir.mkdir()
        (source_dir / "package.json").write_text('{"private":true}\n', encoding="utf-8")
        (source_dir / "package-lock.json").write_text(
            '{"lockfileVersion":3,"packages":{}}\n',
            encoding="utf-8",
        )
        npm_log = self.fixture.root / "npm.log"
        (fake_bin / "npm").write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >>\"$NPM_LOG\"\n",
            encoding="utf-8",
        )
        (fake_bin / "npm").chmod(0o755)
        env = dict(self.env)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["NPM_LOG"] = str(npm_log)

        result = self.run_bash(
            'source "$1"; install_promptfoo_runtime "$2" "$3"',
            str(POST_CREATE),
            str(source_dir),
            str(runtime_dir),
            env=env,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing optional lockfile entry for @libsql/linux-", result.stderr)
        self.assertFalse(npm_log.exists())

    def test_promptfoo_runtime_verifier_checks_esm_packages_before_cli(self) -> None:
        fake_bin = self.fixture.root / "fake bin"
        fake_bin.mkdir()
        runtime_dir = self.fixture.root / "runtime root"
        promptfoo_bin = runtime_dir / "node_modules" / ".bin" / "promptfoo"
        promptfoo_bin.parent.mkdir(parents=True)
        node_log = self.fixture.root / "node.log"
        promptfoo_log = self.fixture.root / "promptfoo.log"

        (fake_bin / "node").write_text(
            """#!/bin/sh
payload="$(cat)"
printf 'cwd=%s args=%s\n%s\n' "$PWD" "$*" "$payload" >"$NODE_LOG"
if [ "${NODE_RESOLVE_FAIL:-0}" = 1 ]; then exit 41; fi
""",
            encoding="utf-8",
        )
        promptfoo_bin.write_text(
            """#!/bin/sh
printf '%s\n' "$*" >"$PROMPTFOO_LOG"
""",
            encoding="utf-8",
        )
        (fake_bin / "node").chmod(0o755)
        promptfoo_bin.chmod(0o755)

        env = dict(self.env)
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
        env["NODE_LOG"] = str(node_log)
        env["PROMPTFOO_LOG"] = str(promptfoo_log)
        result = self.run_bash(
            'source "$1"; verify_promptfoo_runtime "$2"',
            str(POST_CREATE),
            str(runtime_dir),
            env=env,
        )
        self.assert_success(result)
        node_text = node_log.read_text(encoding="utf-8")
        self.assertIn(f"cwd={runtime_dir}", node_text)
        for package_name in (
            "promptfoo",
            "@opencode-ai/sdk",
            "@anthropic-ai/claude-agent-sdk",
            "@anthropic-ai/sdk",
        ):
            self.assertIn(package_name, node_text)
        self.assertEqual(promptfoo_log.read_text(encoding="utf-8").strip(), "--version")

        promptfoo_log.unlink()
        env["NODE_RESOLVE_FAIL"] = "1"
        failed = self.run_bash(
            'source "$1"; set +e; verify_promptfoo_runtime "$2"; rc=$?; [[ "$rc" -eq 1 ]]',
            str(POST_CREATE),
            str(runtime_dir),
            env=env,
        )
        self.assert_success(failed)
        self.assertFalse(promptfoo_log.exists())

    def test_post_start_profile_helpers_validate_preserve_and_replace(self) -> None:
        env_file = self.fixture.root / "persistent env" / "opencode.env"
        env_file.parent.mkdir(parents=True)
        env_file.write_text(
            'TOKEN=synthetic\nexport OPENCODE_PROFILES="chatgpt work work"\nOPENCODE_PROFILE=old\n',
            encoding="utf-8",
        )
        result = self.run_bash(
            '''
source "$1"
raw="$(read_opencode_profiles_from_env_file "$2")"
[[ "$raw" == 'chatgpt work work' ]]
normalized="$(normalize_opencode_profiles "$raw")"
[[ "$normalized" == 'defaults work' ]]
write_opencode_profiles_to_env_file "$2" "$normalized"
if normalize_opencode_profiles '../unsafe' >/dev/null 2>&1; then exit 20; fi
''',
            str(POST_START),
            str(env_file),
        )
        self.assert_success(result)
        self.assertEqual(
            env_file.read_text(encoding="utf-8"),
            'TOKEN=synthetic\nOPENCODE_PROFILES="defaults work"\nOPENCODE_PROFILE=defaults\n',
        )
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)

    def test_invalid_lifecycle_inputs_fail_without_host_changes(self) -> None:
        missing = self.fixture.root / "missing workspace"
        result = self.run_bash(
            'source "$1"; ensure_beads_persistence_mounts "$2"',
            str(POST_START),
            str(missing),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Workspace path does not exist", result.stderr)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
