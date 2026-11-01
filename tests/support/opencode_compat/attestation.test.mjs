import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import attestation from '../../../private_dot_config/opencode/compat/agent-attestation/server.js';
import { blockers, createCollector, diagnostics, literalInvocation } from '../../../private_dot_config/opencode/compat/agent-attestation/collector.mjs';
import { Ledger, atomicJson, stateRoot } from '../../../private_dot_config/opencode/attestation/shared/storage.mjs';
import { key } from '../../../private_dot_config/opencode/attestation/shared/records.mjs';
import { denyNetwork, fixture, started, ended, invocation, payload, location, subscriptionContext, shellQuote, wrapperHarness } from './attestation-v2-fixture.mjs';

denyNetwork();

test('inactive package and v1 entry register nothing or resolve no credentials', async () => {
  assert.equal(attestation.id, 'dotfiles-agent-attestation-compat');
  assert.deepEqual(await attestation.server(), {});
  const manifest = JSON.parse(await fs.readFile(new URL('../../../private_dot_config/opencode/compat/agent-attestation/package.json', import.meta.url)));
  assert.equal(manifest.main, 'server.js');
  assert.equal(manifest.dependencies, undefined);
  for (const [version, enabled] of [['1.18.33', true], ['2.0.28', false], ['not-semver', true]]) {
    await attestation.setup({ app: { version }, options: { enabled }, event: { subscribe() { assert.fail('inactive'); } } });
  }
});

test('setup uses native iterator and tool hooks, never registers attribution or receipt producer, disposes', async () => {
  const f = subscriptionContext();
  const cleanup = await attestation.setup(f.ctx);
  assert.deepEqual([...f.hooks.keys()], ['execute.before', 'execute.after']);
  f.push(started());
  await new Promise(resolve => setImmediate(resolve));
  await cleanup();
  await cleanup();
  assert.equal(f.signal.aborted, true);
  assert.deepEqual(f.disposed, ['execute.after', 'execute.before']);
  f.push(ended());
});

test('major plus public capabilities gate setup and partial registrations are released', async () => {
  for (const capability of ['event', 'session', 'tool', 'location']) {
    const f = subscriptionContext();
    delete f.ctx[capability];
    assert.equal(await attestation.setup(f.ctx), undefined);
    assert.equal(f.hooks.size, 0);
  }
  const f = subscriptionContext();
  f.ctx.app.version = '3.0.0';
  const cleanup = await attestation.setup(f.ctx);
  assert.equal(typeof cleanup, 'function');
  await cleanup();
  let released = 0;
  const broken = subscriptionContext();
  broken.ctx.tool.hook = async name => {
    if (name === 'execute.after') throw new Error('synthetic private registration error');
    return { dispose() { released++; } };
  };
  assert.equal(await attestation.setup(broken.ctx), undefined);
  assert.equal(released, 1);
});

test('stream failure or end stops collection and cannot revive source or participation admission', async () => {
  for (const finish of ['fail', 'finish']) {
    const f = subscriptionContext();
    f.ctx.options = { enabled: true, handoffMode: 'command', dialect: 'bash' };
    const cleanup = await attestation.setup(f.ctx);
    f.push(started());
    await new Promise(resolve => setImmediate(resolve));
    f[finish]();
    await new Promise(resolve => setImmediate(resolve));
    f.push(started('root', 'later'));
    const call = invocation();
    const command = call.input.command;
    await f.hooks.get('execute.before')(call);
    assert.equal(call.input.command, command);
    await cleanup();
    assert.equal(f.signal.aborted, true);
  }
});

test('fixed diagnostics deduplicate and reject arbitrary private data', () => {
  const logs = [];
  const warn = diagnostics(value => logs.push(value));
  for (let i = 0; i < 50; i++) warn('live-history-only');
  warn('/private/secret synthetic-token');
  assert.deepEqual(logs, ['[dotfiles-agent-attestation-compat] live-history-only']);
  assert.doesNotThrow(() => diagnostics(() => { throw new Error('sink'); })('collection-unavailable'));
  for (const code of ['source-unavailable', 'source-capability-unavailable']) warn(code);
  assert.deepEqual(logs.slice(1), ['[dotfiles-agent-attestation-compat] source-unavailable',
    '[dotfiles-agent-attestation-compat] source-capability-unavailable']);
});

test('started alone is invocation-local, exact owning message only; denied or cancelled attempts persist nothing', async t => {
  const f = await fixture(t);
  await f.collector.event(started());
  const current = invocation();
  await f.collector.before(current);
  assert.deepEqual(payload(current).participants, [{ tool: 'opencode', agent: 'build', model: 'fixture/model' }]);
  assert.equal(current.input.description, 'synthetic fixture');
  assert.equal(current.input.timeout, 1000);
  const wrong = invocation('root', 'other', 'other');
  await f.collector.before(wrong);
  assert.deepEqual(payload(wrong).participants, [{ tool: 'opencode' }]);
  f.collector.after({ ...current, status: 'error', error: { message: 'denied' } });
  assert.deepEqual(await new Ledger('opencode', 'root', location.directory, { root: f.root }).records(), []);
  f.restart();
  const next = invocation();
  await f.collector.before(next);
  assert.deepEqual(payload(next).participants, [{ tool: 'opencode' }]);
});

test('positive completed output or reasoning survives restart in isolated v2 state', async t => {
  const f = await fixture(t);
  await f.collector.event(started('root', 'one', 'plan', 'planner'));
  await f.collector.event(ended('root', 'one', 0, 3));
  await f.collector.event(started('root', 'two', 'build', 'builder'));
  await f.collector.event(ended('root', 'two', 2));
  f.restart();
  const call = invocation('root', 'unknown');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants.map(p => [p.agent, p.model]), [['plan', 'fixture/planner'], ['build', 'fixture/builder']]);
  assert.deepEqual(await fs.readdir(f.temporary), ['v2']);
  assert.equal(JSON.stringify(payload(call)).includes(f.temporary), false);
});

test('default state derives from injected HOME/XDG under compat-v2 without migrating a v1 ledger', async t => {
  const f = await fixture(t);
  const env = { HOME: f.temporary, XDG_STATE_HOME: f.temporary, LOCALAPPDATA: f.temporary };
  const base = stateRoot(env);
  const v1 = new Ledger('opencode', 'root', location.directory, { root: base });
  await v1.record('v1-only', { tool: 'opencode', agent: 'plan', model: 'fixture/v1' });
  const collector = createCollector(f.ctx, { env });
  t.after(() => collector.dispose());
  await collector.event(started('root', 'v2', 'build', 'v2'));
  await collector.event(ended('root', 'v2'));
  const call = invocation('root', 'unknown');
  await collector.before(call);
  assert.deepEqual(payload(call).participants.map(p => p.model), ['fixture/v2']);
  assert.deepEqual((await v1.records()).map(p => p.model), ['fixture/v1']);
  assert.deepEqual(env, { HOME: f.temporary, XDG_STATE_HOME: f.temporary, LOCALAPPDATA: f.temporary });
  assert.ok((await fs.readdir(base)).includes('compat-v2'));
});

test('observed Plan descendant joins verified root; unrelated planner is omitted', async t => {
  const f = await fixture(t);
  f.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, parentID: sessionID === 'child' ? 'root' : undefined,
    location: { directory: location.directory } });
  for (const session of ['child', 'unrelated']) {
    await f.collector.event(started(session, session, 'plan', session));
    await f.collector.event(ended(session, session));
  }
  const call = invocation('root', 'current');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants.map(p => p.model), ['fixture/child']);
});

test('zero output, missing fields, synthetic events, failed steps and cross-location events do not qualify', async t => {
  const f = await fixture(t);
  await f.collector.event(ended('root', 'unobserved'));
  for (const agent of ['title', 'summary', 'compaction']) {
    await f.collector.event(started('root', agent, agent));
    await f.collector.event(ended('root', agent));
  }
  for (const [id, output, reasoning] of [['zero', 0, 0], ['nan', NaN, 0], ['negative', -1, -1]]) {
    await f.collector.event(started('root', id));
    await f.collector.event(ended('root', id, output, reasoning));
  }
  const missing = started('root', 'missing');
  delete missing.data.model;
  await f.collector.event(missing);
  await f.collector.event(ended('root', 'missing'));
  await f.collector.event({ ...started('root', 'foreign'), location: { ...location, directory: '/other' } });
  await f.collector.event(ended('root', 'foreign'));
  await f.collector.event(started('root', 'failed'));
  await f.collector.event({ ...ended('root', 'failed'), type: 'session.step.failed' });
  await f.collector.event({ ...started('root', 'synthetic'), type: 'session.synthetic' });
  const call = invocation('root', 'unknown');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [{ tool: 'opencode' }]);
});

test('wrong parents, cycles, foreign roots and depth limits fail open without command changes', async t => {
  const f = await fixture(t);
  for (const get of [
    async () => ({ id: 'wrong', location }),
    async ({ sessionID }) => ({ id: sessionID, parentID: sessionID, location }),
    async ({ sessionID }) => ({ id: sessionID, parentID: `${sessionID}x`, location }),
    async ({ sessionID }) => ({ id: sessionID, location: { directory: '/other' } }),
    async () => { throw new Error('synthetic private host error'); },
  ]) {
    f.ctx.session.get = get;
    const call = invocation();
    const command = call.input.command;
    await f.collector.before(call);
    assert.equal(call.input.command, command);
  }
  assert.equal(f.warnings.some(code => code.includes('private')), false);
});

test('same-directory foreign or unverified workspaces cannot persist or hand off at any ancestry hop', async t => {
  const f = await fixture(t);
  const owner = { ...location, workspaceID: 'owned-workspace' };
  f.ctx.location = owner;
  for (const wrongHop of ['child', 'root']) {
    for (const workspaceID of ['foreign-workspace', undefined]) {
      f.ctx.session.get = async ({ sessionID }) => ({ id: sessionID,
        parentID: sessionID === 'child' ? 'root' : undefined,
        location: { ...location, workspaceID: sessionID === wrongHop ? workspaceID : owner.workspaceID } });
      const collector = createCollector(f.ctx, f.deps);
      await collector.event({ ...started('child', 'm'), location: owner });
      await collector.event({ ...ended('child', 'm'), location: owner });
      const call = invocation('child', 'm');
      const command = call.input.command;
      await collector.before(call);
      assert.equal(call.input.command, command);
      collector.dispose();
      assert.deepEqual(await new Ledger('opencode', 'root', owner.directory, { root: f.root }).records(), []);
      assert.deepEqual(await new Ledger('opencode', 'child', owner.directory, { root: f.root }).records(), []);
    }
  }
  assert.ok(f.warnings.includes('parent-unavailable'));
});

test('a foreign workspace cannot read a previously persisted same-directory owner ledger', async t => {
  const f = await fixture(t);
  const owner = { ...location, workspaceID: 'owned-workspace' };
  const foreign = { ...location, workspaceID: 'foreign-workspace' };
  await new Ledger('opencode', 'root', location.directory, { root: f.root }).record('prior', {
    tool: 'opencode', agent: 'plan', model: 'fixture/owner',
  });
  f.ctx.location = owner;
  f.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, location: foreign });
  const collector = createCollector(f.ctx, f.deps);
  const call = invocation();
  const command = call.input.command;
  await collector.before(call);
  collector.dispose();
  assert.equal(call.input.command, command);
});

for (const cancellation of ['dispose', 'deadline']) {
  for (const phase of ['stat', 'prepared-temp']) {
    test(`persistence stalled at ${phase} cannot publish after ${cancellation}`, { timeout: 5000 }, async t => {
      const f = await fixture(t);
      let release, reached;
      const entered = new Promise(resolve => { reached = resolve; });
      const gate = new Promise(resolve => { release = resolve; });
      let settled;
      const completed = new Promise(resolve => { settled = resolve; });
      const io = {
        ...fs,
        async stat(...args) {
          try {
            if (phase === 'stat') { reached(); await gate; }
            return await fs.stat(...args);
          } finally { if (phase === 'stat') settled(); }
        },
        async writeFile(...args) {
          await fs.writeFile(...args);
          if (phase === 'prepared-temp') { reached(); await gate; }
        },
        async rm(...args) { try { return await fs.rm(...args); } finally { settled(); } },
      };
      const collector = createCollector(f.ctx, { ...f.deps, persistenceIO: io });
      t.after(() => collector.dispose());
      await collector.event(started());
      const operation = collector.event(ended());
      await entered;
      if (phase === 'prepared-temp') {
        const ledger = new Ledger('opencode', 'root', location.directory, { root: f.root });
        assert.equal((await fs.readdir(ledger.directory)).filter(file => file.endsWith('.tmp')).length, 1);
      }
      const keepalive = setTimeout(() => {}, 4000);
      t.after(() => clearTimeout(keepalive));
      if (cancellation === 'dispose') collector.dispose();
      await operation;
      const ledger = new Ledger('opencode', 'root', location.directory, { root: f.root });
      assert.deepEqual(await ledger.records(), []);
      release();
      await completed;
      await new Promise(resolve => setImmediate(resolve));
      assert.deepEqual(await ledger.records(), []);
      assert.deepEqual(await fs.readdir(ledger.directory).catch(() => []), []);
      if (cancellation === 'deadline') assert.ok(f.warnings.includes('collection-time-limit'));
    });
  }
}

test('publication has no asynchronous final-publish window and checks elapsed time before a delayed timer can fire', async t => {
  const f = await fixture(t);
  let now = 0;
  t.mock.method(performance, 'now', () => now);
  const io = {
    ...fs,
    async link() { assert.fail('asynchronous publication'); },
    async rename() { assert.fail('asynchronous publication'); },
    async writeFile(...args) { await fs.writeFile(...args); now = 2001; },
  };
  const collector = createCollector(f.ctx, { ...f.deps, persistenceIO: io });
  t.after(() => collector.dispose());
  await collector.event(started());
  await collector.event(ended());
  const ledger = new Ledger('opencode', 'root', location.directory, { root: f.root });
  assert.deepEqual(await ledger.records(), []);
  assert.deepEqual(await fs.readdir(ledger.directory), []);
  assert.ok(f.warnings.includes('collection-time-limit'));
  now = 0;
  io.writeFile = (...args) => fs.writeFile(...args);
  const successful = createCollector(f.ctx, { ...f.deps, persistenceIO: io });
  t.after(() => successful.dispose());
  await successful.event(started('root', 'successful'));
  await successful.event(ended('root', 'successful'));
  assert.equal((await ledger.records()).length, 1);
});

test('Bash handoff executes a disposable wrapper with literal arguments, file bodies and original exit status', { skip: process.platform === 'win32' }, async t => {
  const f = await fixture(t);
  const harness = await wrapperHarness(f.temporary);
  const file = path.join(f.temporary, 'message fixture.txt');
  const body = "Subject\n\n- Synthetic 'quote', $variable and `literal`\n";
  await fs.writeFile(file, body);
  const message = "Subject\n\n- Synthetic \"quote\", $variable; `literal`";
  for (const [command, args, expectedBody] of [
    [`oc-commit -m ${shellQuote(message)}`, ['-m', message], undefined],
    [`oc-commit -F ${shellQuote(file)}`, ['-F', file], body],
  ]) {
    for (const exit of [0, 23]) {
      const collector = createCollector(f.ctx, { ...f.deps, env: harness.env });
      await collector.event(started());
      const call = invocation('root', 'message', `c${exit}`, command);
      await collector.before(call);
      assert.notEqual(call.input.command, command);
      const result = harness.execute(call.input.command, { FIXTURE_EXIT: String(exit) });
      assert.equal(result.error, undefined);
      assert.equal(result.status, exit, result.stderr);
      const observation = JSON.parse(result.stdout);
      assert.deepEqual(observation.args, args);
      assert.equal(observation.body, expectedBody);
      assert.equal(observation.home, harness.env.HOME);
      assert.deepEqual(JSON.parse(observation.payload).participants, [{ tool: 'opencode', agent: 'build', model: 'fixture/model' }]);
      collector.dispose();
    }
  }
  assert.deepEqual(await new Ledger('opencode', 'root', location.directory, { root: f.root }).records(), []);
});

test('Bash execution preserves an explicit payload, and denial never executes the disposable wrapper', { skip: process.platform === 'win32' }, async t => {
  const f = await fixture(t);
  const harness = await wrapperHarness(f.temporary);
  const explicit = JSON.stringify({ schemaVersion: 1, participants: [{ tool: 'opencode', agent: "explicit's" }] });
  const collector = createCollector(f.ctx, { ...f.deps, env: { ...harness.env, AI_ATTESTATION_JSON: explicit } });
  const call = invocation();
  const command = call.input.command;
  await collector.before(call);
  assert.equal(call.input.command, command);
  const result = harness.execute(call.input.command, { AI_ATTESTATION_JSON: explicit });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).payload, explicit);
  collector.dispose();
  const assigned = invocation('root', 'message', 'assigned', `AI_ATTESTATION_JSON=${shellQuote(explicit)} oc-commit -m 'literal'`);
  const assignment = assigned.input.command;
  await f.collector.before(assigned);
  assert.equal(assigned.input.command, assignment);
  const assignedResult = harness.execute(assigned.input.command);
  assert.equal(assignedResult.status, 0, assignedResult.stderr);
  assert.equal(JSON.parse(assignedResult.stdout).payload, explicit);
  await fs.rm(harness.observed);
  await f.collector.event(started());
  const denied = invocation();
  await f.collector.before(denied);
  await f.collector.after({ ...denied, status: 'error', error: { message: 'denied' } });
  assert.equal(await fs.stat(harness.observed).catch(() => undefined), undefined);
  assert.deepEqual(await new Ledger('opencode', 'root', location.directory, { root: f.root }).records(), []);
});

test('current ownership arriving during verified parent lookup is isolated per concurrent invocation', async t => {
  const f = await fixture(t);
  const resolve = [];
  f.ctx.session.get = ({ sessionID }) => new Promise(done => resolve.push(() => done({ id: sessionID, location })));
  const calls = [invocation('first', 'a', 'same'), invocation('second', 'b', 'same')];
  const work = calls.map(call => f.collector.before(call));
  await new Promise(done => setImmediate(done));
  await f.collector.event(started('first', 'a', 'build', 'first'));
  await f.collector.event(started('second', 'b', 'build', 'second'));
  resolve.reverse().forEach(done => done());
  await Promise.all(work);
  assert.equal(payload(calls[0]).participants[0].model, 'fixture/first');
  assert.equal(payload(calls[1]).participants[0].model, 'fixture/second');
});

test('disposal ignores late parent resolution and pending attempts', async t => {
  const f = await fixture(t);
  let resolve;
  f.ctx.session.get = () => new Promise(done => { resolve = done; });
  const call = invocation();
  const command = call.input.command;
  const work = f.collector.before(call);
  await new Promise(done => setImmediate(done));
  f.collector.dispose();
  await work;
  resolve({ id: 'root', location });
  await new Promise(done => setImmediate(done));
  assert.equal(call.input.command, command);
});

test('tool completion during a pending lookup and explicit concurrent input edits cannot be overwritten', async t => {
  const f = await fixture(t);
  for (const edit of [call => f.collector.after({ ...call, status: 'error' }), call => { call.input.command = 'explicit replacement'; }]) {
    let resolve;
    f.ctx.session.get = () => new Promise(done => { resolve = done; });
    const call = invocation();
    const work = f.collector.before(call);
    await new Promise(done => setImmediate(done));
    edit(call);
    const command = call.input.command;
    resolve({ id: 'root', location });
    await work;
    assert.equal(call.input.command, command);
  }
});

test('duplicate starts and ends cannot replace producing model evidence or duplicate ledger records', async t => {
  const f = await fixture(t);
  await f.collector.event(started('root', 'one', 'plan', 'original'));
  await f.collector.event(started('root', 'one', 'build', 'different'));
  await Promise.all([f.collector.event(ended('root', 'one')), f.collector.event(ended('root', 'one'))]);
  const call = invocation('root', 'unobserved');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [{ tool: 'opencode', agent: 'plan', model: 'fixture/original' }]);
  assert.equal((await new Ledger('opencode', 'root', location.directory, { root: f.root }).records()).length, 1);
});

test('one total handoff deadline bounds a stalled lookup and ignores its late completion', { timeout: 4000 }, async t => {
  const f = await fixture(t);
  let resolve;
  f.ctx.session.get = () => new Promise(done => { resolve = done; });
  const call = invocation();
  const command = call.input.command;
  const keepalive = setTimeout(() => {}, 3500);
  t.after(() => clearTimeout(keepalive));
  const start = Date.now();
  await f.collector.before(call);
  assert.ok(Date.now() - start < 3000);
  resolve({ id: 'root', location });
  await new Promise(done => setImmediate(done));
  assert.equal(call.input.command, command);
  assert.ok(f.warnings.includes('collection-time-limit'));
});

test('128-call and 2048-snapshot bounds omit excess evidence rather than guessing', async t => {
  const f = await fixture(t);
  const resolve = [];
  f.ctx.session.get = ({ sessionID }) => new Promise(done => resolve.push(() => done({ id: sessionID, location })));
  const calls = Array.from({ length: 129 }, (_, index) => invocation('root', `m${index}`, `c${index}`));
  const work = calls.map(call => f.collector.before(call));
  await new Promise(done => setImmediate(done));
  assert.equal(resolve.length, 128);
  assert.equal(payload(calls[128]), undefined);
  f.collector.dispose();
  await Promise.all(work);
  resolve.forEach(done => done());
  f.restart();
  f.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, location });
  for (let i = 0; i < 2049; i++) await f.collector.event(started('root', `m${i}`, 'build', `model${i}`));
  const oldest = invocation('root', 'm0');
  const newest = invocation('root', 'm2048');
  await f.collector.before(oldest);
  await f.collector.before(newest);
  assert.deepEqual(payload(oldest).participants, [{ tool: 'opencode' }]);
  assert.equal(payload(newest).participants[0].model, 'fixture/model2048');
  assert.ok(f.warnings.includes('snapshot-limit'));
});

test('handoff requires explicit supported dialect and preserves explicit payload and unsafe commands', async t => {
  const f = await fixture(t);
  const unchanged = async call => { const command = call.input?.command; await f.collector.before(call); assert.equal(call.input?.command, command); };
  for (const command of ["oc-commit -m 'fixture' && other", 'oc-commit -m "$SECRET"', 'oc-commit -m *',
    'AI_ATTESTATION_JSON=explicit oc-commit', 'git commit', 'oc-commit -m x; other']) {
    await unchanged(invocation('root', 'm', 'c', command));
  }
  f.ctx.options.handoffMode = undefined;
  await unchanged(invocation());
  f.ctx.options.handoffMode = 'command';
  for (const dialect of [undefined, 'zsh', 'powershell']) { f.ctx.options.dialect = dialect; await unchanged(invocation()); }
  f.ctx.options.dialect = 'bash';
  const explicit = invocation(); explicit.input.env = { AI_ATTESTATION_JSON: 'explicit', OTHER: 'kept' };
  await unchanged(explicit);
  const powershell = invocation(); powershell.tool = 'powershell';
  await unchanged(powershell);
  const collector = createCollector(f.ctx, { ...f.deps, env: { AI_ATTESTATION_JSON: 'explicit' } });
  const ambient = invocation(); await collector.before(ambient); collector.dispose();
  assert.equal(payload(ambient), undefined);
});

test('strict literal handoff uses existing quoting and merge recognition with tool-only fallback', async t => {
  const f = await fixture(t);
  for (const command of ["command oc-commit -m 'a b'", "'/synthetic/bin/oc-commit' -m 'fixture'",
    "./assets/agent-wt-merge no-ff --actor opencode -m 'fixture'"]) {
    const call = invocation('root', 'unknown', 'c', command);
    await f.collector.before(call);
    assert.ok(call.input.command.endsWith(command));
    assert.deepEqual(payload(call).participants, [{ tool: 'opencode' }]);
  }
  assert.equal(literalInvocation('oc-commit -m "$bad"', 'bash'), undefined);
  assert.equal(literalInvocation("oc-commit -m 'fixture'", 'powershell'), undefined);
  assert.match(blockers.powershell, /exit-status/);
});

test('explicit valid prior receipt uses existing issue, Refs, branch and worktree checks', async t => {
  const f = await fixture(t);
  const owner = await fs.realpath(f.temporary);
  f.ctx.location = { directory: owner };
  const sessionID = 'prior-plan', callID = 'prior-submit', branch = 'fixture-branch';
  const id = key(JSON.stringify([sessionID, callID, owner, branch]));
  await atomicJson(path.join(f.receiptRoot, 'opencode', 'approvals', `${id}.json`), {
    version: 1, id, sessionID, callID, worktree: owner, branch,
    record: { tool: 'opencode', agent: 'plan', role: 'planner', model: 'fixture/prior' },
  });
  const env = { AI_ATTESTATION_PLAN_RECEIPT: id, AI_ATTESTATION_PLAN_ISSUE: 'dots-fixture' };
  const deps = { ...f.deps, env, execute: async (_, args) => args[0] === 'rev-parse' ? owner : branch };
  f.ctx.session.get = async ({ sessionID }) => ({ id: sessionID, location: { directory: owner } });
  for (const [command, selected] of [["oc-commit -m 'fixture Refs: dots-fixture'", true], ["oc-commit -m 'fixture'", false],
    ["oc-commit -m 'Refs: dots-fixture-other'", false]]) {
    const collector = createCollector(f.ctx, deps);
    const call = invocation('root', 'unknown', 'c', command);
    await collector.before(call); collector.dispose();
    assert.equal(payload(call).participants.some(p => p.model === 'fixture/prior'), selected);
  }
  const collector = createCollector(f.ctx, { ...deps, execute: async (_, args) => args[0] === 'rev-parse' ? owner : 'other-branch' });
  const call = invocation('root', 'unknown', 'c', "oc-commit -m 'Refs: dots-fixture'");
  await collector.before(call); collector.dispose();
  assert.deepEqual(payload(call).participants, [{ tool: 'opencode' }]);
  assert.deepEqual(await fs.readdir(path.join(f.receiptRoot, 'opencode', 'approvals')), [`${id}.json`]);
});

test('unqualified source mappings, prompt content and historical source pairs never enter live records', async t => {
  const f = await fixture(t);
  const start = started();
  start.data.sourceDefinition = 'agents/guessed.md';
  start.data.sourceDigest = `sha256:${'a'.repeat(64)}`;
  start.data.system = 'synthetic inline private prompt';
  start.data.prompt = 'synthetic historical prompt';
  await f.collector.event(start);
  await f.collector.event(ended());
  f.restart();
  const call = invocation('root', 'unknown');
  await f.collector.before(call);
  assert.deepEqual(payload(call).participants, [{ tool: 'opencode', agent: 'build', model: 'fixture/model' }]);
  assert.equal(JSON.stringify(payload(call)).includes('prompt'), false);
  assert.match(blockers.sourceDefinitions, /first live step observation.*earlier request/);
});

test('unwritable state and malformed events are fail-open; collector never calls shell hooks or mutates env', async t => {
  const f = await fixture(t);
  await f.collector.event(undefined);
  await f.collector.before(undefined);
  await f.collector.after(undefined);
  const invalid = invocation();
  Object.defineProperty(invalid, 'input', { get() { throw new Error('synthetic private input error'); } });
  await f.collector.before(invalid);
  await fs.writeFile(f.root, 'not-a-directory');
  const call = invocation(); const command = call.input.command;
  await f.collector.before(call);
  assert.ok(call.input.command === command || payload(call));
  await f.collector.event(started());
  await f.collector.event(ended());
  assert.ok(f.warnings.includes('collection-unavailable'));
  assert.deepEqual(f.deps.env, {});
});
