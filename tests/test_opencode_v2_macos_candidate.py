import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
PACKET = ROOT / "configs/opencode-v2/macos-2.4.5"
MAIN = "c145e24095d06a397e6a596d24cbc981ebb7372e"
PLUGIN = "b14feacf48dcf6abbc1ef37fadd6185866adc35d"
GLOBAL = "private_dot_config/opencode/opencode.jsonc"
PROJECT = ".opencode/opencode.jsonc"
PROFILE = "private_dot_config/opencode/opencode-profile.sh"
COMPOSER = "private_dot_config/opencode/opencode-sync-workspace-overrides.sh"
CONTRACT = "configs/opencode-v2/source/consumer-contract.jsonc"
PREPARATION = "configs/opencode-v2/source/preparation.jsonc"
SUBSET = "configs/opencode-v2/prepared/metadata/subset-manifest.json"
LAUNCHERS = ("bin/executable_opencode-plannotator.tmpl",
             "bin/executable_opencode-plannotator-custom.tmpl")
PROFILE_NAMES = ("defaults", "chatgpt", "anthropic-api", "api-fallback")
PINS = {
    GLOBAL: "1bceb0c3b4ede57c43c15906c5c21f7a0ff4fad737cca7d7575b13030aeac90d",
    PROJECT: "6a4f101f255b21fe91ceba169d6d134617996ed8c2579ab7d39665087ed672eb",
    PROFILE: "43268b47b638fbeb2b65223c1f25552879c00e4c24376e8fc68e3aaf2c64ef75",
    COMPOSER: "71db32cdb622ac39f41959d8a2bf209b9e8a67421fd43dfabba0e18d1c7f1d11",
    **{f"private_dot_config/opencode/profiles/{name}/opencode.jsonc":
       "3a1689520689222b217d5107e8e7becc3fbbd2aae41dc086435cd6a941b650c1"
       for name in PROFILE_NAMES},
    **{name: "7c376b8afbdb1633d276d1ad4e5085ec9000656bd31e7ac20737879c52fc172b"
       for name in LAUNCHERS},
    "private_dot_config/opencode/agents/plan-reviewer.md":
        "9a5d4d3e50394631ec6bd18597b6d85576953c5d5aa9ea1de3d197e1dc53ca20",
    CONTRACT: "e4ad61fd61a6b54fc7058665989fa7dd9cdeb86271959b7c9e3d5daebc798f57",
    PREPARATION: "e607e8f3deddecaf7a73f0e49a9ccd7fdeeff7c27090d78302dd55887df336f0",
    SUBSET: "394d5ce6a2f6bb0ba5db209a38211a398894cbacc2d22fb58c3fcd605ea15664",
}
REQUIRED = {"plan", "plan-GPT-xhigh", "build", "agent-engineer", "special-builder",
            "plan-reviewer", "beads-issue-author", "beads-backlog-manager",
            "dotfiles-reviewer", "Plan-Trial"}
BASH = shutil.which("bash")
GIT = shutil.which("git")


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def blob(payload):
    return hashlib.sha1(b"blob " + str(len(payload)).encode() + b"\0" + payload).hexdigest()


def raw(packet, original):
    return packet / "source-inputs" / (original + ".source")


def no_links(file_path):
    for part in (file_path, *file_path.parents):
        if part.is_symlink():
            raise ValueError("symlink")


def check_packet(packet, manifest=None):
    no_links(packet)
    manifest_path = packet / "input-manifest.json"
    no_links(manifest_path)
    if manifest is None:
        manifest = json.loads(manifest_path.read_bytes())
    if manifest["mainCommit"] != MAIN or manifest["pluginCommit"] != PLUGIN:
        raise ValueError("frozen commit")
    if manifest["release"] != "2.4.5" or manifest["operationalAggregate"] != "withheld":
        raise ValueError("release/aggregate")
    for field in ("operationalReady", "activationAllowed", "registrationAllowed", "integrated"):
        if manifest[field] is not False:
            raise ValueError("premature readiness")
    reference_bytes = json.dumps(manifest["references"], sort_keys=True,
                                 separators=(",", ":")).encode()
    if sha(reference_bytes) != "c6e9b0a1db8202412f90e817c13e817104cd6f266da2b6cced9f9da6d51cf685":
        raise ValueError("immutable reference metadata")
    rows = manifest["copiedInputs"]
    names = [row["path"] for row in rows]
    if len(names) != len(set(names)) or set(names) != set(PINS):
        raise ValueError("fixed allowlist")
    if manifest["copiedInputCount"] != 14 or manifest["copiedInputLimit"] != 24:
        raise ValueError("bounded count")
    expected = {name + ".source" for name in PINS}
    source = packet / "source-inputs"
    no_links(source)
    found = set()
    for directory, folders, files in os.walk(source, followlinks=False):
        for name in (*folders, *files):
            file_path = Path(directory) / name
            no_links(file_path)
            if name in files:
                found.add(file_path.relative_to(source).as_posix())
    if found != expected:
        raise ValueError("unexpected or missing source input")
    for row in rows:
        name = row["path"]
        parts = PurePosixPath(name).parts
        if (name.startswith("/") or "\\" in name or ":" in name or
                any(part in (".", "..") for part in parts)):
            raise ValueError("path")
        file_path = raw(packet, name)
        no_links(file_path)
        mode = file_path.stat().st_mode
        if not stat.S_ISREG(mode) or mode & 0o111:
            raise ValueError("inert regular source required")
        data = file_path.read_bytes()
        if row["commit"] != MAIN or sha(data) != PINS[name] or row["sha256"] != PINS[name]:
            raise ValueError("immutable source: " + name)
        if blob(data) != row["blob"]:
            raise ValueError("Git blob: " + name)
    return manifest


def parse_jsonc(payload):
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/|.', payload,
                        flags=re.DOTALL)
    clean = "".join(token if not token.startswith(("//", "/*")) else " " for token in tokens)
    clean = re.sub(r'"(?:\\.|[^"\\])*"|,\s*(?=[}\]])',
                   lambda match: match[0] if match[0].startswith('"') else "", clean)
    return json.loads(clean)


def put(file_path, value):
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(value if isinstance(value, bytes) else
                          (json.dumps(value) + "\n").encode())


class PacketIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.manifest = check_packet(PACKET)

    def fixture(self):
        temporary = tempfile.TemporaryDirectory(prefix="macos-packet-")
        self.addCleanup(temporary.cleanup)
        target = Path(temporary.name).resolve() / "packet"
        shutil.copytree(PACKET / "source-inputs", target / "source-inputs")
        put(target / "input-manifest.json", self.manifest)
        return target

    def test_exact_allowlist_raw_bytes_and_independent_commit_pins(self):
        self.assertEqual(len(self.manifest["copiedInputs"]), 14)
        check_packet(PACKET)

    def test_source_and_self_consistent_manifest_tamper_are_rejected(self):
        fixture = self.fixture()
        data = raw(fixture, GLOBAL).read_bytes() + b"\n"
        put(raw(fixture, GLOBAL), data)
        changed = copy.deepcopy(self.manifest)
        row = next(row for row in changed["copiedInputs"] if row["path"] == GLOBAL)
        row.update(sha256=sha(data), blob=blob(data))
        with self.assertRaisesRegex(ValueError, "immutable source"):
            check_packet(fixture, changed)

    def test_reference_mutation_and_premature_aggregate_flags_fail(self):
        changed = copy.deepcopy(self.manifest)
        changed["references"][0]["blob"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "reference metadata"):
            check_packet(PACKET, changed)
        for field in ("operationalReady", "activationAllowed", "registrationAllowed", "integrated"):
            changed = copy.deepcopy(self.manifest)
            changed[field] = True
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "premature readiness"):
                check_packet(PACKET, changed)
        changed = copy.deepcopy(self.manifest)
        changed["operationalAggregate"] = "ready"
        with self.assertRaisesRegex(ValueError, "aggregate"):
            check_packet(PACKET, changed)

    def test_wrong_commit_duplicates_traversal_drives_and_case_aliases_fail(self):
        for name in ("../outside", "/outside", "C:/outside", "a\\outside", GLOBAL.upper()):
            changed = copy.deepcopy(self.manifest)
            changed["copiedInputs"][0]["path"] = name
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "allowlist"):
                check_packet(PACKET, changed)
        changed = copy.deepcopy(self.manifest)
        changed["copiedInputs"].append(changed["copiedInputs"][0])
        with self.assertRaisesRegex(ValueError, "allowlist"):
            check_packet(PACKET, changed)
        for field in ("mainCommit", "pluginCommit"):
            changed = copy.deepcopy(self.manifest)
            changed[field] = "0" * 40
            with self.assertRaisesRegex(ValueError, "frozen commit"):
                check_packet(PACKET, changed)

    def test_unexpected_missing_and_executable_inputs_fail(self):
        fixture = self.fixture()
        extra = fixture / "source-inputs/opencode.jsonc"
        put(extra, {})
        with self.assertRaisesRegex(ValueError, "unexpected"):
            check_packet(fixture)
        extra.unlink()
        raw(fixture, GLOBAL).chmod(0o755)
        with self.assertRaisesRegex(ValueError, "inert"):
            check_packet(fixture)
        raw(fixture, GLOBAL).unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            check_packet(fixture)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink support required")
    def test_links_ancestors_dangling_links_reject_before_target_reads(self):
        fixture = self.fixture()
        target = fixture.parent / "outside"
        put(target, b"outside sentinel")
        source = raw(fixture, GLOBAL)
        source.unlink()
        source.symlink_to(target)
        original = Path.read_bytes

        def guarded(file_path):
            if file_path == target or file_path == source:
                raise AssertionError("link target must not be read")
            return original(file_path)

        with mock.patch.object(Path, "read_bytes", guarded):
            with self.assertRaisesRegex(ValueError, "symlink"):
                check_packet(fixture)
        source.unlink()
        source.symlink_to(fixture.parent / "missing")
        with self.assertRaisesRegex(ValueError, "symlink"):
            check_packet(fixture)
        alias = fixture.parent / "alias"
        alias.symlink_to(fixture, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            check_packet(alias)
        with self.assertRaisesRegex(ValueError, "symlink"):
            no_links(alias / "child")

    def test_frozen_preparation_blocks_and_canonical_reference_closure(self):
        prep = json.loads(raw(PACKET, PREPARATION).read_bytes())
        subset = json.loads(raw(PACKET, SUBSET).read_bytes())
        self.assertFalse(prep["operationalReady"])
        self.assertFalse(subset["overallReady"])
        self.assertFalse(subset["overlaysAppliedToPayload"])
        self.assertIsNone(subset["actualProducingBuild"])
        self.assertEqual(len(subset["operationalRows"]), 15)
        self.assertTrue(all(row["status"] == "blocked" for row in subset["operationalRows"]))
        self.assertEqual(subset["operationalAggregate"]["status"], "withheld-aggregate")
        self.assertEqual({row["skill"] for row in subset["withheldDependencies"]},
                         {"plugin-developer", "prompt-evaluator"})
        self.assertEqual(len(subset["files"]), 14)
        self.assertEqual(subset["selectedBundleFiles"],
                         {"prompt-engineer": 4, "prompt-optimizer": 3,
                          "skill-creator": 3, "skill-reviewer": 2})
        self.assertEqual(self.manifest["closure"]["canonicalOwner"],
                         "agentic-tooling@81d4b66457e8d2b5628904c043dacd9d33a5c66e")
        self.assertFalse(self.manifest["closure"]["v1FallbackAllowed"])
        self.assertNotEqual(next(row["digest"] for row in prep["overlayInputs"]
                                 if row["path"] == GLOBAL), PINS[GLOBAL])
        self.assertNotEqual(next(row["digest"] for row in prep["overlayInputs"]
                                 if row["path"] == COMPOSER), PINS[COMPOSER])

    def test_pinned_references_preserve_plugin_source_and_main_only_ownership(self):
        references = {row["path"]: row for row in self.manifest["references"]}
        self.assertEqual(len(references), 13)
        self.assertEqual(len(self.manifest["references"]), 13)
        expected = {
            "private_dot_config/opencode/compat/agent-attestation/sources.mjs":
                (PLUGIN, "5f3459ce6a3729b1f9cf7fc15efb9747040e04d5fd9fd5ab1715aded24ade2ff"),
            "private_dot_config/agent-of-empires/modify_config.toml":
                (MAIN, "d219347ea9591b1590a15a92e58faa68e6ded8dc82f16fd58df332e83752fa3f"),
            "bin/executable_ai-wt.tmpl":
                (MAIN, "4cc367904211b5e4ed16890a1e4ef35056be471109c8a6a289eb3f7f780068eb"),
            "private_dot_config/opencode/agents/beads-issue-author.md":
                (MAIN, "8bd8644b7d629a86169d865e567905149dcbca46a698b8c6358d738bb2661dcf"),
            ".opencode/agents/beads-backlog-manager.md":
                (MAIN, "15a8e62e4e1f632ae7fbf0b369a3da5cd959d7ba2526be617e4865b46633d1b2"),
            ".opencode/agents/dotfiles-reviewer.md":
                (MAIN, "ab2e67a1723236b06d9463964c80b4c5fc8bd063a8ba789f26cb750b35f37c65"),
        }
        for name, (commit, digest) in expected.items():
            self.assertEqual(references[name]["commit"], commit)
            self.assertEqual(references[name]["sha256"], digest)
        for row in references.values():
            self.assertRegex(row["blob"], r"^[a-f0-9]{40}$")
            self.assertRegex(row["sha256"], r"^[a-f0-9]{64}$")
            self.assertIn(row["commit"], (MAIN, PLUGIN))

    def test_required_rows_remain_blocked_with_specific_owner_and_evidence(self):
        matrix = json.loads((PACKET / "operational-matrix.json").read_bytes())
        self.assertEqual(matrix["candidateStatus"], "NOT READY")
        self.assertFalse(matrix["operationalReady"])
        self.assertFalse(matrix["activationAllowed"])
        self.assertFalse(matrix["integrated"])
        self.assertEqual(matrix["operationalAggregate"], "withheld")
        self.assertEqual(set(matrix["requiredIdentities"]), REQUIRED)
        rows = {row["id"]: row for row in matrix["rows"]}
        self.assertEqual(set(rows), REQUIRED)
        self.assertEqual(len(matrix["rows"]), 10)
        for row in rows.values():
            self.assertIs(row["required"], True)
            self.assertEqual(row["status"], "blocked")
            self.assertIs(row["sourceQualified"], True)
            self.assertIs(row["syntheticCompositionQualified"], True)
            self.assertIs(row["runtimeVerified"], False)
            self.assertIn("effective-policy", row["blockers"])
            for field in ("owner", "source", "representation", "model", "effort", "sampling",
                          "ruleIntent", "delegation", "child", "skills", "provenance",
                          "evidence", "blockers"):
                self.assertTrue(row[field], (row["id"], field))
        self.assertEqual(rows["plan-reviewer"]["model"], "openai/gpt-6-astra")
        self.assertEqual(rows["beads-issue-author"]["model"], "opencode-go/qwen3.7-plus")
        self.assertEqual(rows["plan-GPT-xhigh"]["effort"], "xhigh")
        self.assertEqual(rows["plan"]["effort"], "high")
        self.assertEqual(rows["dotfiles-reviewer"]["model"], "claude-agent/claude-opus-5-5")
        self.assertEqual(rows["dotfiles-reviewer"]["variant"], "high")
        skills = rows["agent-engineer"]["skills"]
        self.assertCountEqual(skills["completeInactiveBundles"], [
            "prompt-engineer", "prompt-optimizer", "skill-creator", "skill-reviewer",
            "plugin-developer", "prompt-evaluator"])
        self.assertEqual(skills["withheld"], [])
        self.assertEqual(skills["nativeLivePromptfoo"], "unavailable-no-fallback")
        self.assertIs(skills["v1OrFragmentFallback"], False)
        qualification = matrix["consumerQualification"]
        self.assertEqual(qualification["ownerDeliveryCommit"],
                         "2b25ddf1fab5d056a6819af59d8ec5176b9cc90a")
        self.assertEqual(qualification["ownerManifestSha256"],
                         "acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872")
        self.assertEqual(qualification["generatorCommit"],
                         "e5c3140552da31b99e553acb0a49899a66c55d57")
        self.assertIn("22 byte-unchanged files", qualification["content"])
        self.assertIn("bundle-content hold closed", qualification["content"])
        self.assertIn("no SDK/legacy fallback or live PASS", qualification["nativeLivePromptfoo"])
        self.assertIn("all 15 owner operational rows blocked and aggregate withheld",
                      qualification["ownerReadiness"])
        self.assertIn("unverified", qualification["runtime"])
        self.assertIn("not assumed absent", qualification["runtime"])
        shared = matrix["sharedHostPrerequisites"]
        self.assertEqual({row["id"] for row in shared}, {"AT", "HL"})
        self.assertTrue(all(row["required"] and row["status"] == "blocked" for row in shared))
        pairs = matrix["sourcePairAssessment"]
        self.assertEqual(pairs["status"], "supported")
        self.assertIn("point-time", pairs["semantics"])
        self.assertIn("not request binding", pairs["semantics"])
        for evidence in ("four actual candidate-layout public-producer proofs", "both specialist IDs",
                         "ordinary and synthetic Claude Agent", "byte-identical temporary unmodified wrapper",
                         "real disposable Git canonical pairs"):
            self.assertIn(evidence, pairs["positivePreparedComposition"])
        for boundary in ("point-time observed primary definition only", "first-observation freeze",
                         "no ledger reenrichment"):
            self.assertIn(boundary, pairs["limits"])
        self.assertIn("remain unverified", pairs["gap"])
        self.assertIn("composed-profile-route", rows["agent-engineer"]["blockers"])
        self.assertIn("composed-profile-route", rows["special-builder"]["blockers"])
        self.assertIn("enabled-review-loop", rows["dotfiles-reviewer"]["blockers"])
        self.assertIn("Required enabled dotfiles/homelab review-loop verification remains unverified and unwaived",
                      matrix["exitLimits"])

    def test_source_policy_provider_limits_and_default_only_trial_are_independent(self):
        global_cfg = parse_jsonc(raw(PACKET, GLOBAL).read_text())
        project_cfg = parse_jsonc(raw(PACKET, PROJECT).read_text())
        ext = global_cfg["permission"]["external_directory"]
        self.assertEqual(next(iter(ext.items())), ("*", "ask"))
        self.assertEqual(ext["~/Documents/development/**"], "allow")
        self.assertEqual(list(ext)[-1], "~/.1password/**")
        self.assertEqual(ext["~/.1password/**"], "deny")
        self.assertEqual(global_cfg["permission"]["read"]["*.env.example"], "allow")
        models = global_cfg["provider"]["opencode-go"]["models"]
        self.assertEqual(set(models), {"deepseek-v4-pro", "deepseek-v4.1-flash", "qwen3.7-plus",
                                      "kimi-k3", "glm-5.3", "glm-5.3-flash"})
        self.assertTrue(all(model["limit"] == {"context": 200000, "output": 65536}
                            for model in models.values()))
        self.assertEqual(project_cfg["agent"]["plan"]["permission"]["task"],
                         {"*": "deny", "dotfiles-reviewer": "allow"})
        self.assertIn("Plan-Trial", project_cfg["plugin"][0][1]["planningAgents"])
        self.assertNotIn("Plan-Trial", global_cfg["plugin"][3][1]["planningAgents"])


class PublicReadinessRecordTests(unittest.TestCase):
    def setUp(self):
        no_links(PACKET / "artifact-readiness.json")
        no_links(PACKET / "plugin-client-matrix.json")
        self.artifacts = json.loads((PACKET / "artifact-readiness.json").read_bytes())
        self.plugins = json.loads((PACKET / "plugin-client-matrix.json").read_bytes())

    def assert_inert(self, record):
        for field in ("active", "runnable", "operationalReady", "activation", "activationAllowed"):
            self.assertIs(record.get(field, False), False, field)
        self.assertEqual(record.get("operationalAggregate", "withheld"), "withheld")
        for field in ("plugins", "agent", "agents", "provider", "providers", "mcp"):
            self.assertNotIn(field, record)

    def assert_artifact_record(self, record):
        self.assert_inert(record)
        self.assertIs(record["operationalReady"], False)
        self.assertIs(record["activation"], False)
        self.assertEqual(record["issue"], "dots-366p")
        self.assertEqual(record["scope"], "public-artifact-retention-only")
        self.assertEqual(record["platform"], "darwin-arm64")
        self.assertEqual(record["status"], "retained-and-verified")
        tap = "0a387923d61aaa6a18955425fd1a11328cf30c83"
        self.assertEqual(record["tapRevision"], tap)
        self.assertEqual(record["v2SourceRevision"], "891bb1ba27226896e237752663fa4d9e5067ed1d")
        self.assertEqual(record["v2SourceRevisionVerification"],
                         "approved-plan-reference-only-not-independently-verified")
        retention = record["retention"]
        self.assertEqual(retention["locationClass"],
                         "owned-private-quarantine-outside-git-and-disposable-caches")
        self.assertEqual((retention["directoryMode"], retention["fileMode"]), ("0700", "0600"))
        self.assertEqual(retention["preexistingDirectoryPolicy"], "refuse-collision")
        self.assertEqual(retention["preexistingFilePolicy"], "exclusive-create-no-symlink-follow")
        for field in ("privateConfigurationStateOrCredentialsRead", "archiveExtraction",
                      "archiveOrPackageExecution", "installation",
                      "inheritedAuthenticationProxyOrClientConfiguration"):
            self.assertIs(retention[field], False, field)
        pins = {
            "v2-candidate": (
                "2.4.5", "opencode-v2.rb", 1128,
                "c64c5bf107e673b8aafc41d8b8db8fdb6c5983cf07f3366bdef15f426d63b2c1",
                "https://opencode.ai/files/bin/2.4.5/opencode-darwin-arm64.zip", 117406524,
                "97077ee772f5ec5f6a5ab9c8365b1022c3fe83368f4aec83d38eb544dfb3400e"),
            "v1-recovery-runtime": (
                "1.19.6", "opencode.rb", 1483,
                "de083c64cb07e3719f53c3d4b72379b5badd59f744438d3e0a118c294fd92659",
                "https://github.com/anomalyco/opencode/releases/download/v1.19.6/opencode-darwin-arm64.zip",
                64493115, "c0be3f34dde2fdcb31b25120f303c6ed5b69b828f16e5e0fbecff21a882adda1"),
        }
        self.assertEqual(len(record["artifacts"]), 2)
        self.assertEqual({row["role"] for row in record["artifacts"]}, set(pins))
        for row in record["artifacts"]:
            version, formula_name, formula_size, formula_hash, url, size, digest = pins[row["role"]]
            self.assertEqual(row["version"], version)
            formula, archive = row["formula"], row["archive"]
            formula_url = f"https://raw.githubusercontent.com/anomalyco/homebrew-tap/{tap}/{formula_name}"
            self.assertEqual(formula["filename"], formula_name)
            self.assertEqual(formula["sourceUrl"], formula_url)
            self.assertEqual(formula["actualUrl"], formula_url)
            self.assertEqual((formula["bytes"], formula["sha256"]), (formula_size, formula_hash))
            self.assertEqual(formula["checksumBasis"], "computed-from-retained-public-formula")
            for field in ("retained", "declaredVersionVerified", "declaredArm64UrlAndChecksumVerified"):
                self.assertIs(formula[field], True, field)
            self.assertEqual(archive["filename"], f"opencode-{version}-darwin-arm64.zip")
            self.assertEqual(archive["sourceUrl"], url)
            self.assertEqual(archive["bytes"], size)
            self.assertEqual(archive["expectedSha256"], digest)
            self.assertEqual(archive["sha256"], digest)
            for field in ("retained", "checksumVerified", "zipMagicVerified"):
                self.assertIs(archive[field], True, field)
            self.assertIs(archive["zipInventoryInspected"], False)
            if row["role"] == "v2-candidate":
                self.assertEqual(archive["actualUrl"], url)
            else:
                self.assertEqual(archive["actualUrlWithoutTemporarySignedQuery"],
                                 "https://release-assets.githubusercontent.com/github-production-release-asset/"
                                 "975734319/4334c9b3-0414-4137-8aec-a80504580ebf")
                self.assertIs(archive["fullActualUrlRecordedInPrivateReceipt"], True)
        rollback = record["rollbackReadiness"]
        self.assertEqual(rollback["status"], "unverified-later-separately-approved-execution")
        self.assertIs(rollback["runtimeArchivesEstablishFullKegBackup"], False)
        gaps = " ".join(rollback["remainingGaps"])
        for limit in ("Complete v1 keg", "Private configuration", "v2-written state is not asserted",
                      "explicit user acceptance", "separately approved execution"):
            self.assertIn(limit, gaps)
        for field in ("enabledDotfilesReviewLoopTests", "enabledHomelabReviewLoopTests"):
            self.assertEqual(record["otherRequiredGates"][field], "unverified-and-unwaived")
        self.assertEqual(record["otherRequiredGates"]["effectiveRuntimePolicy"],
                         "unverified-later-operational-evidence")

    def assert_plugin_record(self, record):
        self.assert_inert(record)
        self.assertIs(record["active"], False)
        self.assertIs(record["runnable"], False)
        self.assertEqual(record["kind"], "inactive-public-declared-plugin-client-readiness-record")
        self.assertEqual(record["readiness"], "incomplete-blocked")
        self.assertEqual(record["sources"]["main_commit"], MAIN)
        self.assertEqual(record["sources"]["plugin_commit"], PLUGIN)
        host = record["host"]
        self.assertEqual((host["version"], host["commit"], host["platform"], host["channel"]),
                         ("2.4.5", "891bb1ba27226896e237752663fa4d9e5067ed1d",
                          "macos-arm64", "anomalyco/tap/opencode-v2"))
        pins = {"@tarquinen/opencode-dcp": "3.2.2", "@slkiser/opencode-quota": "6.3.0",
                "@plannotator/opencode": "0.29.20", "cc-safety-net": "2.9.1",
                "envsitter-guard": "0.1.1", "@mohak34/opencode-notifier": "1.3.3"}
        packages = {row["package"]: row for row in record["initial_packages"]}
        self.assertEqual(len(record["initial_packages"]), 6)
        self.assertEqual(set(packages), set(pins))
        for name, version in pins.items():
            row = packages[name]
            self.assertEqual(row["version"], version)
            self.assertEqual(row["initial_spec"], f"{name}@{version}")
            registry = "https://registry.npmjs.org/" + name.replace("/", "%2F") + "/" + version
            self.assertIn(registry, row["evidence"])
            self.assertTrue(row["own_wiring"].startswith(("blocked-", "pending-")))
        pair = packages["@plannotator/opencode"]["cli_pair"]
        self.assertEqual((pair["name"], pair["version"], pair["release_tag"]),
                         ("plannotator", "0.29.20", "v0.29.20"))
        self.assertEqual(pair["url"], "https://github.com/backnotprop/plannotator/releases/download/"
                         "v0.29.20/plannotator-darwin-arm64")
        self.assertEqual(pair["declared_sha256"],
                         "0df1f297454b48a6d7418ef976359a49171335625ff4f4d173d4c72720ec99e6")
        self.assertIs(pair["immutable_release"], True)
        self.assertIs(pair["retained_or_executed_here"], False)
        adapters = {row["package_id"]: row for row in record["local_adapter_records"]}
        self.assertEqual(set(adapters), {"dotfiles-agent-identity-compat",
                         "dotfiles-agent-attestation-compat", "dotfiles-websearch-cited-compat",
                         "dotfiles-permission-capture-compat", "review-loop-v2", "dcp-output-compat"})
        self.assertEqual(len(record["local_adapter_records"]), 6)
        for row in adapters.values():
            self.assertIs(row["options_record"]["enabled"], False)
        search = adapters["dotfiles-websearch-cited-compat"]
        self.assertIs(search["options_record_complete"], False)
        self.assertEqual([(row["id"], row["transport"], row["model"])
                          for row in search["selected_order"]],
                         [("openai", "openai", "gpt-6-luna"),
                          ("anthropic-api", "anthropic", "claude-haiku-4-5")])
        self.assertIn("OpenAI OAuth/login", search["selected_order"][0]["credential_policy"])
        self.assertIn("ANTHROPIC_API_KEY", search["selected_order"][1]["credential_policy"])
        self.assertIn("no borrowed Claude Agent grant", search["excluded_middle_route"])
        self.assertIn("No Anthropic OAuth/key middle selection", search["excluded_middle_route"])
        self.assertEqual(record["claude_route"]["selected"], "first-party claude-agent")
        self.assertIsNone(record["claude_route"]["separate_npm_registration"])
        self.assertIsNone(record["claude_route"]["model_ids"])
        retirements = record["future_retirements"]
        self.assertEqual(len(retirements), 7)
        self.assertEqual({row["identity"] for row in retirements}, {
            "@franlol/opencode-md-table-formatter",
            "private_dot_config/opencode/plugins/opencode-quota-anthropic-compat.js",
            "private_dot_config/opencode/plugins/opencode-feature-ci-reminder.js",
            ".opencode/plugins/editor-markdownlint-suppress.js", ".opencode/plugins/event-tap.js",
            "agentic-tooling planning-guard plugin", "homelab bridge-path guard"})
        for row in retirements:
            self.assertIn(row["state"], ("future-only", "future-only-owner-path-unresolved",
                                         "future-only-original-source-known"))
            self.assertTrue(row["retained_responsibility"])
        questions = {row["id"]: row for row in record["remaining_questions"]}
        for identity in ("DF319", "HLunshare"):
            self.assertEqual(questions[identity]["status"], "blocked-unverified-unwaived")
        order = " ".join(record["activation_order_record"])
        self.assertIn("separately approved cutover", order)
        self.assertIn("Reconcile existing pending review gates", order)
        self.assertIn("before enabling", order)
        self.assertIn("unwaived consumer gates", order)
        self.assertEqual(record["client_ownership"]["target"], "~/.config/opencode/cli.json")
        notifications = record["client_ownership"]["notifier_duplicate_control"]
        self.assertEqual(notifications["upstream_reference_only_directive"], "-opencode.notifications")
        self.assertIs(notifications["operational_config_approved"], False)

    def test_public_retention_declarations_not_private_availability_or_rollback(self):
        self.assert_artifact_record(self.artifacts)

    def test_public_plugin_pins_and_inactive_future_only_wiring(self):
        self.assert_plugin_record(self.plugins)

    def test_loaded_metadata_validation_requires_no_filesystem_or_process_evidence(self):
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("unexpected read")), \
                mock.patch.object(subprocess, "run", side_effect=AssertionError("unexpected process")):
            self.assert_artifact_record(copy.deepcopy(self.artifacts))
            self.assert_plugin_record(copy.deepcopy(self.plugins))

    def test_coordinated_artifact_version_checksum_and_size_substitution_fails(self):
        for index in (0, 1):
            for target in ("version", "archive-checksum", "formula-checksum", "bytes", "retained"):
                changed = copy.deepcopy(self.artifacts)
                row = changed["artifacts"][index]
                if target == "version":
                    row["version"] = "9.9.9"
                elif target == "archive-checksum":
                    row["archive"].update(expectedSha256="0" * 64, sha256="0" * 64)
                elif target == "formula-checksum":
                    row["formula"]["sha256"] = "0" * 64
                elif target == "bytes":
                    row["archive"]["bytes"] += 1
                else:
                    row["archive"]["retained"] = False
                with self.subTest(index=index, target=target), self.assertRaises(AssertionError):
                    self.assert_artifact_record(changed)
        changed = copy.deepcopy(self.artifacts)
        changed["tapRevision"] = "0" * 40
        for row in changed["artifacts"]:
            for key in ("sourceUrl", "actualUrl"):
                row["formula"][key] = row["formula"][key].replace(
                    "0a387923d61aaa6a18955425fd1a11328cf30c83", "0" * 40)
        with self.assertRaises(AssertionError):
            self.assert_artifact_record(changed)

    def test_coordinated_plugin_and_cli_version_substitution_fails(self):
        for index in range(6):
            changed = copy.deepcopy(self.plugins)
            row = changed["initial_packages"][index]
            row.update(version="9.9.9", initial_spec=row["package"] + "@9.9.9")
            if "cli_pair" in row:
                row["cli_pair"].update(version="9.9.9", release_tag="v9.9.9")
            with self.subTest(index=index), self.assertRaises(AssertionError):
                self.assert_plugin_record(changed)
        changed = copy.deepcopy(self.plugins)
        pair = next(row["cli_pair"] for row in changed["initial_packages"] if "cli_pair" in row)
        pair.update(version="9.9.9", release_tag="v9.9.9")
        with self.assertRaises(AssertionError):
            self.assert_plugin_record(changed)
        for field in ("main_commit", "plugin_commit"):
            changed = copy.deepcopy(self.plugins)
            changed["sources"][field] = "0" * 40
            with self.subTest(field=field), self.assertRaises(AssertionError):
                self.assert_plugin_record(changed)

    def test_readiness_override_and_lost_future_gates_fail(self):
        for original, validate, mutations in (
            (self.artifacts, self.assert_artifact_record, (
                lambda row: row.update(operationalReady=True, activation=True),
                lambda row: row["rollbackReadiness"].update(runtimeArchivesEstablishFullKegBackup=True),
                lambda row: row["retention"].update(privateConfigurationStateOrCredentialsRead=True),
                lambda row: row["otherRequiredGates"].update(enabledDotfilesReviewLoopTests="waived"),
                lambda row: row["otherRequiredGates"].update(enabledHomelabReviewLoopTests="passed"),
                lambda row: row["rollbackReadiness"].update(remainingGaps=[]),
                lambda row: row.update(agents={"build": {}}))),
            (self.plugins, self.assert_plugin_record, (
                lambda row: row.update(active=True, runnable=True, readiness="ready"),
                lambda row: row["local_adapter_records"][0]["options_record"].update(enabled=True),
                lambda row: row["future_retirements"][0].update(state="retired"),
                lambda row: row["future_retirements"].pop(),
                lambda row: row.update(activation_order_record=[]),
                lambda row: row["client_ownership"]["notifier_duplicate_control"].update(
                    operational_config_approved=True),
                lambda row: row.update(plugins=["@tarquinen/opencode-dcp@3.2.2"]))),
        ):
            for index, mutate in enumerate(mutations):
                changed = copy.deepcopy(original)
                mutate(changed)
                with self.subTest(record=validate.__name__, index=index), self.assertRaises(AssertionError):
                    validate(changed)

    def test_middle_search_route_or_borrowed_grant_substitution_fails(self):
        for target in ("middle-route", "borrowed-grant", "waived-review-loop"):
            changed = copy.deepcopy(self.plugins)
            search = next(row for row in changed["local_adapter_records"]
                          if row["package_id"] == "dotfiles-websearch-cited-compat")
            if target == "middle-route":
                search["selected_order"].insert(1, {"id": "anthropic-oauth", "transport": "anthropic",
                                                     "model": "claude-haiku-4-5"})
            elif target == "borrowed-grant":
                search["selected_order"][1]["credential_policy"] = "Borrow Claude Agent grant"
            else:
                next(row for row in changed["remaining_questions"] if row["id"] == "DF319")["status"] = "waived"
            with self.subTest(target=target), self.assertRaises(AssertionError):
                self.assert_plugin_record(changed)


class PackageObservationAndRecoveryBoundaryTests(unittest.TestCase):
    def setUp(self):
        observation = PACKET / "installed-package-observation.json"
        runbook = ROOT / "docs/automation/opencode-v2-macos-cutover.md"
        no_links(observation)
        no_links(runbook)
        self.observation = json.loads(observation.read_bytes())
        self.runbook = runbook.read_text(encoding="utf-8")

    def assert_observation(self, record):
        self.assertEqual(record["issue"], "dots-366p")
        self.assertEqual(record["scope"], "nonmutating macOS package metadata, not an installed-state backup")
        self.assertEqual(record["architecture"], "arm64")
        package = record["opencode"]
        self.assertEqual(package["commandPath"], "/opt/homebrew/bin/opencode")
        self.assertEqual(package["formula"], "anomalyco/tap/opencode")
        self.assertEqual((package["reportedVersion"], package["linkedKeg"]), ("1.19.6", "1.19.6"))
        self.assertIs(package["pinned"], True)
        self.assertIs(package["receiptPresent"], True)
        self.assertIs(package["kegPresent"], True)
        self.assertIs(package["backupCreated"], False)
        self.assertEqual(package["receiptDependencies"], [
            {"name": "pcre2", "version": "10.49", "direct": False},
            {"name": "ripgrep", "version": "15.2.0", "direct": True}])
        self.assertEqual(record["currentlyLinkedDependencies"], [
            {"name": "pcre2", "version": "10.49"}, {"name": "ripgrep", "version": "16.0.0"}])
        self.assertIs(record["operationalReady"], False)
        self.assertIs(record["activationAllowed"], False)
        limits = " ".join(record["limits"])
        for boundary in (
            "Receipt dependency versions and currently linked versions differ",
            "historical dependency-keg availability was not verified",
            "The complete OpenCode keg, dependency kegs, receipt and link arrangement have not been backed up or restored",
            "No live OpenCode config, state, database, credential or service files were inspected",
            "V2 was not installed or executed and the V1 pin was not changed",
        ):
            self.assertIn(boundary, limits)

    def assert_recovery_boundaries(self, text):
        heading = "## Future package, state and source recovery boundary"
        headings = list(re.finditer(rf"^{re.escape(heading)}[ \t]*\r?$",
                                    text, flags=re.MULTILINE))
        self.assertEqual(len(headings), 1)
        recovery = re.split(r"^##[ \t]+", text[headings[0].end():],
                            maxsplit=1, flags=re.MULTILINE)[0]
        normalized = " ".join(recovery.replace("**", "").replace("`", "").lower().split())
        for boundary in (
            "database initialization can apply forward migrations, including changes to existing records",
            "neither legacy config normalization nor a separate formula name guarantees isolation or that v1 can read v2-written state",
            "opencode_config_dir changes config only, not all application storage",
            "before any v2 process opens existing storage, stop the relevant clients/services and obtain a consistent private pre-v2 snapshot",
            "applicable configuration and persistent application boundaries, including sqlite wal/sidecars",
            "copying only a live opencode.db is not an established consistent backup procedure",
            "restored v1 omits later v2 sessions/history as the user accepted",
            "no reverse migration or lossless downgrade guarantee was established",
            "configuration-only source recovery commits tied to actual migration commits",
            "preserve unrelated product changes and refuse conflicting config edits",
            "v1 cannot resume against v2 project source",
            "restore selector before recovery/automation",
        ):
            self.assertIn(boundary, normalized)

    def test_public_package_observation_distinguishes_receipt_links_and_backup(self):
        self.assert_observation(self.observation)

    def test_package_observation_tamper_cannot_imply_backup_readiness_or_aligned_dependencies(self):
        mutations = (
            lambda row: row.update(architecture="x86_64"),
            lambda row: row["opencode"].update(reportedVersion="2.4.5", linkedKeg="2.4.5"),
            lambda row: row["opencode"].update(pinned=False),
            lambda row: row["opencode"].update(backupCreated=True),
            lambda row: row.update(operationalReady=True, activationAllowed=True),
            lambda row: row["opencode"]["receiptDependencies"][1].update(version="16.0.0"),
            lambda row: row["currentlyLinkedDependencies"][1].update(version="15.2.0"),
            lambda row: row.update(limits=[]),
        )
        for index, mutate in enumerate(mutations):
            changed = copy.deepcopy(self.observation)
            mutate(changed)
            with self.subTest(index=index), self.assertRaises(AssertionError):
                self.assert_observation(changed)

    def test_runbook_keeps_pre_v2_consistent_snapshot_and_explicit_loss_acceptance(self):
        self.assert_recovery_boundaries(self.runbook)

    def test_runbook_boundary_removal_or_reversal_fails(self):
        heading = "## Future package, state and source recovery boundary"
        for original, replacement in (
            (heading, ""),
            (heading, f"{heading}\n\n{heading}"),
            (heading, f"{heading}\n\n## Unrelated section"),
            ("apply forward migrations", "leave existing databases untouched"),
            ("Neither", "Both"),
            ("not all application storage", "all application storage"),
            ("Before any", "After a"),
            ("consistent private pre-v2", "best-effort post-v2"),
            ("including SQLite WAL/sidecars", "excluding SQLite WAL/sidecars"),
            ("as the user accepted", "without user acceptance"),
            ("guarantee was established", "guarantee is assumed"),
            ("configuration-only source recovery commits", "arbitrary source restoration"),
            ("refuse conflicting config edits", "overwrite conflicting config edits"),
            ("v1 cannot resume against v2 project source", "v1 may resume against v2 project source"),
            ("restore selector before recovery/automation", "leave the selector unchanged"),
        ):
            changed = self.runbook.replace(original, replacement)
            self.assertNotEqual(changed, self.runbook, original)
            with self.subTest(boundary=original), self.assertRaises(AssertionError):
                self.assert_recovery_boundaries(changed)


@unittest.skipUnless(BASH and GIT, "bash and git required for disposable POSIX fixtures")
class SyntheticMacCompositionTests(unittest.TestCase):
    def setUp(self):
        check_packet(PACKET)
        temporary = tempfile.TemporaryDirectory(prefix="macos-composition space-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.config = self.home / ".config"
        self.oc = self.config / "opencode"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.home.mkdir()
        self.bin = self.root / "fixture bin"
        self.python_wrapper(self.bin / "python3")
        self.env = {"PATH": os.pathsep.join((str(self.bin), "/usr/bin", "/bin")),
                    "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.config),
                    "XDG_CACHE_HOME": str(self.root / "cache"),
                    "XDG_DATA_HOME": str(self.root / "data"),
                    "XDG_STATE_HOME": str(self.root / "state"),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        self.run_command([GIT, "-c", "init.templateDir=", "init", "-q"])
        self.composer = self.oc / "opencode-sync-workspace-overrides.sh"
        self.profile = self.oc / "opencode-profile.sh"
        put(self.composer, raw(PACKET, COMPOSER).read_bytes())
        put(self.profile, raw(PACKET, PROFILE).read_bytes())
        for name in PROFILE_NAMES:
            put(self.oc / f"profiles/{name}/opencode.jsonc", {})
        put(self.oc / "opencode.jsonc", {"agent": {"plan": {"model": "openai/synthetic"}}})
        put(self.repo / ".opencode/opencode.jsonc", {})

    def python_wrapper(self, target, *arguments, interpreter=None):
        executable = Path(interpreter or sys.executable)
        self.assertTrue(executable.is_absolute())
        command = " ".join(shlex.quote(str(value)) for value in (executable, *arguments))
        put(target, (f'#!/bin/sh\nexec {command} "$@"\n').encode())
        target.chmod(0o700)

    def fixture_contents(self):
        return {file_path.relative_to(self.oc): file_path.read_bytes() if file_path.is_file() else None
                for file_path in self.oc.rglob("*")}

    def run_command(self, args, *, extra=None, check=True):
        result = subprocess.run(args, cwd=self.repo, env={**self.env, **(extra or {})},
                                capture_output=True, text=True, timeout=30)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def compose(self, profiles):
        result = self.run_command([BASH, str(self.composer), profiles, str(self.repo)])
        directory = Path(result.stdout.strip())
        self.assertTrue(directory.is_relative_to(self.oc))
        return directory, json.loads((directory / "opencode.jsonc").read_bytes())

    def test_real_copied_composer_order_lists_workspace_agent_only_and_rebase(self):
        put(self.oc / "opencode.jsonc", {"agent": {"plan": {
            "model": "openai/base", "prompt": "{file:./global.md}"},
            "global-only": {"prompt": "{file:./global.md}"}},
            "plugin": ["synthetic-global"], "permission": {"edit": "ask"},
            "nested": {"a": 1}, "list": [1, 2]})
        put(self.oc / "global.md", b"synthetic global prompt\n")
        put(self.oc / "profiles/defaults/opencode.jsonc", {"nested": {"b": 2}})
        put(self.oc / "profiles/first/opencode.jsonc", {"nested": {"a": 3}, "list": [3],
            "agent": {"profile-only": {"prompt": "{file:./first.md}"}}})
        put(self.oc / "profiles/first/first.md", b"synthetic profile prompt\n")
        put(self.oc / "profiles/second/opencode.jsonc", {"nested": {"a": 4}})
        put(self.repo / ".opencode/workspace.md", b"synthetic workspace prompt\n")
        put(self.repo / ".opencode/opencode.jsonc", {"agent": {"plan": {
            "prompt": "{file:./workspace.md}", "steps": 7}}, "plugin": ["must-not-import"],
            "permission": "allow", "instructions": ["must-not-import"], "mcp": {"no": {}}})
        put(self.repo / ".opencode/opencode.json", {"agent": {"plan": {"steps": 999}}})
        directory, result = self.compose("chatgpt first second first")
        self.assertEqual(result["nested"], {"a": 4, "b": 2})
        self.assertEqual(result["list"], [3])
        self.assertEqual(result["plugin"], ["synthetic-global"])
        self.assertEqual(result["permission"], {"edit": "ask"})
        self.assertNotIn("instructions", result)
        self.assertNotIn("mcp", result)
        self.assertEqual(result["agent"]["plan"]["steps"], 7)
        self.assertEqual(result["agent"]["plan"]["model"], "openai/base")
        token = result["agent"]["plan"]["prompt"]
        self.assertEqual((directory / token[6:-1]).resolve(),
                         self.repo / ".opencode/workspace.md")
        for name, expected in (("global-only", self.oc / "global.md"),
                               ("profile-only", self.oc / "profiles/first/first.md")):
            token = result["agent"][name]["prompt"]
            self.assertEqual((directory / token[6:-1]).resolve(), expected)
        self.assertIn("defaults--first--second", str(directory))
        self.assertEqual(stat.S_IMODE((directory / "opencode.jsonc").stat().st_mode), 0o600)

    def test_transforms_keep_claude_agent_openai_qwen_deepseek_and_exact_fallbacks(self):
        originals = ["anthropic/synthetic", "claude-agent/synthetic", "openai/synthetic",
                     "opencode-go/qwen3.7-plus", "opencode-go/deepseek-v4-pro",
                     "moonshot/kimi-k3", "moonshot/kimi-k2.7-code", "moonshot/kimi-k2.6",
                     "google/gemini-3.6-flash"]
        put(self.oc / "opencode.jsonc", {"agent": {
            str(index): {"model": model} for index, model in enumerate(originals)}})
        _, result = self.compose("anthropic-api api-fallback")
        actual = [row["model"] for row in result["agent"].values()]
        self.assertEqual(actual, ["anthropic-api/synthetic", *originals[1:5],
                                  "openrouter/moonshotai/kimi-k3",
                                  "openrouter/moonshotai/kimi-k3",
                                  "openrouter/moonshotai/kimi-k2.6",
                                  "openrouter/z-ai/glm-5.2:exacto"])

    def test_invalid_input_preserves_prior_snapshot_and_invalid_profile_does_not_write(self):
        directory, _ = self.compose("api-fallback")
        output = directory / "opencode.jsonc"
        before = output.read_bytes()
        put(self.oc / "opencode.jsonc", b"{ malformed")
        result = self.run_command([BASH, str(self.composer), "api-fallback", str(self.repo)], check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Failed to parse base", result.stderr)
        self.assertEqual(output.read_bytes(), before)
        files = self.fixture_contents()
        result = self.run_command([BASH, str(self.composer), "../escape", str(self.repo)], check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.fixture_contents(), files)

    def test_default_profile_does_not_compose_and_failure_falls_back_to_static(self):
        before = self.fixture_contents()
        result = self.run_command([BASH, "--noprofile", "--norc", "-c",
                                   'source "$1"; opencode_profile show', "fixture", str(self.profile)],
                                  extra={"OPENCODE_PROFILES": "chatgpt defaults chatgpt"})
        self.assertIn("OPENCODE_PROFILES=defaults\n", result.stdout)
        self.assertIn("OPENCODE_CONFIG_DIR=<unset>", result.stdout)
        self.assertFalse((self.oc / "runtime").exists())
        self.assertEqual(self.fixture_contents(), before)
        put(self.oc / "opencode.jsonc", b"{ malformed")
        result = self.run_command([BASH, "--noprofile", "--norc", "-c",
                                   'source "$1"; opencode_profile show', "fixture", str(self.profile)],
                                  extra={"OPENCODE_PROFILES": "api-fallback"})
        self.assertIn("using static profile", result.stderr)
        self.assertIn("OPENCODE_CONFIG_DIR=" + str(self.oc / "profiles/api-fallback"), result.stdout)

    def stage_launcher(self, index):
        text = raw(PACKET, LAUNCHERS[index]).read_text()
        for key, value in {"host.build": "19101-19103", "host.custom": "19201-19203",
                           "devcontainer.build": "19301-19303", "devcontainer.custom": "19401-19403"}.items():
            text = text.replace("{{ .plannotator_ports." + key + " }}", value)
        self.assertNotIn("{{", text)
        launcher = self.root / ("opencode-plannotator-custom" if index else "opencode-plannotator")
        put(launcher, text.encode())
        put(self.home / ".config/dotfiles/versions/plannotator", b" 0.0.1\n")
        put(self.home / ".local/share/dotfiles/agent-env.sh",
            b'dotfiles_agent_env() { export SYNTHETIC_ENV=loaded; }\n'
            b'dotfiles_opencode_env() { export SYNTHETIC_CONFIG=loaded; }\n')
        script = self.root / "stub scripts" / "report args.py"
        put(script, ("import json, os, sys\n"
                   "print(json.dumps({'args':sys.argv[1:], 'env':"
                   "{key:os.environ.get(key) for key in ['SYNTHETIC_ENV','SYNTHETIC_CONFIG',"
                   "'PLANNOTATOR_PORT','OPENCODE_PLANNOTATOR_POOL','PLANNOTATOR_PIN_VERSION',"
                   "'OPENCODE_DISABLE_CLAUDE_CODE_PROMPT','OPENCODE_DISABLE_CLAUDE_CODE_SKILLS']}}))\n").encode())
        stub = self.root / "synthetic executable"
        self.python_wrapper(stub, script)
        return launcher, {"OPENCODE_BIN": str(stub)}

    def test_child_path_and_python_lookup_exclude_host_package_bin(self):
        self.assertEqual(self.env["PATH"].split(os.pathsep), [str(self.bin), "/usr/bin", "/bin"])
        alias = self.root / "interpreter's directory" / "python with spaces"
        alias.parent.mkdir()
        alias.symlink_to(sys.executable)
        self.python_wrapper(self.bin / "python3", interpreter=alias)
        result = self.run_command([BASH, "--noprofile", "--norc", "-c",
                                   'command -v python3; python3 -c \'import os, sys; '
                                   'print(sys.executable); print(os.environ["PATH"])\''])
        selected, interpreter, child_path = result.stdout.splitlines()
        self.assertEqual(selected, str(self.bin / "python3"))
        self.assertEqual(Path(interpreter).resolve(), Path(sys.executable).resolve())
        self.assertEqual(child_path, self.env["PATH"])

    def test_launcher_path_lookup_selects_only_fixture_executable(self):
        launcher, _ = self.stage_launcher(0)
        script = self.root / "stub scripts" / "report args.py"
        self.python_wrapper(self.bin / "opencode", script)
        excluded = self.root / "excluded package bin"
        marker = self.root / "wrong executable selected"
        put(excluded / "opencode", (f'#!/bin/sh\n: > {shlex.quote(str(marker))}\nexit 97\n').encode())
        (excluded / "opencode").chmod(0o700)
        result = self.run_command([BASH, "--noprofile", "--norc", "-c", 'command -v opencode'])
        self.assertEqual(result.stdout.strip(), str(self.bin / "opencode"))
        result = self.run_command([BASH, str(launcher), "literal argument"], extra={"OPENCODE_BIN": ""})
        self.assertEqual(json.loads(result.stdout)["args"], ["literal argument"])
        self.assertFalse(marker.exists())

    def test_both_mac_launchers_load_synthetic_helpers_and_preserve_argv(self):
        for index, pool, ports in ((0, "build", "19101-19103"), (1, "custom", "19201-19203")):
            with self.subTest(pool=pool):
                launcher, extra = self.stage_launcher(index)
                args = ["a b", "--agent", "synthetic", "$(must-remain-literal)"]
                result = self.run_command([BASH, str(launcher), *args], extra=extra)
                data = json.loads(result.stdout)
                self.assertEqual(data["args"], args)
                self.assertEqual(data["env"], {
                    "SYNTHETIC_ENV": "loaded", "SYNTHETIC_CONFIG": "loaded",
                    "PLANNOTATOR_PORT": ports, "OPENCODE_PLANNOTATOR_POOL": pool,
                    "PLANNOTATOR_PIN_VERSION": "0.0.1",
                    "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1",
                    "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS": "1"})
                self.assertNotIn("--auto", data["args"])

    def test_launcher_missing_pin_invalid_pin_and_helper_failure_stop_before_exec(self):
        launcher, extra = self.stage_launcher(0)
        pin = self.home / ".config/dotfiles/versions/plannotator"
        pin.unlink()
        result = self.run_command([BASH, str(launcher)], extra=extra, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Plannotator pin", result.stderr)
        self.assertEqual(result.stdout, "")
        put(pin, b"latest\n")
        result = self.run_command([BASH, str(launcher)], extra=extra, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid Plannotator pin", result.stderr)
        put(pin, b"0.0.1\n")
        put(self.home / ".local/share/dotfiles/agent-env.sh",
            b'dotfiles_agent_env() { return 1; }\ndotfiles_opencode_env() { return 0; }\n')
        result = self.run_command([BASH, str(launcher)], extra=extra, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
