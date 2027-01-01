"""Offline consumer checks; enabled wiring uses DOTFILES_REVIEW_LOOP_V2_PREPARED_PACKAGE."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tests.support.fixtures import isolated_environment


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / ".opencode/compat/review-loop-v2"
FIXTURE = ROOT / "tests/support/test_review_loop_v2_consumer.mjs"
PREPARED_INPUT = "DOTFILES_REVIEW_LOOP_V2_PREPARED_PACKAGE"
COMMIT = "263c5a1137584b2840be6463c0a1d2012710de28"
DIGEST = "646f8fc6d39941f1768733bd6c731ecad3898f2062d6ef102bad30d88332ce2e"
# This fixed order matches the owner's Node localeCompare ordering.
PAYLOAD = (
    "package.json", "pnpm-lock.yaml", "README.md",
    "src/admission.mjs", "src/coordinator.mjs", "src/gate.mjs", "src/git.mjs",
    "src/grammar.mjs", "src/index.mjs", "src/observe.mjs", "src/ownership.mjs",
    "src/policy.mjs", "src/state.mjs", "src/store.mjs",
)
OPTIONS = {
    "source": "./.opencode/compat/review-loop-v2",
    "options": {
        "enabled": False,
        "policyPath": ".opencode/opencode-tooling.config.jsonc",
        "capabilities": {"shellObservation": True, "bareMarkerCompatibility": True},
    },
}


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


def read_json(file_path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(file_path.read_bytes(), object_pairs_hook=unique)


def aggregate(files):
    entries = [[name, files[name]] for name in PAYLOAD]
    return hashlib.sha256(json.dumps(
        entries, ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def check_options(directory):
    file_path = directory / "options.inactive.json"
    require(not file_path.is_symlink(), "symlinked consumer options")
    require(json.dumps(read_json(file_path), sort_keys=True) ==
            json.dumps(OPTIONS, sort_keys=True), "invalid inactive consumer options")


def check_snapshot(directory, tracked=()):
    require(not directory.is_symlink(), "symlinked snapshot directory")
    allowed = {*PAYLOAD, "snapshot.json", "options.inactive.json"}
    excluded = {"node_modules", ".runtime", ".snapshot.lock"}
    for name in tracked:
        require(name in allowed, f"unexpected tracked snapshot file: {name}")
    for current, directories, files in os.walk(directory, followlinks=False):
        for name in [*directories, *files]:
            file_path = Path(current) / name
            relative = file_path.relative_to(directory).as_posix()
            if relative in excluded:
                require(not file_path.is_symlink(), f"symlinked excluded root: {relative}")
                if name in directories:
                    directories.remove(name)
                continue
            require(not file_path.is_symlink(), f"symlinked snapshot path: {relative}")
            require(relative == "src" or relative in allowed,
                    f"unexpected snapshot path: {relative}")
    manifest_path = directory / "snapshot.json"
    require(manifest_path.is_file(), "missing manifest")
    manifest = read_json(manifest_path)
    require(set(manifest) == {"schema", "package", "source", "files", "digest"},
            "invalid manifest fields")
    require(type(manifest["schema"]) is int and manifest["schema"] == 1, "invalid schema")
    require(manifest["package"] == {"name": "review-loop-v2", "version": "0.1.0"},
            "invalid package identity")
    require(manifest["source"] == {"commit": COMMIT, "packagePath": "plugins/review-loop-v2"},
            "invalid source identity")
    files = manifest["files"]
    require(isinstance(files, dict) and set(files) == set(PAYLOAD), "invalid payload allowlist")
    for name in PAYLOAD:
        require(isinstance(files[name], str) and re.fullmatch(r"[0-9a-f]{64}", files[name]),
                f"invalid hash: {name}")
        file_path = directory / name
        require(file_path.is_file(), f"missing payload: {name}")
        require(hashlib.sha256(file_path.read_bytes()).hexdigest() == files[name],
                f"payload hash mismatch: {name}")
    require(aggregate(files) == DIGEST, "independent aggregate pin mismatch")
    require(manifest["digest"] == DIGEST, "exporter digest mismatch")
    check_options(directory)


def copy_snapshot(destination):
    destination.mkdir()
    for name in (*PAYLOAD, "snapshot.json", "options.inactive.json"):
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACKAGE / name, target)


def validate_prepared(value):
    directory = Path(value).expanduser()
    require(directory.is_absolute(), f"{PREPARED_INPUT} must be an absolute directory")
    require(directory.is_dir() and not directory.is_symlink(), "invalid prepared package directory")
    directory = directory.resolve()
    require(not directory.is_relative_to(ROOT), "prepared package must be outside the workspace")
    require(all(part.name != "node_modules" and not (part / ".git").exists()
                for part in (directory, *directory.parents)),
            "prepared package must be outside workspace/dependency trees")
    for current, directories, files in os.walk(directory, followlinks=False):
        for name in [*directories, *files]:
            file_path = Path(current) / name
            if file_path.is_symlink():
                require(file_path.resolve(strict=True).is_relative_to(directory),
                        f"prepared symlink escapes tree: {file_path.relative_to(directory)}")
            else:
                require(file_path.is_dir() or file_path.is_file(), "special file in prepared package")
    for name in ("package.json", "pnpm-lock.yaml"):
        require(not (directory / name).is_symlink(), f"symlinked prepared {name}")
        require((directory / name).read_bytes() == (PACKAGE / name).read_bytes(),
                f"prepared {name} differs from pinned snapshot")
    modules = directory / "node_modules"
    require(modules.is_dir() and not modules.is_symlink(), "missing real prepared node_modules")
    for name, version in (("jsonc-parser", "3.3.1"), ("picomatch", "4.0.7")):
        metadata = read_json(modules / name / "package.json")
        require(metadata.get("name") == name and metadata.get("version") == version,
                f"wrong prepared dependency: {name} requires {version}")
    return directory


def stage_modules(prepared, target):
    shutil.copytree(prepared / "node_modules", target, symlinks=True)
    for current, directories, files in os.walk(target, followlinks=False):
        for name in [*directories, *files]:
            file_path = Path(current) / name
            if file_path.is_symlink() and os.path.isabs(os.readlink(file_path)):
                resolved = (prepared / "node_modules" / file_path.relative_to(target)).resolve()
                require(resolved.is_relative_to(prepared / "node_modules"),
                        "dependency link targets non-module prepared data")
                replacement = target / resolved.relative_to(prepared / "node_modules")
                file_path.unlink()
                file_path.symlink_to(os.path.relpath(replacement, file_path.parent))
            if file_path.is_symlink():
                require(file_path.resolve(strict=True).is_relative_to(target.resolve()),
                        "staged dependency symlink escapes node_modules")


class ReviewLoopV2IntegrityTests(unittest.TestCase):
    def test_pinned_snapshot(self):
        result = subprocess.run(
            ["git", "ls-files", "-z", "--", str(PACKAGE.relative_to(ROOT))],
            cwd=ROOT, capture_output=True, check=True,
        )
        prefix = PACKAGE.relative_to(ROOT).as_posix() + "/"
        tracked = [item.decode().removeprefix(prefix) for item in result.stdout.split(b"\0") if item]
        check_snapshot(PACKAGE, tracked)

    def test_inactive_and_repo_only(self):
        check_options(PACKAGE)
        for directory in (ROOT, ROOT / ".opencode"):
            for name in ("config.json", "config.jsonc", "opencode.json", "opencode.jsonc"):
                config = directory / name
                if config.exists():
                    self.assertNotIn("review-loop-v2", config.read_text(encoding="utf-8"))
        patterns = {line.strip() for line in (ROOT / ".chezmoiignore").read_text(encoding="utf-8").splitlines()}
        for pattern in (".opencode/compat/review-loop-v2", ".opencode/compat/review-loop-v2/**"):
            self.assertTrue(pattern in patterns, f"missing explicit repo-only exclusion: {pattern}")
        for relpath, expected in ((".opencode/compat/review-loop-v2/package.json", 1),
                                  (".opencode/package.json", 0)):
            with self.subTest(relpath=relpath):
                ignored = subprocess.run(
                    ["git", "check-ignore", "--no-index", "--", relpath],
                    cwd=ROOT, capture_output=True,
                )
                self.assertEqual(ignored.returncode, expected, ignored.stderr.decode())

    def test_tamper_fixtures(self):
        def wrong_commit(directory, manifest):
            manifest["source"]["commit"] = "0" * 40

        def wrong_source_path(directory, manifest):
            manifest["source"]["packagePath"] = "../review-loop-v2"

        def wrong_package(directory, manifest):
            manifest["package"]["version"] = "0.1.1"

        def coordinated(directory, manifest):
            payload = directory / "src/index.mjs"
            payload.write_bytes(payload.read_bytes() + b"\n")
            manifest["files"]["src/index.mjs"] = hashlib.sha256(payload.read_bytes()).hexdigest()
            manifest["digest"] = aggregate(manifest["files"])

        def missing(directory, manifest):
            (directory / "src/index.mjs").unlink()

        def modified(directory, manifest):
            (directory / "README.md").write_bytes(b"tampered")

        def extra(directory, manifest):
            (directory / "src/extra.mjs").write_bytes(b"export default {}")

        def traversal(directory, manifest):
            manifest["files"]["../escape"] = "0" * 64

        def options(directory, manifest):
            value = read_json(directory / "options.inactive.json")
            value["options"]["enabled"] = True
            (directory / "options.inactive.json").write_text(json.dumps(value))

        def schema(directory, manifest):
            manifest["schema"] = True

        def digest(directory, manifest):
            manifest["digest"] = "0" * 64

        def field(directory, manifest):
            manifest["unexpected"] = True

        for mutate in (wrong_commit, wrong_source_path, wrong_package, coordinated, missing, modified, extra,
                       traversal, options, schema, digest, field):
            with self.subTest(mutation=mutate.__name__), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary) / "snapshot"
                copy_snapshot(directory)
                manifest = read_json(directory / "snapshot.json")
                mutate(directory, manifest)
                (directory / "snapshot.json").write_text(json.dumps(manifest))
                with self.assertRaises((AssertionError, OSError, ValueError)):
                    check_snapshot(directory)

    def test_symlinks_rejected(self):
        for name in ("snapshot.json", "src/index.mjs", "src"):
            with self.subTest(path=name), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary) / "snapshot"
                copy_snapshot(directory)
                file_path = directory / name
                moved = Path(temporary) / "original"
                file_path.rename(moved)
                try:
                    file_path.symlink_to(moved, target_is_directory=moved.is_dir())
                except OSError as error:
                    self.skipTest(f"symlink creation unavailable: {error}")
                with self.assertRaisesRegex(AssertionError, "symlinked"):
                    check_snapshot(directory)

    def test_tracked_excluded_payload_rejected(self):
        with self.assertRaisesRegex(AssertionError, "unexpected tracked"):
            check_snapshot(PACKAGE, ["node_modules/extra.mjs"])

    def test_invalid_consumer_options(self):
        mutations = (
            ("source", "./elsewhere"), ("enabled", True), ("enabled", 0),
            ("policyPath", "../foreign.jsonc"), ("shellObservation", False),
            ("bareMarkerCompatibility", False), ("bareMarkerCompatibility", 1),
        )
        for key, value in mutations:
            with self.subTest(field=key, value=value), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                options = json.loads(json.dumps(OPTIONS))
                target = options if key == "source" else options["options"]
                if key in ("shellObservation", "bareMarkerCompatibility"):
                    target = options["options"]["capabilities"]
                target[key] = value
                (directory / "options.inactive.json").write_text(json.dumps(options))
                with self.assertRaisesRegex(AssertionError, "invalid inactive"):
                    check_options(directory)

    def test_prepared_input_validation(self):
        with tempfile.TemporaryDirectory(prefix="review-loop-v2-prepared-validation-") as temporary:
            directory = Path(temporary).resolve()
            for name in ("package.json", "pnpm-lock.yaml"):
                shutil.copyfile(PACKAGE / name, directory / name)
            for name, version in (("jsonc-parser", "3.3.1"), ("picomatch", "4.0.7")):
                dependency = directory / "node_modules" / name
                dependency.mkdir(parents=True)
                (dependency / "package.json").write_text(json.dumps({"name": name, "version": version}))
            self.assertEqual(validate_prepared(str(directory)), directory)
            for name in ("package.json", "pnpm-lock.yaml"):
                with self.subTest(metadata=name):
                    original = (directory / name).read_bytes()
                    (directory / name).write_bytes(original + b"\n")
                    with self.assertRaisesRegex(AssertionError, "differs from pinned"):
                        validate_prepared(str(directory))
                    (directory / name).write_bytes(original)
            metadata = directory / "node_modules/picomatch/package.json"
            original = metadata.read_bytes()
            metadata.write_text('{"name":"picomatch","version":"0.0.0"}')
            with self.assertRaisesRegex(AssertionError, "wrong prepared dependency"):
                validate_prepared(str(directory))
            metadata.write_bytes(original)
            for value in ("", "relative/package", str(ROOT), str(PACKAGE)):
                with self.subTest(input=value), self.assertRaises(AssertionError):
                    validate_prepared(value)
            escaped = directory / "node_modules/escape"
            try:
                escaped.symlink_to(directory.parent, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlink creation unavailable: {error}")
            with self.assertRaises((AssertionError, OSError)) as rejection:
                validate_prepared(str(directory))
            if isinstance(rejection.exception, OSError):
                self.assertEqual(getattr(rejection.exception, "winerror", None), 448)
            else:
                self.assertIn("symlink escapes", str(rejection.exception))

    def test_prepared_input_os_refusal(self):
        with tempfile.TemporaryDirectory(prefix="review-loop-v2-os-refusal-") as temporary:
            directory = Path(temporary).resolve()
            escaped = directory / "escape"
            refusal = OSError("untrusted mount point")
            refusal.winerror = 448
            original_resolve = Path.resolve
            original_is_symlink = Path.is_symlink

            def resolve(file_path, *args, **kwargs):
                if file_path == escaped:
                    raise refusal
                return original_resolve(file_path, *args, **kwargs)

            def is_symlink(file_path):
                return file_path == escaped or original_is_symlink(file_path)

            with patch.object(Path, "resolve", resolve), \
                    patch.object(Path, "is_symlink", is_symlink), \
                    patch.object(os, "walk", return_value=[(str(directory), [], ["escape"])]):
                with self.assertRaises(OSError) as rejection:
                    validate_prepared(str(directory))
            self.assertIs(rejection.exception, refusal)


class ReviewLoopV2NativeConsumerTests(unittest.TestCase):
    def run_fixture(self, mode, prepared=None):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node >=24 unavailable; native consumer wiring unverified")
        version_environment = {key: value for key, value in os.environ.items()
                               if key in {"PATH", "SYSTEMROOT", "SystemRoot", "WINDIR"}}
        version = subprocess.run([node, "--version"], env=version_environment,
                                 capture_output=True, text=True, check=True, timeout=15)
        if int(version.stdout.lstrip("v").split(".")[0]) < 24:
            self.skipTest("Node >=24 required; native consumer wiring unverified")
        with isolated_environment(prefix="review-loop-v2-consumer-") as fixture:
            directory = fixture.root / "snapshot"
            copy_snapshot(directory)
            if prepared:
                stage_modules(prepared, directory / "node_modules")
            policy = fixture.root / "policy.jsonc"
            policy.write_bytes((ROOT / ".opencode/opencode-tooling.config.jsonc").read_bytes())
            environment = {
                key: value for key, value in fixture.env.items()
                if key in {"PATH", "HOME", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                           "XDG_DATA_HOME", "XDG_STATE_HOME", "TMPDIR", "TMP", "TEMP",
                           "SYSTEMROOT", "SystemRoot", "WINDIR"}
            }
            result = subprocess.run(
                [node, str(FIXTURE), mode, str(directory), str(policy), str(fixture.root)],
                cwd=fixture.root, env=environment, capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f"PASS {mode}", result.stdout)

    def test_dependency_free_inert(self):
        self.run_fixture("inert")

    def test_real_dependency_enabled(self):
        value = os.environ.get(PREPARED_INPUT)
        if value is None:
            self.skipTest(f"enabled wiring unverified: set {PREPARED_INPUT} to a prepared package")
        prepared = validate_prepared(value)
        self.run_fixture("enabled", prepared)


if __name__ == "__main__":
    unittest.main()
