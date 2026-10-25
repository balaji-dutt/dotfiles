import { createCollector, diagnostics } from './collector.mjs';

const supported = value => /^v?(\d+)\.\d+\.\d+(?:[-+].*)?$/.exec(value ?? '')?.[1] >= 2;

export default {
  id: 'dotfiles-agent-attestation-compat',
  server: async () => ({}),
  async setup(ctx) {
    if (ctx.options?.enabled !== true || !supported(ctx.app?.version)) return;
    const warn = diagnostics();
    if (typeof ctx.event?.subscribe !== 'function' || typeof ctx.session?.get !== 'function' ||
        typeof ctx.tool?.hook !== 'function' || typeof ctx.location?.directory !== 'string') {
      warn('collection-unavailable'); return;
    }
    const collector = createCollector(ctx, { warn });
    const abort = new AbortController();
    const registrations = [];
    let disposed = false;
    let iterator;
    try {
      registrations.push(await ctx.tool.hook('execute.before', collector.before));
      registrations.push(await ctx.tool.hook('execute.after', collector.after));
      iterator = ctx.event.subscribe({ signal: abort.signal })[Symbol.asyncIterator]();
    } catch {
      collector.dispose(); abort.abort();
      for (const registration of registrations.reverse()) { try { await registration?.dispose?.(); } catch {} }
      warn('collection-unavailable'); return;
    }
    warn('live-history-only');
    warn('source-capture-unqualified');
    warn('receipt-production-blocked');
    void (async () => {
      try {
        while (!abort.signal.aborted) {
          const next = await iterator.next();
          if (abort.signal.aborted) break;
          if (next.done) { warn('event-stream-unavailable'); collector.dispose(); break; }
          void collector.event(next.value).catch(() => warn('collection-unavailable'));
        }
      } catch { if (!abort.signal.aborted) { warn('event-stream-unavailable'); collector.dispose(); } }
    })();
    return async () => {
      if (disposed) return;
      disposed = true;
      collector.dispose(); abort.abort();
      try { void Promise.resolve(iterator.return?.()).catch(() => {}); } catch {}
      for (const registration of registrations.reverse()) { try { await registration?.dispose?.(); } catch {} }
    };
  },
};
