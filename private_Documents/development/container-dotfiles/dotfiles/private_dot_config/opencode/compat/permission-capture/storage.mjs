import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { LIMITS } from './records.mjs';

const same = (a, b) => a.dev === b.dev && a.ino === b.ino;
const owned = stat => process.platform === 'win32' || stat.uid === process.getuid();
const privateMode = (stat, mode) => process.platform === 'win32' || (stat.mode & 0o777) === mode;

export function storage(deps = {}) {
  const io = deps.fs ?? fs;
  const env = deps.env ?? process.env;
  const base = path.resolve(typeof env.XDG_STATE_HOME === 'string' && path.isAbsolute(env.XDG_STATE_HOME) ?
    env.XDG_STATE_HOME : path.join(env.HOME || os.homedir(), '.local', 'state'));
  const namespace = path.join(base, 'opencode', 'permission-capture-v2');
  const instance = path.join(namespace, randomUUID());
  let initialized;
  const chain = [];

  async function directories() {
    const parsed = path.parse(instance);
    let current = parsed.root;
    for (const part of instance.slice(parsed.root.length).split(path.sep)) {
      current = path.join(current, part);
      let stat;
      try { stat = await io.lstat(current); }
      catch (error) {
        if (error?.code !== 'ENOENT') throw new Error('storage-unavailable');
        try { await io.mkdir(current, { mode: 0o700 }); }
        catch (conflict) { if (conflict?.code !== 'EEXIST') throw new Error('storage-unavailable'); }
        stat = await io.lstat(current);
      }
      if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('storage-conflict');
      if (current === namespace || current === instance) {
        if (!owned(stat) || !privateMode(stat, 0o700)) throw new Error('storage-ownership');
      }
      chain.push([current, stat]);
    }
  }

  async function verifyTree() {
    for (const [directory, expected] of chain) {
      const stat = await io.lstat(directory);
      if (!stat.isDirectory() || stat.isSymbolicLink() || !same(stat, expected)) throw new Error('storage-conflict');
      if ((directory === namespace || directory === instance) && (!owned(stat) || !privateMode(stat, 0o700))) throw new Error('storage-ownership');
    }
  }

  return {
    async create(sessionID) {
      initialized ??= directories();
      await initialized;
      await verifyTree();
      const filename = path.join(instance, createHash('sha256').update(sessionID).digest('hex') + '.jsonl');
      const fd = await io.open(filename, constants.O_CREAT | constants.O_EXCL | constants.O_RDWR | (constants.O_NOFOLLOW ?? 0), 0o600);
      let closed = false;
      let original;
      try { original = await fd.stat(); }
      catch { await fd.close(); throw new Error('storage-unavailable'); }
      const verify = async () => {
        if (closed) throw new Error('storage-closed');
        await verifyTree();
        const stat = await io.lstat(filename);
        const live = await fd.stat();
        if (!stat.isFile() || stat.isSymbolicLink() || !live.isFile() || !owned(stat) || !owned(live) ||
            !privateMode(stat, 0o600) || !same(stat, original) || !same(live, original) || live.nlink !== 1) throw new Error('storage-conflict');
        return live;
      };
      try { await verify(); }
      catch { await fd.close(); throw new Error('storage-conflict'); }
      return {
        async append(buffer) {
          const stat = await verify();
          if (stat.size + buffer.length > LIMITS.file) throw new Error('storage-limit');
          let offset = 0;
          while (offset < buffer.length) {
            const { bytesWritten } = await fd.write(buffer, offset, buffer.length - offset, stat.size + offset);
            if (!Number.isInteger(bytesWritten) || bytesWritten <= 0 || bytesWritten > buffer.length - offset) throw new Error('storage-write');
            offset += bytesWritten;
          }
          await verify();
        },
        async snapshot() {
          const stat = await verify();
          if (stat.size > LIMITS.file) throw new Error('storage-limit');
          const buffer = Buffer.alloc(stat.size);
          let offset = 0;
          while (offset < buffer.length) {
            const { bytesRead } = await fd.read(buffer, offset, buffer.length - offset, offset);
            if (!bytesRead) throw new Error('storage-read');
            offset += bytesRead;
          }
          await verify();
          return buffer.toString('utf8');
        },
        async clear() { await verify(); await fd.truncate(0); await verify(); },
        async close() { if (!closed) { closed = true; await fd.close(); } },
      };
    },
  };
}
