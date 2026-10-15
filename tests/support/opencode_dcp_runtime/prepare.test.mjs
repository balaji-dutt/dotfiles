import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import vm from "node:vm";
import test from "node:test";

const source = fs.readFileSync(new URL("./prepare.mjs", import.meta.url), "utf8");

async function prepare(options = {}) {
  const lock = Buffer.from('{"packages":{"":{},"tests/logger":{}}}\n');
  const expected = crypto.createHash("sha256").update(lock).digest("hex");
  const calls = [];
  const output = [];
  let changed = false;
  const fakeFs = {
    mkdirSync() {}, writeFileSync() {},
    existsSync: () => options.pty !== false,
    readFileSync(filename) {
      if (filename === "/output/package-lock.json") return changed ? Buffer.from("changed") : lock;
      return Buffer.from(JSON.stringify(options.scripts ? { scripts: { install: "unapproved" } } : { private: true }));
    },
  };
  const spawnSync = (executable, argv, settings) => {
    calls.push({ executable, argv: Array.from(argv), settings });
    if (executable === "/usr/bin/script") return { status: 0 };
    if (argv.includes("--version")) return { status: 0, stdout: "11.19.0\n" };
    changed = options.changed === true;
    return { status: options.failed ? 1 : 0, stdout: "", stderr: options.failed ? "EUSAGE: synthetic frozen-install refusal" : "" };
  };
  const context = vm.createContext({ Buffer, URL, console: { log: (text) => output.push(JSON.parse(text)) },
    process: { argv: ["node", "/fixtures/prepare.mjs", "--peer-policy", options.policy ?? "legacy-peer-deps", "--lock-sha256", options.hash ?? expected],
      exit(code) { throw new Error(`synthetic-exit:${code}`); } },
  });
  const module = new vm.SourceTextModule(source, { context });
  await module.link((specifier) => {
    const exports = { "node:assert/strict": { default: assert }, "node:crypto": { default: crypto },
      "node:fs": { default: fakeFs }, "node:child_process": { spawnSync } }[specifier];
    assert.ok(exports, `unapproved import: ${specifier}`);
    return new vm.SyntheticModule(Object.keys(exports), function () {
      for (const [name, value] of Object.entries(exports)) this.setExport(name, value);
    }, { context });
  });
  let error;
  try { await module.evaluate(); } catch (caught) { error = caught; }
  return { calls, output, error, expected };
}

test("explicit DCP peer policy and every npm command retain script suppression", async () => {
  const result = await prepare();
  assert.equal(result.error, undefined);
  const npm = result.calls.filter((call) => call.executable === "/usr/local/bin/npm");
  assert.equal(npm.length, 2);
  assert.deepEqual(npm[0].argv, ["--ignore-scripts", "--version"]);
  assert.deepEqual(npm[1].argv, ["--ignore-scripts", "ci", "--legacy-peer-deps", "--no-audit", "--no-fund"]);
  for (const call of npm) {
    assert.equal(call.settings.env.npm_config_ignore_scripts, "true");
    assert.equal(call.settings.env.NPM_CONFIG_IGNORE_SCRIPTS, "true");
    assert.equal(call.settings.env.NPM_CONFIG_REGISTRY, "https://registry.npmjs.org/");
  }
  assert.equal(result.output[0].peer_policy, "legacy-peer-deps");
  assert.equal(result.output[0].lock_sha256, result.expected);
});

test("failed frozen install is blocked with evidence and no fallback", async () => {
  const result = await prepare({ failed: true });
  assert.match(result.error.message, /synthetic-exit:1/);
  assert.equal(result.calls.filter((call) => call.argv.includes("ci")).length, 1);
  assert.equal(result.output[0].status, "blocked");
  assert.equal(result.output[0].npm_version, "11.19.0");
  assert.match(result.output[0].stderr, /EUSAGE/);
});

test("unknown policy, changed lock, scripts and missing PTY cannot pass", async () => {
  for (const options of [{ policy: "force" }, { hash: "0".repeat(64) }, { scripts: true }, { pty: false }, { changed: true }]) {
    const result = await prepare(options);
    assert.ok(result.error);
    assert.ok(!result.output.some((item) => item.status === "dcp-dependencies-prepared"));
    if (!options.changed) assert.equal(result.calls.filter((call) => call.argv.includes("ci")).length, 0);
  }
});
