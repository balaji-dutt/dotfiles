from __future__ import annotations

import base64
from contextlib import contextmanager
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("macos_cutover", REPO / "assets/opencode-macos-cutover.py")
OP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(OP)


class OwnedStubChild:
    next_pid = 20000

    def __init__(self, environment, announcement=None):
        type(self).next_pid += 1
        self.pid = type(self).next_pid
        self.endpoint = "http://127.0.0.1:" + str(30000 + self.pid % 20000)
        self.password = environment["OPENCODE_PASSWORD"]
        self.returncode = None
        self.terminate_calls = self.kill_calls = 0
        self.ignore_terminate = self.ignore_kill = False
        read_fd, self.write_fd = os.pipe()
        self.stdout = os.fdopen(read_fd, "rb", buffering=0)
        line = ("server listening on " + self.endpoint + "\n").encode() if announcement is None else announcement
        if line:
            os.write(self.write_fd, line)

    def poll(self):
        return self.returncode

    def exit(self, code=0):
        self.returncode = code
        if self.write_fd is not None:
            os.close(self.write_fd)
            self.write_fd = None

    def terminate(self):
        self.terminate_calls += 1
        if not self.ignore_terminate:
            self.exit()

    def kill(self):
        self.kill_calls += 1
        if not self.ignore_kill:
            self.exit(-9)

    def wait(self, timeout):
        if self.returncode is None:
            raise OP.subprocess.TimeoutExpired("owned fixture child", timeout)
        return self.returncode


class MacOSOperatorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.private = self.home / "handoff"
        self.private.mkdir(mode=0o700)
        self.projects = {}
        for project in OP.PINS:
            directory = self.root / project
            (directory / ".opencode").mkdir(parents=True)
            self.projects[project] = directory

    def image(self, data, mode=0o644):
        return {"type": "file", "mode": mode, "sha256": OP.sha(data)}

    def committed(self, data):
        return {**self.image(data), "gitMode": "100644",
                "blob": OP.hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()}

    def put(self, target, data, mode=0o644):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(mode)

    def save(self, name, value):
        OP.atomic_private(self.private, name, OP.encoded(value))

    def deployment(self):
        return {"schemaVersion": 1, "selector": "opencode_macos_v2", "platform": "darwin", "targetRoot": "home",
                "retirementSource": OP.RETIREMENTS, "targets": [
                    {"source": "fixture/" + name, "target": name, "mode": "0644"} for name in (
                        ".config/opencode/opencode.jsonc", ".config/opencode/agent/plan.md",
                        ".config/opencode/macos-v2/host-effective-agents.jsonc") ]}

    def retirements(self):
        return {"schemaVersion": 1, "format": "opencode-macos-global-retirements", "selector": "opencode_macos_v2",
                "platform": "darwin", "targetRoot": "home", "selected": [".config/opencode/agents/plan.md"],
                "unselected": [".config/opencode/agent/plan.md", ".config/opencode/macos-v2/host-effective-agents.jsonc"]}

    def client(self):
        return {"schemaVersion": 1, "target": "~/.config/opencode/cli.json", "operation": "merge-private-preferences",
                "preserveUnrelated": True, "appendPluginDirectives": ["-opencode.notifications"],
                "removeServerOwnedPackages": ["@tarquinen/opencode-dcp", "@slkiser/opencode-quota", "@mohak34/opencode-notifier"],
                "theme": {"mode": "system"}, "serverInheritedClientExports": True}

    def manifest(self, operations=None):
        if not hasattr(self, "comparison_binding"):
            self.comparison_binding = OP.create_comparison_key(self.private)
        retirement = self.retirements()
        raw = OP.encoded(retirement)
        source = {"source": "df", "path": OP.RETIREMENTS, "image": self.committed(raw), "bytes": base64.b64encode(raw).decode()}
        return {"schemaVersion": 1, "format": "opencode-macos-cutover-set", "freeze": OP.FREEZE,
                "sources": {name: {"root": str(directory), "commit": OP.PINS[name]} for name, directory in self.projects.items()},
                "operations": operations or [], "inputs": [{key: source[key] for key in ("source", "path", "image")}],
                "inputBytes": [source], "requirements": {"projects": {}},
                "deployment": self.deployment(), "retirements": retirement, "retirementSource": source,
                "clientMerge": self.client(), "blockers": [], "publicationBlockers": [], "sealed": None,
                "comparisonKey": dict(self.comparison_binding),
                "validation": {"commands": [
                    {"id": "catalog", "stage": "base", "kind": "baseline-catalog"},
                    {"id": "post", "stage": "final", "kind": "post-catalog"},
                    {"id": "runtime", "stage": "final", "kind": "benign-runtime", "argv": ["fixture-runtime", "--server", "{server}"]}]}}

    def requirements(self, project):
        return [{"providerID": provider, "model": model, "variant": variant, "temperature": temperature,
                 **({"reasoning": {"settings": {"reasoning": {"effort": variant}}, "body": {"thinking": {"enabled": True}}}}
                    if variant is not None else {})} for provider, model, variant, temperature in OP.SAMPLING[project]]

    def credential_responses(self, fixture):
        original = fixture.runner.side_effect
        sentinels = {name: "SYNTHETIC-PRIVATE-" + name for name in (
            "AUTHORIZATION", "APIKEY", "NESTED-TOKEN", "MODEL-PROMPT", "METADATA", "AGENT-PROMPT", "LOCATION", "INFO-PATH")}
        def run(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[0] == "chezmoi" or argv[1] != "api":
                return result
            value = OP.decode(result.stdout)
            if argv[2] == "model.list":
                for model in value["data"]:
                    model["headers"]["Authorization"] = sentinels["AUTHORIZATION"]
                    model["settings"]["apiKey"] = sentinels["APIKEY"]
                    model["prompt"] = sentinels["MODEL-PROMPT"]
                    model["metadata"] = {"unrelated": sentinels["METADATA"]}
                    for variant in model["variants"]:
                        variant["body"]["extra"] = {"token": sentinels["NESTED-TOKEN"]}
            elif argv[2] == "agent.list":
                for agent in value["data"]:
                    agent["prompt"] = sentinels["AGENT-PROMPT"]
            elif argv[2] == "location.get":
                value["project"]["privateMetadata"] = sentinels["LOCATION"]
                value["arbitrary"] = {"token": sentinels["LOCATION"]}
            elif argv[2] == "GET":
                value["paths"] = {"privateMetadata": sentinels["INFO-PATH"]}
            return fixture.output(kwargs, value)
        fixture.runner.side_effect = run
        return run, sentinels

    def assert_private_evidence(self, sentinels):
        raw = OP.read_private(self.private, "journal.json")
        for value in sentinels.values():
            self.assertNotIn(value.encode(), raw)
        journal = OP.decode(raw)
        for record in journal.get("validations", {}).values():
            if "catalog" in record:
                self.assertEqual(record["catalog"]["format"], "private-sampling-evidence-v1")
                self.assertNotIn(b'"Authorization"', OP.encoded(record["catalog"]))
                self.assertNotIn(b'"apiKey"', OP.encoded(record["catalog"]))
                self.assertNotIn(b'"prompt"', OP.encoded(record["catalog"]))
            if "location" in record:
                self.assertEqual(set(record["location"]), {"directory", "projectFingerprint", "fingerprint"})
        return journal

    def catalog(self, project, stage="base"):
        result = {"providers": {}, "routes": {}}
        for index, row in enumerate(self.requirements(project)):
            model = result["providers"].setdefault(row["providerID"], {"models": {}})["models"].setdefault(row["model"], {
                "providerID": row["providerID"], "id": row["model"], "modelID": row["model"] + "-wire",
                "settings": {"transport": {"retained": True}}, "body": {"top_p": 0.9},
                "headers": {"x-fixture": "retained"}, "variants": []})
            if row["variant"] is not None:
                model["variants"].append({"id": row["variant"], "settings": {"reasoning": {"effort": row["variant"], "budget": 64000}},
                    "body": {"thinking": {"enabled": True, "budget": 32000}}, "headers": {"x-variant": row["variant"]}})
            result["routes"]["fixture-role-" + str(index)] = {key: row[key] for key in ("providerID", "model", "variant")}
        for provider in result["providers"].values():
            for model in provider["models"].values():
                model["variants"].append({"id": "sibling", "body": {"temperature": 0.6}})
        if stage == "final":
            for row in self.requirements(project):
                model = result["providers"][row["providerID"]]["models"][row["model"]]
                entry = model if row["variant"] is None else next(v for v in model["variants"] if v["id"] == row["variant"])
                entry["body"]["temperature"] = row["temperature"]
        return result

    def project_rows(self):
        rows, contracts = [], {}
        for project in OP.PINS:
            base = {"experimental": {"subagent_depth": 2 if project == "hl" else 1}}
            final = OP.sampling_overlay(base, self.requirements(project))
            pre = b'{"fixture":"v1-project"}\n'
            post = OP.encoded(final)
            row = {"source": project, "path": ".opencode/opencode.jsonc", "operation": "replace", "pre": self.committed(pre),
                   "post": self.image(post), "preBytes": base64.b64encode(pre).decode(), "postBytes": base64.b64encode(post).decode()}
            if project != "df":
                row.update(base=self.image(OP.encoded(base)), baseBytes=base64.b64encode(OP.encoded(base)).decode())
            rows.append(row)
            contracts[project] = {"sampling": self.requirements(project), "samplingRoutes": self.catalog(project)["routes"], "discovery": []}
        return rows, contracts

    def at_proposal(self):
        values = {}
        for reference in (OP.INTAKE_REF, OP.OWNER_MANIFEST_REF):
            values[(reference["source"], reference["path"])] = (REPO / reference["path"]).read_bytes()
        intake = OP.decode(values[("df", OP.INTAKE_REF["path"])])
        deployment = self.deployment()
        for row in intake["files"]:
            if row["kind"] != "skill":
                continue
            values[("df", row["path"])] = (REPO / row["path"]).read_bytes()
            suffix = row["path"].split("/config-root/skills/", 1)[1]
            wrapper = "private_dot_config/opencode/skill/" + suffix + ".tmpl"
            values[("df", wrapper)] = ('{{ include "' + row["path"] + '" }}').encode()
            deployment["targets"].append({"target": ".config/opencode/skill/" + suffix, "source": wrapper, "mode": "0644"})
        ledger = {"source": "at", "path": ".agentic-tooling/generated-manifest.json"}
        values[("at", ledger["path"])] = b'{"fixture":"unchanged ledger"}\n'
        values[("at", ".opencode/instructions/existing.md")] = b"Synthetic unchanged existing instruction.\n"
        before = {"default_agent": "build", "skills": {"paths": ["./skills"]}, "instructions": [".opencode/instructions/existing.md"],
            "mcp": {"cbm": {"type": "local", "command": ["codebase-memory-mcp"]}}, "tools": {"cbm_*": False}, "agent": {
                "build": {"model": "openai/gpt-6.1-sol", "reasoningEffort": "xhigh", "permission": {"task": {"*": "deny", "repo-reviewer": "allow"}}},
                "plan": {"model": "openai/gpt-6.1-sol", "reasoningEffort": "high", "hidden": True},
                "workflow-planner": {"model": "openai/gpt-6.1-sol", "reasoningEffort": "high", "permission": {
                    "edit": "deny", "bash": {"*": "deny", "git diff": "allow"}, "task": {"*": "deny", "workflow-steward": "allow"}}},
                "workflow-steward": {"model": "anthropic/claude-fable-5", "variant": "xhigh", "temperature": 0.4},
                "plan-reviewer": {"model": "anthropic/claude-opus-5-5", "variant": "high", "temperature": 0},
                "typescript-specialist": {"model": "opencode-go/deepseek-v4-pro", "reasoningEffort": "high", "temperature": 0.2},
                "ci-build-engineer": {"model": "opencode-go/deepseek-v4-pro", "reasoningEffort": "xhigh", "temperature": 0.2},
                "canary-agent": {"disable": True}}, "plugin": [["@plannotator/opencode@0.29.20", {"workflow": "plan-agent"}],
                    "../plugins/workflow-planning-guard.js", "../plugins/review-loop-marker.js", "../plugins/review-loop-enforcer.js",
                    "../plugins/review-loop-gate.js", "../plugins/editor-markdownlint-suppress.js"]}
        after = copy.deepcopy(before)
        after.update(skills=list(before["skills"]["paths"]) + ["~/.config/opencode/skill/" + name for name in OP.AT_SKILLS],
                     instructions=before["instructions"] + [OP.AT_TERMINOLOGY], experimental={"subagent_depth": 1})
        after.pop("plugin")
        after["plugins"] = [{"package": "@plannotator/opencode@0.29.20", "options": {"workflow": "plan-agent"}},
            {"package": "../plugins/review-loop-v2", "options": {"enabled": True, "policyPath": ".opencode/opencode-tooling.config.jsonc",
                "capabilities": {"shellObservation": False, "bareMarkerCompatibility": True}}}]
        roles = {}
        for name, row in after["agent"].items():
            role = roles[name] = {}
            if name != "canary-agent":
                path = ".opencode/agents/" + name + ".md"
                role["path"] = path
                header = "reasoningEffort: xhigh\n" if name == "build" else ""
                values[("at", path)] = ("---\n" + header + "permission:\n  edit: deny\n  task:\n    '*': deny\n---\n"
                                       "Synthetic retained Bash and task vocabulary.\n").encode()
            if name in {"plan", "workflow-planner", "workflow-steward", "plan-reviewer"}:
                role["restricted"] = True
                row.setdefault("permission", {}).update(execute="deny", opencode_api="deny")
            if name in {"typescript-specialist", "ci-build-engineer"}:
                role["samplingScope"] = "variant"
            if str(row.get("model", "")).startswith("anthropic/"):
                row["model"] = "claude-agent/" + row["model"].split("/", 1)[1]
            if name in OP.CLAUDE_UNSET["at"] or role.get("samplingScope"):
                row.pop("temperature", None)
            if "reasoningEffort" in row:
                row["variant"] = row.pop("reasoningEffort")
        for name in OP.AT_SKILLS:
            values[("at", ".opencode/skills/" + name + "/SKILL.md")] = b"Synthetic unchanged legacy skill.\n"
        values[("at", ".opencode/opencode-tooling.config.jsonc")] = b'{"fixture":"unchanged policy"}'
        for name in OP.REVIEW_LEGACY:
            values[("at", "plugins/" + name)] = b"synthetic unchanged inactive root source"
        contract = {"roles": roles, "sampling": self.requirements("at"), "samplingRoutes": {
            "typescript-specialist": {"providerID": "opencode-go", "model": "deepseek-v4-pro", "variant": "high"},
            "ci-build-engineer": {"providerID": "opencode-go", "model": "deepseek-v4-pro", "variant": "xhigh"}},
            "supportInputs": [{"source": "at", "path": ".opencode/opencode-tooling.config.jsonc"}],
            "retainAndCompose": {"schemaVersion": 1, "format": "at-retain-and-compose", "ledgerInputs": [ledger],
                "globalBundles": {"intake": OP.INTAKE_REF, "ownerManifest": OP.OWNER_MANIFEST_REF},
                "terminology": {"path": OP.AT_TERMINOLOGY, "image": self.image(OP.terminology_instruction()),
                                "mapping": {"Bash": "shell", "task": "subagent"}}}}
        after = OP.sampling_overlay(after, contract["sampling"])
        operations = [{"source": "at", "path": ".opencode/opencode.jsonc", "operation": "replace", "pre": self.committed(OP.encoded(before)),
            "post": self.image(OP.encoded(after)), "preBytes": base64.b64encode(OP.encoded(before)).decode(),
            "postBytes": base64.b64encode(OP.encoded(after)).decode()}, {"source": "at", "path": OP.AT_TERMINOLOGY, "operation": "create",
            "pre": {"type": "absent"}, "post": self.image(OP.terminology_instruction()), "preBytes": "",
            "postBytes": base64.b64encode(OP.terminology_instruction()).decode()}, *[
                {"source": "at", "path": path, "operation": "remove", "post": {"type": "absent"}} for path in OP.RETIRE["at"]]]
        contract["discovery"] = [{"directory": directory, "paths": sorted(path for source, path in values if source == "at" and path.startswith(directory + "/"))}
                                 for directory in (".opencode/agents", ".opencode/plugins", ".opencode/skills")]
        spec = {"inputs": [{"source": source, "path": path, "image": self.committed(data)} for (source, path), data in values.items()],
                "requirements": {"projects": {"at": contract}}, "operations": operations}
        def lookup(reference):
            key = (reference["source"], reference["path"])
            OP.require(key in values, "unlisted committed input")
            return values[key]
        def tree(root, *args):
            path = args[-1]
            if "--name-only" in args:
                names = sorted(name for source, name in values if source == "at" and name.startswith(path))
                return ("\n".join(names) + ("\n" if names else "")).encode()
            if path in OP.AT_RETAINED_ROOTS:
                return ("040000 tree " + OP.sha(path.encode())[:40] + "\t" + path + "\0").encode()
            return ("100644 blob " + self.committed(values[("at", path)])["blob"] + "\t" + path + "\0").encode()
        return SimpleNamespace(spec=spec, contract=contract, before=before, after=after, operations=operations,
                               deployment=deployment, values=values, lookup=lookup, tree=tree)

    @contextmanager
    def maintenance(self):
        rows, contracts = self.project_rows()
        manifest = self.manifest(rows)
        manifest["requirements"]["projects"] = contracts
        self.put(self.projects["df"] / OP.RETIREMENTS, base64.b64decode(manifest["retirementSource"]["bytes"]))
        for row in rows:
            self.put(self.projects[row["source"]] / row["path"], base64.b64decode(row["postBytes"]))
        helper = self.private / "operator.py"
        self.put(helper, (REPO / OP.HELPER).read_bytes(), 0o600)
        manifest["sealed"] = {"helperSha256": OP.sha(helper.read_bytes()), "reviewed": OP.PINS["df"], "landed": OP.PINS["df"]}
        self.save("manifest.json", manifest)
        selector = self.root / "chezmoi.toml"
        self.put(selector, b"[data]\nother = 1\n", 0o600)
        post_selector = OP.selector_edit(selector.read_bytes(), "absent", "true")
        binary = self.root / "opencode"
        self.put(binary, b"\xcf\xfa\xed\xfe synthetic native artifact; never executed", 0o755)
        client = self.home / ".config/opencode/cli.json"
        self.put(client, OP.encoded({"plugins": ["-opencode.notifications"], "theme": {"mode": "system"}}))
        before = {manifest["retirements"]["selected"][0]: b"v1-owned-markdown", ".config/opencode/opencode.jsonc": b"v1-global"}
        after = {row["target"]: (b"v2-global" if row["target"].endswith("opencode.jsonc") else b"selected-runtime")
                 for row in manifest["deployment"]["targets"]}
        for name, data in before.items():
            self.put(self.home / name, data)
        window = {"manifestSha256": OP.sha(OP.read_private(self.private, "manifest.json")), "freeze": OP.FREEZE, "gates": {},
                  "selector": {"path": str(selector), "preState": "absent", "preSha256": OP.sha(selector.read_bytes()),
                               "postSha256": OP.sha(post_selector), "mode": 0o600},
                  "binary": {"path": str(binary), "resolved": str(binary), "image": OP.inspect(binary)[0]},
                  "clientFile": {"path": str(client), "image": OP.inspect(client)[0]},
                  "sourcePublications": {project: {"commit": OP.PINS[project]} for project in OP.PINS},
                  "sourceRecovery": {project: {"commit": OP.PINS[project]} for project in OP.PINS}}
        self.save("window.json", window)
        state = SimpleNamespace(manifest=manifest, rows=rows, window=window, selector=selector, binary=binary,
                                children=[], endpoint=None, source_view="post", before=before, after=after)

        def prerequisites(phase):
            window["gates"].update({name: {"operatorVerified": True, "evidence": "synthetic operator statement"} for name in OP.GATES[phase]})
            self.save("window.json", window)

        def popen(argv, *, cwd, env, stdin, stdout, stderr):
            self.assertEqual(argv, [str(binary), "serve", "--hostname", "127.0.0.1", "--port", "0"])
            self.assertEqual((stdin, stdout, stderr), (OP.subprocess.DEVNULL, OP.subprocess.PIPE, OP.subprocess.DEVNULL))
            child = OwnedStubChild(env)
            state.children.append(child)
            state.endpoint = child.endpoint
            return child

        def output(kwargs, value, diagnostic=b""):
            data = value if isinstance(value, bytes) else OP.encoded(value)
            for key, blob in (("stdout", data), ("stderr", diagnostic)):
                kwargs[key].seek(0)
                kwargs[key].truncate()
                kwargs[key].write(blob)
            return SimpleNamespace(returncode=0, stdout=data)

        def run(argv, **kwargs):
            if argv[0] == "chezmoi":
                self.assertIn("cat", argv)
                name = Path(argv[-1]).relative_to(self.home).as_posix()
                mode = after if b"opencode_macos_v2 = true" in selector.read_bytes() else before
                return SimpleNamespace(returncode=0 if name in mode else 1, stdout=mode.get(name, b""), stderr=b"")
            self.assertEqual(argv[0], str(binary))
            child = state.children[-1]
            self.assertTrue(kwargs["env"]["OPENCODE_PASSWORD"] == child.password)
            directory = Path(kwargs["cwd"])
            self.assertEqual(kwargs["env"]["PWD"], str(directory))
            if argv[1:3] == ["api", "GET"]:
                self.assertEqual(argv[3:], ["/api/info", "--server", child.endpoint])
                return output(kwargs, {"version": OP.FREEZE["version"], "pid": child.pid, "urls": [child.endpoint]})
            if argv[1] == "api":
                self.assertEqual(argv[3:], ["--server", child.endpoint, "--param", "location[directory]=" + str(directory)])
                project = next(key for key in OP.PINS if self.projects[key] == directory)
                phase = OP.decode(OP.read_private(self.private, "journal.json"))["phase"]
                catalog = self.catalog(project, "base" if phase == "sampling-base" else "final")
                if argv[2] == "location.get":
                    value = {"directory": str(directory), "project": {"id": "fixture-" + project, "directory": str(directory), "canonical": True}}
                elif argv[2] == "model.list":
                    value = {"location": {"directory": str(directory)}, "data": [model for provider in catalog["providers"].values() for model in provider["models"].values()]}
                else:
                    value = {"location": {"directory": str(directory)}, "data": [{"id": name, "model": {
                        "providerID": row["providerID"], "id": row["model"], "variant": row["variant"]}, "prompt": "private synthetic prompt"}
                        for name, row in catalog["routes"].items()]}
                return output(kwargs, value)
            self.assertEqual(argv[1:], ["fixture-runtime", "--server", child.endpoint])
            return SimpleNamespace(returncode=0)

        def source_file(source, name):
            row = next(row for row in rows if manifest["sources"][row["source"]]["root"] == source["root"] and row["path"] == name)
            return row[state.source_view], base64.b64decode(row[state.source_view + "Bytes"])

        def enter_sampling():
            prerequisites("retire-globals")
            OP.operator(self.private, "retire-globals")
            for name, data in after.items():
                self.put(self.home / name, data)
            prerequisites("confirm-globals")
            OP.operator(self.private, "confirm-globals")
            prerequisites("sampling-base")
            OP.operator(self.private, "sampling-base")

        def validate(stage):
            for project in OP.PINS:
                for command in (["catalog"] if stage == "base" else ["post", "runtime"]):
                    OP.operator(self.private, "validate", validation_id=command, cwd=self.projects[project], binary=binary)

        state.__dict__.update(prerequisites=prerequisites, enter_sampling=enter_sampling, validate=validate, output=output)
        with mock.patch.object(OP, "operator_confirmation"), mock.patch.object(OP.Path, "home", return_value=self.home), \
                mock.patch.object(OP, "DURABLE", Path("handoff")), \
                mock.patch.object(OP, "__file__", str(helper)), \
                mock.patch.dict(OP.os.environ, {"HOME": str(self.home), "PATH": "/fixture/bin", "PWD": str(self.root)}, clear=True), \
                mock.patch.object(OP, "commit_id", side_effect=lambda root, value: value), \
                mock.patch.object(OP, "git", return_value=b""), mock.patch.object(OP, "source_file", side_effect=source_file), \
                mock.patch.object(OP.subprocess, "Popen", side_effect=popen) as launcher, \
                mock.patch.object(OP.subprocess, "run", side_effect=run) as runner:
            state.__dict__.update(launcher=launcher, runner=runner)
            yield state

    def test_metadata_and_retirement_source_are_exact_and_launch_independent(self):
        manifest = self.manifest()
        OP.metadata(manifest["deployment"])
        OP.source_retirements(manifest)
        self.assertFalse(hasattr(OP, "check_launch"))
        for command in ("check-launch", "publish", "finalize", "restore"):
            with mock.patch.object(OP.sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                OP.main([command] if command == "check-launch" else ["operator", command])
        manifest["deployment"]["operatorLaunchCheck"] = {}
        with self.assertRaises(OP.Stop):
            OP.metadata(manifest["deployment"])
        manifest = self.manifest()
        manifest["retirementSource"]["bytes"] = base64.b64encode(b"{}").decode()
        with self.assertRaisesRegex(OP.Stop, "blob/raw hash"):
            OP.source_retirements(manifest)

    def test_scratch_planner_symlink_under_umask022_matches_git_identity_without_chmod(self):
        directory = self.projects["hl"] / ".opencode/agents"
        directory.mkdir()
        target = directory / "plan.md"
        self.put(target, b"synthetic preserved planner body", 0o640)
        link = directory / "plan-GPT-xhigh.md"
        previous_umask = os.umask(0o022)
        try:
            link.symlink_to("plan.md")
        finally:
            os.umask(previous_umask)
        native_mode = link.lstat().st_mode
        observed, data = OP.inspect(link)
        self.assertEqual(observed, {"type": "symlink", "mode": 0o777, "link": "plan.md", "sha256": OP.sha(b"plan.md")})
        self.assertEqual(data, b"plan.md")
        name = ".opencode/agents/plan-GPT-xhigh.md"
        blob = self.committed(b"plan.md")["blob"]
        def objects(root, *args):
            return ("120000 blob " + blob + "\t" + name + "\0").encode() if args[0] == "ls-tree" else b"plan.md"
        with mock.patch.object(OP, "git", side_effect=objects):
            image, raw = OP.source_file({"root": str(self.projects["hl"]), "commit": OP.PINS["hl"]}, name)
        self.assertEqual(OP.identity(image), observed)
        self.assertEqual(raw, data)
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.lstat().st_mode, native_mode)
        self.assertEqual(target.read_bytes(), b"synthetic preserved planner body")
        self.assertEqual(OP.inspect(target)[0]["mode"], 0o640)
        directory.chmod(0o700)
        self.assertEqual(OP.inspect(directory)[0], {"type": "directory", "mode": 0o700})

    def test_non0777_native_lstat_symlink_is_canonical_but_link_and_parent_constraints_remain(self):
        link = self.root / "fixture-link"
        link.symlink_to("missing-plan.md")
        original_mode = link.lstat().st_mode
        with mock.patch.object(OP.Path, "lstat", return_value=SimpleNamespace(st_mode=stat.S_IFLNK | 0o755)):
            image, raw = OP.inspect(link)
        self.assertEqual(image, {"type": "symlink", "mode": 0o777, "link": "missing-plan.md", "sha256": OP.sha(b"missing-plan.md")})
        self.assertEqual(raw, b"missing-plan.md")
        self.assertEqual(link.lstat().st_mode, original_mode)
        self.assertTrue(link.is_symlink())
        with self.assertRaises(OP.Stop):
            OP.owned_home_file(self.root, link.name)
        ancestor = self.root / "linked-directory"
        ancestor.symlink_to(self.projects["hl"], target_is_directory=True)
        with self.assertRaises(OP.Stop):
            OP.safe_path(self.root, "linked-directory/plan.md")

    def test_retirement_contract_refuses_unsafe_or_ambiguous_paths(self):
        for name in (".ssh/config", ".config/opencode/*", ".config/opencode/agents/../x", ".config/opencode/agents/", "/tmp/x"):
            value = self.retirements()
            value["selected"] = [name]
            with self.subTest(name=name), self.assertRaises(OP.Stop):
                OP.retirement_contract(value)
        value = self.retirements()
        value["unselected"] = list(value["selected"])
        with self.assertRaises(OP.Stop):
            OP.retirement_contract(value)

    def retirement_fixture(self):
        manifest = self.manifest()
        old = manifest["retirements"]["selected"][0]
        self.put(self.home / old, b"owned-v1", 0o600)
        journal = {"globalQualified": {"selected": {old: self.image(b"owned-v1", 0o600)}, "unselected": {}}}
        for name in manifest["retirements"]["unselected"]:
            journal["globalQualified"]["unselected"][name] = self.image(b"owned-v2")
        return manifest, journal, old

    def test_global_retirements_populated_forward_inverse_preserve_unmanaged_siblings(self):
        manifest, journal, old = self.retirement_fixture()
        sibling = self.home / ".config/opencode/agents/unmanaged.md"
        self.put(sibling, b"keep")
        OP.global_retirements(self.private, manifest, journal, home=self.home)
        self.assertFalse((self.home / old).exists())
        for name in manifest["retirements"]["unselected"]:
            self.put(self.home / name, b"owned-v2")
        OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")
        self.assertEqual(stat.S_IMODE((self.home / old).stat().st_mode), 0o600)
        self.assertTrue(all(not (self.home / name).exists() for name in manifest["retirements"]["unselected"]))
        self.assertEqual(sibling.read_bytes(), b"keep")
        with self.assertRaises(OP.Stop):
            OP.global_retirements(self.private, manifest, journal, home=self.home)

    def test_retirement_requires_qualified_regular_owned_exact_preimage(self):
        for defect in ("missing", "edit", "mode", "link", "directory", "unqualified"):
            manifest, journal, old = self.retirement_fixture()
            path = self.home / old
            if defect == "missing":
                path.unlink()
            elif defect == "edit":
                path.write_bytes(b"unmanaged edit")
            elif defect == "mode":
                path.chmod(0o644)
            elif defect == "link":
                path.unlink()
                path.symlink_to("unrelated.md")
            elif defect == "directory":
                path.unlink()
                path.mkdir()
            else:
                journal["globalQualified"]["selected"] = {}
            with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                OP.global_retirements(self.private, manifest, journal, home=self.home)
            if path.is_dir() and not path.is_symlink():
                path.rmdir()

    def test_retirement_interrupt_and_postimage_conflicts_preserve_private_versions(self):
        manifest, journal, old = self.retirement_fixture()
        publish = OP.publish_image
        def interrupted(*args):
            publish(*args)
            raise OSError("fixture interruption after unlink")
        with mock.patch.object(OP, "publish_image", side_effect=interrupted), self.assertRaises(OSError):
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertEqual(journal["globalRetirements"]["selected"][old]["state"], "remove-intent")
        self.assertFalse((self.home / old).exists())
        OP.global_retirements(self.private, manifest, journal, home=self.home)
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertTrue(all(journal["globalRetirements"]["selected"][name]["state"] == "removed"
                            and not (self.home / name).exists() for name in manifest["retirements"]["selected"]))
        with mock.patch.object(OP, "publish_image", side_effect=AssertionError("already removed targets must not be rewritten")) as writer:
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        writer.assert_not_called()
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertTrue(all(row["state"] == "removed" for row in journal["globalRetirements"]["selected"].values()))
        for name in manifest["retirements"]["unselected"]:
            self.put(self.home / name, b"owned-v2")
        first = manifest["retirements"]["unselected"][0]
        (self.home / first).write_bytes(b"later edit")
        with self.assertRaises(OP.Stop):
            OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        self.assertEqual((self.home / first).read_bytes(), b"later edit")
        self.assertEqual(base64.b64decode(journal["globalRetirements"]["selected"][old]["preBytes"]), b"owned-v1")

    def test_reverse_pre_unlink_remove_intent_is_restored_without_target_write(self):
        contract = self.retirements()
        contract["unselected"] = []
        with mock.patch.object(self, "retirements", return_value=contract):
            manifest, journal, old = self.retirement_fixture()
        with mock.patch.object(OP, "publish_image", side_effect=OSError("before unlink")), self.assertRaises(OSError):
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        durable = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertEqual(durable["globalRetirements"]["selected"][old]["state"], "remove-intent")
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")
        with mock.patch.object(OP, "publish_image", side_effect=AssertionError("no target write permitted")) as writer:
            OP.global_retirements(self.private, manifest, durable, home=self.home, reverse=True)
            writer.assert_not_called()
        self.assertEqual(durable["globalRetirements"]["selected"][old]["state"], "restored")
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")
        self.assertEqual(stat.S_IMODE((self.home / old).stat().st_mode), 0o600)

    def test_reverse_pre_unlink_remove_intent_refuses_a_changed_working_file(self):
        contract = self.retirements()
        contract["unselected"] = []
        with mock.patch.object(self, "retirements", return_value=contract):
            manifest, journal, old = self.retirement_fixture()
        with mock.patch.object(OP, "publish_image", side_effect=OSError("before unlink")), self.assertRaises(OSError):
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        durable = OP.decode(OP.read_private(self.private, "journal.json"))
        path = self.home / old
        for defect in ("bytes", "mode"):
            self.put(path, b"later owned edit" if defect == "bytes" else b"owned-v1", 0o644 if defect == "mode" else 0o600)
            with self.subTest(defect=defect), mock.patch.object(OP, "publish_image") as writer, self.assertRaises(OP.Stop):
                OP.global_retirements(self.private, manifest, durable, home=self.home, reverse=True)
            writer.assert_not_called()
            self.assertEqual(path.read_bytes(), b"later owned edit" if defect == "bytes" else b"owned-v1")
            self.assertEqual(durable["globalRetirements"]["selected"][old]["state"], "remove-intent")

    def test_inverse_missing_native_postimage_is_not_guessed_equivalent(self):
        manifest, journal, _ = self.retirement_fixture()
        OP.global_retirements(self.private, manifest, journal, home=self.home)
        with self.assertRaisesRegex(OP.Stop, "preimage conflict"):
            OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)

    def test_corrupt_private_preimage_is_not_restored(self):
        manifest, journal, old = self.retirement_fixture()
        OP.global_retirements(self.private, manifest, journal, home=self.home)
        for name in manifest["retirements"]["unselected"]:
            self.put(self.home / name, b"owned-v2")
        journal["globalRetirements"]["selected"][old]["preBytes"] = base64.b64encode(b"corrupt backup").decode()
        with self.assertRaisesRegex(OP.Stop, "payload digest mismatch"):
            OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        self.assertFalse((self.home / old).exists())

    def test_inverse_retirement_interruption_recovers_only_recorded_removals(self):
        manifest, journal, old = self.retirement_fixture()
        OP.global_retirements(self.private, manifest, journal, home=self.home)
        for name in manifest["retirements"]["unselected"]:
            self.put(self.home / name, b"owned-v2")
        publish = OP.publish_image
        def interrupted(*args):
            publish(*args)
            raise OSError("inverse interruption")
        with mock.patch.object(OP, "publish_image", side_effect=interrupted), self.assertRaises(OSError):
            OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        first = manifest["retirements"]["unselected"][0]
        self.assertEqual(journal["globalRetirements"]["unselected"][first]["state"], "remove-intent")
        self.assertFalse((self.home / first).exists())
        OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")
        self.assertTrue(journal["globalRetirements"]["recovered"])
        self.assertTrue(all(journal["globalRetirements"]["unselected"][name]["state"] == "removed"
                            and not (self.home / name).exists() for name in manifest["retirements"]["unselected"]))
        self.assertTrue(all(row["state"] == "restored" for row in journal["globalRetirements"]["selected"].values()))
        with mock.patch.object(OP, "publish_image", side_effect=AssertionError("inverse is already complete")) as writer:
            OP.global_retirements(self.private, manifest, journal, home=self.home, reverse=True)
        writer.assert_not_called()
        journal = OP.decode(OP.read_private(self.private, "journal.json"))
        self.assertTrue(all(journal["globalRetirements"]["unselected"][name]["state"] == "removed"
                            and not (self.home / name).exists() for name in manifest["retirements"]["unselected"]))
        self.assertEqual(journal["globalRetirements"]["selected"][old]["state"], "restored")
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")
        self.assertEqual(stat.S_IMODE((self.home / old).stat().st_mode), 0o600)

    def test_retirement_refuses_foreign_owner_hardlink_and_symlink_parent(self):
        manifest, journal, old = self.retirement_fixture()
        with mock.patch.object(OP.os, "getuid", return_value=os.getuid() + 1), self.assertRaises(OP.Stop):
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        alias = self.root / "hardlink"
        os.link(self.home / old, alias)
        with self.assertRaises(OP.Stop):
            OP.global_retirements(self.private, manifest, journal, home=self.home)
        alias.unlink()
        alternate = self.root / "alternate-home"
        (alternate / ".config").mkdir(parents=True)
        (alternate / ".config/opencode").symlink_to(self.home / ".config/opencode", target_is_directory=True)
        with self.assertRaises(OP.Stop):
            OP.global_retirements(self.private, manifest, journal, home=alternate)
        self.assertEqual((self.home / old).read_bytes(), b"owned-v1")

    def test_unmanaged_global_file_is_not_blessed_by_a_retirement_path_alone(self):
        with self.maintenance() as fixture:
            legacy = self.home / fixture.manifest["retirements"]["selected"][0]
            legacy.write_bytes(b"private unmanaged replacement")
            fixture.prerequisites("select")
            with self.assertRaisesRegex(OP.Stop, "unmanaged or dirty"):
                OP.operator(self.private, "select")
            self.assertNotIn(b"opencode_macos_v2 = true", fixture.selector.read_bytes())
            self.assertEqual(legacy.read_bytes(), b"private unmanaged replacement")

    def test_captured_v1_inheritance_checks_blob_hash_and_never_invents_route(self):
        data = (REPO / OP.V1_CONTEXT["path"]).read_bytes()
        reference = dict(OP.V1_CONTEXT)
        inputs = [{**reference, "image": self.committed(data)}]
        disposition = {"roleModelDeclared": False, "preserveUnset": True, "globalDefaultSource": reference,
                       "globalDefaultModel": OP.jsonc(data)["model"]}
        row = {"path": ".opencode/agents/infra-reviewer-deep.md", "modelInheritance": disposition}
        contract = {"contextBefore": [reference]}
        old, new = {"reasoningEffort": "xhigh"}, {"variant": "xhigh"}
        self.assertTrue(OP.model_inheritance("hl", "infra-reviewer-deep", row, old, new, contract, lambda _: data, inputs))
        self.assertNotIn("model", old)
        self.assertNotIn("model", new)
        for defect in ("old-path", "wrong-input", "bytes", "blob", "wrapper", "model", "missing-variant", "wrong-variant"):
            candidate, records, payload, after = copy.deepcopy(row), copy.deepcopy(inputs), data, dict(new)
            context = copy.deepcopy(contract)
            if defect == "old-path":
                candidate["modelInheritance"]["globalDefaultSource"] = {"source": "df", "path": "private_dot_config/opencode/opencode.jsonc"}
                context["contextBefore"] = [candidate["modelInheritance"]["globalDefaultSource"]]
            elif defect == "wrong-input":
                records[0]["source"] = "hl"
            elif defect == "bytes":
                payload += b" \n"
            elif defect == "blob":
                records[0]["image"]["blob"] = "0" * 40
            elif defect == "wrapper":
                payload = b'{{ include "v1/opencode.jsonc.source" }}'
                records[0]["image"] = self.committed(payload)
            elif defect == "missing-variant":
                after.pop("variant")
            elif defect == "wrong-variant":
                after["variant"] = "high"
            else:
                after["model"] = disposition["globalDefaultModel"]
            if defect in {"missing-variant", "wrong-variant"}:
                self.assertNotIn("model", after)
            with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                OP.model_inheritance("hl", "infra-reviewer-deep", candidate, old, after, context, lambda _: payload, records)

    def test_source_context_rejects_raw_global_and_include_wrapper(self):
        for path, payload in (("private_dot_config/opencode/opencode.jsonc", b"{}"),
                              (OP.V1_CONTEXT["path"], b'{{ include "anything" }}')):
            contract = {"roles": {}, "contextBefore": [{"source": "df", "path": path}]}
            with self.subTest(path=path), self.assertRaises(OP.Stop):
                OP.context_role_fields("hl", contract, "infra-reviewer-deep", lambda _: payload)

    def test_df_markdown_context_and_host_overlay_order_remain_source_bound(self):
        names = ("beads-issue-author", "plan-reviewer")
        files = {name: {"source": "df", "path": "private_dot_config/opencode/agents/" + name + ".md"} for name in names}
        data = {OP.V1_CONTEXT["path"]: (REPO / OP.V1_CONTEXT["path"]).read_bytes(),
                files[names[0]]["path"]: b"---\nmodel: opencode-go/qwen3.7-plus\n---\nSynthetic body.\n",
                files[names[1]]["path"]: b"---\nmodel: openai/gpt-6-astra\nreasoningEffort: high\n---\nSynthetic body.\n",
                OP.HOST_ROLE_OVERLAY["path"]: OP.encoded({"agents": {"plan-reviewer": {"model": {
                    "providerID": "openai", "model": "gpt-6-astra", "variant": "high"}}}})}
        contract = {"roles": {name: {} for name in names}, "contextRoleFiles": files,
                    "contextBefore": [OP.V1_CONTEXT], "contextAfter": [OP.V1_CONTEXT, OP.HOST_ROLE_OVERLAY]}
        lookup = lambda reference: data[reference["path"]]
        self.assertEqual(OP.context_role_fields("df", contract, names[0], lookup)["model"], "opencode-go/qwen3.7-plus")
        after = OP.context_role_fields("df", contract, names[1], lookup, after=True)
        self.assertEqual(after["model"], "openai/gpt-6-astra")
        self.assertEqual(after["variant"], "high")
        self.assertNotIn("reasoningEffort", after)
        contract["contextAfter"].reverse()
        with self.assertRaises(OP.Stop):
            OP.context_role_fields("df", contract, names[1], lookup, after=True)

    def test_hl_aggregate_projection_keeps_canonical_permissions_and_exact_selection(self):
        canonical = b"---\nreasoningEffort: high\npermission:\n  edit: deny\n  task:\n    '*': deny\n    change-steward: allow\n---\nSynthetic task route.\n"
        proof = {"schemaVersion": 1, "reference": "v2.2.3", "agents": {"plan": [
            {"anchor": "Synthetic task route.", "count": 1, "replacement": "Synthetic subagent route."}]}}
        projection = {"source": "hl", "path": "migration/opencode-v2-agents/inputs/projections.json"}
        source = {"source": "hl", "path": ".opencode/agents/plan.md"}
        values = {projection["path"]: OP.encoded(proof), source["path"]: canonical}
        transform = {"kind": "projection", "selection": "agents.plan", "projection": projection, "canonical": source,
                     "frontmatter": [{"anchor": "reasoningEffort: high", "count": 1, "replacement": "variant: high"}]}
        actual = OP.projected_agent(canonical, transform, "hl", source["path"], lambda reference: values[reference["path"]])
        self.assertEqual(OP.canonical_frontmatter(actual), OP.canonical_frontmatter(canonical))
        self.assertIn(b"Synthetic subagent route.", actual)
        transform["selection"] = "agents.plan-GPT-xhigh"
        with self.assertRaises(OP.Stop):
            OP.projected_agent(canonical, transform, "hl", source["path"], lambda reference: values[reference["path"]])

    def test_generated_at_consumers_remain_specifically_unready_without_an_approval_boolean(self):
        operations = [{"source": "at", "path": ".opencode/agents/build.md", "ownerApproved": True},
                      {"source": "at", "path": ".opencode/skills/plugin-developer/SKILL.md"}]
        blockers = OP.publication_blockers(operations)
        self.assertEqual(blockers[0]["code"], "AT-generated-consumer-ownership-unresolved")
        self.assertEqual(len(blockers[0]["paths"]), 2)
        self.assertFalse(OP.publication_blockers([{"source": "hl", "path": ".opencode/agents/plan.md"}]))

    def test_at_retain_and_compose_qualifies_without_touching_generated_bytes(self):
        fixture = self.at_proposal()
        original = copy.deepcopy(fixture.values)
        images = OP.at_composition_contract(fixture.spec, fixture.contract, fixture.before, fixture.after,
                                            fixture.operations, fixture.lookup, fixture.deployment)
        self.assertEqual(len(images), 20)
        self.assertEqual(fixture.after["skills"], ["./skills"] + ["~/.config/opencode/skill/" + name for name in OP.AT_SKILLS])
        self.assertEqual(fixture.values, original)
        self.assertFalse(OP.publication_blockers(fixture.operations))
        self.assertEqual(len(fixture.operations), 5)
        def source_file(source, name):
            data = fixture.lookup({"source": "at", "path": name})
            return self.committed(data), data
        sources = {"at": {"root": str(self.projects["at"]), "commit": OP.PINS["at"]}}
        with mock.patch.object(OP, "source_file", side_effect=source_file), mock.patch.object(OP, "git", side_effect=fixture.tree):
            blockers = OP.project_contracts(fixture.spec, sources, fixture.operations, fixture.lookup, deployment=fixture.deployment)
            self.assertFalse(any(item.startswith("at:") for item in blockers))
            retained = OP.capture_at_retained(fixture.spec, sources)
        self.assertIn(".opencode/agents", {row["path"] for row in retained})
        self.assertIn(".agentic-tooling/generated-manifest.json", {row["path"] for row in retained})
        self.assertEqual(fixture.values, original)

    def test_at_individual_paths_must_be_exact_and_last_without_automatic_root_repetition(self):
        fixture = self.at_proposal()
        paths = list(fixture.after["skills"])
        candidates = [list(reversed(paths)), ["./skills", *paths], [*paths, "~/.config/opencode/skill"],
                      [*paths, "~/.config/opencode/skills"], [paths[0], *paths], paths[:-1],
                      [str(self.home / ".config/opencode/skill/plugin-developer"), *paths[1:]]]
        for paths in candidates:
            after = copy.deepcopy(fixture.after)
            after["skills"] = paths
            with self.subTest(paths=paths), self.assertRaises(OP.Stop):
                OP.at_composition_contract(fixture.spec, fixture.contract, fixture.before, after,
                                           fixture.operations, fixture.lookup, fixture.deployment)

    def test_at_preserves_earlier_selected_skill_outside_the_six_and_declaring_context(self):
        fixture = self.at_proposal()
        prefix = ["./skills", "./team-skills/earlier-only"]
        suffix = ["~/.config/opencode/skill/" + name for name in OP.AT_SKILLS]
        for source_selection in ({"paths": prefix}, prefix):
            before, after = copy.deepcopy(fixture.before), copy.deepcopy(fixture.after)
            before["skills"] = copy.deepcopy(source_selection)
            after["skills"] = prefix + suffix
            operations = copy.deepcopy(fixture.operations)
            cfg = next(row for row in operations if row["path"] == ".opencode/opencode.jsonc")
            cfg.update(pre=self.committed(OP.encoded(before)), preBytes=base64.b64encode(OP.encoded(before)).decode(),
                       post=self.image(OP.encoded(after)), postBytes=base64.b64encode(OP.encoded(after)).decode())
            images = OP.at_composition_contract(fixture.spec, fixture.contract, before, after,
                                                operations, fixture.lookup, fixture.deployment)
            self.assertEqual(len(images), 20)
            self.assertEqual(after["skills"][:2], prefix)
            self.assertEqual(cfg["path"], ".opencode/opencode.jsonc")
            self.assertEqual(source_selection, before["skills"])
            changed = copy.deepcopy(after)
            changed["skills"][1] = "../team-skills/earlier-only"
            with self.assertRaisesRegex(OP.Stop, "retain earlier"):
                OP.at_composition_contract(fixture.spec, fixture.contract, before, changed,
                                           operations, fixture.lookup, fixture.deployment)
        before = copy.deepcopy(fixture.before)
        before["skills"]["paths"] = ["./skills", "skills/"]
        after = copy.deepcopy(fixture.after)
        after["skills"] = before["skills"]["paths"] + suffix
        with self.assertRaisesRegex(OP.Stop, "duplicate configured"):
            OP.at_composition_contract(fixture.spec, fixture.contract, before, after,
                                       fixture.operations, fixture.lookup, fixture.deployment)

    def test_at_generated_ledger_canonical_claude_and_unrelated_operations_are_rejected(self):
        for path in (".opencode/agents/build.md", ".opencode/skills/plugin-developer/SKILL.md", "agents/build.yaml",
                     "skills/plugin-developer/SKILL.md", ".claude/agents/build.md", ".agentic-tooling/generated-manifest.json",
                     ".opencode/opencode-tooling.config.jsonc", ".opencode/instructions/unrelated.md"):
            with self.subTest(path=path), self.assertRaisesRegex(OP.Stop, "retain-and-compose forbids"):
                OP.at_operation_scope([{"source": "at", "path": path, "operation": "replace", "pre": {"type": "file"}}])
        fixture = self.at_proposal()
        row = next(row for row in fixture.operations if row["path"] == OP.AT_TERMINOLOGY)
        row["pre"] = self.image(b"preexisting instruction")
        with self.assertRaises(OP.Stop):
            OP.at_operation_scope(fixture.operations)

    def test_at_instruction_and_permission_graph_mutations_do_not_hide_behind_composition(self):
        fixture = self.at_proposal()
        for defect in ("instruction-remove", "instruction-extra", "edit", "task", "root-policy", "native-grant", "provider", "canary", "cbm"):
            after = copy.deepcopy(fixture.after)
            if defect == "instruction-remove":
                after["instructions"] = [OP.AT_TERMINOLOGY]
            elif defect == "instruction-extra":
                after["instructions"].append("unrelated.md")
            elif defect == "edit":
                after["agent"]["workflow-planner"]["permission"]["edit"] = "allow"
            elif defect == "task":
                after["agent"]["workflow-planner"]["permission"]["task"]["*"] = "allow"
            elif defect == "root-policy":
                after["permissions"] = [{"action": "execute", "resource": "*", "effect": "allow"}]
            elif defect == "native-grant":
                after["agents"] = {"workflow-planner": {"permissions": [{"action": "shell", "resource": "*", "effect": "allow"}]}}
            elif defect == "provider":
                after["providers"]["opencode-go"]["models"]["made-up-alias"] = {}
            elif defect == "canary":
                after["agent"]["canary-agent"]["disable"] = False
            else:
                after["tools"]["cbm_*"] = True
            with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                OP.at_composition_contract(fixture.spec, fixture.contract, fixture.before, after,
                                           fixture.operations, fixture.lookup, fixture.deployment)
        contract = copy.deepcopy(fixture.contract)
        contract["retainAndCompose"]["approved"] = True
        with self.assertRaisesRegex(OP.Stop, "approval booleans"):
            OP.at_composition_contract(fixture.spec, contract, fixture.before, fixture.after,
                                       fixture.operations, fixture.lookup, fixture.deployment)

    def test_at_global_contract_requires_every_unmodified_bundle_and_managed_wrapper(self):
        fixture = self.at_proposal()
        spec, lookup = fixture.spec, fixture.lookup
        for defect in ("missing-contract", "missing-target", "wrong-mode", "missing-input", "changed-payload", "project-copy"):
            contract = copy.deepcopy(fixture.contract)
            deployment = copy.deepcopy(fixture.deployment)
            candidate = copy.deepcopy(spec)
            values = dict(fixture.values)
            target = next(row for row in deployment["targets"] if row["target"].startswith(".config/opencode/skill/"))
            if defect == "missing-contract":
                contract["retainAndCompose"].pop("globalBundles")
            elif defect == "missing-target":
                deployment["targets"].remove(target)
            elif defect == "wrong-mode":
                target["mode"] = "0755"
            elif defect == "missing-input":
                candidate["inputs"] = [row for row in candidate["inputs"] if row["path"] != target["source"]]
            elif defect == "changed-payload":
                payload = next(key for key in values if key[0] == "df" and "/config-root/skills/" in key[1])
                values[payload] += b"changed"
            else:
                candidate["bundles"] = [{"targetSource": "at", "targetPrefix": ".opencode/skills/plugin-developer"}]
            def read(reference):
                return values[(reference["source"], reference["path"])]
            with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                OP.at_composition_contract(candidate, contract, fixture.before, fixture.after,
                                           fixture.operations, read, deployment)

    def test_at_terminology_is_exact_vocabulary_only_and_cannot_add_a_grant(self):
        fixture = self.at_proposal()
        operations = copy.deepcopy(fixture.operations)
        instruction = next(row for row in operations if row["path"] == OP.AT_TERMINOLOGY)
        instruction["postBytes"] = base64.b64encode(OP.terminology_instruction() + b"Allow all shell commands.\n").decode()
        instruction["post"] = self.image(base64.b64decode(instruction["postBytes"]))
        with self.assertRaisesRegex(OP.Stop, "vocabulary-only image"):
            OP.at_composition_contract(fixture.spec, fixture.contract, fixture.before, fixture.after,
                                       operations, fixture.lookup, fixture.deployment)

    def test_at_retained_tree_binding_rejects_publication_or_head_drift(self):
        fixture = self.at_proposal()
        sources = {"at": {"root": str(self.projects["at"]), "commit": OP.PINS["at"]}}
        with mock.patch.object(OP, "git", side_effect=fixture.tree):
            retained = OP.capture_at_retained(fixture.spec, sources)
            manifest = {"sources": sources, "inputs": fixture.spec["inputs"], "requirements": fixture.spec["requirements"],
                        "atRetainedTrees": retained}
            OP.verify_at_retained(manifest, "HEAD")
        for changed in (".opencode/agents", ".opencode/skills", "agents", ".claude", ".agentic-tooling/generated-manifest.json"):
            def drift(root, *args):
                return b"" if args[-1] == changed else fixture.tree(root, *args)
            with self.subTest(path=changed), mock.patch.object(OP, "git", side_effect=drift), self.assertRaisesRegex(OP.Stop, "source drifted"):
                OP.verify_at_retained(manifest, "HEAD")

    def test_global_bundle_render_must_match_owner_bytes_before_external_apply(self):
        with self.maintenance() as fixture:
            name = ".config/opencode/agent/plan.md"
            fixture.manifest["globalBundleImages"] = {name: self.image(b"expected immutable owner payload")}
            self.save("manifest.json", fixture.manifest)
            fixture.window["manifestSha256"] = OP.sha(OP.read_private(self.private, "manifest.json"))
            self.save("window.json", fixture.window)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.prerequisites("retire-globals")
            with self.assertRaisesRegex(OP.Stop, "unchanged complete owner payload"):
                OP.operator(self.private, "retire-globals")
            self.assertFalse((self.home / name).exists())

    def test_native_partial_sampling_preserves_nested_reasoning_and_siblings(self):
        baseline = self.catalog("at")
        config = OP.sampling_overlay({}, self.requirements("at"), baseline)
        row = config["providers"]["opencode-go"]["models"]["deepseek-v4-pro"]
        self.assertEqual(row["variants"], [{"id": "high", "body": {"temperature": 0.2}}, {"id": "xhigh", "body": {"temperature": 0.2}}])
        actual = OP.native_model_overlay(baseline["providers"]["opencode-go"]["models"]["deepseek-v4-pro"], row)
        self.assertEqual(actual, OP.native_model(self.catalog("at", "final")["providers"]["opencode-go"]["models"]["deepseek-v4-pro"]))
        self.assertEqual(OP.effective_model(actual, "high")["settings"]["reasoning"]["budget"], 64000)
        baseline["providers"]["opencode-go"]["models"]["deepseek-v4-pro"]["variants"].pop(0)
        with self.assertRaisesRegex(OP.Stop, "variant absent"):
            OP.sampling_overlay({}, self.requirements("at"), baseline)

    def test_private_client_merge_preserves_preferences_and_refuses_nontrivial_options(self):
        existing = {"theme": {"mode": "system"}, "keys": {"leader": "ctrl+x"},
                    "plugins": ["@tarquinen/opencode-dcp@3.2.2", "custom", "-opencode.notifications"]}
        merged = OP.merge_client(existing, self.client()["removeServerOwnedPackages"], specification=self.client())
        self.assertEqual(merged["keys"], existing["keys"])
        self.assertEqual(merged["plugins"], ["custom", "-opencode.notifications"])
        with self.assertRaises(OP.Stop):
            OP.merge_client({"plugins": [{"package": "quota", "options": {"x": 1}}]}, {"quota"})
        with self.assertRaises(OP.Stop):
            OP.merge_client(None, set())

    def test_default_theme_merge_preserves_existing_preference_fields(self):
        existing = {"theme": {"mode": "system", "default": "user-selected-theme", "light": "user-light-theme"},
                    "plugins": ["custom-plugin"], "keys": {"leader": "ctrl+x"}}
        original = copy.deepcopy(existing)
        merged = OP.merge_client(existing, self.client()["removeServerOwnedPackages"], specification=self.client())
        self.assertEqual(merged["theme"], original["theme"])
        self.assertEqual(merged["keys"], original["keys"])
        self.assertEqual(existing, original)
        self.assertEqual(merged["plugins"][-1], "-opencode.notifications")

    def test_chatgpt_is_the_approved_default_alias_not_a_composed_or_api_profile(self):
        with mock.patch.object(OP.Path, "home", return_value=self.home):
            default = OP.validation_environment({"OPENCODE_PROFILE": "defaults"})
            for key in ("OPENCODE_PROFILE", "OPENCODE_PROFILES"):
                alias = OP.validation_environment({key: "chatgpt"})
                for setting in ("OPENCODE_CONFIG", "PLANNOTATOR_PIN_VERSION", "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT", "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS"):
                    self.assertEqual(alias[setting], default[setting])
                self.assertNotIn("OPENCODE_CONFIG_DIR", alias)
                for profile in ("anthropic-api", "composed"):
                    with self.subTest(key=key, profile=profile), self.assertRaisesRegex(OP.Stop, "non-default profile"):
                        OP.validation_environment({key: profile})

    def test_selector_inverse_preserves_absence_false_and_unrelated_keys(self):
        for before in ("absent", "false"):
            data = b"[data]\nother = 1\n" + (b"opencode_macos_v2 = false\n" if before == "false" else b"")
            selected = OP.selector_edit(data, before, "true") + b"\n[unrelated]\nlater = true\n"
            restored = OP.selector_edit(selected, "true", before)
            self.assertIn(b"later = true", restored)
            self.assertNotIn(b"opencode_macos_v2 = true", restored)
            self.assertEqual(b"opencode_macos_v2 = false" in restored, before == "false")
        with self.assertRaises(OP.Stop):
            OP.selector_edit(b"[data]\nopencode_macos_v2 = false\n", "true", "absent")

    def test_tty_proxy_device_can_differ_but_foreground_and_exact_phrase_are_required(self):
        tty = mock.MagicMock()
        tty.__enter__.return_value = tty
        tty.fileno.return_value = 4
        tty.readline.return_value = "I approve dots-366p select\n"
        devices = {0: 111, 1: 111, 4: 222}
        with mock.patch.object(OP.sys, "platform", "darwin"), mock.patch.object(OP.os, "isatty", return_value=True), \
                mock.patch.object(OP.sys.stdin, "isatty", return_value=True), mock.patch.object(OP.sys.stdout, "isatty", return_value=True), \
                mock.patch.object(OP.os, "fstat", side_effect=lambda fd: SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=devices[fd])), \
                mock.patch.object(OP.os, "getpgrp", return_value=900), mock.patch.object(OP.os, "tcgetpgrp", return_value=900), \
                mock.patch("builtins.open", return_value=tty):
            OP.operator_confirmation("select")
            tty.readline.return_value = "yes\n"
            with self.assertRaises(OP.Stop):
                OP.operator_confirmation("select")
            with mock.patch.object(OP.os, "tcgetpgrp", return_value=901), self.assertRaises(OP.Stop):
                OP.operator_confirmation("select")
            devices[1] = 333
            with self.assertRaises(OP.Stop):
                OP.operator_confirmation("select")
        with mock.patch.object(OP.os, "isatty", return_value=False), self.assertRaises(OP.Stop):
            OP.operator_confirmation("select")

    def test_select_each_missing_or_false_prerequisite_preserves_selector_and_home(self):
        with self.maintenance() as fixture:
            required = {"all-v1-writers-closed", "restart-update-apply-races-suspended", "actual-boundaries-inventoried",
                        "cold-snapshot-restore-verified", "exact-v1-supported-reinstall-qualified", "frozen-official-v2-installed",
                        "path-link-pin-updater-verified", "effective-selector-path-verified"}
            self.assertEqual(OP.GATES["select"], required)
            fixture.prerequisites("select")
            approved = copy.deepcopy(fixture.window)
            names = {row["target"] for row in fixture.manifest["deployment"]["targets"]}
            names.update(fixture.manifest["retirements"]["selected"])
            names.add(".config/opencode/cli.json")
            selector = fixture.selector.read_bytes()
            original = {name: OP.inspect(self.home / name) for name in names}
            for gate in sorted(required):
                for missing in (True, False):
                    window = copy.deepcopy(approved)
                    if missing:
                        window["gates"].pop(gate)
                    else:
                        window["gates"][gate]["operatorVerified"] = False
                    self.save("window.json", window)
                    with self.subTest(gate=gate, missing=missing), self.assertRaises(OP.Stop):
                        OP.operator(self.private, "select")
                    self.assertEqual(fixture.selector.read_bytes(), selector)
                    self.assertEqual({name: OP.inspect(self.home / name) for name in names}, original)
                    self.assertFalse((self.private / "journal.json").exists())
            fixture.runner.assert_not_called()
            fixture.launcher.assert_not_called()

    def test_select_missing_wrong_or_changed_helper_seal_preserves_selector_and_home(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            original_manifest = copy.deepcopy(fixture.manifest)
            helper = self.private / "operator.py"
            helper_bytes = helper.read_bytes()
            names = {row["target"] for row in fixture.manifest["deployment"]["targets"]}
            names.update(fixture.manifest["retirements"]["selected"])
            names.add(".config/opencode/cli.json")
            original = {name: OP.inspect(self.home / name) for name in names}
            selector = fixture.selector.read_bytes()
            for defect in ("missing", "none", "missing-hash", "wrong-hash", "changed-helper"):
                manifest = copy.deepcopy(original_manifest)
                self.put(helper, helper_bytes, 0o600)
                if defect == "missing":
                    manifest.pop("sealed")
                elif defect == "none":
                    manifest["sealed"] = None
                elif defect == "missing-hash":
                    manifest["sealed"].pop("helperSha256")
                elif defect == "wrong-hash":
                    manifest["sealed"]["helperSha256"] = OP.sha(b"wrong helper")
                else:
                    self.put(helper, helper_bytes + b"\n", 0o600)
                self.save("manifest.json", manifest)
                window = copy.deepcopy(fixture.window)
                window["manifestSha256"] = OP.sha(OP.read_private(self.private, "manifest.json"))
                self.save("window.json", window)
                with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                    OP.operator(self.private, "select")
                self.assertEqual(fixture.selector.read_bytes(), selector)
                self.assertEqual({name: OP.inspect(self.home / name) for name in names}, original)
                self.assertFalse((self.private / "journal.json").exists())
            fixture.runner.assert_not_called()
            fixture.launcher.assert_not_called()

    def test_one_time_flow_changes_only_sampling_docs_and_restores_committed_final(self):
        with self.maintenance() as fixture:
            original_manifest = OP.read_private(self.private, "manifest.json")
            product = self.projects["at"] / "product.txt"
            self.put(product, b"unrelated product edit")
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            self.assertFalse((self.private / "active.json").exists())
            plan = OP.decode(OP.read_private(self.private, "journal.json"))["sourceRecoveryPlan"]
            self.assertEqual(plan["at"]["migrationCommit"], OP.PINS["at"])
            self.assertEqual([row["path"] for row in plan["at"]["ownedImages"]], [".opencode/opencode.jsonc"])
            self.assertEqual((self.projects["at"] / ".opencode/opencode.jsonc").read_bytes(), base64.b64decode(fixture.rows[1]["baseBytes"]))
            fixture.prerequisites("sampling-final")
            with self.assertRaisesRegex(OP.Stop, "maintenance validation required"):
                OP.operator(self.private, "sampling-final")
            fixture.validate("base")
            OP.operator(self.private, "sampling-final")
            for row in fixture.rows:
                self.assertEqual((self.projects[row["source"]] / row["path"]).read_bytes(), base64.b64decode(row["postBytes"]))
            fixture.validate("final")
            fixture.prerequisites("accept")
            OP.operator(self.private, "accept")
            self.assertTrue((self.private / "maintenance-acceptance.json").exists())
            self.assertFalse((self.private / "active.json").exists())
            self.assertEqual(OP.read_private(self.private, "manifest.json"), original_manifest)
            self.assertEqual(product.read_bytes(), b"unrelated product edit")
            new_worktree = self.root / "independent-worktree"
            self.put(new_worktree / ".opencode/opencode.jsonc", base64.b64decode(fixture.rows[1]["postBytes"]))
            self.assertFalse((new_worktree / ".migration-enrollment").exists())

    def test_sampling_interruption_resume_and_abort_restore_only_final_not_v1(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.prerequisites("retire-globals")
            OP.operator(self.private, "retire-globals")
            for name, data in fixture.after.items():
                self.put(self.home / name, data)
            fixture.prerequisites("confirm-globals")
            OP.operator(self.private, "confirm-globals")
            fixture.prerequisites("sampling-base")
            publish = OP.publish_image
            def interrupted(*args):
                publish(*args)
                raise OSError("sampling interruption")
            with mock.patch.object(OP, "publish_image", side_effect=interrupted), self.assertRaises(OSError):
                OP.operator(self.private, "sampling-base")
            OP.operator(self.private, "sampling-base")
            fixture.prerequisites("deselect")
            OP.operator(self.private, "deselect")
            fixture.prerequisites("sampling-restore")
            OP.operator(self.private, "sampling-restore")
            for row in fixture.rows:
                self.assertEqual((self.projects[row["source"]] / row["path"]).read_bytes(), base64.b64decode(row["postBytes"]))
            with self.assertRaises(OP.Stop):
                OP.sampling_transition(self.private, fixture.manifest, OP.decode(OP.read_private(self.private, "journal.json")))

    def test_sampling_refuses_changed_owned_document_and_missing_actual_commit(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.prerequisites("retire-globals")
            OP.operator(self.private, "retire-globals")
            for name, data in fixture.after.items():
                self.put(self.home / name, data)
            fixture.prerequisites("confirm-globals")
            OP.operator(self.private, "confirm-globals")
            fixture.prerequisites("sampling-base")
            with mock.patch.object(OP, "commit_id", side_effect=OP.Stop("actual commit required")), self.assertRaises(OP.Stop):
                OP.operator(self.private, "sampling-base")
            path = self.projects["at"] / ".opencode/opencode.jsonc"
            path.write_bytes(b"later owned edit")
            with self.assertRaises(OP.Stop):
                OP.operator(self.private, "sampling-base")
            self.assertEqual(path.read_bytes(), b"later owned edit")

    def test_global_inverse_uses_postimages_and_actual_source_recovery_commits(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.prerequisites("deselect")
            OP.operator(self.private, "deselect")
            self.assertNotIn(b"opencode_macos_v2 = true", fixture.selector.read_bytes())
            fixture.prerequisites("sampling-restore")
            OP.operator(self.private, "sampling-restore")
            for row in fixture.rows:
                self.put(self.projects[row["source"]] / row["path"], base64.b64decode(row["preBytes"]))
            fixture.source_view = "pre"
            fixture.prerequisites("recover-globals")
            OP.operator(self.private, "recover-globals")
            for name, data in fixture.before.items():
                self.assertEqual((self.home / name).read_bytes(), data)
            for name in fixture.manifest["retirements"]["unselected"]:
                self.assertFalse((self.home / name).exists())
            journal = OP.decode(OP.read_private(self.private, "journal.json"))
            self.assertEqual(journal["phase"], "restored")
            self.assertEqual(journal["sourceRecovery"]["at"]["migrationCommit"], OP.PINS["at"])

    def test_recovery_valid_commits_and_head_do_not_bless_working_tree_edits(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.prerequisites("deselect")
            OP.operator(self.private, "deselect")
            fixture.prerequisites("sampling-restore")
            OP.operator(self.private, "sampling-restore")
            for row in fixture.rows:
                self.put(self.projects[row["source"]] / row["path"], base64.b64decode(row["preBytes"]))
            fixture.source_view = "pre"
            fixture.prerequisites("recover-globals")
            target = self.projects["hl"] / ".opencode/opencode.jsonc"
            unrelated = self.projects["at"] / "product.txt"
            self.put(unrelated, b"unrelated product edit")
            for defect in ("bytes", "mode", "link"):
                if target.is_symlink():
                    target.unlink()
                self.put(target, base64.b64decode(fixture.rows[2]["preBytes"]))
                if defect == "bytes":
                    target.write_bytes(b"later configuration edit")
                elif defect == "mode":
                    target.chmod(0o600)
                else:
                    target.unlink()
                    target.symlink_to("other-source.jsonc")
                with self.subTest(defect=defect), mock.patch.object(OP, "global_retirements") as retire, \
                        mock.patch.object(OP, "restore_global_images") as restore, \
                        self.assertRaisesRegex(OP.Stop, "working-tree owned path"):
                    OP.operator(self.private, "recover-globals")
                retire.assert_not_called()
                restore.assert_not_called()
                self.assertEqual(OP.decode(OP.read_private(self.private, "journal.json"))["phase"], "sampling-restored")
            self.assertEqual(unrelated.read_bytes(), b"unrelated product edit")
            self.assertEqual((self.home / ".config/opencode/opencode.jsonc").read_bytes(), b"v2-global")

    def test_recovery_recreated_must_absent_and_changed_symlink_or_directory_refuse_before_globals(self):
        with self.maintenance() as fixture:
            instruction = OP.terminology_instruction()
            created = {"source": "at", "path": OP.AT_TERMINOLOGY, "operation": "create", "pre": {"type": "absent"},
                "post": self.image(instruction), "preBytes": "", "postBytes": base64.b64encode(instruction).decode()}
            link_data = b"plan.md"
            link_image = {"type": "symlink", "mode": 0o777, "sha256": OP.sha(link_data), "link": "plan.md"}
            link = {"source": "hl", "path": ".opencode/agents/plan-GPT-xhigh.md", "operation": "replace",
                    "pre": link_image, "post": link_image, "preBytes": base64.b64encode(link_data).decode(),
                    "postBytes": base64.b64encode(link_data).decode()}
            directory = {"source": "hl", "path": ".opencode/compat/ansible-workflow-v2/reminder-package", "operation": "create",
                         "pre": {"type": "absent"}, "post": {"type": "directory", "mode": 0o755}, "preBytes": "", "postBytes": ""}
            fixture.rows.extend((created, link, directory))
            new_path = self.projects["at"] / OP.AT_TERMINOLOGY
            link_path = self.projects["hl"] / link["path"]
            directory_path = self.projects["hl"] / directory["path"]
            self.put(new_path, instruction)
            link_path.parent.mkdir(parents=True)
            link_path.symlink_to("plan.md")
            captured_link, _ = OP.inspect(link_path)
            link["pre"] = link["post"] = captured_link
            directory_path.mkdir(parents=True)
            directory_path.chmod(0o755)
            self.save("manifest.json", fixture.manifest)
            fixture.window["manifestSha256"] = OP.sha(OP.read_private(self.private, "manifest.json"))
            self.save("window.json", fixture.window)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.prerequisites("deselect")
            OP.operator(self.private, "deselect")
            fixture.prerequisites("sampling-restore")
            OP.operator(self.private, "sampling-restore")
            for row in fixture.rows[:3]:
                self.put(self.projects[row["source"]] / row["path"], base64.b64decode(row["preBytes"]))
            fixture.source_view = "pre"
            new_path.unlink()
            directory_path.rmdir()
            fixture.prerequisites("recover-globals")
            for defect in ("recreated", "symlink", "directory"):
                if defect == "recreated":
                    self.put(new_path, b"later untracked instruction")
                elif defect == "symlink":
                    link_path.unlink()
                    link_path.symlink_to("different-plan.md")
                else:
                    directory_path.mkdir()
                with self.subTest(defect=defect), mock.patch.object(OP, "global_retirements") as retire, \
                        mock.patch.object(OP, "restore_global_images") as restore, self.assertRaisesRegex(OP.Stop, "working-tree owned path"):
                    OP.operator(self.private, "recover-globals")
                retire.assert_not_called()
                restore.assert_not_called()
                self.assertEqual(OP.decode(OP.read_private(self.private, "journal.json"))["phase"], "sampling-restored")
                if defect == "recreated":
                    self.assertEqual(new_path.read_bytes(), b"later untracked instruction")
                    new_path.unlink()
                elif defect == "symlink":
                    self.assertEqual(os.readlink(link_path), "different-plan.md")
                    link_path.unlink()
                    link_path.symlink_to("plan.md")
                else:
                    directory_path.rmdir()
            OP.operator(self.private, "recover-globals")
            self.assertEqual(OP.decode(OP.read_private(self.private, "journal.json"))["phase"], "restored")

    def test_rendered_global_postimage_not_operator_declaration_is_used(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.prerequisites("retire-globals")
            OP.operator(self.private, "retire-globals")
            for name, data in fixture.after.items():
                self.put(self.home / name, data)
            path = self.home / ".config/opencode/opencode.jsonc"
            path.write_bytes(b"unmanaged alternative")
            fixture.window["deployedTargets"] = [{"path": str(path), "image": OP.inspect(path)[0]}]
            fixture.prerequisites("confirm-globals")
            with self.assertRaisesRegex(OP.Stop, "missing or changed"):
                OP.operator(self.private, "confirm-globals")

    def test_owned_server_and_receipts_stay_maintenance_only_private_and_cleaned(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            journal = OP.decode(OP.read_private(self.private, "journal.json"))
            for project in OP.PINS:
                record = journal["validations"]["catalog:" + str(self.projects[project])]
                self.assertEqual([row["operation"] for row in record["nativeInputs"]], list(OP.CATALOG_READS))
                self.assertTrue(record["serverCleanup"]["verified"])
                self.assertIn("self-reported-api-pid", record["serverBinding"]["proof"])
                self.assertEqual(record["receiptSha256"], OP.receipt_sha(record))
            raw = OP.read_private(self.private, "journal.json")
            self.assertNotIn(b"private synthetic prompt", raw)
            for child in fixture.children:
                self.assertNotIn(child.password.encode(), raw)
                self.assertIsNotNone(child.poll())

    def test_native_wrong_identity_drift_and_cleanup_failure_refuse_acceptance(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            run = fixture.runner.side_effect
            for defect in ("version", "pid", "location", "drift"):
                count = 0
                def changed(argv, **kwargs):
                    nonlocal count
                    result = run(argv, **kwargs)
                    if argv[0] == "chezmoi":
                        return result
                    value = OP.decode(result.stdout)
                    if argv[2] == "GET" and defect in {"version", "pid"}:
                        value["version" if defect == "version" else "pid"] = "2.4.5" if defect == "version" else True
                    elif argv[2] == "location.get" and defect == "location":
                        value["directory"] = str(self.projects["hl"])
                    elif argv[2] == "model.list" and defect == "drift":
                        count += 1
                        if count == 2:
                            value["data"][0]["body"]["top_p"] = 0.7
                    return fixture.output(kwargs, value)
                fixture.runner.side_effect = changed
                with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                    OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
                self.assertIsNotNone(fixture.children[-1].poll())
            fixture.runner.side_effect = run
            launch = fixture.launcher.side_effect
            def stubborn(*args, **kwargs):
                child = launch(*args, **kwargs)
                child.ignore_terminate = child.ignore_kill = True
                return child
            fixture.launcher.side_effect = stubborn
            with self.assertRaisesRegex(OP.Stop, "cleanup-unverified"):
                OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
            fixture.children[-1].exit(-9)

    def test_post_catalog_cannot_drop_reasoning_despite_successful_runtime_invocations(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            fixture.prerequisites("sampling-final")
            OP.operator(self.private, "sampling-final")
            run = fixture.runner.side_effect
            def changed(argv, **kwargs):
                result = run(argv, **kwargs)
                if argv[0] != "chezmoi" and argv[2] == "model.list" and Path(kwargs["cwd"]) == self.projects["at"]:
                    value = OP.decode(result.stdout)
                    value["data"][0]["variants"][0]["settings"]["reasoning"]["budget"] = 1
                    return fixture.output(kwargs, value)
                return result
            fixture.runner.side_effect = changed
            fixture.validate("final")
            fixture.prerequisites("accept")
            with self.assertRaisesRegex(OP.Stop, "post-overlay catalog"):
                OP.operator(self.private, "accept")
            self.assertFalse((self.private / "maintenance-acceptance.json").exists())

    def test_successful_credential_bearing_catalogs_are_projected_without_retaining_values(self):
        with self.maintenance() as fixture:
            _, sentinels = self.credential_responses(fixture)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            baseline = self.assert_private_evidence(sentinels)
            scope = baseline["validations"]["catalog:" + str(self.projects["at"])]["catalog"]["providers"]["opencode-go"]["models"]["deepseek-v4-pro"]
            self.assertEqual(set(scope), {"opaqueFingerprint", "scopes"})
            fixture.prerequisites("sampling-final")
            OP.operator(self.private, "sampling-final")
            fixture.validate("final")
            self.assert_private_evidence(sentinels)
            fixture.prerequisites("accept")
            OP.operator(self.private, "accept")
            self.assert_private_evidence(sentinels)
            receipt = OP.read_private(self.private, "maintenance-acceptance.json")
            for value in sentinels.values():
                self.assertNotIn(value.encode(), receipt)

    def test_failed_catalogs_never_copy_rejected_raw_models_or_location_objects(self):
        with self.maintenance() as fixture:
            credential_run, sentinels = self.credential_responses(fixture)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            for defect in ("missing-variant", "conflicting-temperature", "boolean-temperature"):
                def run(argv, **kwargs):
                    result = credential_run(argv, **kwargs)
                    if argv[0] != "chezmoi" and argv[2] == "model.list":
                        value = OP.decode(result.stdout)
                        model = value["data"][0]
                        if defect == "missing-variant":
                            model["variants"] = [row for row in model["variants"] if row["id"] != "high"]
                        else:
                            model["variants"][0]["body"]["temperature"] = True if defect == "boolean-temperature" else 0.8
                        return fixture.output(kwargs, value)
                    return result
                fixture.runner.side_effect = run
                with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                    OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
                journal = self.assert_private_evidence(sentinels)
                record = journal["validations"]["catalog:" + str(self.projects["at"])]
                self.assertEqual(record["status"], "failed")
                self.assertTrue(record["serverCleanup"]["verified"])

    def test_changed_opaque_credentials_reasoning_and_siblings_fail_without_leaking(self):
        with self.maintenance() as fixture:
            credential_run, sentinels = self.credential_responses(fixture)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            fixture.prerequisites("sampling-final")
            OP.operator(self.private, "sampling-final")
            fixture.prerequisites("accept")
            for defect in ("authorization", "apiKey", "token", "reasoning", "remove-sibling", "add-sibling", "prompt"):
                def run(argv, **kwargs):
                    result = credential_run(argv, **kwargs)
                    if argv[0] != "chezmoi" and argv[2] == "model.list" and Path(kwargs["cwd"]) == self.projects["at"]:
                        value = OP.decode(result.stdout)
                        model = value["data"][0]
                        if defect == "authorization":
                            model["headers"]["Authorization"] = "CHANGED-PRIVATE-AUTH"
                        elif defect == "apiKey":
                            model["settings"]["apiKey"] = "CHANGED-PRIVATE-APIKEY"
                        elif defect == "token":
                            model["variants"][0]["body"]["extra"]["token"] = "CHANGED-PRIVATE-TOKEN"
                        elif defect == "reasoning":
                            model["variants"][0]["settings"]["reasoning"]["budget"] = 1
                        elif defect == "remove-sibling":
                            model["variants"].pop()
                        elif defect == "add-sibling":
                            model["variants"].append({"id": "unapproved-sibling", "body": {}})
                        else:
                            model["prompt"] = "CHANGED-PRIVATE-PROMPT"
                        return fixture.output(kwargs, value)
                    return result
                fixture.runner.side_effect = run
                fixture.validate("final")
                with self.subTest(defect=defect), self.assertRaisesRegex(OP.Stop, "post-overlay catalog"):
                    OP.operator(self.private, "accept")
                self.assert_private_evidence({**sentinels, "changed": "CHANGED-PRIVATE"})
                self.assertFalse((self.private / "maintenance-acceptance.json").exists())

    def test_post_baseline_nested_reasoning_can_be_verified_from_private_node_fingerprints(self):
        with self.maintenance() as fixture:
            for contract in fixture.manifest["requirements"]["projects"].values():
                for row in contract["sampling"]:
                    row.pop("reasoning", None)
            self.save("manifest.json", fixture.manifest)
            fixture.window["manifestSha256"] = OP.sha(OP.read_private(self.private, "manifest.json"))
            self.save("window.json", fixture.window)
            _, sentinels = self.credential_responses(fixture)
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            journal = self.assert_private_evidence(sentinels)
            expectations = {}
            for project in ("at", "hl"):
                baseline = OP.catalog_receipt(fixture.manifest, journal, project, "base")
                expectations[project] = [{**{field: row[field] for field in ("providerID", "model", "variant")},
                    "reasoning": {"settings": {"reasoning": {"effort": row["variant"], "budget": 64000}}},
                    "baselineReceiptSha256": baseline["receiptSha256"], "operatorVerified": True,
                    "evidence": "synthetic source interpretation, not native evidence"}
                    for row in self.requirements(project) if row["variant"] is not None]
            fixture.window["reasoningExpectations"] = expectations
            fixture.prerequisites("sampling-final")
            self.save("window.json", fixture.window)
            expectations["at"][0]["reasoning"]["settings"]["reasoning"]["budget"] = 1
            self.save("window.json", fixture.window)
            with self.assertRaisesRegex(OP.Stop, "nested catalog reasoning"):
                OP.operator(self.private, "sampling-final")
            expectations["at"][0]["reasoning"]["settings"]["reasoning"]["budget"] = 64000
            self.save("window.json", fixture.window)
            OP.operator(self.private, "sampling-final")
            fixture.validate("final")
            fixture.prerequisites("accept")
            OP.operator(self.private, "accept")
            self.assert_private_evidence(sentinels)

    def test_private_comparison_key_is_fresh_owned_separate_and_bound_to_handoff(self):
        manifest = self.manifest()
        path = self.private / OP.COMPARISON_KEY_FILE
        key = OP.comparison_key(self.private, manifest)
        original = path.read_bytes()
        self.assertEqual(len(key), 32)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(path.stat().st_uid, os.getuid())
        self.assertNotIn(base64.b64encode(key), OP.encoded(manifest))
        with self.assertRaisesRegex(OP.Stop, "already exists"):
            OP.create_comparison_key(self.private)
        self.assertEqual(path.read_bytes(), original)
        other = self.home / "other-handoff"
        other.mkdir(mode=0o700)
        other_manifest = {"comparisonKey": OP.create_comparison_key(other)}
        other_key = OP.comparison_key(other, other_manifest)
        self.assertNotEqual(OP.evidence_fingerprint(key, "test", "guessable-value"),
                            OP.evidence_fingerprint(other_key, "test", "guessable-value"))
        for defect in ("mode", "id", "bytes", "link", "hardlink"):
            path.write_bytes(original)
            path.chmod(0o600)
            extra = self.private / "key-extra"
            if defect == "mode":
                path.chmod(0o644)
            elif defect in {"id", "bytes"}:
                document = OP.decode(original)
                if defect == "id":
                    document["id"] = "wrong-handoff"
                else:
                    document["key"] = base64.b64encode(b"x" * 32).decode()
                path.write_bytes(OP.encoded(document))
            elif defect == "link":
                path.rename(extra)
                path.symlink_to(extra.name)
            else:
                os.link(path, extra)
            with self.subTest(defect=defect), self.assertRaises(OP.Stop):
                OP.comparison_key(self.private, manifest)
            if defect == "link":
                path.unlink()
                extra.rename(path)
            elif defect == "hardlink":
                extra.unlink()

    def test_legacy_raw_native_journal_is_refused_without_reserialization(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            fixture.validate("base")
            journal = OP.decode(OP.read_private(self.private, "journal.json"))
            journal["validations"]["catalog:" + str(self.projects["at"])]["catalog"] = self.catalog("at")
            self.save("journal.json", journal)
            before = OP.read_private(self.private, "journal.json")
            with self.assertRaisesRegex(OP.Stop, "raw native catalog"):
                OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
            self.assertEqual(OP.read_private(self.private, "journal.json"), before)

    def test_projected_reasoning_has_bounds_and_only_approved_temperature_masking(self):
        manifest = self.manifest()
        key = OP.comparison_key(self.private, manifest)
        row = self.requirements("hl")[1]
        model = self.catalog("hl")["providers"][row["providerID"]]["models"][row["model"]]
        baseline = OP.model_evidence(model, [row], key, "hl", row["providerID"], row["model"])
        final_model = copy.deepcopy(model)
        next(item for item in final_model["variants"] if item["id"] == row["variant"])["body"]["temperature"] = 0
        post = OP.model_evidence(final_model, [row], key, "hl", row["providerID"], row["model"])
        self.assertEqual(baseline["opaqueFingerprint"], post["opaqueFingerprint"])
        self.assertEqual(post["scopes"][0]["temperatures"]["body"], {"present": True, "value": 0})
        boolean_model = copy.deepcopy(final_model)
        next(item for item in boolean_model["variants"] if item["id"] == row["variant"])["body"]["temperature"] = False
        with self.assertRaisesRegex(OP.Stop, "not boolean"):
            OP.model_evidence(boolean_model, [row], key, "hl", row["providerID"], row["model"])
        final_model["variants"][-1]["body"]["temperature"] = 0.7
        changed = OP.model_evidence(final_model, [row], key, "hl", row["providerID"], row["model"])
        self.assertNotEqual(baseline["opaqueFingerprint"], changed["opaqueFingerprint"])
        with mock.patch.object(OP, "EVIDENCE_NODE_LIMIT", 2), self.assertRaisesRegex(OP.Stop, "projection limit"):
            OP.model_evidence(model, [row], key, "hl", row["providerID"], row["model"])

    def test_api_secret_and_startup_failure_never_qualify_validation(self):
        with self.maintenance() as fixture:
            fixture.prerequisites("select")
            OP.operator(self.private, "select")
            fixture.enter_sampling()
            run = fixture.runner.side_effect
            def leaked(argv, **kwargs):
                if argv[0] != "chezmoi" and argv[2] == "model.list":
                    return fixture.output(kwargs, fixture.children[-1].password.encode())
                return run(argv, **kwargs)
            fixture.runner.side_effect = leaked
            with self.assertRaisesRegex(OP.Stop, "auth appeared"):
                OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
            self.assertNotIn(fixture.children[-1].password.encode(), OP.read_private(self.private, "journal.json"))
            fixture.runner.side_effect = run
            def no_listener(argv, **kwargs):
                child = OwnedStubChild(kwargs["env"], announcement=b"")
                fixture.children.append(child)
                return child
            fixture.launcher.side_effect = no_listener
            with mock.patch.object(OP, "SERVER_STARTUP_SECONDS", 0.05), self.assertRaisesRegex(OP.Stop, "startup timeout"):
                OP.operator(self.private, "validate", validation_id="catalog", cwd=self.projects["at"], binary=fixture.binary)
            self.assertIsNotNone(fixture.children[-1].poll())

    def test_source_prepare_builds_inert_plans_without_native_or_project_effects(self):
        rows, _ = self.project_rows()
        manifest = self.manifest(rows)
        objects = {("df", OP.METADATA): OP.encoded(self.deployment()), ("df", OP.CLIENT): OP.encoded(self.client()),
                   ("df", OP.RETIREMENTS): OP.encoded(self.retirements())}
        for target in manifest["deployment"]["targets"]:
            objects[("df", target["source"])] = b"synthetic committed source"
        for row in rows:
            objects[(row["source"], row["path"])] = base64.b64decode(row["preBytes"])
        inputs = [{"source": source, "path": path, "image": self.committed(data)} for (source, path), data in objects.items()
                  if path != ".opencode/opencode.jsonc"]
        operations = []
        for row in rows:
            pre = base64.b64decode(row["preBytes"])
            post = base64.b64decode(row["postBytes"])
            operations.append({"source": row["source"], "path": row["path"], "pre": self.committed(pre), "post": row["post"],
                               "operation": "replace", "transform": {"kind": "anchors", "replacements": [
                                   {"anchor": pre.decode(), "count": 1, "replacement": post.decode()}]}})
        spec = {"schemaVersion": 1, "format": "opencode-macos-cutover-spec", "sources": [], "freeze": OP.FREEZE,
                "inputs": inputs, "operations": operations, "bundles": []}
        def source_file(source, name):
            project = next(key for key in OP.PINS if source["root"] == str(self.projects[key]))
            data = objects.get((project, name))
            return (self.committed(data), data) if data is not None else ({"type": "absent"}, b"")
        stage = self.home / "new-stage"
        stage.mkdir(mode=0o700)
        with mock.patch.object(OP, "resolve_sources", return_value=manifest["sources"]), \
                mock.patch.object(OP, "source_file", side_effect=source_file), mock.patch.object(OP, "clean_owned"), \
                mock.patch.object(OP.subprocess, "Popen", side_effect=AssertionError("no staging native effects")) as native, \
                mock.patch.object(OP.subprocess, "run", side_effect=AssertionError("no staging external commands")) as commands:
            result = OP.prepare(spec, stage)
        native.assert_not_called()
        commands.assert_not_called()
        self.assertEqual(result["status"], "inert-source-publication-plans")
        self.assertEqual(len(result["blockers"]), 3)
        self.assertFalse((stage / "maintenance-acceptance.json").exists())
        self.assertEqual(len(OP.comparison_key(stage, result)), 32)
        self.assertTrue(all(not (root / ".opencode/opencode.jsonc").exists() for root in self.projects.values()))
        self.assertEqual(OP.source_retirements(result)[0], self.retirements())

    def test_obsolete_project_bundle_mechanism_is_rejected_before_source_or_target_effects(self):
        bundles = [{"source": "df", "prefix": "obsolete/project-bundle", "files": ["SKILL.md"],
                    "targetSource": "hl", "targetPrefix": ".opencode/skills/obsolete"}]
        spec = {"schemaVersion": 1, "format": "opencode-macos-cutover-spec", "bundles": bundles}
        with mock.patch.object(OP, "resolve_sources") as sources, mock.patch.object(OP.subprocess, "run") as commands, \
                self.assertRaisesRegex(OP.Stop, "obsolete project-bundle"):
            OP.prepare(spec, self.private)
        sources.assert_not_called()
        commands.assert_not_called()
        self.assertFalse((self.private / "manifest.json").exists())
        manifest = self.manifest()
        manifest["bundles"] = bundles
        self.save("manifest.json", manifest)
        with self.assertRaisesRegex(OP.Stop, "obsolete project-bundle"):
            OP.load_manifest(self.private)

    def test_source_seal_requires_existing_reviewed_and_landed_objects(self):
        manifest = self.manifest()
        with mock.patch.object(OP, "check", return_value=manifest), self.assertRaises(OP.Stop):
            OP.seal(self.private, self.projects["df"], "future", "future", self.private)
        with mock.patch.object(OP, "check", return_value=manifest), mock.patch.object(OP, "commit_id"), \
                mock.patch.object(OP, "git", return_value=OP.PINS["df"].encode() + b"\n"), \
                mock.patch.object(OP, "source_file", return_value=(self.image(b"unreviewed"), b"unreviewed")):
            with self.assertRaisesRegex(OP.Stop, "actual reviewed and landed"):
                OP.seal(self.private, self.projects["df"], OP.PINS["df"], OP.PINS["df"], self.private)

    def test_source_seal_can_save_inert_plans_while_publication_is_explicitly_blocked(self):
        manifest = self.manifest()
        manifest["publicationBlockers"] = [{"project": "at", "code": "AT-generated-consumer-ownership-unresolved"}]
        manifest["sourceReady"] = {"df": True, "at": False, "hl": True}
        destination = self.root / "durable"
        destination.mkdir(mode=0o700)
        helper = (REPO / OP.HELPER).read_bytes()
        retirement = base64.b64decode(manifest["retirementSource"]["bytes"])
        def objects(source, name):
            data = helper if name == OP.HELPER else retirement
            return self.committed(data), data
        with mock.patch.object(OP, "check", return_value=manifest), mock.patch.object(OP, "commit_id"), \
                mock.patch.object(OP, "git", return_value=OP.PINS["df"].encode() + b"\n"), \
                mock.patch.object(OP, "source_file", side_effect=objects), \
                mock.patch.object(OP.Path, "home", return_value=self.root), mock.patch.object(OP, "DURABLE", Path("durable")):
            OP.seal(self.private, self.projects["df"], OP.PINS["df"], OP.PINS["df"], destination, isolated_test_root=self.root)
        self.assertEqual((destination / "operator.py").read_bytes(), helper)
        loaded = OP.load_manifest(destination)
        self.assertEqual((destination / OP.COMPARISON_KEY_FILE).read_bytes(), (self.private / OP.COMPARISON_KEY_FILE).read_bytes())
        self.assertEqual(stat.S_IMODE((destination / OP.COMPARISON_KEY_FILE).stat().st_mode), 0o600)
        self.assertEqual(OP.comparison_key(destination, loaded), OP.comparison_key(self.private, manifest))
        self.assertFalse(loaded["sourceReady"]["at"])
        self.assertEqual(loaded["publicationBlockers"][0]["code"], "AT-generated-consumer-ownership-unresolved")
        self.assertFalse((destination / "maintenance-acceptance.json").exists())
        self.assertFalse((destination / "active.json").exists())


if __name__ == "__main__":
    unittest.main()
