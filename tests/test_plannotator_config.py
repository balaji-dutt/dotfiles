import importlib.util
import copy
import fnmatch
import json
import os
import re
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.support.fixtures import bash_argv, compatible_bash, write_executable
from tests.support.chezmoi_render import render_template


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("plannotator_config", ROOT / "assets/check-plannotator-config.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
LOAD_JSON = runpy.run_path(str(ROOT / "assets/check-ai-tooling.py"))["load_json"]
PIN_FILES = (".chezmoidata.yaml", MODULE.MANIFEST, MODULE.CLAUDE, MODULE.CONTAINER_CLAUDE)
HOST_PLANNOTATOR_CONFIG = "private_dot_plannotator/modify_private_config.json"
CONTAINER_DEVCONTAINER = "private_Documents/development/container-dotfiles/devcontainers/gitlab.com/servers-homelab/homelab-IaC/dot_devcontainer/devcontainer.json.tmpl"


def matches_pattern(value, pattern):
    if pattern.startswith("/") and pattern.endswith("/"):
        return re.search(pattern[1:-1], value) is not None
    return fnmatch.fnmatchcase(value, pattern)


def plannotator_fixture_env(home):
    return {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "PATH": os.defpath,
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
    }


class PlannotatorConfigTests(unittest.TestCase):
    def test_fixture_environment_keeps_native_profile_inside_temporary_home(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            ambient = {"HOME": "/outside-fixture", "USERPROFILE": "/outside-fixture", "UNRELATED": "not inherited"}
            with patch.dict("os.environ", ambient, clear=True):
                environment = plannotator_fixture_env(home)
            self.assertEqual(environment["HOME"], str(home))
            self.assertEqual(environment["USERPROFILE"], str(home))
            self.assertEqual(environment["PATH"], os.defpath)
            self.assertEqual(set(environment), {"HOME", "USERPROFILE", "PATH", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                                                "XDG_STATE_HOME", "XDG_CACHE_HOME"})
            for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
                self.assertTrue(Path(environment[name]).is_relative_to(home))

    def source_version(self):
        return re.search(r'^plannotator_version: "([0-9.]+)"', (ROOT / ".chezmoidata.yaml").read_text(encoding="utf-8"), re.MULTILINE).group(1)

    def test_source_agreement(self):
        self.assertEqual(MODULE.source_check(), self.source_version())

    def test_renovate_extracts_claude_marketplace_ref(self):
        config = LOAD_JSON(ROOT / "renovate.json5", jsonc=True)
        occurrences = self.plannotator_occurrences(config)
        self.assertCountEqual(occurrences, [
            (".chezmoidata.yaml", "backnotprop/plannotator"),
            (MODULE.MANIFEST, "backnotprop/plannotator"),
            (MODULE.MANIFEST, "@plannotator/opencode"),
            (MODULE.CLAUDE, "backnotprop/plannotator"),
            (MODULE.CONTAINER_CLAUDE, "backnotprop/plannotator"),
        ])

    def plannotator_occurrences(self, config):
        occurrences = []
        for relative in PIN_FILES:
            text = (ROOT / relative).read_text(encoding="utf-8")
            for manager in config["customManagers"]:
                if not any(matches_pattern(relative, pattern) for pattern in manager["managerFilePatterns"]):
                    continue
                for expression in manager["matchStrings"]:
                    pattern = re.sub(r"\(\?<([A-Za-z_]+)>", r"(?P<\1>", expression)
                    for match in re.finditer(pattern, text):
                        dep_name = manager.get("depNameTemplate", match.groupdict().get("depName"))
                        if dep_name in ("backnotprop/plannotator", "@plannotator/opencode"):
                            self.assertEqual(match.group("currentValue"), self.source_version())
                            occurrences.append((relative, dep_name))
        return occurrences

    def assert_aligned_group(self, config):
        for relative, dep_name in self.plannotator_occurrences(config):
            for update_type in ("patch", "minor", "major"):
                effective = {key: config.get(key) for key in (
                    "groupName", "additionalBranchPrefix", "minimumReleaseAge", "automerge",
                )}
                selectors = {
                    "matchManagers": "custom.regex", "matchFileNames": relative,
                    "matchDepNames": dep_name, "matchUpdateTypes": update_type,
                    "matchDatasources": "npm" if dep_name == "@plannotator/opencode" else "github-releases",
                }
                for rule in config["packageRules"]:
                    self.assertFalse({key for key in rule if key.startswith("match")} - selectors.keys())
                    if all(key not in rule or any(matches_pattern(value, pattern) for pattern in rule[key])
                           for key, value in selectors.items()):
                        effective.update({key: rule[key] for key in effective if key in rule})
                self.assertEqual(effective["groupName"], "plannotator aligned", (relative, dep_name, update_type))
                self.assertEqual(effective["additionalBranchPrefix"], "plannotator-")
                self.assertEqual(effective["minimumReleaseAge"], "7 days")
                self.assertEqual(effective["automerge"], update_type == "patch")

    def test_renovate_groups_every_plannotator_pin(self):
        config = LOAD_JSON(ROOT / "renovate.json5", jsonc=True)
        rule = next(rule for rule in config["packageRules"] if rule.get("groupName") == "plannotator aligned")
        self.assertEqual(rule["matchManagers"], ["custom.regex"])
        self.assertCountEqual(rule["matchDepNames"], ["backnotprop/plannotator", "@plannotator/opencode"])
        self.assertCountEqual(rule["matchFileNames"], PIN_FILES)
        self.assert_aligned_group(config)

    def test_missing_container_group_and_later_override_are_detected(self):
        config = LOAD_JSON(ROOT / "renovate.json5", jsonc=True)
        missing = copy.deepcopy(config)
        rule = next(rule for rule in missing["packageRules"] if rule.get("groupName") == "plannotator aligned")
        rule["matchFileNames"].remove(MODULE.CONTAINER_CLAUDE)
        with self.assertRaises(AssertionError):
            self.assert_aligned_group(missing)
        config["packageRules"].append({"matchFileNames": [MODULE.CONTAINER_CLAUDE], "groupName": "separate"})
        with self.assertRaises(AssertionError):
            self.assert_aligned_group(config)

    def copy_source_fixture(self, root):
        for relative in (
            ".chezmoidata.yaml", MODULE.MANIFEST, MODULE.CLAUDE, MODULE.CONTAINER_CLAUDE, MODULE.HOST,
            MODULE.PROJECT, MODULE.CONTAINER, "private_dot_config/dotfiles/versions/plannotator.tmpl",
            HOST_PLANNOTATOR_CONFIG, CONTAINER_DEVCONTAINER,
            MODULE.INSTALLER, f"{MODULE.DEPLOYMENT}/release.json",
            f"{MODULE.DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source",
            f"{MODULE.DEPLOYMENT}/server.jsonc.tmpl.source",
            f"{MODULE.DEPLOYMENT}/plannotator.tmpl.source",
            f"{MODULE.DEPLOYMENT}/launch.sh.source",
        ):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / relative).read_bytes())

    def test_mismatched_sentinel_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_source_fixture(root)
            version = self.source_version()
            self.assertEqual(MODULE.source_check(root), version)
            sentinel = root / MODULE.MANIFEST
            original = sentinel.read_text(encoding="utf-8")
            changed = original.replace(f'"version": "{version}" // renovate: datasource=npm depName=@plannotator/opencode', '"version": "0.0.0" // renovate: datasource=npm depName=@plannotator/opencode')
            self.assertNotEqual(original, changed)
            sentinel.write_text(changed, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must match"):
                MODULE.source_check(root)

    def test_native_pin_reports_separately_and_rejects_metadata_drift(self):
        self.assertEqual(MODULE.source_check(macos_v2=True), "0.29.20")
        for field in ("plannotatorCLI", "plannotatorPlugin"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.copy_source_fixture(root)
                target = root / MODULE.DEPLOYMENT / "release.json"
                release = json.loads(target.read_bytes())
                release[field] = "0.29.53"
                target.write_text(json.dumps(release), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "selected macOS CLI and plugin"):
                    MODULE.source_check(root)

    def test_native_gate_and_v1_fallback_are_required(self):
        for relative, before, after in (
            (MODULE.VERSION_TARGET, MODULE.NATIVE_GATE, 'get . "opencode_macos_v2"'),
            (MODULE.INSTALLER, MODULE.NATIVE_GATE, 'get . "opencode_macos_v2"'),
            (MODULE.VERSION_TARGET, "{{ .plannotator_version }}", "0.29.20"),
            (MODULE.INSTALLER, f'includeTemplate "{MODULE.DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source" . ',
             f'includeTemplate "{MODULE.DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source" $data '),
        ):
            with self.subTest(relative=relative, before=before), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.copy_source_fixture(root)
                target = root / relative
                source = target.read_text(encoding="utf-8")
                self.assertIn(before, source)
                target.write_text(source.replace(before, after), encoding="utf-8")
                with self.assertRaises(ValueError):
                    MODULE.source_check(root)

    def test_native_release_bindings_reject_independent_mutations(self):
        release_include = f'include "{MODULE.DEPLOYMENT}/release.json"'
        cases = [
            (MODULE.VERSION_TARGET, release_include, "selected Darwin pin"),
            (MODULE.VERSION_TARGET, ".plannotatorCLI", "selected Darwin pin"),
            (MODULE.INSTALLER, release_include, "selected Darwin pin"),
            (MODULE.INSTALLER, ".plannotatorCLI", "selected Darwin pin"),
            (f"{MODULE.DEPLOYMENT}/server.jsonc.tmpl.source",
             '(printf "@plannotator/opencode@%s" $release.plannotatorPlugin)', "selected server plugin"),
        ]
        for name in ("launch.sh.source", "plannotator.tmpl.source"):
            cases.extend((f"{MODULE.DEPLOYMENT}/{name}", needle, "selected launcher")
                         for needle in (release_include, ".plannotatorCLI"))
        for relative, needle, message in cases:
            with self.subTest(relative=relative, missing=needle), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.copy_source_fixture(root)
                self.assertEqual(MODULE.native_source_check(root), "0.29.20")
                target = root / relative
                original = target.read_text(encoding="utf-8")
                self.assertIn(needle, original)
                changed = original.replace(needle, "")
                self.assertNotEqual(changed, original)
                target.write_text(changed, encoding="utf-8")
                expected_error = message if message == "selected server plugin" else re.escape(relative) + ": " + message
                with self.assertRaisesRegex(ValueError, expected_error):
                    MODULE.native_source_check(root)

    def test_captured_installer_split_delimiter_requires_exactly_one_occurrence(self):
        relative = f"{MODULE.DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source"
        delimiter = "set -euo pipefail\n"
        for count in (0, 2):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.copy_source_fixture(root)
                self.assertEqual(MODULE.native_source_check(root), "0.29.20")
                target = root / relative
                original = target.read_text(encoding="utf-8")
                self.assertEqual(original.count(delimiter), 1)
                changed = original.replace(delimiter, delimiter * count)
                self.assertEqual(changed.count(delimiter), count)
                target.write_text(changed, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "captured installer must contain exactly one strict-mode split delimiter"):
                    MODULE.native_source_check(root)

    def test_container_claude_mirror_must_match(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.copy_source_fixture(root)
            mirror = root / MODULE.CONTAINER_CLAUDE
            settings = json.loads(mirror.read_text(encoding="utf-8"))
            settings["extraKnownMarketplaces"]["plannotator"]["source"]["ref"] = "v0.0.0"
            mirror.write_text(json.dumps(settings), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Claude marketplace tag must match CLI"):
                MODULE.source_check(root)

    def test_claude_code_mod_must_stay_enabled_in_source(self):
        jina = '    "PLANNOTATOR_JINA": "false",\n'
        enabled = '{{- $_ := set $config "claudeCodeMod" true -}}\n'
        for relative, needle, replacement, message in (
            (HOST_PLANNOTATOR_CONFIG, enabled, "", "Claude Code mod must be enabled"),
            (HOST_PLANNOTATOR_CONFIG, enabled, enabled + '{{- $_ := set $config "claudeCodeMod" false -}}\n',
             "Claude Code mod must be enabled"),
            (CONTAINER_DEVCONTAINER, jina, jina + '    "PLANNOTATOR_CLAUDE_MOD": "0",\n',
             "container must not set PLANNOTATOR_CLAUDE_MOD"),
            (CONTAINER_DEVCONTAINER, '    "PLANNOTATOR_DATA_DIR": "/home/vscode/.plannotator",\n', "",
             "container PLANNOTATOR_DATA_DIR must be /home/vscode/.plannotator"),
        ):
            with self.subTest(relative=relative, replacement=replacement), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.copy_source_fixture(root)
                self.assertEqual(MODULE.source_check(root), self.source_version())
                target = root / relative
                original = target.read_text(encoding="utf-8")
                self.assertIn(needle, original)
                target.write_text(original.replace(needle, replacement), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    MODULE.source_check(root)

    def test_runtime_rejects_disabled_claude_code_mod(self):
        version = self.source_version()
        cli = subprocess.CompletedProcess(["plannotator", "--version"], 0, stdout=f"plannotator {version}\n", stderr="")
        privacy = {"share": "disabled", "jina": False}
        for config, env, message in (
            (privacy, {}, "does not enable the Claude Code mod"),
            ({**privacy, "claudeCodeMod": False}, {}, "does not enable the Claude Code mod"),
            ({**privacy, "claudeCodeMod": True}, {"PLANNOTATOR_CLAUDE_MOD": "0"}, "overrides the enabled"),
            ({**privacy, "claudeCodeMod": True}, {"PLANNOTATOR_CLAUDE_MOD": " Off "}, "overrides the enabled"),
            ({**privacy, "claudeCodeMod": True}, {"PLANNOTATOR_CLAUDE_MOD": "disabled"}, "overrides the enabled"),
            ({**privacy, "claudeCodeMod": True}, {}, "Claude Code is missing"),
            ({**privacy, "claudeCodeMod": True}, {"PLANNOTATOR_CLAUDE_MOD": "1"}, "Claude Code is missing"),
        ):
            with self.subTest(config=config, env=env), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                pin = root / ".config/dotfiles/versions/plannotator"
                pin.parent.mkdir(parents=True)
                pin.write_text(version + "\n", encoding="utf-8")
                deployed = root / ".plannotator/config.json"
                deployed.parent.mkdir()
                deployed.write_text(json.dumps(config), encoding="utf-8")
                which = lambda name: "/fake/plannotator" if name == "plannotator" else None
                with patch.dict("os.environ", {"PLANNOTATOR_PIN_VERSION": version, **env}, clear=True), \
                        patch.object(MODULE.shutil, "which", side_effect=which), \
                        patch.object(MODULE.subprocess, "run", return_value=cli):
                    with self.assertRaisesRegex(ValueError, message):
                        MODULE.runtime_check(version, root)

    def test_runtime_missing_pin_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileNotFoundError):
                MODULE.runtime_check(self.source_version(), Path(temp))
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_runtime_requires_matching_export_before_cli_probe(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pin = root / ".config/dotfiles/versions/plannotator"
            pin.parent.mkdir(parents=True)
            pin.write_text(self.source_version() + "\n", encoding="utf-8")
            for env, message in (({}, "missing or invalid"),
                                 ({"PLANNOTATOR_VERSION": self.source_version()}, "missing or invalid"),
                                 ({"PLANNOTATOR_PIN_VERSION": ""}, "missing or invalid"),
                                 ({"PLANNOTATOR_PIN_VERSION": "0.0.0"}, "differs"),
                                 ({"PLANNOTATOR_PIN_VERSION": "v0.27.22"}, "missing or invalid")):
                with self.subTest(env=env), patch.dict("os.environ", env, clear=True), patch.object(MODULE.shutil, "which") as which:
                    with self.assertRaisesRegex(ValueError, message):
                        MODULE.runtime_check(self.source_version(), root)
                    which.assert_not_called()

    def test_runtime_matching_export_reaches_cli_probe(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pin = root / ".config/dotfiles/versions/plannotator"
            pin.parent.mkdir(parents=True)
            pin.write_text(self.source_version() + "\r\n", encoding="utf-8")
            with patch.dict("os.environ", {"PLANNOTATOR_PIN_VERSION": self.source_version()}, clear=True), patch.object(MODULE.shutil, "which", return_value=None):
                with self.assertRaisesRegex(ValueError, "CLI is missing"):
                    MODULE.runtime_check(self.source_version(), root)

    def test_native_runtime_keeps_independent_claude_marketplace_pin(self):
        native = "0.29.20"
        shared = self.source_version()
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            pin = home / ".config/dotfiles/versions/plannotator"
            pin.parent.mkdir(parents=True)
            pin.write_text(native + "\n", encoding="utf-8")
            settings = home / ".plannotator/config.json"
            settings.parent.mkdir()
            settings.write_text(json.dumps({"share": "disabled", "jina": False, "claudeCodeMod": True}), encoding="utf-8")

            def run(arguments, **kwargs):
                if arguments == ["/fake/plannotator", "--version"]:
                    output = "plannotator " + native + "\n"
                elif arguments == ["/fake/claude", "plugin", "marketplace", "list", "--json"]:
                    output = json.dumps([{"name": "plannotator", "ref": "v" + shared}])
                elif arguments == ["/fake/claude", "plugin", "list", "--json"]:
                    output = json.dumps([{"id": "plannotator@plannotator", "version": shared, "enabled": True}])
                else:
                    self.fail("unexpected runtime probe: " + repr(arguments))
                return subprocess.CompletedProcess(arguments, 0, stdout=output, stderr="")

            with patch.dict("os.environ", {"PLANNOTATOR_PIN_VERSION": native}, clear=True), \
                    patch.object(MODULE.shutil, "which", side_effect=lambda name: "/fake/" + name), \
                    patch.object(MODULE.subprocess, "run", side_effect=run):
                self.assertEqual(MODULE.runtime_check(native, home, claude_version=shared), "/fake/plannotator")

    def test_malformed_source_claude_settings_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in (".chezmoidata.yaml", MODULE.MANIFEST):
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / relative).read_bytes())
            target = root / MODULE.CLAUDE
            target.parent.mkdir(parents=True)
            target.write_text(json.dumps({"enabledPlugins": {}}), encoding="utf-8")
            with self.assertRaises(KeyError):
                MODULE.source_check(root)


@unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is unavailable")
class PlannotatorDeploymentTests(unittest.TestCase):
    def test_platform_admission(self):
        version = PlannotatorConfigTests().source_version()
        for platform in ("windows", "linux", "wsl2", "macos"):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                fixture_env = plannotator_fixture_env(root)
                source = root / "source"
                source.mkdir()
                (source / ".chezmoiignore").write_text(
                    render_template(".chezmoiignore", platform, environment=fixture_env), encoding="utf-8"
                )
                versions = source / "private_dot_config/dotfiles/versions"
                versions.mkdir(parents=True)
                (versions / "plannotator.tmpl").write_bytes(
                    (ROOT / "private_dot_config/dotfiles/versions/plannotator.tmpl").read_bytes()
                )
                (versions / "unrelated").write_text("not a pin\n", encoding="utf-8")
                mise = source / "private_dot_config/mise"
                mise.mkdir(parents=True)
                (mise / "unrelated.toml").write_text("unrelated = true\n", encoding="utf-8")
                config = root / "chezmoi.toml"
                config.write_text("", encoding="utf-8")
                destination = root / "home"
                destination.mkdir()
                command = [
                    shutil.which("chezmoi"), "--config", str(config), "--source", str(source),
                    "--destination", str(destination), "--override-data",
                    json.dumps({"plannotator_version": version}),
                ]

                def run(*args):
                    result = subprocess.run(
                        [*command, *args], capture_output=True, text=True, check=False, env=fixture_env
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout

                managed = run("managed", "--include", "files").splitlines()
                pin = ".config/dotfiles/versions/plannotator"
                self.assertIn(pin, managed)
                self.assertEqual(run("cat", str(destination / pin)).strip(), version)
                if platform == "windows":
                    rules = (source / ".chezmoiignore").read_text(encoding="utf-8")
                    self.assertFalse(any(line.startswith(("/", "!/")) for line in rules.splitlines()))
                    ignored = run("ignored").splitlines()
                    self.assertIn(".config/dotfiles/versions/unrelated", ignored)
                    self.assertIn(".config/mise", ignored)
                    self.assertNotIn(".config/dotfiles/versions/unrelated", managed)
                    for exception in (
                        "!.config/dotfiles/",
                        "!.config/dotfiles/versions/",
                        "!.config/dotfiles/versions/plannotator",
                    ):
                        self.assertIn(exception + "\n", rules)
                        rules = rules.replace(exception + "\n", "")
                    (source / ".chezmoiignore").write_text(rules, encoding="utf-8")
                    self.assertNotIn(pin, run("managed", "--include", "files").splitlines())


class PlannotatorWrapperTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("chezmoi"), "chezmoi is unavailable")
    def test_wrappers_validate_pin_before_dry_run(self):
        paths = (
            "bin/executable_opencode-plannotator.tmpl",
            "bin/executable_opencode-plannotator-custom.tmpl",
            "private_Documents/development/container-dotfiles/dotfiles/dot_local/bin/executable_opencode-plannotator.tmpl",
            "private_Documents/development/container-dotfiles/dotfiles/dot_local/bin/executable_opencode-plannotator-custom.tmpl",
        )
        for relative in paths:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                rendered = render_template(relative, "macos", environment=plannotator_fixture_env(home))
                self.assertNotIn("{{", rendered)
                wrapper = write_executable(home / Path(relative).name.removeprefix("executable_").removesuffix(".tmpl"), rendered)
                bash = compatible_bash(ROOT / relative, home)
                self.assertIsNotNone(bash, "requires Bash with access to the checkout and fixture")
                pin = home / ".config/dotfiles/versions/plannotator"
                env = {**plannotator_fixture_env(home), "PLANNOTATOR_PIN_VERSION": "0.0.0", "OPENCODE_PLANNOTATOR_DRY_RUN": "1"}

                def run():
                    command = bash_argv(bash, wrapper) if os.name == "nt" else [str(wrapper)]
                    return subprocess.run(command, env=env, capture_output=True,
                                           text=True, encoding="utf-8", check=False)

                self.assertNotEqual(run().returncode, 0)
                pin.parent.mkdir(parents=True)
                pin.write_text("0.27.22\n0.27.23\n", encoding="utf-8")
                self.assertIn("invalid Plannotator pin", run().stderr)
                pin.write_text(" 0.27.22\r\n", encoding="utf-8")
                result = run()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("version=0.27.22", result.stderr)


if __name__ == "__main__":
    unittest.main()
