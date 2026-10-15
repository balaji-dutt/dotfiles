import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";

const env = {
  PATH: "/usr/local/bin:/usr/bin:/bin", HOME: "/sandbox/home", TMPDIR: "/sandbox/tmp",
  XDG_CONFIG_HOME: "/sandbox/config", XDG_CACHE_HOME: "/sandbox/cache", XDG_DATA_HOME: "/sandbox/data", XDG_STATE_HOME: "/sandbox/state",
  NPM_CONFIG_USERCONFIG: "/sandbox/empty.npmrc", NPM_CONFIG_GLOBALCONFIG: "/sandbox/global.npmrc", NPM_CONFIG_CACHE: "/sandbox/npm-cache",
  NPM_CONFIG_IGNORE_SCRIPTS: "true", npm_config_ignore_scripts: "true", NPM_CONFIG_OFFLINE: "true",
};
for (const directory of [env.HOME, env.TMPDIR, env.XDG_CONFIG_HOME, env.XDG_CACHE_HOME, env.XDG_DATA_HOME, env.XDG_STATE_HOME]) fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
for (const filename of [env.NPM_CONFIG_USERCONFIG, env.NPM_CONFIG_GLOBALCONFIG]) fs.writeFileSync(filename, "", { mode: 0o600 });
for (const forbidden of ["/var/run/docker.sock", "/root/.docker", "/etc/opencode", "/Users", "/Library/Managed Preferences"]) assert.ok(!fs.existsSync(forbidden), "unapproved ambient path exists");
await new Promise((resolve, reject) => {
  const socket = net.connect({ host: "1.1.1.1", port: 443 });
  socket.setTimeout(2000, () => { socket.destroy(); reject(new Error("network-none preflight was inconclusive")); });
  socket.once("connect", () => { socket.destroy(); reject(new Error("outbound network is available")); });
  socket.once("error", (error) => ["ENETUNREACH", "EHOSTUNREACH"].includes(error.code) ? resolve() : reject(error));
});

const directory = "/sandbox/build";
fs.cpSync("/fixtures/dependencies", directory, { recursive: true, verbatimSymlinks: true });
fs.cpSync("/fixtures/source", directory, { recursive: true, verbatimSymlinks: true });
const root = JSON.parse(fs.readFileSync(`${directory}/package.json`));
const workspace = JSON.parse(fs.readFileSync(`${directory}/tests/logger/package.json`));
const baseScripts = {
  clean: "rm -rf dist", build: "npm run clean && tsup && tsc --emitDeclarationOnly", "verify:package": "node scripts/verify-package.mjs",
  "check:package": "npm run build && npm run verify:package", typecheck: "tsc --noEmit && npm run typecheck --workspace=tests/logger",
  test: "node --import tsx --test tests/*.test.ts && npm test --workspace=tests/logger", "format:check": "prettier --check .",
};
const workspaceScripts = { clean: "rm -rf dist", build: "npm run clean && tsc", typecheck: "tsc --noEmit", test: "npm run build && node --test tests/*.test.mjs" };
for (const [manifest, scripts] of [[root, baseScripts], [workspace, workspaceScripts]]) {
  for (const [name, definition] of Object.entries(scripts)) {
    assert.equal(manifest.scripts[name].replaceAll("npm --ignore-scripts ", "npm "), definition, `unapproved explicit script closure: ${name}`);
    assert.ok(!/\bnpm (?!\-\-ignore-scripts\b)/.test(manifest.scripts[name]), `nested npm script suppression missing: ${name}`);
  }
}
assert.ok(fs.readFileSync(`${directory}/scripts/verify-package.mjs`, "utf8").includes('["--ignore-scripts", "pack", "--dry-run", "--json"]'));

const deadline = Date.now() + 890_000;
const gates = [];
for (const name of ["test", "typecheck", "check:package", "format:check"]) {
  const argv = ["--ignore-scripts", ...(name === "test" ? ["test"] : ["run", name])];
  const timeout = deadline - Date.now();
  assert.ok(timeout > 0, "upstream build budget exhausted");
  const started = Date.now();
  const child = spawnSync("/usr/local/bin/npm", argv, { cwd: directory, env, encoding: "utf8", timeout, maxBuffer: 4 * 1024 * 1024 });
  const gate = { name, code: child.status, milliseconds: Date.now() - started, error: child.error?.message,
    stdout: child.stdout?.slice(-16_000), stderr: child.stderr?.slice(-16_000) };
  gates.push(gate);
  if (child.status !== 0) {
    console.log(JSON.stringify({ status: "blocked", phase: "upstream-gates", scripts: "disabled", network: "none", gates }));
    process.exit(1);
  }
}
fs.mkdirSync("/output/package", { recursive: true, mode: 0o700 });
fs.cpSync("/fixtures/source", "/output/package", { recursive: true, verbatimSymlinks: true });
for (const relative of ["dist", "node_modules", "tests/logger/dist"]) fs.cpSync(`${directory}/${relative}`, `/output/package/${relative}`, { recursive: true, verbatimSymlinks: true });
console.log(JSON.stringify({ status: "dcp-build-passed", scripts: "disabled", network: "none", gates }));
