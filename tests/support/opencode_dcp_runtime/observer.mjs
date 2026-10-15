import fs from "node:fs";
import crypto from "node:crypto";
import { Plugin } from "@opencode/plugin";

const id = "dotfiles.dcp-observer";
function record(value) { fs.appendFileSync("/sandbox/observer.jsonl", JSON.stringify({ sequence: Date.now(), ...value }) + "\n"); }
function frozen(value) {
  if (value && typeof value === "object") { for (const child of Object.values(value)) frozen(child); Object.freeze(value); }
  return value;
}
async function server() {
  const instance = crypto.randomUUID(); record({ kind: "setup", instance, generation: 1 });
  return {
    "tool.execute.before": async (input, output) => { if (input.tool === "compress") { frozen(output.args); record({ kind: "before", sessionID: input.sessionID, callID: input.callID, input: output.args }); } },
    "tool.execute.after": async (input, output) => { if (input.tool === "compress") record({ kind: "after", sessionID: input.sessionID, callID: input.callID, input: input.args, output: output.output }); },
    dispose: () => record({ kind: "dispose", instance }),
  };
}
export default {
  ...Plugin.define({
    id,
    async setup(ctx) {
      const instance = crypto.randomUUID(); record({ kind: "setup", instance, generation: 2 });
      const registrations = [];
      registrations.push(await ctx.tool.hook("execute.before", (event) => {
        if (event.tool === "compress") { frozen(event.input); record({ kind: "before", sessionID: event.sessionID, callID: event.id, input: event.input }); }
      }));
      registrations.push(await ctx.tool.hook("execute.after", (event) => {
        if (event.tool === "compress") record({ kind: "after", sessionID: event.sessionID, callID: event.id, input: event.input, status: event.status, result: event.status === "completed" ? event.result : String(event.error) });
      }));
      registrations.push(await ctx.session.hook("title", (event) => { event.result = { type: "override", title: "Synthetic DCP qualification" }; }));
      registrations.push(await ctx.session.hook("retry", (event) => { event.decision = { retry: false }; }));
      return async () => { for (const registration of registrations) await registration.dispose(); record({ kind: "dispose", instance }); };
    },
  }),
  server,
};
