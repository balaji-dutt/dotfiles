import { createHash } from 'node:crypto';
import { LIMITS, counters, object, record, text } from './records.mjs';
import { storage } from './storage.mjs';

export async function settle(promise, milliseconds = 2000) {
  let timer;
  try {
    return await Promise.race([promise.then(() => true, () => true),
      new Promise(resolve => { timer = setTimeout(() => resolve(false), milliseconds); })]);
  } finally { clearTimeout(timer); }
}

export function capture(deps = {}) {
  const files = storage(deps);
  const handles = new Map();
  let listening = false;
  let disposed = false;
  let queued = 0;
  const drain = promise => settle(promise, deps.drainMs ?? 2000);
  const fail = (h, code, dropped = 0) => {
    h.recording = false; h.incomplete = true; h.error = code;
    h.counts.errors++; h.counts.gaps++; h.counts.dropped += dropped;
  };
  const enqueue = (h, operation) => {
    h.pending++;
    const result = h.tail.then(operation).finally(() => { h.pending--; });
    h.tail = result.catch(() => {});
    return result;
  };
  function status(h) {
    return { listening: listening && !disposed, recording: h?.recording ?? false,
      draining: Boolean(h?.pending), state: disposed ? 'disposed' : !listening ? 'unavailable' :
        h?.pending && !h.recording ? 'stopping' : h?.error ? 'error' : h?.recording ? 'recording' : 'stopped',
      hasFile: Boolean(h?.file), scope: h?.scope ?? null, generation: h?.generation ?? 0,
      incomplete: h?.incomplete ?? false, error: h?.error ?? null,
      counts: { ...(h?.counts ?? counters()) },
      evidence: 'Pending permission requests for this session; not UI dispatch proof. Redaction is best effort.',
      privacy: process.platform === 'win32' ? 'Windows ACL isolation unverified' : 'Private POSIX owned file' };
  }
  function handle(sessionID) {
    let h = handles.get(sessionID);
    if (!h) {
      if (handles.size >= LIMITS.handles) return undefined;
      h = { counts: counters(), tail: Promise.resolve(), pending: 0, generation: 0, epoch: 0,
        recording: false, incomplete: false, error: null, scope: null, file: null,
        ids: new Set(), bytes: 0, dirty: false };
      handles.set(sessionID, h);
    }
    return h;
  }
  const response = (ok, code, h, extra = {}) => ({ ok, code, ...status(h), ...extra });

  return {
    listen() { if (!disposed) listening = true; },
    unavailable() {
      if (!listening) return;
      listening = false;
      for (const h of handles.values()) {
        h.epoch++;
        if (h.recording || h.pending) fail(h, 'event-stream-unavailable');
      }
    },
    event(event) {
      if (!listening || disposed || event?.type !== 'permission.asked') return;
      const data = event.data;
      if (!object(data) || typeof data.sessionID !== 'string') return;
      const h = handles.get(data.sessionID);
      if (!h?.recording) return;
      h.counts.observed++;
      if (typeof data.action !== 'string' || typeof data.id !== 'string' || !data.id ||
          Buffer.byteLength(data.id) > LIMITS.text) { h.counts.malformed++; return; }
      if (h.scope === 'shell' && data.action !== 'shell' && data.action !== 'bash') { h.counts.filtered++; return; }
      const id = createHash('sha256').update(data.id).digest('hex');
      if (h.ids.has(id)) { h.counts.duplicate++; return; }
      if (h.ids.size >= LIMITS.dedup) { fail(h, 'dedup-limit', 1); return; }
      const safe = record(data);
      if (!safe) { h.counts.malformed++; return; }
      const buffer = Buffer.from(JSON.stringify(safe) + '\n');
      if (queued >= LIMITS.queued) { fail(h, 'queue-limit', 1); return; }
      if (h.bytes + buffer.length > LIMITS.file) { fail(h, 'file-limit', 1); return; }
      h.ids.add(id); h.bytes += buffer.length; queued++;
      const generation = h.generation;
      void enqueue(h, async () => {
        try {
          if (generation !== h.generation || !h.file) { fail(h, 'generation-conflict', 1); return; }
          await h.file.append(h.dirty ? Buffer.concat([Buffer.from('\n'), buffer]) : buffer);
          h.dirty = false; h.counts.written++;
        } catch { h.dirty = true; fail(h, 'write-unavailable', 1); }
        finally { queued--; }
      }).catch(() => { fail(h, 'write-unavailable', 1); });
    },
    async control(name, input, context) {
      const allowed = { start: ['confirm', 'scope'], stop: ['confirm'], status: [], read: ['limit'], clear: ['confirm'] }[name];
      const sessionID = context?.sessionID;
      if (!allowed || !object(input) || Object.keys(input).some(key => !allowed.includes(key)) ||
          typeof sessionID !== 'string' || !sessionID || Buffer.byteLength(sessionID) > LIMITS.text || !context?.signal) {
        return response(false, 'invalid-arguments');
      }
      let h = handles.get(sessionID);
      if ((name === 'start' && (input.confirm !== 'start' ||
          (input.scope !== undefined && !['shell', 'bash', 'all'].includes(input.scope)))) ||
          (name === 'stop' && input.confirm !== 'stop') ||
          (name === 'clear' && input.confirm !== 'clear permission capture') ||
          (name === 'read' && input.limit !== undefined && (!Number.isInteger(input.limit) || input.limit < 1 || input.limit > 500))) {
        return response(false, 'invalid-arguments', h);
      }
      if (disposed || context.signal.aborted) return response(false, disposed ? 'disposed' : 'cancelled', h);
      if (name === 'status') return response(true, 'status', h);
      if (name === 'start') {
        if (!listening) return response(false, 'event-stream-unavailable', h);
        const scope = input.scope === 'all' ? 'all' : 'shell';
        if (h?.recording) return response(h.scope === scope, h.scope === scope ? 'already-started' : 'scope-conflict', h);
        if (h?.pending || h?.error) return response(false, 'unavailable', h);
        h ??= handle(sessionID);
        if (!h) return response(false, 'handle-limit');
        const epoch = ++h.epoch;
        try {
          await enqueue(h, async () => {
            h.file ??= await files.create(sessionID);
            if (disposed || !listening || context.signal.aborted || epoch !== h.epoch) return;
            h.scope = scope; h.recording = true;
          });
        } catch { fail(h, 'storage-unavailable'); }
        return response(h.recording, h.recording ? 'started' : h.error ?? 'cancelled', h);
      }
      if (!h) return response(name !== 'clear', 'no-capture', h, name === 'read' ? { records: [] } : {});
      if (name === 'stop') {
        h.epoch++;
        if (h.recording) h.counts.gaps++;
        h.recording = false;
        const drained = await drain(enqueue(h, async () => {}));
        if (!drained) { h.incomplete = true; return response(false, 'drain-timeout', h); }
        return response(true, 'stopped', h);
      }
      if (name === 'clear') {
        if (h.recording || h.pending || !h.file) return response(false, 'stop-and-drain-required', h);
        try {
          await enqueue(h, async () => {
            if (disposed || context.signal.aborted) return;
            await h.file.clear();
            h.generation++; h.epoch++; h.ids.clear(); h.bytes = 0; h.dirty = false;
            h.counts = counters(); h.error = null; h.incomplete = false;
          });
          return response(!disposed && !context.signal.aborted, disposed || context.signal.aborted ? 'cancelled' : 'cleared', h);
        } catch { fail(h, 'clear-unavailable'); return response(false, 'clear-unavailable', h); }
      }
      if (name === 'read') {
        if (!h.file) return response(false, 'unavailable', h, { records: [] });
        let result;
        const work = enqueue(h, async () => {
          if (disposed || context.signal.aborted) return;
          try {
            const snapshot = await h.file.snapshot();
            const records = [];
            let malformed = 0;
            let budget = 4096;
            let limited = false;
            const limit = input.limit ?? 50;
            for (const line of snapshot.split('\n')) {
              if (!line) continue;
              let safe;
              try {
                if (Buffer.byteLength(line) <= LIMITS.record) safe = record(JSON.parse(line), { persisted: true });
              } catch {}
              if (!safe || safe.sessionID !== text(sessionID)) { malformed++; continue; }
              const size = Buffer.byteLength(JSON.stringify(safe)) + 1;
              if (records.length >= limit || budget + size > LIMITS.response) { limited = true; continue; }
              records.push(safe); budget += size;
            }
            h.counts.malformed += malformed;
            result = { records, malformedLines: malformed, limited };
          } catch { fail(h, 'read-unavailable'); }
        });
        if (!await drain(work)) return response(false, 'snapshot-timeout', h, { records: [] });
        return response(Boolean(result) && !disposed && !context.signal.aborted, result ? 'read' : 'read-unavailable', h,
          !disposed && !context.signal.aborted && result ? result : { records: [] });
      }
    },
    async dispose() {
      if (disposed) return true;
      disposed = true; listening = false;
      const cleanup = [];
      let closeFailed = false;
      for (const h of handles.values()) {
        h.recording = false; h.epoch++;
        cleanup.push(enqueue(h, async () => {
          if (h.file) { try { await h.file.close(); } catch { closeFailed = true; fail(h, 'close-unavailable'); } }
        }));
      }
      const done = await drain(Promise.allSettled(cleanup));
      if (!done) for (const h of handles.values()) if (h.pending) { h.incomplete = true; h.counts.gaps++; }
      return done && !closeFailed;
    },
  };
}
