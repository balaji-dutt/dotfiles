import fs from 'node:fs/promises';
import { linkSync } from 'node:fs';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { Ledger } from '../../attestation/shared/storage.mjs';
import { key, participant } from '../../attestation/shared/records.mjs';

export class CaptureLedger extends Ledger {
  constructor(tool, session, worktree, { io = fs, ...options } = {}) {
    super(tool, session, worktree, options);
    this.io = io;
  }

  async record(evidence, value, time, { signal, deadline }) {
    const check = () => {
      signal.throwIfAborted();
      if (performance.now() >= deadline) throw new Error('collection-time-limit');
    };
    check();
    const record = participant(value);
    if (!record) return;
    const exists = await this.io.stat(this.directory).catch(error => {
      if (error.code !== 'ENOENT') throw error;
    });
    check();
    if (!exists) {
      const sessions = await this.io.readdir(path.dirname(this.directory)).catch(error => {
        if (error.code !== 'ENOENT') throw error;
        return [];
      });
      check();
      if (sessions.filter(name => /^[a-f0-9]{64}$/.test(name)).length >= 256) {
        this.warn('session-storage-limit'); return;
      }
    }
    const entries = await this.io.readdir(this.directory).catch(error => {
      if (error.code !== 'ENOENT') throw error;
      return [];
    });
    check();
    if (entries.length >= 2048) { this.warn('ledger-limit'); return; }
    await this.io.mkdir(this.directory, { recursive: true, mode: 0o700 });
    check();
    const file = path.join(this.directory, `${key(evidence)}.json`);
    const temporary = `${file}.${randomUUID()}.tmp`;
    try {
      await this.io.writeFile(temporary, JSON.stringify({ record, time, evidence: key(evidence) }), { flag: 'wx', mode: 0o600 });
      // Publication and its lifecycle check must share one synchronous turn.
      check();
      linkSync(temporary, file);
    } catch (error) {
      if (error.code !== 'EEXIST') throw error;
    } finally { await this.io.rm(temporary, { force: true }); }
  }
}
