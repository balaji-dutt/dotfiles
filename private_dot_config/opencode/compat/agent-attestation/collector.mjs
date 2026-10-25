import path from 'node:path';
import { stateRoot } from '../../attestation/shared/storage.mjs';
import { CaptureLedger } from './capture.mjs';
import { participant, handoff } from '../../attestation/shared/records.mjs';
import { recognize, recognizeMerge, inject } from '../../attestation/shared/commands.mjs';
import { approvalStore } from '../../attestation/approvals.mjs';
import { run } from '../../attestation/shared/process.mjs';

const identifier = value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$/.test(value);
const key = (session, message) => JSON.stringify([session, message]);
const housekeeping = new Set(['title', 'summary', 'compaction']);
const codes = new Set(['live-history-only', 'source-capture-unqualified', 'receipt-production-blocked',
  'collection-unavailable', 'collection-time-limit', 'ownership-unavailable', 'parent-unavailable',
  'inflight-limit', 'snapshot-limit', 'unsupported-command', 'unsupported-dialect', 'event-stream-unavailable',
  'participant-limit', 'no-response-evidence', 'storage-unavailable']);

export const blockers = Object.freeze({
  attribution: 'No supported complete message-history API in the inspected Promise plugin context.',
  sourceDefinitions: 'Agent.Info.system equality does not establish authoritative local source origin or capture/reload confidence.',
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
  warn = diagnostics(), execute = run, persistenceIO,
} = {}) {
  const snapshots = new Map();
  const pending = new Map();
  const stop = new AbortController();
  const directory = ctx.location.directory;
  const ledger = session => new CaptureLedger('opencode', session, directory, { root, io: persistenceIO, warn: () => warn('storage-unavailable') });
  let active = 0;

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

  async function rootSession(id, signal) {
    const seen = new Set();
    for (let depth = 0; depth < 16; depth++) {
      if (!identifier(id) || seen.has(id)) throw new Error('parent-unavailable');
      seen.add(id);
      const info = await waiting(() => ctx.session.get({ sessionID: id }, { signal }), signal);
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
      if (snapshots.size >= 2048) { snapshots.delete(snapshots.keys().next().value); warn('snapshot-limit'); }
      snapshots.set(identity, { record, started: data.started, state: 'started' });
      return;
    }
    if (!['session.step.ended', 'session.step.failed'].includes(event.type)) return;
    const snapshot = snapshots.get(identity);
    if (!snapshot || snapshot.state !== 'started') return;
    snapshot.state = 'ended';
    if (event.type !== 'session.step.ended' ||
        !(Number.isFinite(data.tokens?.output) && data.tokens.output > 0 ||
          Number.isFinite(data.tokens?.reasoning) && data.tokens.reasoning > 0)) return;
    return safe(async (signal, deadline) => {
      const session = await rootSession(data.sessionID, signal);
      await waiting(() => ledger(session).record(identity, snapshot.record, snapshot.started, { signal, deadline }), signal);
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
    pending.set(call, token);
    try {
      return await safe(async signal => {
        const session = await rootSession(input.sessionID, signal);
        const records = await waiting(() => ledger(session).records(), signal);
        const approvals = approvalStore({ directory, worktree: directory }, {
          root: receiptRoot, env, warn: () => warn('storage-unavailable'),
          execute: (...args) => waiting(() => execute(...args), signal),
        });
        const planner = await waiting(() => approvals.selected(command), signal);
        if (planner) records.unshift(planner);
        const snapshot = snapshots.get(key(input.sessionID, input.messageID));
        if (snapshot?.state === 'started' && snapshot.record.agent === input.agent) records.push(snapshot.record);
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
  function dispose() { stop.abort(); snapshots.clear(); pending.clear(); }
  return { event: guarded(event), before: guarded(before), after: guarded(after), dispose };
}
