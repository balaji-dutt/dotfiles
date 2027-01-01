import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import tls from 'node:tls';
import { syncBuiltinESMExports } from 'node:module';
import { spawnSync } from 'node:child_process';
import plugin, { setupWithDependencies } from '../../../private_dot_config/opencode/compat/permission-capture/server.js';
import { LIMITS, record, text } from '../../../private_dot_config/opencode/compat/permission-capture/records.mjs';

const deny = () => { throw new Error('offline-only'); };
globalThis.fetch = deny;
http.get = http.request = https.get = https.request = net.connect = net.createConnection = tls.connect = deny;
syncBuiltinESMExports();
const temporary = await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()), 'permission-capture-v2-'));
const prior = { HOME: process.env.HOME, XDG_STATE_HOME: process.env.XDG_STATE_HOME,
  XDG_CONFIG_HOME: process.env.XDG_CONFIG_HOME };
process.env.HOME = temporary;
process.env.XDG_STATE_HOME = path.join(temporary, 'state');
process.env.XDG_CONFIG_HOME = path.join(temporary, 'config');
test.after(async () => {
  for (const [key, value] of Object.entries(prior)) {
    if (value === undefined) delete process.env[key]; else process.env[key] = value;
  }
  await fs.rm(temporary, { recursive: true, force: true });
});

const tick = () => new Promise(resolve => setImmediate(resolve));
const gate = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
async function until(predicate) {
  const deadline = performance.now() + 5000;
  while (!await predicate()) {
    const remaining = deadline - performance.now();
    assert.ok(remaining > 0, 'synthetic operation did not settle within 5 seconds');
    await new Promise(resolve => setTimeout(resolve, Math.min(5, remaining)));
  }
}
async function logs(directory) {
  const result = [];
  for (const entry of await fs.readdir(directory, { withFileTypes: true }).catch(() => [])) {
    const filename = path.join(directory, entry.name);
    if (entry.isDirectory()) result.push(...await logs(filename));
    else if (entry.name.endsWith('.jsonl')) result.push(filename);
  }
  return result;
}
const asked = (sessionID = 's', id = 'request', extra = {}) => ({ type: 'permission.asked', id: 'outer-unrelated',
  data: { sessionID, id, action: 'shell', resources: ['git status'], ...extra } });
function context() {
  const tools = new Map();
  const queue = [];
  let wake;
  let ended = false;
  let failure;
  let signal;
  let nextCalls = 0;
  let disposed = 0;
  const ctx = { app: { version: '2.1.4' }, options: { enabled: true },
    tool: { transform: async callback => {
      callback({ add(info) { assert.equal(info.input.additionalProperties, false); tools.set(info.name, info); } });
      return { dispose() { disposed++; tools.clear(); } };
    } },
    event: { subscribe(options) {
      signal = options.signal;
      signal.addEventListener('abort', () => { ended = true; wake?.(); }, { once: true });
      return { [Symbol.asyncIterator]() { return this; },
        async next() {
          nextCalls++;
          while (!queue.length && !ended) await new Promise(resolve => { wake = resolve; });
          if (failure) throw failure;
          return ended ? { done: true } : { value: queue.shift(), done: false };
        },
        async return() { ended = true; wake?.(); return { done: true }; },
      };
    } },
  };
  return { ctx, tools, push(event) { queue.push(event); wake?.(); },
    end(error) { failure = error; ended = true; wake?.(); },
    get nextCalls() { return nextCalls; }, get signal() { return signal; }, get disposed() { return disposed; } };
}
async function fixture(t, deps = {}, native = false) {
  const home = await fs.mkdtemp(path.join(temporary, 'home-'));
  const f = context();
  const warnings = [];
  const dispose = native ? await plugin.setup(f.ctx) : await setupWithDependencies(f.ctx,
    { env: { HOME: home, XDG_STATE_HOME: path.join(home, 'state') }, warn: () => warnings.push('incomplete-cleanup'), ...deps });
  const saved = new Map(f.tools);
  const call = async (name, input = {}, sessionID = 's', signal = new AbortController().signal) => {
    const result = await saved.get(`permission_capture_${name}`).execute(input,
      { sessionID, signal, messageID: 'tool-message', id: 'tool-call', agent: 'build', progress: async () => {} });
    assert.deepEqual(JSON.parse(result.content[0].text), result.output);
    assert.ok(Buffer.byteLength(JSON.stringify(result)) <= LIMITS.response);
    return result.output;
  };
  t.after(async () => { await dispose?.(); });
  return { ...f, home, call, dispose, warnings, push: f.push, end: f.end,
    get listeningCalls() { return f.nextCalls; }, get aborted() { return f.signal?.aborted; }, get unhooked() { return f.disposed; },
    files: () => logs(native ? path.join(temporary, 'state') : home) };
}
function faultFS(intercept) {
  return { ...fs, async open(...args) {
    const fd = await fs.open(...args);
    return new Proxy(fd, { get(target, key) {
      const value = target[key];
      if (typeof value !== 'function') return value;
      return (...values) => intercept(key, values, target, args[0], () => value.apply(target, values));
    } });
  } };
}

async function isolatedContract(body) {
  const root = await fs.mkdtemp(path.join(temporary, 'subprocess-'));
  const home = path.join(root, 'home');
  const cwd = path.join(root, 'cwd');
  await fs.mkdir(home, { mode: 0o700 }); await fs.mkdir(cwd, { mode: 0o700 });
  const server = new URL('../../../private_dot_config/opencode/compat/permission-capture/server.js', import.meta.url).href;
  const records = new URL('../../../private_dot_config/opencode/compat/permission-capture/records.mjs', import.meta.url).href;
  const code = `
    import assert from 'node:assert/strict';
    import fs from 'node:fs/promises';
    import path from 'node:path';
    import http from 'node:http';
    import https from 'node:https';
    import net from 'node:net';
    import tls from 'node:tls';
    import { syncBuiltinESMExports } from 'node:module';
    import plugin from ${JSON.stringify(server)};
    import { LIMITS, text } from ${JSON.stringify(records)};
    const deny = () => { throw new Error('offline-only'); };
    globalThis.fetch = deny;
    http.get = http.request = https.get = https.request = net.connect = net.createConnection = tls.connect = deny;
    syncBuiltinESMExports();
    const asked = ${asked.toString()};
    const logs = ${logs.toString()};
    async function until(predicate) {
      for (let n = 0; n < 500; n++) {
        if (await predicate()) return;
        await new Promise(resolve => setTimeout(resolve, 5));
      }
      assert.fail('synthetic subprocess operation did not settle');
    }
    async function setup() {
      const f = (${context.toString()})();
      const dispose = await plugin.setup(f.ctx);
      const call = async (name, input = {}) => {
        const result = await f.tools.get('permission_capture_' + name).execute(input,
          { sessionID: 's', signal: new AbortController().signal, messageID: 'message', id: 'call', agent: 'build' });
        assert.deepEqual(JSON.parse(result.content[0].text), result.output);
        assert.ok(Buffer.byteLength(JSON.stringify(result)) <= LIMITS.response);
        return result;
      };
      return { ...f, call, dispose };
    }
    ${body}
  `;
  const child = spawnSync(process.execPath, ['--max-old-space-size=128', '--input-type=module', '-e', code], {
    cwd, env: { HOME: home, XDG_STATE_HOME: path.join(home, 'state'), XDG_CONFIG_HOME: path.join(home, 'config') },
    timeout: 10000, maxBuffer: 65536, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
  });
  assert.equal(child.error?.code, undefined, 'isolated contract exceeded its subprocess budget');
  assert.equal(child.status, 0, child.stderr);
  return { root, home, cwd };
}

test('native setup -> async Asked -> nonempty redacted disk -> public read/status', async t => {
  const f = await fixture(t, {}, true);
  assert.equal(plugin.id, 'dotfiles-permission-capture-compat');
  assert.deepEqual(await plugin.server(), {});
  assert.equal(f.tools.size, 5);
  assert.ok(f.listeningCalls > 0);
  f.push(asked('s', 'before'));
  await tick();
  const start = await f.call('start', { confirm: 'start' });
  assert.equal(start.recording, true);
  const command = `TOKEN="quoted synthetic value" curl 'https://user:urlsecret@example.invalid/?api_key=querysecret&ok=1' --password 'cli synthetic' -H 'Authorization: Bearer bearer.synthetic.token' '{"secret":"json synthetic"}'`;
  f.push(asked('s', 'native-request', { message: command, resources: [command], save: ['shell:*'],
    source: { type: 'tool', messageID: 'native-message', id: 'native-tool' },
    metadata: { command, description: command, workdir: '/synthetic', arbitrary: { password: 'never-copy' } } }));
  await until(async () => (await f.call('status')).counts.observed === 1);
  const read = await f.call('read');
  assert.equal(read.ok, true);
  assert.equal(read.records.length, 1);
  assert.equal(read.counts.written, 1);
  assert.equal(read.counts.observed, 1);
  const raw = await fs.readFile((await f.files())[0], 'utf8');
  assert.ok(raw.length > 0);
  const row = JSON.parse(raw);
  assert.equal(row.schemaVersion, 2);
  assert.equal(row.requestID, 'native-request');
  assert.deepEqual(row.source, { type: 'tool', messageID: 'native-message', id: 'native-tool' });
  for (const secret of ['quoted synthetic value', 'urlsecret', 'querysecret', 'cli synthetic', 'bearer.synthetic.token', 'json synthetic', 'never-copy']) {
    assert.ok(!raw.includes(secret), secret);
    assert.ok(!JSON.stringify(read).includes(secret), secret);
  }
  assert.match(raw, /REDACTED/);
  assert.equal(row.metadata.arbitrary, undefined);
  assert.match(read.evidence, /not UI dispatch proof/);
});

test('whole-quoted assignment values never reach raw disk or public read, including read revalidation', async t => {
  const f = await fixture(t);
  const command = `env "TOKEN=prefix doubleSynthetic tailDoubleSynthetic" 'PASSWORD=prefix singleSynthetic tailSingleSynthetic' TOKEN="valueQuotedSynthetic tailValueSynthetic" command`;
  const secrets = ['prefix', 'doubleSynthetic', 'tailDoubleSynthetic', 'singleSynthetic', 'tailSingleSynthetic',
    'valueQuotedSynthetic', 'tailValueSynthetic'];
  await f.call('start', { confirm: 'start' });
  f.push(asked('s', 'whole-quoted', { resources: [command], metadata: { command } }));
  await until(async () => (await f.call('status')).counts.observed === 1);
  const result = await f.call('read');
  assert.equal(result.records.length, 1); assert.equal(result.counts.written, 1);
  const filename = (await f.files())[0];
  const raw = await fs.readFile(filename, 'utf8');
  const row = JSON.parse(raw);
  assert.match(row.resources[0], /REDACTED/); assert.match(row.metadata.command, /REDACTED/);
  for (const value of secrets) {
    assert.ok(!raw.includes(value), value);
    assert.ok(!JSON.stringify(result).includes(value), value);
  }
  await f.call('stop', { confirm: 'stop' });
  await fs.appendFile(filename, JSON.stringify({ ...row, requestID: 'whole-quoted-on-disk',
    resources: [command], metadata: { command } }) + '\n');
  const reread = await f.call('read');
  assert.equal(reread.records.length, 2);
  for (const value of secrets) assert.ok(!JSON.stringify(reread).includes(value), value);
});

test('disabled, v1, wrong major and missing capabilities are inert without filesystem work', async () => {
  for (const change of [f => { f.ctx.options.enabled = false; }, f => { f.ctx.app.version = '1.18.33'; },
    f => { f.ctx.app.version = '3.0.0'; }, f => { delete f.ctx.tool.transform; }, f => { delete f.ctx.event.subscribe; }]) {
    const f = context(); change(f);
    const result = await setupWithDependencies(f.ctx, { fs: new Proxy({}, { get() { assert.fail('inert filesystem access'); } }) });
    assert.equal(result, undefined); assert.equal(f.tools.size, 0); assert.equal(f.nextCalls, 0);
  }
});

test('enabled remains off, ignores synthetic legacy auto-start and never reads old logs', async t => {
  const legacy = path.join(temporary, 'legacy-permission-capture.jsonl');
  await fs.writeFile(legacy, 'synthetic old log');
  const f = await fixture(t, { env: { HOME: path.join(temporary, 'legacy-home'),
    OPENCODE_PERMISSION_CAPTURE: '1', OPENCODE_PERMISSION_CAPTURE_FILE: legacy } });
  f.push(asked()); await tick();
  assert.equal((await f.call('status')).recording, false);
  assert.deepEqual((await f.call('read')).records, []);
  assert.deepEqual(await logs(path.join(temporary, 'legacy-home')), []);
  assert.equal(await fs.readFile(legacy, 'utf8'), 'synthetic old log');
});

test('exact session, independent scopes and request-ID deduplication', async t => {
  const f = await fixture(t);
  await f.call('start', { confirm: 'start', scope: 'bash' });
  await f.call('start', { confirm: 'start', scope: 'all' }, 'other');
  f.push({ type: 'permission.asked', data: { sessionID: 'child', get message() { assert.fail('foreign prompt inspected'); } } });
  f.push({ type: 'permission.asked', data: { sessionID: 'foreign', get resources() { assert.fail('foreign resources inspected'); } } });
  f.push({ type: 'permission.replied', data: { sessionID: 's' } });
  f.push({ type: 'permission.asked', properties: asked().data });
  f.push(asked('s', 'dedup')); f.push({ ...asked('s', 'dedup'), id: 'different-outer' });
  f.push(asked('s', 'read-filtered', { action: 'read' }));
  f.push(asked('s', '', { resources: [] }));
  f.push(asked('other', 'dedup', { action: 'read' }));
  await until(async () => (await f.call('status')).counts.observed === 4);
  const first = await f.call('read');
  assert.equal(first.records.length, 1); assert.equal(first.counts.duplicate, 1);
  assert.equal(first.counts.filtered, 1); assert.equal(first.counts.malformed, 1);
  assert.equal((await f.call('read', {}, 'other')).records[0].action, 'read');
  assert.equal((await f.call('status', {}, 'unselected')).hasFile, false);
  assert.deepEqual((await f.call('read', {}, 'unselected')).records, []);
  await f.call('stop', { confirm: 'stop' }, 'other');
  assert.equal((await f.call('status')).recording, true);
});

test('runtime schemas, exact confirmations and execution-context ownership', async t => {
  const f = await fixture(t);
  for (const [name, input] of [['start', {}], ['start', { confirm: 'START' }], ['start', { confirm: 'start', scope: 'workspace' }],
    ['start', { confirm: 'start', filepath: '/synthetic' }], ['start', { confirm: 'start', sessionID: 'other' }],
    ['stop', { confirm: 'STOP' }], ['clear', { confirm: 'clear' }], ['status', { scope: 'all' }],
    ['read', { limit: 0 }], ['read', { limit: 501 }], ['read', { limit: 1.5 }], ['read', { file: '/synthetic' }]]) {
    assert.equal((await f.call(name, input)).code, 'invalid-arguments');
  }
  for (const input of [null, [], 'start']) assert.equal((await f.call('start', input)).code, 'invalid-arguments');
  assert.equal((await f.call('start', { confirm: 'start' }, '')).code, 'invalid-arguments');
  assert.deepEqual(await f.files(), []);
});

test('repeat start preserves writer and scope, clear resets only stopped generation', async t => {
  const f = await fixture(t);
  await f.call('start', { confirm: 'start' });
  assert.equal((await f.call('start', { confirm: 'start', scope: 'all' })).code, 'scope-conflict');
  assert.equal((await f.call('start', { confirm: 'start', scope: 'bash' })).code, 'already-started');
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).code, 'stop-and-drain-required');
  f.push(asked()); await until(async () => (await f.call('status')).counts.observed === 1);
  assert.equal((await f.call('stop', { confirm: 'stop' })).ok, true);
  await f.call('start', { confirm: 'start' });
  assert.equal((await f.call('status')).counts.written, 1);
  await f.call('stop', { confirm: 'stop' });
  const cleared = await f.call('clear', { confirm: 'clear permission capture' });
  assert.equal(cleared.ok, true); assert.equal(cleared.generation, 1);
  assert.equal(cleared.counts.written, 0); assert.equal(cleared.counts.gaps, 0);
  assert.equal(await fs.readFile((await f.files())[0], 'utf8'), '');
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.observed === 1);
  assert.equal((await f.call('read')).records.length, 1);
  assert.equal((await f.files()).length, 1);
});

test('independent instances and reload never discover or reattach retained files', async t => {
  const env = { HOME: path.join(temporary, 'shared-instance-home') };
  const a = await fixture(t, { env }); const b = await fixture(t, { env });
  await a.call('start', { confirm: 'start' }); await b.call('start', { confirm: 'start' });
  a.push(asked('s', 'a')); b.push(asked('s', 'b'));
  await until(async () => (await a.call('status')).counts.observed && (await b.call('status')).counts.observed);
  assert.equal((await a.call('read')).records[0].requestID, 'a');
  assert.equal((await b.call('read')).records[0].requestID, 'b');
  await a.dispose();
  const reload = await fixture(t, { env });
  assert.deepEqual((await reload.call('read')).records, []);
  await reload.call('start', { confirm: 'start' });
  assert.equal((await reload.call('read')).records.length, 0);
  assert.equal((await logs(env.HOME)).length, 3);
});

test('simultaneous first public starts share a fresh state directory without a cached initialization failure', async t => {
  const home = path.join(temporary, 'parallel-first-start-home');
  const state = path.join(home, 'state');
  await fs.mkdir(home, { mode: 0o700 });
  const bothMissing = gate();
  let missing = 0;
  let conflicts = 0;
  const io = { ...fs,
    async lstat(filename) {
      try { return await fs.lstat(filename); }
      catch (error) {
        if (filename === state && error.code === 'ENOENT') {
          if (++missing === 2) bothMissing.resolve();
          await bothMissing.promise;
        }
        throw error;
      }
    },
    async mkdir(...args) {
      try { return await fs.mkdir(...args); }
      catch (error) { if (error.code === 'EEXIST') conflicts++; throw error; }
    },
  };
  const env = { HOME: home, XDG_STATE_HOME: state };
  const a = await fixture(t, { env, fs: io }); const b = await fixture(t, { env, fs: io });
  const starts = await Promise.all([a.call('start', { confirm: 'start' }), b.call('start', { confirm: 'start' })]);
  assert.equal(missing, 2); assert.ok(conflicts >= 1);
  for (const result of starts) { assert.equal(result.ok, true); assert.equal(result.recording, true); assert.equal(result.error, null); }
  a.push(asked('s', 'parallel-a')); b.push(asked('s', 'parallel-b'));
  await until(async () => (await a.call('status')).counts.observed === 1 && (await b.call('status')).counts.observed === 1);
  assert.equal((await a.call('read')).records[0].requestID, 'parallel-a');
  assert.equal((await b.call('read')).records[0].requestID, 'parallel-b');
  const files = await logs(state);
  assert.equal(files.length, 2); assert.notEqual(path.dirname(files[0]), path.dirname(files[1]));
});

test('sixteen handles are retained without eviction or counter loss', async t => {
  const f = await fixture(t);
  for (let n = 0; n < 16; n++) {
    assert.equal((await f.call('start', { confirm: 'start' }, `s${n}`)).ok, true);
    await f.call('stop', { confirm: 'stop' }, `s${n}`);
  }
  assert.equal((await f.call('start', { confirm: 'start' }, 'overflow')).code, 'handle-limit');
  assert.equal((await f.call('status', {}, 's0')).hasFile, true);
  assert.equal((await f.files()).length, 16);
});

test('cancelled start during exclusive open never activates and retains owned cleanup', async t => {
  const blocked = gate(); const entered = gate();
  const io = faultFS(async (key, args, fd, filename, run) => {
    if (key === 'stat') { entered.resolve(); await blocked.promise; }
    return run();
  });
  const f = await fixture(t, { fs: io });
  const abort = new AbortController();
  const starting = f.call('start', { confirm: 'start' }, 's', abort.signal);
  await entered.promise; abort.abort(); blocked.resolve();
  assert.equal((await starting).recording, false);
  f.push(asked()); await tick();
  assert.equal((await f.call('status')).counts.observed, 0);
  const cancelled = new AbortController(); cancelled.abort();
  assert.equal((await f.call('start', { confirm: 'start' }, 'new', cancelled.signal)).code, 'cancelled');
});

test('failed start is safe and contains no raw filesystem exception', async t => {
  const f = await fixture(t, { fs: { ...fs, mkdir: async () => { throw new Error('TOKEN=exceptionSynthetic'); } } });
  const result = await f.call('start', { confirm: 'start' });
  assert.equal(result.recording, false); assert.equal(result.ok, false);
  assert.equal(result.counts.errors, 1); assert.ok(!JSON.stringify(result).includes('exceptionSynthetic'));
});

test('read takes a serialized snapshot; stop drains and clear forms a generation barrier', async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked()); await entered.promise;
  const reading = f.call('read'); const stopping = f.call('stop', { confirm: 'stop' });
  assert.equal((await f.call('status')).draining, true);
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, false);
  f.push(asked('s', 'after-stop')); await tick(); blocked.resolve();
  assert.equal((await reading).records.length, 1);
  assert.equal((await stopping).code, 'stopped');
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, true);
  await tick(); assert.equal(await fs.readFile((await f.files())[0], 'utf8'), '');
});

test('real two-second drain timeout is honest until late I/O settles', async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked()); await entered.promise;
  const before = Date.now(); const stopped = await f.call('stop', { confirm: 'stop' });
  assert.ok(Date.now() - before >= 1900); assert.equal(stopped.code, 'drain-timeout');
  assert.equal(stopped.draining, true); assert.equal(stopped.recording, false); assert.equal(stopped.incomplete, true);
  assert.equal((await f.call('start', { confirm: 'start' })).ok, false);
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, false);
  blocked.resolve(); await until(async () => !(await f.call('status')).draining);
  assert.equal((await f.call('read')).counts.written, 1);
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, true);
});

test('partial writes complete only after every byte is confirmed', async t => {
  let writes = 0;
  const f = await fixture(t, { fs: faultFS((key, args, fd, filename, run) => {
    if (key !== 'write') return run();
    writes++; return fd.write(args[0], args[1], Math.min(7, args[2]), args[3]);
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.observed === 1);
  const result = await f.call('read'); assert.equal(result.counts.written, 1); assert.equal(result.records.length, 1);
  assert.ok(writes > 1);
});

for (const code of ['EACCES', 'ENOSPC', 'partial']) test(`write failure ${code} stops admission and preserves honest partial data`, async t => {
  let writes = 0;
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key !== 'write') return run();
    if (code === 'partial' && writes++ === 0) return fd.write(args[0], args[1], 9, args[3]);
    throw Object.assign(new Error('TOKEN=rawFailureSynthetic'), { code });
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.errors > 0);
  const result = await f.call('status'); assert.equal(result.recording, false); assert.equal(result.incomplete, true);
  assert.equal(result.counts.written, 0); assert.equal(result.counts.dropped, 1);
  assert.ok(!JSON.stringify(result).includes('rawFailureSynthetic'));
  const read = await f.call('read'); assert.equal(read.records.length, 0);
  if (code === 'partial') { assert.equal((await fs.stat((await f.files())[0])).size, 9); assert.equal(read.malformedLines, 1); }
});

for (const code of ['ENOSPC', 'partial']) test(`write failure ${code} settles after more than 200 event-loop turns`, async t => {
  const entered = gate(); const delayed = gate();
  let writes = 0;
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key !== 'write') return run();
    if (code === 'partial' && writes++ === 0) return fd.write(args[0], args[1], 9, args[3]);
    entered.resolve(); await delayed.promise;
    throw Object.assign(new Error('TOKEN=delayedFailureSynthetic'), { code });
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked()); await entered.promise;
  const pending = await f.call('status');
  assert.equal(pending.counts.observed, 1); assert.equal(pending.counts.errors, 0);
  assert.equal(pending.recording, true); assert.equal(pending.draining, true);
  let turns = 0;
  const release = (async () => {
    for (; turns < 401; turns++) await tick();
    delayed.resolve();
  })();
  try { await until(async () => (await f.call('status')).counts.errors > 0); }
  finally { await release; }
  assert.equal(turns, 401);
  const result = await f.call('status');
  assert.equal(result.recording, false); assert.equal(result.incomplete, true);
  assert.equal(result.counts.written, 0); assert.equal(result.counts.dropped, 1); assert.equal(result.counts.errors, 1);
  assert.ok(!JSON.stringify(result).includes('delayedFailureSynthetic'));
  const read = await f.call('read'); assert.equal(read.records.length, 0);
  const expectedBytes = code === 'partial' ? 9 : 0;
  assert.equal((await fs.stat((await f.files())[0])).size, expectedBytes);
  assert.equal(read.malformedLines, code === 'partial' ? 1 : 0);
});

test('global queue exhaustion affects only the overloaded handle and keeps accepted writes', async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); await f.call('start', { confirm: 'start' }, 'other');
  f.push(asked('s', 'first')); await entered.promise;
  for (let n = 1; n < 129; n++) f.push(asked('s', String(n)));
  await until(async () => (await f.call('status')).error === 'queue-limit');
  assert.equal((await f.call('status', {}, 'other')).recording, true);
  blocked.resolve(); await f.call('stop', { confirm: 'stop' });
  const result = await f.call('read', { limit: 500 });
  assert.equal(result.counts.written, 128); assert.equal(result.counts.dropped, 1); assert.equal(result.records.length, 128);
});

test('deduplication exhaustion stops without eviction and persists all accepted IDs', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  for (let n = 0; n < 4097; n++) {
    f.push(asked('s', `id-${n}`));
    if (n % 64 === 63) { await until(async () => (await f.call('status')).counts.observed >= n + 1); await f.call('read', { limit: 1 }); }
  }
  await until(async () => (await f.call('status')).error === 'dedup-limit');
  const result = await f.call('stop', { confirm: 'stop' });
  assert.equal(result.counts.written, 4096); assert.equal(result.counts.dropped, 1); assert.equal(result.recording, false);
  assert.equal((await fs.readFile((await f.files())[0], 'utf8')).trim().split('\n').length, 4096);
});

test('UTF-8 text, arrays and record bounds mark truncation/omission explicitly', async t => {
  assert.ok(Buffer.byteLength(text('🙂'.repeat(5000))) <= LIMITS.text);
  const bounded = record(asked().data);
  assert.equal(bounded.schemaVersion, 2);
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  f.push(asked('s', 'large', { resources: Array.from({ length: 65 }, () => '🙂'.repeat(5000)),
    save: ['safe', { secret: 'unsupported' }], metadata: { command: 'x'.repeat(9000), arbitrary: 'unknown' } }));
  await until(async () => (await f.call('status')).counts.observed === 1);
  const result = await f.call('read'); const row = result.records[0];
  assert.equal(row.truncated, true); assert.equal(row.omitted, true);
  assert.ok(Buffer.byteLength(JSON.stringify(row)) + 1 <= LIMITS.record);
  assert.ok(row.resources.length <= 64);
  const exactly = record(asked('s', 'array', { resources: Array(65).fill('x') }).data);
  assert.equal(exactly.resources.length, 64); assert.equal(exactly.truncated, true);
});

test('eight-MiB file limit and two-MiB read response budget are enforced without rotation', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  for (let n = 0; n < 160; n++) {
    if (!(await f.call('status')).recording) break;
    f.push(asked('s', `big-${n}`, { resources: Array(7).fill('x'.repeat(8192)) }));
    await until(async () => (await f.call('status')).counts.observed >= n + 1);
    await f.call('read', { limit: 1 });
  }
  const status = await f.call('stop', { confirm: 'stop' });
  assert.equal(status.error, 'file-limit'); assert.ok(status.counts.written > 100);
  const files = await f.files(); assert.equal(files.length, 1); assert.ok((await fs.stat(files[0])).size <= LIMITS.file);
  const result = await f.call('read', { limit: 500 });
  assert.equal(result.limited, true); assert.ok(result.records.length < 50);
  assert.ok(Buffer.byteLength(JSON.stringify(result)) <= LIMITS.response);
});

test('read defaults to 50 and accepts at most 500 records', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  for (let n = 0; n < 70; n++) f.push(asked('s', String(n)));
  await until(async () => (await f.call('status')).counts.observed === 70);
  assert.equal((await f.call('read')).records.length, 50);
  assert.equal((await f.call('read', { limit: 500 })).records.length, 70);
});

test('valid JSON is revalidated and sanitized; malformed/unknown lines never echo', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' }); await f.call('stop', { confirm: 'stop' });
  const filename = (await f.files())[0];
  const row = { schemaVersion: 2, timestamp: '2026-10-31T00:00:00.000Z', sessionID: 's', requestID: 'disk', action: 'shell',
    resources: ['TOKEN="disk synthetic"'], message: 'Bearer disk.synthetic.token',
    metadata: { command: '--password "disk CLI synthetic"', extra: 'disk unknown metadata' }, arbitrary: 'disk unknown field' };
  await fs.appendFile(filename, `${JSON.stringify(row)}\nnot-json raw-malformed-synthetic\n{"unknown":"unknown-line-synthetic"}\n`);
  const result = await f.call('read'); assert.equal(result.records.length, 1); assert.equal(result.malformedLines, 2);
  for (const value of ['disk synthetic', 'disk.synthetic.token', 'disk CLI synthetic', 'disk unknown metadata',
    'disk unknown field', 'raw-malformed-synthetic', 'unknown-line-synthetic']) assert.ok(!JSON.stringify(result).includes(value), value);
});

test('owned files and directories have POSIX modes', { skip: process.platform === 'win32' ? 'Windows ACL isolation unverified' : false }, async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  const filename = (await f.files())[0];
  assert.equal((await fs.stat(filename)).mode & 0o777, 0o600);
  assert.equal((await fs.stat(path.dirname(filename))).mode & 0o777, 0o700);
  assert.equal((await fs.stat(path.dirname(path.dirname(filename)))).mode & 0o777, 0o700);
});

test('symlink capture-tree conflict refuses start without following it', { skip: process.platform === 'win32' ? 'POSIX symlink fixture' : false }, async t => {
  const home = path.join(temporary, 'symlink-home'); const outside = path.join(temporary, 'symlink-outside');
  await fs.mkdir(path.join(home, '.local', 'state', 'opencode'), { recursive: true }); await fs.mkdir(outside);
  await fs.symlink(outside, path.join(home, '.local', 'state', 'opencode', 'permission-capture-v2'));
  const f = await fixture(t, { env: { HOME: home } });
  assert.equal((await f.call('start', { confirm: 'start' })).ok, false);
  assert.deepEqual(await fs.readdir(outside), []);
});

for (const replacement of ['symlink', 'regular', 'directory']) test(`replaced ${replacement} path is not read, truncated or appended`,
  { skip: process.platform === 'win32' ? 'POSIX replacement fixture' : false }, async t => {
    const f = await fixture(t); await f.call('start', { confirm: 'start' }); await f.call('stop', { confirm: 'stop' });
    const filename = (await f.files())[0]; const retained = filename + '.retained'; await fs.rename(filename, retained);
    const outside = path.join(f.home, 'outside'); await fs.writeFile(outside, 'outside synthetic');
    if (replacement === 'symlink') await fs.symlink(outside, filename);
    if (replacement === 'regular') await fs.writeFile(filename, 'replacement synthetic', { mode: 0o600 });
    if (replacement === 'directory') await fs.mkdir(filename);
    assert.equal((await f.call('read')).ok, false);
    assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, false);
    assert.equal(await fs.readFile(outside, 'utf8'), 'outside synthetic');
    assert.equal(await fs.readFile(retained, 'utf8'), '');
  });

for (const streamError of [false, true]) test(`event stream ${streamError ? 'error' : 'end'} stops admission and reports gaps`, async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  f.end(streamError ? new Error('TOKEN=streamSynthetic') : undefined);
  await until(async () => !(await f.call('status')).listening);
  const status = await f.call('status'); assert.equal(status.recording, false); assert.equal(status.incomplete, true);
  assert.ok(status.counts.gaps > 0); assert.ok(!JSON.stringify(status).includes('streamSynthetic'));
  assert.equal((await f.call('start', { confirm: 'start' })).ok, false);
});

test('subscription initialization failure registers nothing and creates no files', async () => {
  const f = context(); f.ctx.event.subscribe = () => { throw new Error('TOKEN=subscribeSynthetic'); };
  assert.equal(await setupWithDependencies(f.ctx), undefined); assert.equal(f.tools.size, 0);
});

test('disposal during start cannot resurrect state and final owned descriptor closes', async t => {
  const entered = gate(); const blocked = gate(); let closes = 0;
  const f = await fixture(t, { drainMs: 20, fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'stat') { entered.resolve(); await blocked.promise; }
    if (key === 'close') closes++;
    return run();
  }) });
  const start = f.call('start', { confirm: 'start' }); await entered.promise;
  await f.dispose(); assert.deepEqual(f.warnings, ['incomplete-cleanup']);
  blocked.resolve(); assert.equal((await start).recording, false);
  await until(() => closes === 1);
  assert.equal((await f.call('status')).code, 'disposed');
  assert.equal(f.aborted, true); assert.equal(f.unhooked, 1);
});

test('dispose with pending late rejection reports partial cleanup and never leaks an unhandled rejection', async t => {
  const entered = gate(); const blocked = gate(); let closes = 0; const unhandled = [];
  const listener = value => unhandled.push(value); process.on('unhandledRejection', listener);
  t.after(() => process.off('unhandledRejection', listener));
  const f = await fixture(t, { drainMs: 20, fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; throw new Error('TOKEN=lateSynthetic'); }
    if (key === 'close') closes++;
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked()); await entered.promise;
  await f.dispose(); assert.deepEqual(f.warnings, ['incomplete-cleanup']);
  assert.equal(f.aborted, true); assert.equal(f.unhooked, 1);
  blocked.resolve(); await until(() => closes === 1); await tick();
  assert.deepEqual(unhandled, []);
  f.push(asked('new', 'late')); assert.equal((await f.call('start', { confirm: 'start' }, 'new')).code, 'disposed');
  assert.equal((await f.files()).length, 1);
});

test('stop while start is pending invalidates activation before its I/O completes', async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { drainMs: 20, fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'stat') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  const starting = f.call('start', { confirm: 'start' }); await entered.promise;
  assert.equal((await f.call('start', { confirm: 'start', scope: 'all' })).code, 'unavailable');
  assert.equal((await f.call('stop', { confirm: 'stop' })).code, 'drain-timeout');
  blocked.resolve(); assert.equal((await starting).recording, false);
  assert.equal((await f.call('status')).counts.observed, 0);
});

test('timed-out read never claims a snapshot and late settlement remains serialized', async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { drainMs: 20, fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'read') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.observed === 1);
  const reading = f.call('read'); await entered.promise;
  const result = await reading; assert.equal(result.code, 'snapshot-timeout'); assert.deepEqual(result.records, []);
  assert.equal(result.draining, true);
  assert.equal((await f.call('stop', { confirm: 'stop' })).code, 'drain-timeout');
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, false);
  blocked.resolve(); await until(async () => !(await f.call('status')).draining);
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' })).ok, true);
});

test('already-accepted data survives a preceding failed partial append', async t => {
  const entered = gate(); const blocked = gate(); let writes = 0;
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write' && writes++ === 0) {
      entered.resolve(); await blocked.promise;
      await fd.write(args[0], args[1], 8, args[3]);
      throw new Error('partial-synthetic');
    }
    return run();
  }) });
  await f.call('start', { confirm: 'start' });
  f.push(asked('s', 'partial')); await entered.promise; f.push(asked('s', 'accepted'));
  await until(async () => (await f.call('status')).counts.observed === 2);
  blocked.resolve(); await f.call('stop', { confirm: 'stop' });
  const result = await f.call('read'); assert.equal(result.counts.written, 1); assert.equal(result.counts.dropped, 1);
  assert.equal(result.records[0].requestID, 'accepted'); assert.equal(result.malformedLines, 1);
  assert.equal(result.recording, false); assert.equal(result.incomplete, true);
});

test('write returning zero bytes is not reported written', async t => {
  const f = await fixture(t, { fs: faultFS((key, args, fd, filename, run) => key === 'write' ? { bytesWritten: 0 } : run()) });
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.errors === 1);
  assert.equal((await f.call('status')).counts.written, 0);
});

test('read failure and clear failure stop admission without exposing exception text or resetting counters', async t => {
  let readFails = false; let clearFails = false;
  const f = await fixture(t, { fs: faultFS((key, args, fd, filename, run) => {
    if ((key === 'read' && readFails) || (key === 'truncate' && clearFails)) throw new Error('password=ioSynthetic');
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked());
  await until(async () => (await f.call('status')).counts.observed === 1);
  await f.call('read'); readFails = true;
  const read = await f.call('read'); assert.equal(read.ok, false); assert.equal(read.recording, false);
  assert.ok(!JSON.stringify(read).includes('ioSynthetic'));
  readFails = false; clearFails = true;
  const clear = await f.call('clear', { confirm: 'clear permission capture' });
  assert.equal(clear.ok, false); assert.equal(clear.generation, 0); assert.equal(clear.counts.written, 1);
  assert.equal((await f.call('read')).records.length, 1);
});

test('five-hundred record maximum is a returned snapshot limit', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  for (let n = 0; n < 501; n++) {
    f.push(asked('s', `record-${n}`));
    if (n % 64 === 63) { await until(async () => (await f.call('status')).counts.observed >= n + 1); await f.call('read', { limit: 1 }); }
  }
  await until(async () => (await f.call('status')).counts.observed === 501);
  const result = await f.call('read', { limit: 500 });
  assert.equal(result.records.length, 500); assert.equal(result.limited, true); assert.equal(result.counts.written, 501);
});

test('cancelled stop, read and clear leave current controls untouched', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  const abort = new AbortController(); abort.abort();
  assert.equal((await f.call('stop', { confirm: 'stop' }, 's', abort.signal)).code, 'cancelled');
  assert.equal((await f.call('status')).recording, true);
  assert.equal((await f.call('read', {}, 's', abort.signal)).code, 'cancelled');
  await f.call('stop', { confirm: 'stop' });
  assert.equal((await f.call('clear', { confirm: 'clear permission capture' }, 's', abort.signal)).code, 'cancelled');
  assert.equal((await f.call('status')).generation, 0);
});

test('active replaced filename refuses writes through the substituted path', { skip: process.platform === 'win32' ? 'POSIX replacement fixture' : false }, async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  const filename = (await f.files())[0]; await fs.rename(filename, filename + '.retained');
  await fs.writeFile(filename, 'substituted synthetic', { mode: 0o600 });
  f.push(asked()); await until(async () => (await f.call('status')).counts.errors > 0);
  assert.equal(await fs.readFile(filename, 'utf8'), 'substituted synthetic');
  assert.equal(await fs.readFile(filename + '.retained', 'utf8'), '');
  assert.equal((await f.call('status')).recording, false);
});

test('replaced instance directory is refused before any new writer is created', { skip: process.platform === 'win32' ? 'POSIX replacement fixture' : false }, async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' });
  const filename = (await f.files())[0]; const directory = path.dirname(filename);
  await fs.rename(directory, directory + '.retained'); await fs.mkdir(directory, { mode: 0o700 });
  assert.equal((await f.call('start', { confirm: 'start' }, 'other')).ok, false);
  assert.deepEqual(await fs.readdir(directory), []);
  f.push(asked()); await until(async () => (await f.call('status')).counts.errors > 0);
  assert.equal(await fs.readFile(path.join(directory + '.retained', path.basename(filename)), 'utf8'), '');
});

test('nonprivate namespace and wrong file ownership are refused', { skip: process.platform === 'win32' ? 'POSIX ownership fixture' : false }, async t => {
  const home = path.join(temporary, 'nonprivate-home');
  const namespace = path.join(home, '.local', 'state', 'opencode', 'permission-capture-v2');
  await fs.mkdir(namespace, { recursive: true, mode: 0o755 }); await fs.chmod(namespace, 0o755);
  const f = await fixture(t, { env: { HOME: home } });
  assert.equal((await f.call('start', { confirm: 'start' })).ok, false);
  let badOwner = false;
  const g = await fixture(t, { fs: { ...fs, async lstat(filename) {
    const stat = await fs.lstat(filename);
    if (badOwner && filename.endsWith('.jsonl')) Object.defineProperty(stat, 'uid', { value: process.getuid() + 1 });
    return stat;
  } } });
  await g.call('start', { confirm: 'start' }); badOwner = true;
  assert.equal((await g.call('read')).ok, false);
});

for (const streamError of [false, true]) test(`stream ${streamError ? 'failure' : 'end'} preserves pending accepted writes`, async t => {
  const entered = gate(); const blocked = gate();
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); f.push(asked()); await entered.promise;
  f.end(streamError ? new Error('synthetic stream failure') : undefined);
  await until(async () => !(await f.call('status')).listening);
  assert.equal((await f.call('status')).draining, true);
  blocked.resolve(); const read = await f.call('read');
  assert.equal(read.counts.written, 1); assert.equal(read.records.length, 1);
  assert.equal(read.incomplete, true); assert.equal(read.recording, false);
});

test('registration disposal and owned close failures produce a fixed diagnostic', async t => {
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    const result = await run();
    if (key === 'close') throw new Error('TOKEN=closeSynthetic');
    return result;
  }) });
  await f.call('start', { confirm: 'start' }); await f.dispose();
  assert.deepEqual(f.warnings, ['incomplete-cleanup']);
  const g = context(); const warnings = [];
  const transform = g.ctx.tool.transform;
  g.ctx.tool.transform = async callback => { await transform(callback); return { dispose() { throw new Error('TOKEN=unhookSynthetic'); } }; };
  const dispose = await setupWithDependencies(g.ctx, { env: { HOME: path.join(temporary, 'unhook-home') }, warn: () => warnings.push('fixed') });
  await dispose(); assert.deepEqual(warnings, ['fixed']);
});

test('queue bound is shared across independent session handles', async t => {
  const blocked = gate(); const entered = gate();
  const f = await fixture(t, { fs: faultFS(async (key, args, fd, filename, run) => {
    if (key === 'write') { entered.resolve(); await blocked.promise; }
    return run();
  }) });
  await f.call('start', { confirm: 'start' }); await f.call('start', { confirm: 'start' }, 'other');
  f.push(asked('s', 'first')); await entered.promise;
  for (let n = 1; n < 64; n++) f.push(asked('s', `a-${n}`));
  for (let n = 0; n < 65; n++) f.push(asked('other', `b-${n}`));
  await until(async () => (await f.call('status', {}, 'other')).error === 'queue-limit');
  assert.equal((await f.call('status')).recording, true);
  blocked.resolve();
  assert.equal((await f.call('stop', { confirm: 'stop' })).counts.written, 64);
  assert.equal((await f.call('stop', { confirm: 'stop' }, 'other')).counts.written, 64);
});

test('exclusive filename conflict leaves preexisting nonregular or regular data untouched', async t => {
  for (const type of ['regular', 'directory']) {
    let conflict;
    const f = await fixture(t, { fs: { ...fs, async open(filename, ...args) {
      conflict = filename;
      if (type === 'regular') await fs.writeFile(filename, 'existing synthetic', { mode: 0o600 });
      else await fs.mkdir(filename, { mode: 0o700 });
      return fs.open(filename, ...args);
    } } });
    assert.equal((await f.call('start', { confirm: 'start' })).ok, false);
    if (type === 'regular') assert.equal(await fs.readFile(conflict, 'utf8'), 'existing synthetic');
    else assert.equal((await fs.stat(conflict)).isDirectory(), true);
  }
});

test('failed registration cleans its iterator and ignores late transform callbacks', async () => {
  const f = context(); let callback;
  f.ctx.tool.transform = async fn => { callback = fn; throw new Error('TOKEN=registrationSynthetic'); };
  assert.equal(await setupWithDependencies(f.ctx), undefined);
  assert.equal(f.signal.aborted, true);
  callback({ add() { assert.fail('late registration after failure'); } });
});

test('read revalidation rejects wrong schema/session, invalid timestamps and oversized lines', async t => {
  const f = await fixture(t); await f.call('start', { confirm: 'start' }); await f.call('stop', { confirm: 'stop' });
  const row = record(asked().data);
  const rows = [{ ...row, schemaVersion: 1 }, { ...row, sessionID: 'foreign' },
    { ...row, timestamp: 'TOKEN=badTimestampSynthetic' }, { ...row, resources: 'wrong-type' },
    { ...row, message: 'oversizedSynthetic'.repeat(5000) }];
  await fs.appendFile((await f.files())[0], rows.map(value => JSON.stringify(value)).join('\n') + '\n');
  const result = await f.call('read'); assert.equal(result.malformedLines, 5); assert.deepEqual(result.records, []);
  assert.ok(!JSON.stringify(result).includes('badTimestampSynthetic'));
  assert.ok(!JSON.stringify(result).includes('oversizedSynthetic'));
});

test('optional unsupported fields and unknown persisted fields carry explicit omission markers', () => {
  const row = record(asked('s', 'unsupported', { message: {}, save: {}, source: { type: 'other', prompt: 'drop' }, metadata: { command: {} } }).data);
  assert.equal(row.omitted, true); assert.equal(row.message, undefined); assert.equal(row.source, undefined);
  assert.equal(record({ ...row, arbitrary: 'drop' }, { persisted: true }).omitted, true);
});

test('known bearer, token, URL, quoted assignment, CLI and JSON forms are redacted in all text fields', () => {
  const forms = [
    ['Bearer bearerSynthetic', 'bearerSynthetic'], ['ghp_abcdefghijklmnopqrstuv', 'ghp_abcdefghijklmnopqrstuv'],
    ['sk-abcdefghijklmnopqrstuv', 'sk-abcdefghijklmnopqrstuv'],
    ['https://syntheticuser:syntheticpass@example.invalid/?access_token=querySynthetic#fragment', 'syntheticpass'],
    ['https://example.invalid/?access_token=querySynthetic#fragment', 'querySynthetic'],
    ['https://user:colon:colonTailSynthetic@example.invalid/path', 'colonTailSynthetic'],
    ['AWS_SECRET_ACCESS_KEY="quoted assignment Synthetic"', 'quoted assignment Synthetic'],
    ["TOKEN='quoted single Synthetic'", 'quoted single Synthetic'],
    ['--api-key="quoted flag Synthetic"', 'quoted flag Synthetic'],
    ["--client-secret 'quoted CLI Synthetic'", 'quoted CLI Synthetic'],
    ['{"client_secret": "quoted JSON Synthetic"}', 'quoted JSON Synthetic'],
  ];
  for (const [value, sensitive] of forms) {
    const row = record(asked('s', 'redaction', { message: value, resources: [value], save: [value],
      metadata: { command: value, description: value, workdir: value },
      source: { type: 'tool', messageID: value, id: value } }).data);
    assert.ok(!JSON.stringify(row).includes(sensitive), value);
  }
});

test('oversized and adversarial text is bounded before regex processing through public event/disk/read', async () => {
  await isolatedContract(`
    const f = await setup();
    try {
      await f.call('start', { confirm: 'start' });
      const dash = 'a-'.repeat(512 * 1024);
      const blob = 'Ab09_-'.repeat(18000);
      const straddling = 'env "TOKEN=prefixSynthetic' + 'x'.repeat(LIMITS.inputText) + ' suffixAcrossCapSynthetic" command';
      const input = [dash, blob, straddling];
      f.push(asked('s', 'oversized', { resources: input, save: input, message: dash,
        metadata: { command: straddling, description: blob, workdir: dash } }));
      await until(async () => (await f.call('status')).output.counts.observed === 1);
      const first = await f.call('read');
      assert.equal(first.output.counts.written, 1);
      const row = first.output.records[0];
      assert.equal(row.omitted, true); assert.equal(row.truncated, true);
      for (const value of [...row.resources, ...row.save, row.message, ...Object.values(row.metadata)]) {
        assert.equal(value, '[OMITTED: raw text exceeds 32 KiB]');
      }
      const filenames = await logs(process.env.XDG_STATE_HOME);
      assert.equal(filenames.length, 1);
      const raw = await fs.readFile(filenames[0], 'utf8');
      assert.ok(raw.length > 0);
      for (const sensitive of ['prefixSynthetic', 'suffixAcrossCapSynthetic', 'a-'.repeat(32), 'Ab09_-'.repeat(32)]) {
        assert.ok(!raw.includes(sensitive)); assert.ok(!JSON.stringify(first).includes(sensitive));
      }
      const urlLike = 'https://' + ':'.repeat(LIMITS.inputText - 8);
      for (const value of ['a-'.repeat(LIMITS.inputText / 2), '--token-'.repeat(4096), urlLike]) {
        assert.ok(Buffer.byteLength(text(value)) <= LIMITS.text);
      }
      f.push(asked('s', 'bounded-dash', { resources: Array.from({ length: 64 }, (_, n) => n % 2 ? urlLike : 'a-'.repeat(LIMITS.inputText / 2)),
        metadata: { command: '--token-'.repeat(4096) } }));
      await until(async () => (await f.call('status')).output.counts.observed === 2);
      assert.equal((await f.call('read')).output.counts.written, 2);
      await f.call('stop', { confirm: 'stop' });
      const rereadText = 'env "TOKEN=prefixOnDisk' + 'x'.repeat(LIMITS.inputText) + ' suffixOnDiskSynthetic"';
      await fs.appendFile(filenames[0], JSON.stringify({ ...row, requestID: 'disk-input-cap',
        resources: [rereadText], metadata: {} }) + '\\n');
      const reread = await f.call('read');
      assert.equal(reread.output.records.length, 3);
      assert.equal(reread.output.records[2].resources[0], '[OMITTED: raw text exceeds 32 KiB]');
      assert.ok(!JSON.stringify(reread).includes('prefixOnDisk'));
      assert.ok(!JSON.stringify(reread).includes('suffixOnDiskSynthetic'));
      const multibyte = {}; text('🙂'.repeat(8193), multibyte);
      assert.deepEqual(multibyte, { omitted: true, truncated: true });
    } finally { await f.dispose(); }
  `);
});

test('relative XDG state paths fall back to private HOME without creating cwd files', async () => {
  const isolated = await isolatedContract(`
    process.env.XDG_STATE_HOME = 'relative-capture-state';
    const f = await setup();
    try {
      assert.equal((await f.call('start', { confirm: 'start' })).output.ok, true);
      f.push(asked());
      await until(async () => (await f.call('status')).output.counts.observed === 1);
      assert.equal((await f.call('read')).output.records.length, 1);
      const fallback = path.join(process.env.HOME, '.local', 'state', 'opencode', 'permission-capture-v2');
      assert.equal((await logs(fallback)).length, 1);
      assert.deepEqual(await fs.readdir(process.cwd()), []);
    } finally { await f.dispose(); }
  `);
  assert.deepEqual(await fs.readdir(isolated.cwd), []);
});

test('large public reads select a maximal first-record prefix within the total Tool.Result budget', async () => {
  await isolatedContract(`
    const f = await setup();
    try {
      await f.call('start', { confirm: 'start' });
      const command = '\\\\"'.repeat(3500);
      for (let n = 0; n < 500; n++) {
        f.push(asked('s', 'prefix-' + n, { resources: [command] }));
        if (n % 64 === 63) {
          await until(async () => (await f.call('status')).output.counts.observed >= n + 1);
          await f.call('read', { limit: 1 });
        }
      }
      await until(async () => (await f.call('status')).output.counts.observed === 500);
      await f.call('stop', { confirm: 'stop' });
      const result = await f.call('read', { limit: 500 });
      const output = result.output;
      assert.equal(output.counts.written, 500); assert.equal(output.counts.dropped, 0);
      assert.equal(output.limited, true); assert.equal(output.truncated, true);
      assert.ok(output.records.length > 0 && output.records.length < 500);
      assert.deepEqual(output.records.map(row => row.requestID),
        Array.from({ length: output.records.length }, (_, n) => 'prefix-' + n));
      const filenames = await logs(process.env.XDG_STATE_HOME);
      const rows = (await fs.readFile(filenames[0], 'utf8')).trim().split('\\n').map(line => JSON.parse(line));
      assert.equal(rows.length, 500);
      const next = { ...output, records: [...output.records, rows[output.records.length]] };
      assert.ok(Buffer.byteLength(JSON.stringify({ output: next, content: [{ type: 'text', text: JSON.stringify(next) }] })) > LIMITS.response);
    } finally { await f.dispose(); }
  `);
});
