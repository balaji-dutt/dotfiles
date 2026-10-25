import fs from 'node:fs';
import path from 'node:path';
import { compactContext, filterAnthropic, supportsAnthropic } from './filter.mjs';

const major = (value) => /^v?(\d+)\.\d+\.\d+(?:[-+].*)?$/.exec(value ?? '')?.[1];
async function waiting(operation, signal) {
  signal.throwIfAborted();
  let listener;
  const aborted = new Promise((_, reject) => { listener = () => reject(signal.reason); signal.addEventListener('abort', listener, { once: true }); });
  try { const result = await Promise.race([Promise.resolve().then(() => { signal.throwIfAborted(); return operation(); }), aborted]); signal.throwIfAborted(); return result; }
  finally { signal.removeEventListener('abort', listener); }
}
function dcpVersion(entry, root) {
  if (entry.source?.type === 'package') return /^@tarquinen\/opencode-dcp(?:@|$)/.test(entry.source.target ?? '') && major(entry.source.version) === '3';
  if (entry.source?.type !== 'local' || typeof root !== 'string') return false;
  const directory = fs.realpathSync(root), source = fs.realpathSync(entry.source.path);
  const file = path.join(directory, 'package.json');
  if (fs.statSync(file).size > 32768) return false;
  const manifest = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (manifest.name !== '@tarquinen/opencode-dcp' || major(manifest.version) !== '3') return false;
  const exports = manifest.exports?.['./server'];
  const selected = typeof exports === 'string' ? exports : exports?.import ?? exports?.default;
  const candidates = ['server.js', selected, manifest.main].filter((value) => typeof value === 'string').map((value) => path.resolve(directory, value));
  return candidates.some((value) => value.startsWith(directory + path.sep) && fs.existsSync(value) && fs.realpathSync(value) === source);
}
async function inspect(request, signal) {
  if (Number(request.headers.get('content-length') ?? 0) > 32 * 1024 * 1024) return null;
  const reader = request.clone().body?.getReader();
  if (!reader) return null;
  const cancel = () => { void reader.cancel(signal.reason).catch(() => {}); };
  signal.addEventListener('abort', cancel, { once: true });
  const chunks = []; let bytes = 0, complete = false;
  try {
    for (;;) {
      const next = await waiting(() => reader.read(), signal);
      if (next.done) { complete = true; break; }
      bytes += next.value.byteLength;
      if (bytes > 32 * 1024 * 1024) return null;
      chunks.push(next.value);
    }
    return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks, bytes)));
  } finally {
    signal.removeEventListener('abort', cancel);
    if (!complete) void reader.cancel().catch(() => {});
    try { reader.releaseLock(); } catch {}
  }
}

export default {
  id: 'dcp-output-compat',
  server: async () => ({}),
  async setup(ctx) {
    if (major(ctx.app?.version) === '1' || ctx.options?.enabled !== true) return;
    const reported = new Set();
    function report(reason) { if (!reported.has(reason) && reported.size < 32) { reported.add(reason); try { console.warn(`[dcp-output-compat] ${reason}`); } catch {} } }
    if (typeof ctx.session?.hook !== 'function' || typeof ctx.plugin?.list !== 'function') { report('unqualified-public-capability'); return; }
    const origins = new Set(['https://api.anthropic.com']);
    for (const value of ctx.options.allowedOrigins ?? []) {
      const url = new URL(value);
      if (url.username || url.password || url.pathname !== '/' || url.search || url.hash || !['https:', 'http:'].includes(url.protocol) || url.protocol === 'http:' && !['127.0.0.1', '[::1]'].includes(url.hostname)) throw new Error('DCP output invalid allowed origin');
      origins.add(url.origin);
    }
    const disposal = new AbortController();
    let active = 0;
    const registration = await ctx.session.hook('http.response', async (event) => {
      if (disposal.signal.aborted || event.kind !== 'primary' || event.request.method !== 'POST') return;
      const url = new URL(event.request.url);
      if (!origins.has(url.origin) || url.pathname !== '/v1/messages' || url.username || url.password) return;
      if (major(ctx.app?.version) !== '2') { report('unqualified-host-major'); return; }
      const type = event.response.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
      const encoding = event.response.headers.get('content-encoding');
      if (event.response.status !== 200 || !event.response.body || type !== 'text/event-stream' || encoding && encoding !== 'identity') { report('unqualified-response-protocol'); return; }
      const signal = AbortSignal.any([event.request.signal, disposal.signal]);
      if (active >= 128) { report('unqualified-active-limit'); return; }
      active++;
      let released = false, filtering = false;
      const release = (outcome) => {
        if (released) return;
        released = true; active--;
        if (outcome) report(outcome.status === 'completed' ? outcome.removed ? 'terminal-marker-removed' : 'clean-response' : `unqualified-stream-${outcome.status}`);
      };
      try {
      let eligible = false;
      try {
        const inventory = await waiting(() => ctx.plugin.list(), signal);
        if (!Array.isArray(inventory?.data)) throw new Error('Unsupported plugin inventory envelope');
        const entries = inventory.data.filter((entry) => entry.id === 'opencode-dcp' && entry.state?.status === 'active');
        if (entries.length !== 1 || !dcpVersion(entries[0], ctx.options.dcpPackageRoot)) { report('unqualified-dcp-identity'); return; }
        const body = await inspect(event.request, signal);
        eligible = body?.stream === true && Array.isArray(body.messages) && compactContext(body);
      } catch { report('unqualified-request-inspection'); return; }
      if (!eligible) { report('unqualified-numbered-context'); return; }
      if (signal.aborted) { report('unqualified-cancelled-inspection'); return; }
      if (!await supportsAnthropic(event.response, signal)) { report('unqualified-response-framing'); return; }
      try {
        event.response = filterAnthropic(event.response, { signal, onFinalize: release });
        filtering = true;
      } catch { release({ status: 'construction' }); }
      } finally { if (!filtering) release(); }
    });
    return async () => { disposal.abort(); await registration?.dispose?.(); };
  },
};
