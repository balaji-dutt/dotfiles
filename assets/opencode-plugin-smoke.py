from __future__ import annotations

import argparse
import base64
import fnmatch
import hashlib
import http.server
import io
import json
import os
import re
import selectors
import shutil
import signal
import socket
import socketserver
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path, PurePosixPath


REPO = Path(__file__).resolve().parents[1]
MATRIX = REPO / "configs/opencode-plugin-runtime.json"
FIXTURES = REPO / "tests/support/opencode_plugin_runtime"
DCP_MATRIX = REPO / "configs/opencode-dcp-runtime.json"
DCP_FIXTURES = REPO / "tests/support/opencode_dcp_runtime"
LABEL = "io.dotfiles.opencode-plugin-smoke"
MAX_DOWNLOAD = 256 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024


class Blocked(RuntimeError):
    pass


class ChildFailed(Blocked):
    def __init__(self, message: str, output: str):
        super().__init__(message)
        self.output = output


class Budget:
    def __init__(self, seconds: float):
        self.deadline = time.monotonic() + seconds

    def remaining(self, maximum: float = 180) -> float:
        remaining = min(maximum, self.deadline - time.monotonic())
        if remaining <= 0:
            raise Blocked("operation budget exhausted")
        return remaining


def write_json(file_path: Path, value: object) -> None:
    file_path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    file_path.chmod(0o600)


def digest(file_path: Path) -> str:
    with file_path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def client_environment(root: Path) -> dict[str, str]:
    for name in ("home", "config", "empty-path", "tmp"):
        (root / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    write_json(root / "config/config.json", {"auths": {}})
    return {
        "HOME": str(root / "home"),
        "DOCKER_CONFIG": str(root / "config"),
        "PATH": str(root / "empty-path"),
        "TMPDIR": str(root / "tmp"),
        "LANG": "C.UTF-8",
    }


def validate_socket(file_path: str | Path) -> Path:
    candidate = str(file_path)
    if "://" in candidate or not Path(candidate).is_absolute():
        raise Blocked("Docker endpoint must be an absolute local Unix socket")
    try:
        resolved = Path(candidate).resolve(strict=True)
        info = resolved.stat()
    except OSError as error:
        raise Blocked("local Docker socket unavailable; select an existing local socket") from error
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid not in {0, os.getuid()}:
        raise Blocked("Docker socket type or owner is not approved")
    return resolved


def validate_docker(file_path: str | Path) -> Path:
    if not Path(file_path).is_absolute():
        raise Blocked("Docker executable path must be absolute")
    resolved = Path(file_path).resolve(strict=True)
    if not resolved.is_file() or not os.access(resolved, os.X_OK):
        raise Blocked("Docker executable must be an existing absolute executable")
    with resolved.open("rb") as stream:
        magic = stream.read(4)
    if magic not in {b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}:
        raise Blocked("Docker executable must be a native CLI binary, not a wrapper")
    return Path(file_path)


def run_command(argv: list[str], *, env: dict[str, str], cwd: Path, timeout: float) -> str:
    process = subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )
    streams = {process.stdout: bytearray(), process.stderr: bytearray()}
    deadline = time.monotonic() + timeout
    selector = selectors.DefaultSelector()
    for stream in streams:
        selector.register(stream, selectors.EVENT_READ)
    try:
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(argv, timeout)
            for key, _ in selector.select(min(remaining, 0.1)):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                else:
                    streams[key.fileobj].extend(chunk)
                    if sum(map(len, streams.values())) > 8 * 1024 * 1024:
                        raise Blocked("child output exceeds the diagnostic limit")
        process.wait(timeout=max(0.01, deadline - time.monotonic()))
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if process.poll() is None:
            process.wait(timeout=5)
        raise
    finally:
        selector.close()
        for stream in streams:
            stream.close()
    stdout, stderr = streams.values()
    if process.returncode:
        detail = stderr.decode("utf-8", "replace")[-4000:]
        raise ChildFailed(f"child exited {process.returncode}: {detail}", stdout.decode("utf-8", "replace"))
    return stdout.decode("utf-8", "strict")


class DockerClient:
    def __init__(self, executable: Path, endpoint: Path, root: Path):
        self.executable = validate_docker(executable)
        self.executable_target = self.executable.resolve(strict=True)
        self.executable_identity = digest(self.executable_target)
        self.endpoint = validate_socket(endpoint)
        self.socket_identity = (self.endpoint.stat().st_dev, self.endpoint.stat().st_ino)
        self.root = root
        self.env = client_environment(root)

    def call(self, *args: str, timeout: float = 30, canary_path: Path | None = None) -> str:
        if validate_docker(self.executable).resolve(strict=True) != self.executable_target or digest(self.executable_target) != self.executable_identity:
            raise Blocked("Docker executable changed during the operation")
        endpoint = validate_socket(self.endpoint)
        if (endpoint.stat().st_dev, endpoint.stat().st_ino) != self.socket_identity:
            raise Blocked("Docker socket changed during the operation")
        if json.loads((self.root / "config/config.json").read_text()) != {"auths": {}}:
            raise Blocked("Docker client configuration changed")
        if list((self.root / "empty-path").iterdir()):
            raise Blocked("Docker helper-free PATH is contaminated")
        env = dict(self.env)
        if canary_path is not None:
            env["PATH"] = str(canary_path)
        return run_command(
            [str(self.executable), "--config", str(self.root / "config"), "--host", f"unix://{endpoint}", *args],
            env=env, cwd=self.root, timeout=timeout,
        )


class ProbeServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def docker_client_probe(executable: Path, root: Path, budget: Budget | None = None) -> dict:
    budget = budget or Budget(900)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    auth_payloads: list[dict] = []
    requests: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            return

        def respond(self, data: bytes, content_type: str = "application/json"):
            self.send_response(200)
            self.send_header("API-Version", "1.53")
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_HEAD(self):
            self.respond(b"OK", "text/plain")

        def do_GET(self):
            requests.append(self.path)
            if self.path.endswith("/_ping"):
                self.respond(b"OK", "text/plain")
            elif self.path.endswith("/version"):
                self.respond(b'{"Version":"fixture","ApiVersion":"1.53","MinAPIVersion":"1.24","Os":"linux","Arch":"arm64"}')
            else:
                self.send_error(404)

        def do_POST(self):
            requests.append(self.path)
            if not re.fullmatch(r"/v[0-9.]+/images/create\?.+", self.path):
                self.send_error(404)
                return
            encoded = self.headers.get("X-Registry-Auth", "")
            auth_payloads.append(json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))))
            self.respond(b'{"status":"synthetic transport complete"}\n')

    socket_path = root / "probe.sock"
    canaries = root / "canaries"
    canaries.mkdir()
    marker = root / "helper-called"
    script = (
        "#!/bin/sh\n"
        f"printf invoked > '{marker}'\n"
        "printf '%s\\n' '{\"Username\":\"synthetic-canary\",\"Secret\":\"synthetic-canary\"}'\n"
    )
    if "'" in str(marker):
        raise Blocked("probe storage path cannot contain a quote")
    for helper in ("docker-credential-osxkeychain", "docker-credential-pass", "docker-credential-secretservice", "pass"):
        (canaries / helper).write_text(script, encoding="utf-8")
        (canaries / helper).chmod(0o700)
    with ProbeServer(str(socket_path), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = DockerClient(executable, socket_path, root / "client")
            client.call("image", "pull", "node:24.21.0-bookworm-slim", canary_path=canaries, timeout=budget.remaining(30))
            if not marker.exists() or len(auth_payloads) != 1 or auth_payloads[0].get("username") != "synthetic-canary":
                raise Blocked("real Docker credential-helper negative control was not observed")
            marker.unlink()
            client.call("image", "pull", "node:24.21.0-bookworm-slim", timeout=budget.remaining(30))
            if marker.exists() or len(auth_payloads) != 2:
                raise Blocked("Docker helper-free invocation failed")
            if any(auth_payloads[1].get(key) for key in ("username", "password", "identitytoken", "registrytoken")):
                raise Blocked("Docker invocation is not anonymous")
        finally:
            server.shutdown()
            thread.join(timeout=5)
    return {"evidence": "actual-docker-cli/synthetic-transport", "helper_canary": "observed", "anonymous_without_helpers": True, "requests": requests}


class PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def validate_public_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"registry.npmjs.org", "hub.docker.com"}:
        raise Blocked("acquisition URL is outside approved public origins")
    if parsed.username or parsed.password or parsed.port not in {None, 443}:
        raise Blocked("acquisition URL contains credentials or an unapproved port")


def public_bytes(url: str, budget: Budget, maximum: int = MAX_DOWNLOAD) -> bytes:
    validate_public_url(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), PublicRedirects())
    with opener.open(url, timeout=budget.remaining(30)) as response:
        data = bytearray()
        while chunk := response.read(1024 * 1024):
            budget.remaining()
            data.extend(chunk)
            if len(data) > maximum:
                raise Blocked("public response exceeds the acquisition limit")
        return bytes(data)


def verify_integrity(data: bytes, integrity: str) -> None:
    if not isinstance(integrity, str) or not integrity.startswith("sha512-"):
        raise Blocked("artifact requires sha512 npm integrity")
    expected = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    if integrity != "sha512-" + expected:
        raise Blocked("artifact integrity mismatch")


def extract_archive(data: bytes, destination: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        members = archive.getmembers()
        total = 0
        names: set[str] = set()
        for member in members:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or "\\" in member.name or not name.parts or name.parts[0] != "package":
                raise Blocked("archive path is outside the package root")
            normalized = str(name)
            if normalized in names or not (member.isfile() or member.isdir()):
                raise Blocked("archive contains a duplicate, link or special file")
            names.add(normalized)
            total += member.size
            if total > MAX_EXPANDED or len(members) > 20000:
                raise Blocked("archive expansion limit exceeded")
        destination.mkdir(mode=0o700)
        archive.extractall(destination, members=members, filter="data")


def npm_metadata(package: str, version: str, budget: Budget) -> dict:
    url = f"https://registry.npmjs.org/{urllib.parse.quote(package, safe='@')}/{version}"
    metadata = json.loads(public_bytes(url, budget, 4 * 1024 * 1024))
    if metadata.get("name") != package or metadata.get("version") != version:
        raise Blocked("npm package identity mismatch")
    return metadata


def load_matrix(file_path: Path = MATRIX) -> dict:
    matrix = json.loads(file_path.read_text(encoding="utf-8"))
    if matrix.get("schema_version") != 1 or [host["version"] for host in matrix["hosts"]] != ["1.18.31", "1.18.35", "2.0.28"]:
        raise Blocked("runtime matrix is not the approved exact-version matrix")
    if matrix["image"]["tag"] != "node:24.21.0-bookworm-slim":
        raise Blocked("container image is not approved")
    if matrix["budgets"] != {"prepare_seconds": 900, "case_seconds": 180, "host_seconds": 600, "matrix_seconds": 1800, "model_requests_per_host": 8, "drain_seconds": 5}:
        raise Blocked("runtime budgets differ from approval")
    for host in matrix["hosts"]:
        generation = 2 if host["version"] == "2.0.28" else 1
        if host["generation"] != generation or host["package"] != ("@opencode/cli" if generation == 2 else "opencode-ai"):
            raise Blocked("runtime package or generation differs")
    if matrix["authoring"] != {"@opencode/plugin": "2.0.28", "@opencode/client": "2.0.28"}:
        raise Blocked("authoring package versions differ")
    return matrix


class Containers:
    def __init__(self, client: DockerClient, owner: str):
        self.client = client
        self.owner = owner
        self.names: list[str] = []
        self.cleanup_errors: list[str] = []

    def inspect(self, name: str) -> dict:
        info = json.loads(self.client.call("container", "inspect", name))[0]
        if info["Config"].get("Labels", {}).get(LABEL) != self.owner:
            raise Blocked("container ownership could not be verified")
        return info

    def execute(self, image: str, mounts: list[tuple[Path, str, bool]], *, network: str, arguments: list[str], timeout: float) -> str:
        budget = Budget(timeout)
        name = f"oc-smoke-{uuid.uuid4().hex}"
        argv = [
            "container", "create", "--name", name, "--label", f"{LABEL}={self.owner}",
            "--read-only", "--network", network, "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", "128", "--memory", "2g", "--cpus", "2", "--restart", "no",
            "--tmpfs", "/sandbox:rw,nosuid,nodev,exec,mode=0700", "--tmpfs", "/tmp:rw,nosuid,nodev",
            "--workdir", "/sandbox", "--env", "HOME=/sandbox/home", "--env", "TMPDIR=/sandbox/tmp",
            "--entrypoint", "/usr/local/bin/node",
        ]
        for source, target, readonly in mounts:
            if not source.is_absolute() or source.is_symlink() or "," in str(source) or target not in {"/fixtures", "/output"}:
                raise Blocked("unsafe fixture mount")
            argv += ["--mount", f"type=bind,src={source},dst={target}" + (",readonly" if readonly else "")]
        self.names.append(name)
        container_id = self.client.call(*argv, image, *arguments, timeout=budget.remaining(30)).strip()
        if not re.fullmatch(r"[a-f0-9]{64}", container_id):
            raise Blocked("container creation did not return a valid identity")
        info = self.inspect(name)
        validate_container(info, network, mounts)
        if info["Config"].get("Image") != image:
            raise Blocked("container image differs from the pinned identity")
        return self.client.call("container", "start", "--attach", name, timeout=budget.remaining(timeout))

    def cleanup(self) -> None:
        for name in reversed(self.names):
            try:
                info = self.inspect(name)
                if info["State"]["Running"]:
                    self.client.call("container", "stop", "--time", "5", name, timeout=15)
                if self.inspect(name)["State"]["Running"]:
                    raise Blocked("owned container remains running")
                self.client.call("container", "rm", name, timeout=15)
            except Exception as error:
                self.cleanup_errors.append(f"{name}: {error}")
        self.names.clear()


def validate_container(info: dict, network: str, mounts: list[tuple[Path, str, bool]]) -> None:
    host = info["HostConfig"]
    if network not in {"none", "bridge"} or host["NetworkMode"] != network:
        raise Blocked("container network mode is not approved")
    if host.get("Privileged") or host.get("PidMode") or not host["ReadonlyRootfs"]:
        raise Blocked("container host/process/filesystem isolation failed")
    if host.get("PortBindings") or info.get("NetworkSettings", {}).get("Ports"):
        raise Blocked("container must not publish ports")
    if host.get("RestartPolicy", {}).get("Name") != "no" or host.get("CapDrop") != ["ALL"]:
        raise Blocked("container capability or restart policy is not approved")
    if "no-new-privileges" not in host.get("SecurityOpt", []):
        raise Blocked("container requires no-new-privileges")
    if host.get("Binds") or host.get("Devices") or host.get("DeviceRequests") or host.get("VolumesFrom") or host.get("IpcMode") not in {"private", ""}:
        raise Blocked("container exposes host resources")
    if host.get("Memory") != 2 * 1024**3 or host.get("NanoCpus") != 2 * 10**9 or host.get("PidsLimit") != 128:
        raise Blocked("container resource bounds differ")
    if host.get("Tmpfs") != {"/sandbox": "rw,nosuid,nodev,exec,mode=0700", "/tmp": "rw,nosuid,nodev"}:
        raise Blocked("container writable paths differ")
    actual = {(item["Source"], item["Destination"], not item["RW"]) for item in info["Mounts"] if item["Type"] == "bind"}
    expected = {(str(source), target, readonly) for source, target, readonly in mounts}
    if actual != expected or any(item["Type"] not in {"bind", "tmpfs"} for item in info["Mounts"]):
        raise Blocked("container mounts do not match staged fixtures")
    if info["Config"]["WorkingDir"] != "/sandbox" or info["Config"]["Entrypoint"] != ["/usr/local/bin/node"]:
        raise Blocked("container working directory or entrypoint differs")
    allowed = {"PATH", "NODE_VERSION", "YARN_VERSION", "HOME", "TMPDIR"}
    if any(item.split("=", 1)[0] not in allowed for item in info["Config"]["Env"]):
        raise Blocked("container inherited an unapproved environment variable")


def image_identity(client: DockerClient, matrix: dict, budget: Budget, *, architecture_policy: str | None = None) -> tuple[str, dict]:
    daemon = json.loads(client.call("version", "--format", "{{json .Server}}", timeout=budget.remaining(30)))
    architecture = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "amd64", "amd64": "amd64"}.get(daemon.get("Arch"))
    if daemon.get("Os") != "linux" or not architecture:
        raise Blocked("Docker daemon must support the approved Linux arm64/amd64 platform")
    if architecture_policy is not None and architecture != architecture_policy:
        raise Blocked("Docker daemon differs from the approved DCP execution platform")
    image = matrix["image"]
    metadata = json.loads(public_bytes(image["metadata_url"], budget, 4 * 1024 * 1024))
    expected = image["platform_digests"][architecture]
    matches = [item for item in metadata["images"] if item.get("architecture") == architecture and item.get("os") == "linux"]
    if metadata.get("digest") != image["index_digest"] or len(matches) != 1 or matches[0]["digest"] != expected:
        raise Blocked("public image identity differs from the recorded approval candidate")
    reference = "node@" + expected
    client.call("image", "pull", reference, timeout=budget.remaining(300))
    actual = json.loads(client.call("image", "inspect", reference, "--format", "{{json .}}"))
    if actual["Architecture"] != architecture or actual["Os"] != "linux" or not any(item.endswith("@" + expected) for item in actual["RepoDigests"]):
        raise Blocked("acquired container image identity mismatch")
    return reference, {"digest": expected, "image_id": actual["Id"], "architecture": architecture, "daemon_version": daemon["Version"]}


def acquire_runtime(host: dict, architecture: str, destination: Path, budget: Budget) -> dict:
    metadata = npm_metadata(host["package"], host["version"], budget)
    suffix = "linux-arm64" if architecture == "arm64" else "linux-x64-baseline"
    package = ("opencode-" if host["generation"] == 1 else "@opencode/cli-") + suffix
    if metadata.get("optionalDependencies", {}).get(package) != host["version"]:
        raise Blocked("approved Linux platform package is unavailable")
    platform = npm_metadata(package, host["version"], budget)
    data = public_bytes(platform["dist"]["tarball"], budget)
    verify_integrity(data, platform["dist"]["integrity"])
    unpacked = destination / "unpacked"
    extract_archive(data, unpacked)
    candidates = []
    for file_path in unpacked.rglob("*"):
        if file_path.is_file():
            with file_path.open("rb") as stream:
                if stream.read(4) == b"\x7fELF":
                    candidates.append(file_path)
    if len(candidates) != 1:
        raise Blocked("platform archive must contain exactly one ELF runtime")
    binary = destination / "bin/opencode"
    binary.parent.mkdir()
    shutil.copyfile(candidates[0], binary)
    binary.chmod(0o755)
    shutil.rmtree(unpacked)
    return {"version": host["version"], "package": package, "url": platform["dist"]["tarball"], "integrity": platform["dist"]["integrity"], "binary_sha256": digest(binary)}


def frozen_locks(matrix: dict, *, generate: bool = False) -> dict[str, Path | None]:
    locks = {}
    for host in matrix["hosts"]:
        file_path = FIXTURES / "locks" / host["version"] / "package-lock.json"
        if file_path.is_symlink() or (not file_path.is_file() and not generate):
            raise Blocked("committed frozen dependency lock is missing or unsafe")
        locks[host["version"]] = file_path if file_path.is_file() else None
    return locks


def prepare(client: DockerClient, root: Path, matrix: dict, budget: Budget, containers: Containers, *, generate: bool = False) -> dict:
    locks = frozen_locks(matrix, generate=generate)
    reference, image = image_identity(client, matrix, budget)
    staged = root / "fixtures"
    shutil.copytree(FIXTURES, staged)
    hosts_dir = root / "hosts"
    hosts_dir.mkdir()
    artifacts = []
    for host in matrix["hosts"]:
        destination = hosts_dir / host["version"]
        destination.mkdir()
        artifacts.append(acquire_runtime(host, image["architecture"], destination, budget))
        dependencies = dict(matrix["authoring"])
        dependencies["@opencode-ai/plugin"] = host["version"] if host["generation"] == 1 else "1.18.35"
        for package, version in dependencies.items():
            npm_metadata(package, version, budget)
        write_json(destination / "package.json", {"name": "opencode-plugin-runtime-fixture", "private": True, "type": "module", "dependencies": dependencies})
        frozen = locks[host["version"]]
        if frozen is not None:
            shutil.copyfile(frozen, destination / "package-lock.json")
    output = containers.execute(
        reference, [(staged, "/fixtures", True), (hosts_dir, "/output", False)], network="bridge",
        arguments=["/fixtures/prepare.mjs", *(["--generate-locks"] if generate else [])], timeout=budget.remaining(600),
    )
    result = json.loads(output)
    if result.get("status") != "prepared" or result.get("scripts") != "disabled":
        raise Blocked("dependency preparation did not establish script-disabled frozen installs")
    for host in matrix["hosts"]:
        frozen = locks[host["version"]]
        actual = hosts_dir / host["version"] / "package-lock.json"
        reported = next((item for item in result["hosts"] if item["version"] == host["version"]), None)
        expected_install = "npm-ci" if frozen is not None else "generated-lock"
        if not reported or reported["install"] != expected_install or reported["lock_sha256"] != digest(actual):
            raise Blocked("dependency preparation lock evidence differs")
        if frozen is not None and digest(actual) != digest(frozen):
            raise Blocked("prepared dependency lock differs from the committed lock")
    receipt = {"schema_version": 1, "owner": containers.owner, "matrix_sha256": digest(MATRIX), "image": image, "image_reference": reference, "artifacts": artifacts, "dependencies": result, "files": file_inventory(hosts_dir)}
    budget.remaining()
    write_json(root / "prepared.json", receipt)
    return receipt


def file_inventory(root: Path) -> dict:
    result = {}
    for file_path in sorted(root.rglob("*")):
        relative = str(file_path.relative_to(root))
        if file_path.is_symlink():
            if not file_path.resolve(strict=True).is_relative_to(root.resolve()):
                raise Blocked("prepared dependency link escapes owned storage")
            result[relative] = {"link": os.readlink(file_path)}
        elif file_path.is_file():
            result[relative] = {"sha256": digest(file_path), "executable": bool(file_path.stat().st_mode & 0o111)}
        elif not file_path.is_dir():
            raise Blocked("prepared storage contains a special file")
    return result


def load_prepared(root: Path) -> dict:
    if not root.is_absolute() or root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise Blocked("prepared storage ownership/permissions are not approved")
    receipt = json.loads((root / "prepared.json").read_text(encoding="utf-8"))
    if receipt.get("schema_version") != 1 or not re.fullmatch("[a-f0-9]{32}", receipt.get("owner", "")):
        raise Blocked("prepared storage receipt is invalid")
    if receipt.get("matrix_sha256") != digest(MATRIX) or receipt.get("files") != file_inventory(root / "hosts"):
        raise Blocked("prepared artifacts or matrix changed; prepare an immutable snapshot")
    return receipt


def validate_host_result(result: dict, host: dict) -> None:
    if not isinstance(result, dict) or not isinstance(result.get("outcomes"), list) or not all(isinstance(case, dict) for case in result["outcomes"]):
        raise Blocked("host result or outcomes have an invalid shape")
    if result.get("status") != "runtime-contracts-passed" or result.get("version") != host["version"] or result.get("generation") != host["generation"] or result.get("evidence") != "actual-runtime":
        raise Blocked("host runtime identity or evidence did not pass")
    if type(result.get("model_requests")) is not int or not 1 <= result["model_requests"] <= 8:
        raise Blocked("host model request evidence is missing or exceeds budget")
    if [case.get("case") for case in result.get("outcomes", [])] != ["allow", "ask", "deny", "invalid"]:
        raise Blocked("host runtime cases are incomplete")
    for case in result["outcomes"]:
        records = case.get("records")
        if not isinstance(records, list) or not all(isinstance(record, dict) and isinstance(record.get("kind"), str) for record in records):
            raise Blocked("host outcome records have an invalid shape")
    observation = result.get("permission_observation", {})
    if not isinstance(observation, dict):
        raise Blocked("host permission evidence has an invalid shape")
    if observation.get("ready") is not True or observation.get("drain_milliseconds", 0) < 5000 or not observation.get("requestID") or observation.get("callID") != "call_ask":
        raise Blocked("host permission evidence is incomplete")
    lifecycle = result.get("lifecycle", {})
    if lifecycle != {"disposed": True, "reloaded": True, "replacement_event_deliveries": 1}:
        raise Blocked("host lifecycle evidence is incomplete")
    expected_mechanism = "tool-context.ask" if host["generation"] == 1 else "client.permission.create/correlated-event-wait"
    if result.get("permission_mechanism") != expected_mechanism:
        raise Blocked("host permission mechanism evidence differs")
    legacy = result.get("legacy_permission_hook_calls")
    valid_legacy = type(legacy) is int and legacy >= 0 if host["generation"] == 1 else legacy is None
    if "legacy_permission_hook_calls" not in result or not isinstance(result.get("native_schema_rejection"), bool) or not valid_legacy:
        raise Blocked("host schema or legacy-hook measurements are missing")


def load_dcp_matrix() -> dict:
    profile = json.loads(DCP_MATRIX.read_text(encoding="utf-8"))
    if profile.get("schema_version") != 1 or profile.get("upstream_base") != "d637981555a18c3992472268a0657a948925d5fa" or profile.get("branch") != "maint/v1-v2-baseline":
        raise Blocked("DCP base or branch differs from approval")
    if profile.get("budgets") != {"prepare_seconds": 900, "build_seconds": 900, "case_seconds": 180, "host_seconds": 1200, "matrix_seconds": 3600, "model_requests_per_host": 24, "capability_seconds": 14400, "corrective_reruns": 2}:
        raise Blocked("DCP budgets differ from approval")
    if profile.get("dependency_peer_policy") != "legacy-peer-deps":
        raise Blocked("DCP peer policy differs from the approved amendment")
    return profile


def dcp_git(checkout: Path, *arguments: str) -> str:
    executable = shutil.which("git")
    if not executable:
        raise Blocked("existing Git executable is required")
    return run_command(
        [executable, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *arguments],
        env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"},
        cwd=checkout, timeout=30,
    )


def dcp_source(checkout: Path, profile: dict, expected_source: str | None = None, expected_diff: str | None = None) -> dict:
    if not checkout.is_absolute() or checkout.is_symlink() or checkout.resolve(strict=True) != checkout:
        raise Blocked("DCP checkout must be an explicit canonical directory")
    info = checkout.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Blocked("DCP checkout requires current-user ownership and private permissions")
    if Path(dcp_git(checkout, "rev-parse", "--show-toplevel").strip()) != checkout:
        raise Blocked("DCP checkout is not its own Git root")
    if dcp_git(checkout, "rev-parse", "HEAD").strip() != profile["upstream_base"] or dcp_git(checkout, "branch", "--show-current").strip() != profile["branch"]:
        raise Blocked("DCP checkout base/branch differs from approval")
    status = dcp_git(checkout, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    for record in status.split("\0"):
        if not record:
            continue
        if len(record) < 4 or record[2] != " " or any(code in record[:2] for code in "RCDU"):
            raise Blocked("DCP rename, deletion or conflicted source is not approved")
        relative = record[3:]
        if not any(fnmatch.fnmatchcase(relative, pattern) for pattern in profile["fork_changes"]):
            raise Blocked("DCP diff contains a path outside maintenance scope")
    paths = set(dcp_git(checkout, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0"))
    paths.update(relative for relative in profile["fork_changes"] if "*" not in relative and (checkout / relative).exists())
    inventory = {}
    total = 0
    for relative in sorted(paths):
        if not relative:
            continue
        name = PurePosixPath(relative)
        forbidden = {".git", "node_modules", ".opencode", "logs", "credentials", "secrets"}
        if name.is_absolute() or ".." in name.parts or "\\" in relative or str(name) != relative or any(part in forbidden for part in name.parts):
            raise Blocked("DCP source path is not approved")
        if name.name in {"auth.json", "credentials.json", "active.json"} or name.name.startswith(".env") or name.suffix.lower() in {".pem", ".key", ".log"}:
            raise Blocked("DCP source includes a secret/runtime-state-looking path")
        file_path = checkout / relative
        if any(parent.is_symlink() for parent in [file_path, *file_path.parents] if parent != checkout.parent):
            raise Blocked("DCP source symlinks are not approved")
        file_info = file_path.lstat()
        if not stat.S_ISREG(file_info.st_mode) or file_info.st_nlink != 1 or file_info.st_size > 16 * 1024 * 1024:
            raise Blocked("DCP source type, link count or size is not approved")
        total += file_info.st_size
        if total > 128 * 1024 * 1024 or len(inventory) >= 5000:
            raise Blocked("DCP source inventory exceeds its bounds")
        inventory[relative] = {"sha256": digest(file_path), "executable": bool(file_info.st_mode & 0o111)}
    source_sha256 = hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()
    diff = dcp_git(checkout, "diff", "--no-ext-diff", "--no-textconv", "--binary", "HEAD", "--")
    diff_sha256 = hashlib.sha256((diff + "\0" + source_sha256).encode()).hexdigest()
    if expected_source is not None and source_sha256 != expected_source or expected_diff is not None and diff_sha256 != expected_diff:
        raise Blocked("DCP candidate changed; inspect and explicitly select a fresh source snapshot")
    return {"base": profile["upstream_base"], "source_sha256": source_sha256, "diff_sha256": diff_sha256, "files": inventory}


def dependency_only_manifests(checkout: Path, base: str) -> dict:
    manifest = json.loads((checkout / "package.json").read_text())
    workspace = json.loads((checkout / "tests/logger/package.json").read_text())
    working_bytes = (checkout / "package-lock.json").read_bytes()
    working_lock = json.loads(working_bytes)
    upstream = {name: dcp_git(checkout, "show", f"{base}:{name}") for name in ("package.json", "package-lock.json", "tests/logger/package.json")}
    original_manifest = json.loads(upstream["package.json"])
    original_workspace = json.loads(upstream["tests/logger/package.json"])
    original_bytes = upstream["package-lock.json"].encode("utf-8")
    lock = json.loads(original_bytes)
    blob = dcp_git(checkout, "rev-parse", f"{base}:package-lock.json").strip()
    if not re.fullmatch("[0-9a-f]{40}", blob) or hashlib.sha1(f"blob {len(original_bytes)}\0".encode() + original_bytes).hexdigest() != blob:
        raise Blocked("DCP original lock does not match its Git object identity")
    fields = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "peerDependenciesMeta", "overrides", "workspaces", "engines")
    for working, original in ((manifest, original_manifest), (workspace, original_workspace)):
        for name in fields:
            if (name in working) != (name in original) or working.get(name) != original.get(name):
                raise Blocked("DCP dependency-bearing manifest differs from the approved upstream base")
    if manifest.get("private") is not True or manifest.get("workspaces") != ["tests/logger"] or lock.get("lockfileVersion") != 3:
        raise Blocked("DCP private manifest/workspace/frozen lock is invalid")
    if working_lock.get("name") != manifest.get("name") or working_lock.get("packages", {}).get("", {}).get("name") != manifest.get("name"):
        raise Blocked("DCP private lock identity differs from its manifest")
    working_lock["name"] = lock["name"]
    working_lock["packages"][""]["name"] = lock["packages"][""]["name"]
    if working_lock != lock:
        raise Blocked("DCP frozen lock differs from upstream beyond the two approved identity fields")
    packages = lock.get("packages")
    if not isinstance(packages, dict) or "" not in packages or "tests/logger" not in packages:
        raise Blocked("DCP dependency lock lacks its root or workspace")
    for name, package in packages.items():
        if name in {"", "tests/logger"}:
            continue
        if package.get("link"):
            if name != "node_modules/opencode-request-logger" or package.get("resolved") != "tests/logger":
                raise Blocked("DCP dependency link is outside the reviewed workspace")
            continue
        parsed = urllib.parse.urlsplit(package.get("resolved", ""))
        if parsed.scheme != "https" or parsed.hostname != "registry.npmjs.org" or parsed.port not in {None, 443} or parsed.username or parsed.password or not package.get("integrity", "").startswith("sha512-"):
            raise Blocked("DCP dependency lock contains an unapproved source")
    public_manifest = {name: original_manifest[name] for name in ("version", *fields) if name in original_manifest}
    public_manifest.update({"name": original_manifest["name"], "private": True})
    public_workspace = {name: original_workspace[name] for name in ("version", *fields) if name in original_workspace}
    public_workspace.update({"name": original_workspace["name"], "private": True})
    return {"manifests": {"package.json": public_manifest, "tests/logger/package.json": public_workspace}, "lock_bytes": original_bytes,
            "identity": {"base": base, "original_git_blob": blob, "original_sha256": hashlib.sha256(original_bytes).hexdigest(), "working_sha256": hashlib.sha256(working_bytes).hexdigest(), "staged_sha256": hashlib.sha256(original_bytes).hexdigest()}}


def prepare_dcp(client: DockerClient, root: Path, matrix: dict, profile: dict, budget: Budget, containers: Containers, checkout: Path, expected_source: str, expected_diff: str, evidence: dict | None = None) -> dict:
    selected = dcp_source(checkout, profile, expected_source, expected_diff)
    dependencies = dependency_only_manifests(checkout, profile["upstream_base"])
    if evidence is not None:
        evidence.update({"candidate": {key: value for key, value in selected.items() if key != "files"}, "dependency_lock": dependencies["identity"], "dependency_peer_policy": profile["dependency_peer_policy"]})
    source = root / "source"
    source.mkdir(mode=0o700)
    for relative in selected["files"]:
        destination = source / relative
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(checkout / relative, destination)
        destination.chmod(0o700 if selected["files"][relative]["executable"] else 0o600)
    if file_inventory(source) != selected["files"]:
        raise Blocked("DCP source changed during enumeration/copy")
    dcp_source(checkout, profile, expected_source, expected_diff)
    public = root / "public-dependencies"
    public.mkdir(mode=0o700)
    for relative, value in dependencies["manifests"].items():
        destination = public / relative
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_json(destination, value)
    (public / "package-lock.json").write_bytes(dependencies["lock_bytes"])
    (public / "package-lock.json").chmod(0o600)
    if digest(public / "package-lock.json") != dependencies["identity"]["original_sha256"]:
        raise Blocked("DCP staged dependency lock differs from the original upstream bytes")
    staged = root / "public-fixtures"
    staged.mkdir(mode=0o700)
    shutil.copy2(DCP_FIXTURES / "prepare.mjs", staged / "prepare.mjs")
    reference, image = image_identity(client, matrix, budget, architecture_policy="arm64")
    output = containers.execute(reference, [(staged, "/fixtures", True), (public, "/output", False)], network="bridge", arguments=["/fixtures/prepare.mjs", "--peer-policy", profile["dependency_peer_policy"], "--lock-sha256", dependencies["identity"]["original_sha256"]], timeout=budget.remaining(650))
    dependency_result = json.loads(output)
    if dependency_result.get("status") != "dcp-dependencies-prepared" or dependency_result.get("scripts") != "disabled" or dependency_result.get("install") != "npm-ci" or dependency_result.get("pty") != "/usr/bin/script" or dependency_result.get("lock_sha256") != dependencies["identity"]["original_sha256"] or digest(public / "package-lock.json") != dependencies["identity"]["original_sha256"] or dependency_result.get("peer_policy") != profile["dependency_peer_policy"] or not re.fullmatch(r"\d+\.\d+\.\d+", dependency_result.get("npm_version", "")):
        raise Blocked("DCP frozen dependency/PTY preparation evidence is incomplete")
    hosts_dir = root / "hosts"
    hosts_dir.mkdir(mode=0o700)
    artifacts = []
    for host in matrix["hosts"]:
        destination = hosts_dir / host["version"]
        destination.mkdir(mode=0o700)
        artifacts.append(acquire_runtime(host, image["architecture"], destination, budget))
    receipt = {"schema_version": 1, "owner": containers.owner, "profile_sha256": digest(DCP_MATRIX), "foundation_matrix_sha256": digest(MATRIX), "candidate": selected, "dependency_lock": dependencies["identity"], "image": image, "image_reference": reference, "artifacts": artifacts, "dependencies": dependency_result, "inventories": {name: file_inventory(root / name) for name in ("source", "public-dependencies", "hosts")}}
    budget.remaining()
    write_json(root / "dcp-prepared.json", receipt)
    return receipt


def load_dcp_prepared(prepared: Path, matrix: dict) -> dict:
    if not prepared.is_absolute() or prepared.is_symlink() or prepared.resolve(strict=True) != prepared:
        raise Blocked("DCP prepared storage must be an explicit canonical directory")
    info = prepared.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Blocked("DCP prepared storage must be private and owned")
    receipt = json.loads((prepared / "dcp-prepared.json").read_text())
    if receipt.get("schema_version") != 1 or not re.fullmatch("[a-f0-9]{32}", receipt.get("owner", "")):
        raise Blocked("DCP preparation ownership/schema is invalid")
    if receipt.get("profile_sha256") != digest(DCP_MATRIX) or receipt.get("foundation_matrix_sha256") != digest(MATRIX):
        raise Blocked("DCP preparation profile changed; prepare a new snapshot")
    image = receipt.get("image", {})
    expected = matrix["image"]["platform_digests"]["arm64"]
    if image.get("architecture") != "arm64" or receipt.get("image_reference") != "node@" + expected or image.get("digest") != expected or not isinstance(image.get("image_id"), str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", image["image_id"]):
        raise Blocked("DCP preparation image differs from the approved digest")
    candidate = receipt.get("candidate", {})
    if not isinstance(candidate, dict) or candidate.get("base") != load_dcp_matrix()["upstream_base"] or any(not isinstance(candidate.get(key), str) or not re.fullmatch(r"[a-f0-9]{64}", candidate[key]) for key in ("source_sha256", "diff_sha256")):
        raise Blocked("DCP preparation requires complete source and diff identity")
    for name in ("source", "public-dependencies", "hosts"):
        if file_inventory(prepared / name) != receipt.get("inventories", {}).get(name):
            raise Blocked("DCP preparation inventory changed; prepare a new snapshot")
    if receipt.get("candidate", {}).get("files") != receipt["inventories"]["source"] or receipt["candidate"].get("base") != load_dcp_matrix()["upstream_base"]:
        raise Blocked("DCP prepared source identity is inconsistent")
    if receipt["candidate"].get("source_sha256") != hashlib.sha256(json.dumps(receipt["inventories"]["source"], sort_keys=True).encode()).hexdigest():
        raise Blocked("DCP prepared source digest is inconsistent")
    lock_bytes = (prepared / "public-dependencies/package-lock.json").read_bytes()
    lock_hash = hashlib.sha256(lock_bytes).hexdigest()
    identity = receipt.get("dependency_lock", {})
    if identity.get("base") != candidate["base"] or identity.get("original_git_blob") != hashlib.sha1(f"blob {len(lock_bytes)}\0".encode() + lock_bytes).hexdigest() or identity.get("staged_sha256") != lock_hash or identity.get("working_sha256") != digest(prepared / "source/package-lock.json"):
        raise Blocked("DCP prepared original/working lock provenance differs")
    if lock_hash != identity.get("original_sha256"):
        raise Blocked("DCP original dependency lock identity changed")
    if receipt.get("dependencies", {}).get("peer_policy") != "legacy-peer-deps" or receipt["dependencies"].get("lock_sha256") != receipt["dependency_lock"]["original_sha256"] or receipt["dependencies"].get("scripts") != "disabled":
        raise Blocked("DCP dependency preparation policy evidence is incomplete")
    dependencies = receipt["dependencies"]
    if dependencies.get("status") != "dcp-dependencies-prepared" or dependencies.get("install") != "npm-ci" or dependencies.get("pty") != "/usr/bin/script" or not isinstance(dependencies.get("npm_version"), str) or not re.fullmatch(r"\d+\.\d+\.\d+", dependencies["npm_version"]):
        raise Blocked("DCP dependency install/PTY evidence is incomplete")
    return receipt


def build_dcp(client: DockerClient, prepared: Path, root: Path, matrix: dict, budget: Budget, containers: Containers, evidence: dict) -> dict:
    receipt = load_dcp_prepared(prepared, matrix)
    actual_image = json.loads(client.call("image", "inspect", receipt["image_reference"], "--format", "{{json .}}", timeout=budget.remaining(30)))
    if actual_image.get("Id") != receipt["image"]["image_id"] or actual_image.get("Architecture") != "arm64" or actual_image.get("Os") != "linux" or not any(item.endswith("@" + receipt["image"]["digest"]) for item in actual_image.get("RepoDigests", [])):
        raise Blocked("local DCP image configuration or manifest identity changed")
    evidence.update({"candidate": {key: value for key, value in receipt["candidate"].items() if key != "files"}, "image": receipt["image"], "dependency_lock": receipt["dependency_lock"]})
    staged = root / "build-input"
    staged.mkdir(mode=0o700)
    shutil.copytree(prepared / "source", staged / "source", symlinks=True)
    shutil.copytree(prepared / "public-dependencies", staged / "dependencies", symlinks=True)
    for filename in ("build.mjs",):
        shutil.copyfile(DCP_FIXTURES / filename, staged / filename)
    for name, source in (("source", "source"), ("dependencies", "public-dependencies")):
        if file_inventory(staged / name) != receipt["inventories"][source]:
            raise Blocked("DCP build staging differs from its immutable preparation")
    output_dir = root / "build-output"
    output_dir.mkdir(mode=0o700)
    output = containers.execute(receipt["image_reference"], [(staged, "/fixtures", True), (output_dir, "/output", False)],
                                network="none", arguments=["/fixtures/build.mjs"], timeout=budget.remaining(900))
    result = json.loads(output)
    if result.get("status") != "dcp-build-passed" or result.get("scripts") != "disabled" or result.get("network") != "none" or [gate.get("name") for gate in result.get("gates", [])] != ["test", "typecheck", "check:package", "format:check"] or any(gate.get("code") != 0 for gate in result["gates"]):
        raise Blocked("DCP upstream build gate evidence is incomplete")
    artifact = file_inventory(output_dir / "package")
    if not all(name in artifact for name in ("dist/index.js", "dist/index.d.ts", "dist/tui.d.ts", "server.js", "tui.tsx", "LICENSE", "package.json", "package-lock.json")):
        raise Blocked("DCP server/TUI package artifact is incomplete")
    result.update({"candidate": evidence["candidate"], "artifact_sha256": hashlib.sha256(json.dumps(artifact, sort_keys=True).encode()).hexdigest(),
                   "implementation_sha256": {"orchestrator": digest(Path(__file__)), "build.mjs": digest(DCP_FIXTURES / "build.mjs")}})
    write_json(root / "dcp-built.json", {"schema_version": 1, "owner": containers.owner, "profile_sha256": digest(DCP_MATRIX), "prepared": str(prepared), "result": result, "artifact": artifact})
    evidence["build"] = result
    return result


def load_dcp_built(built: Path, matrix: dict) -> tuple[dict, dict]:
    if not built.is_absolute() or built.is_symlink() or built.resolve(strict=True) != built:
        raise Blocked("DCP build storage must be an explicit canonical directory")
    info = built.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Blocked("DCP build storage must be private and owned")
    receipt = json.loads((built / "dcp-built.json").read_text())
    if receipt.get("schema_version") != 1 or not re.fullmatch("[a-f0-9]{32}", receipt.get("owner", "")) or receipt.get("profile_sha256") != digest(DCP_MATRIX):
        raise Blocked("DCP build ownership/profile is invalid")
    preparation = load_dcp_prepared(Path(receipt["prepared"]), matrix)
    artifact = file_inventory(built / "build-output/package")
    result = receipt.get("result", {})
    candidate = {key: value for key, value in preparation["candidate"].items() if key != "files"}
    if result.get("candidate") != candidate or result.get("status") != "dcp-build-passed" or result.get("scripts") != "disabled" or result.get("network") != "none":
        raise Blocked("DCP build candidate/gate evidence differs")
    if [gate.get("name") for gate in result.get("gates", [])] != ["test", "typecheck", "check:package", "format:check"] or any(gate.get("code") != 0 for gate in result["gates"]):
        raise Blocked("DCP build requires every upstream gate")
    if artifact != receipt.get("artifact") or hashlib.sha256(json.dumps(artifact, sort_keys=True).encode()).hexdigest() != result.get("artifact_sha256"):
        raise Blocked("DCP built artifact inventory changed")
    if any(artifact.get(name) != entry for name, entry in preparation["inventories"]["source"].items()):
        raise Blocked("DCP built source differs from the selected candidate")
    return receipt, preparation


DCP_MISSING_CASES = (
    "compression_context_effects", "negative_compression_state_integrity", "global_agent_permission_matrix",
    "protected_content", "cancellation_timeout", "session_isolation", "lifecycle_registration_cardinality",
    "compressed_session_restore", "manual_server_restore_after_reload", "marker_policy_examples",
)


def validate_dcp_result(result: dict, host: dict) -> None:
    if not isinstance(result, dict) or result.get("status") != "dcp-smoke-observed" or result.get("evidence") != "actual-runtime" or result.get("version") != host["version"] or result.get("generation") != host["generation"]:
        raise Blocked("DCP runtime identity/evidence is incomplete")
    if type(result.get("model_requests")) is not int or not 1 <= result["model_requests"] <= 24:
        raise Blocked("DCP model request evidence exceeds its bound")
    checks = result.get("checks", {})
    if not isinstance(checks, dict):
        raise Blocked("DCP smoke checks must be an object")
    qualification = result.get("qualification", {})
    if not isinstance(qualification, dict) or qualification.get("status") != "blocked" or qualification.get("required_cases") != dict.fromkeys(DCP_MISSING_CASES, "unavailable"):
        raise Blocked("DCP missing acceptance cases must remain explicitly blocked")
    tui = checks.get("tui", {})
    if not isinstance(tui, dict) or any(tui.get(name) is not True for name in ("panel", "context", "stats", "manual_server_consumed_before_reload", "manual_file_retained_after_reload")) or checks.get("blocked_panel") is not True or checks.get("marker_transcript_retained_after_restart") is not True:
        raise Blocked("DCP actual TUI/server correlation or restart evidence is incomplete")
    for name in ("allow", "ask", "deny", "invalid"):
        case = checks.get(name, {})
        expected = name == "allow" or name == "ask" and host["generation"] == 1
        if not isinstance(case, dict) or case.get("block_count_increased") is not expected or type(case.get("active_blocks")) is not int or case["active_blocks"] < 0 or expected and case.get("frozen_input") is not True:
            raise Blocked("DCP compression/permission evidence is incomplete")
    if checks.get("issue642", {}).get("status") != "unresolved" or host["generation"] == 2 and checks.get("issue655") != "known-blocker-fail-closed":
        raise Blocked("DCP known blockers must remain explicit")


def execute_dcp_matrix(client: DockerClient, built: Path, foundation: Path, root: Path, matrix: dict, budget: Budget, containers: Containers, evidence: dict) -> dict:
    build, preparation = load_dcp_built(built, matrix)
    foundation_receipt = load_prepared(foundation)
    image = preparation["image"]
    if foundation_receipt["image_reference"] != preparation["image_reference"] or foundation_receipt["image"]["architecture"] != "arm64":
        raise Blocked("DCP host configuration preparation uses a different platform/image")
    actual = json.loads(client.call("image", "inspect", preparation["image_reference"], "--format", "{{json .}}", timeout=budget.remaining(30)))
    if actual.get("Id") != image["image_id"] or actual.get("Architecture") != "arm64" or actual.get("Os") != "linux" or not any(item.endswith("@" + image["digest"]) for item in actual.get("RepoDigests", [])):
        raise Blocked("local DCP runtime image identity changed")
    staged = root / "runtime-input"
    staged.mkdir(mode=0o700)
    shutil.copytree(built / "build-output/package", staged / "dcp", symlinks=True)
    shutil.copytree(foundation / "hosts", staged / "hosts", symlinks=True)
    runtime_helpers = ("driver.mjs", "terminal.mjs", "observer.mjs", "requests.mjs", "measurements.mjs")
    for filename in runtime_helpers:
        shutil.copyfile(DCP_FIXTURES / filename, staged / filename)
    if file_inventory(staged / "dcp") != build["artifact"] or file_inventory(staged / "hosts") != foundation_receipt["files"]:
        raise Blocked("DCP runtime staging differs from verified inputs")
    hosts = []
    evidence.update({"candidate": build["result"]["candidate"], "artifact_sha256": build["result"]["artifact_sha256"], "image": image,
                     "hosts": hosts, "implementation_sha256": {"orchestrator": digest(Path(__file__)), **{name: digest(DCP_FIXTURES / name) for name in runtime_helpers}}})
    failures = []
    for host in matrix["hosts"]:
        try:
            output = containers.execute(preparation["image_reference"], [(staged, "/fixtures", True)], network="none",
                                        arguments=["/fixtures/driver.mjs", host["version"], str(host["generation"])], timeout=budget.remaining(1200))
            result = json.loads(output)
            validate_dcp_result(result, host)
            hosts.append(result)
            failures.append(host["version"])
        except Exception as error:
            result = {"status": "blocked", **host, "reason": str(error)}
            if isinstance(error, ChildFailed):
                try:
                    child = json.loads(error.output)
                    if isinstance(child, dict):
                        result["child_evidence"] = child
                except ValueError:
                    pass
            hosts.append(result)
            failures.append(host["version"])
        containers.cleanup()
        if containers.cleanup_errors:
            raise Blocked("DCP host cleanup is unverified; remaining hosts were not started")
    if failures:
        raise Blocked("DCP baseline qualification incomplete on: " + ", ".join(failures))
    return evidence


def execute_matrix(client: DockerClient, prepared: Path, root: Path, matrix: dict, budget: Budget, containers: Containers, evidence: dict) -> dict:
    receipt = load_prepared(prepared)
    if receipt["image_reference"] != "node@" + matrix["image"]["platform_digests"][receipt["image"]["architecture"]]:
        raise Blocked("prepared image differs from the pinned matrix digest")
    results = []
    evidence.update({"image": receipt["image"], "artifacts": receipt["artifacts"], "hosts": results, "fixture_sha256": file_inventory(FIXTURES)})
    for host in matrix["hosts"]:
        host_budget = Budget(budget.remaining(600))
        host_root = root / host["version"]
        shutil.copytree(FIXTURES, host_root)
        source = prepared / "hosts" / host["version"]
        for name in ("bin", "node_modules"):
            shutil.copytree(source / name, host_root / name, symlinks=True)
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(source / name, host_root / name)
        output = containers.execute(
            receipt["image_reference"], [(host_root, "/fixtures", True)], network="none",
            arguments=["/fixtures/driver.mjs", host["version"], str(host["generation"])], timeout=min(budget.remaining(600), host_budget.remaining(600)),
        )
        result = json.loads(output)
        validate_host_result(result, host)
        results.append(result)
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in isolated OpenCode plugin runtime smoke")
    parser.add_argument("mode", choices=("client-check", "prepare", "run", "dcp-source", "dcp-prepare", "dcp-build", "dcp-run"))
    parser.add_argument("--docker", type=Path)
    parser.add_argument("--socket", type=Path, default=Path("/var/run/docker.sock"))
    parser.add_argument("--storage-parent", type=Path, default=Path(tempfile.gettempdir()))
    parser.add_argument("--prepared", type=Path)
    parser.add_argument("--foundation-prepared", type=Path)
    parser.add_argument("--export-locks", action="store_true", help="Write generated public dependency locks to the owned fixture source paths")
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--expect-source-sha256")
    parser.add_argument("--expect-diff-sha256")
    args = parser.parse_args(argv)
    if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
        parser.error("actual runtime execution requires macOS/Linux/WSL with a local Unix Docker socket")
    if args.mode.startswith("dcp-") and args.export_locks:
        parser.error("DCP modes do not export private locks")
    if args.mode in {"dcp-source", "dcp-prepare"} and not args.checkout:
        parser.error("DCP source selection requires an explicit private checkout")
    if args.mode == "dcp-build" and not args.prepared:
        parser.error("DCP build requires an explicit immutable preparation")
    if args.mode == "dcp-run" and (not args.prepared or not args.foundation_prepared):
        parser.error("DCP runtime requires explicit immutable DCP build and foundation preparation")
    if args.mode == "dcp-prepare" and (not args.expect_source_sha256 or not args.expect_diff_sha256):
        parser.error("DCP preparation requires explicitly selected source and diff digests")
    if args.mode == "dcp-source":
        try:
            selected = dcp_source(args.checkout, load_dcp_matrix())
            print(json.dumps({"status": "dcp-source-verified", **{key: value for key, value in selected.items() if key != "files"}, "file_count": len(selected["files"])}))
            return 0
        except Exception as error:
            print(json.dumps({"status": "blocked", "reason": str(error)}))
            return 1
    executable = args.docker or Path(shutil.which("docker") or "/missing-docker")
    report = {"schema_version": 1, "status": "blocked", "stage": "2A.1" if args.mode.startswith("dcp-") else 1}
    root = None
    containers = None
    keep_storage = False
    budget = Budget(3600 if args.mode == "dcp-run" else 1800 if args.mode == "run" else 900)
    try:
        executable = validate_docker(executable)
        if not args.storage_parent.is_dir():
            raise Blocked("storage parent must already exist")
        root = Path(tempfile.mkdtemp(prefix="oc-", dir=args.storage_parent))
        report["client"] = docker_client_probe(executable, root / "probe", budget)
        if args.mode == "client-check":
            report["status"] = "client-preflight-passed"
        elif args.mode == "dcp-prepare":
            client = DockerClient(executable, validate_socket(args.socket), root / "daemon-client")
            containers = Containers(client, uuid.uuid4().hex)
            receipt = prepare_dcp(client, root, load_matrix(), load_dcp_matrix(), budget, containers, args.checkout, args.expect_source_sha256, args.expect_diff_sha256, report)
            report["prepared"] = {key: value for key, value in receipt.items() if key not in {"inventories", "candidate"}}
            report["candidate"] = {key: value for key, value in receipt["candidate"].items() if key != "files"}
            report["storage"] = str(root)
            report["status"] = "dcp-prepared"
            keep_storage = True
        elif args.mode == "prepare":
            client = DockerClient(executable, validate_socket(args.socket), root / "daemon-client")
            containers = Containers(client, uuid.uuid4().hex)
            receipt = prepare(client, root, load_matrix(), budget, containers, generate=args.export_locks)
            report["prepared"] = {key: value for key, value in receipt.items() if key != "files"}
            report["prepared"]["file_count"] = len(receipt["files"])
            if args.export_locks:
                for host in load_matrix()["hosts"]:
                    destination = FIXTURES / "locks" / host["version"]
                    destination.mkdir(parents=True, exist_ok=True)
                    for name in ("package.json", "package-lock.json"):
                        write_json(destination / name, json.loads((root / "hosts" / host["version"] / name).read_text()))
            report["storage"] = str(root)
            report["status"] = "prepared"
            keep_storage = True
        elif args.mode == "dcp-build":
            client = DockerClient(executable, validate_socket(args.socket), root / "daemon-client")
            containers = Containers(client, uuid.uuid4().hex)
            build_dcp(client, args.prepared, root, load_matrix(), budget, containers, report)
            report["status"] = "dcp-build-passed"
            report["storage"] = str(root)
            keep_storage = True
        elif args.mode == "dcp-run":
            client = DockerClient(executable, validate_socket(args.socket), root / "daemon-client")
            containers = Containers(client, uuid.uuid4().hex)
            report["dcp_runtime"] = {}
            execute_dcp_matrix(client, args.prepared, args.foundation_prepared, root, load_matrix(), budget, containers, report["dcp_runtime"])
        else:
            if not args.prepared:
                raise Blocked("run requires an explicitly prepared snapshot")
            client = DockerClient(executable, validate_socket(args.socket), root / "daemon-client")
            containers = Containers(client, uuid.uuid4().hex)
            report["runtime"] = {}
            execute_matrix(client, args.prepared, root, load_matrix(), budget, containers, report["runtime"])
            report["status"] = "runtime-contracts-passed"
    except (Exception, KeyboardInterrupt) as error:
        report["reason"] = str(error)
        if isinstance(error, ChildFailed) and error.output.strip().startswith("{"):
            try:
                report["child_evidence"] = json.loads(error.output)
            except ValueError:
                report["child_evidence"] = "non-JSON child output"
    finally:
        if containers:
            containers.cleanup()
            if containers.cleanup_errors:
                report["cleanup_errors"] = containers.cleanup_errors
                report["status"] = "blocked"
                keep_storage = True
                report["storage"] = str(root)
        if root and not keep_storage:
            try:
                shutil.rmtree(root)
            except Exception as error:
                report.setdefault("cleanup_errors", []).append(f"owned storage: {error}")
                report["status"] = "blocked"
                report["storage"] = str(root)
                keep_storage = True
        report["cleanup"] = "owned-storage-retained" if keep_storage else "owned-storage-removed" if root else "nothing-created"
    if args.mode in {"run", "dcp-prepare", "dcp-build", "dcp-run"} and root:
        diagnostics = Path(tempfile.mkdtemp(prefix="oc-report-", dir=args.storage_parent))
        report["report_file"] = str(diagnostics / "report.json")
        write_json(diagnostics / "report.json", report)
    presentation = json.loads(json.dumps(report))
    for host in presentation.get("runtime", {}).get("hosts", []):
        host["event_count"] = len(host.pop("events", []))
        host["provider_call_count"] = len(host.pop("providerCalls", []))
        for outcome in host.get("outcomes", []):
            outcome["observed"] = [item["kind"] for item in outcome.pop("records", [])]
    if "child_evidence" in presentation and isinstance(presentation["child_evidence"], dict):
        presentation["child_evidence"] = {key: value for key, value in presentation["child_evidence"].items() if key not in {"events", "trace", "inventory", "providerCalls", "calls", "screens", "observer", "diagnostic"}}
    for build in (presentation.get("build", {}), presentation.get("child_evidence", {})):
        if isinstance(build, dict):
            for gate in build.get("gates", []):
                if isinstance(gate, dict):
                    gate.pop("stdout", None)
                    gate.pop("stderr", None)
    for host in presentation.get("dcp_runtime", {}).get("hosts", []):
        for name in ("events", "calls", "screens", "observer"):
            host[name + "_count"] = len(host.pop(name, []))
        if isinstance(host.get("child_evidence"), dict):
            host["child_evidence"] = {key: value for key, value in host["child_evidence"].items() if key not in {"events", "calls", "screens", "observer", "diagnostic"}}
    print(json.dumps(presentation, indent=2))
    return 0 if report["status"] in {"client-preflight-passed", "prepared", "runtime-contracts-passed", "dcp-prepared", "dcp-build-passed"} else 1


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt("termination requested")))
    raise SystemExit(main())
