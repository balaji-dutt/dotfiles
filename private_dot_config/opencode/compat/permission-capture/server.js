import { capture, settle } from './capture.mjs';
import { LIMITS } from './records.mjs';

const schemas = {
  start: { confirm: { const: 'start' }, scope: { type: 'string', enum: ['shell', 'bash', 'all'], default: 'shell' } },
  stop: { confirm: { const: 'stop' } },
  status: {},
  read: { limit: { type: 'integer', minimum: 1, maximum: 500, default: 50 } },
  clear: { confirm: { const: 'clear permission capture' } },
};

export async function setupWithDependencies(ctx, deps = {}) {
  if (ctx.options?.enabled !== true || !/^v?2\.\d+\.\d+(?:[-+].*)?$/.test(ctx.app?.version ?? '') ||
      typeof ctx.event?.subscribe !== 'function' || typeof ctx.tool?.transform !== 'function') return;
  const collector = capture(deps);
  const abort = new AbortController();
  let iterator;
  let registration;
  let disposed = false;
  let consumption;
  const warn = deps.warn ?? (() => console.warn('permission-capture-v2: incomplete-cleanup'));
  try {
    iterator = ctx.event.subscribe({ signal: abort.signal })[Symbol.asyncIterator]();
    if (typeof iterator.next !== 'function') throw new Error('subscription-unavailable');
    collector.listen();
    const first = iterator.next();
    consumption = (async () => {
      try {
        let next = await first;
        while (!abort.signal.aborted && !next.done) {
          collector.event(next.value);
          next = await iterator.next();
        }
      } catch {} finally { collector.unavailable(); }
    })();
    registration = await ctx.tool.transform(editor => {
      if (disposed) return;
      for (const [name, properties] of Object.entries(schemas)) editor.add({
        name: `permission_capture_${name}`,
        description: `${name} explicitly opted-in permission-request capture for the executing session only. Redaction is best effort; stop and drain before clear.`,
        input: { type: 'object', properties, additionalProperties: false,
          ...(['start', 'stop', 'clear'].includes(name) ? { required: ['confirm'] } : {}) },
        output: { type: 'object' },
        async execute(input, context) {
          let output;
          try { output = await collector.control(name, input, context); }
          catch { output = { ok: false, code: 'capture-unavailable' }; }
          const resultFor = value => ({ output: value, content: [{ type: 'text', text: JSON.stringify(value) }] });
          const result = resultFor(output);
          if (Buffer.byteLength(JSON.stringify(result)) <= LIMITS.response || !output.records?.length) return result;
          const records = output.records;
          let low = 0;
          let high = records.length - 1;
          let bounded = resultFor({ ...output, records: [], limited: true, truncated: true });
          while (low <= high) {
            const count = Math.floor((low + high) / 2);
            const candidate = resultFor({ ...output, records: records.slice(0, count), limited: true, truncated: true });
            if (Buffer.byteLength(JSON.stringify(candidate)) <= LIMITS.response) {
              bounded = candidate; low = count + 1;
            } else high = count - 1;
          }
          return bounded;
        },
      });
    });
  } catch {
    disposed = true;
    abort.abort();
    try { void Promise.resolve(iterator?.return?.()).catch(() => {}); } catch {}
    if (!await collector.dispose()) warn();
    try { await registration?.dispose?.(); } catch {}
    return;
  }
  return async () => {
    if (disposed) return;
    disposed = true;
    abort.abort();
    let returned;
    let cleanupFailed = false;
    try { returned = Promise.resolve(iterator.return?.()).catch(() => { cleanupFailed = true; }); }
    catch { cleanupFailed = true; returned = Promise.resolve(); }
    const cleanup = collector.dispose();
    const unhook = Promise.resolve().then(() => registration?.dispose?.()).catch(() => { cleanupFailed = true; });
    const settled = await settle(Promise.all([consumption, returned, unhook]), deps.drainMs ?? 2000);
    if (!await cleanup || !settled || cleanupFailed) warn();
  };
}

export default { id: 'dotfiles-permission-capture-compat', setup: ctx => setupWithDependencies(ctx), server: async () => ({}) };
