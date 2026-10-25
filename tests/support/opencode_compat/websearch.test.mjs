import assert from 'node:assert/strict';
import { test, before, after, afterEach } from 'node:test';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const root = new URL('../../../private_dot_config/opencode/', import.meta.url);
const packageRoot = new URL('compat/websearch-cited/', root);
const originalEnv = process.env;
const originalFetch = globalThis.fetch;
let home, plugin, validateOptions, credentialResolver;
const deny = async () => { throw new Error('external network forbidden'); };
before(async () => {
  home = await fs.mkdtemp(path.join(os.tmpdir(), 'websearch-v2-'));
  process.env = { HOME: home, XDG_CONFIG_HOME: home, XDG_DATA_HOME: home, XDG_STATE_HOME: home, WEBSEARCH_TEST_KEY: 'synthetic-key' };
  globalThis.fetch = deny;
  plugin = (await import(new URL('server.js', packageRoot))).default;
  ({ validateOptions } = await import(new URL('options.mjs', packageRoot)));
  ({ credentialResolver } = await import(new URL('credentials.mjs', packageRoot)));
});
after(async () => {
  globalThis.fetch = originalFetch;
  process.env = originalEnv;
  await fs.rm(home, { recursive: true, force: true });
});
afterEach(() => { globalThis.fetch = deny; });
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
const tick = () => new Promise((resolve) => setImmediate(resolve));
const selection = (transport = 'openai', extra = {}) => ({ id: transport, transport, model: 'fixture-model', sources: [{ type: 'env', name: 'WEBSEARCH_TEST_KEY' }], ...extra });
const options = (...selections) => ({ enabled: true, version: 1, selections: selections.length ? selections : [selection()] });
const hostSource = (kind = 'key', extra = {}) => ({ type: 'integration', integrationID: 'openai', kind, ...extra });
const oauthSource = (methodID = 'chatgpt-browser') => hostSource('oauth', { methodID, acknowledgeRefresh: true });
const connection = { type: 'credential', id: 'synthetic-connection', label: 'Fixture', method: 'key' };
const oauth = (extra = {}) => ({ type: 'oauth', methodID: 'chatgpt-browser', access: 'synthetic-access', refresh: 'synthetic-refresh', expires: Date.now() + 3600_000, metadata: { accountID: 'synthetic-account' }, ...extra });
const output = { output: [{ type: 'message', content: [{ type: 'output_text', text: 'Digest [1]\n\nSources:\n[1] https://example.test' }] }] };
const json = (value = output) => new Response(JSON.stringify(value));
const text = (result) => { assert.equal(result.content[0].type, 'text'); return result.content[0].text; };
async function harness(t, configured = options(), overrides = {}) {
  const calls = [], registrations = [];
  let transform, tool, disposed = 0;
  const ctx = {
    app: { version: '2.0.28' }, options: configured,
    tool: { transform: async (callback) => { transform = callback; callback({ add: (info) => { tool = info; registrations.push(info); } }); return { dispose: async () => { disposed++; } }; } },
    integration: { connection: { active: async () => { throw new Error('unexpected active'); }, resolve: async () => { throw new Error('unexpected resolve'); } } },
    ...overrides,
  };
  const cleanup = await plugin.setup(ctx);
  const previous = globalThis.fetch;
  globalThis.fetch = async (url, init) => { calls.push({ url, ...init, body: JSON.parse(init.body) }); return json(); };
  t.after(async () => { await cleanup?.(); globalThis.fetch = previous; });
  return { ctx, calls, registrations, cleanup, replay: () => transform({ add: (info) => registrations.push(info) }), get disposed() { return disposed; }, get tool() { return tool; }, execute: (input = { query: 'fixture query' }, signal = new AbortController().signal) => tool.execute(input, { signal }) };
}

test('dependency-free packaging, import isolation and v1 no-op', async () => {
  const manifest = JSON.parse(await fs.readFile(new URL('package.json', packageRoot), 'utf8'));
  assert.equal(manifest.main, 'server.js');
  assert.equal(manifest.type, 'module');
  assert.equal(manifest.dependencies, undefined);
  assert.equal(plugin.id, 'dotfiles-websearch-cited-compat');
  assert.deepEqual(await plugin.server(), {});
  for (const file of ['server.js', 'options.mjs', 'credentials.mjs', 'transport.mjs']) {
    const source = await fs.readFile(new URL(file, packageRoot), 'utf8');
    for (const match of source.matchAll(/from ['"]([^'"]+)['"]/g)) {
      assert.match(match[1], /^\.\//);
      await fs.access(new URL(match[1], packageRoot));
    }
    assert.doesNotMatch(source, /auth\.json|readFile|refresh_token|credential\.activate|credential\.list/);
  }
  const forbidden = new Proxy({}, { get() { throw new Error('startup side effect'); } });
  for (const ctx of [{ options: {}, integration: forbidden }, { options: { enabled: false }, integration: forbidden }, { options: options(), app: { version: '1.18.33' }, integration: forbidden }, { options: options(), app: { version: 'garbage' }, integration: forbidden }]) assert.equal(await plugin.setup(ctx), undefined);
  assert.equal(await plugin.setup({ options: options(), app: { version: '2.1.4' }, tool: {} }), undefined);
  assert.equal(await plugin.setup({ options: options(), app: { version: '2.1.4' }, tool: { transform() { throw Error('registered'); } }, integration: { connection: { active() {} } } }), undefined);
});

test('strict reference-only options reject invalid entries without silently dropping them', () => {
  assert.deepEqual(validateOptions(options()).selections[0].settings, {});
  const bad = [null, {}, { ...options(), version: 2 }, { ...options(), unknown: true }, { ...options(), selections: [] }, options(selection(), selection()), options(selection('other')), options(selection('openai', { id: '../auth.json' })), options(selection('openai', { model: '' })), options(selection('openai', { model: 'https://external.test' })), options(selection('openai', { apiKey: 'literal-secret' })), options(selection('openai', { headers: { Authorization: 'Bearer secret' } })), options(selection('openai', { settings: { include: ['secret'] } })), options(selection('openai', { settings: { reasoningEffort: 'secret' } })), options(selection('google', { settings: { reasoningEffort: 'high' } })), options(selection('openai', { sources: [] })), options(selection('openai', { sources: [{ type: 'env', name: 'bad-name' }] })), options(selection('openai', { sources: [{ type: 'env', name: 'KEY', value: 'literal' }] })), options(selection('openai', { sources: [{ type: 'file', path: '/auth.json' }] })), options(selection('openai', { sources: [{ type: 'external', methodID: 'other' }] })), options(selection('openai', { sources: [hostSource('key', { integrationID: 'unknown' })] })), options(selection('openai', { sources: [hostSource('key', { methodID: 'key' })] })), options(selection('openai', { sources: [hostSource('oauth', { methodID: 'chatgpt-browser' })] })), options(selection('openai', { sources: [oauthSource('chatgpt-token-sharing')] })), options(selection('google', { sources: [{ ...oauthSource(), integrationID: 'google' }] })), options(selection('anthropic', { sources: [{ ...oauthSource(), integrationID: 'anthropic' }] })), options(selection('openai', { sources: [hostSource(), hostSource()] })), options(selection('anthropic', { id: 'anthropic-api', sources: [{ type: 'env', name: 'OTHER_KEY' }] })), options(selection('anthropic', { id: 'anthropic-api', sources: [{ type: 'integration', integrationID: 'anthropic', kind: 'key' }] }))];
  for (const entry of bad) assert.throws(() => validateOptions(entry), /^Error: websearch_cited invalid options\.$/);
  assert.throws(() => validateOptions({ ...options(), selections: Array(1) }), /invalid options/);
  assert.throws(() => validateOptions(options(selection('openai', { sources: Array(1) }))), /invalid options/);
  const example = JSON.parse(JSON.stringify(options(selection('anthropic', { id: 'anthropic-api', sources: [{ type: 'env', name: 'ANTHROPIC_API_KEY' }] }))));
  assert.equal(validateOptions(example).selections[0].id, 'anthropic-api');
});

test('native synchronous replayable Tool.Info, query checks, immutable options and disposal', async (t) => {
  const configured = options();
  const fixture = await harness(t, configured);
  assert.equal(fixture.calls.length, 0);
  assert.equal(fixture.tool.name, 'websearch_cited');
  assert.equal(fixture.tool.input.additionalProperties, false);
  fixture.replay();
  assert.equal(fixture.registrations.length, 2);
  configured.selections[0].model = 'mutated';
  configured.selections[0].sources[0].name = 'OTHER';
  for (const input of [undefined, null, [], {}, { query: 1 }, { query: ' ' }, { query: 'x', extra: true }]) {
    await assert.rejects(fixture.tool.execute(input, { signal: new AbortController().signal }), /requires only a nonempty query/);
  }
  assert.equal(fixture.calls.length, 0);
  assert.match(text(await fixture.execute({ query: '  fixture query  ' })), /Sources:/);
  assert.equal(fixture.calls[0].body.model, 'fixture-model');
  assert.match(fixture.calls[0].body.input[0].content[0].text, /"fixture query"/);
  await fixture.cleanup();
  assert.equal(fixture.disposed, 1);
  await fixture.cleanup();
  assert.equal(fixture.disposed, 1);
  fixture.replay();
  assert.equal(fixture.registrations.length, 2);
  await assert.rejects(fixture.execute(), /cancelled/);
});

test('OpenAI API request, settings, JSON and both terminal SSE events', async (t) => {
  const fixture = await harness(t, options(selection('openai', { settings: { reasoningEffort: 'medium', reasoningSummary: 'auto', textVerbosity: 'low' } })));
  for (const kind of ['json', 'response.done', 'response.completed']) {
    globalThis.fetch = async (url, init) => {
      assert.equal(url, 'https://api.openai.com/v1/responses');
      assert.equal(init.headers.Authorization, 'Bearer synthetic-key');
      assert.equal(init.redirect, 'error');
      const body = JSON.parse(init.body);
      assert.equal(body.store, false);
      assert.equal(body.stream, true);
      assert.deepEqual(body.tools, [{ type: 'web_search' }]);
      assert.deepEqual(body.include, ['web_search_call.action.sources']);
      assert.deepEqual(body.reasoning, { effort: 'medium', summary: 'auto' });
      assert.deepEqual(body.text, { verbosity: 'low' });
      return kind === 'json' ? json() : new Response(`event: message\ndata: {invalid}\n\ndata: ${JSON.stringify({ type: kind, response: output })}\n\ndata: [DONE]\n`);
    };
    assert.equal(text(await fixture.execute()), output.output[0].content[0].text);
  }
});

test('Anthropic API request and citation URL deduplication', async (t) => {
  const fixture = await harness(t, options(selection('anthropic')));
  globalThis.fetch = async (url, init) => {
    assert.equal(url, 'https://api.anthropic.com/v1/messages');
    assert.equal(init.headers['x-api-key'], 'synthetic-key');
    assert.equal(init.headers['anthropic-version'], '2023-06-01');
    assert.equal(init.headers.Authorization, undefined);
    const body = JSON.parse(init.body);
    assert.equal(body.max_tokens, 4096);
    assert.deepEqual(body.messages, [{ role: 'user', content: 'fixture query' }]);
    assert.deepEqual(body.tools, [{ type: 'web_search_20260209', name: 'web_search' }]);
    return json({ content: [{ type: 'text', text: 'One', citations: [{ url: 'https://example.test', title: 'Example' }] }, { type: 'text', text: 'Two', citations: [{ url: 'https://example.test' }, { url: 'https://other.test' }] }] });
  };
  assert.equal(text(await fixture.execute()), 'One[1]Two[1][2]\n\nSources:\n[1] Example (https://example.test)\n[2] Untitled (https://other.test)');
});

test('Google API request, thought exclusion and UTF-8 grounded citations', async (t) => {
  const fixture = await harness(t, options(selection('google', { model: 'fixture/model' })));
  globalThis.fetch = async (url, init) => {
    assert.equal(url, 'https://generativelanguage.googleapis.com/v1beta/models/fixture%2Fmodel:generateContent');
    assert.equal(init.headers['x-goog-api-key'], 'synthetic-key');
    assert.deepEqual(JSON.parse(init.body), { contents: [{ role: 'user', parts: [{ text: 'fixture query' }] }], tools: [{ googleSearch: {} }] });
    return json({ candidates: [{ content: { parts: [{ thought: true, text: 'hidden' }, { text: 'Café' }, { text: ' news' }] }, groundingMetadata: { groundingChunks: [{ web: { title: 'Example', uri: 'https://example.test' } }, { web: { title: 'Other', uri: 'https://other.test' } }], groundingSupports: [{ segment: { endIndex: 5 }, groundingChunkIndices: [1, 0, 1] }] } }] });
  };
  assert.equal(text(await fixture.execute()), 'Café[1][2] news\n\nSources:\n[1] Example (https://example.test)\n[2] Other (https://other.test)');
});

test('OpenRouter API request and both text response shapes', async (t) => {
  const fixture = await harness(t, options(selection('openrouter', { model: 'fixture/model' })));
  for (const payload of [{ output_text: 'Digest [1]\n\nSources:\nhttps://example.test' }, output]) {
    globalThis.fetch = async (url, init) => {
      assert.equal(url, 'https://openrouter.ai/api/v1/responses');
      assert.equal(init.headers.Authorization, 'Bearer synthetic-key');
      const body = JSON.parse(init.body);
      assert.equal(body.model, 'fixture/model');
      assert.equal(body.plugins[0].id, 'web');
      assert.equal(body.plugins[0].search_prompt, body.input);
      assert.equal(body.stream, false);
      return json(payload);
    };
    assert.match(text(await fixture.execute()), /Sources:/);
  }
});

test('ordered provider fallback, safe fixed aggregate errors and empty outputs', async (t) => {
  const fixture = await harness(t, options(selection(), selection('anthropic'), selection('google'), selection('openrouter')));
  const seen = [];
  globalThis.fetch = async (url) => {
    seen.push(url);
    if (seen.length === 1) throw Error('synthetic-secret private error');
    if (seen.length === 2) return new Response('synthetic-secret', { status: 401 });
    if (seen.length === 3) return new Response('malformed synthetic-secret');
    return json({ output_text: 'fallback [1]\nSources:\nhttps://example.test' });
  };
  assert.match(text(await fixture.execute()), /fallback/);
  assert.deepEqual(seen.map((url) => new URL(url).hostname), ['api.openai.com', 'api.anthropic.com', 'generativelanguage.googleapis.com', 'openrouter.ai']);
  globalThis.fetch = async () => { throw Error('Bearer synthetic-secret /private/auth.json'); };
  await assert.rejects(fixture.execute(), { message: 'websearch_cited failed for all configured selections.' });
  for (const provider of ['openai', 'anthropic', 'google', 'openrouter']) {
    const single = await harness(t, options(selection(provider)));
    globalThis.fetch = async () => json({});
    assert.match(text(await single.execute()), /no results|No search results/);
  }
});

test('ordered credential sources use only explicit env names and selected active host refs', async (t) => {
  const returned = { ...connection };
  let active = 0, resolved = 0;
  const domain = { connection: { active: async (id) => { assert.equal(id, 'openai'); active++; return returned; }, resolve: async (ref) => { assert.equal(ref, returned); resolved++; return { type: 'key', key: 'synthetic-host-key' }; } } };
  const fixture = await harness(t, options(selection('openai', { sources: [{ type: 'env', name: 'ABSENT_KEY' }, hostSource(), { type: 'env', name: 'WEBSEARCH_TEST_KEY' }] })), { integration: domain });
  assert.equal(active, 0); assert.equal(resolved, 0);
  await fixture.execute();
  assert.equal(active, 1); assert.equal(resolved, 1);
  assert.equal(fixture.calls[0].headers.Authorization, 'Bearer synthetic-host-key');
  const envFirst = await harness(t, options(selection('openai', { sources: [{ type: 'env', name: 'WEBSEARCH_TEST_KEY' }, hostSource()] })), { integration: domain });
  await envFirst.execute();
  assert.equal(active, 1); assert.equal(resolved, 1);
  const hostFail = await harness(t, options(selection('openai', { sources: [hostSource(), { type: 'env', name: 'WEBSEARCH_TEST_KEY' }] })), { integration: { connection: { active: async () => connection, resolve: async () => { throw Error('private host error synthetic-secret'); } } } });
  await hostFail.execute();
  assert.equal(hostFail.calls[0].headers.Authorization, 'Bearer synthetic-key');
});

test('anthropic-api requires explicit ANTHROPIC_API_KEY and never probes canonical OAuth', async (t) => {
  const fixture = await harness(t, options(selection('anthropic', { id: 'anthropic-api', sources: [{ type: 'env', name: 'ANTHROPIC_API_KEY' }] })));
  await assert.rejects(fixture.execute(), /failed for all/);
  assert.equal(fixture.calls.length, 0);
  process.env.ANTHROPIC_API_KEY = 'synthetic-anthropic-key';
  try { await fixture.execute(); assert.equal(fixture.calls[0].headers['x-api-key'], 'synthetic-anthropic-key'); }
  finally { delete process.env.ANTHROPIC_API_KEY; }
});

test('OpenAI browser/headless OAuth uses host renewal only and normalizes account metadata', async (t) => {
  for (const methodID of ['chatgpt-browser', 'chatgpt-headless']) {
    for (const accountKey of ['accountID', 'accountId']) {
      let renewals = 0;
      const fixture = await harness(t, options(selection('openai', { sources: [oauthSource(methodID)] })), { integration: { connection: {
        active: async () => ({ ...connection, method: 'oauth' }),
        resolve: async (...args) => { assert.equal(args.length, 1); renewals++; return oauth({ methodID, metadata: { [accountKey]: 'synthetic-account' } }); },
      } } });
      await fixture.execute();
      assert.equal(renewals, 1);
      assert.equal(fixture.calls.length, 1);
      assert.equal(fixture.calls[0].url, 'https://chatgpt.com/backend-api/codex/responses');
      assert.equal(fixture.calls[0].headers['chatgpt-account-id'], 'synthetic-account');
      assert.equal(fixture.calls[0].headers.originator, 'opencode');
      assert.equal(fixture.calls[0].headers.Authorization, 'Bearer synthetic-access');
    }
  }
});

test('host-owned near-expiry renewal persists in the mock host, including after caller cancellation', async (t) => {
  const gate = deferred();
  let stored = oauth({ expires: Date.now() + 1 }), renewals = 0;
  const fixture = await harness(t, options(selection('openai', { sources: [oauthSource()] }), selection('anthropic')), { app: { version: '2.1.4' }, integration: { connection: {
    active: async () => ({ ...connection, method: 'oauth' }),
    resolve: async () => {
      if (stored.expires <= Date.now() + 60_000) {
        renewals++;
        await gate.promise;
        stored = oauth({ access: 'synthetic-renewed-token' });
      }
      return stored;
    },
  } } });
  const controller = new AbortController();
  const result = fixture.execute({ query: 'cancelled' }, controller.signal);
  await tick(); assert.equal(renewals, 1);
  controller.abort(); await assert.rejects(result, /cancelled/);
  gate.resolve(); await tick();
  assert.equal(stored.access, 'synthetic-renewed-token');
  assert.equal(fixture.calls.length, 0);
  await fixture.execute();
  assert.equal(renewals, 1);
  assert.equal(fixture.calls[0].headers.Authorization, 'Bearer synthetic-renewed-token');
});

test('host credential kind, method, expiry and external mismatches fail before transport', async (t) => {
  const invalid = [undefined, { type: 'key', key: 'synthetic' }, { type: 'external', methodID: 'external' }, oauth({ methodID: 'unknown' }), oauth({ expires: Date.now() - 1 }), oauth({ expires: NaN }), oauth({ access: '' }), oauth({ access: 'bad\nheader' }), oauth({ metadata: { accountID: 'bad\nheader' } })];
  for (const value of invalid) {
    const fixture = await harness(t, options(selection('openai', { sources: [oauthSource()] })), { integration: { connection: { active: async () => ({ ...connection, method: 'oauth' }), resolve: async () => value } } });
    await assert.rejects(fixture.execute(), { message: 'websearch_cited failed for all configured selections.' });
    assert.equal(fixture.calls.length, 0);
  }
  for (const returned of [undefined, { type: 'env', name: '/auth.json' }, { ...connection, method: 'external' }, { ...connection, method: 'oauth' }]) {
    let resolveCalls = 0;
    const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] })), { integration: { connection: { active: async () => returned, resolve: async () => { resolveCalls++; } } } });
    await assert.rejects(fixture.execute(), /failed for all/);
    assert.equal(resolveCalls, 0);
  }
});

test('host-returned active env connection is resolved by exact reference without environment inference', async (t) => {
  const returned = { type: 'env', name: 'HOST_SELECTED_ENV' };
  const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] })), { integration: { connection: {
    active: async (id) => { assert.equal(id, 'openai'); return returned; },
    resolve: async (ref) => { assert.equal(ref, returned); return { type: 'key', key: 'synthetic-host-env-key' }; },
  } } });
  assert.equal(process.env.HOST_SELECTED_ENV, undefined);
  await fixture.execute();
  assert.equal(fixture.calls[0].headers.Authorization, 'Bearer synthetic-host-env-key');
});

test('pre-cancelled invocation and cancellation during active lookup never resolve or fetch', async (t) => {
  const gate = deferred(); let active = 0, resolve = 0;
  const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] }), selection('anthropic')), { integration: { connection: { active: async () => { active++; return gate.promise; }, resolve: async () => { resolve++; } } } });
  const before = new AbortController(); before.abort('synthetic-private-reason');
  await assert.rejects(fixture.execute({ query: 'x' }, before.signal), { message: 'websearch_cited request cancelled.' });
  assert.equal(active, 0);
  const during = new AbortController();
  const result = fixture.execute({ query: 'x' }, during.signal);
  await tick(); during.abort('synthetic-private-reason');
  await assert.rejects(result, /cancelled/);
  gate.resolve(connection); await tick();
  assert.equal(resolve, 0); assert.equal(fixture.calls.length, 0);
});

test('two callers share one pending host refresh; cancellation is caller-isolated', async (t) => {
  const gate = deferred(); let resolves = 0, active = 0;
  const fixture = await harness(t, options(selection('openai', { sources: [oauthSource()] }), selection('anthropic')), { integration: { connection: { active: async () => { active++; return { ...connection, method: 'oauth' }; }, resolve: async () => { resolves++; return gate.promise; } } } });
  const first = new AbortController();
  const one = fixture.execute({ query: 'cancel me' }, first.signal);
  const two = fixture.execute({ query: 'keep me' });
  await tick();
  assert.equal(resolves, 1); assert.equal(active, 2);
  first.abort(); await assert.rejects(one, /cancelled/);
  assert.equal(fixture.calls.length, 0);
  gate.resolve(oauth());
  assert.match(text(await two), /Digest/);
  assert.equal(resolves, 1); assert.equal(fixture.calls.length, 1);
  assert.match(fixture.calls[0].body.input[0].content[0].text, /keep me/);
  await tick(); assert.equal(fixture.calls.length, 1);
  await fixture.execute(); assert.equal(resolves, 2);
});

test('all cancelled waiters cannot restart an unsettled refresh and late results are discarded', async (t) => {
  const gate = deferred(); let resolves = 0;
  const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] }), selection('anthropic')), { integration: { connection: { active: async () => connection, resolve: async () => { resolves++; return gate.promise; } } } });
  const a = new AbortController(), b = new AbortController();
  const one = fixture.execute({ query: 'one' }, a.signal);
  await tick(); a.abort(); await assert.rejects(one, /cancelled/);
  const two = fixture.execute({ query: 'two' }, b.signal);
  await tick(); assert.equal(resolves, 1);
  b.abort(); await assert.rejects(two, /cancelled/);
  gate.resolve({ type: 'key', key: 'synthetic-late-key' }); await tick();
  assert.equal(fixture.calls.length, 0);
});

test('disposal during host resolution safely absorbs late rejection without restarting or fallback', async (t) => {
  const gate = deferred(), lookups = [], logs = [], unhandled = [];
  let resolves = 0, settlements = 0;
  const fixture = await harness(t, options(
    selection('openai', { sources: [oauthSource()] }),
    selection('anthropic', { sources: [{ type: 'integration', integrationID: 'anthropic', kind: 'key' }] }),
  ), { integration: { connection: {
    active: async (id) => { lookups.push(id); return { ...connection, method: 'oauth' }; },
    resolve: async () => { resolves++; return gate.promise; },
  } } });
  for (const method of ['log', 'warn', 'error']) t.mock.method(console, method, (...args) => { logs.push(args); });
  const onUnhandled = (reason) => { unhandled.push(reason); };
  process.on('unhandledRejection', onUnhandled);
  try {
    const outcome = fixture.execute().then(
      (value) => { settlements++; return { value }; },
      (error) => { settlements++; return { error }; },
    );
    await tick();
    assert.equal(resolves, 1);
    assert.equal(settlements, 0);
    await fixture.cleanup();
    const settled = await outcome;
    assert.equal(settled.value, undefined);
    assert.equal(settled.error.message, 'websearch_cited request cancelled.');
    assert.equal(settled.error.cause, undefined);
    gate.reject(new Error('Bearer synthetic-sensitive-host-error /private/fixture/auth.json'));
    await tick();
    await tick();
    assert.equal(settlements, 1);
    assert.equal(settled.error.message, 'websearch_cited request cancelled.');
    await assert.rejects(fixture.execute(), { message: 'websearch_cited request cancelled.' });
    assert.deepEqual(lookups, ['openai']);
    assert.equal(resolves, 1);
    assert.equal(fixture.calls.length, 0);
    assert.equal(fixture.disposed, 1);
    assert.deepEqual(logs, []);
    assert.deepEqual(unhandled, []);
  } finally { process.off('unhandledRejection', onUnhandled); }
});

test('resolution capacity is bounded without evicting unsettled work', async () => {
  const gate = deferred(); let count = 0, resolved = 0;
  const resolve = credentialResolver({ integration: { connection: { active: async () => ({ ...connection, id: `connection-${count++}` }), resolve: async () => { resolved++; return gate.promise; } } } });
  const controller = new AbortController();
  const selected = selection('openai', { sources: [hostSource()] });
  const calls = Array.from({ length: 32 }, () => resolve(selected, controller.signal));
  await tick();
  await assert.rejects(resolve(selected, controller.signal), /credential unavailable/);
  assert.equal(resolved, 32);
  controller.abort();
  await Promise.all(calls.map((call) => assert.rejects(call, /cancelled/)));
  gate.resolve({ type: 'key', key: 'synthetic-key' }); await tick();
});

test('invocation capacity and total waiting deadline are bounded', async (t) => {
  const gate = deferred(); let resolves = 0;
  const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] })), { integration: { connection: {
    active: async () => connection,
    resolve: async () => { resolves++; return gate.promise; },
  } } });
  const timeout = AbortSignal.timeout;
  const deadline = new AbortController();
  let deadlines = 0;
  AbortSignal.timeout = (milliseconds) => { assert.equal(milliseconds, 30_000); deadlines++; return deadline.signal; };
  try {
    const calls = Array.from({ length: 128 }, () => fixture.execute());
    await tick();
    await assert.rejects(fixture.execute(), { message: 'websearch_cited unavailable.' });
    assert.equal(resolves, 1); assert.equal(deadlines, 128);
    deadline.abort();
    await Promise.all(calls.map((call) => assert.rejects(call, /cancelled/)));
    gate.resolve({ type: 'key', key: 'synthetic-key' }); await tick();
    assert.equal(fixture.calls.length, 0);
  } finally { AbortSignal.timeout = timeout; }
});

test('post-resolve cancellation stops transport and provider fallback', async (t) => {
  const controller = new AbortController();
  const fixture = await harness(t, options(selection('openai', { sources: [hostSource()] }), selection('anthropic')), { integration: { connection: { active: async () => connection, resolve: async () => { controller.abort(); return { type: 'key', key: 'synthetic-key' }; } } } });
  await assert.rejects(fixture.execute({ query: 'x' }, controller.signal), /cancelled/);
  assert.equal(fixture.calls.length, 0);
});

test('network cancellation stops awaiting, disposes late response and never falls back', async (t) => {
  const fixture = await harness(t, options(selection(), selection('anthropic')));
  const gate = deferred(), controller = new AbortController(); let requests = 0, cancelled = 0;
  globalThis.fetch = async (_, init) => { requests++; assert.equal(init.signal.aborted, false); return gate.promise; };
  const result = fixture.execute({ query: 'x' }, controller.signal);
  await tick(); controller.abort('private-reason'); await assert.rejects(result, /cancelled/);
  gate.resolve(new Response(new ReadableStream({ cancel() { cancelled++; } })));
  await tick(); assert.equal(requests, 1); assert.equal(cancelled, 1);
});

test('stream cancellation and disposal stop readers and all fallback', async (t) => {
  for (const dispose of [false, true]) {
    const fixture = await harness(t, options(selection(), selection('anthropic')));
    let requests = 0, cancellations = 0;
    globalThis.fetch = async () => {
      requests++;
      return new Response(new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode('data: {"type":"response.started"}\n')); }, cancel() { cancellations++; } }));
    };
    const controller = new AbortController();
    const result = fixture.execute({ query: 'x' }, controller.signal);
    await tick();
    if (dispose) await fixture.cleanup(); else controller.abort();
    await assert.rejects(result, /cancelled/);
    assert.equal(requests, 1); assert.equal(cancellations, 1);
  }
});

test('legacy request and formatting fixture parity through a temporary dependency stub', async (t) => {
  const temp = path.join(home, 'legacy');
  await fs.mkdir(path.join(temp, 'node_modules', '@opencode-ai', 'plugin'), { recursive: true });
  await fs.writeFile(path.join(temp, 'package.json'), '{"type":"module"}');
  await fs.writeFile(path.join(temp, 'node_modules', '@opencode-ai', 'plugin', 'package.json'), '{"type":"module","exports":"./index.js"}');
  await fs.writeFile(path.join(temp, 'node_modules', '@opencode-ai', 'plugin', 'index.js'), 'export const tool = Object.assign(x => x, {schema: {string: () => ({describe() { return this; }})}});');
  await fs.copyFile(new URL('plugins/opencode-websearch-cited-compat.js', root), path.join(temp, 'legacy.js'));
  const legacy = (await import(pathToFileURL(path.join(temp, 'legacy.js')))).default;
  const fixtures = {
    openai: output,
    anthropic: { content: [{ type: 'text', text: 'Found', citations: [{ url: 'https://example.test', title: 'Example' }] }] },
    google: { candidates: [{ content: { parts: [{ text: 'Café news' }] }, groundingMetadata: { groundingChunks: [{ web: { uri: 'https://example.test', title: 'Example' } }], groundingSupports: [{ segment: { endIndex: 5 }, groundingChunkIndices: [0] }] } }] },
    openrouter: { output_text: 'Found [1]\nSources:\nhttps://example.test' },
  };
  process.env.OPENCODE_AUTH_CONTENT = '{}';
  t.after(() => { delete process.env.OPENCODE_AUTH_CONTENT; });
  for (const [provider, payload] of Object.entries(fixtures)) {
    const hooks = await legacy();
    await hooks.config({ provider: { [provider]: { options: { apiKey: '{env:WEBSEARCH_TEST_KEY}', websearch_cited: { model: 'fixture-model' } } } } });
    let oldRequest, newRequest;
    globalThis.fetch = async (url, init) => { oldRequest = { url, headers: [...new Headers(init.headers)], body: JSON.parse(init.body) }; return json(payload); };
    const oldText = await hooks.tool.websearch_cited.execute({ query: 'fixture query' });
    const fixture = await harness(t, options(selection(provider)));
    globalThis.fetch = async (url, init) => { newRequest = { url, headers: [...new Headers(init.headers)], body: JSON.parse(init.body) }; return json(payload); };
    assert.equal(text(await fixture.execute()), oldText);
    assert.deepEqual(newRequest, oldRequest);
  }
});
