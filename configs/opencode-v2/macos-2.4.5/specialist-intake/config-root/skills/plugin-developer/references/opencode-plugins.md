# OpenCode Plugin Reference

Detailed reference for building OpenCode plugins (TypeScript).

Scope: native `@opencode/plugin` 2.4.5, source commit
`891bb1ba27226896e237752663fa4d9e5067ed1d`. This is inactive source-contract
guidance, not installed-host, plugin-loading, or runtime validation. The reference
version is not an adoption pin. The separate review-loop plugin owner reference
is not superseded.

## Plugin Entry Point

```typescript
import { Plugin } from "@opencode/plugin";

export default Plugin.define({
  id: "my-plugin",
  setup(context) {
    const tools = context.tool.transform((editor) => {
      editor.add({
        name: "my-custom-tool",
        description: "Return the supplied example parameters",
        input: {
          type: "object",
          properties: {
            param1: { type: "string", description: "Required text" },
            param2: { type: "number", description: "Optional number" },
          },
          required: ["param1"],
          additionalProperties: false,
        },
        async execute(input, call) {
          call.signal.throwIfAborted();
          await context.permission.assert({
            sessionID: call.sessionID,
            agent: call.agent,
            action: "my-plugin.use",
            resources: ["example"],
            save: ["example"],
            metadata: {},
          });
          return { content: JSON.stringify(input) };
        },
      });
    });
    const before = context.tool.hook("execute.before", async (call) => {
      if (call.tool === "my-custom-tool" && call.input == null) {
        throw new Error("Example input is required");
      }
    });
    const after = context.tool.hook("execute.after", async (call) => {
      if (call.tool === "my-custom-tool" && call.status === "completed") {
        call.result = {
          ...call.result,
          metadata: { ...call.result.metadata, audited: true },
        };
      }
    });
    return async () => {
      await after.dispose();
      await before.dispose();
      await tools.dispose();
    };
  },
});
```

`setup` receives `app`, `location`, `options`, and domain APIs including
`agent`, `tool`, `permission`, `session`, `skill`, and `event`. It returns
cleanup or void, not a configuration object. Registration disposal and setup
cleanup belong to the plugin's resource scope. Reading a tool call's `signal`
opts into cooperative stopping; settle promptly when it aborts.

`permission.assert` resolves on approval and rejects denial/rejection; do not
catch that rejection and present it as successful tool output. The permission
example names a custom action; it does not establish an effective allow rule
or a managed-policy grant. Agent permission rules and managed policies are
separate domains.

## Agent Configuration Options

```jsonc
{
  "agents": {
    "my-agent": {
      "mode": "subagent",
      "description": "Description for agent selection",
      "system": "Agent instructions here...",
      "permissions": [
        { "action": "shell", "resource": "*", "effect": "ask" },
        { "action": "shell", "resource": "my-safe-command*", "effect": "allow" },
        { "action": "shell", "resource": "dangerous-command*", "effect": "deny" }
      ]
    }
  }
}
```

This is an illustrative root-config shape, not an emitted operational config.
Native agent fields are `model`, `request`, `system`, `description`, `mode`,
`hidden`, `color`, `steps`, `disabled`, and `permissions`. Modes include `all`.
The consumer owns effective model/effort/sampling and request overlays; do not
translate legacy thinking or tool flags by renaming keys. Preserve permission
array order and the action/resource/effect distinction.

## Hook Types

| Domain API | Contract | Use case |
| --- | --- | --- |
| `context.tool.hook("execute.before", callback)` | Mutable tool/input plus call identity; async void callback | Validation and input transformation |
| `context.tool.hook("execute.after", callback)` | Completed result or error union plus call identity | Auditing and post-processing |
| `context.tool.transform(callback)` | Editor with list/get/namespace/add/update/remove; disposable registration | Custom tools and tool edits |
| `context.permission.hook("evaluate", callback)` | Session/agent/action/resources; mutable effect/message | Permission evaluation |
| Event domain subscription | Async iterable; scope-owned subscription | Event observation |

Tool callbacks include session, agent, message, call ID, and codemode identity.
An after-hook error branch is not a completed result. Do not invent a generic
`abort` result or claim message/compaction parity from a legacy hook name.

## Custom Tool Schema (Zod)

A Standard Schema V1-compatible Zod version is one schema option, not a native
requirement. The native input also accepts JSON Schema and Effect codecs. Keep
input validation separate from `execute(input, context)` and its `{content,
output, metadata}` result contract. The following are generic Zod exercises;
they do not load or qualify a plugin.

```typescript
import { z } from "zod";

// String enum
z.enum(["option1", "option2", "option3"]);

// Object with optional fields
z.object({
  required: z.string(),
  optional: z.string().optional(),
  withDefault: z.number().default(10),
  described: z.string().describe("Human-readable description"),
});

// Array
z.array(z.string());

// Union
z.union([z.string(), z.number()]);
```

## Distribution

Package as an npm module:

```json
{
  "name": "opencode-plugin-my-plugin",
  "version": "1.0.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "exports": { ".": "./dist/index.js" },
  "peerDependencies": {
    "@opencode/plugin": "2.4.5"
  }
}
```

Register in `opencode.jsonc`:

```jsonc
{
  "plugins": ["opencode-plugin-my-plugin@1.0.0"],
}
```

## Key Constraints

- The server loader validates a default definition with an `id` and `setup`
  (Promise API) or the separate Effect definition.
- Package resolution tries the server entry then root; TUI/RPC/GUI entrypoints
  have separate contracts. Named exports are not categorically forbidden.
- Discovery considers `plugin`/`plugins` children of configuration directories.
  Configured local plugin targets are directories; the loader also retains an
  auto-discovered legacy standalone-file path. Neither proves this example loads.
- Native root config uses plural `plugins`. Nonlocal module loading can resolve
  or add packages; do not invoke loading as a passive read-only verifier.
- Keep asynchronous hook/cleanup work bounded and respect call identity,
  cooperative interruption, and effective permission rules.
- Build/import/loading, authentication, and runtime checks require their own
  authorization and evidence. Inactive preparation performs none of them.
