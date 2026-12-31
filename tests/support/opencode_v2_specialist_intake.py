"""Consumer-only, offline tables for the pinned specialist intake."""

import copy
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat


ROOT = Path(__file__).resolve().parents[2]
B = "configs/opencode-v2/macos-2.4.5/specialist-intake/"
PACKET = ROOT / B
FROZEN = ROOT / "configs/opencode-v2/macos-2.4.5/source-inputs"
PIN = "2b25ddf1fab5d056a6819af59d8ec5176b9cc90a"
GENERATOR = "e5c3140552da31b99e553acb0a49899a66c55d57"
REFERENCE = {"version": "v2.4.5", "commit": "891bb1ba27226896e237752663fa4d9e5067ed1d"}
MANIFEST_SHA = "acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872"
SPECIALISTS = ("agent-engineer", "special-builder")
BUNDLES = {"prompt-engineer": 4, "prompt-optimizer": 3, "skill-creator": 3,
           "skill-reviewer": 2, "plugin-developer": 3, "prompt-evaluator": 5}
PINS = {
    "agents/agent-engineer.md": "df07be4a46c87fbd092e96a0ec513754eaff0d7bb353269111c120b6e961b81e",
    "agents/special-builder.md": "d5bb2c9ca861342bc9b9ce9ce41bdf90e02140bab664f1668419ca2bf334d60b",
    "skills/plugin-developer/SKILL.md": "e249b3eff4c0869ead09972b5bff8d59af56c0310216b19c03ac9a913b9eb865",
    "skills/plugin-developer/references/claude-plugins.md": "26a82ed18866109b26720c27ebdae35d075d48e0b486ada5a2d21ae040087c00",
    "skills/plugin-developer/references/opencode-plugins.md": "2908700abbb308f2fe60cbd28d18b840c4582b50bd041e2cec21e0d94e500351",
    "skills/prompt-engineer/SKILL.md": "bfcb2730845ab62dcd04461bb5810340b726c5e4d0c2f9f415f1049585e06b1c",
    "skills/prompt-engineer/references/authoring-patterns.md": "029b707e756e2343b61256c35cd09539f313519fc88a52d67e45b34cfb65345b",
    "skills/prompt-engineer/references/improvement-checklist.md": "8093e1e869f09c361b3dadeb1538de42b20db7e47e8446a3cf7288a7fa11df96",
    "skills/prompt-engineer/references/model-specific.md": "e66b72d1803da20b9c56987d1a04e0d9c887146ee3f539646c1d16dd1baebb71",
    "skills/prompt-evaluator/SKILL.md": "6426a99176372f3571b9634f4dd671e71e3a4b9f210748b85902959f794f29b1",
    "skills/prompt-evaluator/references/evaluation-rubric.md": "75e208e5e15149372ed15661d07fd23ab47ee20e7f13015918e62fb03ba05287",
    "skills/prompt-evaluator/references/install-promptfoo.ps1": "0db4d113b878256c3bb669ec7c603ec13c40f2d5cfb6a9a348b1a48e996ee3c5",
    "skills/prompt-evaluator/references/install-promptfoo.sh": "63de53962b9091a8deb7e0afa13cd27b146b7a961fd8a03f65fd70c4f0a4ecb3",
    "skills/prompt-evaluator/references/promptfoo-guide.md": "4f32dd8efa56517b422e56afef58ddba4f9507ce9aa592a2d232457bd657b5aa",
    "skills/prompt-optimizer/SKILL.md": "2ce1d81fdef60ebf9aa75059ee2305f66f5336d72a243ce84302f552d6dae4af",
    "skills/prompt-optimizer/references/domain-theories.md": "daa0c5bd63721a0e3885e1e3ff01b892db71f12aa9cf347b406e4da2c80b96d5",
    "skills/prompt-optimizer/references/ears-syntax.md": "29a75f4a89ad4f4f98f1e2ede056089b022156d86373a92edd728b9a42a8a343",
    "skills/skill-creator/SKILL.md": "a3856725393fe4c9379b9f9fb900381343fa020c599029f68975e7fba32bc11e",
    "skills/skill-creator/references/skill-structure.md": "45590ec0c7b8941fabc7e111900203f3383d5bec68085325798b989d63fc44e0",
    "skills/skill-creator/references/testing-guide.md": "67ae3e339391517e1be06961b1bffa8a65a2dea5b8609357960edd327a11fb19",
    "skills/skill-reviewer/SKILL.md": "0a0a2c3daefc0cda0adb218fbf88e8846c6d30c35fd19862e7a161eac2221c50",
    "skills/skill-reviewer/references/review-checklist.md": "6f37e99553e73a64dbb51272a5e7012d679e8d21ef9ad6f9665d2c2478690b3d",
}
PUBLIC_PINS = {
    ".opencode/instructions/mcp-usage.md": "dee53c6c4fc48c82f857d39d1f0636d5fb91c5a01480afe86e96fb0127cde90a",
    ".opencode/instructions/beads-plan-handoff.md": "84fcfa786145d53d1757f3de43cc807665c85d4646f54a338d4e81856377832c",
    ".opencode/instructions/beads-backlog-workflow.md": "080955bb458a35343dcc2b42502d7c41da93671d6acc1e933f181ffd6c731b8d",
    "private_dot_config/opencode/agents/plan-reviewer.md": "9a5d4d3e50394631ec6bd18597b6d85576953c5d5aa9ea1de3d197e1dc53ca20",
    "private_dot_config/opencode/agents/beads-issue-author.md": "8bd8644b7d629a86169d865e567905149dcbca46a698b8c6358d738bb2661dcf",
    ".opencode/agents/beads-backlog-manager.md": "15a8e62e4e1f632ae7fbf0b369a3da5cd959d7ba2526be617e4865b46633d1b2",
    ".opencode/agents/dotfiles-reviewer.md": "ab2e67a1723236b06d9463964c80b4c5fc8bd063a8ba789f26cb750b35f37c65",
    "private_dot_config/opencode/prompts/plan-agent.md": "8b176d3246a3fa835fabc329619d24936a3f9bc16e2e05df4416d05f20d3e629",
    "private_dot_config/opencode/prompts/plan-gpt-xhigh-agent.md": "6ba1aea2fadb86bcc18874873633f1c3d292df40d8e43fd84684591fa5389e5f",
    ".opencode/prompts/build.md": "b8685b51eeed00698eb3ab8bf9d4e231c4478fa4254364ace9d55abc6423903d",
}
FROZEN_PINS = {
    "private_dot_config/opencode/opencode.jsonc.source": "1bceb0c3b4ede57c43c15906c5c21f7a0ff4fad737cca7d7575b13030aeac90d",
    ".opencode/opencode.jsonc.source": "6a4f101f255b21fe91ceba169d6d134617996ed8c2579ab7d39665087ed672eb",
    "private_dot_config/opencode/opencode-profile.sh.source": "43268b47b638fbeb2b65223c1f25552879c00e4c24376e8fc68e3aaf2c64ef75",
    "private_dot_config/opencode/opencode-sync-workspace-overrides.sh.source": "71db32cdb622ac39f41959d8a2bf209b9e8a67421fd43dfabba0e18d1c7f1d11",
}
LOADER_EVIDENCE_SHA = "f8e64b317049e6b542f7131c80aa0fee3959b08421020b7d140c28029a190a6b"
LOADER_LICENSE_SHA = "625f0f619133f89bbbb2abe37369613dfa1885eba1e50d02170deb62bb42cb6b"
LOADER_FRAGMENT_PINS = {
    "config-directory": "c05e2e1c39f82c118f93f32e4a8ec66444fa3c64829a91f4a333ed040a646366",
    "config-explicit": "87a98dd7b72180496223b1de7f7964aad8c6ebad81e1dc4eceff27312931004a",
    "config-scopes": "56ff6dab334abd04586a4b07811f93388bb85f50f31127b14a401609a44b17ad",
    "config-priority": "3d10a3029303996f7040e437164ef72845a6e20532f0e08af73e73afdfa587c6",
    "discovery-names": "2ae3d8edcee97181143cafb2a5b83bd3a780e2b6a3142b82f7ebebea68882b83",
    "discovery-global": "6219f6fbfc90805db749722dda67ed7178ee8fe8295761c7270bbc0b6531f279",
    "discovery-scopes": "6f6b182594b2d9489c2d1c6eeae8611a442c83f7b085a98957f658f52b30e854",
    "agent-load": "eecae9bc3aa015523085d21f3eb381819f9bf00bd9dd0d86d161793c28ffd876",
    "agent-merge": "3783adf0ec7e2bd6adb8f015b1f5aedb6dde68fcd681503d41ba20bb2db69adc",
}
OVERLAY_PINS = {
    "overlays/global-root.jsonc.source": "d8ba1087ca787c89c643b73b7cfbd9a1ca169e9745eb87ce71f41926faad4a06",
    "overlays/host-effective-agents.jsonc.source": "4c81d31fa95c48a7009fdd443c3238e02640a9c72282fa9658768cdcdb48ee98",
    "overlays/dotfiles-project.jsonc.source": "91841914485fa8962d5dacaf910efd87e2f38a2a84bb7e41261f17fb753625f8",
    "overlays/plan-reviewer.md.source": "91902c112553a6b86b9e8f6794040ec15219b5f880a1e5c807e97f210c6910b4",
}
RECIPE_ROLES = [
    ("global-root-documents", "global-config-directory", ["overlays/global-root.jsonc.source"], []),
    ("global-markdown", "global-config-directory", ["config-root/agents/agent-engineer.md",
        "config-root/agents/special-builder.md", "overlays/plan-reviewer.md.source"],
        ["private_dot_config/opencode/agents/beads-issue-author.md"]),
    ("explicit-host-overlay", "explicit-file", ["overlays/host-effective-agents.jsonc.source"], []),
    ("dotfiles-project-documents", "dotfiles-project-directory", ["overlays/dotfiles-project.jsonc.source"], []),
    ("project-markdown", "dotfiles-project-directory", [],
        [".opencode/agents/beads-backlog-manager.md", ".opencode/agents/dotfiles-reviewer.md"]),
]
MODELS = {
    "plan": "openai/gpt-6.1-sol#high", "build": "openai/gpt-6.1-sol#high",
    "Plan-Trial": "openai/gpt-6.1-sol#high",
    "plan-GPT-xhigh": "openai/gpt-6.1-sol#xhigh",
    "agent-engineer": "openai/gpt-6.1-sol#xhigh",
    "special-builder": "openai/gpt-6.1-sol#xhigh",
    "plan-reviewer": "openai/gpt-6-astra#high",
    "beads-issue-author": "opencode-go/qwen3.7-plus",
    "beads-backlog-manager": "opencode-go/qwen3.7-plus",
    "dotfiles-reviewer": "claude-agent/claude-opus-5-5#high",
}
ALIASES = {"bash": "shell", "task": "subagent"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key: " + key)
        result[key] = value
    return result


def strict_json(data):
    return json.loads(data, object_pairs_hook=unique_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def jsonc(data):
    if isinstance(data, bytes):
        data = data.decode("utf-8")
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/|.', data, re.DOTALL)
    clean = "".join(" " if token.startswith(("//", "/*")) else token for token in tokens)
    clean = re.sub(r'"(?:\\.|[^"\\])*"|,\s*(?=[}\]])',
                   lambda match: match[0] if match[0].startswith('"') else "", clean)
    return strict_json(clean)


def exact(actual, expected):
    if type(actual) is not type(expected):
        raise ValueError("strict type")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError("exact keys")
        for key in expected:
            exact(actual[key], expected[key])
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError("exact list")
        for first, second in zip(actual, expected):
            exact(first, second)
    elif actual != expected:
        raise ValueError("exact value")


def safe_read(file_path):
    for item in (file_path, *file_path.parents):
        if item.is_symlink():
            raise ValueError("symlink")
    mode = file_path.stat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o111:
        raise ValueError("inert regular file")
    return file_path.read_bytes()


def portable(name):
    if (not isinstance(name, str) or not name or "\\" in name or ":" in name or
            name.startswith("/") or any(p in ("", ".", "..") for p in name.split("/")) or
            PurePosixPath(name).as_posix() != name):
        raise ValueError("portable path")
    return name


def digest(value):
    value = value.removeprefix("sha256:")
    if not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("digest")
    return "sha256:" + value


def derived_intake(manifest):
    rows = []
    for owner_row in manifest["outputs"]:
        name = owner_row["path"].removeprefix("reference-v2.4.5/")
        if name not in PINS:
            continue
        rows.append({"path": B + "config-root/" + name,
                     "ownerOutputPath": owner_row["path"],
                     "kind": "agent" if name.startswith("agents/") else "skill",
                     "source": owner_row["source"],
                     "sourceDigest": digest(owner_row["sourceDigest"]),
                     "digest": digest(owner_row["digest"])})
    if len(rows) != 22 or len({row["path"] for row in rows}) != 22:
        raise ValueError("owner subset")
    return {"schemaVersion": 1, "format": "dotfiles-native-specialist-intake",
            "owner": {"deliveryCommit": PIN, "generatorCommit": GENERATOR,
                      "reference": REFERENCE,
                      "manifest": {"path": B + "metadata/preparation-manifest.json",
                                   "sha256": MANIFEST_SHA}},
            "payloadRoot": B + "config-root", "files": rows,
            "operationalReady": False, "registrationAllowed": False,
            "activationAllowed": False, "nativeLivePromptfoo": "unavailable-no-legacy-fallback"}


def derived_map(intake, intake_bytes):
    return {"schemaVersion": 1, "format": "dotfiles-native-source-map",
            "ownerDeliveryCommit": PIN, "reference": REFERENCE,
            "ownerManifest": intake["owner"]["manifest"],
            "intake": {"path": B + "metadata/intake.json", "sha256": sha(intake_bytes)},
            "files": [{"path": row["path"], "outputPath": row["ownerOutputPath"],
                       **{key: row[key] for key in ("source", "sourceDigest", "digest")}}
                      for row in intake["files"] if row["kind"] == "agent"]}


def validate(packet=PACKET):
    manifest_bytes = safe_read(packet / "metadata/preparation-manifest.json")
    if sha(manifest_bytes) != MANIFEST_SHA:
        raise ValueError("independent owner manifest pin")
    manifest = strict_json(manifest_bytes)
    exact(manifest["reference"], REFERENCE)
    intake_bytes = safe_read(packet / "metadata/intake.json")
    intake = strict_json(intake_bytes)
    exact(intake, derived_intake(manifest))
    map_bytes = safe_read(packet / "metadata/source-map.json")
    exact(strict_json(map_bytes), derived_map(intake, intake_bytes))
    options = jsonc(safe_read(packet / "overlays/attestation-options.jsonc.source"))
    exact(options, {"enabled": False, "preparedSources": {
        "path": B + "metadata/source-map.json", "sha256": sha(map_bytes)}})
    found = set()
    for directory, folders, files in os.walk(packet / "config-root", followlinks=False):
        for name in (*folders, *files):
            item = Path(directory) / name
            if item.is_symlink():
                raise ValueError("symlink")
        for name in files:
            found.add((Path(directory) / name).relative_to(packet / "config-root").as_posix())
    if found != set(PINS):
        raise ValueError("whole-bundle allowlist")
    for name, expected in PINS.items():
        portable(name)
        if sha(safe_read(packet / "config-root" / name)) != expected:
            raise ValueError("independent payload pin: " + name)
        row = next(row for row in intake["files"] if row["path"] == B + "config-root/" + name)
        if row["digest"] != "sha256:" + expected:
            raise ValueError("emitted digest")
    expected_files = {"config-root/" + name for name in PINS} | {
        "metadata/preparation-manifest.json", "metadata/intake.json", "metadata/source-map.json",
        "metadata/source-documents.json", "overlays/attestation-options.jsonc.source",
        "overlays/global-root.jsonc.source", "overlays/dotfiles-project.jsonc.source",
        "overlays/host-effective-agents.jsonc.source", "overlays/plan-reviewer.md.source",
        "metadata/loader-evidence.json", "metadata/loader-evidence/LICENSE"} | {
        "metadata/loader-evidence/" + name + ".ts.source" for name in LOADER_FRAGMENT_PINS}
    all_files = set()
    for directory, folders, files in os.walk(packet, followlinks=False):
        for name in (*folders, *files):
            if (Path(directory) / name).is_symlink():
                raise ValueError("symlink")
        for name in files:
            item = Path(directory) / name
            safe_read(item)
            all_files.add(item.relative_to(packet).as_posix())
    if all_files != expected_files:
        raise ValueError("intake file allowlist")
    qualify_recipe(packet)
    return intake


def rule(action, resource, effect):
    return {"action": action, "resource": resource, "effect": effect}


def legacy_rules(permission):
    if isinstance(permission, str):
        return [rule("*", "*", permission)]
    rows = []
    for action, value in permission.items():
        action = ALIASES.get(action, action)
        for resource, effect in (value.items() if isinstance(value, dict) else [("*", value)]):
            if effect not in ("ask", "deny", "allow"):
                raise ValueError("permission effect")
            rows.append(rule(action, resource, effect))
    return rows


def legacy_agent(entry):
    result = {key: copy.deepcopy(value) for key, value in entry.items()
              if key not in ("permission", "tools", "prompt", "variant", "reasoningEffort")}
    if "reasoningEffort" in entry:
        raise ValueError("inert reasoningEffort")
    if "prompt" in entry:
        result["system"] = entry["prompt"]
    if "variant" in entry:
        result["model"] = entry["model"] + "#" + entry["variant"]
    result["permissions"] = [rule(ALIASES.get(key, key), "*", "allow" if value else "deny")
                             for key, value in entry.get("tools", {}).items()]
    result["permissions"] += legacy_rules(entry.get("permission", {}))
    return result


def scalar(value):
    if value.startswith('"'):
        return strict_json(value)
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    if value in ("true", "false"):
        return value == "true"
    return value


def markdown(data, *, native=False):
    text = data.decode("utf-8") if isinstance(data, bytes) else data
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError("frontmatter")
    head, body = text[4:].split("\n---\n", 1)
    if native:
        entry, rows, current = {}, [], None
        in_permissions = False
        for line in head.splitlines():
            if line.startswith("#") or not line:
                continue
            if line == "permissions:":
                if in_permissions:
                    raise ValueError("duplicate permissions")
                in_permissions = True
                continue
            match = re.fullmatch(r"  - action: (.+)", line)
            if match and in_permissions:
                current = {"action": scalar(match[1])}
                rows.append(current)
                continue
            match = re.fullmatch(r"    (resource|effect): (.+)", line)
            if match and current is not None:
                if match[1] in current:
                    raise ValueError("duplicate rule key")
                current[match[1]] = scalar(match[2])
                continue
            match = re.fullmatch(r"(description|mode): (.+)", line)
            if not match or match[1] in entry:
                raise ValueError("bounded native frontmatter")
            entry[match[1]] = scalar(match[2])
        for row in rows:
            if set(row) != {"action", "resource", "effect"} or row["effect"] not in ("allow", "ask", "deny"):
                raise ValueError("native rule")
        return {**entry, "permissions": rows, "system": body.lstrip("\n")}
    entry = {}
    stack = [(-2, entry)]
    for line in head.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        match = re.fullmatch(r"\s*(.+?):(?: (.*))?", line)
        if not match:
            raise ValueError("bounded legacy frontmatter")
        while stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        key = scalar(match[1])
        if key in parent:
            raise ValueError("duplicate legacy key")
        parent[key] = {} if match[2] is None else scalar(match[2])
        if match[2] is None:
            stack.append((indent, parent[key]))
    entry["prompt"] = body.lstrip("\n")
    return legacy_agent(entry)


def project_projection(original):
    result = copy.deepcopy(original)
    for entry in result["agent"].values():
        if "reasoningEffort" in entry:
            entry["variant"] = entry.pop("reasoningEffort")
    result["agent"]["dotfiles-reviewer"]["model"] = "claude-agent/claude-opus-5-5"
    result["agents"] = {}
    for name in SPECIALISTS:
        entry = result["agent"].pop(name)
        entry["permission"]["bash"] = {pattern: "ask" if effect == "allow" else effect
                                          for pattern, effect in entry["permission"]["bash"].items()}
        result["agents"][name] = legacy_agent(entry)
    return result


def global_projection(original):
    result = copy.deepcopy(original)
    for name in SPECIALISTS:
        result["agent"].pop(name)
    for entry in result["agent"].values():
        if "reasoningEffort" in entry:
            entry["variant"] = entry.pop("reasoningEffort")
    return result


def compose(documents):
    """Normalize only the declared consumer stream; this is not a runtime engine."""
    agents, global_rows = {}, []
    for label, document in documents:
        overlap = document.get("agents", {}).keys() & document.get("agent", {}).keys()
        if overlap:
            raise ValueError("native/legacy duplicate identity")
        global_rows.extend(rule(ALIASES.get(key, key), "*", "allow" if value else "deny")
                           for key, value in document.get("tools", {}).items())
        global_rows.extend(legacy_rules(document.get("permission", {})))
        global_rows.extend(document.get("permissions", []))
        converted = {name: legacy_agent(value) for name, value in document.get("agent", {}).items()}
        converted.update(copy.deepcopy(document.get("agents", {})))
        for name, entry in converted.items():
            if "variant" in entry:
                raise ValueError("native sibling variant")
            result = agents.setdefault(name, {"permissions": [], "documents": []})
            result["documents"].append(label)
            result["permissions"].extend(entry.pop("permissions", []))
            result.update(entry)
    return {"global": global_rows, "agents": agents, "defaultDepth": 1}


def loader_evidence(packet=PACKET):
    raw = safe_read(packet / "metadata/loader-evidence.json")
    if sha(raw) != LOADER_EVIDENCE_SHA:
        raise ValueError("independent loader evidence pin")
    evidence = strict_json(raw)
    exact(evidence["reference"], REFERENCE)
    exact(evidence["license"], {
        "id": "MIT", "source": "LICENSE", "revision": REFERENCE["commit"],
        "path": "metadata/loader-evidence/LICENSE", "sha256": LOADER_LICENSE_SHA, "bytes": 1065,
        "appliesTo": ["metadata/loader-evidence/" + name + ".ts.source" for name in LOADER_FRAGMENT_PINS],
        "scope": "only the listed upstream loader excerpts; not owner agent/skill payloads or private plugin lineage"})
    try:
        notice = safe_read(packet / evidence["license"]["path"])
    except FileNotFoundError as error:
        raise ValueError("missing loader license notice") from error
    if len(notice) != 1065 or sha(notice) != LOADER_LICENSE_SHA:
        raise ValueError("independent loader license notice pin")
    for row in evidence["fragments"]:
        name = "metadata/loader-evidence/" + row["id"] + ".ts.source"
        exact(row["path"], name)
        data = safe_read(packet / name)
        if sha(data) != LOADER_FRAGMENT_PINS[row["id"]]:
            raise ValueError("independent loader fragment pin")
        if len(data.splitlines()) != row["lastLine"] - row["firstLine"] + 1:
            raise ValueError("loader fragment range")
    return evidence


def qualify_recipe(packet=PACKET, recipe=None):
    if recipe is None:
        recipe = strict_json(safe_read(packet / "metadata/source-documents.json"))
    exact(recipe["reference"], REFERENCE)
    declared = recipe["orderedDocuments"]
    if type(declared) is not list or any(type(row) is not dict for row in declared):
        raise ValueError("recipe stages")
    actual = [{key: row.get(key, [] if key == "publicReferences" else None)
               for key in ("stage", "scope", "paths", "publicReferences")} for row in declared]
    expected = [{"stage": stage, "scope": scope, "paths": paths, "publicReferences": public}
                for stage, scope, paths, public in RECIPE_ROLES]
    try:
        exact(actual, expected)
    except ValueError as error:
        raise ValueError("unqualified recipe stage/scope/path order") from error
    exact(recipe["loaderEvidence"], {"path": "metadata/loader-evidence.json", "sha256": LOADER_EVIDENCE_SHA})
    loader_evidence(packet)
    for field, pins, root in (("publicReferences", PUBLIC_PINS, ROOT), ("frozenInputs", FROZEN_PINS, FROZEN)):
        exact(recipe[field], [{"path": name, "sha256": expected} for name, expected in pins.items()])
        for name, expected in pins.items():
            if sha(safe_read(root / name)) != expected:
                raise ValueError("recipe reference bytes: " + name)
    payloads = {"config-root/agents/" + name + ".md": PINS["agents/" + name + ".md"] for name in SPECIALISTS}
    for name, expected in {**OVERLAY_PINS, **payloads}.items():
        if sha(safe_read(packet / name)) != expected:
            raise ValueError("recipe document bytes: " + name)
    return recipe


def document_stream(packet=PACKET, *, project=True, recipe=None):
    declared = qualify_recipe(packet, recipe)["orderedDocuments"]
    documents = []
    for row in declared:
        stage = row["stage"]
        if not project and row["scope"] == "dotfiles-project-directory":
            continue
        for name, root in [(name, packet) for name in row["paths"]] + [
                (name, ROOT) for name in row.get("publicReferences", [])]:
            data = safe_read(root / name)
            if stage in ("global-markdown", "project-markdown"):
                identity = Path(name.removesuffix(".source")).stem
                native = name.startswith("config-root/agents/")
                documents.append((stage + ":" + identity, {"agents": {identity: markdown(data, native=native)}}))
            else:
                documents.append((stage, jsonc(data)))
    return documents


def normalized_rows(table):
    prompts = {
        "{file:./prompts/plan-agent.md}": "private_dot_config/opencode/prompts/plan-agent.md",
        "{file:~/.config/opencode/prompts/plan-agent.md}": "private_dot_config/opencode/prompts/plan-agent.md",
        "{file:./prompts/plan-gpt-xhigh-agent.md}": "private_dot_config/opencode/prompts/plan-gpt-xhigh-agent.md",
        "{file:./prompts/build.md}": ".opencode/prompts/build.md",
    }
    rows = []
    for name, entry in sorted(table["agents"].items()):
        system = entry["system"]
        body = safe_read(ROOT / prompts[system]) if system in prompts else system.encode()
        rows.append({"id": name, "model": entry["model"], "mode": entry["mode"],
                     "bodySha256": sha(body), "permissionRowCount": len(entry["permissions"]),
                     "permissionsSha256": sha(json.dumps(entry["permissions"], sort_keys=True,
                                                        separators=(",", ":")).encode()),
                     "documents": entry["documents"]})
    return rows


def decision(rows, action, resource, *, auto=False, depth=0):
    if action == "subagent" and depth >= 1:
        return "deny"
    effect = "ask"
    for row in rows:
        if fnmatch.fnmatchcase(action, row["action"]) and fnmatch.fnmatchcase(resource, row["resource"]):
            effect = row["effect"]
    return "allow" if auto and effect == "ask" else effect
