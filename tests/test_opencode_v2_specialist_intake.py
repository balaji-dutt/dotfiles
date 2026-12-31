import copy
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests.support.fixtures import isolated_environment, write_executable
from tests.support import opencode_v2_specialist_intake as intake


ROOT = intake.ROOT
PACKET = intake.PACKET
STAGES = ["global-root-documents", "global-markdown", "explicit-host-overlay",
          "dotfiles-project-documents", "project-markdown"]


def put(file_path, value):
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(value if isinstance(value, bytes) else
                          (json.dumps(value, indent=2) + "\n").encode())


class IntakeIntegrityTests(unittest.TestCase):
    def fixture(self):
        temporary = tempfile.TemporaryDirectory(prefix="specialist-intake-")
        self.addCleanup(temporary.cleanup)
        target = Path(temporary.name).resolve() / "intake"
        shutil.copytree(PACKET, target)
        return target

    def test_exact_pinned_owner_whole_bundles_and_mechanical_maps(self):
        record = intake.validate()
        self.assertEqual(len(record["files"]), 22)
        self.assertEqual(len(intake.PINS), 22)
        self.assertEqual({name: len(list((PACKET / "config-root/skills" / name).rglob("*.*")))
                          for name in intake.BUNDLES}, intake.BUNDLES)
        owner = intake.strict_json((PACKET / "metadata/preparation-manifest.json").read_bytes())
        operational = owner["dispositions"]["operational"]
        self.assertEqual(len(operational["agents"]), 15)
        self.assertTrue(all(row["status"] == "blocked" for row in operational["agents"]))
        self.assertEqual(operational["aggregate"]["status"], "withheld-aggregate")
        self.assertIs(owner["overallReady"], False)
        self.assertEqual(record["nativeLivePromptfoo"], "unavailable-no-legacy-fallback")
        for field in ("operationalReady", "registrationAllowed", "activationAllowed"):
            self.assertIs(record[field], False)
        projected = [row for row in record["files"] if row["digest"] != row["sourceDigest"]]
        self.assertEqual(len(projected), 7)

    def test_duplicate_json_keys_and_nonstandard_constants_fail(self):
        for payload in ('{"schemaVersion":1,"schemaVersion":1}',
                        '{"owner":{"source":1,"source":1}}', '{"x":NaN}', '{"x":Infinity}'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                intake.strict_json(payload)
        packet = self.fixture()
        file_path = packet / "metadata/source-map.json"
        file_path.write_bytes(file_path.read_bytes().replace(b'"schemaVersion": 1',
                                                           b'"schemaVersion": 1, "schemaVersion": 1'))
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            intake.validate(packet)

    def test_strict_types_and_inactive_flags_fail_closed(self):
        packet = self.fixture()
        original = intake.strict_json((packet / "metadata/intake.json").read_bytes())
        mutations = [lambda row: row.update(schemaVersion=True),
                     lambda row: row.update(schemaVersion=1.0),
                     lambda row: row.update(operationalReady=0),
                     lambda row: row.update(registrationAllowed="false"),
                     lambda row: row.update(activationAllowed=True),
                     lambda row: row.update(files={}),
                     lambda row: row.update(extra="unapproved"),
                     lambda row: row.update(nativeLivePromptfoo="passed")]
        for mutate in mutations:
            changed = copy.deepcopy(original)
            mutate(changed)
            put(packet / "metadata/intake.json", changed)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                intake.validate(packet)

    def test_source_reference_delivery_and_generator_are_distinct(self):
        packet = self.fixture()
        original = intake.strict_json((packet / "metadata/intake.json").read_bytes())
        for field in ("deliveryCommit", "generatorCommit", "reference"):
            changed = copy.deepcopy(original)
            if field == "reference":
                changed["owner"][field]["commit"] = intake.PIN
            else:
                changed["owner"][field] = intake.REFERENCE["commit"]
            put(packet / "metadata/intake.json", changed)
            with self.subTest(field=field), self.assertRaises(ValueError):
                intake.validate(packet)

    def test_duplicate_rows_traversal_absolute_aliases_and_partial_closure_fail(self):
        packet = self.fixture()
        original = intake.strict_json((packet / "metadata/intake.json").read_bytes())
        for destination in ("../outside", "/outside", "C:/outside", "a\\outside",
                            original["files"][0]["path"].upper()):
            changed = copy.deepcopy(original)
            changed["files"][0]["path"] = destination
            put(packet / "metadata/intake.json", changed)
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                intake.validate(packet)
        for rows in (original["files"][:-1], original["files"] + original["files"][:1]):
            changed = copy.deepcopy(original)
            changed["files"] = rows
            put(packet / "metadata/intake.json", changed)
            with self.assertRaises(ValueError):
                intake.validate(packet)
        for destination in ("../outside", "/outside", "C:/outside", "a\\outside", "a//b", "./a"):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                intake.portable(destination)

    def test_independent_payload_pin_rejects_mutation_without_map_dependency(self):
        packet = self.fixture()
        for name in intake.PINS:
            target = packet / "config-root" / name
            original = target.read_bytes()
            target.write_bytes(original + b"\n")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "independent payload pin"):
                intake.validate(packet)
            target.write_bytes(original)

    def test_coordinated_manifest_intake_map_payload_and_option_rehash_fails(self):
        packet = self.fixture()
        target = packet / "config-root/agents/agent-engineer.md"
        target.write_bytes(target.read_bytes() + b"\ncoordinated tamper\n")
        manifest = intake.strict_json((packet / "metadata/preparation-manifest.json").read_bytes())
        row = next(row for row in manifest["outputs"]
                   if row["path"] == "reference-v2.4.5/agents/agent-engineer.md")
        row["digest"] = intake.sha(target.read_bytes())
        put(packet / "metadata/preparation-manifest.json", manifest)
        record = intake.derived_intake(manifest)
        record["owner"]["manifest"]["sha256"] = intake.sha(
            (packet / "metadata/preparation-manifest.json").read_bytes())
        put(packet / "metadata/intake.json", record)
        mapping = intake.derived_map(record, (packet / "metadata/intake.json").read_bytes())
        put(packet / "metadata/source-map.json", mapping)
        put(packet / "overlays/attestation-options.jsonc.source", {
            "enabled": False, "preparedSources": {"path": intake.B + "metadata/source-map.json",
                "sha256": intake.sha((packet / "metadata/source-map.json").read_bytes())}})
        with self.assertRaisesRegex(ValueError, "independent owner manifest pin"):
            intake.validate(packet)

    def test_handoff_options_are_flat_and_bind_the_exact_raw_source_map(self):
        options = intake.jsonc((PACKET / "overlays/attestation-options.jsonc.source").read_bytes())
        self.assertEqual(set(options), {"enabled", "preparedSources"})
        self.assertIs(options["enabled"], False)
        self.assertEqual(options["preparedSources"], {
            "path": intake.B + "metadata/source-map.json",
            "sha256": intake.sha((PACKET / "metadata/source-map.json").read_bytes())})
        intake.validate()

    def test_wrapped_or_nested_options_missing_direct_runtime_lookup_are_rejected(self):
        packet = self.fixture()
        canonical = intake.jsonc((PACKET / "overlays/attestation-options.jsonc.source").read_bytes())
        for wrapped in ({"source": canonical},
                        {"enabled": False, "source": {"preparedSources": canonical["preparedSources"]}},
                        {"enabled": False, "options": canonical}):
            self.assertIsNone(wrapped.get("preparedSources"))
            put(packet / "overlays/attestation-options.jsonc.source", wrapped)
            with self.subTest(options=wrapped), self.assertRaisesRegex(ValueError, "exact keys"):
                intake.validate(packet)

    def test_map_rows_are_exact_path_bindings_not_name_registry(self):
        packet = self.fixture()
        original = intake.strict_json((packet / "metadata/source-map.json").read_bytes())
        mutations = [lambda row: row["files"].reverse(),
                     lambda row: row["files"].append(row["files"][0]),
                     lambda row: row["files"].pop(),
                     lambda row: row["files"][0].update(path="agent-engineer"),
                     lambda row: row["files"][0].update(source="agents/special-builder.yaml"),
                     lambda row: row["files"][0].update(sourceDigest="sha256:sha256:" + "0" * 64),
                     lambda row: row["files"][0].update(outputPath="reference-v2.2.3/agents/agent-engineer.md"),
                     lambda row: row["intake"].update(sha256="0" * 64)]
        for mutate in mutations:
            changed = copy.deepcopy(original)
            mutate(changed)
            put(packet / "metadata/source-map.json", changed)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                intake.validate(packet)

    def test_missing_extra_executable_files_and_extra_owner_bases_fail(self):
        packet = self.fixture()
        target = packet / "config-root/skills/prompt-evaluator/references/install-promptfoo.sh"
        original = target.read_bytes()
        target.unlink()
        with self.assertRaisesRegex(ValueError, "whole-bundle allowlist"):
            intake.validate(packet)
        put(target, original)
        target.chmod(0o755)
        with self.assertRaisesRegex(ValueError, "inert regular"):
            intake.validate(packet)
        target.chmod(0o644)
        for name in ("config-root/agents/build.md", "config-root/skills/other/SKILL.md", "extra.json"):
            target = packet / name
            put(target, b"extra\n")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "allowlist"):
                intake.validate(packet)
            target.unlink()

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlink_files_directories_ancestors_and_dangling_fail_before_read(self):
        packet = self.fixture()
        sentinel = packet.parent / "outside"
        put(sentinel, b"must not be read")
        target = packet / "metadata/source-map.json"
        target.unlink()
        target.symlink_to(sentinel)
        with mock.patch.object(Path, "read_bytes", wraps=Path.read_bytes, autospec=True) as read:
            with self.assertRaisesRegex(ValueError, "symlink"):
                intake.safe_read(target)
            read.assert_not_called()
        target.unlink()
        target.symlink_to(packet.parent / "missing")
        with self.assertRaisesRegex(ValueError, "symlink"):
            intake.validate(packet)
        alias = packet.parent / "alias"
        alias.symlink_to(packet, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            intake.validate(alias)
        packet = self.fixture()
        extra = packet / "config-root/skills/escape"
        extra.symlink_to(packet.parent, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            intake.validate(packet)

    def test_ordinary_validation_requires_no_owner_checkout_or_subprocess(self):
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("no process")), \
                mock.patch.object(subprocess, "check_output", side_effect=AssertionError("no owner")):
            intake.validate()


class RecipeQualificationTests(unittest.TestCase):
    fixture = IntakeIntegrityTests.fixture

    def setUp(self):
        self.recipe = intake.strict_json((PACKET / "metadata/source-documents.json").read_bytes())

    def reject_before_composition(self, recipe):
        with mock.patch.object(intake, "compose", side_effect=AssertionError("unqualified composition")) as compose:
            with self.assertRaisesRegex(ValueError, "unqualified recipe"):
                intake.compose(intake.document_stream(recipe=recipe))
            compose.assert_not_called()

    def test_declared_recipe_is_qualified_and_drives_document_reads(self):
        self.assertEqual(intake.qualify_recipe(recipe=self.recipe), self.recipe)
        parsed = []
        original_jsonc = intake.jsonc
        original_markdown = intake.markdown

        def jsonc(data):
            parsed.append(data)
            return original_jsonc(data)

        def markdown(data, **kwargs):
            parsed.append(data)
            return original_markdown(data, **kwargs)

        with mock.patch.object(intake, "jsonc", side_effect=jsonc), \
                mock.patch.object(intake, "markdown", side_effect=markdown):
            stream = intake.document_stream(recipe=self.recipe)
        expected = []
        for row in self.recipe["orderedDocuments"]:
            expected.extend(intake.safe_read(PACKET / name) for name in row["paths"])
            expected.extend(intake.safe_read(ROOT / name) for name in row.get("publicReferences", []))
        self.assertEqual(parsed, expected)
        self.assertEqual(stream, intake.document_stream())

    def test_swapped_global_host_paths_with_unchanged_stage_labels_fail(self):
        recipe = copy.deepcopy(self.recipe)
        stages = recipe["orderedDocuments"]
        stages[0]["paths"], stages[2]["paths"] = stages[2]["paths"], stages[0]["paths"]
        self.assertEqual([row["stage"] for row in stages], STAGES)
        self.reject_before_composition(recipe)
        packet = self.fixture()
        put(packet / "metadata/source-documents.json", recipe)
        with self.assertRaisesRegex(ValueError, "unqualified recipe"):
            intake.validate(packet)

    def test_each_missing_or_substituted_specialist_markdown_path_fails(self):
        for index, name in enumerate(intake.SPECIALISTS):
            for replacement in (None, "overlays/plan-reviewer.md.source",
                                "config-root/agents/" + intake.SPECIALISTS[1 - index] + ".md",
                                "../outside.md", "/outside.md"):
                recipe = copy.deepcopy(self.recipe)
                paths = recipe["orderedDocuments"][1]["paths"]
                if replacement is None:
                    paths.pop(index)
                else:
                    paths[index] = replacement
                with self.subTest(identity=name, replacement=replacement):
                    self.reject_before_composition(recipe)

    def test_host_before_bases_recipe_fails_source_qualification(self):
        recipe = copy.deepcopy(self.recipe)
        stages = recipe["orderedDocuments"]
        stages.insert(1, stages.pop(2))
        with self.assertRaisesRegex(ValueError, "unqualified recipe stage/scope/path order"):
            intake.qualify_recipe(recipe=recipe)
        self.reject_before_composition(recipe)

    def test_scope_public_binding_and_stage_count_substitutions_fail(self):
        for mutate in (
                lambda rows: rows[1].update(scope="explicit-file"),
                lambda rows: rows[1].update(publicReferences=[".opencode/agents/dotfiles-reviewer.md"]),
                lambda rows: rows[1].update(paths="config-root/agents/agent-engineer.md"),
                lambda rows: rows.append(copy.deepcopy(rows[1])),
                lambda rows: rows.pop()):
            recipe = copy.deepcopy(self.recipe)
            mutate(recipe["orderedDocuments"])
            self.reject_before_composition(recipe)

    def test_recipe_source_documents_and_reference_bytes_are_independently_pinned(self):
        packet = self.fixture()
        source = packet / "overlays/host-effective-agents.jsonc.source"
        source.write_bytes(source.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "recipe document bytes"):
            intake.document_stream(packet)
        for name, base in ((next(iter(intake.PUBLIC_PINS)), ROOT),
                           (next(iter(intake.FROZEN_PINS)), intake.FROZEN)):
            original = intake.safe_read

            def changed(file_path):
                return original(file_path) + (b"\n" if file_path == base / name else b"")

            with mock.patch.object(intake, "safe_read", side_effect=changed):
                with self.assertRaisesRegex(ValueError, "recipe reference bytes"):
                    intake.document_stream()

    def test_pinned_loader_evidence_is_required_and_exactly_bounded(self):
        evidence = intake.loader_evidence()
        self.assertEqual(evidence["reference"], intake.REFERENCE)
        self.assertEqual(evidence["repository"], "https://github.com/anomalyco/opencode")
        self.assertEqual({row["path"]: row["sha256"] for row in evidence["sources"]}, {
            "packages/core/src/config.ts": "300746d4f376d7865fc70c9d91e3f373185e3815c08ba8a9846a693a0abf7cf1",
            "packages/core/src/config/discovery.ts": "0909c518282e08843d13b9e51ff5eaa5c8123a25db15f0caa7e06443241fe063",
            "packages/core/src/config/plugin/agent.ts": "8318fef5810857989444e4f4857192e5ad7a4b68aad8804b092c2acd7085a524"})
        self.assertEqual(len(evidence["fragments"]), 9)
        self.assertEqual(sum(row["lastLine"] - row["firstLine"] + 1 for row in evidence["fragments"]), 112)
        with mock.patch.object(intake, "loader_evidence", side_effect=ValueError("missing loader evidence")):
            with self.assertRaisesRegex(ValueError, "missing loader evidence"):
                intake.document_stream()

    def test_complete_pinned_license_covers_exactly_the_nine_loader_excerpts(self):
        evidence = intake.loader_evidence()
        license_row = evidence["license"]
        notice = (PACKET / license_row["path"]).read_bytes()
        self.assertEqual(len(notice), 1065)
        self.assertEqual(len(notice.splitlines()), 21)
        self.assertEqual(intake.sha(notice), "625f0f619133f89bbbb2abe37369613dfa1885eba1e50d02170deb62bb42cb6b")
        self.assertEqual(license_row["source"], "LICENSE")
        self.assertEqual(license_row["revision"], intake.REFERENCE["commit"])
        self.assertEqual(license_row["appliesTo"], [row["path"] for row in evidence["fragments"]])
        self.assertEqual(len(license_row["appliesTo"]), 9)
        self.assertEqual(list(PACKET.rglob("LICENSE")), [PACKET / "metadata/loader-evidence/LICENSE"])
        self.assertTrue(all(name.startswith("metadata/loader-evidence/") for name in license_row["appliesTo"]))
        self.assertIn("not owner agent/skill payloads or private plugin lineage", license_row["scope"])

    def test_missing_loader_license_notice_blocks_recipe_qualification(self):
        packet = self.fixture()
        (packet / "metadata/loader-evidence/LICENSE").unlink()
        with self.assertRaisesRegex(ValueError, "missing loader license notice"):
            intake.document_stream(packet)
        with self.assertRaises(ValueError):
            intake.validate(packet)

    def test_changed_or_incomplete_loader_license_notice_blocks_qualification(self):
        packet = self.fixture()
        file_path = packet / "metadata/loader-evidence/LICENSE"
        original = file_path.read_bytes()
        for changed in (original.replace(b"2025 opencode", b"2026 opencode"),
                        original.split(b"THE SOFTWARE", 1)[0], original + b"\n"):
            file_path.write_bytes(changed)
            with self.subTest(notice=changed), self.assertRaisesRegex(ValueError, "independent loader license notice pin"):
                intake.document_stream(packet)
            with self.assertRaisesRegex(ValueError, "independent loader license notice pin"):
                intake.validate(packet)

    def test_license_rehash_or_expanded_scope_cannot_replace_independent_evidence_pin(self):
        packet = self.fixture()
        file_path = packet / "metadata/loader-evidence/LICENSE"
        file_path.write_bytes(file_path.read_bytes().replace(b"2025 opencode", b"2026 opencode"))
        evidence = intake.strict_json((packet / "metadata/loader-evidence.json").read_bytes())
        evidence["license"]["sha256"] = intake.sha(file_path.read_bytes())
        evidence["license"]["appliesTo"].append("config-root/agents/agent-engineer.md")
        put(packet / "metadata/loader-evidence.json", evidence)
        with self.assertRaisesRegex(ValueError, "independent loader evidence pin"):
            intake.document_stream(packet)

    def test_loader_fragment_and_coordinated_evidence_rehash_tampering_fail(self):
        packet = self.fixture()
        file_path = packet / "metadata/loader-evidence/agent-merge.ts.source"
        file_path.write_bytes(file_path.read_bytes().replace(b"agent.permissions.push", b"agent.permissions.pop"))
        with self.assertRaisesRegex(ValueError, "independent loader fragment pin"):
            intake.document_stream(packet)
        evidence = intake.strict_json((packet / "metadata/loader-evidence.json").read_bytes())
        next(row for row in evidence["fragments"] if row["id"] == "agent-merge")["sha256"] = intake.sha(file_path.read_bytes())
        put(packet / "metadata/loader-evidence.json", evidence)
        recipe = copy.deepcopy(self.recipe)
        recipe["loaderEvidence"]["sha256"] = intake.sha((packet / "metadata/loader-evidence.json").read_bytes())
        with self.assertRaises(ValueError):
            intake.document_stream(packet, recipe=recipe)
        with self.assertRaisesRegex(ValueError, "independent loader evidence pin"):
            intake.loader_evidence(packet)


class OrderedConsumerCompositionTests(unittest.TestCase):
    def setUp(self):
        intake.validate()
        self.documents = intake.document_stream()
        self.table = intake.compose(self.documents)

    def rows(self, name):
        return self.table["global"] + self.table["agents"][name]["permissions"]

    def test_full_frozen_project_and_global_projections_preserve_order_and_all_fields(self):
        for original, projection, derive in (
                ("private_dot_config/opencode/opencode.jsonc.source", "global-root.jsonc.source", intake.global_projection),
                (".opencode/opencode.jsonc.source", "dotfiles-project.jsonc.source", intake.project_projection)):
            source = intake.jsonc((intake.FROZEN / original).read_bytes())
            actual = intake.jsonc((PACKET / "overlays" / projection).read_bytes())
            expected = derive(source)
            intake.exact(actual, expected)
            self.assertEqual(list(actual), list(expected))
            if "agents" in expected:
                for name in intake.SPECIALISTS:
                    self.assertEqual(actual["agents"][name]["permissions"], expected["agents"][name]["permissions"])
            for name, entry in actual.get("agent", {}).items():
                self.assertNotIn("reasoningEffort", entry, name)
        projected = (PACKET / "overlays/plan-reviewer.md.source").read_bytes()
        original = (intake.FROZEN / "private_dot_config/opencode/agents/plan-reviewer.md.source").read_bytes()
        self.assertEqual(projected, original.replace(b"reasoningEffort: high\n", b"variant: high\n"))

    def test_exact_ten_model_selections_modes_bodies_and_no_native_variant(self):
        self.assertEqual(set(self.table["agents"]), set(intake.MODELS))
        self.assertEqual({name: entry["model"] for name, entry in self.table["agents"].items()}, intake.MODELS)
        for name in intake.SPECIALISTS:
            base = intake.markdown((PACKET / f"config-root/agents/{name}.md").read_bytes(), native=True)
            entry = self.table["agents"][name]
            self.assertEqual(entry["system"], base["system"])
            self.assertEqual(entry["mode"], base["mode"])
            self.assertEqual(entry["mode"], "primary")
        for name, entry in self.table["agents"].items():
            self.assertIn("system", entry, name)
            self.assertIn(entry["mode"], ("primary", "subagent"))
        host = intake.jsonc((PACKET / "overlays/host-effective-agents.jsonc.source").read_bytes())
        for entry in host["agents"].values():
            self.assertNotIn("variant", entry)
            self.assertNotIn("system", entry)
            self.assertNotIn("prompt", entry)

    def test_exact_base_once_then_host_then_project_per_row_tables(self):
        project = intake.jsonc((PACKET / "overlays/dotfiles-project.jsonc.source").read_bytes())
        host_rows = [intake.rule("subagent", "*", "ask"), intake.rule("subagent", "plan-reviewer", "allow")]
        for name in intake.SPECIALISTS:
            base = intake.markdown((PACKET / f"config-root/agents/{name}.md").read_bytes(), native=True)["permissions"]
            actual = self.table["agents"][name]["permissions"]
            self.assertEqual(actual, base + host_rows + project["agents"][name]["permissions"])
            self.assertEqual(sum(actual[index:index + len(base)] == base
                                 for index in range(len(actual) - len(base) + 1)), 1)
            self.assertEqual([row for row in actual if row["action"] == "subagent"][-5:], [
                intake.rule("subagent", "*", "deny"),
                *[intake.rule("subagent", allowed, "allow") for allowed in (
                    "plan-reviewer", "dotfiles-reviewer", "beads-issue-author", "beads-backlog-manager")]])

    def test_host_unmatched_ask_overrides_canonical_repo_reviewer_autoallow(self):
        table = intake.compose(intake.document_stream(project=False))
        for name in intake.SPECIALISTS:
            rows = table["global"] + table["agents"][name]["permissions"]
            for resource in ("repo-reviewer", "other", "beads-issue-author"):
                self.assertEqual(intake.decision(rows, "subagent", resource), "ask")
            self.assertEqual(intake.decision(rows, "subagent", "plan-reviewer"), "allow")

    def test_specialist_shell_ask_project_delegate_exact_four_and_default_depth(self):
        for name in intake.SPECIALISTS:
            rows = self.rows(name)
            for command in ("git status", "./assets/cz-audit.sh check a", "./assets/peer-env test all fast",
                            "oc-commit -m example", "unmatched command"):
                self.assertEqual(intake.decision(rows, "shell", command), "ask", (name, command))
                self.assertEqual(intake.decision(rows, "shell", command, auto=True), "allow")
            for allowed in ("plan-reviewer", "dotfiles-reviewer", "beads-issue-author", "beads-backlog-manager"):
                self.assertEqual(intake.decision(rows, "subagent", allowed), "allow")
                self.assertEqual(intake.decision(rows, "subagent", allowed, depth=1), "deny")
            for denied in ("repo-reviewer", "explore", "other"):
                for auto in (False, True):
                    self.assertEqual(intake.decision(rows, "subagent", denied, auto=auto), "deny")
            self.assertEqual(intake.decision(rows, "shell", "bd sync"), "deny")
            self.assertEqual(intake.decision(rows, "cbm_index_repository", "*"), "ask")
        self.assertEqual(self.table["defaultDepth"], 1)

    def test_wrong_host_order_loses_override_and_fails_declared_invariant(self):
        documents = intake.document_stream(project=False)
        host = documents.pop()
        documents.insert(1, host)
        wrong = intake.compose(documents)
        for name in intake.SPECIALISTS:
            rows = wrong["global"] + wrong["agents"][name]["permissions"]
            self.assertEqual(intake.decision(rows, "subagent", "repo-reviewer"), "allow")
            with self.assertRaises(AssertionError):
                self.assertEqual(intake.decision(rows, "subagent", "repo-reviewer"), "ask")

    def test_wrong_project_order_and_duplicate_native_legacy_identity_are_rejected(self):
        documents = intake.document_stream()
        project = documents.pop(6)
        self.assertEqual(project[0], "dotfiles-project-documents")
        documents.insert(1, project)
        wrong = intake.compose(documents)
        for name in intake.SPECIALISTS:
            self.assertNotEqual(intake.decision(wrong["agents"][name]["permissions"], "subagent", "other"), "deny")
        for name in intake.SPECIALISTS:
            with self.assertRaisesRegex(ValueError, "native/legacy duplicate"):
                intake.compose([("ambiguous", {"agent": {name: {}}, "agents": {name: {}}})])
        with self.assertRaisesRegex(ValueError, "native sibling variant"):
            intake.compose([("invalid", {"agents": {"plan": {"model": "openai/gpt-6.1-sol", "variant": "high"}}})])

    def test_reviewer_leaf_denies_survive_manual_and_auto_with_default_session_rules(self):
        for name in ("plan-reviewer", "dotfiles-reviewer"):
            rows = self.rows(name)
            for auto in (False, True):
                for action, resource in (("edit", "a.py"), ("shell", "touch a"), ("subagent", "build")):
                    self.assertEqual(intake.decision(rows, action, resource, auto=auto), "deny", (name, action))
        rows = self.rows("dotfiles-reviewer")
        for command in ("git status --short", "git diff", "git log -1"):
            self.assertEqual(intake.decision(rows, "shell", command), "allow")

    def test_global_sensitive_external_and_env_exception_rows_are_unchanged(self):
        original = intake.jsonc((intake.FROZEN / "private_dot_config/opencode/opencode.jsonc.source").read_bytes())
        self.assertEqual(self.table["global"][:len(intake.legacy_rules(original["permission"]))],
                         intake.legacy_rules(original["permission"]))
        for action, resource, expected in (
                ("external_directory", "/outside", "ask"),
                ("external_directory", "~/Documents/development/repo/a", "allow"),
                ("external_directory", "~/.ssh/key", "deny"),
                ("read", "settings.env", "deny"), ("read", "settings.env.local", "deny"),
                ("read", "settings.env.example", "allow"), ("read", "~/.aws/key", "deny")):
            self.assertEqual(intake.decision(self.table["global"], action, resource), expected)

    def test_beads_scopes_and_planner_build_lanes_are_retained(self):
        author = self.rows("beads-issue-author")
        self.assertEqual(intake.decision(author, "edit", ".beads/in-progress-opencode.json"), "allow")
        self.assertEqual(intake.decision(author, "edit", "code.py"), "deny")
        self.assertEqual(intake.decision(author, "shell", "command bd create example"), "allow")
        self.assertEqual(intake.decision(author, "shell", "command bd close dots-123", auto=True), "deny")
        backlog = self.rows("beads-backlog-manager")
        self.assertEqual(intake.decision(backlog, "edit", ".beads/in-progress-opencode.json", auto=True), "deny")
        self.assertEqual(intake.decision(backlog, "shell", "command bd close dots-123"), "ask")
        self.assertEqual(intake.decision(backlog, "shell", "command bd close dots-123 --reason approved"), "allow")
        for name in ("plan", "Plan-Trial", "plan-GPT-xhigh"):
            self.assertEqual(intake.decision(self.rows(name), "shell", "bd create example", auto=True), "deny")
            self.assertEqual(intake.decision(self.rows(name), "cbm_index_repository", "*"), "ask")
        self.assertEqual(intake.decision(self.rows("build"), "shell", "./assets/peer-env test all fast"), "allow")

    def test_six_go_limits_search_and_trial_routes_are_unchanged(self):
        global_cfg = self.documents[0][1]
        project = self.documents[6][1]
        models = global_cfg["provider"]["opencode-go"]["models"]
        self.assertEqual(set(models), {"deepseek-v4-pro", "deepseek-v4.1-flash", "qwen3.7-plus",
                                       "kimi-k3", "glm-5.3", "glm-5.3-flash"})
        self.assertTrue(all(row["limit"] == {"context": 200000, "output": 65536} for row in models.values()))
        self.assertEqual(global_cfg["provider"]["openai"]["options"]["websearch_cited"], {"model": "gpt-6-luna"})
        self.assertEqual(global_cfg["provider"]["anthropic-api"]["options"]["websearch_cited"], {"model": "claude-haiku-4-5"})
        self.assertIn("Plan-Trial", project["plugin"][0][1]["planningAgents"])
        self.assertNotIn("Plan-Trial", global_cfg["plugin"][3][1]["planningAgents"])
        self.assertNotIn("claude-agent", global_cfg["provider"])

    def test_source_documents_exact_references_order_and_runtime_limits(self):
        metadata = intake.strict_json((PACKET / "metadata/source-documents.json").read_bytes())
        self.assertEqual([row["stage"] for row in metadata["orderedDocuments"]], STAGES)
        self.assertEqual(metadata["models"], intake.MODELS)
        self.assertEqual({row["path"]: row["sha256"] for row in metadata["publicReferences"]}, intake.PUBLIC_PINS)
        self.assertEqual({row["path"]: row["sha256"] for row in metadata["frozenInputs"]}, intake.FROZEN_PINS)
        for name, digest in intake.PUBLIC_PINS.items():
            self.assertEqual(intake.sha(intake.safe_read(ROOT / name)), digest, name)
        for name, digest in intake.FROZEN_PINS.items():
            self.assertEqual(intake.sha(intake.safe_read(intake.FROZEN / name)), digest, name)
        self.assertEqual(metadata["consumerCommit"], "23f09693bca8cfb9b4db147bcdf684cee369fd32")
        self.assertEqual(metadata["reference"], intake.REFERENCE)
        self.assertIsNone(metadata["routes"]["default"]["OPENCODE_CONFIG_DIR"])
        self.assertEqual(metadata["routes"]["composed"]["status"], "blocked")
        self.assertEqual(metadata["routes"]["composed"]["Plan-Trial"], "unsupported-default-only")
        self.assertEqual(metadata["qualification"]["nativePolicyEngine"], "not-executed")
        self.assertEqual(metadata["qualification"]["runtime"], "unverified")
        self.assertIn("not-assumed-absent", metadata["qualification"]["higherLayers"])

    def test_normalized_body_mode_document_and_ordered_rule_table_fingerprints(self):
        tables = intake.strict_json((PACKET / "metadata/source-documents.json").read_bytes())["normalizedTables"]
        actual = intake.normalized_rows(self.table)
        self.assertEqual([{key: value for key, value in row.items() if key != "model"}
                          for row in actual], tables["rows"])
        encoded = json.dumps(self.table["global"], sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(len(self.table["global"]), 221)
        self.assertEqual(tables["globalPermissionRowCount"], 221)
        self.assertEqual(intake.sha(encoded), "fbd37cba2a253860641834532cbc594199e9d3e31b7bf121c716bde635d2aa47")
        self.assertEqual(tables["globalPermissionsSha256"], intake.sha(encoded))
        expected = {
            "Plan-Trial": (30, "867293b40dc03784f95f1b3c928b8b0844a491460f522dd3eac78d0185d3e4c2"),
            "agent-engineer": (77, "9458d15b6f980169cae9b08e6c4bd0f0ca322e87fe897bcb546299ec15f483a0"),
            "beads-backlog-manager": (56, "662dcb2ac953cc4a96477fe0ae4a45cd82a99acf0dea45385fbd64f753034f63"),
            "beads-issue-author": (38, "a664228f3b7d22b3114aa6d403d742cacb3d38aa35df182f57ed300ce7cd31bd"),
            "build": (67, "cfcd8b88495adbe2e9885dc33394d975d177a4378aab1b5d8dcd251e3eaeb12b"),
            "dotfiles-reviewer": (8, "41859f2044c6123e7888459ff37cf7fb1dba3982820fbb05c4f7f46114d85dda"),
            "plan": (29, "d8a6fa6fa471f86a23f1e920d3dc5e48291959f9a60b5a8d3a6ef032f50d8944"),
            "plan-GPT-xhigh": (31, "cdd6c7eb4992e641c0e163fde58093b17692db55333df9a7a7d74e3851c9d28d"),
            "plan-reviewer": (51, "d4b33aa9c61c116262ea14330b9310e0294c6a576f772232fd50721dba665784"),
            "special-builder": (77, "9458d15b6f980169cae9b08e6c4bd0f0ca322e87fe897bcb546299ec15f483a0"),
        }
        self.assertEqual({row["id"]: (row["permissionRowCount"], row["permissionsSha256"])
                          for row in actual}, expected)


@unittest.skipUnless(os.name != "nt" and shutil.which("bash") and shutil.which("git"),
                     "POSIX bash and git required")
class CapturedHelperIsolationTests(unittest.TestCase):
    def setUp(self):
        fixture = isolated_environment(prefix="intake helpers space-")
        self.fixture = fixture.__enter__()
        self.addCleanup(fixture.__exit__, None, None, None)
        self.oc = self.fixture.home / ".config/opencode"
        self.repo = self.fixture.root / "repo"
        self.repo.mkdir()
        self.env = {key: self.fixture.env[key] for key in (
            "HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
            "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_TERMINAL_PROMPT", "TMPDIR")}
        self.env.update(PATH=os.pathsep.join((str(self.fixture.fake_bin), "/usr/bin", "/bin")),
                        GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
        write_executable(self.fixture.fake_bin / "python3",
                         "#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' "$@"\n')
        for name in ("opencode", "curl", "wget", "ssh", "npm", "bun", "pnpm"):
            write_executable(self.fixture.fake_bin / name, "#!/bin/sh\nexit 97\n")
        self.run_command([shutil.which("git"), "-c", "init.templateDir=", "init", "-q"])
        for name in ("opencode-profile.sh", "opencode-sync-workspace-overrides.sh"):
            put(self.oc / name, (intake.FROZEN / ("private_dot_config/opencode/" + name + ".source")).read_bytes())
        for name in ("defaults", "chatgpt", "anthropic-api", "api-fallback"):
            put(self.oc / f"profiles/{name}/opencode.jsonc", {})
        put(self.oc / "opencode.jsonc", (PACKET / "overlays/global-root.jsonc.source").read_bytes())
        put(self.repo / ".opencode/opencode.jsonc", (PACKET / "overlays/dotfiles-project.jsonc.source").read_bytes())

    def run_command(self, argv, *, extra=None):
        result = subprocess.run(argv, cwd=self.repo, env={**self.env, **(extra or {})},
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_copied_default_profile_keeps_config_dir_unset_and_operator_config(self):
        result = self.run_command([shutil.which("bash"), "--noprofile", "--norc", "-c",
            'source "$1"; opencode_profile show; printf "EXPLICIT=%s\\n" "$OPENCODE_CONFIG"',
            "fixture", str(self.oc / "opencode-profile.sh")],
            extra={"OPENCODE_PROFILES": "defaults", "OPENCODE_CONFIG": "/operator/synthetic.jsonc"})
        self.assertIn("OPENCODE_CONFIG_DIR=<unset>", result.stdout)
        self.assertIn("EXPLICIT=/operator/synthetic.jsonc", result.stdout)
        self.assertFalse((self.oc / "runtime").exists())

    def test_actual_composer_preserves_legacy_entries_but_cannot_prove_native_route(self):
        result = self.run_command([shutil.which("bash"), str(self.oc / "opencode-sync-workspace-overrides.sh"),
                                   "api-fallback", str(self.repo)])
        directory = Path(result.stdout.strip())
        self.assertTrue(directory.is_relative_to(self.oc))
        actual = intake.strict_json((directory / "opencode.jsonc").read_bytes())
        self.assertEqual(actual["agent"]["plan"]["variant"], "high")
        self.assertEqual(actual["agent"]["Plan-Trial"]["variant"], "high")
        self.assertEqual(actual["agent"]["dotfiles-reviewer"]["model"], "claude-agent/claude-opus-5-5")
        self.assertNotIn("agents", actual)
        self.assertNotIn("agent-engineer", actual["agent"])
        self.assertFalse((directory / "agents/agent-engineer.md").exists())
        self.assertNotIn("OPENCODE_CONFIG", self.env)


if __name__ == "__main__":
    unittest.main()
