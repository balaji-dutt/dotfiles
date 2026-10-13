import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

const env = {
  PATH: "/usr/local/bin:/usr/bin:/bin",
  HOME: "/sandbox/home",
  TMPDIR: "/sandbox/tmp",
  XDG_CONFIG_HOME: "/sandbox/config",
  XDG_CACHE_HOME: "/sandbox/cache",
  XDG_DATA_HOME: "/sandbox/data",
  XDG_STATE_HOME: "/sandbox/state",
  NPM_CONFIG_USERCONFIG: "/sandbox/empty.npmrc",
  NPM_CONFIG_GLOBALCONFIG: "/sandbox/global.npmrc",
  NPM_CONFIG_CACHE: "/sandbox/npm-cache",
  NPM_CONFIG_REGISTRY: "https://registry.npmjs.org/",
  NPM_CONFIG_IGNORE_SCRIPTS: "true",
};
for (const folder of [env.HOME, env.TMPDIR]) fs.mkdirSync(folder, { recursive: true });
for (const file of [env.NPM_CONFIG_USERCONFIG, env.NPM_CONFIG_GLOBALCONFIG]) fs.writeFileSync(file, "");
const hosts = [];
for (const name of fs.readdirSync("/output").sort()) {
  const cwd = path.join("/output", name);
  const flags = ["--ignore-scripts", "--no-audit", "--no-fund", "--omit=optional"];
  const frozen = fs.existsSync(path.join(cwd, "package-lock.json"));
  if (!frozen && !process.argv.includes("--generate-locks")) throw new Error("committed frozen lock is required");
  const commands = frozen ? [["ci", ...flags]] : [["install", "--package-lock-only", ...flags], ["ci", ...flags]];
  for (const args of commands) {
    if (args[0] === "ci") {
      const lock = JSON.parse(fs.readFileSync(path.join(cwd, "package-lock.json"), "utf8"));
      for (const [name, pkg] of Object.entries(lock.packages)) {
        if (!name) continue;
        const url = new URL(pkg.resolved);
        if (url.origin !== "https://registry.npmjs.org" || url.username || url.password || !pkg.integrity?.startsWith("sha512-")) {
          throw new Error("dependency lock contains an unapproved source or integrity");
        }
      }
    }
    const child = spawnSync("/usr/local/bin/npm", args, { cwd, env, encoding: "utf8", timeout: 180_000, maxBuffer: 4 * 1024 * 1024 });
    if (child.status !== 0) throw new Error(`frozen dependency preparation failed: ${child.stderr}`);
  }
  hosts.push({ version: name, lock: "package-lock.json", install: frozen ? "npm-ci" : "generated-lock", lock_sha256: crypto.createHash("sha256").update(fs.readFileSync(path.join(cwd, "package-lock.json"))).digest("hex") });
}
console.log(JSON.stringify({ status: "prepared", scripts: "disabled", hosts }));
