import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import crypto from "node:crypto";
import { test } from "node:test";
import { permissionObservation, terminalTool } from "./contracts.mjs";

test("permission non-delivery requires readiness, correlation, terminal reply and drain", () => {
  const events = [
    { type: "permission.asked", data: { id: "per_fixture", sessionID: "ses_fixture", source: { id: "call_fixture", messageID: "msg_fixture" } } },
    { type: "permission.replied", data: { requestID: "per_fixture", sessionID: "ses_fixture", reply: "once" } },
  ];
  const records = events.map((event) => ({ kind: "plugin-event", ...event })).concat({ kind: "effect", sessionID: "ses_fixture" });
  const input = { events, records, sessionID: "ses_fixture", callID: "call_fixture", drainMilliseconds: 5000, ready: true };
  assert.equal(permissionObservation(input).callID, "call_fixture");
  for (const change of [{ ready: false }, { drainMilliseconds: 4999 }, { events: [] }, { callID: "other" }, { events: [events[0]] }, { records: records.toReversed() }]) assert.throws(() => permissionObservation({ ...input, ...change }));
  assert.equal(terminalTool([{ type: "session.tool.failed", data: { sessionID: "ses_fixture", id: "call_fixture" } }], 2, "ses_fixture", "call_fixture", false)?.type, "session.tool.failed");
  assert.equal(terminalTool([], 1, "ses_fixture", "call_fixture", false), undefined);
});

test("v2 fixture transforms replay without mutation, and disposal aborts subscriptions", async () => {
  const records = [];
  let subscriptionSignal;
  let toolTransform;
  let registrations = 0;
  let disposals = 0;
  let eventClosed = false;
  const context = vm.createContext({ Buffer, crypto, AbortController, setTimeout, clearTimeout });
  const modules = {
    "node:fs": { default: { appendFileSync(_file, text) { records.push(JSON.parse(text)); } } },
    "@opencode/plugin": { Plugin: { define: (value) => value } },
    "@opencode-ai/plugin": { tool: Object.assign((value) => value, { schema: { string: () => ({ type: "string" }) } }) },
    "@opencode/client": { OpenCode: { make: () => ({ permission: { create: async () => ({ id: "per_fixture", effect: "ask" }) } }) } },
  };
  const source = new vm.SourceTextModule(fs.readFileSync(new URL("./plugin.mjs", import.meta.url), "utf8"), { context });
  await source.link(async (name) => {
    assert.ok(modules[name], `unapproved import: ${name}`);
    return new vm.SyntheticModule(Object.keys(modules[name]), function () { for (const [key, value] of Object.entries(modules[name])) this.setExport(key, value); }, { context });
  });
  await source.evaluate();
  const register = async () => { registrations++; return { async dispose() { disposals++; } }; };
  const ctx = {
    location: Object.freeze({ directory: "/synthetic" }), session: { get: async ({ sessionID }) => ({ id: sessionID }), hook: register },
    event: { async *subscribe({ signal }) { subscriptionSignal = signal; try { await new Promise((resolve) => signal.addEventListener("abort", resolve, { once: true })); } finally { eventClosed = true; } } },
    tool: { transform: async (callback) => { toolTransform = callback; return register(); }, hook: register },
  };
  const dispose = await source.namespace.default.setup(ctx);
  const first = []; const second = [];
  toolTransform(Object.freeze({ add: (definition) => first.push(definition) }));
  toolTransform(Object.freeze({ add: (definition) => second.push(definition) }));
  assert.deepEqual(first.map((item) => item.name), second.map((item) => item.name));
  assert.equal(first.length, 4);
  const controller = new AbortController();
  const pending = first.find((item) => item.name === "fixture_ask").execute(Object.freeze({ value: "synthetic" }), Object.freeze({ sessionID: "ses_fixture", agent: "build", messageID: "msg_fixture", id: "call_fixture", signal: controller.signal }));
  await new Promise((resolve) => setImmediate(resolve));
  controller.abort();
  await assert.rejects(pending, /canceled/);
  assert.equal(records.some((item) => item.kind === "effect"), false);
  await dispose();
  assert.equal(subscriptionSignal.aborted, true);
  assert.equal(eventClosed, true);
  assert.equal(disposals, registrations);
  assert.equal(records.filter((item) => item.kind === "dispose").length, 1);
});
