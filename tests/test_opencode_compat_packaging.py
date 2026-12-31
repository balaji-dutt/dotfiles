from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlparse

from tests.support.fixtures import isolated_environment


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "private_dot_config/opencode"
MIRROR = ROOT / "private_Documents/development/container-dotfiles/dotfiles/private_dot_config/opencode"
FILES = (
    "compat/USAGE.md",
    "compat/auth-choice/package.json",
    "compat/auth-choice/package-lock.json",
    "compat/auth-choice/server.js",
    "compat/auth-choice/compat.mjs",
    "compat/auth-choice/auth/server.js",
    "compat/dcp-output/package.json",
    "compat/dcp-output/server.js",
    "compat/dcp-output/filter.mjs",
    "compat/agent-identity/package.json",
    "compat/agent-identity/server.js",
    "compat/agent-attestation/package.json",
    "compat/agent-attestation/server.js",
    "compat/agent-attestation/collector.mjs",
    "compat/agent-attestation/capture.mjs",
    "compat/agent-attestation/sources.mjs",
    "compat/websearch-cited/package.json",
    "compat/websearch-cited/server.js",
    "compat/websearch-cited/options.mjs",
    "compat/websearch-cited/credentials.mjs",
    "compat/websearch-cited/transport.mjs",
    "compat/websearch-cited/example-options.json",
    "compat/permission-capture/package.json",
    "compat/permission-capture/server.js",
    "compat/permission-capture/capture.mjs",
    "compat/permission-capture/records.mjs",
    "compat/permission-capture/storage.mjs",
)
ADAPTERS = ("agent-identity", "agent-attestation", "websearch-cited", "permission-capture")
ATTESTATION_SUPPORT = (
    "attestation/approvals.mjs",
    "attestation/shared/commands.mjs",
    "attestation/shared/process.mjs",
    "attestation/shared/records.mjs",
    "attestation/shared/storage.mjs",
)
AUTH = "@ex-machina/opencode-anthropic-auth"
AUTH_RANGE = ">=2.0.0-0 <3.0.0"


class OpenCodeCompatPackagingTests(unittest.TestCase):
    def test_exact_managed_sources_and_mirrors(self) -> None:
        for base in (SOURCE, MIRROR):
            actual = {
                item.relative_to(base).as_posix()
                for item in (base / "compat").rglob("*")
                if item.is_file() and "node_modules" not in item.relative_to(base).parts
            }
            self.assertEqual(actual, set(FILES))
        for relative in FILES:
            self.assertFalse((SOURCE / relative).is_symlink(), relative)
            self.assertFalse((MIRROR / relative).is_symlink(), relative)
            self.assertEqual((SOURCE / relative).read_bytes(), (MIRROR / relative).read_bytes())
            payload = (SOURCE / relative).read_text(encoding="utf-8")
            self.assertNotIn("/Users/balaji/.cache", payload)
            self.assertNotIn("/var/folders/", payload)

    def test_target_local_dependency_and_frozen_public_lock(self) -> None:
        package = json.loads((SOURCE / "compat/auth-choice/package.json").read_text())
        lock = json.loads((SOURCE / "compat/auth-choice/package-lock.json").read_text())
        self.assertTrue(package["private"])
        self.assertEqual(package["type"], "module")
        self.assertEqual(package["dependencies"], {AUTH: AUTH_RANGE})
        self.assertNotIn("scripts", package)
        self.assertNotIn("peerDependencies", package)
        self.assertEqual(lock["lockfileVersion"], 3)
        self.assertEqual(lock["packages"][""]["dependencies"], package["dependencies"])
        selected = lock["packages"][f"node_modules/{AUTH}"]
        self.assertEqual(selected["version"], "2.0.0-next.6")
        self.assertEqual(
            selected["integrity"],
            "sha512-DFxP7yBdklu99ghJutM+mYT/g3E7iSC0q4cYuhVRFCqNRs+UaXEB42iZdsJYpCzqOY8y1LgPLWgQcs0F0pWZTQ==",
        )
        for name, entry in lock["packages"].items():
            if not name:
                continue
            with self.subTest(package=name):
                self.assertFalse(entry.get("link", False))
                location = urlparse(entry["resolved"])
                self.assertEqual((location.scheme, location.hostname), ("https", "registry.npmjs.org"))
                self.assertIsNone(location.username)
                self.assertIsNone(location.password)
                self.assertIsNone(location.port)
                self.assertTrue(entry["integrity"].startswith("sha512-"))
        loader = (SOURCE / "compat/auth-choice/auth/server.js").read_text()
        helper = (SOURCE / "compat/auth-choice/compat.mjs").read_text()
        self.assertEqual(loader.strip(), "export { default } from '../node_modules/@ex-machina/opencode-anthropic-auth/dist/index.js';")
        self.assertIn("./node_modules/@ex-machina/opencode-anthropic-auth/dist/transform.js", helper)
        dcp = json.loads((SOURCE / "compat/dcp-output/package.json").read_text())
        self.assertTrue(dcp["private"])
        self.assertNotIn("dependencies", dcp)
        self.assertNotIn("scripts", dcp)
        for name in ADAPTERS:
            metadata = json.loads((SOURCE / f"compat/{name}/package.json").read_text())
            self.assertTrue(metadata["private"])
            self.assertEqual(metadata["type"], "module")
            self.assertEqual(metadata["main"], "server.js")
            for field in ("dependencies", "peerDependencies", "scripts"):
                self.assertNotIn(field, metadata)

    def test_unregistered_and_outside_autodiscovery(self) -> None:
        active = (
            "private_dot_config/opencode/opencode.jsonc",
            "private_dot_config/opencode/tui.json",
            ".opencode/opencode.jsonc",
            "private_Documents/development/container-dotfiles/dotfiles/private_dot_config/opencode/opencode.jsonc",
            "private_Documents/development/container-dotfiles/dotfiles/private_dot_config/opencode/tui.json",
        )
        for relative in active:
            with self.subTest(config=relative):
                text = (ROOT / relative).read_text(encoding="utf-8")
                self.assertNotIn("compat/auth-choice", text)
                self.assertNotIn("compat/dcp-output", text)
                self.assertNotIn("anthropic-tool-choice-compat", text)
                self.assertNotIn("dcp-output-compat", text)
                for name in ADAPTERS:
                    self.assertNotIn(f"compat/{name}", text)
                    self.assertNotIn(f"dotfiles-{name}-compat", text)
        for relative in FILES:
            self.assertNotIn("plugins", Path(relative).parts)
            self.assertNotIn("plugin", Path(relative).parts)

    def test_mirror_admission_is_exact_not_a_dependency_tree(self) -> None:
        raw = (ROOT / "configs/devcontainer-sync.jsonc").read_text()
        manifest = json.loads("\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("//")))
        item = next(item for item in manifest["shared"]["mirrors"] if item["name"] == "opencode-user-config")
        self.assertEqual({pattern for pattern in item["include"] if pattern.startswith("compat")}, set(FILES))
        self.assertTrue(item["cleanup_managed"])

    @unittest.skipUnless(shutil.which("chezmoi"), "chezmoi unavailable")
    def test_os_ignore_admits_assets_but_never_dependencies(self) -> None:
        for platform in ("windows", "linux", "darwin"):
            with self.subTest(platform=platform), isolated_environment() as fixture:
                env = fixture.env.copy()
                rendered = subprocess.run(
                    ["chezmoi", "--source", str(ROOT), "--override-data", json.dumps({"chezmoi": {"os": platform}}), "execute-template", "-f", str(ROOT / ".chezmoiignore")],
                    env=env, text=True, capture_output=True, timeout=30,
                )
                self.assertEqual(rendered.returncode, 0, rendered.stdout + rendered.stderr)
                source, target = fixture.root / "source", fixture.root / "target"
                source.mkdir(); target.mkdir()
                (source / ".chezmoiignore").write_text(rendered.stdout)
                for relative in FILES:
                    destination = source / "private_dot_config/opencode" / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text("synthetic")
                for prefix in (
                    "private_dot_config/opencode",
                    "private_Documents/development/container-dotfiles/dotfiles/private_dot_config/opencode",
                ):
                    for package_name in ("auth-choice", "permission-capture"):
                        destination = source / prefix / f"compat/{package_name}/node_modules/synthetic/index.js"
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_text("must stay unmanaged")
                config = fixture.root / "empty.toml"
                config.write_text("")
                managed = subprocess.run(
                    ["chezmoi", "--source", str(source), "--destination", str(target), "--config", str(config), "managed", "--path-style=relative", "--include=files"],
                    env=env, text=True, capture_output=True, timeout=30,
                )
                self.assertEqual(managed.returncode, 0, managed.stdout + managed.stderr)
                names = managed.stdout.splitlines()
                normalized = {name.replace("\\", "/") for name in names}
                for relative in FILES:
                    self.assertIn(f".config/opencode/{relative}", normalized)
                self.assertFalse(any("node_modules" in name for name in normalized))

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_new_adapter_import_closure_in_disposable_managed_targets(self) -> None:
        with isolated_environment() as fixture:
            for index, base in enumerate((SOURCE, MIRROR)):
                target = fixture.root / f"managed-{index}"
                closure = {item for item in FILES if any(item.startswith(f"compat/{name}/") for name in ADAPTERS)} | set(ATTESTATION_SUPPORT)
                for relative in closure:
                    destination = target / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    self.assertEqual((base / relative).read_bytes(), (SOURCE / relative).read_bytes())
                    shutil.copy2(base / relative, destination)
                for relative in closure:
                    if Path(relative).suffix not in (".js", ".mjs"):
                        continue
                    text = (target / relative).read_text()
                    for specifier in re.findall(r"(?:from\s*|import\s*)['\"]([^'\"]+)['\"]", text):
                        if specifier.startswith("."):
                            dependency = ((target / relative).parent / specifier).resolve()
                            self.assertTrue(dependency.is_relative_to(target.resolve()))
                            self.assertTrue(dependency.is_file(), f"{relative}: {specifier}")
                        else:
                            self.assertTrue(specifier.startswith("node:"), specifier)
                result = subprocess.run(
                    ["node", "--input-type=module", "-e", "import assert from 'node:assert/strict'; import {pathToFileURL} from 'node:url'; globalThis.fetch=()=>assert.fail('network'); for(const file of process.argv.slice(1)){const {default:p}=await import(pathToFileURL(file)); assert.equal(typeof p.id,'string'); assert.equal(typeof p.setup,'function'); assert.deepEqual(await p.server(),{}); await p.setup({app:{version:'2.0.28'},options:{}}); await p.setup({app:{version:'1.18.35'},options:{enabled:true}});}", *[str(target / f"compat/{name}/server.js") for name in ADAPTERS]],
                    cwd=fixture.root, env=fixture.env, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_offline_node_contracts_without_installed_dependencies(self) -> None:
        with isolated_environment() as fixture:
            result = subprocess.run(
                ["node", "--test", *[str(ROOT / f"tests/support/opencode_compat/{name}.test.mjs") for name in ("packaging", "filter", "identity", "attestation", "attestation-sources", "attestation-provenance", "attestation-prepared-sources", "websearch", "permission-capture")]],
                cwd=ROOT, env=fixture.env, capture_output=True, text=True, timeout=90,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
