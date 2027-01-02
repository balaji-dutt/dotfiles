"""Inert shared-source plans and one-time Mac cutover/recovery, invoked by python3.

Preparation reads committed objects/private recipe data and never changes project
or home files. Project operations are reviewed publication/recovery artifacts for
each repository's independently approved normal Git workflow. AT retains all
ledger-claimed consumers and composes six global bundles plus one vocabulary-only
instruction. Generated overwrite proposals are rejected; normal AT local reviewed
source publication remains required, never represented by an approval boolean.
No normal-launch command, worktree enrollment or ongoing deployment is provided.

Private recipe schemaVersion=1, format=opencode-macos-cutover-spec:
sources=[{id,root,commit}], inputs=[{source,path,image}], freeze=FREEZE,
operations=[{source,path,operation,pre,post,transform}],
requirements.projects={df|at|hl:{roles,
sampling,samplingRoutes,discovery,supportInputs,contextBefore?,contextAfter?,
contextRoleFiles?,samplingInheritedRoutes?}}. Context lists
reference committed source configuration documents in declared order.
DF contextRoleFiles may bind beads-issue-author and plan-reviewer to their exact
private_dot_config/opencode/agents/<id>.md committed inputs. These global Markdown
fields follow the global JSON contexts and precede the optional last contextAfter
reference to configs/opencode-v2/macos-deployment/host-effective-agents.jsonc.source.
Project JSON/Markdown follow that explicit host overlay.
HL infra-reviewer-deep may declare modelInheritance={roleModelDeclared:false,
globalDefaultSource:{source:df,path:configs/opencode-v2/macos-deployment/v1/opencode.jsonc.source},
globalDefaultModel,preserveUnset:true}; samplingInheritedRoutes must list that
role. Its actual committed blob/raw hash is checked. The default is evidence only:
old/new model fields remain absent,
xhigh remains explicit, and no concrete catalog route is manufactured.
Images are {type:absent}, {type:directory,
mode}, or {type:file|symlink,mode,sha256,link?}; committed images additionally
carry blob and gitMode. Roles map IDs to {path?,restricted?,samplingScope?};
discovery rows are {directory,paths}; supportInputs are {source,path} references.
Transforms are copy(input), projection(projection,canonical), anchors(replacements
of {anchor,count,replacement}), ansible-wrapper, or directory. Every reference
must occur in inputs. Exact postimage hashes bind inert source-change artifacts.
The obsolete project-bundle mechanism is rejected; bundles may only be omitted or empty.
The HL planner projection may additionally select agents.plan from its exact
migration/opencode-v2-agents/inputs/projections.json aggregate, with canonical
bound to the same committed .opencode/agents/plan.md preimage. Other aggregate
selections are refused; standalone projections retain sourceDigest verification.

The private manifest.json embeds payloads as preBytes/postBytes and inputBytes
base64; journal.json
records selector state and per-path intent/done. window.json binds manifestSha256,
freeze, gates={name:{operatorVerified:true,evidence:nonempty-string}}, selector=
{path,preState:absent|false,preSha256,postSha256,mode}, clientFile={path,image},
binary={path,resolved,image}, sourcePublications={project:{commit}}, and
sourceRecovery={project:{commit}}. Evidence strings are operator declarations,
not machine verification of package recovery, quiescence or native behavior.

Preparation creates catalog-comparison-key.json exclusively in the owned private
0700 handoff root, with mode 0600, a fresh 32-byte comparison key and handoff ID.
Private manifest.comparisonKey retains only {id,sha256:<random-key commitment>}.
Sealing copies the same private key file; missing/wrong/linked keys stop evidence
reuse rather than generating a replacement. The key is never a provider credential
or a public/repository input. HMAC-SHA256 fingerprints serve only this receipt's
opaque equality/subset checks, not encryption or native/provenance attestation.

deployment-targets.json requires retirementSource=RETIREMENTS and no launch check.
The retirement artifact is {schemaVersion:1,format:opencode-macos-global-retirements,
selector:opencode_macos_v2,platform:darwin,targetRoot:home,selected:[files],unselected:
[files]}. manifest.retirementSource retains {source:df,path:RETIREMENTS,image,bytes}
and is also in the verified inputs closure. All runtime target sources are inputs.
global_retirements(root,manifest,journal,home=...,reverse=False) uses exact images
in journal.globalQualified.selected/unselected, privately retains per-path bytes,
and records intent/done. It accepts no links, directories, wildcard or unmanaged
deletions. Missing installed postimages are conflicts, not inferred removals. A
reverse remove-intent with its exact qualified preimage still present is an
unperformed removal and is marked restored without rewriting the target.

select captures owned v1 preimages using explicit read-only chezmoi cat. After
selection, retire-globals removes exact legacy targets and stages selected renders.
The operator performs targeted external apply with scripts excluded, then
confirm-globals checks every rendered image/mode. Inverse recovery removes native
targets only against qualified selected postimages and restores exact preimages.
Selector restoration precedes recovery/automation. No package/state installer,
snapshot framework, automatic dependency hydration, reset or clean is implemented.

requirements.projects.at.retainAndCompose is {schemaVersion:1,
format:at-retain-and-compose,terminology:{path:AT_TERMINOLOGY,image,mapping:{Bash:
shell,task:subagent}},globalBundles:{intake:INTAKE_REF,ownerManifest:OWNER_MANIFEST_REF},
ledgerInputs:[{source:at,path}]}. Legacy skills.paths normalizes to the same literal
ordered selections in the same .opencode/opencode.jsonc declaring/location context.
That retained prefix (including ./skills) precedes the six AT_SKILLS individual
~/.config/opencode/skill/<id> directories in their agreed suffix order. Duplicate
normalized paths and newly introduced parent-root repetitions are refused.
The sole appended instruction is the exact
terminology_instruction() bytes, created with explicit absence and mode 0644 using
transform.kind=native-terminology. No other instruction/policy change is implied.

The immutable intake/owner manifest, all twenty skill payloads, and each managed
selection wrapper must be verified committed inputs. manifest.globalBundleImages
binds complete selected rendered files, not runtime skill-ID loading. Actual skill
loading remains a separate operator gate. No per-project copies or v1 fallback
are accepted. atRetainedTrees binds generated consumers, canonical/Claude roots,
ledger references and unchanged AT inputs through migration/current HEAD tree
identities. Unrelated product paths remain outside that frozen source closure.

Operations may additionally carry base and baseReplacements: counted replacements
from the final postBytes to an exact reviewed pre-sampling base image. Frozen pre
and post images never change during maintenance. The retained manifest stores
baseBytes alongside them. validation.commands has one {id,stage:base,
kind:baseline-catalog}, one {id,stage:final,kind:post-catalog}, and at least one
{id,stage:final,kind:benign-runtime,argv}. Catalog descriptors have no argv/output.
Runtime argv must contain ["--server","{server}"]; only that exact placeholder is
substituted. operator validate --check ID --cwd ROOT --binary EXE always requires
fresh human confirmation. sampling-base verifies actual shared migration commits,
then changes only the exact sampling document final->base. sampling-final requires
baseline evidence and restores the committed final; accept records one-time
maintenance acceptance, never launch authorization. Interrupted sampling can be
aborted by deselect, sampling-restore, then independently approved source recovery
commits and recover-globals. Recovery checks commit, HEAD, and every owned working
path against recorded preimages before global recovery writes. No helper
publishes/reverts ordinary project source.

Sampling rows are {providerID,model,variant:null|string,temperature,reasoning?}.
Optional static reasoning is a nonempty nested subset of {settings,body} from
qualified source; it is not copied into config rows. Account-specific values are
observed during maintenance, never invented during staging. If no static subset
is supplied, window.reasoningExpectations[project] must provide {providerID,model,
variant,reasoning,baselineReceiptSha256,operatorVerified:true,evidence} before
finalization. These meaning reviews are constraints on captured observations,
not machine-native evidence. Their resolved digest is frozen at finalization.
samplingRoutes maps every affected effective agent ID to {providerID,model,
variant:null|string}, including other same-model users. Model-level temperature
affects all those routes. Base project images contain no applicable model/variant
settings.temperature or body.temperature; final images differ only by the approved
provider/model/variant body.temperature augmentations.

Catalog capture invokes only [B,"api",operation,"--server",U,"--param",
"location[directory]="+R]. CATALOG_READS repeats native model.list/agent.list reads
between three location.get reads. model.list/agent.list use {location:{directory},
data:[Info...]}; location.get is direct {directory,project:{id,directory,canonical}}.
Models require providerID/id/modelID; agents require id and use model.providerID/id
with optional variant. Missing affected agent models stop; no defaults are filled.
Only the helper derives {format:private-sampling-evidence-v1,comparisonKeyID,
providers,routes,unresolvedAgentFingerprints}. Models retain no raw Model.Info:
opaqueFingerprint covers the complete normalized model with only the approved
body.temperature augmentation locations removed consistently. Scope rows retain
approved variant IDs, verified numeric temperature facts and bounded reasoningNodes
whose paths/values are keyed fingerprints and whose kinds are fixed JSON types.
Nested expectations can be checked after baseline without keeping opaque values;
no flattened reasoning-key heuristic or redundant config copies are used. Headers,
sibling variants, prompts, metadata and all unmasked fields remain equality-bound.
Safe location retains only the exact approved root and keyed project/full-response
fingerprints. Raw native objects are transient, including on rejection. Legacy raw
catalog/location journals are refused without reserialization or automatic cleanup.
Repeated reads detect drift, not atomicity or full readiness.
Names-only models and bare debug agents output are not native capture evidence.

Every validate invocation owns a fresh foreground [resolvedB,"serve","--hostname",
"127.0.0.1","--port","0"] child in R. The resolved native artifact is checked
against the prepared file image; aliases/wrappers are not executed. The exact
listener announcement supplies U. [resolvedB,"api","GET","/api/info","--server",U]
must return the selected version, positive integer retained-child PID, and matching
advertised loopback URLs while that child remains alive. Startup failures have a
bounded budget. This is self-reported API PID plus retained-child/pinned-source
binding, not kernel socket-owner, process-image, or cryptographic proof. Artifact
provenance remains a separate qualification. Obsolete validationServer and
identityReceipt inputs are refused; no incumbent service/daemon is discovered.

A fresh helper-owned OPENCODE_PASSWORD is injected only into server/API/runtime
child environments, never argv or stored environment digests. Startup stdout is
drained transiently and stderr discarded. API output containing that secret is
withheld. Only the retained child is terminated/waited, with bounded owned-child
kill escalation and reader shutdown in finally. Unverified cleanup fails the phase.

Temporary private stdout/stderr files accept up to CATALOG_LIMIT/API_STDERR_LIMIT
bytes per request and API_TOTAL_LIMIT total, with a 60-second request timeout.
Agent prompts and diagnostics are not persisted or printed; keyed response
fingerprints and argument hashes bind
each input. journal.validations[commandID+":"+absoluteRoot] binds execution,
manifest/release/nativeContract/project/root/baseCommit, command/request/response
digests, retained-child/source-backed server binding, observed location, deployment/environment/binary,
the helper-derived report, and receiptSha256. Post receipts additionally bind
baselineReceiptSha256. Native runtime/account/request checks remain human gates.
Child PWD is the selected project root. binding.inheritedEnvironmentFingerprint binds
all other environment values; executionEnvironmentFingerprint binds the full child
prepared environment including PWD but excluding transient server auth. No
environment values or fresh passwords are persisted in these receipts. Ordinary
source/file SHA digests remain integrity identities, not confidentiality claims.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import copy
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import secrets
import selectors
import stat
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit


DURABLE = Path(".local/share/dotfiles-migration/opencode-macos-v2")
METADATA = "configs/opencode-v2/macos-deployment/deployment-targets.json"
CLIENT = "configs/opencode-v2/macos-deployment/client-merge.json.source"
RETIREMENTS = "configs/opencode-v2/macos-deployment/global-retirements.json"
V1_CONTEXT = {"source": "df", "path": "configs/opencode-v2/macos-deployment/v1/opencode.jsonc.source"}
AT_TERMINOLOGY = ".opencode/instructions/native-tool-terminology.md"
AT_SKILLS = ("plugin-developer", "prompt-engineer", "prompt-evaluator", "prompt-optimizer", "skill-creator", "skill-reviewer")
INTAKE_ROOT = "configs/opencode-v2/macos-2.4.5/specialist-intake"
INTAKE_REF = {"source": "df", "path": INTAKE_ROOT + "/metadata/intake.json"}
OWNER_MANIFEST_REF = {"source": "df", "path": INTAKE_ROOT + "/metadata/preparation-manifest.json"}
OWNER_MANIFEST_SHA = "acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872"
AT_RETAINED_ROOTS = (".opencode/agents", ".opencode/skills", ".agentic-tooling", "agents", "skills", "contracts", ".claude",
                     "generated", "CLAUDE.md", "AGENTS.md")
HELPER = "assets/opencode-macos-cutover.py"
COMPARISON_KEY_FILE = "catalog-comparison-key.json"
EVIDENCE_NODE_LIMIT = 4096
EVIDENCE_DEPTH_LIMIT = 32
FREEZE = {
    "version": "2.7.0", "source": "0bca64a044e2313bc4120aabb9b7eef995dcee1c",
    "recipe": "b7c65077bd76d8fa0318d3cf05501864c39967a9",
    "arm64Sha256": "241b846a3008c6b5ca091f50d9cedcfcebd21b298d51e9b83c451bb2821a055c",
    "formula": "anomalyco/tap/opencode-v2", "recoveryVersion": "1.19.6",
}
PINS = {
    "df": "711f91025fec4d217cfd93d75332d2e78eb06e4b",
    "at": "b21897e77f20be03da6bce46e986e94c0637ecfc",
    "hl": "97439655134ba20061ffe00f9e8a5e8d8e9474aa",
}
EVIDENCE_PINS = {
    "ownerNative": "2b25ddf1fab5d056a6819af59d8ec5176b9cc90a",
    "reviewLoopOwner": "263c5a1137584b2840be6463c0a1d2012710de28",
    "hlReviewLoop": "1afb44e3fe98fb8cf7632f608e16f8b97f15651d",
    "hlAnsible": "ee0c65f70636b7666bd4cfb80bb96edad69201d2",
}
CLAUDE_UNSET = {
    "df": set(),
    "at": {"workflow-steward", "architecture-reviewer", "refactoring-steward",
           "plan-reviewer", "test-strategist", "repo-reviewer", "docs-writer"},
    "hl": {"change-steward", "architecture-reviewer", "infra-reviewer",
           "plan-reviewer", "terraform-builder"},
}
SAMPLING = {
    "df": [],
    "at": [("opencode-go", "deepseek-v4-pro", "high", 0.2),
           ("opencode-go", "deepseek-v4-pro", "xhigh", 0.2)],
    "hl": [("opencode-go", "deepseek-v4-pro", "high", 0.2),
           ("opencode-go", "deepseek-v4-pro", "xhigh", 0),
           ("opencode-go", "qwen3.7-plus", None, 0.3),
           ("openai", "gpt-5.6-terra", None, 0.2)],
}
GATES = {
    "select": {"all-v1-writers-closed", "restart-update-apply-races-suspended",
               "actual-boundaries-inventoried", "cold-snapshot-restore-verified",
               "exact-v1-supported-reinstall-qualified", "frozen-official-v2-installed",
               "path-link-pin-updater-verified", "effective-selector-path-verified"},
    "retire-globals": set(),
    "confirm-globals": {"targeted-global-apply-scripts-excluded", "hold-reconciled",
                        "pending-review-ansible-state-reconciled", "client-merge-reviewed",
                        "skill-precedence-and-discovery-verified", "review-loop-dependencies-qualified"},
    "sampling-base": {"shared-source-publication-approved", "validation-writers-closed"},
    "validate": set(),
    "sampling-final": {"validation-writers-closed", "base-catalog-before-overlays"},
    "accept": {"models-variants-account-verified", "manual-auto-denies-verified",
                  "delegation-depth-beads-verified", "mcp-search-plugins-verified",
                  "deployed-source-map-verified", "benign-first-launch-accepted", "runtime-sampling-request-verified",
                  "runtime-skill-loading-verified"},
    "deselect": {"all-v2-writers-and-owned-services-closed", "cold-v2-state-retained",
                 "restart-update-apply-races-suspended"},
    "sampling-restore": {"all-v2-writers-and-owned-services-closed"},
    "recover-globals": {"inverse-selector-render-hold-launchers-verified",
                        "exact-v1-package-and-pre-v2-state-restored", "shared-source-recovery-approved"},
}
NATIVE_SAMPLING = {
    "version": "2.7.0", "source": "0bca64a044e2313bc4120aabb9b7eef995dcee1c",
    "overlay": "ConfigProviderPlugin.overlayVariants", "selection": "ModelResolver.withVariant",
    "lowering": "options.http.body -> route/client -> route/send.bodyWithOverlay -> serialized JSON",
}
CATALOG_LIMIT = 8 * 1024 * 1024
API_STDERR_LIMIT = 256 * 1024
API_TOTAL_LIMIT = 32 * 1024 * 1024
CATALOG_READS = ("location.get", "model.list", "agent.list", "location.get", "model.list", "agent.list", "location.get")
SERVER_STARTUP_SECONDS = 30
SERVER_STOP_SECONDS = 5
SERVER_STARTUP_LIMIT = 64 * 1024
NATIVE_EXECUTABLE_MAGIC = {b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe",
                           b"\xbe\xba\xfe\xca", b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca"}
REVIEW_LEGACY = {"review-loop-marker.js", "review-loop-enforcer.js", "review-loop-gate.js"}
RETIRE = {
    "df": {".opencode/plugins/" + p for p in REVIEW_LEGACY | {"editor-markdownlint-suppress.js", "event-tap.js"}},
    "at": {"plugins/" + p for p in {"workflow-planning-guard.js", "editor-markdownlint-suppress.js", "event-tap.js"}},
    "hl": {".opencode/plugins/" + p for p in REVIEW_LEGACY | {
        "ansible-workflow-reminder.js", "ansible-workflow-state-manager.js",
        "editor-markdownlint-suppress.js", "event-tap.js", "claude-bridge-opencode-path-guard.js"}},
}


class Stop(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def decode(data):
    def constant(_):
        raise Stop("non-finite JSON number")
    return json.loads(data, object_pairs_hook=pairs, parse_constant=constant)


def jsonc(data):
    text = data.decode()
    pattern = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/'
    text = re.sub(pattern, lambda m: m[0] if m[0].startswith('"') else " ", text)
    text = re.sub(r'("(?:\\.|[^"\\])*"|,\s*[}\]])',
                  lambda m: re.sub(r'^,', '', m[0]), text)
    return decode(text)


def rel(name):
    require(isinstance(name, str) and name and "\\" not in name and ":" not in name,
            "invalid relative path")
    require(not name.startswith("/") and all(p not in {"", ".", "..", ".git"}
            and not re.search(r"[\x00-\x1f]", p) for p in name.split("/")),
            "path traversal or Git metadata path")
    return name


def safe_path(root, name):
    target = root / rel(name)
    for parent in (root, *target.parents):
        if parent == root.parent:
            break
        require(not parent.is_symlink(), "symlink ancestor refused")
    return target


def absolute_root(value):
    root = Path(value)
    require(root.is_absolute() and ".." not in root.parts, "absolute root required")
    require(root.resolve() == root and root.is_dir(), "root must be a real directory")
    return root


def private_root(value):
    root = absolute_root(value)
    info = root.stat()
    require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "private root must be owned 0700")
    for parent in (root, *root.parents):
        require(not (parent / ".git").exists(), "private handoff must be outside Git trees")
    return root


def read_private(root, name):
    target = safe_path(root, name)
    info = target.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600,
            "private input must be an owned 0600 regular file")
    return target.read_bytes()


def fsync_dir(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_private(root, name, data):
    target = safe_path(root, name)
    require(not target.is_symlink(), "private output symlink refused")
    fd, temporary = tempfile.mkstemp(prefix=".cutover-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        fsync_dir(target.parent)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def create_comparison_key(root):
    root = private_root(root)
    key = secrets.token_bytes(32)
    identity = secrets.token_hex(16)
    document = {"schemaVersion": 1, "format": "opencode-catalog-comparison-key", "id": identity,
                "key": base64.b64encode(key).decode()}
    try:
        fd = os.open(safe_path(root, COMPARISON_KEY_FILE), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError as exc:
        raise Stop("comparison key already exists; preserve and reconcile the private handoff") from exc
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(encoded(document))
        stream.flush()
        os.fsync(stream.fileno())
    fsync_dir(root)
    return {"id": identity, "sha256": sha(key)}


def comparison_key(root, manifest):
    root = private_root(root)
    binding = manifest.get("comparisonKey", {})
    require(isinstance(binding, dict) and set(binding) == {"id", "sha256"}
            and isinstance(binding["id"], str) and re.fullmatch(r"[0-9a-f]{32}", binding["id"])
            and isinstance(binding["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", binding["sha256"]),
            "privacy comparison key binding required")
    try:
        document = decode(read_private(root, COMPARISON_KEY_FILE))
    except OSError as exc:
        raise Stop("private comparison key unavailable; evidence cannot be reused") from exc
    require(isinstance(document, dict) and set(document) == {"schemaVersion", "format", "id", "key"}
            and document["schemaVersion"] == 1 and document["format"] == "opencode-catalog-comparison-key"
            and document["id"] == binding["id"], "private comparison key identity mismatch")
    key = base64.b64decode(document["key"], validate=True)
    require(len(key) == 32 and hmac.compare_digest(sha(key), binding["sha256"]), "private comparison key binding mismatch")
    return key


def evidence_canonical(value):
    if type(value) is float and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: evidence_canonical(item) for key, item in value.items()}
    if isinstance(value, list):
        return [evidence_canonical(item) for item in value]
    return value


def evidence_fingerprint(key, domain, value):
    payload = (value if isinstance(value, bytes) else
               json.dumps(evidence_canonical(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    return hmac.new(key, b"opencode-private-evidence-v1\0" + domain.encode() + b"\0" + payload, hashlib.sha256).hexdigest()


@contextmanager
def locked(root):
    import fcntl
    fd = os.open(safe_path(root, "lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        require(info.st_nlink == 1 and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o600, "unsafe lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Stop("operator busy; no lock stealing") from exc
        yield
    finally:
        os.close(fd)


def git(root, *args):
    require(args[0] in {"rev-parse", "ls-tree", "cat-file", "merge-base", "diff"},
            "non-read-only Git command")
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-C", str(root),
         "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
         "-c", "core.filemode=true", "-c", "core.symlinks=true", *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False,
        env={"PATH": os.defpath, "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0",
             "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"})
    require(result.returncode == 0, "source identity/object check failed")
    return result.stdout


def commit_id(root, value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value)
            and len(set(value)) > 1, "actual full commit SHA required")
    require(git(root, "rev-parse", "--verify", value + "^{commit}").strip().decode() == value,
            "commit does not exist")
    return value


def source_file(source, name):
    rel(name)
    require(not any(p.startswith(".env") or p in {"auth.json", "credentials.json", "logs"}
                    for p in PurePosixPath(name).parts), "non-source input refused")
    row = git(source["root"], "ls-tree", "-z", source["commit"], "--", name)
    if not row:
        return {"type": "absent"}, b""
    require(row.count(b"\0") == 1, "source path is not one object")
    header, actual = row.rstrip(b"\0").split(b"\t")
    mode, kind, blob = header.decode().split()
    require(actual.decode() == name and kind == "blob" and mode in {"100644", "100755", "120000"},
            "unsupported committed type")
    data = git(source["root"], "cat-file", "blob", blob)
    image = {"type": "symlink" if mode == "120000" else "file",
             "mode": 0o777 if mode == "120000" else int(mode[-3:], 8),
             "sha256": sha(data), "blob": blob, "gitMode": mode}
    if mode == "120000":
        image["link"] = data.decode()
    return image, data


def identity(image):
    return {k: image[k] for k in ("type", "mode", "sha256", "link") if k in image}


def inspect(target):
    """Return canonical Git symlink mode and exact regular-file/directory modes."""
    if not os.path.lexists(target):
        return {"type": "absent"}, b""
    info = target.lstat()
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISLNK(info.st_mode):
        text = os.readlink(target)
        return {"type": "symlink", "mode": 0o777, "sha256": sha(os.fsencode(text)),
                "link": text}, os.fsencode(text)
    if stat.S_ISDIR(info.st_mode):
        return {"type": "directory", "mode": mode}, b""
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "special/hardlinked file refused")
    data = target.read_bytes()
    return {"type": "file", "mode": mode, "sha256": sha(data)}, data


def metadata(data):
    require(data.get("schemaVersion") == 1 and data.get("targetRoot") == "home"
            and data.get("selector") == "opencode_macos_v2" and data.get("platform") == "darwin",
            "missing/unsupported deployment metadata contract")
    require("operatorLaunchCheck" not in data and data.get("retirementSource") == RETIREMENTS,
            "one-time deployment requires the exact retirement source, not launch enrollment")
    targets = data.get("targets")
    require(isinstance(targets, list) and targets, "explicit deployment targets required")
    names = set()
    for item in targets:
        rel(item["source"])
        target = item["target"]
        require(rel(target) and not re.search(r"[\*?\[\]{}~]", target) and target not in names
                and item.get("mode") in {"0600", "0644", "0755"},
                "unsafe/duplicate deployment target")
        names.add(target)
    require(".config/opencode/macos-v2/host-effective-agents.jsonc" in names, "host overlay target missing")
    return data


def retirement_contract(data):
    require(isinstance(data, dict) and data.get("schemaVersion") == 1 and data.get("format") == "opencode-macos-global-retirements"
            and data.get("selector") == "opencode_macos_v2" and data.get("platform") == "darwin"
            and data.get("targetRoot") == "home", "unsupported global retirement contract")
    sets = []
    for mode in ("selected", "unselected"):
        names = data.get(mode)
        require(isinstance(names, list) and all(isinstance(name, str) for name in names)
                and len(set(names)) == len(names), "duplicate/missing exact retirement list")
        for name in names:
            rel(name)
            require(name.startswith(".config/opencode/") and not re.search(r"[\*?\[\]{}~]", name),
                    "retirements require exact OpenCode runtime file paths")
        sets.append(set(names))
    require(not sets[0] & sets[1] and any(sets), "ambiguous or empty retirement selections")
    return data


def source_retirements(manifest):
    source = manifest.get("retirementSource", {})
    require(source.get("source") == "df" and source.get("path") == RETIREMENTS
            and manifest["deployment"].get("retirementSource") == RETIREMENTS, "retirement source binding missing")
    raw = base64.b64decode(source["bytes"], validate=True)
    bound_input({"source": "df", "path": RETIREMENTS}, [source], lambda _: raw)
    data = retirement_contract(decode(raw))
    require(data == manifest.get("retirements"), "retirement artifact bytes changed")
    targets = {row["target"] for row in manifest["deployment"]["targets"]}
    require(set(data["unselected"]) <= targets and not set(data["selected"]) & targets,
            "retirement/runtime target closure conflict")
    return data, source["image"]["sha256"]


def publication_blockers(operations):
    paths = sorted(row["path"] for row in operations if row["source"] == "at"
                   and row["path"].startswith((".opencode/agents/", ".opencode/skills/")))
    return ([{"project": "at", "code": "AT-generated-consumer-ownership-unresolved", "paths": paths}]
            if paths else [])


def terminology_instruction():
    return ("# Native tool terminology\n\n"
            "In existing agent and skill instructions, `Bash` means the native `shell` tool,\n"
            "and task delegation means the native `subagent` tool.\n\n"
            "This is vocabulary only. Existing permissions, named delegation restrictions,\n"
            "scope limits, approval requirements, and workflow gates remain authoritative.\n").encode()


def at_operation_scope(operations):
    for row in operations:
        if row["source"] != "at":
            continue
        allowed = ((row["path"] == ".opencode/opencode.jsonc" and row["operation"] == "replace")
                   or (row["path"] == AT_TERMINOLOGY and row["operation"] == "create" and row["pre"] == {"type": "absent"})
                   or (row["path"] in RETIRE["at"] and row["operation"] == "remove"))
        require(allowed, "AT retain-and-compose forbids generated, canonical, Claude, ledger or unrelated source operations")


def at_policy_preserved(before, after, roles):
    require(before.get("permission") == after.get("permission"), "AT unrelated project permission mutation")
    for name in set(before.get("agent", {})) | set(after.get("agent", {})):
        old, new = copy.deepcopy(before.get("agent", {}).get(name, {})), copy.deepcopy(after.get("agent", {}).get(name, {}))
        for row in (old, new):
            for field in ("model", "variant", "reasoningEffort", "temperature"):
                row.pop(field, None)
            permission = row.get("permission", {})
            if roles.get(name, {}).get("restricted"):
                for action in ("execute", "opencode_api"):
                    if row is new and action in permission:
                        require(permission[action] == "deny", "AT native whole-action grant is prohibited")
                    permission.pop(action, None)
            if not permission:
                row.pop("permission", None)
        if name in {"agent-engineer", "special-builder"} and old != new:
            narrowed = copy.deepcopy(old)
            rules = narrowed.get("permission", {}).get("bash", {})
            for pattern, effect in rules.items():
                if effect == "allow":
                    rules[pattern] = "ask"
            require(new == narrowed, "AT specialist policy differs beyond the approved ask projection")
        else:
            require(old == new, "AT unrelated role body/permission/delegation mutation")
    for name, row in after.get("agents", {}).items():
        require(set(row) <= {"model", "permissions"}, "AT native overlay must remain body-free")
        previous = before.get("agents", {}).get(name, {}).get("permissions", [])
        rules = row.get("permissions", [])
        require(rules[:len(previous)] == previous, "AT native permission order changed")
        for rule in rules[len(previous):]:
            require(roles.get(name, {}).get("restricted") and rule in [
                {"action": action, "resource": "*", "effect": "deny"} for action in ("execute", "opencode_api")],
                "AT native overlay introduces an unrelated grant or policy rule")
    require(set(before.get("agents", {})) <= set(after.get("agents", {})), "AT native role definition removed")


def global_bundle_availability(contract, spec, input_data, deployment):
    require(contract == {"intake": INTAKE_REF, "ownerManifest": OWNER_MANIFEST_REF},
            "source-bound complete global bundle availability contract required")
    intake_bytes, _ = bound_input(INTAKE_REF, spec["inputs"], input_data)
    owner_bytes, _ = bound_input(OWNER_MANIFEST_REF, spec["inputs"], input_data)
    require(sha(owner_bytes) == OWNER_MANIFEST_SHA, "immutable native owner manifest changed")
    intake, owner = decode(intake_bytes), decode(owner_bytes)
    require(intake.get("schemaVersion") == 1 and intake.get("format") == "dotfiles-native-specialist-intake"
            and intake.get("owner", {}).get("deliveryCommit") == EVIDENCE_PINS["ownerNative"]
            and intake["owner"]["manifest"] == {"path": OWNER_MANIFEST_REF["path"], "sha256": OWNER_MANIFEST_SHA},
            "global native bundle lineage mismatch")
    outputs = {row["path"]: row for row in owner["outputs"]}
    require(len(outputs) == len(owner["outputs"]), "duplicate native owner output")
    targets = {row["target"]: row for row in deployment["targets"]}
    expected, counts = {}, {name: 0 for name in AT_SKILLS}
    for row in intake["files"]:
        if row["kind"] != "skill":
            continue
        prefix = INTAKE_ROOT + "/config-root/skills/"
        require(row["path"].startswith(prefix), "native skill source outside immutable intake")
        suffix = row["path"][len(prefix):]
        name = suffix.split("/", 1)[0]
        require(name in counts, "unexpected native skill bundle")
        payload, image = bound_input({"source": "df", "path": row["path"]}, spec["inputs"], input_data)
        output = outputs.get(row["ownerOutputPath"], {})
        digest = "sha256:" + sha(payload)
        require(digest == row["digest"] and output.get("digest") == image["sha256"]
                and "sha256:" + output.get("sourceDigest", "") == row["sourceDigest"], "native skill bundle bytes/lineage changed")
        target = ".config/opencode/skill/" + suffix
        wrapper = "private_dot_config/opencode/skill/" + suffix + ".tmpl"
        require(target not in expected and targets.get(target) == {"target": target, "source": wrapper, "mode": "0644"},
                "global managed native skill target closure missing or ambiguous")
        bound_input({"source": "df", "path": wrapper}, spec["inputs"], input_data)
        expected[target] = {"type": "file", "mode": 0o644, "sha256": sha(payload)}
        counts[name] += 1
    require(counts == dict(zip(AT_SKILLS, (3, 4, 5, 3, 3, 2))), "six complete native global bundles required")
    return expected


def at_composition_contract(spec, contract, before, after, operations, input_data, deployment):
    at_operation_scope(operations)
    proposal = contract.get("retainAndCompose")
    require(isinstance(proposal, dict) and proposal.get("schemaVersion") == 1
            and proposal.get("format") == "at-retain-and-compose" and set(proposal) == {
                "schemaVersion", "format", "terminology", "globalBundles", "ledgerInputs"},
            "AT retain-and-compose private proposal contract required; approval booleans cannot substitute")
    require(not spec.get("bundles"), "obsolete project-bundle mechanism is not supported by the shared-source plan")
    config_rows = [row for row in operations if row["source"] == "at" and row["path"] == ".opencode/opencode.jsonc"]
    require(len(config_rows) == 1 and config_rows[0]["operation"] == "replace",
            "AT skill normalization must retain the same declaring/location document")
    original = before.get("skills")
    if isinstance(original, dict):
        require(set(original) == {"paths"}, "unsupported legacy skill selection normalization")
        original = original["paths"]
    require(isinstance(original, list) and all(isinstance(path, str) and path for path in original),
            "earlier configured skill paths must be retained")
    suffix = ["~/.config/opencode/skill/" + name for name in AT_SKILLS]
    combined = original + suffix
    require(len({posixpath.normpath(path) for path in combined}) == len(combined),
            "duplicate configured skill paths or native bundle repetition")
    require(after.get("skills") == combined,
            "AT must retain earlier skill selections before the exact six individual native paths")
    instructions = before.get("instructions", [])
    require(isinstance(instructions, list) and AT_TERMINOLOGY not in instructions
            and after.get("instructions") == instructions + [AT_TERMINOLOGY], "AT unrelated instruction mutation or ordering change")
    allowed = {"agent", "agents", "instructions", "skills", "plugin", "plugins", "providers", "experimental", "subagent_depth"}
    require(all(before.get(key) == after.get(key) for key in set(before) | set(after) if key not in allowed),
            "AT unrelated project configuration/policy mutation")
    experimental = copy.deepcopy(before.get("experimental", {}))
    experimental["subagent_depth"] = 1
    require(after.get("experimental") == experimental and "subagent_depth" not in after,
            "AT unrelated or ambiguous experimental depth/policy mutation")
    require(after.get("providers", {}) == sampling_overlay(before, contract.get("sampling", [])).get("providers", {}),
            "AT provider mutation exceeds approved project sampling")
    def retained_plugins(config):
        result = []
        for entry in config.get("plugin", []):
            result.append({"package": entry} if isinstance(entry, str) else {"package": entry[0], "options": entry[1]})
        result.extend({"package": entry} if isinstance(entry, str) else entry for entry in config.get("plugins", []))
        retired = REVIEW_LEGACY | {Path(path).name for path in RETIRE["at"]}
        return [entry for entry in result if not entry["package"].endswith("/review-loop-v2")
                and Path(entry["package"]).name not in retired]
    require(retained_plugins(before) == retained_plugins(after), "AT unrelated plugin/instruction policy mutation")
    rows = [row for row in operations if row["source"] == "at" and row["path"] == AT_TERMINOLOGY]
    expected = {"type": "file", "mode": 0o644, "sha256": sha(terminology_instruction())}
    require(len(rows) == 1 and rows[0]["pre"] == {"type": "absent"} and rows[0]["post"] == expected
            and base64.b64decode(rows[0]["postBytes"], validate=True) == terminology_instruction()
            and proposal.get("terminology") == {"path": AT_TERMINOLOGY, "image": expected,
                                               "mapping": {"Bash": "shell", "task": "subagent"}},
            "AT terminology must be one exact reviewed must-be-absent vocabulary-only image")
    ledger = proposal.get("ledgerInputs")
    require(isinstance(ledger, list) and ledger and all(reference["source"] == "at" for reference in ledger),
            "AT exact retained ledger input bindings required")
    for reference in ledger:
        bound_input(reference, spec["inputs"], input_data)
    at_policy_preserved(before, after, contract["roles"])
    return global_bundle_availability(proposal.get("globalBundles"), spec, input_data, deployment)


def retained_tree_entry(root, revision, name):
    rel(name)
    require(not re.search(r"[\*?\[\]{}~]", name), "retained source bindings require exact paths")
    entry = git(root, "ls-tree", "-z", revision, "--", name)
    if entry:
        require(entry.count(b"\0") == 1, "ambiguous retained source tree entry")
        _, actual = entry.rstrip(b"\0").split(b"\t")
        require(actual.decode() == name, "retained source path mismatch")
    return entry


def capture_at_retained(spec, sources):
    proposal = spec["requirements"]["projects"]["at"]["retainAndCompose"]
    names = set(AT_RETAINED_ROOTS) | {reference["path"] for reference in proposal["ledgerInputs"]}
    names.update(row["path"] for row in spec["inputs"] if row["source"] == "at"
                 and row["path"] not in RETIRE["at"] | {".opencode/opencode.jsonc"})
    source = sources["at"]
    result = []
    for name in sorted(names):
        entry = retained_tree_entry(source["root"], source["commit"], name)
        require(entry or name not in {".opencode/agents", ".opencode/skills"}
                and name not in {reference["path"] for reference in proposal["ledgerInputs"]},
                "AT retained consumers or ledger binding missing")
        result.append({"path": name, "entry": base64.b64encode(entry).decode()})
    return result


def verify_at_retained(manifest, revision):
    contract = manifest.get("requirements", {}).get("projects", {}).get("at", {})
    if not contract.get("retainAndCompose"):
        return
    bindings = manifest.get("atRetainedTrees", [])
    expected = set(AT_RETAINED_ROOTS) | {ref["path"] for ref in contract["retainAndCompose"]["ledgerInputs"]}
    expected.update(row["path"] for row in manifest["inputs"] if row["source"] == "at"
                    and row["path"] not in RETIRE["at"] | {".opencode/opencode.jsonc"})
    require({row["path"] for row in bindings} == expected and len(bindings) == len(expected),
            "AT complete retained tree/ledger bindings required")
    for row in bindings:
        require(retained_tree_entry(manifest["sources"]["at"]["root"], revision, row["path"])
                == base64.b64decode(row["entry"], validate=True),
                "AT retained generated/canonical/Claude/ledger source drifted")


def client_contract(data):
    require(data.get("schemaVersion") == 1 and data.get("target") == "~/.config/opencode/cli.json"
            and data.get("operation") == "merge-private-preferences" and data.get("preserveUnrelated") is True
            and data.get("appendPluginDirectives") == ["-opencode.notifications"]
            and data.get("serverInheritedClientExports") is True,
            "unsupported private client merge contract")
    require(set(data.get("removeServerOwnedPackages", [])) == {
        "@tarquinen/opencode-dcp", "@slkiser/opencode-quota", "@mohak34/opencode-notifier"},
        "client ownership package set changed")
    require(data.get("theme") == {"mode": "system"}, "system theme-mode intent required")
    return data


def ansible_wrapper(name):
    prefix = ".opencode/compat/ansible-workflow-v2/"
    require(name.startswith(prefix), "Ansible wrapper outside immutable delivery")
    suffix = name[len(prefix):]
    for package, entry in (("reminder-package", "reminder"), ("manager-package", "state-manager")):
        if suffix == package + "/package.json":
            return encoded({"name": "ansible-workflow-" + entry + "-v2", "version": "0.0.0",
                            "type": "module", "main": "./index.mjs"})
        if suffix == package + "/index.mjs":
            return ('export { default } from "../src/' + entry + '.mjs"\n').encode()
    raise Stop("only the four approved Ansible packaging files are supported")


def counted_projection(data, projection, canonical, *, selection=None):
    require(projection.get("schemaVersion") == 1, "unsupported projection schema")
    if selection is None:
        require("agents" not in projection and projection.get("sourceDigest") == sha(canonical),
                "projection canonical source proof mismatch")
        replacements = projection.get("replacements")
    else:
        require(selection == "agents.plan" and data == canonical and "sourceDigest" not in projection
                and "replacements" not in projection and isinstance(projection.get("agents"), dict),
                "ambiguous or unsupported aggregate projection selection")
        replacements = projection["agents"].get("plan")
    require(isinstance(replacements, list) and replacements, "selected counted projection is missing")
    text = data.decode()
    for item in replacements:
        anchor, count = item["anchor"], item["count"]
        require(anchor and type(count) is int and count > 0 and text.count(anchor) == count,
                "projection counted anchor mismatch")
        text = text.replace(anchor, item["replacement"])
    return text.encode()


def projected_agent(data, transform, source_id, name, input_data):
    require(name.startswith(".opencode/agents/") and (
        source_id == "at" and name.rsplit("/", 1)[1] in {"build.md", "workflow-planner.md", "workflow-steward.md"}
        or source_id == "hl" and name == ".opencode/agents/plan.md"), "projection outside approved agent body set")
    selection = transform.get("selection")
    if selection is not None:
        require(source_id == "hl" and name == ".opencode/agents/plan.md" and selection == "agents.plan"
                and transform["projection"] == {"source": "hl", "path": "migration/opencode-v2-agents/inputs/projections.json"}
                and transform["canonical"] == {"source": "hl", "path": name},
                "aggregate projection requires the exact HL planner input bindings")
    payload = counted_projection(data, decode(input_data(transform["projection"])),
                                 input_data(transform["canonical"]), selection=selection)
    if transform.get("frontmatter"):
        header, body = payload.split(b"\n---\n", 1)
        for replacement in transform["frontmatter"]:
            anchor, count = replacement["anchor"].encode(), replacement["count"]
            require(anchor and type(count) is int and count > 0 and header.count(anchor) == count,
                    "frontmatter counted anchor mismatch")
            header = header.replace(anchor, replacement["replacement"].encode())
        require(b"\n---\n" not in header, "frontmatter boundary injection refused")
        payload = header + b"\n---\n" + body
    require(canonical_frontmatter(data) == canonical_frontmatter(payload),
            "canonical frontmatter/permissions changed by body projection")
    return payload


def canonical_frontmatter(data):
    require(data.startswith(b"---\n") and b"\n---\n" in data[4:], "basic frontmatter required")
    header = data[4:].split(b"\n---\n", 1)[0].decode()
    return [line for line in header.splitlines()
            if not re.match(r"^(model|variant|reasoningEffort|temperature):", line)
            and not re.match(r"^  (execute|opencode_api): (deny|ask|allow)\s*$", line)]


def recursive_overlay(base, overlay):
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        result[key] = (recursive_overlay(result[key], value) if isinstance(result.get(key), dict)
                       and isinstance(value, dict) else copy.deepcopy(value))
    return result


def native_model(model):
    require(isinstance(model, dict), "native catalog model must be a record")
    result = copy.deepcopy(model)
    require(isinstance(result.get("variants", []), list), "native variants must be an array")
    for record in [result, *result.get("variants", [])]:
        require(isinstance(record, dict), "native variant must be a record")
        for field in ("settings", "body", "headers"):
            require(isinstance(record.get(field, {}), dict), "native settings/body/headers must be records")
            record.setdefault(field, {})
    variants = result.setdefault("variants", [])
    require(isinstance(variants, list), "native variants must be an array")
    ids = [v.get("id") for v in variants]
    require(all(isinstance(value, str) and value for value in ids) and len(set(ids)) == len(ids),
            "absent/ambiguous native variant identity")
    return result


def native_model_overlay(model, overlay):
    result = native_model(model)
    for field in ("settings", "body", "headers"):
        if field in overlay:
            require(isinstance(overlay[field], dict), "native overlay component must be a record")
            result[field] = recursive_overlay(result[field], overlay[field])
    require(isinstance(overlay.get("variants", []), list), "native config variants must be an array")
    ids = set()
    for row in overlay.get("variants", []):
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] not in ids,
                "ambiguous native config variant")
        ids.add(row["id"])
        target = next((v for v in result["variants"] if v["id"] == row["id"]), None)
        if target is None:
            target = {"id": row["id"], "settings": {}, "body": {}, "headers": {}}
            result["variants"].append(target)
        for field in ("settings", "body", "headers"):
            if field in row:
                require(isinstance(row[field], dict), "native variant overlay must be a record")
                target[field] = recursive_overlay(target[field], row[field])
    return result


def effective_model(model, variant):
    model = native_model(model)
    result = {field: model[field] for field in ("settings", "body", "headers")}
    if variant is not None:
        matches = [v for v in model["variants"] if v["id"] == variant]
        require(len(matches) == 1, "required pre-overlay catalog variant absent/ambiguous: " + variant)
        result = {field: recursive_overlay(result[field], matches[0][field]) for field in result}
    return result


def includes(actual, expected):
    return isinstance(actual, dict) and all(
        key in actual and (includes(actual[key], value) if isinstance(value, dict) else native_equal(actual[key], value))
        for key, value in expected.items())


def native_equal(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(native_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(native_equal(a, b) for a, b in zip(left, right))
    return left == right


def sampling_rows(requirements, *, require_reasoning=False):
    seen = set()
    for row in requirements:
        key = (row["providerID"], row["model"], row["variant"])
        require(key not in seen, "duplicate/conflicting same-tuple sampling requirement")
        require(type(row["temperature"]) in {int, float}, "numeric project temperature required")
        if row["variant"] is not None and (require_reasoning or "reasoning" in row):
            reasoning = row.get("reasoning", {})
            require(isinstance(reasoning, dict) and reasoning and set(reasoning) <= {"settings", "body"}
                    and all(isinstance(value, dict) and value and "temperature" not in value
                            for value in reasoning.values()), "explicit nested intended reasoning required")
        seen.add(key)
    return requirements


def sampling_overlay(config, requirements, base_catalog=None, *, require_reasoning=True):
    result = copy.deepcopy(config)
    for row in sampling_rows(requirements, require_reasoning=base_catalog is not None and require_reasoning):
        provider, model, variant = (row[k] for k in ("providerID", "model", "variant"))
        if base_catalog is not None:
            actual = base_catalog.get("providers", {}).get(provider, {}).get("models", {}).get(model)
            require(actual is not None, "required pre-overlay catalog model absent")
            effective = effective_model(actual, variant)
            require(includes(effective, row.get("reasoning", {})), "intended nested catalog reasoning mismatch")
            for field in ("settings", "body"):
                require("temperature" not in effective[field] or type(effective[field]["temperature"]) in {int, float}
                        and effective[field]["temperature"] == row["temperature"],
                        "conflicting pre-overlay effective temperature")
        entry = result.setdefault("providers", {}).setdefault(provider, {}).setdefault("models", {}).setdefault(model, {})
        if variant is not None:
            variants = entry.setdefault("variants", [])
            require(isinstance(variants, list), "native config variants must be an array")
            matches = [v for v in variants if v["id"] == variant]
            require(len(matches) <= 1, "ambiguous native config variant")
            if not matches:
                variants.append({"id": variant})
            entry = next(v for v in variants if v["id"] == variant)
        body = entry.setdefault("body", {})
        require(isinstance(body, dict) and ("temperature" not in body or body["temperature"] == row["temperature"]),
                "conflicting project sampling overlay")
        body["temperature"] = row["temperature"]
    return result


def base_without_sampling(config, requirements):
    for row in sampling_rows(requirements):
        entry = config.get("providers", {}).get(row["providerID"], {}).get("models", {}).get(row["model"], {})
        require(all("temperature" not in entry.get(field, {}) for field in ("settings", "body")),
                "base phase contains effective project-model sampling overlay")
        if row["variant"] is not None:
            variants = entry.get("variants", [])
            require(isinstance(variants, list), "native base variants must be an array")
            matches = [v for v in variants if v["id"] == row["variant"]]
            require(len(matches) <= 1 and all("temperature" not in v.get(field, {})
                    for v in matches for field in ("settings", "body")),
                    "base phase contains effective project-variant sampling overlay")
            require(all(any(v.get(field) for field in ("settings", "body", "headers")) for v in matches),
                    "base phase variant stub could create a catalog ID before observation")


def sampling_config(manifest, project, stage):
    rows = [r for r in manifest["operations"] if r["source"] == project and r["path"] == ".opencode/opencode.jsonc"]
    require(len(rows) == 1, "exact project configuration images required")
    row = rows[0]
    if stage == "base":
        require("base" in row, "exact pre-sampling base image required")
    return jsonc(base64.b64decode(row[("base" if stage == "base" else "post") + "Bytes"]))


def sampling_pair(manifest, project):
    requirements = manifest["requirements"]["projects"][project].get("sampling", [])
    if requirements:
        base_without_sampling(sampling_config(manifest, project, "base"), requirements)
        require(sampling_overlay(sampling_config(manifest, project, "base"), requirements)
                == sampling_config(manifest, project, "final"), "base/final difference is not exactly approved sampling")


def verify_roles(before, after, project, roles):
    require(project in CLAUDE_UNSET and roles, "explicit source-role table required")
    for name, row in roles.items():
        old, new = before[name], after[name]
        expected = copy.deepcopy(old)
        model = expected.get("model")
        if isinstance(model, str) and model.startswith("anthropic/"):
            expected["model"] = "claude-agent/" + model.split("/", 1)[1]
        if "reasoningEffort" in expected:
            require("variant" not in expected or expected["variant"] == expected["reasoningEffort"],
                    "conflicting declared effort")
            expected["variant"] = expected.pop("reasoningEffort")
        if name in CLAUDE_UNSET[project] and str(expected.get("model", "")).startswith("claude-agent/"):
            expected.pop("temperature", None)
        if row.get("samplingScope") in {"model", "variant"}:
            full_model = str(expected.get("model", ""))
            allowed = [(provider + "/" + model, variant, temperature)
                       for provider, model, variant, temperature in SAMPLING[project]]
            desired_variant = expected.get("variant") if row["samplingScope"] == "variant" else None
            require((full_model, desired_variant, expected.get("temperature")) in allowed,
                    "unapproved sampling relocation: " + name)
            expected.pop("temperature", None)
        require(new.get("model") == expected.get("model")
                and new.get("variant") == expected.get("variant")
                and new.get("temperature") == expected.get("temperature")
                and "reasoningEffort" not in new, f"source-role model/sampling changed: {name}")
        if row.get("restricted"):
            require(new.get("execute") == "deny" and new.get("opencode_api") == "deny",
                    f"whole-action restricted lane not denied: {name}")


def merge_role_fields(result, fields):
    if "reasoningEffort" in fields:
        require("variant" not in fields or fields["variant"] == fields["reasoningEffort"],
                "conflicting declared effort")
        result.pop("variant", None)
    elif "variant" in fields:
        result.pop("reasoningEffort", None)
    result.update(fields)


def role_fields(config, markdown, name):
    result = {}
    for section in ("agent", "agents"):
        row = config.get(section, {}).get(name, {})
        fields = {}
        for field in ("model", "variant", "reasoningEffort", "temperature"):
            if field in row:
                fields[field] = row[field]
        if isinstance(fields.get("model"), dict):
            model = fields["model"]
            fields["model"] = model["providerID"] + "/" + model["model"]
            if "variant" in model:
                fields["variant"] = model["variant"]
        merge_role_fields(result, fields)
        for action in ("execute", "opencode_api"):
            if action in row.get("permission", {}):
                result[action] = row["permission"][action]
            for permission in row.get("permissions", []):
                if permission.get("action") == action and permission.get("resource") == "*":
                    result[action] = permission["effect"]
    if markdown:
        text = markdown.decode()
        require(text.startswith("---\n") and "\n---\n" in text[4:], "basic agent frontmatter required")
        frontmatter = text[4:].split("\n---\n", 1)[0]
        fields = {}
        for field in ("model", "variant", "reasoningEffort", "temperature"):
            matches = re.findall(r"^" + field + r":\s*([^\n]+)$", frontmatter, re.M)
            require(len(matches) <= 1, "duplicate frontmatter model field")
            if matches:
                value = matches[0].strip().strip('\"\'')
                fields[field] = float(value) if field == "temperature" else value
        merge_role_fields(result, fields)
        for action in ("execute", "opencode_api"):
            matches = re.findall(r"^  " + action + r":\s*(allow|ask|deny)\s*$", frontmatter, re.M)
            require(len(matches) <= 1, "duplicate frontmatter action field")
            if matches:
                result[action] = matches[0]
    return result


HOST_ROLE_OVERLAY = {"source": "df", "path": "configs/opencode-v2/macos-deployment/host-effective-agents.jsonc.source"}


def context_role_fields(project, contract, name, input_data, *, after=False):
    files = contract.get("contextRoleFiles", {})
    require(isinstance(files, dict) and (not files or project == "df")
            and files.keys() <= {"beads-issue-author", "plan-reviewer"}
            and files.keys() <= contract.get("roles", {}).keys(), "unsupported global Markdown role context")
    for role, reference in files.items():
        require(reference == {"source": "df", "path": "private_dot_config/opencode/agents/" + role + ".md"},
                "global Markdown role requires its exact committed source binding")
    references = contract.get("contextAfter" if after else "contextBefore", [])
    require(isinstance(references, list) and all(isinstance(reference, dict)
            and set(reference) == {"source", "path"} for reference in references),
            "role context requires explicit committed source/path references")
    require(all(reference == HOST_ROLE_OVERLAY for reference in references
                if reference["path"] == HOST_ROLE_OVERLAY["path"]), "host overlay source binding mismatch")
    overlays = [index for index, reference in enumerate(references) if reference == HOST_ROLE_OVERLAY]
    require(not overlays or after and len(overlays) == 1 and overlays[0] == len(references) - 1,
            "host-effective overlay must follow global Markdown in the after context")
    split = overlays[0] if overlays else len(references)
    result = {}
    for reference in references[:split]:
        require(reference["path"] != "private_dot_config/opencode/opencode.jsonc" and not reference["path"].endswith(".tmpl"),
                "role context must use captured JSON, not the selection/include wrapper")
        document = input_data(reference)
        require(not document.lstrip().startswith(b"{{"), "include wrapper is not JSON role context")
        merge_role_fields(result, role_fields(jsonc(document), b"", name))
    if name in files:
        merge_role_fields(result, role_fields({}, input_data(files[name]), name))
    for reference in references[split:]:
        merge_role_fields(result, role_fields(jsonc(input_data(reference)), b"", name))
    return result


def bound_input(reference, inputs, input_data):
    rows = [row for row in inputs if row["source"] == reference["source"] and row["path"] == reference["path"]]
    require(len(rows) == 1, "exact committed input identity required")
    data = input_data(reference)
    image = rows[0]["image"]
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    require(image.get("type") == "file" and image.get("gitMode") == "100644" and image.get("mode") == 0o644
            and image.get("sha256") == sha(data) and image.get("blob") == blob,
            "committed input blob/raw hash mismatch")
    return data, image


def model_inheritance(project, name, row, old, new, contract, input_data, inputs):
    disposition = row.get("modelInheritance")
    if disposition is None:
        return False
    require(project == "hl" and name == "infra-reviewer-deep" and row.get("path") == ".opencode/agents/infra-reviewer-deep.md"
            and isinstance(disposition, dict) and set(disposition) == {
                "roleModelDeclared", "globalDefaultSource", "globalDefaultModel", "preserveUnset"}
            and disposition["roleModelDeclared"] is False and disposition["preserveUnset"] is True,
            "unsupported or ambiguous inherited-model disposition")
    reference = disposition["globalDefaultSource"]
    require(reference == V1_CONTEXT
            and reference in contract.get("contextBefore", []) and isinstance(disposition["globalDefaultModel"], str),
            "inherited-model default source binding mismatch")
    data, _ = bound_input(reference, inputs, input_data)
    require(not data.lstrip().startswith(b"{{"), "include wrapper is not captured v1 JSON")
    captured = jsonc(data)
    require(isinstance(captured, dict) and captured.get("model") == disposition["globalDefaultModel"],
            "inherited-model default source binding mismatch")
    require("model" not in old and "model" not in new and old.get("reasoningEffort", old.get("variant")) == "xhigh"
            and new.get("variant") == "xhigh" and "reasoningEffort" not in new,
            "inherited role must preserve absent model and explicit xhigh effort")
    return True


def discovery_names(root, directory):
    base = safe_path(root, directory)
    require(not base.is_symlink(), "discovery root symlink refused")
    result = []
    if base.exists():
        require(base.is_dir(), "discovery directory type changed")
        for parent, directories, files in os.walk(base, followlinks=False):
            for name in directories[:]:
                target = Path(parent) / name
                if target.is_symlink():
                    result.append(target.relative_to(root).as_posix())
                    directories.remove(name)
            result.extend((Path(parent) / name).relative_to(root).as_posix() for name in files)
    return sorted(result)


def plugin_contract(config, project):
    registrations = []
    for entry in config.get("plugins", []):
        registrations.append({"package": entry} if isinstance(entry, str) else entry)
    for entry in config.get("plugin", []):
        registrations.append({"package": entry} if isinstance(entry, str) else
                             {"package": entry[0], "options": entry[1]})
    for entry in registrations:
        package = entry["package"]
        require(not any(package.endswith("/" + name) for name in REVIEW_LEGACY | {
            "workflow-planning-guard.js", "editor-markdownlint-suppress.js", "event-tap.js",
            "ansible-workflow-reminder.js", "ansible-workflow-state-manager.js",
            "claude-bridge-opencode-path-guard.js"}), "legacy plugin still registered")
    native = [r for r in registrations if r["package"].rstrip("/").endswith("/review-loop-v2")]
    require(len(native) == 1, "native review-loop must register exactly once")
    require(native[0].get("options") == {
        "enabled": True, "policyPath": ".opencode/opencode-tooling.config.jsonc",
        "capabilities": {"shellObservation": project == "df", "bareMarkerCompatibility": True}},
        "native review-loop options differ from approved contract")
    if project == "hl":
        for package in ("reminder-package", "manager-package"):
            rows = [r for r in registrations if r["package"].rstrip("/").endswith("/ansible-workflow-v2/" + package)]
            require(len(rows) == 1 and rows[0].get("options") == {"enabled": True},
                    "both enabled native Ansible packages required")


def project_contracts(spec, sources, operations, input_data, *, deployment=None):
    contracts = spec.get("requirements", {}).get("projects", {})
    blockers = []
    for project in PINS:
        config_name = ".opencode/opencode.jsonc"
        if project not in contracts:
            blockers.append(project + ":" + config_name + ": source-qualified role/discovery contract missing")
            continue
        contract = contracts[project]
        config_rows = [r for r in operations if r["source"] == project and r["path"] == config_name]
        require(len(config_rows) == 1 and config_rows[0]["operation"] == "replace",
                project + ":" + config_name + ": exact config replacement required")
        before = jsonc(base64.b64decode(config_rows[0]["preBytes"]))
        after = jsonc(base64.b64decode(config_rows[0]["postBytes"]))
        plugin_contract(after, project)
        retired = {r["path"] for r in operations if r["source"] == project and r["operation"] == "remove"}
        require(retired >= RETIRE[project], project + ": complete approved retirements required")
        if project == "at":
            require(not {"plugins/" + name for name in REVIEW_LEGACY} & retired,
                    "AT root legacy review-loop sources must remain inactive and unchanged")
            require(deployment is not None, "AT global managed bundle deployment contract required")
            at_composition_contract(spec, contract, before, after, operations, input_data, deployment)
        expected_depth = 2 if project == "hl" else 1
        require(after.get("experimental", {}).get("subagent_depth") == expected_depth,
                project + ": explicit native project depth required")
        for field in (("mcp", "tools", "default_agent") if project == "at" else
                      ("instructions", "mcp", "tools", "default_agent", "skills")):
            require(before.get(field) == after.get(field), project + ": project contracts changed: " + field)
        role_rows = contract.get("roles", {})
        require(role_rows, project + ": full role contract required")
        old_roles, new_roles = {}, {}
        for name, row in role_rows.items():
            old_markdown = new_markdown = b""
            if row.get("path"):
                path = row["path"]
                old_markdown = input_data({"source": project, "path": path})
                changed = [r for r in operations if r["source"] == project and r["path"] == path]
                new_markdown = base64.b64decode(changed[0]["postBytes"]) if changed else old_markdown
                if source_file(sources[project], path)[0]["type"] == "symlink":
                    require(path.endswith("/plan-GPT-xhigh.md") and old_markdown == b"plan.md",
                            "only the preserved planner symlink is supported")
                    old_markdown = input_data({"source": project, "path": ".opencode/agents/plan.md"})
                    changed = [r for r in operations if r["source"] == project and r["path"] == ".opencode/agents/plan.md"]
                    new_markdown = base64.b64decode(changed[0]["postBytes"]) if changed else old_markdown
            old_roles[name] = context_role_fields(project, contract, name, input_data)
            new_roles[name] = context_role_fields(project, contract, name, input_data, after=True)
            merge_role_fields(old_roles[name], role_fields(before, old_markdown, name))
            merge_role_fields(new_roles[name], role_fields(after, new_markdown, name))
            if project == "at" and "reasoningEffort" in new_roles[name]:
                require("variant" not in new_roles[name] or new_roles[name]["variant"] == new_roles[name]["reasoningEffort"],
                        "conflicting retained legacy effort")
                new_roles[name]["variant"] = new_roles[name].pop("reasoningEffort")
            inherited = model_inheritance(project, name, row, old_roles[name], new_roles[name], contract, input_data, spec.get("inputs", []))
            if not old_roles[name].get("model") and not inherited and not before.get("agent", {}).get(name, {}).get("disable"):
                blockers.append(project + ":" + row.get("path", config_name) +
                                ": source-qualified inherited model missing for " + name)
            require(not re.search(r"(?:plan|review|validat|beads|steward)", name, re.I)
                    or row.get("restricted") is True,
                    project + ": restricted lane disposition required: " + name)
            if name == "plan-GPT-xhigh" and project == "hl":
                require(before.get("agent", {}).get(name, {}).get("variant") == "xhigh"
                        and after.get("agent", {}).get(name, {}).get("variant") == "xhigh",
                        "explicit planner symlink xhigh override required")
                old_roles[name]["variant"] = new_roles[name]["variant"] = "xhigh"
                old_roles[name].pop("reasoningEffort", None)
        require(set(before.get("agent", {})) | set(before.get("agents", {})) <= role_rows.keys(),
                project + ": source role table omits configured agents")
        inherited_routes = contract.get("samplingInheritedRoutes", [])
        require(isinstance(inherited_routes, list) and len(set(inherited_routes)) == len(inherited_routes)
                and set(inherited_routes) == {name for name, row in role_rows.items() if row.get("modelInheritance")},
                project + ": inherited sampling roles must retain explicit inheritance dispositions")
        if project == "hl":
            require(len([r for r in role_rows.values() if r.get("path")]) == 19,
                    "homelab nineteen Markdown agents required")
        verify_roles(old_roles, new_roles, project, role_rows)
        for name, old in old_roles.items():
            if old.get("temperature") is not None and str(old.get("model", "")).startswith("opencode-go/"):
                require(role_rows[name].get("samplingScope") in {"model", "variant"},
                        project + ": non-Claude temperature must move to native project scope")
        sampling = contract.get("sampling", [])
        require(sorted((r["providerID"], r["model"], r["variant"] or "", r["temperature"]) for r in sampling)
                == sorted((provider, model, variant or "", temperature)
                          for provider, model, variant, temperature in SAMPLING[project]),
                project + ": exact approved project sampling tuple set required")
        require(sampling_overlay(after, sampling) == after, project + ": required sampling overlay absent")
        tuples = {(r["providerID"], r["model"]) for r in sampling}
        routes = {}
        for name, fields in new_roles.items():
            model = fields.get("model", "")
            if "/" in model and tuple(model.split("/", 1)) in tuples:
                provider, model_id = model.split("/", 1)
                routes[name] = {"providerID": provider, "model": model_id, "variant": fields.get("variant")}
        require(contract.get("samplingRoutes", {}) == routes,
                project + ": source-qualified complete same-model sampling routes required")
        for reference in contract.get("supportInputs", []):
            input_data(reference)
        require(contract.get("discovery") and contract.get("supportInputs"),
                project + ": exact discovery/support closure required")
        require({d["directory"] for d in contract["discovery"]} == {
            ".opencode/agents", ".opencode/plugins", ".opencode/skills"},
            project + ": all project discovery roots required")
        for declaration in contract["discovery"]:
            prefix = declaration["directory"] + "/"
            baseline = git(sources[project]["root"], "ls-tree", "-r", "--name-only",
                           sources[project]["commit"], "--", prefix).decode().splitlines()
            expected = set(baseline)
            for row in operations:
                if row["source"] == project and row["path"].startswith(prefix):
                    if row["post"]["type"] == "absent":
                        expected.discard(row["path"])
                    elif row["post"]["type"] != "directory":
                        expected.add(row["path"])
            require(sorted(expected) == sorted(declaration["paths"]),
                    project + ": exact post-discovery set mismatch: " + declaration["directory"])
    return blockers


def merge_client(existing, server_packages, *, migrated_preferences=None, specification=None):
    require(existing is not None or migrated_preferences is not None,
            "absent cli.json requires reconciled tui/saved preferences")
    result = copy.deepcopy(existing if existing is not None else migrated_preferences)
    require(isinstance(result, dict), "client preferences must be an object")
    plugins = result.setdefault("plugins", [])
    require(isinstance(plugins, list), "client plugins must be an ordered list")
    output = []
    for entry in plugins:
        package = entry if isinstance(entry, str) else entry.get("package") if isinstance(entry, dict) else None
        require(isinstance(package, str), "unsupported client package entry")
        require(package not in {"*", "-*"}, "wildcard client directives require reconciliation")
        if package == "-opencode.notifications":
            continue
        if any(package == owned or package.startswith(owned + "@") for owned in server_packages):
            require(isinstance(entry, str) or set(entry) <= {"package", "options"}
                    and entry.get("options") in (None, {}),
                    "server-owned client options require reconciliation")
            continue
        output.append(entry)
    result["plugins"] = output + ["-opencode.notifications"]
    if specification is not None:
        client_contract(specification)
        theme = result.setdefault("theme", {})
        require(isinstance(theme, dict) and theme.get("mode", "system") == "system",
                "client theme-mode conflict requires reconciliation")
        theme["mode"] = "system"
    return result


def resolve_sources(rows):
    sources = {}
    for row in rows:
        require(row["id"] not in sources, "duplicate source ID")
        root = absolute_root(row["root"])
        commit = commit_id(root, row["commit"])
        require(row["id"] in {*PINS, *EVIDENCE_PINS}, "unlisted source role")
        head = git(root, "rev-parse", "HEAD").strip().decode()
        if row["id"] in EVIDENCE_PINS:
            require(commit == EVIDENCE_PINS[row["id"]], "immutable owner evidence pin changed")
        require(head == row.get("observedHead", head if row["id"] in EVIDENCE_PINS else commit),
                "source HEAD changed; relevant-input review required")
        sources[row["id"]] = {"root": str(root), "commit": commit, "observedHead": head}
    require(set(PINS) <= sources.keys(), "all three selected project sources required")
    return sources


def clean_owned(source, names):
    for name in names:
        image, _ = source_file(source, name)
        if image["type"] == "absent":
            require(not os.path.lexists(safe_path(Path(source["root"]), name)),
                    "create target must be absent")
        else:
            require(not git(source["root"], "diff", "--no-ext-diff", "--no-textconv",
                            "--raw", source["commit"], "--", rel(name)),
                    "dirty owned preimage; unrelated product dirt is allowed")


def prepare(spec, output):
    require(spec.get("schemaVersion") == 1 and spec.get("format") == "opencode-macos-cutover-spec",
            "unsupported private recipe")
    require(not spec.get("bundles"), "obsolete project-bundle mechanism is not supported by the shared-source plan")
    root = private_root(output)
    require(not (root / "manifest.json").exists(), "handoff already exists")
    sources = resolve_sources(spec["sources"])
    inputs = {}
    for row in spec["inputs"]:
        key = (row["source"], rel(row["path"]))
        require(key not in inputs, "duplicate input")
        image, data = source_file(sources[key[0]], key[1])
        require(image == row["image"] and image["type"] != "absent", "committed input changed")
        inputs[key] = (image, data)
    def input_data(reference):
        key = (reference["source"], reference["path"])
        require(key in inputs, "unlisted committed input")
        return inputs[key][1]
    deployment = metadata(decode(input_data({"source": "df", "path": METADATA})))
    retirement_bytes, retirement_image = bound_input({"source": "df", "path": RETIREMENTS}, spec["inputs"], input_data)
    retirements = retirement_contract(decode(retirement_bytes))
    for target in deployment["targets"]:
        input_data({"source": "df", "path": target["source"]})
    client_merge = client_contract(decode(input_data({"source": "df", "path": CLIENT})))
    require(spec.get("freeze") == FREEZE, "release advanced; bounded delta/reapproval required")
    operations = []
    seen = set()
    for row in spec["operations"]:
        at_operation_scope([row])
        source_id, name = row["source"], rel(row["path"])
        require(source_id in PINS and (source_id, name) not in seen, "invalid/duplicate owned path")
        seen.add((source_id, name))
        packaging = ".opencode/compat/ansible-workflow-v2/"
        require(name == ".opencode/opencode.jsonc" or source_id == "at" and name == AT_TERMINOLOGY
                or name.startswith(".opencode/agents/")
                or name in RETIRE[source_id]
                or source_id == "hl" and name.startswith(packaging)
                and name[len(packaging):].split("/")[0] in {"reminder-package", "manager-package"},
                "owned path outside bounded approved replacement set: " + source_id + ":" + name)
        pre, data = source_file(sources[source_id], name)
        require(pre == row["pre"], "exact committed preimage mismatch")
        operation = row["operation"]
        require(operation in {"create", "replace", "remove"}, "unsupported operation")
        require((pre["type"] == "absent") == (operation == "create"), "operation/absence mismatch")
        transform = row.get("transform", {})
        if operation == "remove":
            require(name in RETIRE[source_id], "removal outside exact shared-source retirements")
            post, payload = {"type": "absent"}, b""
        else:
            kind = transform.get("kind")
            if kind == "copy":
                if name.startswith(".opencode/agents/"):
                    require(source_id == "at" and name.rsplit("/", 1)[1]
                            in {"agent-engineer.md", "special-builder.md"}
                            and transform["input"]["source"] == "ownerNative",
                            "agent bodies require approved unchanged owner bases or counted projection")
                payload = input_data(transform["input"])
            elif kind == "projection":
                payload = projected_agent(data, transform, source_id, name, input_data)
            elif kind == "anchors":
                payload = data
                for replacement in transform["replacements"]:
                    anchor = replacement["anchor"].encode()
                    count = replacement["count"]
                    require(anchor and type(count) is int and count > 0
                            and payload.count(anchor) == count, "counted exact anchor mismatch")
                    payload = payload.replace(anchor, replacement["replacement"].encode())
                if name.startswith(".opencode/agents/"):
                    require(data.startswith(b"---\n") and payload.startswith(b"---\n")
                            and data.split(b"\n---\n", 1)[1] == payload.split(b"\n---\n", 1)[1],
                            "agent body requires committed source-qualified projection: " + name)
                    require(canonical_frontmatter(data) == canonical_frontmatter(payload),
                            "canonical permissions/frontmatter must remain unchanged: " + name)
            elif kind == "ansible-wrapper":
                require(source_id == "hl" and operation == "create", "Ansible packaging is create-only")
                payload = ansible_wrapper(name)
            elif kind == "native-terminology":
                require(source_id == "at" and name == AT_TERMINOLOGY and operation == "create",
                        "native terminology is restricted to the one AT must-be-absent instruction")
                payload = terminology_instruction()
            elif kind == "directory":
                require(source_id == "hl" and operation == "create" and name in {
                    ".opencode/compat/ansible-workflow-v2/reminder-package",
                    ".opencode/compat/ansible-workflow-v2/manager-package"},
                    "only the two Ansible wrapper directories may be created")
                payload = b""
            else:
                raise Stop(f"source-qualified replacement unavailable: {source_id}:{name}")
            post = row["post"]
            require(post["type"] == "directory" and kind == "directory" and post["mode"] == 0o755
                    or post["type"] in {"file", "symlink"} and post["sha256"] == sha(payload),
                    "exact postimage mismatch")
            require(post["mode"] in ({0o777} if post["type"] == "symlink" else {0o600, 0o644, 0o755}),
                    "unsupported postimage mode")
            if post["type"] == "symlink":
                require(pre["type"] == "symlink" and payload == data
                        and post["link"] == payload.decode(), "symlinks must remain unchanged")
        require(identity(row["post"]) == post, "declared postimage mismatch")
        operations.append({"source": source_id, "path": name, "operation": operation,
                           "pre": pre, "post": post,
                           "preBytes": base64.b64encode(data).decode(),
                           "postBytes": base64.b64encode(payload).decode()})
        if "base" in row:
            require(name == ".opencode/opencode.jsonc" and operation == "replace"
                    and row["base"]["type"] == "file" and row["base"]["mode"] == post["mode"],
                    "base/final split is restricted to project sampling configuration")
            base_payload = payload
            for replacement in row["baseReplacements"]:
                anchor, count = replacement["anchor"].encode(), replacement["count"]
                require(anchor and type(count) is int and count > 0 and base_payload.count(anchor) == count,
                        "counted base-image anchor mismatch")
                base_payload = base_payload.replace(anchor, replacement["replacement"].encode())
            require(sha(base_payload) == row["base"]["sha256"], "exact pre-sampling base image mismatch")
            operations[-1].update(base=row["base"], baseBytes=base64.b64encode(base_payload).decode())
    require(operations and set(PINS) == {r["source"] for r in operations},
            "complete selected project replacement sets required")
    blockers = project_contracts(spec, sources, operations, input_data, deployment=deployment)
    at_contract = spec.get("requirements", {}).get("projects", {}).get("at")
    bundle_images = (global_bundle_availability(at_contract["retainAndCompose"]["globalBundles"], spec, input_data, deployment)
                     if at_contract else {})
    retained = capture_at_retained(spec, sources) if at_contract else []
    for source_id, source in sources.items():
        if source_id in PINS:
            clean_owned(source, sorted({row["path"] for row in operations if row["source"] == source_id}
                                      | {row["path"] for row in spec["inputs"] if row["source"] == source_id}))
    manifest = {"schemaVersion": 1, "format": "opencode-macos-cutover-set", "issue": "dots-366p",
                "status": "inert-source-publication-plans", "sources": sources, "freeze": FREEZE,
                "deployment": deployment, "inputs": spec["inputs"], "operations": operations,
                "retirements": retirements, "retirementSource": {"source": "df", "path": RETIREMENTS,
                    "image": retirement_image, "bytes": base64.b64encode(retirement_bytes).decode()},
                "publicationBlockers": publication_blockers(operations),
                "atRetainedTrees": retained, "globalBundleImages": bundle_images,
                "publicationRequirements": {"at": ["normal AT local reviewed source publication after v1 exit"]},
                "clientMerge": client_merge,
                "validation": spec.get("validation"),
                "inputBytes": [{"source": source_id, "path": path, "image": image,
                                "bytes": base64.b64encode(data).decode()}
                               for (source_id, path), (image, data) in inputs.items()],
                "requirements": spec.get("requirements", {}), "blockers": blockers, "sealed": None}
    source_retirements(manifest)
    manifest["sourceReady"] = {project: not any(row["project"] == project for row in manifest["publicationBlockers"])
                               and not any(message.startswith(project + ":") for message in blockers) for project in PINS}
    for project in manifest["requirements"].get("projects", {}):
        sampling_pair(manifest, project)
    with locked(root):
        require(not (root / "manifest.json").exists(), "handoff already exists")
        manifest["comparisonKey"] = create_comparison_key(root)
        atomic_private(root, "manifest.json", encoded(manifest))
    return manifest


def load_manifest(root):
    manifest = decode(read_private(root, "manifest.json"))
    require(manifest.get("schemaVersion") == 1
            and manifest.get("format") == "opencode-macos-cutover-set", "unsupported handoff")
    require(not manifest.get("bundles"), "obsolete project-bundle mechanism is not supported by the shared-source plan")
    require(manifest.get("freeze") == FREEZE, "handoff release identity changed")
    require((FREEZE["version"], FREEZE["source"]) == (NATIVE_SAMPLING["version"], NATIVE_SAMPLING["source"]),
            "native sampling contract does not cover selected release")
    for row in manifest["operations"]:
        rel(row["path"])
        for side in ("pre", "post", *(("base",) if "base" in row else ())):
            data = base64.b64decode(row[side + "Bytes"], validate=True)
            require(row[side]["type"] in {"absent", "directory"} or sha(data) == row[side]["sha256"],
                    "private payload digest mismatch")
    at_operation_scope(manifest["operations"])
    for row in manifest.get("inputBytes", []):
        require(sha(base64.b64decode(row["bytes"], validate=True)) == row["image"]["sha256"],
                "retained committed input digest mismatch")
    source_retirements(manifest)
    retirement_inputs = [row for row in manifest["inputs"] if row["source"] == "df" and row["path"] == RETIREMENTS]
    require(len(retirement_inputs) == 1 and retirement_inputs[0]["image"] == manifest["retirementSource"]["image"],
            "retirement artifact is not in the qualified committed input closure")
    at_contract = manifest.get("requirements", {}).get("projects", {}).get("at", {})
    if at_contract.get("retainAndCompose"):
        values = {(row["source"], row["path"]): base64.b64decode(row["bytes"], validate=True) for row in manifest["inputBytes"]}
        def retained_data(reference):
            key = (reference["source"], reference["path"])
            require(key in values, "retained committed input bytes missing")
            return values[key]
        cfg = next(row for row in manifest["operations"] if row["source"] == "at" and row["path"] == ".opencode/opencode.jsonc")
        expected = at_composition_contract(manifest, at_contract, jsonc(base64.b64decode(cfg["preBytes"])),
            jsonc(base64.b64decode(cfg["postBytes"])), manifest["operations"], retained_data, manifest["deployment"])
        require(expected == manifest.get("globalBundleImages"), "complete global bundle availability binding changed")
    comparison_key(root, manifest)
    return manifest


def check(root):
    manifest = load_manifest(root)
    resolve_sources([dict(value, id=key) for key, value in manifest["sources"].items()])
    for row in manifest["inputs"]:
        image, _ = source_file(manifest["sources"][row["source"]], row["path"])
        require(image == row["image"], "required source input changed")
    for source_id, source in manifest["sources"].items():
        if source_id in PINS:
            clean_owned(source, sorted({r["path"] for r in manifest["operations"] if r["source"] == source_id}
                                      | {r["path"] for r in manifest["inputs"] if r["source"] == source_id}))
    verify_at_retained(manifest, manifest["sources"]["at"]["commit"])
    return manifest


def seal(root, landing_root, reviewed, landed, destination, *, isolated_test_root=None):
    manifest = check(root)
    comparison_key(root, manifest)
    key_bytes = read_private(root, COMPARISON_KEY_FILE)
    require(not manifest.get("blockers", ["unqualified handoff"]), "source closure blocked: " +
            "; ".join(manifest.get("blockers", [])))
    validation_contract(manifest.get("validation"))
    for project in manifest["requirements"].get("projects", {}):
        sampling_pair(manifest, project)
    landing = absolute_root(landing_root)
    commit_id(landing, reviewed)
    commit_id(landing, landed)
    require(git(landing, "rev-parse", "HEAD").strip().decode() == landed
            and git(landing, "rev-parse", "refs/heads/main").strip().decode() == landed,
            "actual main landing identity required")
    git(landing, "merge-base", "--is-ancestor", reviewed, landed)
    actual_helper = Path(__file__).read_bytes()
    for revision in (reviewed, landed):
        source = {"root": str(landing), "commit": revision}
        require(source_file(source, HELPER)[1] == actual_helper,
                "running helper is not the actual reviewed and landed helper")
        for row in manifest["inputs"]:
            if row["source"] == "df":
                require(source_file(source, row["path"])[0] == row["image"],
                        "required input absent/changed at reviewed landing")
    dest = private_root(destination)
    require(dest != root and not (dest / "manifest.json").exists(), "durable handoff already exists")
    require(dest == Path.home() / DURABLE, "durable root must be the selected host operator path")
    if isolated_test_root is None:
        require(not any(part.lower() in {"tmp", "temp", "worktrees", ".aoe"} for part in dest.parts),
                "durable handoff may not depend on temporary/worktree paths")
    else:
        isolated = private_root(isolated_test_root)
        require(all(p.is_relative_to(isolated) for p in (root, landing, dest))
                and isolated != Path.home().resolve().parent,
                "test override requires solely disposable isolated roots")
    manifest["sealed"] = {"reviewed": reviewed, "landed": landed, "helperSha256": sha(actual_helper)}
    for row in manifest["operations"]:
        if row["source"] == "df":
            require(source_file({"root": str(landing), "commit": landed}, row["path"])[0] == row["pre"],
                    "landed project preimage changed")
    manifest["sources"]["df"] = {"root": str(landing), "commit": landed, "observedHead": landed}
    with locked(dest):
        require(not any(p.name != "lock" for p in dest.iterdir()),
                "durable destination contains prior files; preserve and reconcile")
        atomic_private(dest, COMPARISON_KEY_FILE, key_bytes)
        atomic_private(dest, "operator.py", actual_helper)
        atomic_private(dest, "manifest.json", encoded(manifest))
    return manifest


def operator_confirmation(phase):
    require(sys.platform == "darwin" and os.isatty(0) and os.isatty(1)
            and sys.stdin.isatty() and sys.stdout.isatty(), "real macOS stdin/stdout TTY operator required")
    with open("/dev/tty", "r+") as tty:
        foreground_terminal(tty.fileno())
        phrase = "I approve dots-366p " + phase
        tty.write("All agent sessions must be closed. Type exactly: " + phrase + "\n")
        tty.flush()
        require(tty.readline().rstrip("\n") == phrase, "explicit operator confirmation refused")
        foreground_terminal(tty.fileno())


def foreground_terminal(controlling_fd):
    stdin, stdout = os.fstat(0), os.fstat(1)
    require(stat.S_ISCHR(stdin.st_mode) and stat.S_ISCHR(stdout.st_mode)
            and stdin.st_rdev == stdout.st_rdev, "stdin/stdout terminal identities differ")
    group = os.getpgrp()
    require(group > 0 and all(os.tcgetpgrp(fd) == group for fd in (controlling_fd, 0, 1)),
            "operator must own the controlling terminal foreground process group")


def selector_edit(data, expected, replacement):
    require(expected in {"absent", "false", "true"} and replacement in {"absent", "false", "true"},
            "invalid selector state")
    text = data.decode()
    require('"""' not in text and "'''" not in text
            and not re.search(r'''["']opencode_macos_v2["']|\[\s*["']data["']''', text),
            "selector edit requires unambiguous basic TOML data syntax")
    require(not re.search(r'^\s*(?:\[\[|\[data[.\"\']|data\s*[.=])', text, re.M),
            "ambiguous chezmoi data form")
    sections = list(re.finditer(r'^\s*\[([^\]\n]+)\][ \t]*(?:#[^\n]*)?$', text, re.M))
    matches = [m for m in sections if m[1].strip() == "data"]
    require(len(matches) <= 1, "duplicate data table")
    start, end = (matches[0].end(), len(text)) if matches else (len(text), len(text))
    if matches:
        end = next((m.start() for m in sections if m.start() > matches[0].start()), len(text))
    table = text[start:end]
    rows = list(re.finditer(r'^[ \t]*opencode_macos_v2[ \t]*=[ \t]*(true|false)[ \t]*(?:#[^\n]*)?$', table, re.M))
    require(len(rows) <= 1 and (not re.search(r'opencode_macos_v2\s*=', table) or rows),
            "ambiguous selector")
    actual = rows[0][1] if rows else "absent"
    require(actual == expected, "selector conflict; preserve all versions for reconciliation")
    if rows:
        match = rows[0]
        if replacement == "absent":
            table = table[:match.start()] + table[match.end():]
        else:
            table = table[:match.start(1)] + replacement + table[match.end(1):]
    elif replacement != "absent":
        table += ("\n" if table and not table.endswith("\n") else "") + "opencode_macos_v2 = " + replacement + "\n"
    if not matches and replacement != "absent":
        return (text + ("\n" if text and not text.endswith("\n") else "") + "[data]\n" + table).encode()
    return (text[:start] + table + text[end:]).encode()


def publish_image(target, expected, replacement, data):
    require(replacement["type"] not in {"file", "symlink"} or sha(data) == replacement.get("sha256"),
            "owned replacement payload digest mismatch")
    require(replacement["type"] != "symlink" or data.decode() == replacement.get("link"),
            "owned replacement symlink identity mismatch")
    actual, _ = inspect(target)
    require(actual == identity(expected), "owned path conflict; no publication")
    require(target.parent.is_dir(), "owned parent missing; explicit packaging directory preparation required")
    if replacement["type"] == "absent":
        if actual["type"] == "directory":
            target.rmdir()
        else:
            target.unlink()
        fsync_dir(target.parent)
        return
    if replacement["type"] == "directory":
        require(actual["type"] == "absent", "directory creation must have explicit absence")
        temporary = Path(tempfile.mkdtemp(prefix=".cutover-", dir=target.parent))
        try:
            temporary.chmod(replacement["mode"])
            require(not os.path.lexists(target), "directory create conflict")
            os.rename(temporary, target)
            fsync_dir(target.parent)
        finally:
            if temporary.exists():
                temporary.rmdir()
        return
    fd, name = tempfile.mkstemp(prefix=".cutover-", dir=target.parent)
    try:
        if replacement["type"] == "symlink":
            os.close(fd)
            os.unlink(name)
            os.symlink(data.decode(), name)
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), replacement["mode"])
                stream.flush()
                os.fsync(stream.fileno())
        require(inspect(target)[0] == identity(expected), "owned path changed during publication")
        os.replace(name, target)
        fsync_dir(target.parent)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def operation_side(row, side):
    return side if side != "base" or "base" in row else "post"


def owned_home_file(home, name):
    target = safe_path(absolute_root(home), name)
    image, data = inspect(target)
    require(image["type"] in {"absent", "file"} and (image["type"] == "absent" or target.stat().st_uid == os.getuid()),
            "global action requires an exact owned regular file, not a link or directory")
    return target, image, data


def global_retirements(root, manifest, journal, *, home, reverse=False):
    contract, source_sha = source_retirements(manifest)
    state = journal.setdefault("globalRetirements", {"sourceSha256": source_sha, "home": str(absolute_root(home)), "selected": {}, "unselected": {}})
    require(state["sourceSha256"] == source_sha and state["home"] == str(absolute_root(home)),
            "retirement source/home changed during maintenance")
    qualified = journal.get("globalQualified", {})
    modes = ("unselected", "selected") if reverse else ("selected",)
    require(reverse or not state.get("recovered"), "retirement recovery cannot silently reselect v2")
    for mode in modes:
        restoring = reverse and mode == "selected"
        for name in contract[mode]:
            target, actual, data = owned_home_file(home, name)
            row = state[mode].get(name)
            if restoring:
                if row is None:
                    expected = qualified.get(mode, {}).get(name)
                    require(expected is not None and actual == expected, "retirement restore has no recorded owned preimage")
                    state[mode][name] = {"pre": actual, "preBytes": base64.b64encode(data).decode(), "state": "restored"}
                    atomic_private(root, "journal.json", encoded(journal))
                    continue
                require(row["pre"] == qualified.get("selected", {}).get(name), "retired preimage qualification changed")
                if row.get("state") == "remove-intent" and actual == row["pre"]:
                    row["state"] = "restored"
                    atomic_private(root, "journal.json", encoded(journal))
                    continue
                before, after, payload = {"type": "absent"}, row["pre"], base64.b64decode(row["preBytes"])
                intent, done = "restore-intent", "restored"
            else:
                expected = qualified.get(mode, {}).get(name)
                if reverse and expected is None:
                    original = journal.get("globalFiles", {}).get(name)
                    require(original is not None and actual == original["pre"], "selected runtime postimage was never qualified")
                    continue
                require(expected is not None, "source/render-qualified global ownership image required")
                if row is None:
                    original = journal.get("globalFiles", {}).get(name)
                    if reverse and original and original.get("state") == "apply-intent" and actual == original["pre"]:
                        continue
                    require(actual == expected, "global retirement preimage conflict")
                    require(mode == "selected" or actual["type"] == "file", "native selected postimage must be a real file")
                    row = state[mode][name] = {"pre": actual, "preBytes": base64.b64encode(data).decode()}
                before, after, payload = row["pre"], {"type": "absent"}, b""
                intent, done = "remove-intent", "removed"
            if row.get("state") == done:
                require(actual == after, "completed global retirement image changed")
                continue
            if row.get("state") == intent and actual == after:
                fsync_dir(target.parent)
            else:
                require(actual == before, "global retirement/restore conflict; preserve all versions")
                row["state"] = intent
                atomic_private(root, "journal.json", encoded(journal))
                if actual != after:
                    publish_image(target, before, after, payload)
            row["state"] = done
            atomic_private(root, "journal.json", encoded(journal))
    if reverse:
        state["recovered"] = True
        atomic_private(root, "journal.json", encoded(journal))


def rendered_global(manifest, evidence, home, name):
    result = subprocess.run(["chezmoi", "--source", manifest["sources"]["df"]["root"], "--config", evidence["selector"]["path"],
                             "--use-builtin-diff", "--no-pager", "cat", str(safe_path(home, name))],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False)
    require(result.returncode == 0, "target is not qualified by the selected read-only chezmoi render")
    return result.stdout


def capture_global_preimages(root, manifest, journal, evidence, home):
    contract, _ = source_retirements(manifest)
    files = journal.setdefault("globalFiles", {})
    qualified = journal.setdefault("globalQualified", {"selected": {}, "unselected": {}})
    names = {row["target"] for row in manifest["deployment"]["targets"]} | set(contract["selected"])
    for name in sorted(names):
        _, image, data = owned_home_file(home, name)
        if name in files:
            require(image == files[name]["pre"], "qualified global preimage changed before selection")
        else:
            if image["type"] == "file":
                require(name not in contract["unselected"], "native-only target already exists; ownership reconciliation required")
                require(rendered_global(manifest, evidence, home, name) == data, "unmanaged or dirty global target refused")
            files[name] = {"pre": image, "preBytes": base64.b64encode(data).decode(), "state": "prequalified"}
        if name in contract["selected"]:
            qualified["selected"][name] = image
        atomic_private(root, "journal.json", encoded(journal))


def stage_global_images(root, manifest, journal, evidence, home):
    contract, _ = source_retirements(manifest)
    for target in manifest["deployment"]["targets"]:
        name = target["target"]
        row = journal.get("globalFiles", {}).get(name)
        require(row is not None, "global deployment has no qualified preimage")
        data = rendered_global(manifest, evidence, home, name)
        post = {"type": "file", "mode": int(target["mode"], 8), "sha256": sha(data)}
        require(name not in manifest.get("globalBundleImages", {}) or post == manifest["globalBundleImages"][name],
                "selected global native bundle render is not the unchanged complete owner payload")
        require("post" not in row or row["post"] == post, "selected render changed during global staging")
        row.update(post=post, postBytes=base64.b64encode(data).decode(), state="apply-intent")
        if name in contract["unselected"]:
            journal["globalQualified"]["unselected"][name] = post
        atomic_private(root, "journal.json", encoded(journal))


def confirm_global_images(root, manifest, journal, home):
    contract, _ = source_retirements(manifest)
    for target in manifest["deployment"]["targets"]:
        name = target["target"]
        _, image, _ = owned_home_file(home, name)
        row = journal.get("globalFiles", {}).get(name, {})
        require(image == row.get("post"), "selected global runtime target missing or changed")
        row["state"] = "installed"
        atomic_private(root, "journal.json", encoded(journal))
    for name in contract["selected"]:
        require(owned_home_file(home, name)[1] == {"type": "absent"}, "retired discovery target reappeared")


def restore_global_images(root, manifest, journal, home):
    contract, _ = source_retirements(manifest)
    for target in reversed(manifest["deployment"]["targets"]):
        name = target["target"]
        if name in contract["unselected"]:
            continue
        path, actual, _ = owned_home_file(home, name)
        row = journal.get("globalFiles", {}).get(name)
        require(row is not None, "global recovery preimage missing")
        if row["state"] in {"prequalified", "apply-intent"} and actual == row["pre"]:
            row["state"] = "restored"
        elif row["state"] in {"restore-intent", "restored"} and actual == row["pre"]:
            row["state"] = "restored"
        else:
            require(actual == row.get("post"), "owned selected global postimage changed; recovery refused")
            row["state"] = "restore-intent"
            atomic_private(root, "journal.json", encoded(journal))
            publish_image(path, row["post"], row["pre"], base64.b64decode(row["preBytes"]))
            row["state"] = "restored"
        atomic_private(root, "journal.json", encoded(journal))


def shared_source_bindings(manifest, evidence, *, recovery=False):
    require(recovery or not publication_blockers(manifest["operations"]),
            "AT-generated-consumer-ownership-unresolved: exact owner-local disposition required")
    bindings = evidence.get("sourceRecovery" if recovery else "sourcePublications", {})
    require(set(bindings) == set(PINS), "actual independently approved shared-source commit bindings required")
    side = "pre" if recovery else "post"
    for project in PINS:
        source = manifest["sources"][project]
        revision = commit_id(source["root"], bindings[project]["commit"])
        git(source["root"], "merge-base", "--is-ancestor", revision, "HEAD")
        if project == "at":
            verify_at_retained(manifest, revision)
            verify_at_retained(manifest, "HEAD")
        for row in manifest["operations"]:
            if row["source"] != project:
                continue
            if recovery:
                target = safe_path(absolute_root(source["root"]), row["path"])
                require(inspect(target)[0] == identity(row["pre"]),
                        "recovered working-tree owned path conflicts with its recorded preimage")
            if row["post"]["type"] == "directory":
                continue
            image, _ = source_file({"root": source["root"], "commit": revision}, row["path"])
            require(identity(image) == identity(row[side]), "shared-source migration/recovery commit does not contain the exact owned images")
            head_image, _ = source_file({"root": source["root"], "commit": "HEAD"}, row["path"])
            require(identity(head_image) == identity(row[side]), "current shared source differs from the approved migration/recovery images")
    return bindings


def sampling_transition(root, manifest, journal, *, final=False):
    states = journal.setdefault("sampling", {})
    for project, contract in manifest["requirements"].get("projects", {}).items():
        if not contract.get("sampling"):
            continue
        sampling_pair(manifest, project)
        row = next(r for r in manifest["operations"] if r["source"] == project and r["path"] == ".opencode/opencode.jsonc")
        target = safe_path(absolute_root(manifest["sources"][project]["root"]), row["path"])
        before, after = ("base", "post") if final else ("post", "base")
        intent, done = ("final-intent", "final-done") if final else ("base-intent", "base-done")
        state = states.get(project)
        actual, _ = inspect(target)
        if final and state is None:
            require(actual == identity(row["post"]), "untouched committed sampling document changed")
            continue
        if state == done or state == intent and actual == identity(row[after]):
            require(actual == identity(row[after]), "one-time sampling postimage changed")
        else:
            require(state in ({None, "base-intent"} if not final else {"base-intent", "base-done", "final-intent"}),
                    "one-time sampling transition cannot silently repeat")
            if final and state == "base-intent" and actual == identity(row["post"]):
                states[project] = "final-done"
                atomic_private(root, "journal.json", encoded(journal))
                continue
            require(actual == identity(row[before]), "sampling document conflict; preserve all versions")
            states[project] = intent
            atomic_private(root, "journal.json", encoded(journal))
            publish_image(target, row[before], row[after], base64.b64decode(row[after + "Bytes"]))
        states[project] = done
        atomic_private(root, "journal.json", encoded(journal))


def evidence_for(root, phase, manifest):
    evidence = decode(read_private(root, "window.json"))
    require(evidence.get("manifestSha256") == sha(read_private(root, "manifest.json"))
            and evidence.get("freeze") == FREEZE, "operator evidence does not bind this handoff/freeze")
    for name in GATES[phase]:
        row = evidence.get("gates", {}).get(name, {})
        require(row.get("operatorVerified") is True and isinstance(row.get("evidence"), str)
                and row["evidence"].strip(), "operator gate unresolved: " + name)
    return evidence


def deployment_checks(manifest, stage="final", journal=None):
    checks = {}
    for row in manifest["inputs"]:
        if row["source"] in EVIDENCE_PINS:
            continue
        source = manifest["sources"][row["source"]]
        target = safe_path(absolute_root(source["root"]), row["path"])
        checks[str(target)] = identity(row["image"])
    for index, row in enumerate(manifest["operations"]):
        source = manifest["sources"][row["source"]]
        target = safe_path(absolute_root(source["root"]), row["path"])
        side = "base" if stage == "base" else "post"
        if stage == "current":
            record = journal.get("sampling", {}).get(row["source"])
            side = "base" if record == "base-done" or record == "base-intent" and inspect(target)[0] == identity(
                row[operation_side(row, "base")]) else "post"
        checks[str(target)] = identity(row[operation_side(row, side)])
    for path, image in checks.items():
        require(inspect(Path(path))[0] == image, "required owned source/deployment changed: " + path)
    for project, contract in manifest["requirements"].get("projects", {}).items():
        root = Path(manifest["sources"][project]["root"])
        for row in contract["discovery"]:
            require(discovery_names(root, row["directory"]) == sorted(row["paths"]),
                    "unexpected discovery entry: " + project + ":" + row["directory"])
    return [{"path": name, "image": image} for name, image in checks.items()]


def validation_contract(value):
    require(isinstance(value, dict) and isinstance(value.get("commands"), list),
            "exact reviewed maintenance validation commands required")
    ids, kinds = set(), set()
    for row in value["commands"]:
        require(isinstance(row.get("id"), str) and re.fullmatch(r"[a-z][a-z0-9-]*", row["id"])
                and row["id"] not in ids, "invalid/duplicate maintenance validation ID")
        require((row.get("stage"), row.get("kind")) in {
            ("base", "baseline-catalog"), ("final", "post-catalog"), ("final", "benign-runtime")},
            "unsupported validation stage/kind")
        ids.add(row["id"])
        if row["kind"] != "benign-runtime":
            require(set(row) == {"id", "stage", "kind"} and row["kind"] not in kinds,
                    "catalog validation uses fixed native API requests; no adapter argv/output allowed")
        else:
            require(isinstance(row.get("argv"), list) and row["argv"]
                    and all(isinstance(arg, str) and "\0" not in arg for arg in row["argv"]),
                    "exact reviewed benign-runtime argv required")
            require(row["argv"].count("--server") == 1 and "--server={server}" not in row["argv"]
                    and row["argv"].index("--server") + 1 < len(row["argv"])
                    and row["argv"][row["argv"].index("--server") + 1] == "{server}",
                    "benign-runtime must explicitly select the owned server")
        kinds.add(row["kind"])
    require(kinds == {"baseline-catalog", "post-catalog", "benign-runtime"},
            "baseline/post catalog and benign-runtime commands required")
    return value["commands"]


def api_json(output):
    try:
        return decode(output)
    except (ValueError, UnicodeError) as exc:
        raise Stop("native-api-output-invalid: raw JSON required") from exc


def loopback_endpoint(endpoint):
    require(isinstance(endpoint, str), "owned server URL missing")
    try:
        parsed = urlsplit(endpoint)
        port = parsed.port
    except ValueError as exc:
        raise Stop("owned server URL port invalid") from exc
    require(parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and type(port) is int and 0 < port < 65536
            and parsed.netloc == "127.0.0.1:" + str(port) and parsed.path in {"", "/"}
            and not parsed.query and not parsed.fragment, "owned server URL is not the emitted numeric loopback listener")
    return "http://127.0.0.1:" + str(port)


def resolved_artifact(binary):
    target = Path(binary["resolved"])
    require(target.is_absolute() and target.resolve(strict=True) == target
            and binary["image"]["type"] == "file" and binary["image"]["mode"] & 0o111
            and inspect(target)[0] == binary["image"], "verified resolved executable artifact required")
    with target.open("rb") as stream:
        require(stream.read(4) in NATIVE_EXECUTABLE_MAGIC, "resolved executable must be a native artifact, not a wrapper")
    return target


def startup_reader(stream, state, ready, stop):
    pending, size = b"", 0
    try:
        os.set_blocking(stream.fileno(), False)
        with selectors.DefaultSelector() as selector:
            selector.register(stream, selectors.EVENT_READ)
            while not stop.is_set():
                if not selector.select(0.05):
                    continue
                chunk = os.read(stream.fileno(), 4096)
                if not chunk:
                    break
                if "endpoint" in state:
                    continue
                size += len(chunk)
                require(size <= SERVER_STARTUP_LIMIT, "owned server startup output limit exceeded")
                pending += chunk
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    if line.startswith(b"server listening on "):
                        state["endpoint"] = loopback_endpoint(line[len(b"server listening on "):].rstrip(b"\r").decode())
                        pending = b""
                        ready.set()
                        break
    except BaseException:
        state["error"] = "owned server startup output invalid"
    finally:
        state["done"] = True
        ready.set()


def private_api(root, argv, directory, environment, password, *, timeout=60):
    with tempfile.TemporaryFile(dir=root) as stdout, tempfile.TemporaryFile(dir=root) as stderr:
        result = subprocess.run(argv, cwd=directory, env=environment, timeout=timeout, check=False,
                                stdout=stdout, stderr=stderr)
        stdout.seek(0)
        stderr.seek(0)
        output, diagnostic = stdout.read(CATALOG_LIMIT + 1), stderr.read(API_STDERR_LIMIT + 1)
    require(len(output) <= CATALOG_LIMIT and len(diagnostic) <= API_STDERR_LIMIT, "native API private capture limit exceeded")
    require(password.encode() not in output and password.encode() not in diagnostic,
            "transient server auth appeared in API output; captures withheld")
    return result.returncode, output, diagnostic


def verify_owned_server(root, server, record, *, timeout=10, starting=False):
    child = server["child"]
    require(child.poll() is None, "owned foreground server exited")
    resolved_artifact(server["binary"])
    argv = [str(server["artifact"]), "api", "GET", "/api/info", "--server", server["endpoint"]]
    code, output, diagnostic = private_api(root, argv, server["directory"], server["environment"], server["password"], timeout=timeout)
    server["captureBytes"] = server.get("captureBytes", 0) + len(output) + len(diagnostic)
    require(server["captureBytes"] <= API_TOTAL_LIMIT, "native API private capture limit exceeded")
    require(child.poll() is None, "owned foreground server exited during identity read")
    if code != 0 and starting:
        return False
    require(code == 0, "owned server identity API failed")
    info = api_json(output)
    require(isinstance(info, dict) and info.get("version") == server["release"]["version"], "owned server version mismatch")
    require(type(info.get("pid")) is int and info["pid"] > 0 and info["pid"] == child.pid,
            "owned server self-reported PID does not match retained child")
    require(isinstance(info.get("urls"), list) and info["urls"]
            and all(loopback_endpoint(url) == server["endpoint"] for url in info["urls"])
            and info.get("hostname", "127.0.0.1") == "127.0.0.1", "owned server advertised URL mismatch")
    identity = {"version": info["version"], "pid": info["pid"], "endpointSha256": sha(server["endpoint"].encode())}
    require("identity" not in server or server["identity"] == identity, "owned server identity changed")
    server["identity"] = identity
    key = server["comparisonKey"]
    record.setdefault("serverIdentityInputs", []).append({"argvSha256": sha(encoded(argv)),
        "stdoutFingerprint": evidence_fingerprint(key, "server-info-stdout", output),
        "stderrFingerprint": evidence_fingerprint(key, "server-info-stderr", diagnostic)})
    return True


@contextmanager
def owned_server(root, manifest, evidence, directory, environment, record):
    require("validationServer" not in evidence and "identityReceipt" not in evidence,
            "obsolete manual validationServer/identityReceipt fields are refused")
    key = comparison_key(root, manifest)
    artifact = resolved_artifact(evidence["binary"])
    authenticated = dict(environment)
    password = secrets.token_urlsafe(32)
    authenticated["OPENCODE_PASSWORD"] = password
    child, reader = None, None
    stop, ready, state = threading.Event(), threading.Event(), {}
    server = {"artifact": artifact, "binary": evidence["binary"], "release": manifest["freeze"], "directory": directory,
              "password": password, "environment": authenticated, "comparisonKey": key}
    try:
        argv = [str(artifact), "serve", "--hostname", "127.0.0.1", "--port", "0"]
        child = subprocess.Popen(argv, cwd=directory, env=authenticated, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        server["child"] = child
        require(type(child.pid) is int and child.pid > 0 and child.stdout is not None, "owned server child PID/pipe invalid")
        reader = threading.Thread(target=startup_reader, args=(child.stdout, state, ready, stop), daemon=True)
        reader.start()
        deadline = time.monotonic() + SERVER_STARTUP_SECONDS
        while "endpoint" not in state:
            require(child.poll() is None, "owned foreground server exited during startup")
            require("error" not in state, "owned server startup output invalid")
            require(not state.get("done"), "owned server startup stream closed before listener announcement")
            remaining = deadline - time.monotonic()
            require(remaining > 0, "owned server listener startup timeout")
            ready.wait(min(remaining, 0.05))
        server["endpoint"] = state["endpoint"]
        while True:
            remaining = deadline - time.monotonic()
            require(remaining > 0, "owned server identity startup timeout")
            try:
                if verify_owned_server(root, server, record, timeout=min(5, remaining), starting=True):
                    break
            except subprocess.TimeoutExpired:
                pass
            stop.wait(min(0.05, max(0, deadline - time.monotonic())))
        record["serverBinding"] = {"bindingID": secrets.token_hex(16), "endpointSha256": sha(server["endpoint"].encode()),
            "release": copy.deepcopy(manifest["freeze"]), "binarySha256": sha(encoded(evidence["binary"])),
            "pid": child.pid, "version": server["identity"]["version"],
            "proof": "self-reported-api-pid+retained-child+pinned-foreground-contract"}
        yield server
        verify_owned_server(root, server, record)
    finally:
        cleanup = {"verified": child is None, "pid": child.pid if child else None, "escalated": False, "action": "wait"}
        if child is not None:
            try:
                if child.poll() is None:
                    cleanup["action"] = "terminate"
                    child.terminate()
                try:
                    child.wait(timeout=SERVER_STOP_SECONDS)
                except subprocess.TimeoutExpired:
                    cleanup["escalated"] = True
                    cleanup["action"] = "kill"
                    child.kill()
                    child.wait(timeout=SERVER_STOP_SECONDS)
                cleanup["verified"] = child.poll() is not None
            except BaseException:
                cleanup["verified"] = False
            stop.set()
            if reader is not None:
                try:
                    reader.join(timeout=2)
                    cleanup["verified"] = cleanup["verified"] and not reader.is_alive()
                except BaseException:
                    cleanup["verified"] = False
            if child.stdout is not None and (reader is None or not reader.is_alive()):
                try:
                    child.stdout.close()
                except OSError:
                    cleanup["verified"] = False
            cleanup["returncode"] = child.poll()
            cleanup["readerStopped"] = reader is None or not reader.is_alive()
        authenticated.pop("OPENCODE_PASSWORD", None)
        server.pop("password", None)
        server.pop("comparisonKey", None)
        record["serverCleanup"] = cleanup
        if record.get("serverBinding"):
            record["serverBinding"]["identityInputsSha256"] = sha(encoded(record.get("serverIdentityInputs", [])))
        require(cleanup["verified"], "owned-child-cleanup-unverified: preserve journal and reconcile the owned child")


def api_argv(binary, operation, endpoint, directory):
    require(operation in {"location.get", "model.list", "agent.list"}, "unsupported native read-only operation")
    return [str(binary), "api", operation, "--server", endpoint, "--param", "location[directory]=" + str(directory)]


def native_location(value, directory):
    require(isinstance(value, dict) and value.get("directory") == str(directory), "native location directory mismatch")
    project = value.get("project", {})
    require(isinstance(project, dict) and isinstance(project.get("id"), str) and project["id"]
            and isinstance(project.get("directory"), str) and Path(project["directory"]).is_absolute()
            and "canonical" in project, "native location project identity missing")
    return value


def native_index(value, directory, kind):
    require(isinstance(value, dict) and isinstance(value.get("location"), dict)
            and value["location"].get("directory") == str(directory) and isinstance(value.get("data"), list),
            "native API location/data envelope required")
    result = {}
    for row in value["data"]:
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"], "native record ID missing")
        if kind == "model":
            require(isinstance(row.get("providerID"), str) and row["providerID"]
                    and isinstance(row.get("modelID"), str) and row["modelID"], "native model identity missing")
            native_model(row)
            key = (row["providerID"], row["id"])
        else:
            key = row["id"]
            if row.get("model") is not None:
                model = row["model"]
                require(isinstance(model, dict) and isinstance(model.get("providerID"), str) and model["providerID"]
                        and isinstance(model.get("id"), str) and model["id"]
                        and (model.get("variant") is None or isinstance(model["variant"], str)),
                        "native Agent.Info model requires providerID/id, not config model syntax")
        require(key not in result, "ambiguous duplicate native record")
        result[key] = row
    return result


def evidence_domain(project, provider, model, variant=None):
    return json.dumps([project, provider, model, variant], separators=(",", ":"))


def reasoning_fingerprints(value, key, domain):
    nodes = {}
    def visit(item, path):
        require(len(nodes) < EVIDENCE_NODE_LIMIT and len(path) <= EVIDENCE_DEPTH_LIMIT,
                "native reasoning evidence projection limit exceeded")
        kind = ("object" if isinstance(item, dict) else "array" if isinstance(item, list) else
                "boolean" if isinstance(item, bool) else "number" if type(item) in {int, float} else
                "null" if item is None else "string")
        nodes[evidence_fingerprint(key, domain + ":path", path)] = {
            "kind": kind, "fingerprint": evidence_fingerprint(key, domain + ":value", item)}
        if isinstance(item, dict):
            for name, child in item.items():
                visit(child, path + [name])
        elif isinstance(item, list):
            for index, child in enumerate(item):
                visit(child, path + [index])
    visit(value, [])
    return nodes


def projected_includes(nodes, expected, key, domain):
    def matches(value, path):
        require(len(path) <= EVIDENCE_DEPTH_LIMIT, "reasoning expectation depth limit exceeded")
        node = nodes.get(evidence_fingerprint(key, domain + ":path", path), {})
        if isinstance(value, dict):
            return node.get("kind") == "object" and all(matches(child, path + [name]) for name, child in value.items())
        return node.get("fingerprint") == evidence_fingerprint(key, domain + ":value", value)
    return matches(expected, [])


def temperature_fact(component):
    if "temperature" not in component:
        return {"present": False}
    value = component["temperature"]
    require(type(value) in {int, float}, "native temperature must be numeric, not boolean or opaque data")
    return {"present": True, "value": value}


def model_evidence(actual, requirements, key, project, provider, model):
    normalized = native_model(actual)
    masked = copy.deepcopy(normalized)
    scopes = []
    for row in requirements:
        variant = row["variant"]
        effective = effective_model(normalized, variant)
        if variant is None:
            masked["body"].pop("temperature", None)
        else:
            next(value for value in masked["variants"] if value["id"] == variant)["body"].pop("temperature", None)
        domain = evidence_domain(project, provider, model, variant)
        scopes.append({"variant": variant, "temperatures": {field: temperature_fact(effective[field]) for field in ("settings", "body")},
                       "reasoningNodes": reasoning_fingerprints({field: effective[field] for field in ("settings", "body")}, key, domain)})
    return {"opaqueFingerprint": evidence_fingerprint(key, evidence_domain(project, provider, model) + ":model", masked), "scopes": scopes}


def check_catalog_projection(catalog, requirements, key, project, *, require_reasoning=True, post=False):
    for row in sampling_rows(requirements, require_reasoning=require_reasoning):
        model = catalog.get("providers", {}).get(row["providerID"], {}).get("models", {}).get(row["model"])
        require(isinstance(model, dict), "required projected catalog model absent")
        scopes = [scope for scope in model["scopes"] if scope["variant"] == row["variant"]]
        require(len(scopes) == 1, "required projected pre-existing variant absent/ambiguous")
        scope = scopes[0]
        for fact in scope["temperatures"].values():
            require(not fact["present"] or type(fact.get("value")) in {int, float}
                    and fact["value"] == row["temperature"], "conflicting native effective temperature")
        if post:
            require(scope["temperatures"]["body"] == {"present": True, "value": row["temperature"]},
                    "post-overlay effective sampling mismatch")
        if row.get("reasoning"):
            domain = evidence_domain(project, row["providerID"], row["model"], row["variant"])
            require(projected_includes(scope["reasoningNodes"], row["reasoning"], key, domain), "intended nested catalog reasoning mismatch")


def catalog_observation(manifest, project, models, agents, key):
    contract = manifest["requirements"].get("projects", {}).get(project, {})
    requirements = sampling_rows(contract.get("sampling", []))
    tuples = {(r["providerID"], r["model"]) for r in requirements}
    selected = {"format": "private-sampling-evidence-v1", "comparisonKeyID": manifest["comparisonKey"]["id"],
                "providers": {}, "routes": {}, "unresolvedAgentFingerprints": []}
    for provider, model in sorted(tuples):
        actual = models.get((provider, model))
        require(actual is not None, "required native catalog model absent: " + provider + "/" + model)
        rows = [row for row in requirements if row["providerID"] == provider and row["model"] == model]
        selected["providers"].setdefault(provider, {"models": {}})["models"][model] = model_evidence(actual, rows, key, project, provider, model)
    expected_routes = contract.get("samplingRoutes", {})
    require(not requirements or expected_routes, "source-qualified sampling routes required")
    for name, agent in agents.items():
        route = agent.get("model")
        if route is None:
            require(name not in expected_routes, "explicit-native-agent-model-required: affected route has no model")
            selected["unresolvedAgentFingerprints"].append(evidence_fingerprint(key, project + ":unresolved-agent", name))
        elif name in expected_routes or (route["providerID"], route["id"]) in tuples:
            selected["routes"][name] = {"providerID": route["providerID"], "model": route["id"], "variant": route.get("variant")}
    require(selected["routes"] == expected_routes, "native affected routes changed or same-tuple scope conflicts")
    return selected


def location_evidence(value, directory, key):
    return {"directory": str(directory), "projectFingerprint": evidence_fingerprint(key, "location-project", value["project"]),
            "fingerprint": evidence_fingerprint(key, "location", value)}


def fingerprint_text(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def safe_catalog_evidence(catalog, manifest, project):
    require(isinstance(catalog, dict) and set(catalog) == {
        "format", "comparisonKeyID", "providers", "routes", "unresolvedAgentFingerprints"}
        and catalog["format"] == "private-sampling-evidence-v1" and catalog["comparisonKeyID"] == manifest["comparisonKey"]["id"],
        "legacy or unsafe raw native catalog requires private reconciliation")
    contract = manifest["requirements"].get("projects", {}).get(project, {})
    expected = {}
    for row in contract.get("sampling", []):
        expected.setdefault(row["providerID"], {}).setdefault(row["model"], []).append(row["variant"])
    require(isinstance(catalog["providers"], dict) and set(catalog["providers"]) == set(expected)
            and catalog["routes"] == contract.get("samplingRoutes", {})
            and isinstance(catalog["unresolvedAgentFingerprints"], list)
            and all(fingerprint_text(item) for item in catalog["unresolvedAgentFingerprints"]), "unsafe native identity evidence")
    for provider, models in expected.items():
        group = catalog["providers"][provider]
        require(isinstance(group, dict) and set(group) == {"models"} and set(group["models"]) == set(models), "unsafe native model evidence")
        for model, variants in models.items():
            value = group["models"][model]
            require(isinstance(value, dict) and set(value) == {"opaqueFingerprint", "scopes"}
                    and fingerprint_text(value["opaqueFingerprint"]) and isinstance(value["scopes"], list)
                    and [scope.get("variant") for scope in value["scopes"]] == variants, "unsafe native scope evidence")
            for scope in value["scopes"]:
                require(set(scope) == {"variant", "temperatures", "reasoningNodes"} and set(scope["temperatures"]) == {"settings", "body"},
                        "unsafe native numeric evidence")
                for fact in scope["temperatures"].values():
                    require(isinstance(fact, dict) and type(fact.get("present")) is bool
                            and set(fact) == ({"present", "value"} if fact["present"] else {"present"})
                            and (not fact["present"] or type(fact["value"]) in {int, float}), "unsafe native temperature evidence")
                nodes = scope["reasoningNodes"]
                require(isinstance(nodes, dict) and len(nodes) <= EVIDENCE_NODE_LIMIT
                        and all(fingerprint_text(path) and isinstance(node, dict) and set(node) == {"kind", "fingerprint"}
                                and node["kind"] in {"object", "array", "boolean", "number", "null", "string"}
                                and fingerprint_text(node["fingerprint"]) for path, node in nodes.items()),
                        "unsafe opaque reasoning evidence")


def safe_native_journal(journal, manifest):
    for record in journal.get("validations", {}).values():
        require(set(record) <= {"status", "stage", "kind", "binding", "commandSha256", "project", "root", "baseCommit",
            "comparisonKeyID", "executionEnvironmentFingerprint", "release", "manifestSha256", "returncode", "serverBinding",
            "serverIdentityInputs", "serverCleanup", "lastNativeInput", "catalog", "nativeInputs", "nativeInputsSha256",
            "argvSha256", "location", "consistency", "nativeContract", "baselineReceiptSha256", "receiptSha256"},
            "unknown native validation fields require private reconciliation")
        require(record.get("comparisonKeyID") == manifest["comparisonKey"]["id"], "native evidence comparison key binding changed")
        project = record.get("project")
        require(project in PINS, "native evidence project binding missing")
        require(record.get("root") == manifest["sources"][project]["root"]
                and record.get("baseCommit") == manifest["sources"][project]["commit"]
                and record.get("release") == manifest["freeze"], "unsafe native receipt source fields")
        binding = record.get("binding", {})
        require(set(binding) == {"checksSha256", "inheritedEnvironmentFingerprint", "binarySha256"}
                and all(fingerprint_text(value) for value in binding.values()), "unsafe native environment evidence")
        if "catalog" in record:
            safe_catalog_evidence(record["catalog"], manifest, project)
        if "location" in record:
            location = record["location"]
            require(isinstance(location, dict) and set(location) == {"directory", "projectFingerprint", "fingerprint"}
                    and location["directory"] == manifest["sources"][project]["root"]
                    and fingerprint_text(location["projectFingerprint"]) and fingerprint_text(location["fingerprint"]),
                    "legacy or unsafe raw native location requires private reconciliation")
        for collection, extra in (("nativeInputs", {"operation", "responseFingerprint"}), ("serverIdentityInputs", set())):
            for observation in record.get(collection, []):
                require(set(observation) == {"argvSha256", "stdoutFingerprint", "stderrFingerprint"} | extra,
                        "legacy native response captures require private reconciliation")
                require(all(fingerprint_text(value) for name, value in observation.items() if name != "operation"),
                        "unsafe native input fingerprint value")
                require(collection != "nativeInputs" or observation["operation"] in CATALOG_READS, "unknown native input operation")
        if "lastNativeInput" in record:
            require(set(record["lastNativeInput"]) == {"operation", "stdoutFingerprint", "stderrFingerprint", "returncode"},
                    "unsafe rejected native response fields")
            require(record["lastNativeInput"]["operation"] in CATALOG_READS, "unknown rejected native operation")
        if "serverBinding" in record:
            require(set(record["serverBinding"]) <= {"bindingID", "endpointSha256", "release", "binarySha256", "pid", "version",
                    "proof", "identityInputsSha256"} and record["serverBinding"].get("release") == manifest["freeze"],
                    "unsafe server identity fields")
        if "serverCleanup" in record:
            require(set(record["serverCleanup"]) <= {"verified", "pid", "escalated", "action", "returncode", "readerStopped"},
                    "unsafe server cleanup fields")


def capture_catalog(root, manifest, project, server, record):
    endpoint, directory, environment = server["endpoint"], server["directory"], server["environment"]
    responses, inputs, total = [], [], 0
    for operation in CATALOG_READS:
        verify_owned_server(root, server, record)
        argv = api_argv(server["artifact"], operation, endpoint, directory)
        code, output, diagnostic = private_api(root, argv, directory, environment, server["password"])
        record["returncode"] = code
        total += len(output) + len(diagnostic)
        server["captureBytes"] = server.get("captureBytes", 0) + len(output) + len(diagnostic)
        key = server["comparisonKey"]
        record["lastNativeInput"] = {"operation": operation, "stdoutFingerprint": evidence_fingerprint(key, "api-stdout", output),
                                     "stderrFingerprint": evidence_fingerprint(key, "api-stderr", diagnostic), "returncode": code}
        require(total <= API_TOTAL_LIMIT and server["captureBytes"] <= API_TOTAL_LIMIT,
                "native API private capture limit exceeded")
        require(code == 0, "native API request failed; private diagnostics withheld")
        value = api_json(output)
        parsed = (native_location(value, directory) if operation == "location.get" else
                  native_index(value, directory, "model" if operation == "model.list" else "agent"))
        responses.append(parsed)
        inputs.append({"operation": operation, "argvSha256": sha(encoded(argv)), "stdoutFingerprint": evidence_fingerprint(key, "api-stdout", output),
                       "stderrFingerprint": evidence_fingerprint(key, "api-stderr", diagnostic),
                       "responseFingerprint": evidence_fingerprint(key, "api-response", value)})
    require(native_equal(responses[0], responses[3]) and native_equal(responses[0], responses[6])
            and native_equal(responses[1], responses[4]) and native_equal(responses[2], responses[5]),
            "native API results drifted across non-atomic reads")
    verify_owned_server(root, server, record)
    projection = catalog_observation(manifest, project, responses[1], responses[2], key)
    safe_catalog_evidence(projection, manifest, project)
    record.update(nativeInputs=inputs, nativeInputsSha256=sha(encoded(inputs)),
                   argvSha256=sha(encoded([row["argvSha256"] for row in inputs])),
                  location=location_evidence(responses[0], directory, key), consistency="repeated-non-atomic-reads")
    return projection


def receipt_sha(record):
    return sha(encoded({key: value for key, value in record.items() if key != "receiptSha256"}))


def bound_server_record(record, manifest):
    identity = record.get("serverBinding", {})
    return (isinstance(identity, dict) and identity.get("release") == manifest["freeze"]
            and identity.get("binarySha256") == record.get("binding", {}).get("binarySha256")
            and identity.get("proof") == "self-reported-api-pid+retained-child+pinned-foreground-contract"
            and identity.get("version") == manifest["freeze"]["version"]
            and type(identity.get("pid")) is int and identity["pid"] > 0
            and record.get("serverCleanup", {}).get("verified") is True
            and record["serverCleanup"].get("pid") == identity["pid"]
            and record["serverCleanup"].get("readerStopped") is True
            and identity.get("identityInputsSha256") == sha(encoded(record.get("serverIdentityInputs", [])))
            and bool(record.get("serverIdentityInputs"))
            and all(isinstance(identity.get(key), str) and identity[key] for key in (
                "bindingID", "endpointSha256")))


def catalog_receipt(manifest, journal, project, stage):
    kind = "baseline-catalog" if stage == "base" else "post-catalog"
    command = next(c for c in validation_contract(manifest["validation"]) if c["kind"] == kind)
    root = manifest["sources"][project]["root"]
    record = journal.get("validations", {}).get(command["id"] + ":" + root, {})
    require(record.get("status") == "completed" and record.get("kind") == kind and record.get("stage") == stage
            and record.get("project") == project and record.get("root") == root
            and record.get("baseCommit") == manifest["sources"][project]["commit"]
            and record.get("release") == manifest["freeze"] and record.get("nativeContract") == NATIVE_SAMPLING
            and record.get("manifestSha256") == journal["manifestSha256"]
            and record.get("commandSha256") == sha(encoded(command)) and bound_server_record(record, manifest)
            and record.get("receiptSha256") == receipt_sha(record)
            and isinstance(record.get("catalog"), dict) and record["catalog"].get("format") == "private-sampling-evidence-v1"
            and record["catalog"].get("comparisonKeyID") == manifest["comparisonKey"]["id"]
            and record.get("consistency") == "repeated-non-atomic-reads"
            and [row.get("operation") for row in record.get("nativeInputs", [])] == list(CATALOG_READS)
            and record.get("nativeInputsSha256") == sha(encoded(record.get("nativeInputs")))
            and record.get("argvSha256") == sha(encoded([row.get("argvSha256") for row in record.get("nativeInputs", [])])),
            "machine-native-catalog-receipt-required: " + project + ":" + stage)
    safe_catalog_evidence(record["catalog"], manifest, project)
    return record


def interpreted_requirements(contract, baseline, evidence, project):
    result = copy.deepcopy(contract.get("sampling", []))
    for row in result:
        if row["variant"] is None or row.get("reasoning"):
            continue
        choices = [item for item in evidence.get("reasoningExpectations", {}).get(project, [])
                   if all(item.get(key) == row[key] for key in ("providerID", "model", "variant"))]
        require(len(choices) == 1 and choices[0].get("baselineReceiptSha256") == baseline["receiptSha256"]
                and choices[0].get("operatorVerified") is True and isinstance(choices[0].get("evidence"), str)
                and choices[0]["evidence"].strip(),
                "native-reasoning-interpretation-required: baseline observation needs scoped source interpretation")
        row["reasoning"] = choices[0].get("reasoning")
    return sampling_rows(result, require_reasoning=True)


def verify_sampling_receipts(manifest, journal, evidence, key, *, post=False):
    interpreted = {}
    for project, contract in manifest["requirements"].get("projects", {}).items():
        requirements = contract.get("sampling", [])
        if not requirements:
            continue
        sampling_pair(manifest, project)
        baseline = catalog_receipt(manifest, journal, project, "base")
        require(baseline["catalog"].get("routes") == contract.get("samplingRoutes"),
                "baseline affected routes changed")
        requirements = interpreted_requirements(contract, baseline, evidence, project)
        interpreted[project] = requirements
        check_catalog_projection(baseline["catalog"], requirements, key, project)
        final = sampling_overlay(sampling_config(manifest, project, "base"), requirements)
        require(final == sampling_config(manifest, project, "final"), "approved sampling final image mismatch")
        if post:
            observed = catalog_receipt(manifest, journal, project, "final")
            require(observed.get("baselineReceiptSha256") == baseline["receiptSha256"],
                    "post-overlay receipt baseline binding changed")
            require(observed["catalog"]["routes"] == baseline["catalog"]["routes"], "post-overlay route changed")
            require(observed["location"]["projectFingerprint"] == baseline["location"]["projectFingerprint"],
                    "post-overlay native project identity changed")
            for provider, group in baseline["catalog"]["providers"].items():
                for model, expected in group["models"].items():
                    actual = observed["catalog"]["providers"].get(provider, {}).get("models", {}).get(model)
                    require(actual is not None and actual["opaqueFingerprint"] == expected["opaqueFingerprint"],
                            "post-overlay catalog reasoning/settings/body/headers changed")
            check_catalog_projection(observed["catalog"], requirements, key, project, post=True)
    return evidence_fingerprint(key, "interpreted-sampling", interpreted)


def validation_environment(inherited):
    """Use default-profile settings; chatgpt is its alias, not a composed/API profile."""
    environment = {key: value for key, value in inherited.items() if key != "OPENCODE_PASSWORD"}
    overlay = str(Path.home() / ".config/opencode/macos-v2/host-effective-agents.jsonc")
    require(environment.get("OPENCODE_CONFIG", overlay) in {"", overlay}, "conflicting OPENCODE_CONFIG")
    require(not environment.get("OPENCODE_CONFIG_DIR"), "OPENCODE_CONFIG_DIR must be unset")
    require(not environment.get("OPENCODE_CONFIG_CONTENT"), "unreviewed OPENCODE_CONFIG_CONTENT conflicts with deployment")
    require(all(environment.get(key, "defaults") in {"", "defaults", "chatgpt"}
                for key in ("OPENCODE_PROFILE", "OPENCODE_PROFILES")), "non-default profile refused")
    environment.update(OPENCODE_CONFIG=overlay, PLANNOTATOR_PIN_VERSION="0.29.20",
                       OPENCODE_DISABLE_CLAUDE_CODE_PROMPT="1", OPENCODE_DISABLE_CLAUDE_CODE_SKILLS="1")
    for key in ("OPENCODE_CONFIG_DIR", "ANTHROPIC_SYSTEM_PROMPT_PATH"):
        environment.pop(key, None)
    return environment


def maintenance_checks(manifest, evidence, stage, selector, journal=None):
    checks = deployment_checks(manifest, stage, journal)
    require(journal is not None, "qualified global deployment journal required")
    for target in manifest["deployment"]["targets"]:
        path = str(Path.home() / target["target"])
        row = journal.get("globalFiles", {}).get(target["target"], {})
        require(row.get("post", {}).get("type") == "file" and row["post"]["mode"] == int(target["mode"], 8)
                and inspect(Path(path))[0] == row["post"], "global deployment mismatch")
        require(target["target"] not in manifest.get("globalBundleImages", {})
                or row["post"] == manifest["globalBundleImages"][target["target"]],
                "global native bundle availability changed; runtime skill loading remains unqualified")
        checks.append({"path": path, "image": row["post"]})
    client_file = evidence["clientFile"]
    require(client_file["path"] == str(Path.home() / ".config/opencode/cli.json"), "private client merge target mismatch")
    client_image, client_bytes = inspect(Path(client_file["path"]))
    require(client_image == client_file["image"] and client_image["type"] == "file", "private client merge postimage changed")
    client = decode(client_bytes)
    require(merge_client(client, manifest["clientMerge"]["removeServerOwnedPackages"],
                         specification=manifest["clientMerge"]) == client, "private client merge directives/ownership unresolved")
    checks.append(client_file)
    selector_image, selector_data = inspect(selector)
    selector_edit(selector_data, "true", "true")
    checks.append({"path": str(selector), "image": selector_image})
    binary = evidence["binary"]
    require(Path(binary["path"]).is_absolute()
            and str(Path(binary["path"]).resolve(strict=True)) == binary["resolved"]
            and binary["image"]["type"] == "file" and binary["image"]["mode"] & 0o111
            and inspect(Path(binary["resolved"]))[0] == binary["image"], "exact executable binary mismatch")
    require(all(not any(p.is_symlink() for p in Path(row["path"]).parents) for row in checks),
            "deployment ancestor changed")
    return checks


def validation_binding(checks, environment, binary, key):
    inherited = {key: value for key, value in environment.items() if key not in {"PWD", "OPENCODE_PASSWORD"}}
    return {"checksSha256": sha(encoded(checks)), "inheritedEnvironmentFingerprint": evidence_fingerprint(key, "prepared-environment", inherited),
            "binarySha256": sha(encoded(binary))}


def require_validations(manifest, journal, stage, binding, environment, key):
    for command in validation_contract(manifest.get("validation")):
        if command["stage"] != stage:
            continue
        for project in PINS:
            record_key = command["id"] + ":" + manifest["sources"][project]["root"]
            record = journal.get("validations", {}).get(record_key, {})
            child_environment = dict(environment, PWD=manifest["sources"][project]["root"])
            require(record.get("status") == "completed" and record.get("binding") == binding
                    and record.get("stage") == stage and record.get("kind") == command["kind"]
                    and record.get("manifestSha256") == journal["manifestSha256"]
                    and record.get("project") == project and record.get("root") == manifest["sources"][project]["root"]
                    and record.get("release") == manifest["freeze"]
                    and record.get("receiptSha256") == receipt_sha(record)
                    and record.get("executionEnvironmentFingerprint") == evidence_fingerprint(key, "execution-environment", child_environment)
                    and record.get("commandSha256") == sha(encoded(command)) and bound_server_record(record, manifest),
                    "maintenance validation required for " + project + ":" + command["id"])


def run_validation(root, manifest, journal, evidence, selector, command_id, cwd, binary):
    safe_native_journal(journal, manifest)
    commands = validation_contract(manifest.get("validation"))
    matches = [r for r in commands if r["id"] == command_id]
    require(len(matches) == 1, "unknown reviewed validation command")
    command = matches[0]
    require(journal["phase"] == ("sampling-base" if command["stage"] == "base" else "sampling-final"),
            "validation requires the corresponding published deployment")
    selected = absolute_root(cwd)
    require(str(selected) in {manifest["sources"][key]["root"] for key in PINS}, "unprepared validation root")
    require(str(binary) == evidence["binary"]["path"], "wrong validation binary")
    environment = validation_environment(os.environ)
    environment["PWD"] = str(selected)
    checks = maintenance_checks(manifest, evidence, command["stage"], selector, journal)
    key_material = comparison_key(root, manifest)
    binding = validation_binding(checks, environment, evidence["binary"], key_material)
    key = command_id + ":" + str(selected)
    project = next(key for key in PINS if manifest["sources"][key]["root"] == str(selected))
    if project in manifest["requirements"].get("projects", {}):
        sampling_pair(manifest, project)
    record = {"status": "intent", "stage": command["stage"], "kind": command["kind"],
              "binding": binding, "commandSha256": sha(encoded(command)),
              "project": project, "root": str(selected), "baseCommit": manifest["sources"][project]["commit"],
              "comparisonKeyID": manifest["comparisonKey"]["id"],
              "executionEnvironmentFingerprint": evidence_fingerprint(key_material, "execution-environment", environment),
              "release": copy.deepcopy(manifest["freeze"]), "manifestSha256": journal["manifestSha256"]}
    journal.setdefault("validations", {})[key] = record
    atomic_private(root, "journal.json", encoded(journal))
    try:
        capture = command["kind"] in {"baseline-catalog", "post-catalog"}
        with owned_server(root, manifest, evidence, selected, environment, record) as server:
            if capture:
                record["catalog"] = capture_catalog(root, manifest, project, server, record)
            else:
                argv = [str(server["artifact"]), *(server["endpoint"] if arg == "{server}" else arg for arg in command["argv"])]
                record["argvSha256"] = sha(encoded(argv))
                result = subprocess.run(argv, cwd=selected, env=server["environment"], timeout=600, check=False)
                record["returncode"] = result.returncode
                require(result.returncode == 0, "maintenance validation command failed; no acceptance recorded")
            require(maintenance_checks(manifest, evidence, command["stage"], selector, journal) == checks,
                    "deployment changed during maintenance validation")
            if capture:
                record["nativeContract"] = copy.deepcopy(NATIVE_SAMPLING)
                if command["stage"] == "base":
                    contract = manifest["requirements"].get("projects", {}).get(project, {})
                    if contract.get("sampling"):
                        check_catalog_projection(record["catalog"], contract["sampling"], key_material, project, require_reasoning=False)
                else:
                    record["baselineReceiptSha256"] = catalog_receipt(manifest, journal, project, "base")["receiptSha256"]
        record["status"] = "completed"
        safe_native_journal(journal, manifest)
        record["receiptSha256"] = receipt_sha(record)
    except BaseException:
        record["status"] = "failed"
        safe_native_journal(journal, manifest)
        atomic_private(root, "journal.json", encoded(journal))
        raise
    atomic_private(root, "journal.json", encoded(journal))


def operator(root, phase, *, validation_id=None, cwd=None, binary=None):
    require(phase == "validate" or all(value is None for value in (validation_id, cwd, binary)),
            "validation arguments are restricted to operator validate")
    if phase == "validate":
        require(validation_id and cwd and binary, "validation requires --check, --cwd and --binary")
    operator_confirmation(phase + " " + validation_id if phase == "validate" else phase)
    require(root == Path.home() / DURABLE and Path(__file__).resolve() == root / "operator.py",
            "operator must run from the durable host handoff")
    with locked(root):
        manifest = load_manifest(root)
        helper_seal = manifest.get("sealed")
        require(isinstance(helper_seal, dict) and helper_seal.get("helperSha256") == sha(Path(__file__).read_bytes()),
                "reviewed landed durable helper required")
        require(not manifest.get("blockers", ["unqualified"]), "source-qualified project closure required")
        evidence = evidence_for(root, phase, manifest)
        journal = decode(read_private(root, "journal.json")) if (root / "journal.json").exists() else {
            "schemaVersion": 1, "phase": "staged", "paths": {},
            "manifestSha256": sha(read_private(root, "manifest.json"))}
        require(journal.get("manifestSha256") == sha(read_private(root, "manifest.json")),
                "journal belongs to another handoff")
        safe_native_journal(journal, manifest)
        key_material = comparison_key(root, manifest)
        current = journal["phase"]
        selector = evidence["selector"]
        target = Path(selector["path"])
        require(target.is_absolute() and target.resolve() == target and target.is_file(),
                "actual unambiguous chezmoi selector config required")
        if phase in {"select", "deselect"}:
            expected = {"staged", "select-intent"} if phase == "select" else {
                "select-intent", "selected", "retire-intent", "globals-staged", "globals-ready", "sampling-base-intent",
                "sampling-base", "sampling-final-intent", "sampling-final", "accepted", "deselect-intent"}
            require(current in expected, "operator phase out of order")
            original = journal.get("selector")
            if original is None:
                require(phase == "select" and selector["preState"] in {"absent", "false"}, "v1 selector preimage required")
                original = journal["selector"] = selector
            require(selector["path"] == original["path"], "effective selector path changed")
            image, data = inspect(target)
            require(image["type"] == "file" and image["mode"] == original["mode"], "selector type/mode changed")
            pre, post = (original["preState"], "true") if phase == "select" else ("true", original["preState"])
            try:
                replacement = selector_edit(data, pre, post)
            except Stop:
                require((current == phase + "-intent" or phase == "deselect" and current == "select-intent")
                        and selector_edit(data, post, post) == data,
                        "selector conflict; partial journal retained")
                replacement = data
            if phase == "select" and current == "staged":
                require(image["sha256"] == original["preSha256"] and sha(replacement) == original["postSha256"],
                        "reviewed selector pre/postimage mismatch")
                capture_global_preimages(root, manifest, journal, evidence, Path.home())
            journal["phase"] = phase + "-intent"
            atomic_private(root, "journal.json", encoded(journal))
            publish_image(target, image, {"type": "file", "mode": image["mode"], "sha256": sha(replacement)}, replacement)
            journal["phase"] = "selected" if phase == "select" else "selector-restored"
        elif phase == "retire-globals":
            require(current in {"selected", "retire-intent"}, "select before one-time global retirements")
            selector_edit(target.read_bytes(), "true", "true")
            journal["phase"] = "retire-intent"
            atomic_private(root, "journal.json", encoded(journal))
            global_retirements(root, manifest, journal, home=Path.home())
            stage_global_images(root, manifest, journal, evidence, Path.home())
            journal["phase"] = "globals-staged"
        elif phase == "confirm-globals":
            require(current in {"globals-staged", "globals-ready"}, "stage exact global targets before confirming external apply")
            selector_edit(target.read_bytes(), "true", "true")
            confirm_global_images(root, manifest, journal, Path.home())
            journal["phase"] = "globals-ready"
        elif phase == "sampling-base":
            require(current in {"globals-ready", "sampling-base-intent"}, "global publication must precede the one-time sampling window")
            bindings = shared_source_bindings(manifest, evidence)
            require("sourcePublications" not in journal or journal["sourcePublications"] == bindings,
                    "shared-source publication bindings changed")
            journal["sourcePublications"] = bindings
            journal["sourceRecoveryPlan"] = {project: {"migrationCommit": bindings[project]["commit"],
                "ownedImages": [{"path": row["path"], "migration": identity(row["post"]), "original": identity(row["pre"])}
                                for row in manifest["operations"] if row["source"] == project and row["post"]["type"] != "directory"]}
                for project in PINS}
            maintenance_checks(manifest, evidence, "final" if current == "globals-ready" else "current", target, journal)
            journal["phase"] = "sampling-base-intent"
            atomic_private(root, "journal.json", encoded(journal))
            sampling_transition(root, manifest, journal)
            journal["phase"] = "sampling-base"
        elif phase == "validate":
            run_validation(root, manifest, journal, evidence, target, validation_id, cwd, binary)
            return
        elif phase == "sampling-final":
            require(current in {"sampling-base", "sampling-final-intent"}, "capture baseline before restoring committed final sampling")
            require(shared_source_bindings(manifest, evidence) == journal["sourcePublications"], "shared-source publication bindings changed")
            environment = validation_environment(os.environ)
            if current == "sampling-base":
                checks = maintenance_checks(manifest, evidence, "base", target, journal)
                binding = validation_binding(checks, environment, evidence["binary"], key_material)
                require_validations(manifest, journal, "base", binding, environment, key_material)
                journal["baselineBinding"] = binding
            else:
                require(journal["finalizeEvidenceFingerprint"] == evidence_fingerprint(key_material, "finalization-window", read_private(root, "window.json"))
                        and journal["finalizeEnvironmentFingerprint"] == evidence_fingerprint(key_material, "finalization-environment", environment),
                        "finalization evidence/environment changed; preserve partial deployment")
                maintenance_checks(manifest, evidence, "current", target, journal)
                require_validations(manifest, journal, "base", journal["baselineBinding"], environment, key_material)
            interpretation = verify_sampling_receipts(manifest, journal, evidence, key_material)
            if current == "sampling-final-intent":
                require(interpretation == journal["samplingInterpretationSha256"], "sampling interpretation changed")
            journal["samplingInterpretationSha256"] = interpretation
            journal["phase"] = "sampling-final-intent"
            journal["finalizeEvidenceFingerprint"] = evidence_fingerprint(key_material, "finalization-window", read_private(root, "window.json"))
            journal["finalizeEnvironmentFingerprint"] = evidence_fingerprint(key_material, "finalization-environment", environment)
            atomic_private(root, "journal.json", encoded(journal))
            sampling_transition(root, manifest, journal, final=True)
            deployment_checks(manifest)
            journal["phase"] = "sampling-final"
        elif phase == "sampling-restore":
            require(current in {"selector-restored", "sampling-restore-intent", "sampling-restored"},
                    "restore selector and stop v2 writers before aborting sampling")
            journal["phase"] = "sampling-restore-intent"
            atomic_private(root, "journal.json", encoded(journal))
            sampling_transition(root, manifest, journal, final=True)
            journal["phase"] = "sampling-restored"
        elif phase == "recover-globals":
            require(current in {"selector-restored", "sampling-restored", "recover-intent", "restored"},
                    "selector must select v1 before global recovery")
            require(all(state == "final-done" for state in journal.get("sampling", {}).values()),
                    "restore the committed final sampling document before approved shared-source recovery")
            bindings = shared_source_bindings(manifest, evidence, recovery=True)
            for project, publication in journal.get("sourcePublications", {}).items():
                git(manifest["sources"][project]["root"], "merge-base", "--is-ancestor",
                    publication["commit"], bindings[project]["commit"])
            journal["sourceRecovery"] = {project: {"commit": bindings[project]["commit"],
                "migrationCommit": journal.get("sourcePublications", {}).get(project, {}).get("commit"),
                "ownedPaths": [row["path"] for row in manifest["operations"] if row["source"] == project
                               and row["post"]["type"] != "directory"]} for project in PINS}
            journal["phase"] = "recover-intent"
            atomic_private(root, "journal.json", encoded(journal))
            global_retirements(root, manifest, journal, home=Path.home(), reverse=True)
            restore_global_images(root, manifest, journal, Path.home())
            for name, row in journal["globalFiles"].items():
                if name not in manifest["retirements"]["unselected"] and row["pre"]["type"] == "file":
                    require(rendered_global(manifest, evidence, Path.home(), name) == base64.b64decode(row["preBytes"]),
                            "inverse source render differs from the qualified original; reconcile before automation")
            journal["phase"] = "restored"
        else:
            require(phase == "accept" and current in {"sampling-final", "accepted"}, "restore committed final source before maintenance acceptance")
            require(shared_source_bindings(manifest, evidence) == journal["sourcePublications"], "shared-source publication bindings changed")
            checks = maintenance_checks(manifest, evidence, "final", target, journal)
            environment = validation_environment(os.environ)
            require_validations(manifest, journal, "final", validation_binding(
                checks, environment, evidence["binary"], key_material), environment, key_material)
            require_validations(manifest, journal, "base", journal["baselineBinding"], environment, key_material)
            require(verify_sampling_receipts(manifest, journal, evidence, key_material, post=True) == journal["samplingInterpretationSha256"],
                    "sampling interpretation changed after finalization")
            binary = evidence["binary"]
            receipt = {"schemaVersion": 1, "format": "one-time-macos-maintenance-acceptance", "manifestSha256": sha(read_private(root, "manifest.json")),
                       "binary": binary, "checks": checks,
                       "sourcePublications": journal["sourcePublications"],
                       "helperSha256": manifest["sealed"]["helperSha256"],
                       "validationReceiptsSha256": sha(encoded(journal["validations"]))}
            journal["phase"] = "accepted"
            atomic_private(root, "journal.json", encoded(journal))
            atomic_private(root, "maintenance-acceptance.json", encoded(receipt))
            return
        atomic_private(root, "journal.json", encoded(journal))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("prepare")
    stage.add_argument("--spec", required=True)
    stage.add_argument("--output", required=True)
    verify = commands.add_parser("check")
    verify.add_argument("--handoff", required=True)
    durable = commands.add_parser("seal")
    durable.add_argument("--handoff", required=True)
    durable.add_argument("--landing-root", required=True)
    durable.add_argument("--reviewed", required=True)
    durable.add_argument("--landed", required=True)
    window = commands.add_parser("operator")
    window.add_argument("phase", choices=GATES)
    window.add_argument("--check", dest="validation_id")
    window.add_argument("--cwd")
    window.add_argument("--binary")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            specification = Path(args.spec)
            spec = decode(read_private(private_root(specification.parent), specification.name))
            manifest = prepare(spec, args.output)
            require(not manifest["blockers"], "source closure blocked: " + "; ".join(manifest["blockers"]))
            require(all(manifest["sourceReady"].values()), "AT-generated-consumer-ownership-unresolved: inert plans saved, publication not ready")
            print("inert shared-source publication plans saved; independent repository approvals and maintenance remain pending")
        elif args.command == "check":
            manifest = check(private_root(args.handoff))
            require(not manifest["blockers"], "source closure blocked: " + "; ".join(manifest["blockers"]))
            require(not publication_blockers(manifest["operations"]), "AT-generated-consumer-ownership-unresolved: publication not ready")
            print("inert source inputs unchanged; independent publication and runtime evidence remain pending")
        elif args.command == "seal":
            seal(private_root(args.handoff), args.landing_root, args.reviewed, args.landed,
                 Path.home() / DURABLE)
            print("durable inert source handoff saved; publication and maintenance prerequisites remain pending")
        elif args.command == "operator":
            operator(private_root(Path.home() / DURABLE), args.phase, validation_id=args.validation_id,
                     cwd=args.cwd, binary=args.binary)
            print("operator phase recorded: " + args.phase)
        return 0
    except Stop as exc:
        print("STOP: " + str(exc) + "; preserve private handoff/journal", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print("STOP: cutover prerequisite/conflict; no success claimed; preserve private handoff/journal", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
