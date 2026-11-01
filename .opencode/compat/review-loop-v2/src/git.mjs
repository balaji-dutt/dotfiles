import { execFile } from "node:child_process";
import { promisify } from "node:util";
import * as fs from "node:fs/promises";
import path from "node:path";
import { createHash } from "node:crypto";
import { LIMITS, digest, safeRelative } from "./state.mjs";

const exec = promisify(execFile);
const inside = (parent, child) =>
  child === parent ||
  (!path.relative(parent, child).startsWith(`..${path.sep}`) &&
    path.relative(parent, child) !== ".." &&
    !path.isAbsolute(path.relative(parent, child)));

export async function git(cwd, args) {
  const env = Object.fromEntries(
    Object.entries(process.env).filter(([key]) => !key.startsWith("GIT_")),
  );
  env.GIT_CONFIG_NOSYSTEM = "1";
  env.GIT_CONFIG_GLOBAL = "/dev/null";
  return (
    await exec("git", ["--no-optional-locks", "-c", "core.fsmonitor=false", ...args], {
      cwd,
      env,
      timeout: LIMITS.gitMs,
      maxBuffer: 16 * 1024 * 1024,
    })
  ).stdout;
}

export async function resolveRoot(directory) {
  const active = await fs.realpath(directory);
  const worktree = await fs.realpath((await git(active, ["rev-parse", "--show-toplevel"])).trim());
  if (!inside(worktree, active)) throw new Error("unverified-worktree");
  const gitdir = await fs.realpath((await git(active, ["rev-parse", "--absolute-git-dir"])).trim());
  return Object.freeze({ worktree, gitdir, key: digest(`${worktree}\0${gitdir}`) });
}

export async function relativePath(root, file) {
  if (typeof file !== "string" || !file || file.includes("\0"))
    throw new Error("invalid-observed-path");
  const absolute = path.resolve(root.worktree, file);
  if (!inside(root.worktree, absolute)) throw new Error("path-outside-root");
  let ancestor = absolute;
  while (true) {
    try {
      const stat = await fs.lstat(ancestor);
      const real =
        stat.isSymbolicLink() && ancestor === absolute
          ? path.join(await fs.realpath(path.dirname(ancestor)), path.basename(ancestor))
          : await fs.realpath(ancestor);
      if (!inside(root.worktree, real)) throw new Error("path-symlink-escape");
      break;
    } catch (error) {
      if (error.code !== "ENOENT") throw error;
      const parent = path.dirname(ancestor);
      if (parent === ancestor) throw new Error("unverified-path");
      ancestor = parent;
    }
  }
  const relative = path.relative(root.worktree, absolute).split(path.sep).join("/");
  if (!safeRelative(relative)) throw new Error("invalid-relative-path");
  return relative;
}

export async function snapshot(root, policy, { budget = LIMITS.snapshotBytes } = {}) {
  const output = await git(root.worktree, [
    "status",
    "--porcelain=v1",
    "-z",
    "--untracked-files=all",
    "--no-renames",
  ]);
  const files = new Map();
  let remaining = budget;
  let complete = true;
  for (const entry of output.split("\0").filter(Boolean)) {
    const file = await relativePath(root, entry.slice(3));
    if (policy.isExempt(file)) continue;
    if (files.size >= LIMITS.paths) throw new Error("snapshot-path-limit");
    const absolute = path.join(root.worktree, file);
    try {
      const stat = await fs.lstat(absolute);
      if (stat.isSymbolicLink()) files.set(file, `link:${await fs.readlink(absolute)}`);
      else if (!stat.isFile()) files.set(file, `other:${stat.mode & 0o7777}`);
      else if (stat.size > remaining) {
        files.set(file, null);
        complete = false;
      } else {
        const bytes = await fs.readFile(absolute);
        if (bytes.length > remaining) {
          files.set(file, null);
          complete = false;
        } else {
          remaining -= bytes.length;
          files.set(
            file,
            `file:${stat.mode & 0o111}:${createHash("sha256").update(bytes).digest("hex")}`,
          );
        }
      }
    } catch (error) {
      if (error.code === "ENOENT") files.set(file, "missing");
      else {
        files.set(file, null);
        complete = false;
      }
    }
  }
  return { files, complete };
}

export function changed(before, after) {
  const files = [];
  for (const [file, current] of after.files) {
    const prior = before.files.get(file);
    if (current !== null && prior !== null && current !== prior) files.push(file);
  }
  return { files, complete: before.complete && after.complete };
}
