import path from 'node:path';
import fs from 'node:fs/promises';
import { stateRoot, readJson } from '../../attestation/shared/storage.mjs';
import { CaptureLedger } from './capture.mjs';
import { participant, handoff, key as evidenceKey } from '../../attestation/shared/records.mjs';
import { recognize, recognizeMerge, inject } from '../../attestation/shared/commands.mjs';
import { approvalStore } from '../../attestation/approvals.mjs';
import { run } from '../../attestation/shared/process.mjs';

const identifier = value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$/.test(value);
const key = (session, message) => JSON.stringify([session, message]);
const housekeeping = new Set(['title', 'summary', 'compaction']);
const codes = new Set(['live-history-only', 'source-unavailable', 'source-capability-unavailable', 'receipt-production-blocked',
  'collection-unavailable', 'collection-time-limit', 'ownership-unavailable', 'parent-unavailable',
  'inflight-limit', 'snapshot-limit', 'unsupported-command', 'unsupported-dialect', 'event-stream-unavailable',
  'participant-limit', 'no-response-evidence', 'storage-unavailable']);

export const blockers = Object.freeze({
  attribution: 'No supported complete message-history API in the inspected Promise plugin context.',
  sourceDefinitions: 'Primary-definition provenance is verified at first live step observation, not at an earlier request or retry; unsupported or ambiguous sources are omitted.',
  approvalProduction: 'The v2 submit_plan result contract and exact model-step join are not qualified.',
  powershell: 'The shared injector exit-status contract is not established for the v2 host-owned PowerShell execution path.',
  workspace: 'Workspace-scoped collection requires session.get to verify the workspace ID at every ancestry hop; directory-only locations fail closed.',
});

export function diagnostics(sink = value => console.warn(value)) {
  const seen = new Set();
  return code => {
    if (!codes.has(code) || seen.has(code) || seen.size >= 32) return;
    seen.add(code);
    try { sink(`[dotfiles-agent-attestation-compat] ${code}`); } catch {}
  };
}

export function stepRecord(data) {
  if (!identifier(data?.sessionID) || !identifier(data.assistantMessageID) || !identifier(data.agent) ||
      housekeeping.has(data.agent) || !identifier(data.model?.providerID) || !identifier(data.model?.id) ||
      !Number.isFinite(data.started) || data.started < 0) return;
  const record = participant({ tool: 'opencode', agent: data.agent, model: `${data.model.providerID}/${data.model.id}` });
  return record?.model ? record : undefined;
}

export function literalInvocation(command, dialect) {
  if (!['bash', 'powershell'].includes(dialect)) return;
  const invocation = recognize(command, 'oc-commit', dialect) || recognizeMerge(command, 'opencode', dialect);
  if (!invocation) return;
  if (dialect === 'powershell') return;
  let quote = '';
  for (const char of command) {
    if (quote) { if (char === quote) quote = ''; continue; }
    if (char === "'" || char === '"') quote = char;
    else if (/[*!?\[\]~]/.test(char)) return;
  }
  return invocation;
}

export function createCollector(ctx, {
  env = process.env, root = path.join(stateRoot(env), 'compat-v2'), receiptRoot = stateRoot(env),
  warn = diagnostics(), execute = run, persistenceIO, sourceResolver, io, configDirectory,
} = {}) {
  const snapshots = new Map();
  const pending = new Map();
  const stop = new AbortController();
  const sourceStop = new AbortController();
  const directory = ctx.location.directory;
  const ledger = session => new CaptureLedger('opencode', session, directory, { root, io: persistenceIO, warn: () => warn('storage-unavailable') });
  let active = 0;
  let sourceActive = 0;
  let sourceAdmission = true;
  const capable = sourceResolver || typeof ctx.agent?.get === 'function';
  if (!capable) warn('source-capability-unavailable');
  const resolver = sourceResolver ? Promise.resolve(sourceResolver) : !capable ? Promise.resolve(undefined) : import('./sources.mjs')
    .then(({ createSourceResolver }) => createSourceResolver(ctx, { env, execute, io, configDirectory, warn }))
    .catch(() => { warn('source-capability-unavailable'); return undefined; });

  function closeSources() {
    sourceAdmission = false;
    sourceStop.abort();
    warn('source-unavailable');
  }

  function observeSource(snapshot, identity, sessionID) {
    if (!sourceAdmission || sourceActive >= 128) {
      if (sourceActive >= 128) { warn('inflight-limit'); warn('source-unavailable'); }
      snapshot.source = Promise.resolve(snapshot.record);
      return;
    }
    sourceActive++;
    const abort = new AbortController();
    snapshot.sourceAbort = abort;
    const signal = AbortSignal.any([stop.signal, sourceStop.signal, abort.signal, AbortSignal.timeout(2000)]);
    const deadline = performance.now() + 2000;
    let drained = Promise.resolve();
    const task = (async () => {
      const source = await sourceWaiting(() => resolver, signal);
      if (!source) return snapshot.record;
      if (typeof source.observe !== 'function') { warn('source-capability-unavailable'); return snapshot.record; }
      const session = await rootSession(sessionID, signal, sourceWaiting);
      const file = path.join(ledger(session).directory, `${evidenceKey(identity)}.json`);
      const exists = await sourceWaiting(() => fs.stat(file).catch(error => {
        if (error.code !== 'ENOENT') throw error;
      }), signal);
      if (exists) {
        const entry = await sourceWaiting(() => readJson(file), signal);
        const original = participant(entry?.record);
        if (entry?.evidence !== evidenceKey(identity) || !Number.isFinite(entry.time) || !original) throw new Error();
        return Object.freeze(original);
      }
      signal.throwIfAborted();
      const observation = source.observe(snapshot.record.agent, {
        signal, deadline: Date.now() + Math.max(0, deadline - performance.now()),
      });
      if (typeof observation?.result?.then !== 'function' || typeof observation?.settled?.then !== 'function') {
        closeSources();
        throw new Error();
      }
      drained = observation.settled;
      const pair = await sourceWaiting(() => observation.result, signal);
      if (performance.now() >= deadline || snapshot.sourceOmitted) throw new Error();
      const record = participant({ ...snapshot.record, sourceDefinition: pair?.sourceDefinition, sourceDigest: pair?.sourceDigest });
      if (!record.sourceDefinition) warn('source-unavailable');
      return Object.freeze(record);
    })();
    const settled = () => {
      sourceActive--;
      snapshot.sourceAbort = undefined;
    };
    void task.then(() => drained, () => drained).then(settled, () => {
      closeSources();
      snapshot.sourceAbort = undefined;
    });
    snapshot.source = (async () => {
      try {
        return await waiting(() => task, signal);
      } catch {
        snapshot.sourceOmitted = true;
        if (!stop.signal.aborted) warn('source-unavailable');
        return snapshot.record;
      }
    })();
  }

  async function sourceWaiting(operation, signal) {
    signal.throwIfAborted();
    const value = await operation();
    signal.throwIfAborted();
    return value;
  }

  async function sourced(snapshot, signal, deadline) {
    if (snapshot.sourceOmitted) return snapshot.record;
    const remaining = Math.max(0, deadline - performance.now() - 50);
    const bounded = AbortSignal.any([signal, AbortSignal.timeout(Math.floor(remaining))]);
    try { return await waiting(() => snapshot.source, bounded); }
    catch {
      snapshot.sourceOmitted = true;
      snapshot.sourceAbort?.abort();
      if (!stop.signal.aborted) warn('source-unavailable');
      return snapshot.record;
    }
  }

  function scope() {
    return AbortSignal.any([stop.signal, AbortSignal.timeout(2000)]);
  }

  async function waiting(operation, signal) {
    signal.throwIfAborted();
    let abort;
    const cancelled = new Promise((_, reject) => {
      abort = () => reject(new Error('collection-time-limit'));
      signal.addEventListener('abort', abort, { once: true });
    });
    try {
      const value = await Promise.race([Promise.resolve().then(() => {
        signal.throwIfAborted();
        return operation();
      }), cancelled]);
      signal.throwIfAborted();
      return value;
    } finally { signal.removeEventListener('abort', abort); }
  }

  async function rootSession(id, signal, wait = waiting) {
    const seen = new Set();
    for (let depth = 0; depth < 16; depth++) {
      if (!identifier(id) || seen.has(id)) throw new Error('parent-unavailable');
      seen.add(id);
      const info = await wait(() => ctx.session.get({ sessionID: id }, { signal }), signal);
      if (info?.id !== id || !locationMatches(info)) throw new Error('parent-unavailable');
      if (info.parentID === undefined) return id;
      id = info.parentID;
    }
    throw new Error('parent-unavailable');
  }

  async function safe(fn) {
    if (stop.signal.aborted) return;
    if (active >= 128) { warn('inflight-limit'); return; }
    active++;
    try { return await fn(scope(), performance.now() + 2000); }
    catch (error) {
      if (!stop.signal.aborted) warn(codes.has(error?.message) ? error.message : 'collection-unavailable');
    } finally { active--; }
  }

  function locationMatches(event) {
    return event.location?.directory === directory && event.location?.workspaceID === ctx.location.workspaceID;
  }

  async function event(event) {
    if (stop.signal.aborted || !event || !locationMatches(event)) return;
    const data = event.data;
    if (!identifier(data?.sessionID) || !identifier(data.assistantMessageID)) return;
    const identity = key(data.sessionID, data.assistantMessageID);
    if (event.type === 'session.step.started') {
      const record = stepRecord(data);
      if (!record || snapshots.has(identity)) return;
      if (snapshots.size >= 2048) { closeSources(); snapshots.delete(snapshots.keys().next().value); warn('snapshot-limit'); }
      const snapshot = { record: Object.freeze(record), started: data.started, state: 'started' };
      snapshots.set(identity, snapshot);
      observeSource(snapshot, identity, data.sessionID);
      return;
    }
    if (!['session.step.ended', 'session.step.failed'].includes(event.type)) return;
    const snapshot = snapshots.get(identity);
    if (!snapshot || snapshot.state !== 'started') return;
    snapshot.state = event.type === 'session.step.failed' ? 'failed' : 'ended';
    if (event.type !== 'session.step.ended' ||
        !(Number.isFinite(data.tokens?.output) && data.tokens.output > 0 ||
          Number.isFinite(data.tokens?.reasoning) && data.tokens.reasoning > 0)) return;
    return safe(async (signal, deadline) => {
      const session = await rootSession(data.sessionID, signal);
      const record = await sourced(snapshot, signal, deadline);
      await waiting(() => ledger(session).record(identity, record, snapshot.started, { signal, deadline }), signal);
    });
  }

  async function before(input) {
    if (stop.signal.aborted || ctx.options.handoffMode !== 'command' ||
        !['bash', 'shell', 'powershell'].includes(input.tool) || !identifier(input.id) ||
        !identifier(input.sessionID) || !identifier(input.messageID) || !identifier(input.agent)) return;
    const args = input.input;
    if (!args || typeof args !== 'object' || Array.isArray(args) || typeof args.command !== 'string') return;
    if (Object.hasOwn(env, 'AI_ATTESTATION_JSON') || Object.hasOwn(args, 'AI_ATTESTATION_JSON') ||
        args.env && Object.hasOwn(args.env, 'AI_ATTESTATION_JSON')) return;
    const dialect = ctx.options.dialect;
    if (!['bash', 'powershell'].includes(dialect)) { warn('unsupported-dialect'); return; }
    if (input.tool === 'powershell') { warn('unsupported-dialect'); return; }
    const command = args.command;
    const invocation = literalInvocation(command, dialect);
    if (!invocation) { warn(dialect === 'powershell' ? 'unsupported-dialect' : 'unsupported-command'); return; }
    const call = JSON.stringify([input.sessionID, input.messageID, input.id]);
    if (pending.size >= 128 || pending.has(call)) { warn('inflight-limit'); return; }
    const token = {};
    const observed = snapshots.get(key(input.sessionID, input.messageID));
    const owned = observed?.state === 'started' && observed.record.agent === input.agent ? observed : undefined;
    pending.set(call, token);
    try {
      return await safe(async (signal, deadline) => {
        const session = await rootSession(input.sessionID, signal);
        const records = await waiting(() => ledger(session).records(), signal);
        const approvals = approvalStore({ directory, worktree: directory }, {
          root: receiptRoot, env, warn: () => warn('storage-unavailable'),
          execute: (...args) => waiting(() => execute(...args), signal),
        });
        const planner = await waiting(() => approvals.selected(command), signal);
        if (planner) records.unshift(planner);
        const snapshot = owned ?? snapshots.get(key(input.sessionID, input.messageID));
        if ((owned && owned.state !== 'failed' || snapshot?.state === 'started') && snapshot.record.agent === input.agent) {
          const record = await sourced(snapshot, signal, deadline);
          if (snapshot.state !== 'failed') records.push(record);
        }
        else warn('ownership-unavailable');
        const rewritten = inject(command, handoff(records, 'opencode', warn), dialect, invocation);
        signal.throwIfAborted();
        if (pending.get(call) === token && input.input === args && args.command === command) args.command = rewritten;
      });
    } finally { if (pending.get(call) === token) pending.delete(call); }
  }

  function after(input) {
    pending.delete(JSON.stringify([input.sessionID, input.messageID, input.id]));
  }

  const guarded = fn => async input => {
    try { return await fn(input); }
    catch { if (!stop.signal.aborted) warn('collection-unavailable'); }
  };
  function dispose() {
    if (stop.signal.aborted) return;
    stop.abort(); sourceStop.abort(); snapshots.clear(); pending.clear();
    void resolver.then(value => value?.dispose()).catch(() => {});
  }
  return { event: guarded(event), before: guarded(before), after: guarded(after), dispose };
}
