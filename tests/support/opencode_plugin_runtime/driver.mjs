import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { permissionObservation, terminalTool } from "./contracts.mjs";

const [version, generationText] = process.argv.slice(2);
const generation = Number(generationText);
const binary = "/fixtures/bin/opencode";
const env = {
  PATH: "/usr/local/bin:/usr/bin:/bin", HOME: "/sandbox/home", USERPROFILE: "/sandbox/home", TMPDIR: "/sandbox/tmp",
  XDG_CONFIG_HOME: "/sandbox/config", XDG_CACHE_HOME: "/sandbox/cache", XDG_DATA_HOME: "/sandbox/data", XDG_STATE_HOME: "/sandbox/state",
  OPENCODE_TEST_HOME: "/sandbox/home", OPENCODE_TEST_MANAGED_CONFIG_DIR: "/sandbox/managed",
  OPENCODE_CONFIG_DIR: "/sandbox/config/opencode", OPENCODE_CONFIG: "/sandbox/config/opencode/opencode.json",
  OPENCODE_DISABLE_PROJECT_CONFIG: "1", OPENCODE_CONFIG_PROJECT_DISABLE: "1", OPENCODE_DISABLE_DEFAULT_PLUGINS: "1",
  OPENCODE_DISABLE_EXTERNAL_SKILLS: "1", OPENCODE_DISABLE_CLAUDE_CODE_SKILLS: "1", OPENCODE_DISABLE_MODELS_FETCH: "1",
  OPENCODE_SERVER_PASSWORD: "synthetic-fixture-only", OPENCODE_PASSWORD: "synthetic-fixture-only",
  NPM_CONFIG_USERCONFIG: "/sandbox/empty.npmrc", NPM_CONFIG_GLOBALCONFIG: "/sandbox/global.npmrc", NPM_CONFIG_IGNORE_SCRIPTS: "true",
};
for (const folder of [env.HOME, env.TMPDIR, env.XDG_CONFIG_HOME, env.XDG_CACHE_HOME, env.XDG_DATA_HOME, env.XDG_STATE_HOME, env.OPENCODE_CONFIG_DIR, env.OPENCODE_TEST_MANAGED_CONFIG_DIR, "/sandbox/project"]) fs.mkdirSync(folder, { recursive: true });
for (const name of [env.NPM_CONFIG_USERCONFIG, env.NPM_CONFIG_GLOBALCONFIG]) fs.writeFileSync(name, "");
const forbidden = ["/Users", "/root/.docker", "/root/.config/opencode", "/etc/opencode", "/Library/Managed Preferences", "/var/run/docker.sock"];
for (const name of forbidden) assert.equal(fs.existsSync(name), false, `unexpected host/system source: ${name}`);
await new Promise((resolve, reject) => {
  const socket = net.connect({ host: "1.1.1.1", port: 443 });
  socket.setTimeout(1500, () => { socket.destroy(); reject(new Error("outbound-network preflight inconclusive")); });
  socket.on("connect", () => { socket.destroy(); reject(new Error("outbound network is available")); });
  socket.on("error", (error) => { if (["ENETUNREACH", "EHOSTUNREACH"].includes(error.code)) resolve(); else reject(error); });
});
assert.equal(fs.readdirSync(env.XDG_DATA_HOME).length, 0, "auth/data state must be empty");
const identity = spawnSync(binary, ["--version"], { env, cwd: "/sandbox/project", encoding: "utf8", timeout: 10000, maxBuffer: 65536 });
assert.equal(identity.status, 0, "runtime identity command failed");
assert.equal(identity.stdout.trim(), generation === 1 ? version : `opencode v${version}`, "runtime binary version differs");
fs.symlinkSync("/fixtures/node_modules", path.join(env.OPENCODE_CONFIG_DIR, "node_modules"));
fs.copyFileSync("/fixtures/package.json", path.join(env.OPENCODE_CONFIG_DIR, "package.json"));
fs.copyFileSync("/fixtures/package-lock.json", path.join(env.OPENCODE_CONFIG_DIR, "package-lock.json"));
const pluginDirectory = path.join(env.OPENCODE_CONFIG_DIR, "fixture-plugin");
fs.mkdirSync(pluginDirectory);
fs.copyFileSync("/fixtures/plugin.mjs", path.join(pluginDirectory, "index.mjs"));
fs.writeFileSync(path.join(pluginDirectory, "package.json"), JSON.stringify({ name: "dotfiles-runtime-fixture", type: "module", main: "./index.mjs", exports: { ".": "./index.mjs", "./server": "./index.mjs" } }));
let requests = 0;
let caseDeadline = Infinity;
const providerCalls = [];
const provider = http.createServer(async (request, response) => {
  try {
    assert.equal(request.url, "/v1/chat/completions");
    assert.equal(request.headers.authorization, "Bearer synthetic-provider-key");
    let text = "";
    for await (const chunk of request) { text += chunk; assert.ok(text.length < 1024 * 1024); }
    const body = JSON.parse(text);
    requests++;
    assert.ok(requests <= 8, "fixture model request budget exceeded");
    const lastUser = body.messages.findLastIndex((message) => message.role === "user");
    const name = JSON.stringify(body.messages[lastUser]).match(/fixture-case=(allow|ask|deny|invalid)/)?.[1];
    assert.ok(name, "unknown fixture request");
    const finished = body.messages.slice(lastUser + 1).some((message) => message.role === "tool");
    providerCalls.push({ case: name, finished, toolNames: body.tools?.map((entry) => entry.function?.name), toolResults: body.messages.filter((item) => item.role === "tool").map((item) => item.content) });
    response.writeHead(200, { "content-type": "text/event-stream" });
    const delta = finished ? { content: "synthetic fixture finished" } : { tool_calls: [{ index: 0, id: `call_${name}`, type: "function", function: { name: `fixture_${name}`, arguments: JSON.stringify({ value: name === "invalid" ? 42 : "synthetic" }) } }] };
    for (const item of [{ delta: { role: "assistant" } }, { delta }, { delta: {}, finish_reason: finished ? "stop" : "tool_calls" }]) {
      response.write(`data: ${JSON.stringify({ id: `fixture_${requests}`, object: "chat.completion.chunk", created: 1, model: "fixture", choices: [{ index: 0, finish_reason: null, ...item }] })}\n\n`);
    }
    response.end("data: [DONE]\n\n");
  } catch (error) { providerCalls.push({ error: String(error) }); response.writeHead(500); response.end("synthetic fixture refusal"); }
});
await new Promise((resolve) => provider.listen(0, "127.0.0.1", resolve));
const providerPort = provider.address().port;
const permissions = { "*": "deny", fixture_discovery: "allow", fixture_allow: "allow", fixture_ask: "allow", fixture_deny: "allow", fixture_invalid: "allow", fixture_policy_allow: "allow", fixture_policy_ask: "ask", fixture_policy_deny: "deny", fixture_policy_invalid: "allow" };
const config = generation === 1 ? {
  autoupdate: false, share: "disabled", snapshot: false, model: "fixture/fixture", small_model: "fixture/fixture", permission: permissions,
  plugin: [`file://${pluginDirectory}/index.mjs`],
  provider: { fixture: { npm: "@ai-sdk/openai-compatible", name: "Synthetic fixture", options: { baseURL: `http://127.0.0.1:${providerPort}/v1`, apiKey: "synthetic-provider-key" }, models: { fixture: { name: "fixture", limit: { context: 100000, output: 2000 }, tool_call: true } } } },
} : {
  update: "disable", share: "disabled", snapshots: false, warming: false, model: "fixture/fixture",
  permissions: Object.entries(permissions).map(([action, effect]) => ({ action, resource: "*", effect })),
  plugins: [`file://${pluginDirectory}`],
  providers: { fixture: { name: "Synthetic fixture", package: "@ai-sdk/openai-compatible", settings: { baseURL: `http://127.0.0.1:${providerPort}/v1`, apiKey: "synthetic-provider-key" }, models: { fixture: { name: "fixture", capabilities: { tools: true }, limit: { context: 100000, output: 2000 } } } } },
};
fs.writeFileSync(env.OPENCODE_CONFIG, JSON.stringify(config));
const trap = "/sandbox/project/.opencode/plugins/tripwire.js";
fs.mkdirSync(path.dirname(trap), { recursive: true });
fs.writeFileSync(trap, 'throw new Error("UNAPPROVED_SOURCE_TRIPWIRE");');
const serverPort = 43991;
const child = spawn(binary, ["serve", "--hostname", "127.0.0.1", "--port", String(serverPort)], { cwd: "/sandbox/project", env, stdio: ["ignore", "pipe", "pipe"] });
let diagnostic = "";
let diagnosticOverflow = false;
for (const stream of [child.stdout, child.stderr]) stream.on("data", (data) => { if (diagnostic.length + data.length > 1024 * 1024) { diagnosticOverflow = true; child.kill("SIGTERM"); } else diagnostic += data; });
const auth = `Basic ${Buffer.from("opencode:synthetic-fixture-only").toString("base64")}`;
const base = `http://127.0.0.1:${serverPort}`;
const events = [];
const abort = new AbortController();
let subscription;
let subscriptionError;
let result;
const trace = () => fs.existsSync("/sandbox/trace.jsonl") ? fs.readFileSync("/sandbox/trace.jsonl", "utf8").trim().split("\n").filter(Boolean).map(JSON.parse) : [];
async function until(predicate, milliseconds = 30000) {
  const deadline = Math.min(Date.now() + milliseconds, caseDeadline);
  while (Date.now() < deadline) { if (subscriptionError) throw subscriptionError; if (diagnosticOverflow) throw new Error("host diagnostic limit exceeded"); if (await predicate()) return; if (child.exitCode !== null) throw new Error(`host exited: ${diagnostic}`); await new Promise((resolve) => setTimeout(resolve, 100)); }
  throw new Error(`fixture observation timed out: ${diagnostic}`);
}
async function api(route, body) {
  const timeout = Math.min(30000, caseDeadline - Date.now());
  assert.ok(timeout > 0, "case budget exhausted");
  const response = await fetch(base + route, { headers: { Authorization: auth, "Content-Type": "application/json", "x-opencode-directory": "/sandbox/project" }, method: body === undefined ? "GET" : "POST", body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(Math.ceil(timeout)) });
  assert.ok(response.ok, `${route}: ${response.status} ${await (!response.ok ? response.text() : Promise.resolve(""))}`);
  if (response.status === 204) return;
  const output = await response.json();
  return generation === 2 && output.data !== undefined ? output.data : output;
}
try {
  await until(async () => { try { const result = await fetch(base + (generation === 1 ? "/global/health" : "/api/info"), { headers: { Authorization: auth }, signal: AbortSignal.timeout(1000) }); return result.ok; } catch { return false; } });
  assert.ok(!diagnostic.includes("UNAPPROVED_SOURCE_TRIPWIRE"), "unapproved discovery source loaded");
  subscription = (async () => {
    const response = await fetch(base + (generation === 1 ? "/event" : "/api/event"), { headers: { Authorization: auth }, signal: abort.signal });
    assert.ok(response.ok, "event subscription rejected");
    let pending = "";
    for await (const bytes of response.body) {
      pending += Buffer.from(bytes).toString("utf8");
      assert.ok(pending.length < 1024 * 1024, "event frame limit exceeded");
      let end;
      while ((end = pending.indexOf("\n\n")) >= 0) {
        const block = pending.slice(0, end); pending = pending.slice(end + 2);
        for (const line of block.split("\n")) if (line.startsWith("data:")) { assert.ok(events.length < 4096, "event count limit exceeded"); events.push(JSON.parse(line.slice(5).trim())); }
      }
    }
  })().catch((error) => { if (!abort.signal.aborted) subscriptionError = error; });
  await until(() => events.some((event) => event.type === "server.connected"));
  let inventory = [];
  if (generation === 2) {
    await until(async () => {
      inventory = await api("/api/plugin");
      fs.writeFileSync("/sandbox/plugin-inventory.json", JSON.stringify(inventory));
      return inventory.some((item) => item.source.type !== "builtin");
    });
    const external = inventory.filter((item) => item.source.type !== "builtin");
    assert.equal(external.length, 1, "unexpected external plugin inventory");
    assert.equal(external[0].id, "dotfiles.runtime-fixture");
    assert.equal(external[0].source.path, path.join(pluginDirectory, "index.mjs"));
    assert.equal(external[0].state.status, "active");
  }
  const create = () => api(generation === 1 ? "/session" : "/api/session", { title: "Synthetic fixture", ...(generation === 2 ? { location: { directory: "/sandbox/project" } } : {}) });
  const barrier = await create();
  await until(() => trace().some((item) => item.kind === "plugin-event" && (item.type === "server.connected" || item.type === "session.created" && [item.data?.info?.id, item.data?.id, item.data?.sessionID].includes(barrier.id))));
  const outcomes = [];
  let permissionEvidence;
  for (const name of ["allow", "ask", "deny", "invalid"]) {
    caseDeadline = Date.now() + 180000;
    const session = await create();
    const promise = api(generation === 1 ? `/session/${session.id}/message` : `/api/session/${session.id}/prompt`, generation === 1 ? { parts: [{ type: "text", text: `fixture-case=${name}` }] } : { text: `fixture-case=${name}` });
    if (name === "ask") {
      await until(() => events.some((event) => event.type === "permission.asked" && (event.properties ?? event.data)?.sessionID === session.id));
      const event = events.find((event) => event.type === "permission.asked" && (event.properties ?? event.data)?.sessionID === session.id);
      const request = event.properties ?? event.data;
      assert.ok(request.tool?.callID || request.source?.id, "permission event lacks tool call correlation");
      await api(generation === 1 ? `/session/${session.id}/permissions/${request.id}` : `/api/session/${session.id}/permission/${request.id}/reply`, generation === 1 ? { response: "once" } : { decision: "once" });
    }
    await promise;
    if (generation === 2) await api(`/api/experimental/session/${session.id}/wait`, {});
    await until(() => providerCalls.some((item) => item.case === name && item.finished));
    await until(() => terminalTool(events, generation, session.id, `call_${name}`, ["allow", "ask"].includes(name)));
    let drainMilliseconds = 0;
    if (name === "ask") { const started = Date.now(); await new Promise((resolve) => setTimeout(resolve, 5000)); drainMilliseconds = Date.now() - started; }
    const records = trace().filter((item) => item.sessionID === session.id);
    assert.equal(records.some((item) => item.kind === "effect"), ["allow", "ask"].includes(name), `unauthorized or missing effect: ${name}`);
    for (const item of records.filter((item) => item.kind === "client")) assert.equal(item.valid, true);
    const before = records.find((item) => item.kind === "before");
    const after = records.find((item) => item.kind === "after");
    if (["allow", "ask"].includes(name)) { assert.equal(before?.callID, `call_${name}`, "before call correlation missing"); assert.equal(after?.callID, `call_${name}`, "after call correlation missing"); }
    assert.ok(providerCalls.find((item) => item.case === name && item.finished).toolResults.length, "model did not receive tool outcome");
    if (["allow", "ask"].includes(name)) assert.ok(JSON.stringify(providerCalls.find((item) => item.case === name && item.finished).toolResults).includes(`fixture-result:${name}:synthetic`));
    if (name === "ask") permissionEvidence = permissionObservation({ events, records: trace(), sessionID: session.id, callID: "call_ask", drainMilliseconds, ready: !subscriptionError });
    outcomes.push({ case: name, records });
  }
  caseDeadline = Infinity;
  assert.ok(trace().some((item) => item.kind === "setup" && item.adapter === `v${generation}`), "entrypoint not observed");
  assert.ok(!trace().some((item) => item.kind === "setup" && item.adapter !== `v${generation}`), "incorrect adapter loaded");
  const setup = trace().find((item) => item.kind === "setup");
  assert.equal(generation === 1 ? setup.directory : setup.location.directory, "/sandbox/project", "plugin session location differs");
  assert.equal(setup.source, `file://${pluginDirectory}/index.mjs`, "plugin entry source differs");
  assert.ok(requests <= 8 && providerCalls.every((item) => !item.error));
  const oldInstance = trace().find((item) => item.kind === "setup").instance;
  await api(generation === 1 ? "/instance/dispose" : "/api/location/reload", {});
  await until(() => trace().some((item) => item.kind === "dispose" && item.instance === oldInstance));
  if (generation === 1) await api("/agent");
  await until(() => trace().filter((item) => item.kind === "setup").length >= 2);
  const replacement = await create();
  await until(() => trace().some((item) => item.kind === "plugin-event" && item.type === "session.created" && [item.data?.info?.id, item.data?.id, item.data?.sessionID].includes(replacement.id)));
  const deliveries = trace().filter((item) => item.kind === "plugin-event" && item.type === "session.created" && [item.data?.info?.id, item.data?.id, item.data?.sessionID].includes(replacement.id));
  assert.equal(deliveries.length, 1, "duplicate event delivery after reload");
  assert.notEqual(deliveries[0].instance, oldInstance, "disposed subscription remains active");
  assert.ok(!diagnostic.includes("UNAPPROVED_SOURCE_TRIPWIRE"));
  result = { status: "runtime-contracts-passed", evidence: "actual-runtime", version, generation, model_requests: requests, outcomes, permission_observation: permissionEvidence, permission_mechanism: generation === 1 ? "tool-context.ask" : "client.permission.create/correlated-event-wait", lifecycle: { disposed: true, reloaded: true, replacement_event_deliveries: deliveries.length }, native_schema_rejection: !trace().some((item) => item.kind === "validation-entry" && item.case === "invalid"), legacy_permission_hook_calls: generation === 1 ? trace().filter((item) => item.kind === "legacy-permission-hook").length : null, events, providerCalls };
  abort.abort();
  await subscription;
} catch (error) {
  result = { status: "blocked", version, generation, reason: String(error), model_requests: requests, trace: trace(), events, providerCalls, diagnostic, inventory: fs.existsSync("/sandbox/plugin-inventory.json") ? JSON.parse(fs.readFileSync("/sandbox/plugin-inventory.json", "utf8")) : [] };
  process.exitCode = 1;
} finally {
  abort.abort(); child.kill("SIGTERM");
  async function waitForExit() {
    if (child.exitCode !== null || child.signalCode !== null) return;
    let timer;
    await Promise.race([new Promise((resolve) => child.once("exit", resolve)), new Promise((resolve) => { timer = setTimeout(resolve, 5000); })]);
    clearTimeout(timer);
  }
  await waitForExit();
  if (child.exitCode === null && child.signalCode === null) { child.kill("SIGKILL"); await waitForExit(); }
  if (child.exitCode === null && child.signalCode === null) { result.status = "blocked"; result.reason = "host child shutdown unverified"; process.exitCode = 1; }
  await subscription;
  provider.closeAllConnections(); await new Promise((resolve) => provider.close(resolve));
}
console.log(JSON.stringify(result));
