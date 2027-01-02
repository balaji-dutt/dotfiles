import base64
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from tests.support import opencode_v2_specialist_intake as intake
from tests.support.fixtures import write_executable


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "configs/opencode-v2/macos-deployment"
CLI_TARGET = "private_dot_config/dotfiles/versions/plannotator.tmpl"
CLI_INSTALLER = ".chezmoiscripts/run_onchange_after_install_plannotator.sh.tmpl"
REMINDER = ".chezmoiscripts/run_onchange_after_devcontainer_sync_reminder.sh.tmpl"
CHEZMOI = shutil.which("chezmoi")
MAC = {"os": "darwin", "kernel": {}, "osRelease": {}}
PLATFORMS = [MAC, {"os": "linux", "kernel": {"osrelease": "linux"}, "osRelease": {"id": "debian"}},
             {"os": "linux", "kernel": {"osrelease": "microsoft-wsl2"}, "osRelease": {"id": "debian"}},
             {"os": "windows", "kernel": {}, "osRelease": {}}]
LAUNCHERS = ("bin/executable_opencode-plannotator.tmpl", "bin/executable_opencode-plannotator-custom.tmpl")
MANAGED = "private_dot_config/opencode/"


def put(target, content):
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content if isinstance(content, bytes) else content.encode())


@unittest.skipUnless(CHEZMOI, "chezmoi is required for actual template rendering")
class MacosDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="opencode-macos-deployment-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.source = self.root / "source"
        self.source.mkdir()
        self.config = self.root / "chezmoi.json"
        self.config.write_text("{}")
        self.env = {"HOME": str(self.home), "USERPROFILE": str(self.home),
                    "PATH": os.defpath, "LC_ALL": "C", "CHEZMOI_NO_TTY": "1",
                    "XDG_CONFIG_HOME": str(self.home / ".config"),
                    "XDG_DATA_HOME": str(self.home / ".local/share"),
                    "XDG_STATE_HOME": str(self.home / ".local/state"),
                    "XDG_CACHE_HOME": str(self.home / ".cache")}
        for name in (PREFIX, "configs/opencode-v2/macos-2.4.5/specialist-intake"):
            shutil.copytree(ROOT / name, self.source / name)
        for name in (".chezmoiignore", ".chezmoiremove", *LAUNCHERS,
                     ".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl", CLI_TARGET, CLI_INSTALLER, REMINDER,
                     "assets/sync-devcontainer-assets.sh", "configs/devcontainer-sync.jsonc"):
            put(self.source / name, (ROOT / name).read_bytes())
        for name in ("agent", "agents", "skill", "skills", "macos-v2", "plugins", "opencode-quota", "profiles"):
            shutil.copytree(ROOT / MANAGED / name, self.source / MANAGED / name)
        for name in ("opencode.jsonc.tmpl", "opencode-profile.sh.tmpl", "tui.json"):
            put(self.source / MANAGED / name, (ROOT / MANAGED / name).read_bytes())
        for row in json.loads((ROOT / PREFIX / "deployment-targets.json").read_bytes())["targets"]:
            if not (self.source / row["source"]).exists():
                put(self.source / row["source"], (ROOT / row["source"]).read_bytes())

    def data(self, platform=MAC, selector=None):
        value = {"chezmoi": dict(platform, homeDir=str(self.home), sourceDir=str(self.source)),
                 "plannotator_version": "0.29.53",
                 "plannotator_ports": {"host": {"build": "19400-19409", "custom": "19410-19419"},
                                       "devcontainer": {"build": "19500-19509", "custom": "19510-19519"}}}
        if selector is not None:
            value["opencode_macos_v2"] = selector
        return value

    def chezmoi(self, arguments, data, text=None):
        return subprocess.run([CHEZMOI, "--config", str(self.config), "--source", str(self.source),
                               "--destination", str(self.home), "--persistent-state", str(self.root / "state.db"),
                               "--cache", str(self.root / "cache"), "--override-data", json.dumps(data),
                               *arguments], input=text, capture_output=True, env=self.env, timeout=20)

    def render(self, name, platform=MAC, selector=True, text=None):
        result = self.chezmoi(["execute-template"], self.data(platform, selector),
                              text if text is not None else (self.source / name).read_bytes())
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout

    def baseline(self, name):
        originals = {MANAGED + "opencode.jsonc": "opencode.jsonc.source",
                     MANAGED + "opencode-profile.sh": "opencode-profile.sh.source",
                     LAUNCHERS[0]: "opencode-plannotator.tmpl.source",
                     LAUNCHERS[1]: "opencode-plannotator-custom.tmpl.source",
                     ".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl": "macos-opencode-pin.sh.tmpl.source",
                     CLI_INSTALLER: "install-plannotator.sh.tmpl.source",
                     ".chezmoiremove": "chezmoiremove.source"}
        if name == CLI_TARGET:
            return b"{{ .plannotator_version }}\n"
        return (ROOT / PREFIX / "v1" / originals[name]).read_bytes()

    def shell(self, command, **extra):
        return subprocess.run(["/bin/bash", "-c", command], env=dict(self.env, **extra),
                              cwd=self.home, capture_output=True, text=True, timeout=10)

    def launch_fixture(self):
        put(self.home / ".config/dotfiles/versions/plannotator", self.render(CLI_TARGET))
        target = self.home / ".config/opencode"
        for name in ("macos-v2/launch.sh", "macos-v2/host-effective-agents.jsonc", "opencode-profile.sh"):
            put(target / name, self.render(MANAGED + name + ".tmpl"))
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        write_executable(fake_bin / "opencode", "#!/bin/sh\nprintf 'binary'; for arg in \"$@\"; do printf ' <%s>' \"$arg\"; done; printf '\\n'\n"
                         'printf "overlay=%s dir=%s prompt=%s pin=%s pool=%s port=%s\\n" "$OPENCODE_CONFIG" "${OPENCODE_CONFIG_DIR-unset}" "${ANTHROPIC_SYSTEM_PROMPT_PATH-unset}" "${PLANNOTATOR_PIN_VERSION-}" "${OPENCODE_PLANNOTATOR_POOL-}" "${PLANNOTATOR_PORT-}"\n')
        operator = self.home / ".local/share/dotfiles-migration/opencode-macos-v2/operator.py"
        put(self.home / ".local/share/dotfiles/agent-env.sh",
            'dotfiles_agent_env() { printf "trusted-agent-env\\n"; }\ndotfiles_opencode_env() { printf "trusted-opencode-env\\n"; }\n')
        self.env["PATH"] = str(fake_bin) + os.pathsep + os.defpath
        self.env["OPENCODE_BIN"] = str(fake_bin / "opencode")
        return target, operator

    def test_v1_bytes_for_missing_false_and_every_non_mac_value(self):
        pairs = {MANAGED + "opencode.jsonc.tmpl": MANAGED + "opencode.jsonc",
                 MANAGED + "opencode-profile.sh.tmpl": MANAGED + "opencode-profile.sh",
                 **{name: name for name in LAUNCHERS},
                 CLI_TARGET: CLI_TARGET, CLI_INSTALLER: CLI_INSTALLER,
                 ".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl": ".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl"}
        for platform in PLATFORMS:
            for selector in (None, False, True):
                if platform["os"] == "darwin" and selector:
                    continue
                for current, old in pairs.items():
                    with self.subTest(platform=platform, selector=selector, source=current):
                        expected = self.render(current, platform, selector, self.baseline(old))
                        self.assertEqual(self.render(current, platform, selector), expected)

    def test_all_22_payloads_render_exact_independent_owner_hashes(self):
        for name, expected in intake.PINS.items():
            singular = name.replace("agents/", "agent/", 1).replace("skills/", "skill/", 1)
            source = MANAGED + singular + ".tmpl"
            with self.subTest(source=source):
                payload = self.render(source)
                self.assertEqual(hashlib.sha256(payload).hexdigest(), expected)
                self.assertEqual(payload, (intake.PACKET / "config-root" / name).read_bytes())
        for name in intake.SPECIALISTS:
            self.assertEqual((ROOT / MANAGED / "agent" / (name + ".md.tmpl")).read_text(),
                             '{{- include "configs/opencode-v2/macos-2.4.5/specialist-intake/config-root/agents/' + name + '.md" -}}\n')

    def test_rendered_cli_target_installer_plugin_and_launchers_agree_in_both_modes(self):
        for platform in PLATFORMS:
            for selector in (None, False, True):
                selected = platform["os"] == "darwin" and selector is True
                version = "0.29.20" if selected else "0.29.53"
                with self.subTest(platform=platform, selector=selector):
                    self.assertEqual(self.render(CLI_TARGET, platform, selector), (version + "\n").encode())
                    installer = self.render(CLI_INSTALLER, platform, selector).decode()
                    self.assertEqual(re.findall(r'^PLANNOTATOR_PIN_VERSION="([0-9.]+)"$', installer, re.M), [version])
                    self.assertIn("${REPO}/releases/download/v${PLANNOTATOR_PIN_VERSION}", installer)
                    self.assertEqual(len(re.findall(r"^#!.*$", installer, re.M)), 1)
                    self.assertEqual(len(re.findall(r"^set -euo pipefail$", installer, re.M)), 1)
                    if selected:
                        self.assertTrue(installer.startswith("#!/bin/bash\nset -euo pipefail\n"))
                    else:
                        self.assertEqual(installer.encode(), self.render(CLI_INSTALLER, platform, selector, self.baseline(CLI_INSTALLER)))
                    server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl", platform, selector))
                    plugins = server["plugins" if selected else "plugin"]
                    packages = [item if isinstance(item, str) else item["package"] if isinstance(item, dict) else item[0]
                                for item in plugins]
                    specs = [package for package in packages if package.startswith("@plannotator/opencode@")]
                    self.assertEqual([spec.replace("{env:PLANNOTATOR_PIN_VERSION}", version) for spec in specs],
                                     ["@plannotator/opencode@" + version])
                    for name in LAUNCHERS:
                        launcher = self.render(name, platform, selector).decode()
                        if selected:
                            self.assertIn("export PLANNOTATOR_PIN_VERSION='" + version + "'", launcher)
                            self.assertIn('[[ "$pin_value" == "$PLANNOTATOR_PIN_VERSION" ]]', launcher)
                        else:
                            self.assertIn('export PLANNOTATOR_PIN_VERSION="$pin_value"', launcher)
                        self.assertIn('pin_file="${HOME}/.config/dotfiles/versions/plannotator"', launcher)

    def test_reminder_tracks_v1_inputs_without_selected_deployment_side_effects(self):
        unselected = self.render(REMINDER, MAC, False)
        self.assertEqual(unselected, self.render(REMINDER, MAC, True))
        for name in ("opencode.jsonc.source", "opencode-profile.sh.source"):
            digest = hashlib.sha256((ROOT / PREFIX / "v1" / name).read_bytes()).hexdigest()
            self.assertIn((name + " hash: " + digest).encode(), unselected)
        self.assertIn(b'echo "INFO: Devcontainer sync inputs changed; run ./assets/sync-devcontainer-assets.sh and review the diff."', unselected)
        self.assertNotIn(b"chezmoi apply", unselected)
        self.assertNotIn(b"check-launch", unselected)
        self.assertEqual(self.render(REMINDER, PLATFORMS[-1], True), b"")

    def test_direct_profile_sets_context_without_launching_operator_or_binary(self):
        target, _ = self.launch_fixture()
        profile = shlex.quote(str(target / "opencode-profile.sh"))
        result = self.shell('. ' + profile + '; opencode_profile set defaults; printf "overlay=%s pin=%s cwd=%s\\n" "$OPENCODE_CONFIG" "$PLANNOTATOR_PIN_VERSION" "$PWD"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "overlay=" + str(target / "macos-v2/host-effective-agents.jsonc") +
                         " pin=0.29.20 cwd=" + str(self.home) + "\n")
        server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl"))
        self.assertEqual(server["agent"]["plan"]["prompt"], "{file:./prompts/plan-agent.md}")
        self.assertEqual(server["agent"]["plan-GPT-xhigh"]["prompt"], "{file:./prompts/plan-gpt-xhigh-agent.md}")

    def test_selected_pin_drift_stops_before_binary(self):
        target, _ = self.launch_fixture()
        profile = shlex.quote(str(target / "opencode-profile.sh"))
        pin = self.home / ".config/dotfiles/versions/plannotator"
        for value in (None, "0.29.53\n", "0.29.20\n0.29.53\n"):
            if value is None:
                pin.unlink()
            else:
                put(pin, value)
            result = self.shell('. ' + profile + '; opencode --auto')
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("operator [", result.stdout)
            self.assertNotIn("binary", result.stdout)

    def test_managed_source_selection_and_unchanged_legacy_removals(self):
        retirement = json.loads((ROOT / PREFIX / "global-retirements.json").read_bytes())
        for platform in PLATFORMS:
            for selector in (None, False, True):
                selected = platform["os"] == "darwin" and selector is True
                result = self.chezmoi(["managed", "--path-style", "relative"], self.data(platform, selector))
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                managed = set(result.stdout.decode().splitlines())
                self.assertEqual(self.render(".chezmoiremove", platform, selector), self.baseline(".chezmoiremove"))
                removals = retirement["selected" if selected else "unselected"]
                for name in intake.SPECIALISTS:
                    self.assertEqual(".config/opencode/agent/" + name + ".md" in managed, selected)
                    self.assertEqual(".config/opencode/agents/" + name + ".md" in managed, not selected)
                    retired = ".config/opencode/" + ("agents/" if selected else "agent/") + name + ".md"
                    self.assertIn(retired, removals)
                for name in intake.PINS:
                    if not name.startswith("skills/"):
                        continue
                    old = ".config/opencode/" + name
                    new = old.replace("/skills/", "/skill/")
                    self.assertEqual(new in managed, selected)
                    self.assertEqual(old in managed, not selected)
                    if selected:
                        self.assertIn(old, removals)
                self.assertTrue(all("*" not in name and Path(name).suffix for name in removals))
                self.assertIn(".config/opencode/agents/plan-reviewer.md", managed)
                for native in ("macos-v2/launch.sh", "macos-v2/host-effective-agents.jsonc", "opencode-quota/settings.jsonc"):
                    self.assertEqual(".config/opencode/" + native in managed, selected)
                for profile in ("defaults", "chatgpt", "anthropic-api", "api-fallback"):
                    self.assertEqual(".config/opencode/profiles/" + profile + "/opencode.jsonc" in managed, not selected)
        self.assertEqual(hashlib.sha256((ROOT / MANAGED / "agents/plan-reviewer.md").read_bytes()).hexdigest(),
                         intake.PUBLIC_PINS[MANAGED + "agents/plan-reviewer.md"])

    def test_server_policy_models_order_plugins_search_and_flat_attestation(self):
        server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl"))
        original = intake.jsonc(self.baseline(MANAGED + "opencode.jsonc"))
        self.assertIs(server["autoupdate"], False)
        self.assertEqual(server["experimental"]["subagent_depth"], 1)
        for key in original["permission"]:
            self.assertEqual(server["permission"][key], original["permission"][key])
            if isinstance(original["permission"][key], dict):
                self.assertEqual(list(server["permission"][key].items()), list(original["permission"][key].items()))
        providers = original["provider"]
        del providers["anthropic"]
        del providers["openai"]["options"]["websearch_cited"]
        del providers["anthropic-api"]["options"]["websearch_cited"]
        self.assertEqual(server["provider"], providers)
        self.assertEqual(set(server["agent"]), {"plan", "plan-GPT-xhigh", "build"})
        for name in ("plan", "plan-GPT-xhigh"):
            self.assertEqual(server["agent"][name]["permission"]["execute"], "deny")
            self.assertEqual(server["agent"][name]["permission"]["opencode_api"], "deny")
            self.assertEqual(server["agent"][name]["permission"]["webfetch"], "allow")
        for name in ("plan", "plan-GPT-xhigh"):
            self.assertEqual(list(server["agent"][name]["permission"]["task"].items()),
                             list(original["agent"][name]["permission"]["task"].items()))
        plugins = server["plugins"]
        packages = [item if isinstance(item, str) else item["package"] for item in plugins]
        self.assertEqual(packages[:6], ["@tarquinen/opencode-dcp@3.2.2", "@slkiser/opencode-quota@6.3.0",
                                       "@plannotator/opencode@0.29.20", "cc-safety-net@2.12.7",
                                       "envsitter-guard@0.1.1", "@mohak34/opencode-notifier@1.3.3"])
        self.assertFalse(any("auth-choice" in name or "dcp-output" in name for name in packages))
        options = next(item["options"] for item in plugins if isinstance(item, dict) and item["package"].endswith("/agent-attestation"))
        staged = json.loads((ROOT / PREFIX / "attestation-options.json.source").read_bytes())
        self.assertEqual(options, dict(staged, enabled=True))
        self.assertIs(staged["enabled"], False)
        self.assertEqual(options["preparedSources"]["sha256"], hashlib.sha256((ROOT / PREFIX / "source-map.json").read_bytes()).hexdigest())
        search = next(item["options"] for item in plugins if isinstance(item, dict) and item["package"].endswith("/websearch-cited"))
        self.assertEqual([(row["id"], row["model"]) for row in search["selections"]],
                         [("openai", "gpt-6-luna"), ("anthropic-api", "claude-haiku-4-5")])
        self.assertEqual(search["selections"][1]["sources"], [{"type": "env", "name": "ANTHROPIC_API_KEY"}])
        overlay = json.loads(self.render(MANAGED + "macos-v2/host-effective-agents.jsonc.tmpl"))
        for name, row in overlay["agents"].items():
            self.assertEqual(row["model"], intake.MODELS[name])
            self.assertNotIn("system", row)
            self.assertNotIn("prompt", row)
        for name in intake.SPECIALISTS:
            self.assertEqual(overlay["agents"][name]["permissions"], [
                {"action": "subagent", "resource": "*", "effect": "ask"},
                {"action": "subagent", "resource": "plan-reviewer", "effect": "allow"}])

    def test_quota_and_client_merge_are_explicit_and_bounded(self):
        quota = json.loads(self.render(MANAGED + "opencode-quota/settings.jsonc.tmpl"))
        contract = json.loads((ROOT / PREFIX / "public-contracts.json").read_bytes())["quota"]
        registry = ["anthropic", "copilot", "openai", "anthropic-api", "openrouter", "cursor", "commandcode",
                    "alibaba-coding-plan", "alibaba-token-plan", "google-gemini-cli", "google-agy", "zai", "zhipu",
                    "minimax-coding-plan", "minimax-china-coding-plan", "kimi-code-plan-global", "kimi-code-plan-cn",
                    "deepseek", "xai", "xiaomi", "opencode-go", "opencode", "ollama-cloud", "quota-providers"]
        settings = ["custom" if name == "quota-providers" else name for name in registry]
        self.assertEqual(contract["registryCatalog"], registry)
        self.assertEqual(contract["registryToSettings"], {"quota-providers": "custom"})
        self.assertEqual(contract["settingsCatalog"], settings)
        eligible = {"openai", "anthropic", "opencode-go"}
        disabled = quota["providers"]["off"]
        self.assertEqual(set(disabled), set(settings) - eligible)
        self.assertEqual(len(disabled), len(set(disabled)))
        self.assertEqual(len(disabled), 21)
        self.assertIn("custom", disabled)
        self.assertNotIn("quota-providers", disabled)
        self.assertEqual({name for name in registry if ("custom" if name == "quota-providers" else name) not in disabled}, eligible)
        self.assertEqual(quota["providers"]["checking"], {"requestTimeoutMs": 12000, "minIntervalMs": 600000})
        self.assertEqual(quota["sidebar"], {"show": True, "sessionTokens": True, "runsOut": True})
        self.assertEqual(quota["words"]["sessionTokens"], "tree")
        self.assertFalse(quota["toast"]["show"])
        self.assertFalse(quota["statusLine"]["show"])
        self.assertTrue(quota["statusLine"]["home"])
        self.assertEqual(quota["collapsed"]["window"]["opencode-go"], "five_hour")
        merge = json.loads((ROOT / PREFIX / "client-merge.json.source").read_bytes())
        self.assertEqual(merge["appendPluginDirectives"], ["-opencode.notifications"])
        self.assertTrue(merge["preserveUnrelated"])
        self.assertEqual(merge["theme"], {"mode": "system"})
        self.assertFalse((ROOT / MANAGED / "cli.json").exists())

    def test_rendered_agent_permission_sequence_and_native_translation_preserve_declared_order(self):
        original = json.loads((intake.PACKET / "overlays/global-root.jsonc.source").read_bytes())
        server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl"))
        self.assertEqual(list(server["agent"]), ["plan", "plan-GPT-xhigh", "build"])
        self.assertNotIn("agents", server)
        for name in ("plan", "plan-GPT-xhigh", "build"):
            before = original["agent"][name]
            after = server["agent"][name]
            self.assertEqual(list(after), list(before))
            expected = dict(before["permission"])
            if name != "build":
                expected.update(execute="deny", opencode_api="deny")
                self.assertEqual(list(after["permission"]),
                                 ["edit", "webfetch", "websearch_cited", "codesearch", "task", "execute", "opencode_api"])
            else:
                self.assertEqual(list(after["permission"]), ["edit"])
                self.assertEqual(list(after["permission"]["edit"].items()),
                                 [("*", "allow"), ("*.env", "deny"), ("*.env.*", "deny")])
            self.assertEqual(after, dict(before, permission=expected))
            self.assertEqual(list(after["permission"].items()), list(expected.items()))
            for action, value in before["permission"].items():
                if isinstance(value, dict):
                    self.assertEqual(list(after["permission"][action].items()), list(value.items()))
            translated = intake.legacy_agent(after)["permissions"]
            base_rows = intake.legacy_agent(before)["permissions"]
            additions = [] if name == "build" else [
                {"action": "execute", "resource": "*", "effect": "deny"},
                {"action": "opencode_api", "resource": "*", "effect": "deny"}]
            self.assertEqual(translated, base_rows + additions)

    def test_rendered_agent_overlapping_patterns_survive_native_translation_without_sorting(self):
        frozen = intake.PACKET / "overlays/global-root.jsonc.source"
        frozen_bytes = frozen.read_bytes()
        fixture = self.source / frozen.relative_to(ROOT)
        raw = fixture.read_text()
        original = json.loads(raw)
        permission = {
            "websearch_cited": "allow",
            "bash": {"git status*": "allow", "*": "ask", "git *": "deny"},
            "edit": {"*.env.example": "allow", "*": "deny", "*.env": "ask"},
            "task": {"plan-reviewer": "allow", "*": "deny"},
        }
        build_permission = {"webfetch": "deny", "edit": permission["edit"]}
        for name, replacement in (("plan", permission), ("build", build_permission)):
            before = json.dumps(original["agent"][name]["permission"], separators=(",", ":"))
            after = json.dumps(replacement, separators=(",", ":"))
            self.assertEqual(raw.count('"permission":' + before), 1)
            raw = raw.replace('"permission":' + before, '"permission":' + after, 1)
        fixture.write_text(raw)
        server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl"))
        expected = [
            ("websearch_cited", "*", "allow"),
            ("shell", "git status*", "allow"), ("shell", "*", "ask"), ("shell", "git *", "deny"),
            ("edit", "*.env.example", "allow"), ("edit", "*", "deny"), ("edit", "*.env", "ask"),
            ("subagent", "plan-reviewer", "allow"), ("subagent", "*", "deny"),
            ("execute", "*", "deny"), ("opencode_api", "*", "deny"),
        ]
        rows = intake.legacy_agent(server["agent"]["plan"])["permissions"]
        self.assertEqual([(row["action"], row["resource"], row["effect"]) for row in rows], expected)
        self.assertEqual(list(server["agent"]["plan"]["permission"]),
                         ["websearch_cited", "bash", "edit", "task", "execute", "opencode_api"])
        build = intake.legacy_agent(server["agent"]["build"])["permissions"]
        self.assertEqual([(row["action"], row["resource"], row["effect"]) for row in build],
                         [("webfetch", "*", "deny"), ("edit", "*.env.example", "allow"),
                          ("edit", "*", "deny"), ("edit", "*.env", "ask")])
        for action, resource in (("shell", "git status --short"), ("edit", "secrets.env.example"),
                                 ("subagent", "plan-reviewer"), ("execute", "anything"), ("opencode_api", "anything")):
            matching = [row["effect"] for row in rows if row["action"] == action and fnmatch.fnmatchcase(resource, row["resource"])]
            self.assertEqual(matching[-1], "deny", (action, resource))
        self.assertEqual(frozen.read_bytes(), frozen_bytes)

    def test_current_valid_server_render_is_byte_identical_to_prior_order_preserving_recipe(self):
        template = (self.source / PREFIX / "server.jsonc.tmpl.source").read_text()
        marker = '{{- $_ = unset $base.provider "anthropic" -}}'
        prior = (
            '{{- $original := include "configs/opencode-v2/macos-2.4.5/specialist-intake/overlays/global-root.jsonc.source" -}}\n'
            '{{- $base := $original | fromJson -}}\n'
            '{{- $_ := unset $base "plugin" -}}\n'
            '{{- $_ = set $base "experimental" (dict "subagent_depth" 1) -}}\n'
            '{{- $agents := regexFind `(?s)"agent":\\{.*\\n  \\}` $original -}}\n'
            '{{- $agents = regexReplaceAll `("task":\\{[^{}\\n]*\\})` $agents `${1},"execute":"deny","opencode_api":"deny"` -}}\n'
        )
        self.assertEqual(template.count(marker), 1)
        prior += marker + template.split(marker, 1)[1]
        expected = self.render(PREFIX + "/server.jsonc.tmpl.source", text=prior.encode())
        self.assertEqual(self.render(MANAGED + "opencode.jsonc.tmpl"), expected)

    def test_planner_additions_leave_unrelated_agent_task_maps_untouched(self):
        fixture = self.source / intake.PACKET.relative_to(ROOT) / "overlays/global-root.jsonc.source"
        original = fixture.read_text()
        before, after = original.rsplit("\n  }", 1)
        unrelated = {"mode": "subagent", "permission": {"task": {"*": "ask", "plan-reviewer": "allow"}}}
        changed = before + ',\n    "unrelated":' + json.dumps(unrelated, separators=(",", ":")) + "\n  }" + after
        self.assertEqual(json.loads(changed)["agent"]["unrelated"], unrelated)
        fixture.write_text(changed)
        server = intake.jsonc(self.render(MANAGED + "opencode.jsonc.tmpl"))
        self.assertEqual(server["agent"]["unrelated"], unrelated)
        self.assertEqual(list(server["agent"]["unrelated"]["permission"]["task"].items()),
                         [("*", "ask"), ("plan-reviewer", "allow")])
        for name in ("plan", "plan-GPT-xhigh"):
            self.assertEqual(server["agent"][name]["permission"]["execute"], "deny")
            self.assertEqual(server["agent"][name]["permission"]["opencode_api"], "deny")

    def test_each_required_planner_independently_refuses_missing_reformatted_or_duplicate_maps(self):
        fixture = self.source / intake.PACKET.relative_to(ROOT) / "overlays/global-root.jsonc.source"
        original = fixture.read_text()
        before, after = original.rsplit("\n  }", 1)
        unrelated = ',\n    "unrelated":{"permission":{"task":{"*":"allow"}}}'
        populated = before + unrelated + "\n  }" + after
        for name in ("plan", "plan-GPT-xhigh"):
            row = re.search(r'^    "' + re.escape(name) + r'":.*$', populated, re.M)[0]
            task = re.search(r'"task":\{[^{}\n]*\}', row)[0]
            cases = {
                "missing-agent": populated.replace(row + "\n", "", 1),
                "missing-task": populated.replace(row, row.replace('"task":', '"other_task":', 1), 1),
                "multiline-agent": populated.replace(row, row.replace(',"permission":', ',\n      "permission":', 1), 1),
                "spaced-task": populated.replace(row, row.replace('"task":{', '"task": {', 1), 1),
                "multiline-task": populated.replace(row, row.replace('"task":{', '"task":{\n        ', 1), 1),
                "duplicate-agent": populated.replace(row, row + "\n" + row, 1),
                "duplicate-task": populated.replace(row, row.replace(task, task + "," + task, 1), 1),
            }
            for defect, changed in cases.items():
                with self.subTest(planner=name, defect=defect):
                    json.loads(changed)
                    fixture.write_text(changed)
                    result = self.chezmoi(["execute-template"], self.data(MAC, True),
                                         (self.source / MANAGED / "opencode.jsonc.tmpl").read_bytes())
                    self.assertNotEqual(result.returncode, 0)
                    self.assertRegex(result.stderr.decode(), r"native planner(?: task)? source shape/count: " + re.escape(name))

    def test_agent_block_extraction_does_not_reemit_following_top_level_member(self):
        fixture = self.source / intake.PACKET.relative_to(ROOT) / "overlays/global-root.jsonc.source"
        original = fixture.read_text()
        ending = '\n  }\n}\n'
        self.assertTrue(original.endswith(ending))
        changed = original[:-len(ending)] + '\n  },\n  "followingTopLevel":{\n    "marker":"kept once"\n  }\n}\n'
        self.assertEqual(json.loads(changed)["followingTopLevel"], {"marker": "kept once"})
        fixture.write_text(changed)
        rendered = self.render(MANAGED + "opencode.jsonc.tmpl")
        server = intake.jsonc(rendered)
        self.assertEqual(server["followingTopLevel"], {"marker": "kept once"})
        self.assertEqual(rendered.count(b'"followingTopLevel"'), 1)
        self.assertEqual(list(server["agent"]), ["plan", "plan-GPT-xhigh", "build"])

    def test_exact_target_manifest_and_selected_hold_metadata(self):
        manifest = json.loads((ROOT / PREFIX / "deployment-targets.json").read_bytes())
        rows = manifest["targets"]
        self.assertEqual(len(rows), 61)
        self.assertEqual(len({row["target"] for row in rows}), len(rows))
        for row in rows:
            self.assertTrue((ROOT / row["source"]).is_file())
            self.assertNotIn("..", Path(row["target"]).parts)
            self.assertFalse(row["target"].startswith("/"))
            self.assertEqual(row["mode"], "0755" if row["target"].startswith("bin/") else "0644")
        hook = self.render(".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl").decode()
        release = json.loads((ROOT / PREFIX / "release.json").read_bytes())
        self.assertIn("formula='" + release["formula"] + "'", hook)
        self.assertIn("version='" + release["version"] + "'", hook)
        self.assertNotIn("2.4.5", hook)

    def test_global_retirement_manifest_is_exact_files_and_maintenance_only(self):
        manifest = json.loads((ROOT / PREFIX / "deployment-targets.json").read_bytes())
        retirement = json.loads((ROOT / manifest["retirementSource"]).read_bytes())
        self.assertEqual(set(retirement), {"schemaVersion", "format", "selector", "platform", "targetRoot", "selected", "unselected"})
        self.assertEqual(retirement["schemaVersion"], 1)
        self.assertEqual(retirement["format"], "opencode-macos-global-retirements")
        self.assertEqual(retirement["selector"], "opencode_macos_v2")
        self.assertEqual(retirement["platform"], "darwin")
        self.assertEqual(retirement["targetRoot"], "home")
        old_payloads = {".config/opencode/" + name for name in intake.PINS}
        old_plugins = {".config/opencode/plugins/" + name for name in (
            "opencode-feature-ci-reminder.js", "opencode-quota-anthropic-compat.js", "opencode-agent-attestation.js",
            "opencode-permission-capture.js", "opencode-websearch-cited-compat.js")}
        self.assertEqual(set(retirement["selected"]), old_payloads | old_plugins |
                         {".config/opencode/tui.json", ".config/opencode/opencode-quota/quota-toast.json"})
        native_payloads = {name.replace("/agents/", "/agent/").replace("/skills/", "/skill/") for name in old_payloads}
        self.assertEqual(set(retirement["unselected"]), native_payloads | {
            ".config/opencode/macos-v2/launch.sh", ".config/opencode/macos-v2/host-effective-agents.jsonc",
            ".config/opencode/opencode-quota/settings.jsonc"})
        self.assertEqual(len(retirement["selected"]), 29)
        self.assertEqual(len(retirement["unselected"]), 25)
        self.assertNotIn("operatorLaunchCheck", manifest)
        self.assertNotIn("conditionalRemovalSource", manifest)
        contract = json.loads((ROOT / PREFIX / "public-contracts.json").read_bytes())["sharedProjectDependencies"]
        self.assertEqual(contract["packages"], {"jsonc-parser": "3.3.1", "picomatch": "4.0.7"})
        self.assertEqual(contract["nodeMinimumMajor"], 24)
        self.assertEqual(contract["pnpm"], "11.0.8")
        self.assertTrue(contract["frozenLockfile"])
        self.assertTrue(contract["scriptsAndHooksDisabled"])
        self.assertTrue(contract["credentialFreeIsolation"])
        self.assertFalse(contract["ordinaryLaunchInstallation"])
        self.assertFalse(contract["committedNodeModules"])
        for side in ("selected", "unselected"):
            self.assertEqual(len(retirement[side]), len(set(retirement[side])))
            for name in retirement[side]:
                self.assertFalse(Path(name).is_absolute())
                self.assertNotIn("..", Path(name).parts)
                self.assertFalse(any(character in name for character in "*?[]\\"))
                self.assertTrue(Path(name).suffix)
        for name in (MANAGED + "opencode-profile.sh.tmpl", MANAGED + "macos-v2/launch.sh.tmpl", *LAUNCHERS):
            output = self.render(name).decode()
            for obsolete in ("operator.py", "check-launch", "active.json", "enrolled", "postimage"):
                self.assertNotIn(obsolete, output)

    def test_populated_forward_inverse_retirement_with_real_maintenance_api(self):
        spec = importlib.util.spec_from_file_location("deployment_retirement_operator", ROOT / "assets/opencode-macos-cutover.py")
        operator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(operator)
        private = self.root / "private-handoff"
        private.mkdir(mode=0o700)
        raw = (ROOT / PREFIX / "global-retirements.json").read_bytes()
        record = json.loads(raw)
        deployment = json.loads((ROOT / PREFIX / "deployment-targets.json").read_bytes())
        source_image = {"type": "file", "mode": 0o644, "gitMode": "100644",
                        "sha256": hashlib.sha256(raw).hexdigest(),
                        "blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
        manifest = {"deployment": deployment, "retirements": record,
                    "retirementSource": {"source": "df", "path": PREFIX + "/global-retirements.json",
                                         "image": source_image, "bytes": base64.b64encode(raw).decode()}}

        def apply(selector):
            result = self.chezmoi(["apply", "--exclude", "scripts"], self.data(MAC, selector))
            self.assertEqual(result.returncode, 0, result.stderr.decode())

        def desired(names, selector):
            result = self.chezmoi(["dump", "--format", "json", "--include", "files",
                                   *[str(self.home / name) for name in names]], self.data(MAC, selector))
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            dumped = json.loads(result.stdout)
            images, contents = {}, {}
            for name in names:
                row = dumped[name]
                self.assertEqual(row["type"], "file")
                data = row["contents"].encode()
                contents[name] = data
                images[name] = {"type": "file", "mode": row["perm"], "sha256": hashlib.sha256(data).hexdigest()}
            return images, contents

        def assert_images(images, contents):
            for name, expected in images.items():
                actual, data = operator.inspect(self.home / name)
                self.assertEqual(actual, expected, name)
                self.assertEqual(data, contents[name], name)

        siblings = {".config/opencode/agents/unmanaged.md": b"unmanaged agent\n",
                    ".config/opencode/agent/unmanaged.md": b"unmanaged native agent\n",
                    ".config/opencode/skills/prompt-engineer/unmanaged.md": b"unmanaged legacy reference\n",
                    ".config/opencode/skill/prompt-engineer/unmanaged.md": b"unmanaged native reference\n",
                    ".config/opencode/plugins/unmanaged.js": b"unmanaged plugin\n",
                    ".config/opencode/macos-v2/unmanaged.json": b"{}\n",
                    ".config/opencode/opencode-quota/unmanaged.json": b"{}\n"}
        for name, content in siblings.items():
            put(self.home / name, content)
            (self.home / name).chmod(0o600)

        def assert_siblings():
            for name, content in siblings.items():
                self.assertEqual((self.home / name).read_bytes(), content)
                self.assertEqual(stat.S_IMODE((self.home / name).stat().st_mode), 0o600)

        def assert_discovery(selected):
            for identifier in intake.SPECIALISTS:
                paths = [self.home / ".config/opencode" / directory / (identifier + ".md")
                         for directory in ("agent", "agents")]
                self.assertEqual([file.parent.name for file in paths if file.is_file()],
                                 ["agent" if selected else "agents"])
            for identifier in intake.BUNDLES:
                paths = [self.home / ".config/opencode" / directory / identifier / "SKILL.md"
                         for directory in ("skill", "skills")]
                self.assertEqual([file.parent.parent.name for file in paths if file.is_file()],
                                 ["skill" if selected else "skills"])
            for name in record["selected"]:
                if "/plugins/" in name:
                    self.assertEqual((self.home / name).exists(), not selected)

        apply(False)
        old_images, old_contents = desired(record["selected"], False)
        common_names = [".config/opencode/opencode.jsonc", ".config/opencode/opencode-profile.sh",
                        ".config/dotfiles/versions/plannotator", "bin/opencode-plannotator", "bin/opencode-plannotator-custom"]
        common_images, common_contents = desired(common_names, False)
        selected_images, selected_contents = desired([row["target"] for row in deployment["targets"]], True)
        native_images = {name: selected_images[name] for name in record["unselected"]}
        native_contents = {name: selected_contents[name] for name in record["unselected"]}
        self.assertEqual(len(old_images), 29)
        self.assertEqual(len(native_images), 25)
        assert_images(old_images, old_contents)
        assert_discovery(False)
        assert_siblings()
        journal = {"globalQualified": {"selected": old_images, "unselected": native_images}}
        operator.global_retirements(private, manifest, journal, home=self.home)
        self.assertTrue(all(not (self.home / name).exists() for name in record["selected"]))
        self.assertEqual(set(journal["globalRetirements"]["selected"]), set(record["selected"]))
        for name, row in journal["globalRetirements"]["selected"].items():
            self.assertEqual(row["state"], "removed")
            self.assertEqual(row["pre"], old_images[name])
            self.assertEqual(base64.b64decode(row["preBytes"]), old_contents[name])
        apply(True)
        assert_images(selected_images, selected_contents)
        assert_images(native_images, native_contents)
        assert_discovery(True)
        assert_siblings()
        operator.global_retirements(private, manifest, journal, home=self.home, reverse=True)
        assert_images(old_images, old_contents)
        self.assertTrue(all(not (self.home / name).exists() for name in record["unselected"]))
        self.assertTrue(journal["globalRetirements"]["recovered"])
        self.assertTrue(all(row["state"] == "restored" for row in journal["globalRetirements"]["selected"].values()))
        self.assertTrue(all(row["state"] == "removed" for row in journal["globalRetirements"]["unselected"].values()))
        apply(False)
        assert_images(old_images, old_contents)
        assert_images(common_images, common_contents)
        assert_discovery(False)
        assert_siblings()
        self.assertTrue(all(not (self.home / name).exists() for name in record["unselected"]))
        persisted = json.loads((private / "journal.json").read_bytes())
        self.assertEqual(persisted, journal)
        self.assertEqual(stat.S_IMODE((private / "journal.json").stat().st_mode), 0o600)

    def test_populated_non_mac_apply_retains_v1_and_unmanaged_siblings(self):
        retirement = json.loads((ROOT / PREFIX / "global-retirements.json").read_bytes())
        self.assertEqual(retirement["platform"], "darwin")
        for platform in PLATFORMS[1:]:
            with self.subTest(platform=platform):
                sibling = self.home / ".config/opencode/skills/prompt-engineer/unmanaged.md"
                put(sibling, b"preserve non-Mac sibling\n")
                sibling.chmod(0o600)
                before = None
                for selector in (None, False, True):
                    result = self.chezmoi(["apply", "--exclude", "scripts"], self.data(platform, selector))
                    self.assertEqual(result.returncode, 0, result.stderr.decode())
                    actual = {name: ((self.home / name).read_bytes(), stat.S_IMODE((self.home / name).stat().st_mode))
                              for name in retirement["selected"]}
                    if before is None:
                        before = actual
                    self.assertEqual(actual, before)
                    self.assertTrue(all(not (self.home / name).exists() for name in retirement["unselected"]))
                    self.assertEqual(sibling.read_bytes(), b"preserve non-Mac sibling\n")
                    self.assertEqual(stat.S_IMODE(sibling.stat().st_mode), 0o600)

    def selected_images(self):
        manifest = json.loads((ROOT / PREFIX / "deployment-targets.json").read_bytes())
        images = {}
        for row in manifest["targets"]:
            source = self.source / row["source"]
            self.assertTrue(stat.S_ISREG(source.lstat().st_mode))
            emitted = self.render(row["source"]) if source.name.endswith(".tmpl") else source.read_bytes()
            images[row["target"]] = (emitted, int(row["mode"], 8))
        return manifest, images

    def validate_installed_closure(self, manifest, images):
        names = [row["target"] for row in manifest["targets"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), set(images))
        for row in manifest["targets"]:
            expected = row["source"].replace("private_dot_config/", ".config/", 1).replace("dot_local/", ".local/", 1)
            expected = expected.removesuffix(".tmpl").replace("/executable_", "/")
            self.assertEqual(row["target"], expected)
            target = self.home / row["target"]
            self.assertTrue(stat.S_ISREG(target.lstat().st_mode))
            self.assertFalse(any(parent.is_symlink() for parent in target.parents if parent != self.home.parent))
            data, mode = images[row["target"]]
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), mode)
            self.assertEqual(row["mode"], format(mode, "04o"))
            self.assertEqual(hashlib.sha256(target.read_bytes()).digest(), hashlib.sha256(data).digest())
        server = intake.jsonc((self.home / ".config/opencode/opencode.jsonc").read_bytes())
        roots = []
        for plugin in server["plugins"]:
            package = plugin if isinstance(plugin, str) else plugin["package"]
            if not package.startswith("file://"):
                continue
            package_root = Path(package.removeprefix("file://"))
            relative = (package_root / "package.json").relative_to(self.home).as_posix()
            self.assertIn(relative, images)
            metadata = json.loads((package_root / "package.json").read_bytes())
            self.assertEqual(metadata["type"], "module")
            self.assertFalse(metadata.get("dependencies"))
            self.assertFalse(metadata.get("scripts"))
            roots.append(package_root / metadata["main"])
        self.assertEqual(len(roots), 4)
        visited = set()
        pending = roots[:]
        while pending:
            module = pending.pop().resolve()
            if module in visited:
                continue
            visited.add(module)
            self.assertIn(module.relative_to(self.home).as_posix(), images)
            text = module.read_text()
            for dependency in re.findall(r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)["']([^"']+)["']''', text):
                if dependency.startswith("node:"):
                    continue
                self.assertTrue(dependency.startswith("."), dependency)
                imported = (module.parent / dependency).resolve()
                self.assertTrue(imported.is_relative_to(self.home))
                self.assertTrue(imported.is_file(), str(imported))
                pending.append(imported)
        return {file.relative_to(self.home).as_posix() for file in visited}

    def test_complete_deployment_import_closure_regular_files_hashes_modes_and_negatives(self):
        manifest, images = self.selected_images()
        for name, (data, mode) in images.items():
            put(self.home / name, data)
            (self.home / name).chmod(mode)
        visited = self.validate_installed_closure(manifest, images)
        required = {name for name in images if name.endswith((".js", ".mjs")) and "/compat/" in name}
        self.assertTrue(required <= visited)
        self.assertIn(".config/opencode/compat/agent-attestation/sources.mjs", visited)
        self.assertIn(".config/opencode/attestation/approvals.mjs", visited)
        shared = {name for name in images if "/attestation/shared/" in name}
        self.assertEqual({Path(name).name for name in shared},
                         {"commands.mjs", "process.mjs", "records.mjs", "source.mjs", "storage.mjs"})
        self.assertEqual({name for name in images if "/attestation/" in name}, shared | {".config/opencode/attestation/approvals.mjs"})
        runtime_modules = {name for name in images if name.endswith((".js", ".mjs")) and
                           ("/compat/" in name or "/attestation/" in name)}
        self.assertEqual(runtime_modules, visited | {".config/opencode/attestation/shared/source.mjs"})
        self.assertFalse(any("auth-choice" in name or "dcp-output" in name or "node_modules" in name for name in images))
        for mutate in (
            lambda rows: rows.append(dict(rows[0])),
            lambda rows: rows.pop(),
            lambda rows: rows[0].update(target=".config/unowned-target"),
            lambda rows: rows[0].update(source="private_dot_config/opencode/compat/auth-choice/server.js"),
        ):
            changed_manifest = json.loads(json.dumps(manifest))
            mutate(changed_manifest["targets"])
            with self.assertRaises(AssertionError):
                self.validate_installed_closure(changed_manifest, images)
        resolver = self.home / ".config/opencode/compat/agent-attestation/sources.mjs"
        original = resolver.read_bytes()
        resolver.write_bytes(original + b"\n")
        with self.assertRaises(AssertionError):
            self.validate_installed_closure(manifest, images)
        resolver.write_bytes(original)
        resolver.chmod(0o755)
        with self.assertRaises(AssertionError):
            self.validate_installed_closure(manifest, images)
        resolver.chmod(0o644)
        resolver.unlink()
        with self.assertRaises(FileNotFoundError):
            self.validate_installed_closure(manifest, images)
        resolver.symlink_to(self.home / ".config/opencode/compat/agent-attestation/collector.mjs")
        with self.assertRaises(AssertionError):
            self.validate_installed_closure(manifest, images)
        resolver.unlink()
        broken = original + b"\nimport './absent-module.mjs';\n"
        put(resolver, broken)
        changed = dict(images)
        changed[resolver.relative_to(self.home).as_posix()] = (broken, 0o644)
        with self.assertRaises(AssertionError):
            self.validate_installed_closure(manifest, changed)

    @unittest.skipUnless(shutil.which("git"), "Git is required for disposable worktree inheritance")
    def test_shared_commit_new_worktree_launch_has_no_enrollment_or_config_writes(self):
        target, operator = self.launch_fixture()
        repository = self.root / "project"
        repository.mkdir()
        git_env = dict(self.env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(self.root / "empty-gitconfig"),
                       GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                       GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid")
        put(self.root / "empty-gitconfig", "")

        def git(*arguments, text=None):
            result = subprocess.run([shutil.which("git"), "-C", str(repository), *arguments], input=text,
                                    env=git_env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        def commit(message, parent=None):
            git("add", "--", ".opencode/opencode.jsonc", "product.txt")
            tree = git("write-tree")
            revision = git("commit-tree", tree, *(["-p", parent] if parent else []), text=message + "\n")
            git("update-ref", "HEAD", revision)
            return revision

        git("init", "-b", "main")
        old = b'{"agent":{"build":{"model":"openai/gpt-6.1-sol"}}}\n'
        put(repository / ".opencode/opencode.jsonc", old)
        put(repository / "product.txt", "unrelated product\n")
        before = commit("fixture v1")
        migrated = (intake.PACKET / "overlays/dotfiles-project.jsonc.source").read_bytes()
        put(repository / ".opencode/opencode.jsonc", migrated)
        after = commit("fixture shared v2", before)
        fresh = self.root / "fresh-worktree"
        legacy = self.root / "old-worktree"
        git("worktree", "add", "-b", "fresh", str(fresh), after)
        git("worktree", "add", "-b", "old", str(legacy), before)
        self.assertEqual((fresh / ".opencode/opencode.jsonc").read_bytes(), migrated)
        self.assertFalse((fresh / "node_modules").exists())
        put(fresh / "product.txt", "later product edit\n")

        def snapshot(root):
            return {file.relative_to(root).as_posix(): (file.read_bytes(), stat.S_IMODE(file.stat().st_mode))
                    for file in root.rglob("*") if file.is_file() and ".git" not in file.relative_to(root).parts}

        launchers = []
        for name in LAUNCHERS:
            output = self.home / Path(name).name.removeprefix("executable_").removesuffix(".tmpl")
            write_executable(output, self.render(name).decode())
            launchers.append(shlex.quote(str(output)))
        commands = ['. ' + shlex.quote(str(target / "opencode-profile.sh")) + '; opencode', *launchers]
        frozen_home, frozen_project = snapshot(self.home), snapshot(fresh)
        for command in commands:
            result = subprocess.run(["/bin/bash", "-c", command + ' --auto "two words"'], env=self.env,
                                    cwd=fresh, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("binary <--auto> <two words>", result.stdout)
            self.assertFalse(operator.exists())
            self.assertFalse(operator.with_name("active.json").exists())
            self.assertEqual(snapshot(self.home), frozen_home)
            self.assertEqual(snapshot(fresh), frozen_project)
        self.assertEqual((legacy / ".opencode/opencode.jsonc").read_bytes(), old)

    def test_selected_hold_reconciles_only_exact_release_with_stub_commands(self):
        release = json.loads((ROOT / PREFIX / "release.json").read_bytes())
        formula = release["formula"]
        version = release["version"]
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        prefix = self.root / "keg"
        write_executable(prefix / "bin/opencode", '#!/bin/sh\nprintf "%s\\n" "${BINARY_VERSION:-$SELECTED_VERSION}"\n')
        (fake_bin / "opencode").symlink_to(prefix / "bin/opencode")
        write_executable(fake_bin / "brew", "#!" + sys.executable + "\n"
                         'import json, os, sys\nfrom pathlib import Path\n'
                         'args = sys.argv[1:]\n'
                         'with open(os.environ["BREW_LOG"], "a") as log:\n'
                         '    log.write(json.dumps(args) + "\\n")\n'
                         'formula = os.environ["SELECTED_FORMULA"]\n'
                         'name = os.environ["SELECTED_FORMULA_NAME"]\n'
                         'pin = Path(os.environ["PIN"])\n'
                         'if args == ["list", "--versions", formula]:\n'
                         '    print(name + " " + os.environ.get("INSTALLED_VERSION", os.environ["SELECTED_VERSION"]))\n'
                         'elif args == ["--prefix", formula]:\n'
                         '    print(os.environ["KEG"])\n'
                         'elif args == ["list", "--pinned"]:\n'
                         '    if pin.is_file(): print(name)\n'
                         'elif args == ["pin", formula]:\n'
                         '    pin.touch()\n'
                         'else:\n'
                         '    sys.exit(90)\n')
        hook = self.home / "pin.sh"
        put(hook, self.render(".chezmoiscripts/run_after_macos-opencode-pin.sh.tmpl"))
        log = self.root / "brew-argv.jsonl"
        self.env.update(PATH=str(fake_bin) + os.pathsep + os.defpath, KEG=str(prefix), PIN=str(self.root / "pin"),
                        BREW_LOG=str(log), SELECTED_FORMULA=formula, SELECTED_FORMULA_NAME=release["formulaName"],
                        SELECTED_VERSION=version)
        version_query = ["list", "--versions", formula]
        prefix_query = ["--prefix", formula]
        pins_query = ["list", "--pinned"]
        major, minor, _ = map(int, version.split("."))
        refusals = (({"INSTALLED_VERSION": "1.19.6"}, [version_query]),
                    ({"INSTALLED_VERSION": "2.4.5"}, [version_query]),
                    ({"BINARY_VERSION": f"{major}.{minor + 1}.0"}, [version_query, prefix_query]))

        def calls():
            return [json.loads(line) for line in log.read_text().splitlines()]

        for extra, expected_queries in refusals:
            with self.subTest(refusal=extra):
                log.write_text("")
                result = self.shell('/bin/bash ' + shlex.quote(str(hook)), **extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / "pin").exists())
                self.assertEqual(calls(), expected_queries)
        log.write_text("")
        result = self.shell('/bin/bash ' + shlex.quote(str(hook)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "pin").is_file())
        first_calls = [version_query, prefix_query, pins_query, ["pin", formula], pins_query, version_query]
        self.assertEqual(calls(), first_calls)
        self.assertEqual(calls().count(["pin", formula]), 1)
        result = self.shell('/bin/bash ' + shlex.quote(str(hook)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "pin").is_file())
        repeat_queries = [version_query, prefix_query, pins_query, pins_query, version_query]
        self.assertEqual(calls(), first_calls + repeat_queries)
        self.assertEqual(calls().count(["pin", formula]), 1)

    def test_default_shell_and_both_launchers_preserve_args_without_maintenance_dependency(self):
        target, operator = self.launch_fixture()
        self.assertFalse(operator.exists())
        self.assertFalse(operator.with_name("active.json").exists())
        commands = ['. ' + shlex.quote(str(target / "opencode-profile.sh")) + '; opencode "$@"']
        for name in LAUNCHERS:
            output = self.home / Path(name).name.removeprefix("executable_").removesuffix(".tmpl")
            write_executable(output, self.render(name).decode())
            commands.append(shlex.quote(str(output)) + ' "$@"')
        for command in commands:
            for args in ([], ["--auto", "--agent", "special-builder", "two words"]):
                result = self.shell('set -- ' + " ".join(map(shlex.quote, args)) + '; ' + command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("operator", result.stdout)
                self.assertIn("binary" + "".join(" <" + arg + ">" for arg in args) + "\n", result.stdout)
                self.assertIn("dir=unset prompt=unset", result.stdout)
                if "plannotator" in command:
                    self.assertIn("trusted-opencode-env", result.stdout)
                    self.assertIn("pin=0.29.20", result.stdout)
                    if "-custom" in command:
                        self.assertIn("pool=custom port=19410-19419", result.stdout)
                    else:
                        self.assertIn("pool=build port=19400-19409", result.stdout)
                failure = self.shell(command, OPENCODE_BIN=str(self.root / "absent-binary"))
                self.assertNotEqual(failure.returncode, 0)
                self.assertNotIn("binary\n", failure.stdout)
        self.assertFalse(operator.parent.exists())

    @unittest.skipUnless(shutil.which("zsh"), "zsh is unavailable")
    def test_normal_zsh_route_resolves_binary_without_recursing_into_function(self):
        target, _ = self.launch_fixture()
        self.env.pop("OPENCODE_BIN")
        result = subprocess.run([shutil.which("zsh"), "-f", "-c", '. "$1"; opencode --auto "two words"',
                                 "zsh", str(target / "opencode-profile.sh")], env=self.env, cwd=self.home,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("binary <--auto> <two words>", result.stdout)

    def test_nondefault_profiles_and_conflicting_config_reject_before_persistence(self):
        target, _ = self.launch_fixture()
        profile = shlex.quote(str(target / "opencode-profile.sh"))
        private = self.home / ".config/opencode/opencode.env"
        put(private, "unchanged\n")
        for invocation in ("opencode_profile set defaults anthropic-api", "opencode_profile anthropic-api",
                           "opencode_profile set api-fallback", "opencode_profile set other"):
            result = self.shell('. ' + profile + '; ' + invocation)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(private.read_text(), "unchanged\n")
        for extra in ({"OPENCODE_CONFIG": "/operator/keep.jsonc"}, {"OPENCODE_CONFIG_DIR": "/operator/profile"},
                      {"OPENCODE_PROFILES": "defaults anthropic-api"}):
            result = self.shell('. ' + profile + '; opencode; rc=$?; printf "config=%s dir=%s\\n" "${OPENCODE_CONFIG-}" "${OPENCODE_CONFIG_DIR-}"; exit "$rc"', **extra)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("operator [", result.stdout)
            self.assertEqual(private.read_text(), "unchanged\n")
            if "OPENCODE_CONFIG" in extra:
                self.assertIn("config=/operator/keep.jsonc", result.stdout)


if __name__ == "__main__":
    unittest.main()
