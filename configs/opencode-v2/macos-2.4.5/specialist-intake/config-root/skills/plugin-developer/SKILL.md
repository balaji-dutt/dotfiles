---
name: plugin-developer
description: Build plugins for OpenCode or Claude Code with agents, hooks,
  custom tools, and proper validation workflows
license: MIT
compatibility: opencode
metadata:
  audience: agent-engineers
  workflow: plugin-development
---

# plugin-developer

Develop plugins that extend AI coding assistants with custom agents, lifecycle
hooks, and tools. Supports both OpenCode (TypeScript plugins) and Claude Code
(JSON manifests plus Markdown components) platforms. Confirm the target explicitly.

This inactive OpenCode 2.4.5 projection is qualified against public source commit
`891bb1ba27226896e237752663fa4d9e5067ed1d`. Plugin loading, discovery,
authentication, and runtime behavior have not been exercised. A source-contract
example is not evidence that a plugin or workflow gate runs.

## Use this skill when

- Building a new plugin for OpenCode or Claude Code.
- Adding agents, hooks, or custom tools to an existing plugin.
- Enforcing agentic workflows through plugin hooks.
- Converting a multi-agent workflow design into a plugin implementation.

## Do not use this skill when

- You are creating a standalone skill without hooks/tools (use `skill-creator`).
- You are writing an agent prompt without plugin packaging (use
  `prompt-engineer`).

## Platform detection

Before starting, determine the target platform:

1. **OpenCode**: Confirm the intended version and effective configuration roots;
   inspect `opencode.json` / `opencode.jsonc` and project `.opencode/` inputs.
   A directory's presence alone does not establish the loaded configuration.
2. **Claude Code**: Check for `.claude/` directory or `CLAUDE.md` in the repo.
3. **Both**: If both are present, ask the user which platform to target.

## Plugin architectures

### OpenCode plugins

See `references/opencode-plugins.md` for detailed reference.

**Structure**:

```
plugin-name/
  src/
    index.ts          # Plugin entry point (default export)
  package.json        # npm package metadata
  tsconfig.json       # TypeScript config
```

**Key concepts**:

- The Promise API exports `Plugin` from `@opencode/plugin`. Define
  `Plugin.define({ id, setup(context) })`; setup may return an async cleanup.
- Context exposes domains such as `agent`, `tool`, `permission`, `session`,
  `skill`, and `event`; it is not a returned agent/hooks/tools config object.
- Native agent configuration uses `system`, `permissions`, and mode
  `primary`, `subagent`, or `all`. Consumer-owned model/request overlays are
  separate from this source-contract guidance.
- Register `context.tool.hook("execute.before", ...)` and `"execute.after"`;
  transforms and hooks return disposable registrations.
- Custom tools use `context.tool.transform` with an editor and a schema accepted
  by the native tool contract: JSON Schema, an Effect codec, or Standard Schema V1.
- Distribution can use npm packages with a server/root entrypoint.

**Constraints**:

- Export a definition with `id` and `setup`; qualify additional entrypoints
  against their own host contracts.
- Preserve effective subagent permission rules; do not infer a universal ban
  on child delegation from an agent name or mode.
- Use the tool call's `signal` for cooperative interruption, not invented
  `{ abort: true }` hook results. Preserve permission-assertion rejections.
- Record registration ownership and dispose only resources the plugin owns.

### Claude Code plugins

See `references/claude-plugins.md` for detailed reference.

**Structure**:

```
plugin-name/
  .claude-plugin/
    plugin.json       # Plugin metadata
  agents/             # Agent definitions (markdown + YAML frontmatter)
    agent-name.md
  skills/             # Skill definitions (optional)
    skill-name/
      SKILL.md
  hooks/              # Lifecycle hooks (optional)
    hooks.json
  README.md
```

**Key concepts**:

- Agents and skill instructions use Markdown with YAML frontmatter; the plugin
  manifest and hook configuration use JSON.
- Completion hooks use `Stop` / `SubagentStop`. Prompt hooks evaluate quality
  with an LLM; they are not deterministic validation or proof that checks ran.
- `claude plugin validate` validates structure.
- Marketplace integration via marketplace.json.

## Plugin development workflow

### Step 1: Define scope

Answer:

- What agents does this plugin provide?
- What hooks are needed (quality gates, workflow enforcement)?
- What custom tools are required?
- What permissions does the plugin need?

### Step 2: Create structure

Create the directory layout for the target platform. Include all
required configuration files.

### Step 3: Implement agents

For each agent:

1. Define its mode (primary/subagent).
2. Write its prompt (use `prompt-engineer` skill).
3. Configure model, thinking, and tool permissions.
4. Set permissions and constraints.

### Step 4: Implement hooks (if needed)

For workflow enforcement:

1. Identify trigger points (before/after tool execution, on message, etc.).
2. Write hook logic (validation, gating, transformation).
3. Define failure behavior (block, warn, log).

### Step 5: Implement custom tools (if needed)

For each tool:

1. Define the target platform's input schema. For native OpenCode, use JSON
   Schema, an Effect codec, or a Standard Schema V1 implementation.
2. Implement the tool function.
3. Write a clear description for the agent to understand when to use it.

### Step 6: Validate

- With execution approval, build and test the plugin in an isolated target.
- For Claude Code structural validation, use `claude plugin validate .` under
  that platform's approved workflow; this does not prove hook behavior.
- Both platforms: with execution approval, test all agents, hooks, and tools
  end-to-end in the isolated target.
- Separate static source/schema checks from SDK loading, discovery,
  authentication, permission enforcement, and end-to-end runtime evidence.
- Inactive preparation does not authorize importing, loading, publishing, or
  activating a plugin. Missing runtime evidence stays unverified.

### Step 7: Document

Write a README.md covering:

- What the plugin does.
- How to install it.
- How to use each agent/hook/tool.
- Configuration options.

## Output

Deliver the complete plugin directory ready for installation or publishing.
Include all source files, configuration, and documentation.
