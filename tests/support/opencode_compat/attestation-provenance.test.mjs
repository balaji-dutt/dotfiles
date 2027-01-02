import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import attestation from '../../../private_dot_config/opencode/compat/agent-attestation/server.js';
import { Ledger, stateRoot } from '../../../private_dot_config/opencode/attestation/shared/storage.mjs';
import { digest } from '../../../private_dot_config/opencode/attestation/shared/records.mjs';
import { fixture, denyNetwork, started, ended, invocation, payload, location, subscriptionContext,
  actualWrapperHarness, until, sourceObserver, sourceAncestryFixture, stagePreparedIntake, preparedBoundary,
  stageDeployedSources, shellQuote } from './attestation-v2-fixture.mjs';
import { markdownBody } from '../../../private_dot_config/opencode/compat/agent-attestation/sources.mjs';

denyNetwork();
const pair = text => ({ sourceDefinition: 'agents/build.md', sourceDigest: digest(text) });
const base = { tool: 'opencode', agent: 'build', model: 'fixture/model' };
const records = f => new Ledger('opencode', 'root', location.directory, { root: f.root }).records();

function assertAncestryIsolation(ancestry) {
  assert.deepEqual(ancestry.delegated.filter(query => query.external), []);
  const external = ancestry.trace.filter(query => query.external);
  assert.ok(external.length > 0);
  assert.deepEqual(external.filter(query => !ancestry.externalSurface.has(query.path)), []);
  assert.deepEqual(external.filter(query => ['open', 'read'].includes(query.operation) && /\.(?:md|ya?ml)$/.test(query.path)), []);
  assert.deepEqual(external.filter(query => /(?:^|[\\/])(?:\.claude|\.agents|\.env|\.agentic-tooling)(?:[\\/]|$)/.test(query.path)), []);
}

test('a mode-0644 wrapper source stages byte-identically and commits through its executable regular copy', async t => {
  const f = await fixture(t);
  const repositorySource = new URL('../../../bin/executable_oc-commit', import.meta.url);
  const original = await fs.readFile(repositorySource);
  const originalMode = (await fs.stat(repositorySource)).mode;
  const wrapperSource = path.join(f.temporary, 'non-executable-oc-commit');
  await fs.writeFile(wrapperSource, original, { flag: 'wx', mode: 0o644 });
  await fs.chmod(wrapperSource, 0o644);
  const harness = await actualWrapperHarness(f.temporary, t, { wrapperSource });
  if (!harness) return;
  harness.execute("oc-commit -m 'Non-executable source fixture'");
  assert.match(harness.execute('git log -1 --format=%H').trim(), /^[a-f0-9]{40,64}$/);
  assert.match(harness.execute('git log -1 --format=%B'), /AI-Participant: tool=opencode/);
  const staged = await fs.lstat(harness.wrapper);
  assert.equal(staged.isFile(), true);
  assert.equal(staged.isSymbolicLink(), false);
  assert.equal(staged.mode & 0o777, 0o700);
  assert.deepEqual(await fs.readFile(harness.wrapper), original);
  assert.equal((await fs.stat(wrapperSource)).mode & 0o777, 0o644);
  assert.deepEqual(await fs.readFile(wrapperSource), original);
  assert.equal((await fs.stat(repositorySource)).mode, originalMode);
  assert.deepEqual(await fs.readFile(repositorySource), original);
});

test('first observation freezes A across duplicate/retry B; new assistant observes B and lookup alone persists nothing', async t => {
  let current = pair('A'), calls = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(async () => { calls++; return current; }) });
  await f.collector.event(started());
  const first = invocation();
  await f.collector.before(first);
  assert.deepEqual(payload(first).participants, [{ ...base, ...pair('A') }]);
  assert.deepEqual(await records(f), []);
  current = pair('B');
  await f.collector.event(started('root', 'message', 'plan', 'retry'));
  await f.collector.after({ ...first, status: 'error' });
  assert.deepEqual(await records(f), []);
  const retry = invocation();
  await f.collector.before(retry);
  assert.deepEqual(payload(retry).participants, [{ ...base, ...pair('A') }]);
  await f.collector.event(ended());
  await f.collector.event(ended());
  await f.collector.event(started('root', 'new'));
  await f.collector.event(ended('root', 'new'));
  assert.equal(calls, 2);
  assert.deepEqual((await records(f)).map(p => p.sourceDigest).sort(), [digest('A'), digest('B')].sort());
});

test('Ended and exact provisional handoff both wait for one pending source without losing completion', async t => {
  let release, entered = false, calls = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => {
    calls++; entered = true; return new Promise(resolve => { release = resolve; });
  }) });
  await f.collector.event(started());
  await until(() => entered);
  const call = invocation();
  const handoff = f.collector.before(call);
  await new Promise(resolve => setImmediate(resolve));
  const completion = f.collector.event(ended());
  release(pair('pending'));
  await Promise.all([handoff, completion]);
  assert.equal(calls, 1);
  assert.deepEqual(payload(call).participants, [{ ...base, ...pair('pending') }]);
  assert.deepEqual(await records(f), [{ ...base, ...pair('pending') }]);
});

test('source timeout freezes omission, retains completed participation and rejects late resolution', { timeout: 5000 }, async t => {
  let release, entered = false, calls = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => {
    calls++; entered = true;
    return calls === 1 ? new Promise(resolve => { release = resolve; }) : pair('new-after-timeout');
  }) });
  const keepalive = setTimeout(() => {}, 4500);
  t.after(() => clearTimeout(keepalive));
  await f.collector.event(started());
  await until(() => entered);
  const start = Date.now();
  await f.collector.event(ended());
  assert.ok(Date.now() - start < 2500);
  assert.deepEqual(await records(f), [base]);
  release(pair('late'));
  await f.collector.event(started());
  const call = invocation();
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [base]);
  assert.equal(calls, 1);
  assert.ok(f.warnings.includes('source-unavailable'));
  await new Promise(resolve => setImmediate(resolve));
  await f.collector.event(started('root', 'new-after-timeout'));
  const next = invocation('root', 'new-after-timeout');
  await f.collector.before(next);
  assert.equal(calls, 2);
  assert.deepEqual(payload(next).participants, [base, { ...base, ...pair('new-after-timeout') }]);
  const retry = invocation();
  await f.collector.before(retry);
  assert.deepEqual(payload(retry).participants, [base]);
});

test('cancelled provisional handoff cannot mutate a command or persist a pending source', async t => {
  let release;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => new Promise(resolve => { release = resolve; })) });
  await f.collector.event(started());
  await until(() => release);
  const call = invocation();
  const command = call.input.command;
  const operation = f.collector.before(call);
  await f.collector.after({ ...call, status: 'error', error: { message: 'denied' } });
  release(pair('denied'));
  await operation;
  assert.equal(call.input.command, command);
  assert.deepEqual(await records(f), []);
});

test('failed step during source-pending handoff does not fabricate provisional evidence', async t => {
  let release;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => new Promise(resolve => { release = resolve; })) });
  await f.collector.event(started());
  await until(() => release);
  const call = invocation();
  const operation = f.collector.before(call);
  await f.collector.event({ ...ended(), type: 'session.step.failed' });
  release(pair('failed'));
  await operation;
  assert.deepEqual(payload(call).participants, [{ tool: 'opencode' }]);
  assert.deepEqual(await records(f), []);
});

test('an earlier unobserved request does not bind source bytes at the first later observation', async t => {
  let current = pair('earlier request A');
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(async () => current) });
  current = pair('current definition B');
  await f.collector.event(started());
  const call = invocation();
  await f.collector.before(call);
  assert.equal(payload(call).participants[0].sourceDigest, digest('current definition B'));
  assert.deepEqual(await records(f), []);
});

test('unavailable or private resolver failure freezes omission and preserves runtime evidence', async t => {
  for (const failure of [false, true]) {
    let calls = 0;
    const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => {
      calls++; if (failure) throw new Error('/private/source.md secret prompt'); return {};
    }) });
    await f.collector.event(started());
    await f.collector.event(ended());
    await f.collector.event(started());
    const call = invocation();
    await f.collector.before(call);
    assert.deepEqual(payload(call).participants, [base]);
    assert.equal(calls, 1);
    assert.equal(f.warnings.some(value => /private|secret/.test(value)), false);
  }
});

test('restart preserves original sourced and unsourced records and never re-sources replayed IDs', async t => {
  let calls = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(async () => { calls++; return pair('new'); }) });
  const ledger = new Ledger('opencode', 'root', location.directory, { root: f.root });
  await ledger.record(JSON.stringify(['root', 'sourced']), { ...base, ...pair('original') });
  await ledger.record(JSON.stringify(['root', 'unsourced']), base);
  f.restart();
  for (const id of ['sourced', 'unsourced']) {
    await f.collector.event(started('root', id));
    const call = invocation('root', id);
    await f.collector.before(call);
    await f.collector.event(ended('root', id));
  }
  assert.equal(calls, 0);
  assert.deepEqual((await ledger.records()).map(p => p.sourceDigest), [digest('original'), undefined]);
});

test('concurrent sessions and auxiliary/out-of-order events cannot transfer frozen sources', async t => {
  const pending = new Map();
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(agent => new Promise(resolve => pending.set(agent, resolve))) });
  await f.collector.event(ended('first', 'm'));
  await f.collector.event(started('first', 'aux', 'title'));
  await f.collector.event(started('first', 'm', 'build'));
  await f.collector.event(started('second', 'm', 'plan'));
  await until(() => pending.size === 2);
  pending.get('plan')(pair('plan'));
  pending.get('build')(pair('build'));
  const calls = [invocation('first', 'm'), { ...invocation('second', 'm'), agent: 'plan' }];
  await Promise.all(calls.map(call => f.collector.before(call)));
  assert.equal(payload(calls[0]).participants[0].sourceDigest, digest('build'));
  assert.equal(payload(calls[1]).participants[0].sourceDigest, digest('plan'));
  assert.deepEqual(await records(f), []);
});

test('dispose aborts owned source work and ignores late successful resolution', async t => {
  let release, observedSignal, disposed = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver((_, { signal }) => {
    observedSignal = signal; return new Promise(resolve => { release = resolve; });
  }, () => { disposed++; }) });
  await f.collector.event(started());
  await until(() => release);
  const operation = f.collector.event(ended());
  f.collector.dispose();
  await operation;
  release(pair('late'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(observedSignal.aborted, true);
  assert.equal(disposed, 1);
  assert.deepEqual(await records(f), []);
});

test('source capacity recovers only drained slots while capacity-omitted IDs stay frozen', async t => {
  let calls = 0, settled = 0;
  const pending = [];
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(async () => {
    calls++;
    try {
      return calls > 129 ? pair('recovered') : await new Promise(resolve => pending.push(resolve));
    } finally { settled++; }
  }) });
  t.after(() => { for (const release of pending) release({}); });
  for (let i = 0; i < 128; i++) await f.collector.event(started('root', `m${i}`));
  await until(() => calls === 128);
  await f.collector.event(started('root', 'capacity-omitted'));
  pending[0](pair('first-drain'));
  await until(() => settled === 1);
  await new Promise(resolve => setImmediate(resolve));
  await f.collector.event(started('root', 'one-free-slot'));
  await until(() => calls === 129);
  assert.equal(calls - settled, 128);
  await f.collector.event(started('root', 'capacity-omitted'));
  await f.collector.event(started('root', 'still-full'));
  await f.collector.event(ended('root', 'capacity-omitted'));
  assert.equal(calls, 129);
  assert.deepEqual(await records(f), [base]);
  for (const release of pending) release({});
  await until(() => settled === calls);
  await new Promise(resolve => setImmediate(resolve));
  await f.collector.event(started('root', 'recovered'));
  const call = invocation('root', 'recovered');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [base, { ...base, ...pair('recovered') }]);
  assert.equal(calls, 130);
  assert.ok(f.warnings.includes('inflight-limit'));
});

for (const phase of ['ownership', 'ledger-stat', 'resolver-io']) {
  test(`below-cap waves cannot recycle outstanding ${phase} work after deadlines`, { timeout: 12000 }, async t => {
    const f = await fixture(t);
    let issued = 0, settled = 0, holdOwnership = true, holdIO = true;
    const pending = [];
    const unhandled = [];
    const onUnhandled = error => unhandled.push(error);
    process.on('unhandledRejection', onUnhandled);
    t.after(() => process.off('unhandledRejection', onUnhandled));
    function stalled() {
      issued++;
      return new Promise((resolve, reject) => pending.push({ resolve, reject })).then(
        value => { settled++; return value; }, error => { settled++; throw error; });
    }
    t.after(() => { for (const entry of pending) entry.resolve(undefined); });
    f.ctx.location = { directory: await fs.realpath(f.temporary) };
    f.ctx.session.get = async ({ sessionID }) => {
      if (phase === 'ownership' && holdOwnership) return stalled();
      return { id: sessionID, location: f.ctx.location };
    };
    let resolverCalls = 0;
    let ancestry;
    if (phase === 'resolver-io') {
      f.ctx.agent = { get: async () => ({ location: f.ctx.location, data: { id: 'build', system: 'synthetic definition' } }) };
      const underlying = { ...fs };
      ancestry = await sourceAncestryFixture(f.temporary, {
        io: { ...underlying, realpath: file => holdIO ? stalled() : underlying.realpath(file) },
      });
      f.deps.io = ancestry.io;
      f.deps.execute = async () => f.ctx.location.directory;
      f.deps.configDirectory = path.join(f.ctx.location.directory, 'synthetic-config');
      await fs.mkdir(path.join(f.deps.configDirectory, 'agents'), { recursive: true });
      await fs.writeFile(path.join(f.deps.configDirectory, 'agents', 'build.md'), 'synthetic definition');
    } else {
      f.deps.sourceResolver = sourceObserver(async () => { resolverCalls++; return pair('late'); });
    }
    if (phase === 'ledger-stat') {
      const stat = fs.stat;
      t.mock.method(fs, 'stat', file => holdIO && typeof file === 'string' && file.startsWith(f.root) && file.endsWith('.json')
        ? stalled() : stat(file));
    }
    f.restart();
    const captured = () => new Ledger('opencode', 'root', f.ctx.location.directory, { root: f.root }).records();
    for (let wave = 0; wave < 3; wave++) {
      for (let index = 0; index < 100; index++) {
        await f.collector.event({ ...started('root', `wave-${wave}-${index}`), location: f.ctx.location });
      }
      if (wave === 0) await until(() => issued === 100);
      await new Promise(resolve => setTimeout(resolve, 2100));
      assert.equal(settled, 0);
      assert.equal(issued, wave === 0 ? 100 : 128);
      assert.ok(issued - settled <= 128);
    }
    holdOwnership = false;
    const start = performance.now();
    await f.collector.event({ ...ended('root', 'wave-0-0'), location: f.ctx.location });
    assert.ok(performance.now() - start < 2000);
    assert.deepEqual(await captured(), [base]);
    assert.equal(resolverCalls, 0);
    holdOwnership = true;
    for (const [index, entry] of pending.slice(0, 7).entries()) {
      if (index % 2) entry.reject(new Error('synthetic private late IO failure'));
      else entry.resolve({ id: 'root', location: f.ctx.location });
    }
    await until(() => settled === 7);
    await new Promise(resolve => setImmediate(resolve));
    for (let index = 0; index < 10; index++) {
      await f.collector.event({ ...started('root', `partial-release-${index}`), location: f.ctx.location });
    }
    await until(() => issued === 135);
    assert.equal(issued - settled, 128);
    await new Promise(resolve => setTimeout(resolve, 2100));
    holdOwnership = false;
    holdIO = false;
    for (const [index, entry] of pending.entries()) {
      if (index % 2) entry.reject(new Error('synthetic private late IO failure'));
      else entry.resolve({ id: 'root', location: f.ctx.location });
    }
    await until(() => settled === issued);
    await new Promise(resolve => setImmediate(resolve));
    await f.collector.event({ ...started('root', 'wave-0-0'), location: f.ctx.location });
    await f.collector.event({ ...started('root', 'after-release'), location: f.ctx.location });
    const call = invocation('root', 'after-release');
    await f.collector.before(call);
    const recovered = payload(call).participants;
    assert.equal(recovered.length, 2);
    assert.deepEqual(recovered[0], base);
    assert.equal(recovered[1].sourceDigest, phase === 'resolver-io' ? digest('synthetic definition') : pair('late').sourceDigest);
    assert.deepEqual(await captured(), [base]);
    assert.equal(issued, 135);
    assert.equal(resolverCalls, phase === 'resolver-io' ? 0 : 1);
    const old = invocation('root', 'wave-1-99');
    await f.collector.before(old);
    assert.deepEqual(payload(old).participants, [base]);
    assert.deepEqual(unhandled, []);
    assert.ok(f.warnings.includes('source-unavailable'));
    assert.equal(f.warnings.some(value => /private|late IO/.test(value)), false);
    if (ancestry) assertAncestryIsolation(ancestry);
  });
}

test('more than 128 drained omissions and errors release reservations for a new valid definition', async t => {
  let issued = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(() => {
    issued++;
    if (issued <= 200) {
      if (issued % 2) throw new Error('synthetic private source failure');
      return {};
    }
    return pair('valid-after-omissions');
  }) });
  for (let wave = 0; wave < 2; wave++) {
    for (let index = 0; index < 100; index++) {
      const id = `uncertain-${wave}-${index}`;
      await f.collector.event(started('root', id));
      const call = invocation('root', id);
      await f.collector.before(call);
      assert.deepEqual(payload(call).participants, [base]);
    }
  }
  assert.equal(issued, 200);
  assert.equal(f.warnings.includes('inflight-limit'), false);
  await f.collector.event(ended('root', 'uncertain-0-0'));
  await f.collector.event(started('root', 'after-uncertain-release'));
  const valid = invocation('root', 'after-uncertain-release');
  await f.collector.before(valid);
  assert.equal(issued, 201);
  assert.deepEqual(payload(valid).participants, [base, { ...base, ...pair('valid-after-omissions') }]);
  await f.collector.event(started('root', 'uncertain-0-0'));
  const old = invocation('root', 'uncertain-0-0');
  await f.collector.before(old);
  assert.deepEqual(payload(old).participants, [base]);
  assert.equal(issued, 201);
  assert.deepEqual(await records(f), [base]);
});

test('bounded omission result does not release admission before its independent settled promise', async t => {
  let issued = 0, drain;
  const cleanup = new Promise(resolve => { drain = resolve; });
  const f = await fixture(t, {}, { sourceResolver: {
    observe() {
      issued++;
      return { result: Promise.resolve(issued <= 128 ? {} : pair('after-cleanup')),
        settled: issued <= 128 ? cleanup : Promise.resolve() };
    }, dispose() {},
  } });
  t.after(() => drain());
  for (let index = 0; index < 200; index++) {
    const id = `cleanup-${index}`;
    await f.collector.event(started('root', id));
    const call = invocation('root', id);
    await f.collector.before(call);
    assert.deepEqual(payload(call).participants, [base]);
  }
  assert.equal(issued, 128);
  drain();
  await new Promise(resolve => setImmediate(resolve));
  for (const id of ['cleanup-0', 'cleanup-199']) {
    await f.collector.event(started('root', id));
    const old = invocation('root', id);
    await f.collector.before(old);
    assert.deepEqual(payload(old).participants, [base]);
  }
  assert.equal(issued, 128);
  await f.collector.event(started('root', 'after-cleanup'));
  const next = invocation('root', 'after-cleanup');
  await f.collector.before(next);
  assert.equal(issued, 129);
  assert.deepEqual(payload(next).participants, [{ ...base, ...pair('after-cleanup') }]);
  assert.deepEqual(await records(f), []);
});

test('a resolve-only legacy object is not treated as proof of source-work settlement', async t => {
  let calls = 0;
  const f = await fixture(t, {}, { sourceResolver: { resolve() { calls++; throw new Error('synthetic private legacy API'); }, dispose() {} } });
  await f.collector.event(started());
  await f.collector.event(ended());
  const call = invocation();
  await f.collector.before(call);
  assert.equal(calls, 0);
  assert.deepEqual(payload(call).participants, [base]);
  assert.ok(f.warnings.includes('source-capability-unavailable'));
});

test('snapshot eviction permanently closes source admission, including forgotten duplicate IDs', async t => {
  let calls = 0;
  const f = await fixture(t, {}, { sourceResolver: sourceObserver(async () => { calls++; return pair('A'); }) });
  for (let i = 0; i < 2048; i++) {
    await f.collector.event(started('root', `m${i}`));
    const call = invocation('root', `m${i}`);
    await f.collector.before(call);
  }
  assert.equal(calls, 2048);
  await f.collector.event(started('root', 'overflow'));
  await f.collector.event(started('root', 'm0'));
  const call = invocation('root', 'm0');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [base]);
  assert.equal(calls, 2048);
});

for (const [providerID, modelID, provisional, generated, changing, competing, nativeID, deployed] of [
  ['openai', 'ordinary-fixture', false, false, false], ['claude-agent', 'claude-agent-fixture', true, false, false],
  ['openai', 'generated-fixture', false, true, false], ['openai', 'changing-fixture', false, false, true],
  ['openai', 'ancestor-competitor-fixture', false, false, false, true],
  ...['agent-engineer', 'special-builder'].flatMap(id => [
    ['openai', `prepared-${id}`, false, false, false, false, id],
    ['claude-agent', `prepared-claude-${id}`, true, false, false, false, id],
  ]),
  ...['agent-engineer', 'special-builder'].flatMap(id => [
    ['openai', `deployed-${id}`, false, false, false, false, id, true],
    ['claude-agent', `deployed-claude-${id}`, true, false, false, false, id, true],
  ]),
]) {
  test(`public native setup to unmodified oc-commit ${changing || competing ? 'omits unverified source' : 'emits source trailers'}: ${modelID}`, async t => {
    const f = await fixture(t);
    const harness = await actualWrapperHarness(f.temporary, t);
    if (!harness) return;
    const saved = {};
    for (const [name, value] of Object.entries(harness.env)) { saved[name] = process.env[name]; process.env[name] = value; }
    for (const name of ['OPENCODE_CONFIG', 'OPENCODE_CONFIG_DIR', 'OPENCODE_CONFIG_CONTENT', 'AI_ATTESTATION_JSON',
      'AI_ATTESTATION_PLAN_RECEIPT', 'AI_ATTESTATION_PLAN_ISSUE']) { saved[name] = process.env[name]; delete process.env[name]; }
    t.after(() => { for (const [name, value] of Object.entries(saved)) {
      if (value === undefined) delete process.env[name]; else process.env[name] = value;
    } });
    await fs.mkdir(path.join(harness.env.XDG_CONFIG_HOME, 'opencode'), { recursive: true });
    const config = await fs.realpath(path.join(harness.env.XDG_CONFIG_HOME, 'opencode'));
    const packageRoot = new URL('../../../private_dot_config/opencode/', import.meta.url);
    for (const name of ['compat/agent-attestation/server.js', 'compat/agent-attestation/package.json',
      'compat/agent-attestation/collector.mjs', 'compat/agent-attestation/capture.mjs',
      'compat/agent-attestation/sources.mjs',
      'attestation/approvals.mjs', 'attestation/shared/records.mjs', 'attestation/shared/storage.mjs',
      'attestation/shared/commands.mjs', 'attestation/shared/process.mjs']) {
      const target = path.join(config, name);
      await fs.mkdir(path.dirname(target), { recursive: true });
      await fs.copyFile(new URL(name, packageRoot), target);
    }
    await fs.mkdir(path.join(harness.repository, '.opencode', 'agents'), { recursive: true });
    const agentID = nativeID ?? 'build';
    const sourceOwner = path.join(await fs.realpath(f.temporary), 'source-owner');
    const prepared = deployed ? await stageDeployedSources(sourceOwner, config)
      : nativeID ? await stagePreparedIntake(harness.repository) : undefined;
    if (nativeID && !deployed) process.env.OPENCODE_CONFIG_DIR = path.join(harness.repository, preparedBoundary, 'config-root');
    if (deployed) {
      assert.ok(prepared.wrappers.every(wrapper => wrapper.actual), 'actual managed source wrappers are present and byte-checked');
      const cases = ['agent-engineer', 'special-builder'].map(id =>
        `${shellQuote(path.join(config, 'agent', `${id}.md`))}) printf '%s\\n' ${shellQuote(path.join(sourceOwner, 'private_dot_config/opencode/agent', `${id}.md.tmpl`))} ;;`).join('\n');
      await fs.writeFile(path.join(path.dirname(harness.wrapper), 'chezmoi'),
        `#!/bin/bash\n[[ "$1" == source-path ]] || exit 1\nif [[ "$#" == 1 ]]; then printf '%s\\n' ${shellQuote(sourceOwner)}; else case "$2" in\n${cases}\n*) exit 1 ;;\nesac; fi\n`, { mode: 0o700 });
    }
    const raw = nativeID ? await fs.readFile(deployed ? path.join(config, 'agent', `${agentID}.md`)
      : path.join(process.env.OPENCODE_CONFIG_DIR, 'agents', `${agentID}.md`), 'utf8')
      : `---\r\ndescription: synthetic fixture\r\nmode: primary\r\n---\r\n${generated ? '<!-- Generated by agentic-tooling -->\r\n' : ''}Synthetic primary definition.\r\n`;
    const body = markdownBody(raw);
    assert.ok(body);
    if (!nativeID) await fs.writeFile(path.join(harness.repository, '.opencode', 'agents', 'build.md'), raw);
    const mapped = prepared?.map.files.find(row => row.source === `agents/${agentID}.yaml`);
    const expected = nativeID ? { sourceDefinition: mapped.source, sourceDigest: mapped.sourceDigest }
      : generated ? { sourceDefinition: 'agents/canonical.yaml', sourceDigest: digest('synthetic canonical YAML') }
      : { sourceDefinition: '.opencode/agents/build.md', sourceDigest: digest(raw) };
    if (generated) {
      await fs.mkdir(path.join(harness.repository, '.agentic-tooling'));
      await fs.writeFile(path.join(harness.repository, '.agentic-tooling', 'generated-manifest.json'), JSON.stringify({
        schemaVersion: 1, files: [{ path: '.opencode/agents/build.md', kind: 'agent',
          source: expected.sourceDefinition, sourceDigest: expected.sourceDigest, digest: digest(raw) }],
      }));
    }
    const native = subscriptionContext();
    if (deployed) native.ctx.app.version = '2.7.0';
    native.ctx.location = { directory: harness.repository };
    native.ctx.options = { enabled: true, handoffMode: 'command', dialect: 'bash' };
    if (prepared) {
      Object.assign(native.ctx.options, prepared.artifact, { enabled: true });
      assert.deepEqual(Object.fromEntries(Object.keys(prepared.artifact).map(key => [key, native.ctx.options[key]])),
        { ...prepared.artifact, enabled: true });
    }
    native.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, location: native.ctx.location });
    let lookups = 0;
    let effectiveBody = body.trim();
    native.ctx.agent = { get: async (input, options) => {
      lookups++;
      assert.deepEqual(input, { agentID, location: native.ctx.location });
      assert.ok(options.signal instanceof AbortSignal);
      return { location: native.ctx.location, data: { id: agentID,
        system: changing && lookups > 1 ? 'Changed during lookup' : effectiveBody, mode: 'primary' } };
    } };
    const ancestor = path.dirname(await fs.realpath(f.temporary));
    const ancestorConfig = path.join(ancestor, 'opencode.jsonc');
    const competitor = path.join(ancestor, '.opencode', 'agents', 'build.md');
    const entries = new Map([[ancestorConfig, JSON.stringify({
      provider: { synthetic: { options: { apiKey: '{env:SYNTHETIC_ONLY}' } } },
      agents: { unrelated: { system: '{file:DO-NOT-READ.md}' } },
    })]]);
    if (competing) {
      entries.set(path.join(ancestor, '.opencode'), { type: 'directory' });
      entries.set(path.dirname(competitor), { type: 'directory' });
      entries.set(competitor, raw);
    }
    const ancestry = await sourceAncestryFixture(f.temporary, { entries });
    for (const [operation, implementation] of Object.entries(ancestry.io)) t.mock.method(fs, operation, implementation);
    const installed = (await import(pathToFileURL(path.join(config, 'compat/agent-attestation/server.js')).href)).default;
    const cleanup = await installed.setup(native.ctx);
    t.after(() => cleanup?.());
    const start = started();
    start.data.agent = agentID;
    start.location = native.ctx.location;
    start.data.model = { providerID, id: modelID };
    native.push(start);
    await new Promise(resolve => setImmediate(resolve));
    if (!provisional) {
      native.push({ ...ended(), location: native.ctx.location });
      const ledger = new Ledger('opencode', 'root', harness.repository, { root: path.join(stateRoot(harness.env), 'compat-v2') });
      await until(async () => (await ledger.records()).length === 1);
    }
    const call = invocation('root', provisional ? 'message' : 'not-current');
    call.agent = agentID;
    await native.hooks.get('execute.before')(call);
    assert.ok(lookups >= (competing ? 1 : 2), 'public effective registry observed, with recheck for supported sources');
    const participants = payload(call)?.participants;
    assert.equal(participants?.[0]?.sourceDigest, changing || competing ? undefined : expected.sourceDigest);
    assert.equal(participants[0].sourceDefinition, changing || competing ? undefined : expected.sourceDefinition);
    harness.execute(call.input.command);
    const message = harness.execute('git log -1 --format=%B');
    if (changing || competing) {
      assert.ok(message.includes(`AI-Participant: tool=opencode; agent=build; model=${providerID}/${modelID}`));
      assert.equal(message.includes('Source-Definition:'), false);
      assert.equal(message.includes('Source-Digest:'), false);
    } else assert.ok(message.includes(`AI-Participant: tool=opencode; agent=${agentID}; model=${providerID}/${modelID}\nSource-Definition: ${expected.sourceDefinition}\nSource-Digest: ${expected.sourceDigest}`), message);
    if (generated) assert.notEqual(expected.sourceDigest, digest(raw));
    assert.equal(message.includes(harness.env.HOME), false);
    assert.equal(message.includes(body.trim()), false);
    await native.hooks.get('execute.after')({ ...call, status: 'success' });
    if (competing) {
      const originalLookups = lookups;
      entries.delete(competitor);
      native.push(start);
      await new Promise(resolve => setImmediate(resolve));
      const retry = invocation();
      await native.hooks.get('execute.before')(retry);
      assert.equal(lookups, originalLookups);
      assert.equal(payload(retry).participants[0].sourceDefinition, undefined);
      assert.equal(payload(retry).participants[0].sourceDigest, undefined);
      assert.ok(ancestry.trace.some(query => query.external && query.path === path.dirname(competitor) && query.operation === 'dir-read'));
    }
    if (modelID === 'ordinary-fixture') {
      const originalLookups = lookups;
      const nextRaw = raw.replace('Synthetic primary definition.', 'Synthetic replacement B.');
      await fs.writeFile(path.join(harness.repository, '.opencode', 'agents', 'build.md'), nextRaw);
      effectiveBody = 'Synthetic replacement B.';
      native.push(start);
      await new Promise(resolve => setImmediate(resolve));
      const replay = invocation();
      await native.hooks.get('execute.before')(replay);
      assert.equal(lookups, originalLookups);
      assert.deepEqual(payload(replay).participants.map(p => p.sourceDigest), [digest(raw)]);
      const next = started('root', 'new-definition');
      next.location = native.ctx.location;
      next.data.model = { providerID, id: modelID };
      native.push(next);
      native.push({ ...ended('root', 'new-definition'), location: native.ctx.location });
      const ledger = new Ledger('opencode', 'root', harness.repository, { root: path.join(stateRoot(harness.env), 'compat-v2') });
      await until(async () => (await ledger.records()).length === 2);
      const changed = invocation('root', 'not-current', 'next');
      await native.hooks.get('execute.before')(changed);
      assert.equal(lookups, originalLookups + 2);
      assert.deepEqual(payload(changed).participants.map(p => p.sourceDigest).sort(), [digest(raw), digest(nextRaw)].sort());
      await fs.writeFile(path.join(harness.repository, 'fixture.txt'), 'synthetic second commit\n');
      harness.execute('git add fixture.txt');
      harness.execute(changed.input.command);
      const nextMessage = harness.execute('git log -1 --format=%B');
      for (const sourceDigest of [digest(raw), digest(nextRaw)]) {
        assert.ok(nextMessage.includes(`Source-Definition: .opencode/agents/build.md\nSource-Digest: ${sourceDigest}`));
      }
    }
    assertAncestryIsolation(ancestry);
    assert.ok(ancestry.trace.some(query => query.external && query.path === ancestorConfig && query.operation === 'read'));
    assert.equal(ancestry.trace.some(query => query.path.includes('DO-NOT-READ.md')), false);
  });
}
