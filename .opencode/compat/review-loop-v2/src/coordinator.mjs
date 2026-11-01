import * as fs from "node:fs/promises";
import path from "node:path";
import os from "node:os";
import { parsePolicy } from "./policy.mjs";
import { resolveRoot, relativePath, snapshot, changed } from "./git.mjs";
import { Ownership } from "./ownership.mjs";
import { FileStore } from "./store.mjs";
import { mark, LIMITS } from "./state.mjs";
import { decide } from "./grammar.mjs";
import { Admission } from "./admission.mjs";
import { mutations, reviewerResult, shellState } from "./observe.mjs";

export async function setup(ctx) {
  let active = true;
  const diagnostic = (reason) => {
    if (active) console.warn(`[review-loop-v2] unavailable: ${String(reason).slice(0, 120)}`);
  };
  if (ctx.location.workspaceID) {
    diagnostic("workspace-backed-location");
    return;
  }
  const root = await resolveRoot(ctx.location.directory);
  const policyPath = await relativePath(
    root,
    ctx.options.policyPath ?? ".opencode/opencode-tooling.config.jsonc",
  );
  const policyReal = await fs.realpath(path.join(root.worktree, policyPath));
  await relativePath(root, policyReal);
  const policy = parsePolicy(await fs.readFile(policyReal, "utf8"), ctx.options.capabilities);
  const stateHome = process.env.XDG_STATE_HOME || path.join(os.homedir(), ".local", "state");
  const stateRelative = path.relative(root.worktree, path.resolve(stateHome));
  if (
    !path.isAbsolute(stateHome) ||
    !(
      stateRelative === ".." ||
      stateRelative.startsWith(`..${path.sep}`) ||
      path.isAbsolute(stateRelative)
    )
  )
    throw new Error("state-must-be-outside-worktree");
  const store = new FileStore(path.join(stateHome, "review-loop-v2"));
  const ownership = new Ownership(ctx, root);
  const admission = new Admission({
    store,
    root,
    policy,
    submit: (payload) => ctx.session.prompt(payload),
    diagnostic,
  });
  const abort = new AbortController();
  const registrations = [];
  const tasks = new Set();
  const texts = new Map();
  const run = async (fn) => {
    if (!active) return;
    const task = (async () => {
      try {
        await fn();
      } catch (error) {
        diagnostic(error.code ?? error.message);
      }
    })();
    tasks.add(task);
    try {
      await task;
    } finally {
      tasks.delete(task);
    }
  };
  const persistChanges = async (call, files) => {
    const reviewable = [];
    for (const entry of files) {
      const file = await relativePath(root, entry.file);
      if (policy.watches(entry.kind) && !policy.isExempt(file)) reviewable.push(file);
    }
    if (active && reviewable.length)
      await store.update((state) => mark(state, root, call.owner.rootSessionID, reviewable));
  };
  const clear = async (owner, text) => {
    if (!active || typeof text !== "string") return;
    await store.update((state) => {
      const gates = state.roots[root.key]?.gates;
      if (!gates) return;
      const scoped = Object.keys(gates).filter(
        (token) => gates[token].sessionID === owner.rootSessionID,
      );
      const result = decide(text, policy, scoped);
      if (result.action === "clear") {
        for (const token of result.tokens) delete gates[token];
        if (Object.keys(gates).length === 0) delete state.roots[root.key];
      }
    });
  };
  const finishShell = async (call) => {
    if (!call.snapshot || !active) {
      diagnostic("incomplete-shell-coverage");
      return;
    }
    const diff = changed(call.snapshot, await snapshot(root, policy));
    if (!diff.complete) diagnostic("incomplete-shell-coverage");
    await persistChanges(
      call,
      diff.files.map((file) => ({ file, kind: "file.edited" })),
    );
    ownership.calls.delete(call.key);
  };
  const before = (input) =>
    run(async () => {
      const call = await ownership.before(input);
      if (policy.shellObservation && input.tool === "shell")
        call.snapshot = await snapshot(root, policy);
    });
  const after = (input) =>
    run(async () => {
      const call = ownership.after(input);
      if (input.tool === "shell" && policy.shellObservation) {
        const shell = shellState(input);
        if (shell.status === "running") {
          call.shellID = shell.shellID;
          return;
        }
        if (shell.status === "completed") {
          await finishShell(call);
          return;
        }
        diagnostic("incomplete-shell-coverage");
      }
      await persistChanges(call, mutations(input));
      const review = reviewerResult(input, policy.reviewerAgent);
      if (review) {
        if (call.input?.agent !== policy.reviewerAgent) throw new Error("unverified-reviewer-call");
        const owner = await ownership.child(call, review.childID);
        if (owner.info.agent !== policy.reviewerAgent) throw new Error("unverified-reviewer-agent");
        if (review.status === "completed") await clear(owner, review.text);
        else diagnostic("reviewer-still-running");
      }
      ownership.calls.delete(call.key);
    });
  const event = (evt) =>
    run(async () => {
      const data = evt?.data;
      if (!data?.sessionID) return;
      if (evt.type === "session.created" && data.location?.workspaceID) {
        ownership.reject(data.sessionID);
        diagnostic("workspace-backed-session");
        return;
      }
      const owner = ownership.known(data.sessionID);
      if (!owner) {
        diagnostic("unobserved-session-route");
        return;
      }
      if (evt.type === "session.shell.ended" && policy.shellObservation) {
        ownership.prune();
        const matches = [...ownership.calls.values()].filter(
          (value) => value.ids.sessionID === data.sessionID && value.shellID === data.shell?.id,
        );
        const call = matches.length === 1 ? matches[0] : undefined;
        if (!call || !data.shell?.time?.completed || data.shell.status === "running") {
          diagnostic("unknown-shell-completion");
          return;
        }
        await finishShell(call);
        return;
      }
      if (evt.type === "session.step.started") {
        for (const [key, value] of texts) if (value.sessionID === data.sessionID) texts.delete(key);
      }
      if (
        evt.type === "session.step.started" &&
        data.agent === policy.reviewerAgent &&
        typeof data.assistantMessageID === "string"
      ) {
        if (texts.size >= LIMITS.associations) {
          diagnostic("text-association-limit");
          return;
        }
        texts.set(data.assistantMessageID, {
          sessionID: data.sessionID,
          parts: new Map(),
          ended: false,
        });
      }
      const text = texts.get(data.assistantMessageID);
      if (text?.sessionID === data.sessionID) {
        if (
          evt.type === "session.text.ended" &&
          !text.ended &&
          Number.isSafeInteger(data.ordinal) &&
          data.ordinal >= 0 &&
          typeof data.text === "string"
        ) {
          const bytes = [...texts.values()].reduce(
            (sum, item) =>
              sum + [...item.parts.values()].reduce((n, part) => n + Buffer.byteLength(part), 0),
            0,
          );
          if (
            text.parts.size >= LIMITS.associations ||
            bytes + Buffer.byteLength(data.text) > LIMITS.bytes
          ) {
            texts.delete(data.assistantMessageID);
            diagnostic("text-bound");
            return;
          }
          text.parts.set(data.ordinal, data.text);
        }
        if (evt.type === "session.step.ended") text.ended = true;
      }
      if (evt.type === "session.execution.succeeded") {
        const completed = [...texts.entries()].filter(
          ([, value]) => value.sessionID === data.sessionID,
        );
        const latest = completed.at(-1)?.[1];
        const parts = latest && [...latest.parts].sort(([a], [b]) => a - b);
        if (latest?.ended && parts.every(([ordinal], index) => ordinal === index))
          await clear(owner, parts.map(([, value]) => value).join("\n"));
        for (const [key] of completed) texts.delete(key);
      }
      if (["session.execution.failed", "session.execution.interrupted"].includes(evt.type)) {
        for (const [key, value] of texts) if (value.sessionID === data.sessionID) texts.delete(key);
      }
      if (
        (evt.type === "session.status" && data.status?.type === "idle") ||
        evt.type === "session.idle"
      ) {
        const current = await ownership.inspect(data.sessionID);
        if (
          current.info.parentID ||
          !current.info.agent ||
          current.info.agent === policy.reviewerAgent
        )
          return;
        const gates = (await store.read()).roots[root.key]?.gates ?? {};
        if (!active) return;
        for (const [token, gate] of Object.entries(gates))
          if (gate.sessionID === data.sessionID) admission.schedule(token);
      }
    });
  const cleanup = async () => {
    if (!active) return;
    active = false;
    admission.dispose();
    abort.abort();
    ownership.dispose();
    await Promise.allSettled(registrations.map((registration) => registration.dispose()));
    await store.dispose();
    await Promise.allSettled([...tasks]);
    texts.clear();
  };
  try {
    registrations.push(await ctx.tool.hook("execute.before", before));
    registrations.push(await ctx.tool.hook("execute.after", after));
    const stream = ctx.event.subscribe({ signal: abort.signal });
    const listener = (async () => {
      try {
        for await (const evt of stream) {
          if (!active) break;
          await event(evt);
        }
      } catch {
        diagnostic("event-stream-unavailable");
      }
    })();
    void listener;
    return cleanup;
  } catch (error) {
    await cleanup();
    throw error;
  }
}
