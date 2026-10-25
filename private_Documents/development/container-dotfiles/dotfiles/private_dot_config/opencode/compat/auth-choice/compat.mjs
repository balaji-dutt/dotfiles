import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ID = 'anthropic-tool-choice-compat';
const AUTH = 'ex-machina.anthropic-auth';
const MAX_BYTES = 32 * 1024 * 1024;
const unavailable = () => new Error('Anthropic named-choice compatibility unavailable');
export const major = (version) => /^v?(\d+)\.\d+\.\d+(?:[-+].*)?$/.exec(version ?? '')?.[1];

export function helperBehavior(helper) {
  if (typeof helper.ToolNameAliasTable !== 'function' || typeof helper.rewriteRequestBody !== 'function') throw unavailable();
  const decisions = [];
  for (const name of ['fixture_probe', `mcp_${'long_name_'.repeat(8)}`]) {
    const table = new helper.ToolNameAliasTable({ maxEntries: 16, maxBytes: 16384 });
    try {
      const expected = table.encode(name);
      if (typeof expected !== 'string' || !expected || Buffer.byteLength(expected) > 64 || expected === name) throw unavailable();
      const original = { tools: [{ name, input_schema: { type: 'object' } }], tool_choice: { type: 'tool', name }, messages: [{ role: 'user', content: 'Compatibility capability check' }] };
      const value = JSON.parse(helper.rewriteRequestBody(JSON.stringify(original), undefined, table));
      if (value.tools?.length !== 1 || value.tools[0].name !== expected || value.tool_choice?.type !== 'tool') throw unavailable();
      if (value.tool_choice.name === value.tools[0].name) decisions.push('upstream-fixed');
      else if (value.tool_choice.name === name && value.tools[0].name !== name) decisions.push('repair');
      else throw unavailable();
    } finally { table.dispose(); }
  }
  if (decisions[0] !== decisions[1]) throw unavailable();
  return decisions[0];
}

export function correctedBody(text, helper, behavior) {
  const original = JSON.parse(text);
  const choice = original?.tool_choice;
  if (!choice || choice.type !== 'tool' || typeof choice.name !== 'string' || !choice.name) return null;
  if (behavior === 'upstream-fixed') return null;
  if (behavior !== 'repair' || !Array.isArray(original.tools) || original.tools.length > 256) throw unavailable();
  const table = new helper.ToolNameAliasTable({ maxEntries: 1024, maxBytes: 1024 * 1024 });
  try {
    const rewritten = JSON.parse(helper.rewriteRequestBody(text, undefined, table));
    if (!Array.isArray(rewritten.tools) || rewritten.tools.length !== original.tools.length) throw unavailable();
    const direct = original.tools.map((tool, index) => tool?.name === choice.name ? index : -1).filter((index) => index >= 0);
    const aliases = rewritten.tools.map((tool, index) => tool?.name === choice.name ? index : -1).filter((index) => index >= 0);
    if (direct.length > 1 || aliases.length > 1 || direct.length && aliases.length && direct[0] !== aliases[0]) throw unavailable();
    if (!direct.length) {
      if (aliases.length !== 1) throw unavailable();
      return null;
    }
    const alias = rewritten.tools[direct[0]]?.name;
    if (typeof alias !== 'string' || !alias || Buffer.byteLength(alias) > 64) throw unavailable();
    if (alias === choice.name) return null;
    original.tool_choice = { ...choice, name: alias };
    return JSON.stringify(original);
  } finally { table.dispose(); }
}

export async function abortable(operation, signal) {
  signal.throwIfAborted();
  let listener;
  const aborted = new Promise((_, reject) => { listener = () => reject(signal.reason); signal.addEventListener('abort', listener, { once: true }); });
  try { const result = await Promise.race([Promise.resolve().then(() => { signal.throwIfAborted(); return operation(); }), aborted]); signal.throwIfAborted(); return result; }
  finally { signal.removeEventListener('abort', listener); }
}

async function textOf(request, signal) {
  const reader = request.clone().body?.getReader();
  if (!reader) return '';
  let rejectAbort;
  const aborted = new Promise((_, reject) => { rejectAbort = reject; });
  const abort = () => { void reader.cancel(signal.reason).catch(() => {}); rejectAbort(signal.reason); };
  signal.addEventListener('abort', abort, { once: true });
  if (signal.aborted) abort();
  let length = 0;
  const chunks = [];
  try {
    for (;;) {
      const value = await Promise.race([reader.read(), aborted]);
      if (value.done) break;
      length += value.value.byteLength;
      if (length > MAX_BYTES) { void reader.cancel().catch(() => {}); throw unavailable(); }
      chunks.push(value.value);
    }
    return new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks, length));
  } finally { signal.removeEventListener('abort', abort); reader.releaseLock(); }
}

export async function setupChoice(ctx, base, suppliedHelper) {
  if (major(ctx.app?.version) === '1') return;
  if (typeof ctx.session?.hook !== 'function' || typeof ctx.integration?.connection?.active !== 'function' || typeof ctx.integration?.connection?.resolve !== 'function') throw unavailable();
  const controller = new AbortController();
  const directory = fileURLToPath(base);
  const packageRoot = path.join(directory, 'node_modules/@ex-machina/opencode-anthropic-auth');
  let helper, behavior, supported = false;
  try {
    const manifest = JSON.parse(fs.readFileSync(path.join(packageRoot, 'package.json'), 'utf8'));
    if (manifest.name !== '@ex-machina/opencode-anthropic-auth' || major(manifest.version) !== '2') throw unavailable();
    helper = suppliedHelper ?? await import(new URL('./node_modules/@ex-machina/opencode-anthropic-auth/dist/transform.js', base));
    behavior = helperBehavior(helper);
    supported = major(ctx.app?.version) === '2';
  } catch { supported = false; }
  const registration = await ctx.session.hook('http.request', async (event) => {
    if (controller.signal.aborted || event.model?.providerID !== 'anthropic' || event.request.method !== 'POST') return;
    const url = new URL(event.request.url);
    if (url.origin !== 'https://api.anthropic.com' || url.username || url.password || url.pathname !== '/v1/messages') return;
    const signal = AbortSignal.any([event.request.signal, controller.signal]);
    try {
    const connection = await abortable(() => ctx.integration.connection.active('anthropic'), signal);
    if (!connection) return;
    const credential = await abortable(() => ctx.integration.connection.resolve(connection), signal);
    if (credential?.type !== 'oauth' || credential.methodID !== 'claude-max') return;
    const text = await textOf(event.request, signal);
    let body;
    try { body = JSON.parse(text); } catch { return; }
    if (body?.tool_choice?.type !== 'tool' || typeof body.tool_choice.name !== 'string' || !body.tool_choice.name) return;
    if (!supported || typeof ctx.plugin?.list !== 'function') throw unavailable();
    const listed = await abortable(() => ctx.plugin.list(), signal);
    if (!Array.isArray(listed?.data)) throw unavailable();
    const inventory = listed.data;
    const auth = inventory.filter((entry) => entry.id === AUTH);
    const own = inventory.filter((entry) => entry.id === ID);
    if (auth.length !== 1 || own.length !== 1 || auth[0].state?.status !== 'active' || own[0].state?.status !== 'active' || inventory.indexOf(own[0]) >= inventory.indexOf(auth[0])) throw unavailable();
    const expected = fs.realpathSync(path.join(directory, 'auth/server.js'));
    if (auth[0].source?.type !== 'local' || fs.realpathSync(auth[0].source.path) !== expected) throw unavailable();
    const replacement = correctedBody(text, helper, behavior);
    if (!replacement || signal.aborted) { signal.throwIfAborted(); return; }
    const headers = new Headers(event.request.headers);
    for (const name of ['content-length', 'content-md5', 'digest', 'content-digest', 'repr-digest', 'content-encoding', 'content-range', 'etag']) headers.delete(name);
    event.request = new Request(event.request, { body: replacement, headers, signal: event.request.signal });
    } catch { if (signal.aborted) throw signal.reason; throw unavailable(); }
  });
  return async () => { controller.abort(); await registration?.dispose?.(); };
}
