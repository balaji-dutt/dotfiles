import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { Screen, mouse } from "./terminal.mjs";
import { sessionCreatePayload } from "./requests.mjs";
import { qualificationLedger, v2AskFailure } from "./measurements.mjs";

const [version, generationText] = process.argv.slice(2);
const generation = Number(generationText);
const binary = `/fixtures/hosts/${version}/bin/opencode`;
const directory = "/sandbox/project";
const configuration = "/sandbox/config/opencode";
const base = "http://127.0.0.1:43991";
const auth = `Basic ${Buffer.from("opencode:synthetic-dcp-only").toString("base64")}`;
const env = {
  PATH: "/usr/local/bin:/usr/bin:/bin", HOME: "/sandbox/home", USERPROFILE: "/sandbox/home", TMPDIR: "/sandbox/tmp",
  XDG_CONFIG_HOME: "/sandbox/config", XDG_CACHE_HOME: "/sandbox/cache", XDG_DATA_HOME: "/sandbox/data", XDG_STATE_HOME: "/sandbox/state",
  OPENCODE_TEST_HOME: "/sandbox/home", OPENCODE_TEST_MANAGED_CONFIG_DIR: "/sandbox/managed",
  OPENCODE_CONFIG_DIR: configuration, OPENCODE_CONFIG: `${configuration}/opencode.json`,
  OPENCODE_DISABLE_PROJECT_CONFIG: "1", OPENCODE_CONFIG_PROJECT_DISABLE: "1", OPENCODE_DISABLE_DEFAULT_PLUGINS: "1",
  OPENCODE_DISABLE_EXTERNAL_SKILLS: "1", OPENCODE_DISABLE_CLAUDE_CODE_SKILLS: "1", OPENCODE_DISABLE_MODELS_FETCH: "1",
  OPENCODE_SERVER_PASSWORD: "synthetic-dcp-only", OPENCODE_PASSWORD: "synthetic-dcp-only",
  NPM_CONFIG_USERCONFIG: "/sandbox/empty.npmrc", NPM_CONFIG_GLOBALCONFIG: "/sandbox/global.npmrc",
  NPM_CONFIG_IGNORE_SCRIPTS: "true", npm_config_ignore_scripts: "true", NPM_CONFIG_OFFLINE: "true",
  TERM: "xterm-256color", COLORTERM: "truecolor", LANG: "C.UTF-8", COLUMNS: "160", LINES: "60",
};
for (const folder of [env.HOME, env.TMPDIR, env.XDG_CONFIG_HOME, env.XDG_CACHE_HOME, env.XDG_DATA_HOME, env.XDG_STATE_HOME, configuration, env.OPENCODE_TEST_MANAGED_CONFIG_DIR, directory]) fs.mkdirSync(folder, { recursive: true });
for (const name of [env.NPM_CONFIG_USERCONFIG, env.NPM_CONFIG_GLOBALCONFIG]) fs.writeFileSync(name, "");
for (const name of ["/Users", "/root/.docker", "/root/.config/opencode", "/etc/opencode", "/Library/Managed Preferences", "/var/run/docker.sock"]) assert.equal(fs.existsSync(name), false, `unexpected source ${name}`);
await new Promise((resolve, reject) => {
  const socket = net.connect({ host: "1.1.1.1", port: 443 });
  socket.setTimeout(1500, () => { socket.destroy(); reject(new Error("outbound preflight inconclusive")); });
  socket.on("connect", () => { socket.destroy(); reject(new Error("outbound network available")); });
  socket.on("error", (error) => ["ENETUNREACH", "EHOSTUNREACH"].includes(error.code) ? resolve() : reject(error));
});
assert.equal(fs.readdirSync(env.XDG_DATA_HOME).length, 0);
const identity = spawnSync(binary, ["--version"], { cwd: directory, env, encoding: "utf8", timeout: 10000, maxBuffer: 65536 });
assert.equal(identity.status, 0); assert.equal(identity.stdout.trim(), generation === 1 ? version : `opencode v${version}`);
assert.ok(fs.existsSync("/usr/bin/script"), "approved PTY facility unavailable");
for (const filename of ["package.json", "package-lock.json"]) fs.copyFileSync(`/fixtures/hosts/${version}/${filename}`, `${configuration}/${filename}`);
fs.symlinkSync(`/fixtures/hosts/${version}/node_modules`, `${configuration}/node_modules`);
const observer = `${configuration}/observer`;
fs.mkdirSync(observer);
fs.copyFileSync("/fixtures/observer.mjs", `${observer}/index.mjs`);
fs.writeFileSync(`${observer}/package.json`, JSON.stringify({ name: "dotfiles-dcp-observer", type: "module", main: "./index.mjs", exports: { ".": "./index.mjs", "./server": "./index.mjs" } }));
let requests = 0;
let deadline = Infinity;
const calls = [], events = [], screens = [], checks = {};
const marker = "Synthetic terminal suffix\n@12@";
const provider = http.createServer(async (request, response) => {
  try {
    assert.equal(request.url, "/v1/chat/completions"); assert.equal(request.headers.authorization, "Bearer synthetic-provider-key");
    let raw = ""; for await (const chunk of request) { raw += chunk; assert.ok(raw.length < 2 * 1024 * 1024); }
    const body = JSON.parse(raw); assert.ok(++requests <= 24, "model request budget exceeded");
    const lastUser = body.messages.findLastIndex((item) => item.role === "user");
    const name = JSON.stringify(body.messages[lastUser]).match(/dcp-case=([a-z-]+)/)?.[1]; assert.ok(name, "unexpected model request");
    const finished = body.messages.slice(lastUser + 1).some((item) => item.role === "tool");
    const toolNames = body.tools?.map((item) => item.function.name) ?? [];
    const call = { name, finished, toolNames, messages: body.messages }; calls.push(call);
    let delta, reason;
    if (["allow", "ask", "deny", "invalid"].includes(name) && !finished) {
      const seed = body.messages.find((item) => item.role === "user" && JSON.stringify(item).includes("dcp-case=seed"));
      assert.ok(seed, "seed history missing");
      const text = typeof seed.content === "string" ? seed.content : JSON.stringify(seed.content);
      const reference = generation === 1 ? text.match(/<dcp-message-id[^>]*>(m\d{4})<\//)?.[1] : text.match(/@\d+@/)?.[0];
      assert.ok(reference, "actual DCP message numbering absent");
      const input = { topic: "Synthetic range qualification", content: [{ startId: reference, endId: reference, summary: name === "invalid" ? { unexpected: true } : "Synthetic retained seed summary" }] };
      call.input = input;
      delta = { tool_calls: [{ index: 0, id: `call_${name}`, type: "function", function: { name: "compress", arguments: JSON.stringify(input) } }] }; reason = "tool_calls";
    } else { delta = { content: name === "marker" ? marker : `Synthetic ${name} complete` }; reason = "stop"; }
    response.writeHead(200, { "content-type": "text/event-stream" });
    for (const item of [{ delta: { role: "assistant" } }, { delta }, { delta: {}, finish_reason: reason }]) response.write(`data: ${JSON.stringify({ id: `synthetic_${requests}`, object: "chat.completion.chunk", created: 1, model: "fixture", choices: [{ index: 0, finish_reason: null, ...item }], usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 } })}\n\n`);
    response.end("data: [DONE]\n\n");
  } catch (error) { calls.push({ error: String(error) }); response.writeHead(500); response.end("synthetic provider refused"); }
});
await new Promise((resolve) => provider.listen(0, "127.0.0.1", resolve));
const permissions = { "*": "deny", compress: "allow" };
const model = { name: "fixture", limit: { context: 100000, output: 2000 } };
const config = generation === 1 ? {
  autoupdate: false, share: "disabled", snapshot: false, model: "fixture/fixture", small_model: "fixture/fixture", permission: permissions,
  plugin: ["file:///fixtures/dcp", `file://${observer}/index.mjs`],
  provider: { fixture: { npm: "@ai-sdk/openai-compatible", name: "Synthetic fixture", options: { baseURL: `http://127.0.0.1:${provider.address().port}/v1`, apiKey: "synthetic-provider-key" }, models: { fixture: { ...model, tool_call: true } } } },
} : {
  update: "disable", share: "disabled", snapshots: false, warming: false, model: "fixture/fixture",
  permissions: Object.entries(permissions).map(([action, effect]) => ({ action, resource: "*", effect })),
  plugins: ["file:///fixtures/dcp", `file://${observer}`],
  providers: { fixture: { name: "Synthetic fixture", package: "@ai-sdk/openai-compatible", settings: { baseURL: `http://127.0.0.1:${provider.address().port}/v1`, apiKey: "synthetic-provider-key" }, models: { fixture: { ...model, capabilities: { tools: true } } } } },
};
fs.writeFileSync(env.OPENCODE_CONFIG, JSON.stringify(config));
const dcpConfig = (permission) => fs.writeFileSync(`${configuration}/dcp.jsonc`, JSON.stringify({ enabled: true, autoUpdate: true, compress: { mode: "range", permission, protectUserMessages: true }, manualMode: { enabled: false } }));
dcpConfig("allow");
fs.writeFileSync(`${configuration}/${generation === 1 ? "tui.json" : "cli.json"}`, JSON.stringify(generation === 1 ? { plugin: ["file:///fixtures/dcp"] } : { plugins: ["file:///fixtures/dcp"], session: { permissions: "prompt" } }));
let server, terminal, diagnostic = "", subscription, subscriptionError, abort;
const observations = () => fs.existsSync("/sandbox/observer.jsonl") ? fs.readFileSync("/sandbox/observer.jsonl", "utf8").trim().split("\n").filter(Boolean).map(JSON.parse) : [];
async function until(predicate, timeout = 30000) {
  const end = Math.min(Date.now() + timeout, deadline);
  while (Date.now() < end) {
    if (subscriptionError) throw subscriptionError;
    if (await predicate()) return;
    if (server && server.exitCode !== null) throw new Error(`server exited: ${diagnostic}`);
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error("bounded DCP observation timed out");
}
async function api(route, body, method = body === undefined ? "GET" : "POST") {
  const remaining = Math.min(30000, deadline - Date.now()); assert.ok(remaining > 0, "case budget exhausted");
  const response = await fetch(base + route, { method, headers: { Authorization: auth, "content-type": "application/json", "x-opencode-directory": directory }, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(Math.ceil(remaining)) });
  assert.ok(response.ok, `${route}: ${response.status} ${response.ok ? "" : await response.text()}`);
  if (response.status === 204) return;
  const output = await response.json(); return generation === 2 ? output.data ?? output.output ?? output : output;
}
async function stop(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return;
  const wait = async () => { for (let count = 0; count < 50 && child.exitCode === null && child.signalCode === null; count++) await new Promise((resolve) => setTimeout(resolve, 100)); };
  child.kill("SIGTERM"); await wait();
  if (child.exitCode === null && child.signalCode === null) { child.kill("SIGKILL"); await wait(); }
  assert.ok(child.exitCode !== null || child.signalCode !== null, "child shutdown unverified");
}
async function start() {
  const eventStart = events.length;
  server = spawn(binary, ["serve", "--hostname", "127.0.0.1", "--port", "43991"], { cwd: directory, env, stdio: ["ignore", "pipe", "pipe"] });
  for (const stream of [server.stdout, server.stderr]) stream.on("data", (bytes) => { diagnostic += bytes; if (diagnostic.length > 1024 * 1024) { subscriptionError = new Error("server diagnostic limit"); server.kill("SIGTERM"); } });
  await until(async () => { try { return (await fetch(base + (generation === 1 ? "/global/health" : "/api/info"), { headers: { Authorization: auth }, signal: AbortSignal.timeout(1000) })).ok; } catch { return false; } });
  abort = new AbortController();
  subscription = (async () => {
    const response = await fetch(base + (generation === 1 ? "/event" : "/api/event"), { headers: { Authorization: auth }, signal: abort.signal }); assert.ok(response.ok);
    let pending = "";
    const decoder = new TextDecoder();
    for await (const bytes of response.body) {
      pending += decoder.decode(bytes, { stream: true }); assert.ok(pending.length < 1024 * 1024);
      let end; while ((end = pending.indexOf("\n\n")) >= 0) {
        for (const line of pending.slice(0, end).split("\n")) if (line.startsWith("data:")) { assert.ok(events.length < 8192); events.push(JSON.parse(line.slice(5))); }
        pending = pending.slice(end + 2);
      }
    }
  })().catch((error) => { if (!abort.signal.aborted) subscriptionError = error; });
  await until(() => events.slice(eventStart).some((item) => item.type === "server.connected"));
}
async function create(permission = "allow") {
  const session = await api(generation === 1 ? "/session" : "/api/session", sessionCreatePayload(generation, directory));
  await api(generation === 1 ? `/session/${session.id}` : `/api/session/${session.id}`, generation === 1 ? { permission: [{ permission: "compress", pattern: "*", action: permission }] } : { permissions: [{ action: "compress", resource: "*", effect: permission }] }, "PATCH");
  return session;
}
async function prompt(session, name) {
  await api(generation === 1 ? `/session/${session.id}/message` : `/api/session/${session.id}/prompt`, generation === 1 ? { agent: "build", parts: [{ type: "text", text: `dcp-case=${name}` }] } : { text: `dcp-case=${name}` });
  if (generation === 2) await api(`/api/experimental/session/${session.id}/wait`, {});
}
const stateFile = (session) => `${env.XDG_DATA_HOME}/opencode/storage/plugin/dcp/${session.id}.json`;
const state = (session) => fs.existsSync(stateFile(session)) ? JSON.parse(fs.readFileSync(stateFile(session), "utf8")) : null;
const blockCount = (session) => state(session)?.prune?.messages?.activeBlockIds?.length ?? 0;
const rpc = (name, input) => api(`/api/rpc/dcp/${name}`, { input });
async function tui(session, blocked = false) {
  const screen = new Screen(); let raw = "", failure;
  const command = generation === 1 ? `${binary} attach ${base} --dir ${directory} --session ${session.id}` : `${binary} ${directory} --server ${base} --session ${session.id}`;
  assert.match(session.id, /^[a-zA-Z0-9_-]+$/);
  terminal = spawn("/usr/bin/script", ["-q", "-e", "-f", "-c", `stty cols 160 rows 60 && exec ${command}`, "/sandbox/tui.typescript"], { env, cwd: directory, stdio: ["pipe", "pipe", "pipe"] });
  terminal.stdin.on("error", (error) => { failure = error; });
  for (const stream of [terminal.stdout, terminal.stderr]) stream.on("data", (bytes) => {
    try { assert.ok(raw.length + bytes.length < 4 * 1024 * 1024, "terminal output limit"); raw += bytes; const replies = screen.feed(bytes); if (replies) terminal.stdin.write(replies); } catch (error) { failure = error; terminal.kill("SIGTERM"); }
  });
  const visible = async (label) => {
    checks.tui_progress = `waiting:${label}`;
    await until(() => { if (failure) throw failure; assert.equal(terminal.exitCode, null, `TUI exited: ${raw}`); if (screen.text().includes("DCP Error")) throw new Error(`DCP modal failed: ${screen.text()}`); return screen.text().includes(label); });
  };
  const send = (text) => { if (failure) throw failure; terminal.stdin.write(text); };
  const click = (label) => { const position = screen.locate(label); send(mouse(position.x + 1, position.y)); };
  async function panel() { send("\x10"); await visible("Search"); await visible("Commands"); send("DCP"); await visible("Open DCP panel"); send("\r"); await visible("Compression command"); }
  try {
    await visible("Synthetic DCP qualification"); screens.push({ view: "session", text: screen.text() }); send("\x1b[I");
    await panel(); await visible("Manual mode"); await visible("Views"); screens.push({ view: "panel", text: screen.text() });
    if (blocked) { await until(() => /denied|not supported by the V2 plugin API/.test(screen.text())); checks.blocked_panel = true; return; }
    click("Token usage"); await visible("Total in context"); await visible("Breakdown");
    assert.match(screen.locate("Total in context").line, /\d/); screens.push({ view: "context", text: screen.text() });
    click("back"); await visible("Compression command"); click("Savings"); await visible("Tokens saved"); await visible("All time"); screens.push({ view: "stats", text: screen.text() });
    click("back"); await visible("Manual mode");
    const toggle = screen.locate("Manual mode"); const column = toggle.line.lastIndexOf("■"); assert.ok(column >= 0, "manual switch not visible");
    send(mouse(column + 1, toggle.y));
    await until(async () => generation === 1 ? state(session)?.manualMode === true : (await rpc("snapshot", { sessionID: session.id })).manualMode === true);
    await prompt(session, "manual"); assert.ok(JSON.stringify(calls.findLast((call) => call.name === "manual").messages).includes("Manual mode is enabled"), "server did not consume panel manual setting");
    send("\x1b"); await until(() => !screen.text().includes("Compression command")); await panel(); await visible("Manual mode"); assert.equal(state(session)?.manualMode, true); screens.push({ view: "manual", text: screen.text() });
    await api(generation === 1 ? "/instance/dispose" : "/api/location/reload", {}); if (generation === 1) await api("/agent");
    send("\x1b"); await until(() => !screen.text().includes("Compression command")); await panel(); await visible("Manual mode"); assert.equal(state(session)?.manualMode, true);
    if (generation === 2) assert.equal((await rpc("snapshot", { sessionID: session.id })).manualMode, true);
    checks.tui = { panel: true, context: true, stats: true, manual_server_consumed_before_reload: true, manual_file_retained_after_reload: true };
  } catch (error) {
    screens.push({ view: "blocked", text: screen.text(), raw });
    throw error;
  } finally {
    if (terminal.exitCode === null) terminal.stdin.write("\x1b\x18q");
    await stop(terminal); terminal = undefined;
  }
}
let result;
try {
  await start();
  if (generation === 2) await until(async () => {
    const inventory = await api("/api/plugin"); const external = inventory.filter((item) => item.source.type !== "builtin");
    if (external.length < 2) return false;
    assert.deepEqual(external.map((item) => item.id).sort(), ["dotfiles.dcp-observer", "opencode-dcp"]);
    const dcp = external.find((item) => item.id === "opencode-dcp"); assert.equal(dcp.state.status, "active"); assert.equal(dcp.source.path, "/fixtures/dcp/server.js"); return true;
  });
  const sessions = {};
  for (const name of ["allow", "ask", "deny", "invalid"]) {
    deadline = Date.now() + 180000;
    const session = await create(name === "invalid" ? "allow" : name); sessions[name] = session;
    await prompt(session, "seed"); const prior = blockCount(session); const eventStart = events.length;
    const operation = prompt(session, name);
    if (name === "ask" && generation === 1) {
      await until(() => events.slice(eventStart).some((event) => event.type === "permission.asked" && event.properties?.sessionID === session.id));
      const request = events.slice(eventStart).find((event) => event.type === "permission.asked" && event.properties?.sessionID === session.id).properties;
      assert.equal(request.tool?.callID, "call_ask"); assert.equal(blockCount(session), prior, "state mutated before approval");
      await api(`/session/${session.id}/permissions/${request.id}`, { response: "once" });
    }
    await operation;
    const success = name === "allow" || name === "ask" && generation === 1;
    const after = blockCount(session);
    if (success) assert.ok(after > prior, `active block did not increase: ${name}`);
    else assert.equal(after, prior, `active block count changed: ${name}`);
    const finish = calls.findLast((call) => call.name === name && call.finished); assert.ok(finish, "model did not receive terminal tool result");
    if (name === "ask" && generation === 2) { v2AskFailure(finish.messages, "call_ask"); assert.ok(!events.slice(eventStart).some((event) => event.type === "permission.asked")); checks.issue655 = "known-blocker-fail-closed"; }
    const observed = observations().filter((item) => item.callID === `call_${name}` && item.sessionID === session.id);
    if (success) { assert.ok(observed.some((item) => item.kind === "before")); assert.ok(observed.some((item) => item.kind === "after")); }
    checks[name] = { block_count_increased: after > prior, frozen_input: observed.some((item) => item.kind === "before"), active_blocks: after };
  }
  deadline = Date.now() + 180000;
  const sample = await create(); await prompt(sample, "marker");
  const messages = await api(generation === 1 ? `/session/${sample.id}/message` : `/api/session/${sample.id}/message?limit=200&order=asc`);
  checks.issue642 = { status: "unresolved", persisted_marker: JSON.stringify(messages).includes("@12@"), event_marker: JSON.stringify(events.filter((event) => (event.data ?? event.properties)?.sessionID === sample.id)).includes("@12@") };
  await tui(sessions.allow);
  deadline = Date.now() + 180000;
  if (generation === 1) { dcpConfig("deny"); await api("/instance/dispose", {}); await api("/agent"); }
  await tui(generation === 1 ? sessions.allow : sessions.ask, true);
  deadline = Date.now() + 180000;
  abort.abort(); await subscription; await stop(server); server = undefined; subscriptionError = undefined; await start();
  const reread = await api(generation === 1 ? `/session/${sample.id}/message` : `/api/session/${sample.id}/message?limit=200&order=asc`);
  assert.equal(JSON.stringify(reread), JSON.stringify(messages), "persisted transcript changed across restart"); checks.marker_transcript_retained_after_restart = true;
  assert.ok(calls.every((call) => !call.error)); assert.ok(requests <= 24);
  result = { status: "dcp-smoke-observed", evidence: "actual-runtime", qualification: qualificationLedger(), version, generation, model_requests: requests, checks, events, calls, screens, observer: observations() };
} catch (error) {
  result = { status: "blocked", version, generation, reason: String(error), model_requests: requests, checks, events, calls, screens, observer: observations(), diagnostic };
  process.exitCode = 1;
} finally {
  try { if (abort) abort.abort(); await subscription; await stop(terminal); await stop(server); }
  catch (error) { result = { ...result, status: "blocked", cleanup_error: String(error) }; process.exitCode = 1; }
  provider.closeAllConnections(); await new Promise((resolve) => provider.close(resolve));
}
console.log(JSON.stringify(result));
