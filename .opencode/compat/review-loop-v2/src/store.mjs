import * as fs from "node:fs/promises";
import path from "node:path";
import { randomUUID } from "node:crypto";
import { constants } from "node:fs";
import { LIMITS, emptyState, validate } from "./state.mjs";

export class FileStore {
  constructor(directory, { io = fs, lockMs = LIMITS.lockMs } = {}) {
    this.io = io;
    this.directory = directory;
    this.file = path.join(directory, "state.json");
    this.lock = path.join(directory, "state.lock");
    this.lockMs = lockMs;
    this.tail = Promise.resolve();
    this.closed = false;
    this.seen = false;
  }

  check() {
    if (this.closed) throw new Error("store-disposed");
  }

  async load() {
    try {
      const handle = await this.io.open(this.file, constants.O_RDONLY | constants.O_NOFOLLOW);
      try {
        const stat = await handle.stat();
        if (!stat.isFile() || stat.mode & 0o077) throw new Error("unsafe-state-file");
        if (stat.size > LIMITS.bytes) throw new Error("state-byte-limit");
        const text = await handle.readFile("utf8");
        this.seen = true;
        return validate(JSON.parse(text));
      } finally {
        await handle.close();
      }
    } catch (error) {
      if (error.code === "ENOENT" && !this.seen) return emptyState();
      throw error;
    }
  }

  async acquire() {
    const started = Date.now();
    await this.io.mkdir(this.directory, { recursive: true, mode: 0o700 });
    const directory = await this.io.lstat(this.directory);
    if (!directory.isDirectory() || directory.isSymbolicLink() || directory.mode & 0o077)
      throw new Error("unsafe-state-directory");
    while (true) {
      this.check();
      try {
        await this.io.mkdir(this.lock, { mode: 0o700 });
        return;
      } catch (error) {
        if (error.code !== "EEXIST") throw error;
        if (Date.now() - started >= this.lockMs) throw new Error("state-contention");
        await new Promise((resolve) => setTimeout(resolve, Math.min(20, this.lockMs)));
      }
    }
  }

  execute(reducer) {
    const operation = this.tail.then(async () => {
      this.check();
      await this.acquire();
      let temporary;
      try {
        const state = await this.load();
        this.check();
        if (!reducer) return structuredClone(state);
        const result = reducer(state);
        if (result && typeof result.then === "function") throw new Error("async-state-reducer");
        const text = JSON.stringify(validate(state));
        temporary = path.join(this.directory, `state.${randomUUID()}.tmp`);
        const handle = await this.io.open(temporary, "wx", 0o600);
        try {
          await handle.writeFile(text);
          await handle.sync();
        } finally {
          await handle.close();
        }
        this.check();
        await this.io.rename(temporary, this.file);
        this.seen = true;
        temporary = undefined;
        const parent = await this.io.open(this.directory, "r");
        try {
          await parent.sync();
        } finally {
          await parent.close();
        }
        return result;
      } finally {
        try {
          if (temporary) await this.io.rm(temporary, { force: true });
        } finally {
          await this.io.rmdir(this.lock);
        }
      }
    });
    this.tail = operation.catch(() => {});
    return operation;
  }

  read() {
    return this.execute();
  }
  update(reducer) {
    return this.execute(reducer);
  }
  async dispose() {
    this.closed = true;
    await this.tail;
  }
}
