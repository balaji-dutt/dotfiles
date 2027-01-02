#!/usr/bin/env python3
import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SPEC = "@plannotator/opencode@{env:PLANNOTATOR_PIN_VERSION}"
DEPLOYMENT = "configs/opencode-v2/macos-deployment"
HOST = f"{DEPLOYMENT}/v1/opencode.jsonc.source"
VERSION_TARGET = "private_dot_config/dotfiles/versions/plannotator.tmpl"
INSTALLER = ".chezmoiscripts/run_onchange_after_install_plannotator.sh.tmpl"
NATIVE_GATE = 'and (eq .chezmoi.os "darwin") (get . "opencode_macos_v2" | default false)'
PROJECT = ".opencode/opencode.jsonc"
CONTAINER = (
    "private_Documents/development/container-dotfiles/dotfiles/"
    "private_dot_config/opencode/opencode.jsonc"
)
CLAUDE = "dot_claude/settings-base.json"
CONTAINER_CLAUDE = (
    "private_Documents/development/container-dotfiles/dotfiles/"
    "dot_claude/settings-base.json"
)
MANIFEST = "configs/host-ai-plugin-refresh.jsonc"


def single(pattern, text, label):
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f"{label}: expected one version, found {len(matches)}")
    return matches[0]


def native_source_check(root=ROOT):
    def contents(relative):
        return (root / relative).read_text(encoding="utf-8")

    release = json.loads(contents(f"{DEPLOYMENT}/release.json"))
    if release["plannotatorCLI"] != "0.29.20" or release["plannotatorPlugin"] != release["plannotatorCLI"]:
        raise ValueError("selected macOS CLI and plugin must match approved 0.29.20")
    captured = contents(f"{DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source")
    if captured.count("set -euo pipefail\n") != 1:
        raise ValueError("captured installer must contain exactly one strict-mode split delimiter")
    target = contents(VERSION_TARGET)
    installer = contents(INSTALLER)
    for relative, source in ((VERSION_TARGET, target), (INSTALLER, installer)):
        if NATIVE_GATE not in source or f'include "{DEPLOYMENT}/release.json"' not in source or ".plannotatorCLI" not in source:
            raise ValueError(f"{relative}: selected Darwin pin must follow staged release metadata")
    if "{{ .plannotator_version }}" not in target:
        raise ValueError("shared version template must retain canonical v1 CLI pin")
    if f'includeTemplate "{DEPLOYMENT}/v1/install-plannotator.sh.tmpl.source" . ' not in installer:
        raise ValueError("installer must retain canonical v1 CLI behavior")
    server = contents(f"{DEPLOYMENT}/server.jsonc.tmpl.source")
    if '(printf "@plannotator/opencode@%s" $release.plannotatorPlugin)' not in server:
        raise ValueError("selected server plugin must follow staged release metadata")
    for relative in (f"{DEPLOYMENT}/plannotator.tmpl.source", f"{DEPLOYMENT}/launch.sh.source"):
        if f'include "{DEPLOYMENT}/release.json"' not in contents(relative) or ".plannotatorCLI" not in contents(relative):
            raise ValueError(f"{relative}: selected launcher must follow staged CLI metadata")
    return release["plannotatorCLI"]


def source_check(root=ROOT, *, macos_v2=False):
    def contents(relative):
        return (root / relative).read_text(encoding="utf-8")

    version = single(r'^plannotator_version: "([0-9]+\.[0-9]+\.[0-9]+)"', contents(".chezmoidata.yaml"), "CLI")
    manifest = contents(MANIFEST)
    claude = single(r'"id": "plannotator@plannotator",\s*"scope": "user",\s*"version": "([0-9.]+)"', manifest, "Claude sentinel")
    opencode = single(r'"package": "@plannotator/opencode",\s*"version": "([0-9.]+)"', manifest, "OpenCode sentinel")
    if not all(v == version for v in (claude, opencode)):
        raise ValueError("CLI, Claude marketplace and both refresh sentinels must match")
    for relative in (CLAUDE, CONTAINER_CLAUDE):
        settings = json.loads(contents(relative))
        marketplace = settings["extraKnownMarketplaces"]["plannotator"]
        if not settings["enabledPlugins"].get("plannotator@plannotator"):
            raise ValueError(f"{relative}: Claude Plannotator plugin must remain enabled")
        if marketplace["autoUpdate"] is not False or marketplace["source"]["ref"] != f"v{version}":
            raise ValueError(f"{relative}: Claude marketplace tag must match CLI and disable autoUpdate")
    expected = f'"{SPEC}"'
    for relative in (HOST, PROJECT, CONTAINER):
        if contents(relative).count(expected) != 1:
            raise ValueError(f"{relative}: expected one shared Plannotator plugin spec")
    native_version = native_source_check(root)
    privacy = contents("private_dot_plannotator/modify_private_config.json")
    if 'set $config "share" "disabled"' not in privacy or 'set $config "jina" false' not in privacy:
        raise ValueError("host Plannotator privacy settings are missing")
    if 'set $config "claudeCodeMod" true' not in privacy or 'set $config "claudeCodeMod" false' in privacy:
        raise ValueError("host Plannotator Claude Code mod must be enabled")
    container_config = contents("private_Documents/development/container-dotfiles/devcontainers/gitlab.com/servers-homelab/homelab-IaC/dot_devcontainer/devcontainer.json.tmpl")
    for key, value in (("PLANNOTATOR_SHARE", "disabled"), ("PLANNOTATOR_JINA", "false"),
                       ("PLANNOTATOR_DATA_DIR", "/home/vscode/.plannotator")):
        if f'"{key}": "{value}"' not in container_config:
            raise ValueError(f"container {key} must be {value}")
    if '"PLANNOTATOR_CLAUDE_MOD"' in container_config:
        raise ValueError("container must not set PLANNOTATOR_CLAUDE_MOD")
    return native_version if macos_v2 else version


def runtime_check(version, home=Path.home(), *, claude_version=None):
    claude_version = version if claude_version is None else claude_version
    deployed = (home / ".config/dotfiles/versions/plannotator").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", deployed):
        raise ValueError("deployed Plannotator pin is invalid")
    if deployed != version:
        raise ValueError("deployed OpenCode pin differs from source CLI pin")
    runtime_pin = os.environ.get("PLANNOTATOR_PIN_VERSION", "")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", runtime_pin):
        raise ValueError("PLANNOTATOR_PIN_VERSION is missing or invalid")
    if runtime_pin != deployed:
        raise ValueError("PLANNOTATOR_PIN_VERSION differs from deployed pin")
    binary = shutil.which("plannotator")
    if binary is None:
        raise ValueError("plannotator CLI is missing from PATH")
    result = subprocess.run([binary, "--version"], check=True, capture_output=True, text=True)
    actual = single(r"(?<![0-9])([0-9]+\.[0-9]+\.[0-9]+)(?![0-9])", result.stdout, "CLI runtime")
    if actual != version:
        raise ValueError("PATH CLI differs from source CLI pin")
    config = json.loads((home / ".plannotator/config.json").read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("share") != "disabled" or config.get("jina") is not False:
        raise ValueError("deployed Plannotator privacy config is not disabled")
    if os.environ.get("PLANNOTATOR_SHARE", "disabled") != "disabled":
        raise ValueError("PLANNOTATOR_SHARE overrides disabled sharing")
    if os.environ.get("PLANNOTATOR_JINA", "false").lower() in ("true", "1"):
        raise ValueError("PLANNOTATOR_JINA overrides disabled Jina")
    if config.get("claudeCodeMod") is not True:
        raise ValueError("deployed Plannotator config does not enable the Claude Code mod")
    if os.environ.get("PLANNOTATOR_CLAUDE_MOD", "").strip().lower() in ("0", "false", "off", "disabled"):
        raise ValueError("PLANNOTATOR_CLAUDE_MOD overrides the enabled Claude Code mod")
    claude = shutil.which("claude")
    if claude is None:
        raise ValueError("Claude Code is missing from PATH; installed plugin cannot be verified")
    def inventory(*args):
        output = subprocess.run([claude, "plugin", *args, "--json"], check=True, capture_output=True, text=True)
        records = json.loads(output.stdout)
        if not isinstance(records, list):
            raise ValueError("Claude inventory must be an array")
        return records
    registrations = [entry for entry in inventory("marketplace", "list") if entry.get("name") == "plannotator"]
    if len(registrations) != 1 or registrations[0].get("ref") != f"v{claude_version}":
        raise ValueError("Claude marketplace registration has the wrong tag")
    installs = [entry for entry in inventory("list") if entry.get("id") == "plannotator@plannotator"]
    if len(installs) != 1 or installs[0].get("version") != claude_version or installs[0].get("enabled") is not True:
        raise ValueError("Claude installed Plannotator version/enablement differs from source marketplace pin")
    return binary


def main():
    parser = argparse.ArgumentParser(description="Check Plannotator version and privacy contracts")
    parser.add_argument("--runtime", action="store_true", help="also check this host's deployed CLI and settings")
    parser.add_argument("--macos-v2", action="store_true", help="select the staged macOS v2 CLI/plugin pin")
    args = parser.parse_args()
    try:
        version = source_check(macos_v2=args.macos_v2)
        if args.runtime:
            binary = runtime_check(version, claude_version=source_check())
            print(f"Plannotator {version}: source and {binary} agree")
        else:
            print(f"Plannotator {version}: source pins and privacy agree; selected macOS v2 CLI/plugin {native_source_check()}")
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        parser.exit(1, f"ERROR: Plannotator check failed: {exc}\n")


if __name__ == "__main__":
    main()
