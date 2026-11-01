import assert from "node:assert/strict";
import * as fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { createRequire, syncBuiltinESMExports } from "node:module";
import childProcess from "node:child_process";
import net from "node:net";
import tls from "node:tls";
import http from "node:http";
import https from "node:https";
import http2 from "node:http2";
import dgram from "node:dgram";
import dns from "node:dns";

const [mode, packagePath, policyFile, temporary] = process.argv.slice(2);
assert.ok(["inert", "enabled"].includes(mode));
assert.ok(Number(process.versions.node.split(".")[0]) >= 24);
const networkAttempts = [];
const deny = (...args) => {
  networkAttempts.push(String(args[0]));
  throw new Error("network denied in consumer fixture");
};
for (const [api, keys] of [
  [net, ["connect", "createConnection", "createServer"]],
  [tls, ["connect", "createServer"]],
  [http, ["request", "get", "createServer"]],
  [https, ["request", "get", "createServer"]],
  [http2, ["connect", "createServer", "createSecureServer"]],
  [dgram, ["createSocket"]],
  [dns, ["lookup", "resolve", "resolve4", "resolve6", "reverse"]],
  [dns.promises, ["lookup", "resolve", "resolve4", "resolve6", "reverse"]],
]) for (const key of keys) api[key] = deny;
net.Socket.prototype.connect = deny;
for (const key of ["fetch", "WebSocket", "EventSource"]) globalThis[key] = deny;
syncBuiltinESMExports();

const git = (directory, ...args) => childProcess.execFileSync("git", args, {
  cwd: directory,
  env: { ...process.env, GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: "/dev/null",
    GIT_TERMINAL_PROMPT: "0" },
  encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], timeout: 15000,
});
const repo = path.join(temporary, "repo");
await fs.mkdir(repo);
git(repo, "init", "--quiet");
const stateHome = process.env.XDG_STATE_HOME;
assert.ok(stateHome && !path.resolve(stateHome).startsWith(`${repo}${path.sep}`));
const entrypoint = pathToFileURL(path.join(packagePath, "src/index.mjs")).href;
const plugin = (await import(entrypoint)).default;
assert.equal(plugin.id, "review-loop-v2");

if (mode === "inert") {
  assert.equal(await fs.stat(path.join(packagePath, "node_modules")).catch(() => null), null);
  let touches = 0;
  const forbidden = () => { touches++; throw new Error("inert host touched"); };
  const native = () => ({
    options: { enabled: true }, app: { version: "2.0.0" }, location: { directory: repo },
    tool: { hook: forbidden }, event: { subscribe: forbidden },
    session: { get: forbidden, prompt: forbidden },
  });
  const cases = [];
  const disabled = native(); disabled.options.enabled = false; cases.push(disabled);
  const omitted = native(); delete omitted.options; cases.push(omitted);
  for (const version of ["1.18.33", "3.0.0", "2", "2.0", "2.0.0-local", "unknown", "2.01.0", null]) {
    const context = native(); context.app.version = version; cases.push(context);
  }
  for (const [section, key] of [["tool", "hook"], ["event", "subscribe"],
    ["session", "get"], ["session", "prompt"], ["location", "directory"]]) {
    const context = native(); delete context[section][key]; cases.push(context);
  }
  for (const context of cases) assert.equal(await plugin.setup(context), undefined);
  assert.equal(touches, 0);
  assert.equal(await fs.stat(stateHome).catch(() => null), null);
  assert.deepEqual(await fs.readdir(process.env.HOME), []);
  assert.deepEqual(await fs.readdir(repo), [".git"]);
  assert.deepEqual(networkAttempts, []);
  console.log(`PASS inert (${cases.length} dependency-free availability cases)`);
} else {
  const require = createRequire(path.join(packagePath, "package.json"));
  for (const [name, version] of [["jsonc-parser", "3.3.1"], ["picomatch", "4.0.7"]]) {
    assert.equal(require(`${name}/package.json`).version, version);
    const resolved = await fs.realpath(require.resolve(name));
    assert.ok(resolved.startsWith(path.join(await fs.realpath(packagePath), "node_modules") + path.sep));
  }
  const policyText = await fs.readFile(policyFile, "utf8");
  const { parsePolicy } = await import(pathToFileURL(path.join(packagePath, "src/policy.mjs")));
  const capabilities = { shellObservation: true, bareMarkerCompatibility: true };
  const policy = parsePolicy(policyText, capabilities);
  assert.equal(policy.reviewerAgent, "dotfiles-reviewer");
  assert.equal(policy.resultMarkerPrefix, "DOTFILES_REVIEWER_RESULT");
  assert.equal(policy.reviewLabel, "Dotfiles");
  for (const kind of ["file.edited", "file.deleted", "file.renamed", "file.moved"])
    assert.equal(policy.watches(kind), true);
  assert.equal(policy.watches("file.read"), false);
  for (const file of ["docs/readme.md", "docs/nested/a.md", "assets/README.md", ".beads/state.json"])
    assert.equal(policy.isExempt(file), true, file);
  for (const file of ["docs/agents/a.md", "docs/agents/nested/a.md", "dot_bashrc"])
    assert.equal(policy.isExempt(file), false, file);
  assert.equal(policy.shellObservation, true);
  assert.equal(policy.bareMarkerCompatibility, true);

  await fs.mkdir(path.join(repo, ".opencode"));
  await fs.mkdir(path.join(repo, ".claude"));
  await fs.mkdir(path.join(repo, "docs/agents"), { recursive: true });
  await fs.writeFile(path.join(repo, ".opencode/opencode-tooling.config.jsonc"), policyText);
  const legacy = [".opencode/.needs_dotfiles_review", ".opencode/.needs_dotfiles_review.root",
    ".opencode/.dotfiles_review_enforcer_state.root.json", ".claude/.needs_dotfiles_review"];
  const legacyBytes = Buffer.from("legacy gate: do not clear\n");
  for (const file of legacy) await fs.writeFile(path.join(repo, file), legacyBytes);
  await fs.writeFile(path.join(repo, "dirty.txt"), "base\n");
  git(repo, "add", ".");
  git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
    "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "fixture");
  await fs.writeFile(path.join(repo, "dirty.txt"), "preexisting dirt\n");

  const stateFile = path.join(stateHome, "review-loop-v2/state.json");
  const state = async () => JSON.parse(await fs.readFile(stateFile, "utf8").catch(error => {
    if (error.code === "ENOENT") return '{"schema":1,"roots":{}}';
    throw error;
  }));
  const gates = async () => Object.values((await state()).roots).flatMap(root =>
    Object.entries(root.gates).map(([token, gate]) => ({ token, ...gate })));
  const pending = async sessionID => (await gates()).filter(gate => gate.sessionID === sessionID);
  const waitFor = async (predicate, label) => {
    const deadline = Date.now() + 7000;
    while (Date.now() < deadline) {
      if (await predicate()) return;
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.fail(`timed out: ${label}`);
  };
  const diagnostics = [];
  const originalWarn = console.warn;
  console.warn = value => diagnostics.push(String(value));
  function host(shellObservation) {
    const hooks = new Map();
    const prompts = [];
    const sessions = new Map(["root", "foreign"].map(id => [id,
      { id, agent: "build", location: { directory: repo } }]));
    let deliver;
    let subscribed = 0;
    let disposed = 0;
    let ended = false;
    const queue = [];
    const stream = {
      [Symbol.asyncIterator]() { return this; },
      next() {
        if (queue.length) return Promise.resolve({ value: queue.shift(), done: false });
        if (ended) return Promise.resolve({ done: true });
        return new Promise(resolve => { deliver = resolve; });
      },
      return() { ended = true; return Promise.resolve({ done: true }); },
    };
    const context = {
      app: { version: "2.0.0" }, location: { directory: repo },
      options: { enabled: true, policyPath: ".opencode/opencode-tooling.config.jsonc",
        capabilities: { ...capabilities, shellObservation } },
      tool: { async hook(name, callback) {
        hooks.set(name, callback);
        return { dispose() { disposed++; hooks.delete(name); } };
      } },
      event: { subscribe({ signal }) {
        subscribed++;
        signal.addEventListener("abort", () => {
          ended = true; deliver?.({ done: true });
        }, { once: true });
        return stream;
      } },
      session: {
        async get({ sessionID }) { return sessions.get(sessionID); },
        async prompt(payload) {
          prompts.push(payload);
          return { id: payload.id, sessionID: payload.sessionID, type: "user" };
        },
      },
    };
    const result = { context, hooks, prompts, sessions,
      emit(event) {
        if (deliver) { const resolve = deliver; deliver = undefined; resolve({ value: event, done: false }); }
        else queue.push(event);
      },
      assertDisposed() {
        assert.equal(disposed, 2); assert.equal(hooks.size, 0); assert.equal(ended, true);
      },
      assertRegistered() { assert.equal(subscribed, 1); assert.equal(hooks.size, 2); },
    };
    return result;
  }
  let sequence = 0;
  async function call(native, tool, input, output, sessionID = "root", mutation = async () => {}) {
    const id = `call-${++sequence}`;
    const before = { id, messageID: `message-${sequence}`, sessionID, tool, input };
    await native.hooks.get("execute.before")(before);
    await mutation();
    await native.hooks.get("execute.after")({ ...before, status: "completed", result: output });
  }
  async function review(native, text, { agent = policy.reviewerAgent,
    childAgent = agent, parentID = "root", malformed = false, status = "completed" } = {}) {
    const childID = `child-${++sequence}`;
    native.sessions.set(childID, { id: childID, parentID, agent: childAgent,
      location: { directory: repo } });
    await call(native, "subagent", { agent }, {
      output: { sessionID: childID, status, output: text },
      metadata: { sessionID: malformed ? "different-child" : childID, status },
    });
  }
  let cleanup;
  try {
    const off = host(false);
    cleanup = await plugin.setup(off.context);
    off.assertRegistered();
    await call(off, "shell", {}, { output: { exit: 0 } }, "root", () =>
      fs.writeFile(path.join(repo, "off.txt"), "shell observation disabled\n"));
    assert.deepEqual(await gates(), []);
    await cleanup(); off.assertDisposed(); cleanup = undefined;

    const native = host(true);
    cleanup = await plugin.setup(native.context);
    native.assertRegistered();
    await call(native, "read", {}, { output: { target: "dirty.txt" } });
    await call(native, "shell", {}, { output: { exit: 0 } });
    await call(native, "write", {}, { output: { operation: "write", target: "docs/exempt.md" } },
      "root", () => fs.writeFile(path.join(repo, "docs/exempt.md"), "exempt\n"));
    await call(native, "shell", {}, { output: { exit: 0 } }, "root", () =>
      fs.writeFile(path.join(repo, "docs/shell-exempt.md"), "exempt\n"));
    assert.deepEqual(await gates(), []);

    await call(native, "shell", {}, { output: { exit: 0 } }, "root", () =>
      fs.writeFile(path.join(repo, "docs/agents/owned.md"), "owned mutation\n"));
    const [owned] = await pending("root");
    assert.ok(owned && /^v2\.[a-f0-9]{64}$/.test(owned.token));
    assert.deepEqual(owned.pending, ["docs/agents/owned.md"]);
    await call(native, "write", {}, { output: { operation: "write", target: "foreign.txt" } },
      "foreign", () => fs.writeFile(path.join(repo, "foreign.txt"), "foreign owned\n"));
    const [foreign] = await pending("foreign");
    assert.ok(foreign);
    native.emit({ type: "session.idle", data: { sessionID: "root" } });
    await waitFor(async () => (await pending("root"))[0]?.admission?.status === "admitted",
      "root idle reminder admission");
    assert.equal(native.prompts.length, 1);
    const prompt = native.prompts[0];
    assert.equal(prompt.sessionID, "root");
    assert.equal(prompt.delivery, "queue"); assert.equal(prompt.resume, true);
    for (const text of ["@dotfiles-reviewer", "Dotfiles review required.",
      `DOTFILES_REVIEWER_GATE=${owned.token}`, "docs/agents/owned.md",
      "DOTFILES_REVIEWER_RESULT=PASS", "DOTFILES_REVIEWER_RESULT=FAIL"])
      assert.ok(prompt.text.includes(text), text);

    const pass = token => `DOTFILES_REVIEWER_GATE=${token}\nDOTFILES_REVIEWER_RESULT=PASS`;
    for (const [text, options] of [
      [pass(owned.token), { agent: "wrong-reviewer" }],
      [pass(owned.token), { childAgent: "wrong-reviewer" }],
      ["DOTFILES_REVIEWER_RESULT=FAIL", {}],
      ["DOTFILES_REVIEWER_RESULT=PASS\ntrailing text", {}],
      [pass(owned.token), { malformed: true }],
      [pass(owned.token), { status: "running" }],
      [pass("../invalid"), {}],
      [pass(foreign.token), {}],
      [pass(owned.token), { parentID: "foreign" }],
    ]) {
      await review(native, text, options);
      assert.equal((await pending("root"))[0]?.token, owned.token);
      assert.equal((await pending("foreign"))[0]?.token, foreign.token);
    }
    await review(native, pass(owned.token));
    assert.deepEqual(await pending("root"), []);
    assert.deepEqual(await pending("foreign"), [foreign]);
    await call(native, "write", {}, { output: { operation: "write", target: "bare.txt" } },
      "root", () => fs.writeFile(path.join(repo, "bare.txt"), "bare compatibility\n"));
    assert.equal((await pending("root")).length, 1);
    await review(native, "DOTFILES_REVIEWER_RESULT=PASS");
    assert.deepEqual(await pending("root"), []);
    assert.deepEqual(await pending("foreign"), [foreign]);
    for (const file of legacy) assert.deepEqual(await fs.readFile(path.join(repo, file)), legacyBytes);
    await cleanup(); native.assertDisposed(); cleanup = undefined;
    const beforeDisposed = await fs.readFile(stateFile);
    const promptCount = native.prompts.length;
    native.emit({ type: "session.idle", data: { sessionID: "foreign" } });
    await new Promise(resolve => setTimeout(resolve, 600));
    assert.equal(native.prompts.length, promptCount);
    assert.deepEqual(await fs.readFile(stateFile), beforeDisposed);
    assert.deepEqual(networkAttempts, []);
    console.log("PASS enabled (real policy/dependencies; owned shell, admission, foreground review, isolation, bare compatibility, disposal)");
  } finally {
    if (cleanup) await cleanup();
    console.warn = originalWarn;
  }
}
