import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("plugin_smoke", ROOT / "assets/opencode-plugin-smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class RuntimeContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_client_environment_excludes_ambient_secrets_and_config(self):
        with mock.patch.dict(os.environ, {"DOCKER_HOST": "ssh://private", "DOCKER_CONTEXT": "private", "ANTHROPIC_API_KEY": "synthetic-poison", "HTTP_PROXY": "http://private", "SSH_AUTH_SOCK": "/private", "PATH": "/poison"}):
            environment = smoke.client_environment(self.root)
        self.assertEqual(set(environment), {"HOME", "DOCKER_CONFIG", "PATH", "TMPDIR", "LANG"})
        self.assertEqual(json.loads((self.root / "config/config.json").read_text()), {"auths": {}})
        self.assertEqual(list(Path(environment["PATH"]).iterdir()), [])
        if os.name == "posix":
            self.assertEqual((self.root / "config/config.json").stat().st_mode & 0o777, 0o600)

    @unittest.skipUnless(os.name == "posix", "local Unix socket contract")
    def test_socket_refuses_remote_missing_regular_and_foreign_owner(self):
        for endpoint in ["tcp://127.0.0.1:2375", "ssh://private", "relative", str(self.root / "missing")]:
            with self.subTest(endpoint=endpoint), self.assertRaises(smoke.Blocked):
                smoke.validate_socket(endpoint)
        regular = self.root / "regular"
        regular.touch()
        with self.assertRaises(smoke.Blocked): smoke.validate_socket(regular)
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        endpoint = self.root / "sock"
        sock.bind(str(endpoint))
        self.assertEqual(smoke.validate_socket(endpoint), endpoint.resolve())
        with mock.patch.object(smoke.os, "getuid", return_value=os.getuid() + 1000):
            if endpoint.stat().st_uid != 0:
                with self.assertRaises(smoke.Blocked): smoke.validate_socket(endpoint)

    def test_docker_wrapper_and_relative_path_are_refused(self):
        with self.assertRaises(smoke.Blocked): smoke.validate_docker("docker")
        wrapper = self.root / "docker"
        wrapper.write_text("#!/bin/sh\nexit 0\n")
        wrapper.chmod(0o700)
        with self.assertRaises(smoke.Blocked): smoke.validate_docker(wrapper)

    @unittest.skipUnless(os.name == "posix", "POSIX executable and Unix socket contracts")
    def test_explicit_client_controls_and_contamination_refusal(self):
        endpoint = self.root / "sock"
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        sock.bind(str(endpoint))
        executable = Path(sys.executable).absolute()
        client = smoke.DockerClient(executable, endpoint, self.root / "client")
        with mock.patch.object(smoke, "run_command", return_value="synthetic") as run:
            client.call("version")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:5], [str(executable), "--config", str(client.root / "config"), "--host", "unix://" + str(endpoint.resolve())])
        (client.root / "empty-path/helper").touch()
        with self.assertRaises(smoke.Blocked): client.call("version")
        (client.root / "empty-path/helper").unlink()
        smoke.write_json(client.root / "config/config.json", {"credsStore": "synthetic"})
        with self.assertRaises(smoke.Blocked): client.call("version")

    def test_acquisition_origin_and_integrity(self):
        for url in ["http://registry.npmjs.org/a", "https://example.com/a", "https://user:pass@registry.npmjs.org/a", "https://registry.npmjs.org:444/a"]:
            with self.subTest(url=url), self.assertRaises(smoke.Blocked): smoke.validate_public_url(url)
        smoke.validate_public_url("https://registry.npmjs.org/@opencode/cli")
        value = b"synthetic"
        integrity = "sha512-" + base64.b64encode(hashlib.sha512(value).digest()).decode()
        smoke.verify_integrity(value, integrity)
        with self.assertRaises(smoke.Blocked): smoke.verify_integrity(b"other", integrity)
        with self.assertRaises(smoke.Blocked): smoke.verify_integrity(value, "sha1-other")

    def archive(self, names):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for name, kind in names:
                member = tarfile.TarInfo(name)
                if kind == "link": member.type = tarfile.SYMTYPE; member.linkname = "../../outside"
                else: member.size = 1
                archive.addfile(member, None if kind == "link" else io.BytesIO(b"a"))
        return buffer.getvalue()

    def test_archive_escape_links_duplicates_and_expansion_refused(self):
        for names in [[("/package/a", "file")], [("package/../outside", "file")], [("package/a", "link")], [("package/a", "file"), ("package/./a", "file")], [("package\\a", "file")]]:
            with self.subTest(names=names), self.assertRaises(smoke.Blocked): smoke.extract_archive(self.archive(names), self.root / "output")
        with mock.patch.object(smoke, "MAX_EXPANDED", 0), self.assertRaises(smoke.Blocked): smoke.extract_archive(self.archive([("package/a", "file")]), self.root / "output")
        smoke.extract_archive(self.archive([("package/a", "file")]), self.root / "output")
        self.assertEqual((self.root / "output/package/a").read_bytes(), b"a")

    def container(self):
        return {"HostConfig": {"NetworkMode": "none", "ReadonlyRootfs": True, "RestartPolicy": {"Name": "no"}, "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges"], "IpcMode": "private", "Memory": 2 * 1024**3, "NanoCpus": 2 * 10**9, "PidsLimit": 128, "Tmpfs": {"/sandbox": "rw,nosuid,nodev,exec,mode=0700", "/tmp": "rw,nosuid,nodev"}}, "Mounts": [{"Type": "bind", "Source": str(self.root), "Destination": "/fixtures", "RW": False}], "Config": {"WorkingDir": "/sandbox", "Entrypoint": ["/usr/local/bin/node"], "Env": ["HOME=/sandbox/home"]}}

    def test_container_refuses_network_mounts_environment_and_privilege(self):
        info = self.container()
        mounts = [(self.root, "/fixtures", True)]
        smoke.validate_container(info, "none", mounts)
        mutations = [("HostConfig", "NetworkMode", "host"), ("HostConfig", "Privileged", True), ("HostConfig", "PortBindings", {"80/tcp": [{}]}), ("HostConfig", "ReadonlyRootfs", False), ("HostConfig", "Tmpfs", {}), ("HostConfig", "Devices", [{}]), ("HostConfig", "Memory", 0), ("Config", "Env", ["ANTHROPIC_API_KEY=synthetic"]), ("Config", "WorkingDir", "/private"), ("Config", "Entrypoint", ["/bin/sh"]) ]
        for section, key, value in mutations:
            changed = copy.deepcopy(info); changed[section][key] = value
            with self.subTest(key=key), self.assertRaises(smoke.Blocked): smoke.validate_container(changed, "none", mounts)
        changed = copy.deepcopy(info); changed["Mounts"][0]["RW"] = True
        with self.assertRaises(smoke.Blocked): smoke.validate_container(changed, "none", mounts)

    def test_container_preflight_failure_prevents_start_and_cleanup_preserves_unknown(self):
        client = mock.Mock()
        client.call.return_value = "a" * 64
        containers = smoke.Containers(client, "synthetic")
        with mock.patch.object(containers, "inspect", return_value=self.container()), mock.patch.object(smoke, "validate_container", side_effect=smoke.Blocked("refused")):
            with self.assertRaises(smoke.Blocked): containers.execute("node@sha256:synthetic", [(self.root, "/fixtures", True)], network="none", arguments=["driver"], timeout=1)
        self.assertFalse(any("start" in call.args for call in client.call.call_args_list))
        with mock.patch.object(containers, "inspect", side_effect=smoke.Blocked("ownership unknown")):
            containers.cleanup()
        self.assertEqual(len(containers.cleanup_errors), 1)
        self.assertFalse(any("rm" in call.args for call in client.call.call_args_list))

    def test_cleanup_stops_only_owned_quiescent_containers(self):
        client = mock.Mock()
        containers = smoke.Containers(client, "synthetic")
        containers.names = ["owned"]
        with mock.patch.object(containers, "inspect", side_effect=[{"State": {"Running": True}}, {"State": {"Running": False}}]): containers.cleanup()
        self.assertEqual(client.call.call_args_list, [mock.call("container", "stop", "--time", "5", "owned", timeout=15), mock.call("container", "rm", "owned", timeout=15)])

    @unittest.skipUnless(os.name == "posix", "POSIX child process groups")
    def test_child_success_failure_timeout_and_bounded_output(self):
        environment = {"PATH": "", "HOME": str(self.root)}
        self.assertEqual(smoke.run_command([sys.executable, "-c", "print('synthetic')"], env=environment, cwd=self.root, timeout=3), "synthetic\n")
        with self.assertRaises(smoke.ChildFailed): smoke.run_command([sys.executable, "-c", "raise SystemExit(2)"], env=environment, cwd=self.root, timeout=3)
        with self.assertRaises(subprocess.TimeoutExpired): smoke.run_command([sys.executable, "-c", "import time; time.sleep(5)"], env=environment, cwd=self.root, timeout=0.05)
        with self.assertRaises(smoke.Blocked): smoke.run_command([sys.executable, "-c", "import sys; sys.stdout.write('a'*9000000)"], env=environment, cwd=self.root, timeout=3)

    def test_budget_and_prepared_receipt_refuse_unknown_or_changed_artifacts(self):
        with self.assertRaises(smoke.Blocked): smoke.Budget(-1).remaining()
        self.root.chmod(0o700)
        (self.root / "hosts").mkdir()
        artifact = self.root / "hosts/artifact"
        artifact.write_text("synthetic")
        receipt = {"schema_version": 1, "owner": "a" * 32, "matrix_sha256": smoke.digest(smoke.MATRIX), "files": smoke.file_inventory(self.root / "hosts")}
        smoke.write_json(self.root / "prepared.json", receipt)
        self.assertEqual(smoke.load_prepared(self.root)["owner"], "a" * 32)
        artifact.write_text("changed")
        with self.assertRaises(smoke.Blocked): smoke.load_prepared(self.root)

    def test_anonymous_acquisition_refusal_is_not_retried_or_credentialed(self):
        client = mock.Mock()
        matrix = smoke.load_matrix()
        client.call.side_effect = [json.dumps({"Os": "linux", "Arch": "arm64"}), smoke.ChildFailed("anonymous pull refused", "")]
        metadata = {"digest": matrix["image"]["index_digest"], "images": [{"os": "linux", "architecture": "arm64", "digest": matrix["image"]["platform_digests"]["arm64"]}]}
        with mock.patch.object(smoke, "public_bytes", return_value=json.dumps(metadata).encode()), self.assertRaises(smoke.ChildFailed):
            smoke.image_identity(client, matrix, smoke.Budget(1))
        self.assertEqual(client.call.call_count, 2)
        self.assertEqual(client.call.call_args.args[:2], ("image", "pull"))

    def test_client_preflight_failure_prevents_daemon_access(self):
        with mock.patch.object(smoke, "validate_docker", return_value=Path("/synthetic/docker")), mock.patch.object(smoke, "docker_client_probe", side_effect=smoke.Blocked("helper isolation unproved")), mock.patch.object(smoke, "DockerClient") as daemon, mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            rc = smoke.main(["prepare", "--docker", "/synthetic/docker", "--storage-parent", str(self.root)])
        self.assertEqual(rc, 1)
        daemon.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["cleanup"], "owned-storage-removed")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cancellation_still_cleans_owned_state(self):
        with mock.patch.object(smoke, "validate_docker", return_value=Path("/synthetic/docker")), mock.patch.object(smoke, "docker_client_probe", side_effect=KeyboardInterrupt("synthetic cancel")), mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(smoke.main(["client-check", "--docker", "/synthetic/docker", "--storage-parent", str(self.root)]), 1)
        self.assertEqual(json.loads(output.getvalue())["cleanup"], "owned-storage-removed")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_missing_runtime_evidence_cannot_pass(self):
        host = smoke.load_matrix()["hosts"][0]
        good = {"status": "runtime-contracts-passed", "evidence": "actual-runtime", "version": host["version"], "generation": 1, "model_requests": 8, "outcomes": [{"case": name, "records": []} for name in ["allow", "ask", "deny", "invalid"]], "permission_observation": {"ready": True, "drain_milliseconds": 5000, "requestID": "per_fixture", "callID": "call_ask"}, "permission_mechanism": "tool-context.ask", "lifecycle": {"disposed": True, "reloaded": True, "replacement_event_deliveries": 1}, "native_schema_rejection": False, "legacy_permission_hook_calls": 0}
        smoke.validate_host_result(good, host)
        for field in ["evidence", "outcomes", "permission_observation", "lifecycle", "native_schema_rejection", "legacy_permission_hook_calls"]:
            changed = dict(good); changed.pop(field)
            with self.subTest(field=field), self.assertRaises(smoke.Blocked): smoke.validate_host_result(changed, host)
        with self.assertRaises(smoke.Blocked): smoke.validate_host_result({**good, "model_requests": 9}, host)
        for malformed in [[], None, {**good, "outcomes": [None]}, {**good, "permission_observation": []}]:
            with self.subTest(malformed=malformed), self.assertRaises(smoke.Blocked): smoke.validate_host_result(malformed, host)
        for record in [None, {}, {"kind": 1}]:
            changed = copy.deepcopy(good)
            changed["outcomes"][0]["records"] = [record]
            with self.subTest(record=record), self.assertRaises(smoke.Blocked): smoke.validate_host_result(changed, host)
        v2_host = smoke.load_matrix()["hosts"][2]
        v2 = {**good, "version": v2_host["version"], "generation": 2, "permission_mechanism": "client.permission.create/correlated-event-wait", "legacy_permission_hook_calls": None}
        smoke.validate_host_result(v2, v2_host)
        with self.assertRaises(smoke.Blocked): smoke.validate_host_result({**v2, "legacy_permission_hook_calls": 0}, v2_host)

    def test_malformed_inspect_does_not_interrupt_remaining_owned_cleanup(self):
        client = mock.Mock()
        containers = smoke.Containers(client, "synthetic")
        containers.names = ["quiescent", "missing-state", "empty-list"]
        owned = {"Config": {"Labels": {smoke.LABEL: "synthetic"}}}
        stopped = {**owned, "State": {"Running": False}}
        client.call.side_effect = ["[]", json.dumps([owned]), json.dumps([stopped]), json.dumps([stopped]), ""]
        containers.cleanup()
        self.assertEqual(len(containers.cleanup_errors), 2)
        self.assertEqual(client.call.call_args, mock.call("container", "rm", "quiescent", timeout=15))
        self.assertEqual(containers.names, [])

    def test_malformed_child_retains_prior_host_evidence_and_writes_blocked_report(self):
        def invalid_child(_client, _prepared, _root, _matrix, _budget, _containers, evidence):
            evidence["hosts"] = [{"version": "1.18.31", "outcomes": []}]
            raise TypeError("synthetic malformed child")
        with mock.patch.object(smoke, "validate_docker", return_value=Path("/synthetic/docker")), mock.patch.object(smoke, "validate_socket", return_value=Path("/synthetic/socket")), mock.patch.object(smoke, "docker_client_probe", return_value={}), mock.patch.object(smoke, "DockerClient"), mock.patch.object(smoke, "execute_matrix", side_effect=invalid_child), mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(smoke.main(["run", "--prepared", str(self.root / "prepared"), "--docker", "/synthetic/docker", "--storage-parent", str(self.root)]), 1)
        result = json.loads(output.getvalue())
        full = json.loads(Path(result["report_file"]).read_text())
        self.assertEqual(full["status"], "blocked")
        self.assertEqual(full["runtime"]["hosts"][0]["version"], "1.18.31")
        self.assertEqual(full["cleanup"], "owned-storage-removed")

    def test_missing_frozen_lock_refused_before_acquisition_and_generation_explicit(self):
        matrix = smoke.load_matrix()
        with mock.patch.object(smoke, "FIXTURES", self.root), mock.patch.object(smoke, "image_identity") as acquisition:
            with self.assertRaises(smoke.Blocked): smoke.prepare(mock.Mock(), self.root, matrix, smoke.Budget(1), mock.Mock())
            acquisition.assert_not_called()
            self.assertEqual(smoke.frozen_locks(matrix, generate=True), {host["version"]: None for host in matrix["hosts"]})

    def test_prepared_image_cannot_override_pinned_digest(self):
        receipt = {"image_reference": "node@sha256:unapproved", "image": {"architecture": "arm64"}}
        with mock.patch.object(smoke, "load_prepared", return_value=receipt), self.assertRaises(smoke.Blocked):
            smoke.execute_matrix(mock.Mock(), self.root, self.root, smoke.load_matrix(), smoke.Budget(1), mock.Mock(), {})

    def test_frozen_locks_use_exact_public_integrities_without_install_scripts(self):
        for host in smoke.load_matrix()["hosts"]:
            folder = smoke.FIXTURES / "locks" / host["version"]
            manifest = json.loads((folder / "package.json").read_text())
            lock = json.loads((folder / "package-lock.json").read_text())
            self.assertEqual(lock["packages"][""]["dependencies"], manifest["dependencies"])
            self.assertNotIn("scripts", manifest)
            for package, value in lock["packages"].items():
                if package:
                    smoke.validate_public_url(value["resolved"])
                    self.assertTrue(value["integrity"].startswith("sha512-"))

    @unittest.skipUnless(shutil.which("node"), "Node fixture-only contracts")
    def test_fixture_permission_observation_and_lifecycle(self):
        result = subprocess.run([shutil.which("node"), "--experimental-vm-modules", "--test", str(smoke.FIXTURES / "contracts.test.mjs")], env={"PATH": str(Path(shutil.which("node")).parent), "HOME": str(self.root)}, cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
