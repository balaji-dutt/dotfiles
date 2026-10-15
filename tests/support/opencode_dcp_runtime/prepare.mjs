import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";

assert.equal(process.argv.length, 6);
assert.equal(process.argv[2], "--peer-policy");
assert.equal(process.argv[3], "legacy-peer-deps");
assert.equal(process.argv[4], "--lock-sha256");
assert.match(process.argv[5], /^[a-f0-9]{64}$/);
const peerPolicy = process.argv[3];
const env = {
  PATH: "/usr/local/bin:/usr/bin:/bin",
  HOME: "/sandbox/home", TMPDIR: "/sandbox/tmp",
  XDG_CONFIG_HOME: "/sandbox/config", XDG_CACHE_HOME: "/sandbox/cache",
  XDG_DATA_HOME: "/sandbox/data", XDG_STATE_HOME: "/sandbox/state",
  NPM_CONFIG_USERCONFIG: "/sandbox/empty.npmrc",
  NPM_CONFIG_GLOBALCONFIG: "/sandbox/global.npmrc",
  NPM_CONFIG_CACHE: "/sandbox/npm-cache",
  NPM_CONFIG_REGISTRY: "https://registry.npmjs.org/",
  NPM_CONFIG_IGNORE_SCRIPTS: "true", npm_config_ignore_scripts: "true",
};
for (const directory of [env.HOME, env.TMPDIR]) fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
for (const filename of [env.NPM_CONFIG_USERCONFIG, env.NPM_CONFIG_GLOBALCONFIG]) fs.writeFileSync(filename, "", { mode: 0o600 });
const pty = "/usr/bin/script";
assert.ok(fs.existsSync(pty), "required existing PTY facility is unavailable; no substitute tools are permitted");
const terminal = spawnSync(pty, ["-qefc", "test -t 0 && test -t 1", "/dev/null"], { env, timeout: 5000, encoding: "utf8", maxBuffer: 64 * 1024 });
assert.equal(terminal.status, 0, "existing PTY facility could not establish a contained terminal");
const lockPath = "/output/package-lock.json";
const lockBytes = fs.readFileSync(lockPath);
const lockSha256 = crypto.createHash("sha256").update(lockBytes).digest("hex");
assert.equal(lockSha256, process.argv[5], "staged lock is not the selected original upstream lock");
const lock = JSON.parse(lockBytes);
for (const [name, entry] of Object.entries(lock.packages)) {
  if (name === "" || name === "tests/logger") continue;
  if (entry.link) {
    assert.equal(name, "node_modules/opencode-request-logger");
    assert.equal(entry.resolved, "tests/logger");
  } else {
    const url = new URL(entry.resolved);
    assert.equal(url.origin, "https://registry.npmjs.org");
    assert.ok(!url.username && !url.password && entry.integrity?.startsWith("sha512-"));
  }
}
for (const filename of ["/output/package.json", "/output/tests/logger/package.json"]) {
  const manifest = JSON.parse(fs.readFileSync(filename));
  assert.ok(!manifest.scripts && !manifest.repository && !manifest.maintenance);
}
const version = spawnSync("/usr/local/bin/npm", ["--ignore-scripts", "--version"], { env, encoding: "utf8", timeout: 5000, maxBuffer: 64 * 1024 });
assert.equal(version.status, 0);
const npmVersion = version.stdout.trim();
assert.match(npmVersion, /^\d+\.\d+\.\d+$/);
const child = spawnSync("/usr/local/bin/npm", ["--ignore-scripts", "ci", "--legacy-peer-deps", "--no-audit", "--no-fund"], {
  cwd: "/output", env, encoding: "utf8", timeout: 600_000, maxBuffer: 4 * 1024 * 1024,
});
if (child.status !== 0) {
  console.log(JSON.stringify({ status: "blocked", phase: "frozen-npm-ci", code: child.status, peer_policy: peerPolicy, npm_version: npmVersion, lock_sha256: lockSha256,
    error: child.error?.message, stdout: child.stdout?.slice(0, 12_000), stderr: child.stderr?.slice(0, 12_000) }));
  process.exit(1);
}
assert.deepEqual(fs.readFileSync(lockPath), lockBytes, "frozen dependency lock changed during preparation");
console.log(JSON.stringify({ status: "dcp-dependencies-prepared", install: "npm-ci", scripts: "disabled", pty,
  peer_policy: peerPolicy, npm_version: npmVersion, lock_sha256: lockSha256 }));
