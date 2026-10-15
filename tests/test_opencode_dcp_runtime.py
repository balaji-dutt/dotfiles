import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dcp_runtime_harness", ROOT / "assets/opencode-plugin-smoke.py")
HARNESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HARNESS)


@unittest.skipUnless(os.name == "posix", "private Unix checkout contracts")
class DcpRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="dcp-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.checkout = self.root / "checkout"
        self.checkout.mkdir(mode=0o700)
        self.profile = HARNESS.load_dcp_matrix()
        self.paths = ["package.json", "package-lock.json", "tests/logger/package.json"]
        self.status = " M package.json\0"
        self.head = self.profile["upstream_base"]
        self.branch = self.profile["branch"]
        self.package = {
            "name": "private-maintenance-name", "version": "3.2.0", "private": True,
            "workspaces": ["tests/logger"], "dependencies": {"public-fixture": "1.0.0"},
            "scripts": {"test": "never execute private source during preparation"},
            "repository": "private repository metadata", "maintenance": {"private": True},
        }
        self.workspace = {"name": "opencode-request-logger", "version": "0.1.0", "private": True, "dependencies": {"public-fixture": "1.0.0"}, "scripts": {"test": "private workspace source"}}
        self.lock = {
            "name": self.package["name"], "version": "3.2.0", "lockfileVersion": 3,
            "packages": {
                "": {"name": self.package["name"], "dependencies": self.package["dependencies"]},
                "tests/logger": {"name": "opencode-request-logger", "dependencies": self.workspace["dependencies"]},
                "node_modules/opencode-request-logger": {"resolved": "tests/logger", "link": True},
                "node_modules/public-fixture": {"version": "1.0.0", "resolved": "https://registry.npmjs.org/public-fixture/-/public-fixture-1.0.0.tgz", "integrity": "sha512-synthetic"},
            },
        }
        self.original_package = copy.deepcopy(self.package)
        self.original_package["name"] = "public-upstream-name"
        self.original_workspace = copy.deepcopy(self.workspace)
        self.original_lock = copy.deepcopy(self.lock)
        self.original_lock["name"] = self.original_lock["packages"][""]["name"] = "public-upstream-name"
        self.original_lock_bytes = (json.dumps(self.original_lock, indent=4) + "\n").encode()
        self.write_manifests()
        patch = mock.patch.object(HARNESS, "dcp_git", side_effect=self.git)
        self.git_mock = patch.start()
        self.addCleanup(patch.stop)

    def write_manifests(self):
        for relative, value in [("package.json", self.package), ("package-lock.json", self.lock), ("tests/logger/package.json", self.workspace)]:
            destination = self.checkout / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(value))

    def git(self, checkout, *arguments):
        self.assertEqual(checkout, self.checkout)
        if arguments == ("rev-parse", "--show-toplevel"):
            return str(self.checkout) + "\n"
        if arguments == ("rev-parse", "HEAD"):
            return self.head + "\n"
        if arguments == ("rev-parse", f"{self.profile['upstream_base']}:package-lock.json"):
            return hashlib.sha1(f"blob {len(self.original_lock_bytes)}\0".encode() + self.original_lock_bytes).hexdigest() + "\n"
        if arguments == ("branch", "--show-current"):
            return self.branch + "\n"
        if arguments[0] == "status":
            return self.status
        if arguments[0] == "ls-files":
            return "\0".join(self.paths) + "\0"
        if arguments[0] == "diff":
            return "synthetic private diff, never printed or sent to networked preparation"
        if arguments[0] == "show":
            name = arguments[1].split(":", 1)[1]
            return {"package.json": json.dumps(self.original_package), "package-lock.json": self.original_lock_bytes.decode(), "tests/logger/package.json": json.dumps(self.original_workspace)}[name]
        self.fail(f"unexpected Git inspection: {arguments}")

    def test_exact_source_and_dirty_diff_are_required(self):
        selected = HARNESS.dcp_source(self.checkout, self.profile)
        self.assertEqual(set(selected["files"]), set(self.paths))
        self.assertEqual(len(selected["source_sha256"]), 64)
        HARNESS.dcp_source(self.checkout, self.profile, selected["source_sha256"], selected["diff_sha256"])
        for field in ("head", "branch"):
            original = getattr(self, field)
            setattr(self, field, "unexpected")
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.dcp_source(self.checkout, self.profile)
            setattr(self, field, original)
        self.package["version"] = "changed"
        self.write_manifests()
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dcp_source(self.checkout, self.profile, selected["source_sha256"], selected["diff_sha256"])

    def test_unsafe_checkout_and_unapproved_diff_are_refused(self):
        self.checkout.chmod(0o755)
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dcp_source(self.checkout, self.profile)
        self.checkout.chmod(0o700)
        for status in ("?? outside-scope.txt\0", "R  old.ts\0new.ts\0", " D package.json\0"):
            self.status = status
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.dcp_source(self.checkout, self.profile)

    def test_secret_traversal_symlink_and_special_source_are_refused(self):
        original = self.paths.copy()
        for name in (".env", "auth.json", ".git/config", "../escape", "logs/output.json"):
            self.paths = [*original, name]
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.dcp_source(self.checkout, self.profile)
        self.paths = [*original, "tests/link.ts"]
        (self.checkout / "tests/link.ts").symlink_to(self.checkout / "package.json")
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dcp_source(self.checkout, self.profile)
        (self.checkout / "tests/link.ts").unlink()
        os.mkfifo(self.checkout / "tests/link.ts")
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dcp_source(self.checkout, self.profile)

    def test_dependency_only_preparation_strips_private_metadata_and_scripts(self):
        selected = HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])
        public = selected["manifests"]
        for value in public.values():
            self.assertNotIn("scripts", value)
            self.assertNotIn("repository", value)
            self.assertNotIn("maintenance", value)
        self.assertEqual(public["package.json"]["name"], "public-upstream-name")
        self.assertNotIn("private-maintenance-name", json.dumps(public))
        self.assertEqual(selected["lock_bytes"], self.original_lock_bytes)
        self.assertEqual(selected["identity"]["original_sha256"], selected["identity"]["staged_sha256"])
        self.assertNotEqual(selected["identity"]["working_sha256"], selected["identity"]["original_sha256"])

    def test_nonpublic_or_unfrozen_dependencies_are_refused(self):
        original = copy.deepcopy(self.lock)
        for key, value in [("resolved", "https://private.invalid/package.tgz"), ("resolved", "https://user:secret@registry.npmjs.org/package.tgz"), ("integrity", "sha1-synthetic")]:
            self.lock = copy.deepcopy(original)
            self.lock["packages"]["node_modules/public-fixture"][key] = value
            self.write_manifests()
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])
        self.lock = copy.deepcopy(original)
        self.lock["packages"]["node_modules/opencode-request-logger"]["resolved"] = "../../private-source"
        self.write_manifests()
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])
        self.lock = copy.deepcopy(original)
        self.package["dependencies"] = {"other": "1.0.0"}
        self.write_manifests()
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])

    def test_every_non_identity_lock_delta_is_refused_before_acquisition(self):
        selected = HARNESS.dcp_source(self.checkout, self.profile)
        original = copy.deepcopy(self.lock)
        variants = []
        for field, value in [("version", "2.0.0"), ("integrity", "sha512-other"), ("resolved", "https://registry.npmjs.org/other.tgz")]:
            changed = copy.deepcopy(original)
            changed["packages"]["node_modules/public-fixture"][field] = value
            variants.append(changed)
        changed = copy.deepcopy(original)
        changed["packages"]["extra"] = {}
        variants.append(changed)
        changed = copy.deepcopy(original)
        del changed["packages"]["node_modules/public-fixture"]
        variants.append(changed)
        changed = copy.deepcopy(original)
        changed["packages"][""]["dependencies"]["public-fixture"] = "2.0.0"
        variants.append(changed)
        for changed in variants:
            self.lock = changed
            self.write_manifests()
            selected = HARNESS.dcp_source(self.checkout, self.profile)
            with mock.patch.object(HARNESS, "image_identity") as image, mock.patch.object(HARNESS, "Containers") as containers:
                with self.assertRaises(HARNESS.Blocked):
                    HARNESS.prepare_dcp(mock.Mock(), self.root / "unused", HARNESS.load_matrix(), self.profile, HARNESS.Budget(900), containers, self.checkout, selected["source_sha256"], selected["diff_sha256"])
            image.assert_not_called()
            containers.execute.assert_not_called()

    def test_dependency_bearing_manifest_fields_are_frozen(self):
        original = copy.deepcopy(self.package)
        for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta", "overrides", "workspaces", "engines"):
            self.package = copy.deepcopy(original)
            self.package[field] = {"unexpected": "change"}
            self.write_manifests()
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])

    def test_missing_original_lock_and_corrupted_git_object_are_refused(self):
        (self.checkout / "package-lock.json").unlink()
        with self.assertRaises(OSError):
            HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])
        self.write_manifests()
        self.original_lock_bytes += b" "
        original_git = self.git

        def corrupt(checkout, *arguments):
            if arguments == ("rev-parse", f"{self.profile['upstream_base']}:package-lock.json"):
                return "0" * 40
            return original_git(checkout, *arguments)

        self.git_mock.side_effect = corrupt
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.dependency_only_manifests(self.checkout, self.profile["upstream_base"])

    def test_networked_container_never_receives_private_source(self):
        selected = HARNESS.dcp_source(self.checkout, self.profile)
        prepared = self.root / "prepared"
        prepared.mkdir(mode=0o700)
        owner = mock.Mock(owner="a" * 32)

        def container(image, mounts, *, network, arguments, timeout):
            self.assertEqual(network, "bridge")
            self.assertEqual(arguments, ["/fixtures/prepare.mjs", "--peer-policy", "legacy-peer-deps", "--lock-sha256", hashlib.sha256(self.original_lock_bytes).hexdigest()])
            self.assertTrue(all("source" not in str(item[0]) and item[0] != self.checkout for item in mounts))
            public = next(item[0] for item in mounts if item[1] == "/output")
            self.assertEqual(set(HARNESS.file_inventory(public)), set(self.paths))
            self.assertEqual((public / "package-lock.json").read_bytes(), self.original_lock_bytes)
            self.assertNotIn("private", (public / "package.json").read_text().replace('"private": true', ""))
            return json.dumps({"status": "dcp-dependencies-prepared", "scripts": "disabled", "install": "npm-ci", "pty": "/usr/bin/script", "lock_sha256": HARNESS.digest(public / "package-lock.json"), "peer_policy": "legacy-peer-deps", "npm_version": "11.19.0"})

        owner.execute.side_effect = container
        with mock.patch.object(HARNESS, "image_identity", return_value=("node@sha256:synthetic", {"architecture": "arm64"})), mock.patch.object(HARNESS, "acquire_runtime", side_effect=lambda host, *_args: {"version": host["version"]}):
            receipt = HARNESS.prepare_dcp(mock.Mock(), prepared, HARNESS.load_matrix(), self.profile, HARNESS.Budget(900), owner, self.checkout, selected["source_sha256"], selected["diff_sha256"])
        self.assertEqual(receipt["candidate"], selected)
        self.assertEqual(receipt["inventories"]["source"], selected["files"])
        self.assertEqual(owner.execute.call_count, 1)

    def test_actual_preparation_script_contracts_without_dependencies_or_docker(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is unavailable")
        result = subprocess.run([node, "--experimental-vm-modules", "--test", str(ROOT / "tests/support/opencode_dcp_runtime/prepare.test.mjs"), str(ROOT / "tests/support/opencode_dcp_runtime/terminal.test.mjs"), str(ROOT / "tests/support/opencode_dcp_runtime/requests.test.mjs"), str(ROOT / "tests/support/opencode_dcp_runtime/measurements.test.mjs")],
                                cwd=self.root, env={"HOME": str(self.root), "PATH": os.pathsep.join((str(Path(node).parent), "/usr/bin", "/bin"))},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def make_prepared(self):
        prepared = self.root / "prepared"
        prepared.mkdir(mode=0o700)
        shutil.copytree(self.checkout, prepared / "source")
        public = prepared / "public-dependencies"
        public.mkdir()
        (public / "package-lock.json").write_bytes(self.original_lock_bytes)
        (prepared / "hosts").mkdir()
        source = HARNESS.file_inventory(prepared / "source")
        expected = HARNESS.load_matrix()["image"]["platform_digests"]["arm64"]
        receipt = {"schema_version": 1, "owner": "a" * 32, "profile_sha256": HARNESS.digest(HARNESS.DCP_MATRIX), "foundation_matrix_sha256": HARNESS.digest(HARNESS.MATRIX),
                   "image": {"architecture": "arm64", "digest": expected, "image_id": "sha256:" + "b" * 64}, "image_reference": "node@" + expected,
                   "candidate": {"base": self.profile["upstream_base"], "files": source, "source_sha256": hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest(), "diff_sha256": "c" * 64},
                   "dependency_lock": {"base": self.profile["upstream_base"], "original_git_blob": hashlib.sha1(f"blob {len(self.original_lock_bytes)}\0".encode() + self.original_lock_bytes).hexdigest(),
                                       "original_sha256": hashlib.sha256(self.original_lock_bytes).hexdigest(), "staged_sha256": hashlib.sha256(self.original_lock_bytes).hexdigest(), "working_sha256": HARNESS.digest(prepared / "source/package-lock.json")},
                    "dependencies": {"status": "dcp-dependencies-prepared", "install": "npm-ci", "pty": "/usr/bin/script", "npm_version": "11.19.0", "peer_policy": "legacy-peer-deps", "lock_sha256": hashlib.sha256(self.original_lock_bytes).hexdigest(), "scripts": "disabled"},
                   "inventories": {"source": source, "public-dependencies": HARNESS.file_inventory(public), "hosts": {}}}
        HARNESS.write_json(prepared / "dcp-prepared.json", receipt)
        return prepared, receipt

    def test_dcp_build_refuses_changed_profile_image_inventory_or_policy_before_start(self):
        prepared, receipt = self.make_prepared()
        self.assertEqual(HARNESS.load_dcp_prepared(prepared, HARNESS.load_matrix()), receipt)
        for field, value in [("profile_sha256", "changed"), ("image_reference", "node:latest"), ("dependencies", {"scripts": "enabled"})]:
            corrupted = copy.deepcopy(receipt)
            corrupted[field] = value
            HARNESS.write_json(prepared / "dcp-prepared.json", corrupted)
            owner = mock.Mock()
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.build_dcp(mock.Mock(), prepared, self.root, HARNESS.load_matrix(), HARNESS.Budget(900), owner, {})
            owner.execute.assert_not_called()
        HARNESS.write_json(prepared / "dcp-prepared.json", receipt)
        (prepared / "source/package.json").write_text("changed")
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.load_dcp_prepared(prepared, HARNESS.load_matrix())

    def test_blocked_upstream_gate_cannot_be_reported_as_build_success(self):
        prepared, receipt = self.make_prepared()
        output = self.root / "run"
        output.mkdir()
        owner = mock.Mock()

        def execute(image, mounts, **options):
            self.assertEqual(options["network"], "none")
            self.assertEqual(options["arguments"], ["/fixtures/build.mjs"])
            self.assertTrue(mounts[0][2])
            return json.dumps({"status": "blocked", "scripts": "disabled", "network": "none", "gates": [{"name": "test", "code": 1}]})

        owner.execute.side_effect = execute
        client = mock.Mock()
        client.call.return_value = json.dumps({"Id": receipt["image"]["image_id"], "Os": "linux", "Architecture": "arm64", "RepoDigests": [receipt["image_reference"]]})
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.build_dcp(client, prepared, output, HARNESS.load_matrix(), HARNESS.Budget(900), owner, {})
        self.assertFalse((output / "dcp-built.json").exists())

    def test_dcp_platform_refusal_precedes_image_or_dependency_acquisition(self):
        client = mock.Mock()
        client.call.return_value = json.dumps({"Arch": "amd64", "Os": "linux", "Version": "synthetic"})
        with mock.patch.object(HARNESS, "public_bytes") as network:
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.image_identity(client, HARNESS.load_matrix(), HARNESS.Budget(900), architecture_policy="arm64")
        network.assert_not_called()
        self.assertEqual(client.call.call_count, 1)

    def test_dcp_receipt_requires_complete_candidate_and_lock_identity(self):
        prepared, receipt = self.make_prepared()
        variants = []
        for key in ("source_sha256", "diff_sha256", "base"):
            for value in (None, "", 123, "not-a-digest"):
                changed = copy.deepcopy(receipt)
                changed["candidate"][key] = value
                variants.append(changed)
            changed = copy.deepcopy(receipt)
            del changed["candidate"][key]
            variants.append(changed)
        for key in ("base", "original_git_blob", "working_sha256", "staged_sha256"):
            changed = copy.deepcopy(receipt)
            del changed["dependency_lock"][key]
            variants.append(changed)
        for key in ("status", "install", "pty", "npm_version"):
            changed = copy.deepcopy(receipt)
            del changed["dependencies"][key]
            variants.append(changed)
        changed = copy.deepcopy(receipt)
        changed["image"]["architecture"] = "amd64"
        variants.append(changed)
        for changed in variants:
            HARNESS.write_json(prepared / "dcp-prepared.json", changed)
            owner = mock.Mock()
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.build_dcp(mock.Mock(), prepared, self.root, HARNESS.load_matrix(), HARNESS.Budget(900), owner, {})
            owner.execute.assert_not_called()

    def test_dcp_build_refuses_changed_local_image_config_before_start(self):
        prepared, _ = self.make_prepared()
        client = mock.Mock()
        client.call.return_value = json.dumps({"Id": "sha256:" + "d" * 64, "Os": "linux", "Architecture": "arm64", "RepoDigests": []})
        owner = mock.Mock()
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.build_dcp(client, prepared, self.root, HARNESS.load_matrix(), HARNESS.Budget(900), owner, {})
        owner.execute.assert_not_called()

    def test_build_mode_uses_explicit_snapshot_without_requiring_live_checkout(self):
        with mock.patch.object(HARNESS, "validate_docker", side_effect=HARNESS.Blocked("after-parse")) as validate, mock.patch("builtins.print") as output:
            self.assertEqual(HARNESS.main(["dcp-build", "--prepared", str(self.root)]), 1)
        validate.assert_called_once()
        self.assertIn("after-parse", output.call_args.args[0])

    def test_source_inspection_requires_no_docker_or_network(self):
        with mock.patch.object(HARNESS, "docker_client_probe") as probe, mock.patch.object(HARNESS, "public_bytes") as network, mock.patch("builtins.print"):
            self.assertEqual(HARNESS.main(["dcp-source", "--checkout", str(self.checkout)]), 0)
        probe.assert_not_called()
        network.assert_not_called()

    def smoke_result(self, host):
        return {"status": "dcp-smoke-observed", "evidence": "actual-runtime", **host, "model_requests": 14,
                  "qualification": {"status": "blocked", "required_cases": dict.fromkeys(HARNESS.DCP_MISSING_CASES, "unavailable")},
                  "checks": {"tui": dict.fromkeys(("panel", "context", "stats", "manual_server_consumed_before_reload", "manual_file_retained_after_reload"), True),
                             "blocked_panel": True, "marker_transcript_retained_after_restart": True, "issue642": {"status": "unresolved"}, "issue655": "known-blocker-fail-closed",
                             **{name: {"block_count_increased": name == "allow" or name == "ask" and host["generation"] == 1, "active_blocks": int(name == "allow"), "frozen_input": True} for name in ("allow", "ask", "deny", "invalid")}}}

    def test_runtime_receipt_refuses_missing_server_tui_and_known_blocker_evidence(self):
        host = {"version": "2.0.28", "generation": 2}
        result = self.smoke_result(host)
        HARNESS.validate_dcp_result(result, host)
        variants = []
        for key in ("tui", "blocked_panel", "marker_transcript_retained_after_restart", "issue642", "issue655", "ask"):
            changed = copy.deepcopy(result)
            del changed["checks"][key]
            variants.append(changed)
        for qualification in ({}, {"status": "passed", "required_cases": {}}, {"status": "blocked", "required_cases": {}}, None):
            changed = copy.deepcopy(result)
            changed["qualification"] = qualification
            variants.append(changed)
        for value in (0, 25, True):
            changed = copy.deepcopy(result)
            changed["model_requests"] = value
            variants.append(changed)
        for changed in variants:
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.validate_dcp_result(changed, host)

    def test_runtime_mode_requires_both_explicit_snapshot_inputs(self):
        with mock.patch.object(HARNESS, "validate_docker", side_effect=HARNESS.Blocked("after-runtime-parse")) as validate, mock.patch("builtins.print") as output:
            self.assertEqual(HARNESS.main(["dcp-run", "--prepared", str(self.root), "--foundation-prepared", str(self.root)]), 1)
        validate.assert_called_once()
        self.assertIn("after-runtime-parse", output.call_args.args[0])

    def make_built(self):
        prepared, preparation = self.make_prepared()
        built = self.root / "built"
        built.mkdir(mode=0o700)
        package = built / "build-output/package"
        package.parent.mkdir()
        shutil.copytree(prepared / "source", package)
        artifact = HARNESS.file_inventory(package)
        result = {"status": "dcp-build-passed", "scripts": "disabled", "network": "none",
                  "candidate": {key: value for key, value in preparation["candidate"].items() if key != "files"},
                  "gates": [{"name": name, "code": 0} for name in ("test", "typecheck", "check:package", "format:check")],
                  "artifact_sha256": hashlib.sha256(json.dumps(artifact, sort_keys=True).encode()).hexdigest()}
        receipt = {"schema_version": 1, "owner": "e" * 32, "profile_sha256": HARNESS.digest(HARNESS.DCP_MATRIX), "prepared": str(prepared), "result": result, "artifact": artifact}
        HARNESS.write_json(built / "dcp-built.json", receipt)
        return built, receipt, preparation

    def test_changed_build_evidence_refuses_runtime_before_container_start(self):
        built, receipt, _ = self.make_built()
        self.assertEqual(HARNESS.load_dcp_built(built, HARNESS.load_matrix())[0], receipt)
        variants = []
        for key, value in (("artifact_sha256", "0" * 64), ("candidate", {}), ("gates", [])):
            changed = copy.deepcopy(receipt)
            changed["result"][key] = value
            variants.append(changed)
        changed = copy.deepcopy(receipt)
        changed["artifact"] = {}
        variants.append(changed)
        for changed in variants:
            HARNESS.write_json(built / "dcp-built.json", changed)
            owner = mock.Mock()
            with self.assertRaises(HARNESS.Blocked):
                HARNESS.execute_dcp_matrix(mock.Mock(), built, self.root, self.root, HARNESS.load_matrix(), HARNESS.Budget(3600), owner, {})
            owner.execute.assert_not_called()
        HARNESS.write_json(built / "dcp-built.json", receipt)
        (built / "build-output/package/package.json").write_text("tampered")
        with self.assertRaises(HARNESS.Blocked):
            HARNESS.load_dcp_built(built, HARNESS.load_matrix())

    def test_complete_smoke_retains_hosts_but_main_exits_nonzero(self):
        built, _, preparation = self.make_built()
        foundation = self.root / "foundation"
        foundation.mkdir()
        (foundation / "hosts").mkdir()
        foundation_receipt = {"image_reference": preparation["image_reference"], "image": preparation["image"], "files": {}}
        client = mock.Mock()
        client.call.return_value = json.dumps({"Id": preparation["image"]["image_id"], "Os": "linux", "Architecture": "arm64", "RepoDigests": [preparation["image_reference"]]})
        owner = mock.Mock(cleanup_errors=[])
        owner.execute.side_effect = [json.dumps(self.smoke_result(host)) for host in HARNESS.load_matrix()["hosts"]]
        with mock.patch.object(HARNESS, "load_prepared", return_value=foundation_receipt), mock.patch.object(HARNESS, "validate_docker", return_value=Path("/synthetic/docker")), mock.patch.object(HARNESS, "docker_client_probe", return_value={}), mock.patch.object(HARNESS, "validate_socket", return_value=Path("/synthetic/socket")), mock.patch.object(HARNESS, "DockerClient", return_value=client), mock.patch.object(HARNESS, "Containers", return_value=owner), mock.patch("builtins.print") as output:
            rc = HARNESS.main(["dcp-run", "--prepared", str(built), "--foundation-prepared", str(foundation), "--storage-parent", str(self.root)])
        self.assertEqual(rc, 1)
        report = json.loads(output.call_args.args[0])
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(len(report["dcp_runtime"]["hosts"]), 3)
        self.assertTrue(all(host["status"] == "dcp-smoke-observed" and host["qualification"]["status"] == "blocked" for host in report["dcp_runtime"]["hosts"]))
        self.assertEqual(owner.execute.call_count, 3)
        self.assertEqual(len(json.loads(Path(report["report_file"]).read_text())["dcp_runtime"]["hosts"]), 3)

    def test_private_build_output_is_retained_only_in_private_report(self):
        child = {"status": "blocked", "gates": [{"name": "test", "code": 1, "stdout": "synthetic-private-stdout", "stderr": "synthetic-private-stderr"}]}
        owner = mock.Mock(cleanup_errors=[])
        with mock.patch.object(HARNESS, "validate_docker", return_value=Path("/synthetic/docker")), mock.patch.object(HARNESS, "docker_client_probe", return_value={}), mock.patch.object(HARNESS, "validate_socket", return_value=Path("/synthetic/socket")), mock.patch.object(HARNESS, "DockerClient"), mock.patch.object(HARNESS, "Containers", return_value=owner), mock.patch.object(HARNESS, "build_dcp", side_effect=HARNESS.ChildFailed("synthetic-gate-failure", json.dumps(child))), mock.patch("builtins.print") as output:
            rc = HARNESS.main(["dcp-build", "--prepared", str(self.root), "--storage-parent", str(self.root)])
        self.assertEqual(rc, 1)
        printed = output.call_args.args[0]
        self.assertNotIn("synthetic-private-stdout", printed)
        self.assertNotIn("synthetic-private-stderr", printed)
        report = json.loads(Path(json.loads(printed)["report_file"]).read_text())
        self.assertEqual(report["child_evidence"], child)


if __name__ == "__main__":
    unittest.main()
