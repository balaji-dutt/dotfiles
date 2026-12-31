# Claude Code Plugin Reference

Detailed reference for building Claude Code plugins (JSON manifests and
Markdown components). Narrow format corrections use operator-supplied manifest,
hooks, and marketplace documentation snapshots handed off 2026-12-07; their
local digests are recorded by the owner. Original retrieval dates and remote
HTTP identity are unverified. This is not an installed-version or hook-runtime
qualification.

## Plugin Structure

```
plugin-name/
├── .claude-plugin/
│   └── plugin.json           # Plugin metadata
├── agents/                   # Agent definitions
│   └── agent-name.md         # Markdown with YAML frontmatter
├── skills/                   # Skill definitions (optional)
│   └── skill-name/
│       └── SKILL.md
├── hooks/                    # Lifecycle hooks (optional)
│   └── hooks.json
├── han-plugin.yml            # If using Han framework (optional)
└── README.md                 # Documentation
```

## plugin.json

```json
{
  "name": "my-plugin",
  "version": "1.0.0",
  "description": "What this plugin does",
  "author": { "name": "Author Name" },
  "license": "MIT"
}
```

## Agent Definition (agents/agent-name.md)

```markdown
---
name: agent-name
description: What this agent specializes in
model: claude-sonnet-4-20250514
tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
---

# Agent Name

[Agent system prompt / instructions here]

## Capabilities

- [Capability 1]
- [Capability 2]

## Workflow

1. [Step 1]
2. [Step 2]
```

### Frontmatter fields

| Field         | Required | Description            |
| ------------- | -------- | ---------------------- |
| `name`        | Yes      | Kebab-case identifier  |
| `description` | Yes      | 1-2 sentence purpose   |
| `model`       | No       | Override default model |
| `tools`       | No       | List of allowed tools  |

## Skill Definition (skills/skill-name/SKILL.md)

The standard plugin layout uses skill directories. A manifest `skills` value
accepts a directory path or array of directory paths. Plugin manifest `name`,
skill frontmatter naming, and invocation identity are distinct concerns; this
example does not extend the naming contract.

Same structure as standalone skills:

```markdown
---
name: skill-name
description: What this skill does
---

# Skill Name

[Skill instructions]
```

## Hooks Configuration (hooks/hooks.json)

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "prompt",
            "prompt": "Assess completion using $ARGUMENTS. Require evidence that claude plugin validate . passed with 0 errors, 0 warnings, Markdownlint validation on all .md files passed, and the project's other required quality checks passed, even when stop_hook_active is true. Do not run tools or assume missing evidence. Return JSON with ok true only when the evidence satisfies every check; otherwise return ok false and a reason naming the missing or failed check. If a condition genuinely cannot be satisfied, return ok false with impossible true and a reason reporting the unresolved failure, not successful completion. A repeated stop attempt alone does not make a condition impossible."
          }
        ]
      }
    ],
    "SubagentStop": [
      {
        "hooks": [
          {
            "type": "prompt",
            "prompt": "Assess subagent completion using $ARGUMENTS. Require evidence for the task's quality checks even when stop_hook_active is true; do not assume last_assistant_message contains a delivered handback report. Return JSON with ok true only when the evidence satisfies every check; otherwise return ok false and a reason naming the missing or failed check. If a condition genuinely cannot be satisfied, return ok false with impossible true and a reason reporting the unresolved failure, not successful completion. A repeated stop attempt alone does not make a condition impossible."
          }
        ]
      }
    ]
  }
}
```

Hook files use the outer `hooks` wrapper; inline manifest hook values use the
event map itself. Marketplace entry hook values also use an event map, not an
inferred manifest file-path/array shape. This prompt-based check does not run
validation commands or provide deterministic enforcement.

### Hook triggers

| Event | Scope |
| --- | --- |
| `Stop` | Main response stopping; no matcher support |
| `SubagentStop` | Subagent stopping; matchers select agent type, not a tool |
| `PreToolUse` | Before a tool; tool-name matchers such as `Bash`, `Edit`, `Write` |
| `PostToolUse` | Successful tool completion, not response/subagent completion |
| `PostToolUseFailure` | Tool failure, not every runtime error |
| `StopFailure` | Turn ends due to an API error instead of Stop; output is ignored |
| `SessionStart` | Session starts or resumes; command or mcp_tool handlers only |
| `SessionEnd` | Session ending, not response completion |

Input `hook_event_name` and output `hookSpecificOutput.hookEventName` are distinct
fields. Stop is not a catch-all for user interruption or API errors;
`StopFailure` covers API-error turn endings.

## Hook Implementation (prompt handler)

The quality-assessment text lives in the JSON prompt handler above, not a
Markdown hook implementation file. The agent's approved workflow must actually
run `claude plugin validate .` with 0 errors, 0 warnings, Markdownlint validation
on all .md files, and the project's other required checks; every check must
pass. The hook evaluates the available evidence.
Prompt hooks receive hook input through `$ARGUMENTS` and return `ok` / `reason`.
They are model-assisted judgments, not proof that checks ran.

If an independently implemented command hook is chosen, its blocking contract
is top-level `decision: "block"` plus a required `reason`; omission permits
stopping. Do not use that response format for prompt hooks. Account for
`stop_hook_active` so repeated blocking cannot create an unresolvable loop.
A failing quality check still requires repair and re-verification; no hook
example grants permission to skip a required gate.

## Validation

```bash
# Validate plugin structure
claude plugin validate .

# Validate a specific plugin
claude plugin validate /path/to/plugin

# Checks performed:
# - Valid YAML frontmatter in all agents/skills
# - Required frontmatter fields present
# - Proper JSON in configuration files
# - Hook configurations match implementation files
```

## Best Practices

- **Single responsibility**: Each agent/skill does one thing well.
- **Kebab-case naming**: All identifiers use kebab-case.
- **Valid frontmatter**: YAML frontmatter with all required fields.
- **Quality hooks**: Keep actual validation evidence separate from a hook's
  judgment; qualify trigger, decision, recursion, and runtime behavior.
- **Comprehensive README**: Document all agents, skills, hooks, and usage.
- **Semantic versioning**: Update version in plugin.json with each release.

## Marketplace Registration

If publishing to a marketplace, add an entry:

```json
{
  "name": "my-marketplace",
  "owner": { "name": "Author" },
  "plugins": [
    {
      "name": "my-plugin",
      "version": "1.0.0",
      "description": "Plugin description",
      "author": { "name": "Author" },
      "source": { "source": "github", "repo": "user/plugin" },
      "tags": ["tag1", "tag2"]
    }
  ]
}
```

The enclosing marketplace requires `name`, `owner` (with `name`), and `plugins`;
each plugin entry requires `name` and `source`. The repository destination is
the example's existing `user/plugin`, not a newly selected repository or pin.
A full Git URL source uses `{"source":"url","url":"..."}`; plugin-entry
sources and marketplace-source `url`/`git` meanings must not be conflated.
