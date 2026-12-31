import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createSourceResolver, markdownBody } from '../../../private_dot_config/opencode/compat/agent-attestation/sources.mjs';
import { createCollector } from '../../../private_dot_config/opencode/compat/agent-attestation/collector.mjs';
import plugin from '../../../private_dot_config/opencode/compat/agent-attestation/server.js';
import { digest } from '../../../private_dot_config/opencode/attestation/shared/records.mjs';
import { stagePreparedIntake, preparedBoundary as B, sourceAncestryFixture, denyNetwork,
  started, ended, invocation, payload, preparedOptionsArtifact } from './attestation-v2-fixture.mjs';

denyNetwork();

async function fixture(t, agentID = 'agent-engineer') {
  const temporary = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'prepared-sources-')));
  t.after(() => fs.rm(temporary, { recursive: true, force: true }));
  const worktree = path.join(temporary, 'worktree');
  const prepared = await stagePreparedIntake(worktree);
  const configDirectory = path.join(worktree, B, 'config-root');
  const file = path.join(configDirectory, 'agents', `${agentID}.md`);
  const raw = await fs.readFile(file, 'utf8');
  const state = { system: markdownBody(raw) };
  assert.ok(state.system);
  const ctx = { options: { handoffMode: 'command', dialect: 'bash', ...prepared.artifact, enabled: true },
    location: { directory: worktree }, agent: { get: async () => ({ location: ctx.location, data: { id: agentID, system: state.system } }) },
    session: { get: async ({ sessionID }) => ({ id: sessionID, location: ctx.location }) } };
  const ancestry = await sourceAncestryFixture(temporary);
  const execute = async (command, args) => {
    assert.equal(command, 'git'); assert.deepEqual(args, ['rev-parse', '--show-toplevel']); return worktree;
  };
  const options = { io: ancestry.io, execute, env: {}, configDirectory };
  const mapFile = path.join(worktree, prepared.options.path);
  const intakeFile = path.join(worktree, B, 'metadata/intake.json');
  const manifestFile = path.join(worktree, B, 'metadata/preparation-manifest.json');
  const expected = prepared.map.files.find(row => row.path.endsWith(`/agents/${agentID}.md`));
  const rehash = async () => {
    prepared.map.intake.sha256 = digest(await fs.readFile(intakeFile)).slice(7);
    await fs.writeFile(mapFile, JSON.stringify(prepared.map));
    ctx.options.preparedSources.sha256 = digest(await fs.readFile(mapFile)).slice(7);
  };
  t.after(() => {
    assert.deepEqual(ancestry.delegated.filter(query => query.external), []);
    assert.equal(ancestry.trace.some(query => query.external && /\.agentic-tooling|\.claude|\.agents/.test(query.path)), false);
  });
  return { temporary, worktree, prepared, configDirectory, file, raw, state, ctx, options, mapFile, intakeFile, manifestFile,
    rehash, expected: { sourceDefinition: expected.source, sourceDigest: expected.sourceDigest },
    resolve: extra => createSourceResolver(ctx, { ...options, ...extra }).resolve(agentID) };
}

for (const id of ['agent-engineer', 'special-builder']) {
  test(`native emitted ${id} frontmatter preserves its exact body`, async () => {
    const raw = await fs.readFile(new URL(`../../../${B}config-root/agents/${id}.md`, import.meta.url), 'utf8');
    assert.equal(markdownBody(raw), raw.slice(raw.indexOf('\n---\n') + 5).trim());
  });
  test(`exact native ${id} permission sequence and pinned map retain canonical lineage`, async t => {
    const f = await fixture(t, id);
    assert.deepEqual(await f.resolve(), f.expected);
    assert.notEqual(f.expected.sourceDigest, digest(f.raw));
  });
}

for (const different of [false, true]) {
  test(`managed native loaded/source bytes ${different ? 'mismatch omits both fields' : 'retain exact prepared ownership'}`, async t => {
    const f = await fixture(t);
    const global = path.join(f.temporary, 'global');
    await fs.mkdir(path.join(global, 'agents'), { recursive: true });
    await fs.writeFile(path.join(global, 'agents/agent-engineer.md'), f.raw + (different ? '\n' : ''));
    const execute = async (command, args) => {
      if (command === 'git') return f.worktree;
      assert.equal(command, 'chezmoi');
      assert.equal(args[0], 'source-path');
      return args.length === 1 ? f.worktree : f.file;
    };
    assert.deepEqual(await f.resolve({ execute, configDirectory: global }), different ? {} : f.expected);
  });
}

const mutations = {
  'absent option': async f => { delete f.ctx.options.preparedSources; },
  'absent mapping': async f => { await fs.unlink(f.mapFile); },
  'wrong pin': async f => { f.ctx.options.preparedSources.sha256 = '0'.repeat(64); },
  'uppercase pin': async f => { f.ctx.options.preparedSources.sha256 = 'A'.repeat(64); },
  'absolute path': async f => { f.ctx.options.preparedSources.path = f.mapFile; },
  'traversal path': async f => { f.ctx.options.preparedSources.path = B + 'metadata/../metadata/source-map.json'; },
  'URL path': async f => { f.ctx.options.preparedSources.path = 'file://' + f.mapFile; },
  'environment path': async f => { f.ctx.options.preparedSources.path = '${ROOT}/' + B + 'metadata/source-map.json'; },
  'extra option': async f => { f.ctx.options.preparedSources.body = f.state.system; },
  'doubled option': async f => { f.ctx.options.preparedSources = [f.ctx.options.preparedSources, f.ctx.options.preparedSources]; },
  'duplicate map row': async f => { f.prepared.map.files[1] = f.prepared.map.files[0]; await f.rehash(); },
  'wrong source': async f => { f.prepared.map.files[0].source = 'agents/build.yaml'; await f.rehash(); },
  'wrong destination': async f => { f.prepared.map.files[0].path = '.opencode/agents/agent-engineer.md'; await f.rehash(); },
  'wrong owner delivery': async f => { f.prepared.map.ownerDeliveryCommit = '0'.repeat(40); await f.rehash(); },
  'wrong reference': async f => { f.prepared.map.reference.commit = f.prepared.map.ownerDeliveryCommit; await f.rehash(); },
  'wrong manifest pin': async f => { f.prepared.map.ownerManifest.sha256 = '0'.repeat(64); await f.rehash(); },
  'duplicate JSON key': async f => {
    await fs.writeFile(f.mapFile, JSON.stringify(f.prepared.map).replace('"schemaVersion":1', '"schemaVersion":1,"schemaVersion":1'));
    f.ctx.options.preparedSources.sha256 = digest(await fs.readFile(f.mapFile)).slice(7);
  },
  'duplicate intake row': async f => {
    const intake = JSON.parse(await fs.readFile(f.intakeFile)); intake.files[1] = intake.files[0];
    await fs.writeFile(f.intakeFile, JSON.stringify(intake)); await f.rehash();
  },
  'intake owner mismatch': async f => {
    const intake = JSON.parse(await fs.readFile(f.intakeFile)); intake.owner.generatorCommit = intake.owner.deliveryCommit;
    await fs.writeFile(f.intakeFile, JSON.stringify(intake)); await f.rehash();
  },
  'effective body mismatch': async f => { f.state.system += '\nchanged'; },
  'payload tamper': async f => { await fs.appendFile(f.file, '\nchanged'); f.state.system = markdownBody(await fs.readFile(f.file, 'utf8')); },
  'coordinated metadata and payload tamper': async f => {
    await fs.appendFile(f.file, '\nchanged'); f.state.system = markdownBody(await fs.readFile(f.file, 'utf8'));
    const mapRow = f.prepared.map.files.find(row => row.source === f.expected.sourceDefinition);
    mapRow.digest = digest(await fs.readFile(f.file));
    const intake = JSON.parse(await fs.readFile(f.intakeFile));
    intake.files.find(row => row.path === mapRow.path).digest = mapRow.digest;
    await fs.writeFile(f.intakeFile, JSON.stringify(intake));
    const manifest = JSON.parse(await fs.readFile(f.manifestFile));
    manifest.outputs.find(row => row.path === mapRow.outputPath).digest = mapRow.digest.slice(7);
    await fs.writeFile(f.manifestFile, JSON.stringify(manifest)); await f.rehash();
  },
  'old manifest conflicts': async f => {
    await fs.mkdir(path.join(f.worktree, '.agentic-tooling'));
    await fs.writeFile(path.join(f.worktree, '.agentic-tooling/generated-manifest.json'), JSON.stringify({ schemaVersion: 1,
      files: [{ path: B + 'config-root/agents/agent-engineer.md', kind: 'agent', source: f.expected.sourceDefinition, sourceDigest: f.expected.sourceDigest }] }));
  },
  'map symlink': async f => {
    const target = path.join(f.temporary, 'map.json'); await fs.rename(f.mapFile, target); await fs.symlink(target, f.mapFile);
  },
  'manifest symlink': async f => {
    const target = path.join(f.temporary, 'manifest.json'); await fs.rename(f.manifestFile, target); await fs.symlink(target, f.manifestFile);
  },
  'intake symlink': async f => {
    const target = path.join(f.temporary, 'intake.json'); await fs.rename(f.intakeFile, target); await fs.symlink(target, f.intakeFile);
  },
  'oversized mapping': async f => { await fs.writeFile(f.mapFile, ' '.repeat(4 * 1024 * 1024 + 1)); },
  'map body injection': async f => { f.prepared.map.body = f.state.system; await f.rehash(); },
  'partial intake': async f => {
    const intake = JSON.parse(await fs.readFile(f.intakeFile)); intake.files.pop();
    await fs.writeFile(f.intakeFile, JSON.stringify(intake)); await f.rehash();
  },
  'unadopted intake row': async f => {
    const intake = JSON.parse(await fs.readFile(f.intakeFile)); intake.files.find(row => row.kind === 'skill').path = B + 'config-root/skills/unadopted/SKILL.md';
    await fs.writeFile(f.intakeFile, JSON.stringify(intake)); await f.rehash();
  },
};

for (const [name, mutate] of Object.entries(mutations)) {
  test(`native mapping fails closed without raw fallback: ${name}`, async t => {
    const f = await fixture(t); await mutate(f); assert.deepEqual(await f.resolve(), {});
  });
}

for (const [name, change] of [
  ['identity override', raw => raw.replace('description:', 'name: agent-engineer\ndescription:')],
  ['body override', raw => raw.replace('description:', 'system: override\ndescription:')],
  ['duplicate top key', raw => raw.replace('mode: primary', 'mode: primary\nmode: primary')],
  ['duplicate permission key', raw => raw.replace('    effect: allow', '    effect: allow\n    effect: allow')],
  ['unsupported sequence key', raw => raw.replace('  - action: edit', '  - tool: edit')],
  ['malformed indentation', raw => raw.replace('    resource:', '   resource:')],
  ['unsupported YAML anchor', raw => raw.replace('permissions:', 'permissions: &policy')],
  ['unsupported resource expression', raw => raw.replace('resource: "*"', 'resource: ["*"]')],
]) {
  test(`native emitted-subset parser rejects ${name}`, async () => {
    const raw = await fs.readFile(new URL(`../../../${B}config-root/agents/agent-engineer.md`, import.meta.url), 'utf8');
    assert.equal(markdownBody(change(raw)), undefined);
  });
}

for (const target of ['mapFile', 'intakeFile', 'manifestFile']) {
  test(`consulted ${target} mutation is rejected at final recheck`, async t => {
    const f = await fixture(t);
    let opens = 0;
    const io = { ...f.options.io, open: async (file, flags) => {
      if (file === f[target] && ++opens === 2) await fs.appendFile(file, ' ');
      return f.options.io.open(file, flags);
    } };
    assert.deepEqual(await f.resolve({ io }), {}); assert.equal(opens, 2);
  });
}

test('disabled setup never consults prepared-source options or source capabilities', async () => {
  assert.equal(await plugin.setup({ app: { version: '2.4.5' }, options: { enabled: false,
    get preparedSources() { assert.fail('disabled option lookup'); } },
    get agent() { assert.fail('disabled agent lookup'); }, get event() { assert.fail('disabled registration'); } }), undefined);
});

test('unchanged shipped disabled artifact performs no I/O, hook registration or state creation', async t => {
  const options = await preparedOptionsArtifact();
  assert.deepEqual(Object.keys(options).sort(), ['enabled', 'preparedSources']);
  assert.equal(options.enabled, false);
  const before = structuredClone(options);
  const operations = [];
  for (const name of Object.keys(fs).filter(name => typeof fs[name] === 'function')) {
    t.mock.method(fs, name, () => { operations.push(name); assert.fail(`disabled filesystem operation: ${name}`); });
  }
  const context = { app: { version: '2.4.5' }, options };
  for (const name of ['agent', 'event', 'tool', 'session', 'location']) {
    Object.defineProperty(context, name, { get() { operations.push(name); assert.fail(`disabled context operation: ${name}`); } });
  }
  assert.equal(await plugin.setup(context), undefined);
  assert.deepEqual(options, before);
  assert.deepEqual(operations, []);
});

test('mapping growth between opened stat and read is bounded and unavailable', async t => {
  const f = await fixture(t);
  let changed = false;
  const io = { ...f.options.io, open: async (file, flags) => {
    const handle = await f.options.io.open(file, flags);
    if (file !== f.mapFile) return handle;
    return { stat: () => handle.stat(), close: () => handle.close(), read: async (...args) => {
      if (!changed) { changed = true; await fs.appendFile(file, ' '); }
      return handle.read(...args);
    } };
  } };
  assert.deepEqual(await f.resolve({ io }), {}); assert.equal(changed, true);
});

test('source-only failure keeps participation, freezes omission and recovers only on a new ID', async t => {
  const f = await fixture(t);
  const pin = f.ctx.options.preparedSources.sha256;
  f.ctx.options.preparedSources.sha256 = '0'.repeat(64);
  const collector = createCollector(f.ctx, { ...f.options, root: path.join(f.temporary, 'state'), receiptRoot: path.join(f.temporary, 'prior'), warn() {} });
  t.after(() => collector.dispose());
  const start = started('root', 'first', 'agent-engineer'); start.location = f.ctx.location;
  await collector.event(start);
  await collector.event({ ...ended('root', 'first'), location: f.ctx.location });
  f.ctx.options.preparedSources.sha256 = pin;
  await collector.event(start);
  const frozen = invocation('root', 'first'); frozen.agent = 'agent-engineer'; await collector.before(frozen);
  assert.deepEqual(payload(frozen).participants, [{ tool: 'opencode', agent: 'agent-engineer', model: 'fixture/model' }]);
  const next = started('root', 'next', 'agent-engineer'); next.location = f.ctx.location;
  await collector.event(next);
  const recovered = invocation('root', 'next'); recovered.agent = 'agent-engineer'; await collector.before(recovered);
  assert.ok(payload(recovered).participants.some(row => row.sourceDigest === f.expected.sourceDigest));
});
