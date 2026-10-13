import fs from "node:fs";
import { Plugin } from "@opencode/plugin";
import { OpenCode } from "@opencode/client";
import { tool } from "@opencode-ai/plugin";

const record = (kind, data = {}) => fs.appendFileSync("/sandbox/trace.jsonl", JSON.stringify({ kind, ...data }) + "\n");
const names = ["allow", "ask", "deny", "invalid"];
const permission = (name) => `fixture_policy_${name}`;

async function server(ctx) {
  const instance = `v1-${crypto.randomUUID()}`;
  record("setup", { instance, adapter: "v1", directory: ctx.directory, worktree: ctx.worktree, client: typeof ctx.client.session.get, source: import.meta.url });
  const tools = {};
  for (const name of names) {
    tools[`fixture_${name}`] = tool({
      description: `Synthetic ${name} contract`,
      args: { value: tool.schema.string() },
      async execute(args, context) {
        record("validation-entry", { case: name, sessionID: context.sessionID, valueType: typeof args.value });
        if (typeof args.value !== "string") throw new Error("fixture-input-rejected: value must be a string");
        await context.ask({ permission: permission(name), patterns: ["synthetic"], always: ["synthetic"], metadata: { fixture: name } });
        record("effect", { case: name, sessionID: context.sessionID, messageID: context.messageID, value: args.value, directory: context.directory });
        const response = await ctx.client.session.get({ path: { id: context.sessionID } });
        record("client", { sessionID: context.sessionID, valid: response.data?.id === context.sessionID });
        return { output: `fixture-result:${name}:${args.value}`, metadata: { synthetic: true } };
      },
    });
  }
  return {
    tool: tools,
    event({ event }) {
      if (["permission.asked", "permission.replied", "session.created"].includes(event.type)) record("plugin-event", { instance, type: event.type, data: event.properties });
    },
    "permission.ask"(input, output) { record("legacy-permission-hook", { permission: input.permission, status: output.status }); },
    "tool.execute.before"(input) { record("before", { tool: input.tool, sessionID: input.sessionID, callID: input.callID }); },
    "tool.execute.after"(input, output) { record("after", { tool: input.tool, sessionID: input.sessionID, callID: input.callID, output: output.output }); },
    dispose() { record("dispose", { instance, adapter: "v1" }); },
  };
}

async function setup(ctx) {
  const instance = `v2-${crypto.randomUUID()}`;
  record("setup", { instance, adapter: "v2", location: ctx.location, client: typeof ctx.session.get, source: import.meta.url });
  const abort = new AbortController();
  const registrations = [];
  const replies = new Map();
  const waiters = new Map();
  const client = OpenCode.make({ baseUrl: "http://127.0.0.1:43991", headers: { Authorization: `Basic ${Buffer.from("opencode:synthetic-fixture-only").toString("base64")}`, "x-opencode-directory": "/sandbox/project" } });
  function waitForReply(id, signal) {
    if (replies.has(id)) return Promise.resolve(replies.get(id));
    return new Promise((resolve, reject) => {
      const finish = (value, error) => {
        clearTimeout(timer); signal.removeEventListener("abort", canceled); abort.signal.removeEventListener("abort", canceled); waiters.delete(id);
        error ? reject(error) : resolve(value);
      };
      const canceled = () => finish(undefined, new Error("synthetic permission canceled"));
      const timer = setTimeout(() => finish(undefined, new Error("synthetic permission reply timed out")), 30000);
      waiters.set(id, (value) => finish(value));
      signal.addEventListener("abort", canceled, { once: true }); abort.signal.addEventListener("abort", canceled, { once: true });
      if (signal.aborted || abort.signal.aborted) canceled();
    });
  }
  const eventTask = (async () => {
    try {
      for await (const event of ctx.event.subscribe({ signal: abort.signal })) {
        if (["server.connected", "permission.asked", "permission.replied", "session.created"].includes(event.type)) record("plugin-event", { instance, type: event.type, data: event.data });
        if (event.type === "permission.replied") {
          replies.set(event.data.requestID, event.data.reply);
          if (replies.size > 128) replies.delete(replies.keys().next().value);
          waiters.get(event.data.requestID)?.(event.data.reply);
        }
      }
    } catch (error) { if (!abort.signal.aborted) record("subscription-error", { message: String(error) }); }
  })();
  registrations.push(await ctx.tool.transform((editor) => {
    for (const name of names) editor.add({
      name: `fixture_${name}`,
      description: `Synthetic ${name} contract`,
      input: { type: "object", properties: { value: { type: "string" } }, required: ["value"], additionalProperties: false },
      options: { codemode: false, permission: "fixture_discovery" },
      async execute(args, context) {
        record("validation-entry", { case: name, sessionID: context.sessionID, valueType: typeof args.value });
        if (typeof args.value !== "string") throw new Error("fixture-input-rejected: value must be a string");
        const decision = await client.permission.create({ sessionID: context.sessionID, agent: context.agent, action: permission(name), resources: ["synthetic"], metadata: { fixture: name }, source: { type: "tool", messageID: context.messageID, id: context.id } }, { signal: context.signal });
        record("permission-decision", { case: name, sessionID: context.sessionID, requestID: decision.id, effect: decision.effect });
        if (decision.effect === "deny") throw new Error("synthetic permission denied");
        if (decision.effect === "ask" && await waitForReply(decision.id, context.signal) === "reject") throw new Error("synthetic permission rejected");
        if (!["allow", "ask"].includes(decision.effect)) throw new Error("unknown synthetic permission decision");
        record("effect", { case: name, sessionID: context.sessionID, messageID: context.messageID, callID: context.id, value: args.value });
        const session = await ctx.session.get({ sessionID: context.sessionID });
        record("client", { sessionID: context.sessionID, valid: session.id === context.sessionID });
        return { content: `fixture-result:${name}:${args.value}`, metadata: { synthetic: true } };
      },
    });
  }));
  registrations.push(await ctx.tool.hook("execute.before", (input) => { record("before", { tool: input.tool, sessionID: input.sessionID, callID: input.id }); }));
  registrations.push(await ctx.tool.hook("execute.after", (input) => { record("after", { tool: input.tool, sessionID: input.sessionID, callID: input.id, status: input.status }); }));
  registrations.push(await ctx.session.hook("title", (input) => { input.result = "Synthetic fixture"; }));
  registrations.push(await ctx.session.hook("retry", (input) => { input.decision = { retry: false }; }));
  return async () => {
    abort.abort();
    await eventTask;
    replies.clear();
    for (const registration of registrations.reverse()) await registration.dispose();
    record("dispose", { instance, adapter: "v2" });
  };
}

export default { ...Plugin.define({ id: "dotfiles.runtime-fixture", setup }), server };
