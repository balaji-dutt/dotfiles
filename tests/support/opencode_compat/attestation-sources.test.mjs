import test, { mock } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { createHash } from 'node:crypto';
import { createSourceResolver, parseJsonc, markdownBody } from '../../../private_dot_config/opencode/compat/agent-attestation/sources.mjs';
import { createSourceAncestryIO } from './source-ancestry-fixture.mjs';

mock.method(net.Socket.prototype, 'connect', () => { throw new Error('network-denied'); });
mock.method(globalThis, 'fetch', () => { throw new Error('network-denied'); });
const hash = bytes => `sha256:${createHash('sha256').update(bytes).digest('hex')}`;
const MIB = 1024 * 1024;

async function fixture(t) {
  const temporary = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'attestation-sources-')));
  t.after(() => fs.rm(temporary, { recursive: true, force: true }));
  const worktree = path.join(temporary, 'worktree'), global = path.join(temporary, 'home/.config/opencode');
  const sourceRoot = path.join(temporary, 'source');
  await Promise.all([worktree, global, sourceRoot].map(folder => fs.mkdir(folder, { recursive: true })));
  const state = { system: 'Synthetic primary definition.', agentID: 'reviewer', calls: [], commands: [], warnings: [] };
  const write = async (file, bytes) => {
    await fs.mkdir(path.dirname(file), { recursive: true });
    await fs.writeFile(file, bytes);
    return file;
  };
  const ctx = {
    location: { directory: worktree },
    agent: { async get(input, options) {
      assert.deepEqual(input, { agentID: state.agentID, location: { directory: ctx.location.directory } });
      assert.ok(options.signal instanceof AbortSignal);
      state.calls.push(input);
      return { location: { directory: ctx.location.directory }, data: { id: state.agentID, system: state.system } };
    } },
  };
  const execute = async (command, args, cwd) => {
    state.commands.push([command, args, cwd]);
    if (command === 'git') { assert.deepEqual(args, ['rev-parse', '--show-toplevel']); return worktree; }
    assert.equal(command, 'chezmoi');
    assert.equal(args[0], 'source-path');
    return args.length === 1 ? sourceRoot : path.join(sourceRoot, 'private_dot_config/opencode', path.relative(global, args[1]));
  };
  const env = { HOME: path.join(temporary, 'home'), USERPROFILE: path.join(temporary, 'home'), XDG_CONFIG_HOME: path.join(temporary, 'home/.config') };
  const options = { configDirectory: global, env, execute, warn: code => state.warnings.push(code) };
  const ancestry = new Map(), traces = [];
  const resolver = extra => {
    const facade = createSourceAncestryIO({ scratchRoots: [temporary], io: extra?.io ?? fs, entries: ancestry });
    traces.push(facade.trace);
    return createSourceResolver(ctx, { ...options, ...extra, io: facade.io });
  };
  t.after(() => {
    const externalAncestors = [];
    let current = path.dirname(temporary);
    while (true) {
      externalAncestors.push(current);
      if (path.dirname(current) === current) break;
      current = path.dirname(current);
    }
    for (const query of traces.flat().filter(query => query.external)) {
      const allowed = externalAncestors.some(ancestor => {
        const rel = path.relative(ancestor, query.path).split(path.sep).join('/');
        return rel === '' || /^(?:opencode\.jsonc?|\.opencode(?:\/(?:opencode\.jsonc?|(?:agent|agents|mode|modes)(?:\/.*)?))?)$/.test(rel);
      });
      assert.ok(allowed, `unexpected external query: ${query.operation} ${query.path}`);
      if (['open', 'read'].includes(query.operation)) assert.match(query.path, /(?:^|[\\/])opencode\.jsonc?$/);
    }
  });
  const managed = async (rel, bytes = state.system) => {
    const file = await write(path.join(global, rel), bytes);
    await write(path.join(sourceRoot, 'private_dot_config/opencode', rel), bytes);
    return file;
  };
  const config = (value, file = path.join(global, 'opencode.jsonc')) => write(file, typeof value === 'string' ? value : JSON.stringify(value));
  const project = (rel = '.opencode/agents/reviewer.md', bytes = state.system) => write(path.join(worktree, rel), bytes);
  return { temporary, worktree, global, sourceRoot, state, ctx, write, managed, config, project, resolver, env, ancestry, traces };
}

async function directorySymlinkAvailable(t, scratch) {
  const probe = await fs.mkdtemp(path.join(scratch, 'symlink-probe-'));
  const target = path.join(probe, 'target'), alias = path.join(probe, 'alias');
  const sentinel = 'Synthetic directory-symlink sentinel';
  try {
    await fs.mkdir(target);
    await fs.writeFile(path.join(target, 'sentinel.txt'), sentinel);
    const canonicalTarget = await fs.realpath(target);
    let operation = 'creation';
    try {
      await fs.symlink(target, alias, 'dir');
      operation = 'traversal';
      assert.equal(await fs.realpath(alias), canonicalTarget);
      assert.ok((await fs.stat(alias)).isDirectory());
      assert.equal(await fs.readFile(path.join(alias, 'sentinel.txt'), 'utf8'), sentinel);
      return true;
    } catch (error) {
      if (process.platform !== 'win32' || !['EPERM', 'EACCES', 'ENOTSUP', 'ENOSYS', 'UNKNOWN'].includes(error.code)) throw error;
      assert.ok((await fs.stat(target)).isDirectory());
      assert.equal(await fs.readFile(path.join(target, 'sentinel.txt'), 'utf8'), sentinel);
      t.skip(`not verified on windows: directory-symlink ${operation} unavailable (${error.code}; sshd/non-admin link capability)`);
      return false;
    }
  } finally { await fs.rm(probe, { recursive: true, force: true }); }
}

test('JSONC strings, escapes, comments and trailing commas preserve meaning', () => {
  const parsed = parseJsonc('{/* header */ "url":"https://x/a,}", "quote":"\\\"//", "list":[1,], // end\n}');
  assert.equal(parsed.url, 'https://x/a,}');
  assert.equal(parsed.quote, '"//');
  assert.deepEqual(parsed.list, [1]);
  for (const raw of ['{"a":1,"a":2}', '{"a":1/*', '{"a":,}', '[1,,]', '{"a":"x}', '{} trailing', '{"a":01}', '/*']) {
    assert.throws(() => parseJsonc(raw));
  }
});

for (const [section, field] of [['agents', 'system'], ['agent', 'prompt']]) {
  test(`managed global explicit ${section}.${field} uses exact public call shape`, async t => {
    const f = await fixture(t);
    const bytes = `\r\n${f.state.system}\r\n`;
    await f.managed('prompts/reviewer.md', bytes);
    await f.config(`{/* supported */ "${section}": {"reviewer": {"${field}": "{file:prompts/reviewer.md}",},},}`);
    assert.deepEqual(await f.resolver().resolve('reviewer'), {
      sourceDefinition: 'private_dot_config/opencode/prompts/reviewer.md', sourceDigest: hash(bytes),
    });
    assert.equal(f.state.calls.length, 2);
    assert.deepEqual(f.state.warnings, []);
  });
}

test('tilde reference follows verified host home expansion', async t => {
  const f = await fixture(t);
  await f.managed('prompts/reviewer.md');
  await f.config({ agents: { reviewer: { system: '{file:~/.config/opencode/prompts/reviewer.md}' } } });
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/prompts/reviewer.md', sourceDigest: hash(f.state.system),
  });
});

for (const global of [false, true]) {
  test(`${global ? 'global' : 'project'} Markdown excludes frontmatter but hashes raw CRLF`, async t => {
    const f = await fixture(t);
    const bytes = `---\r\ndescription: Synthetic reviewer\r\nmode: primary\r\n---\r\n\r\n${f.state.system}\r\n`;
    if (global) await f.managed('agents/reviewer.md', bytes);
    else await f.project(undefined, bytes);
    assert.deepEqual(await f.resolver().resolve('reviewer'), {
      sourceDefinition: global ? 'private_dot_config/opencode/agents/reviewer.md' : '.opencode/agents/reviewer.md',
      sourceDigest: hash(bytes),
    });
  });
}

test('generated mapping returns canonical source digest rather than rendered digest', async t => {
  const f = await fixture(t);
  const bytes = `<!-- Generated by agentic-tooling. -->\n${f.state.system}`;
  f.state.system = bytes;
  await f.project(undefined, bytes);
  await f.write(path.join(f.worktree, '.agentic-tooling/generated-manifest.json'), JSON.stringify({ schemaVersion: 1, files: [{
    kind: 'agent', path: '.opencode/agents/reviewer.md', source: 'agents/canonical.yaml', sourceDigest: hash('canonical'), digest: hash(bytes),
  }] }));
  assert.deepEqual(await f.resolver().resolve('reviewer'), { sourceDefinition: 'agents/canonical.yaml', sourceDigest: hash('canonical') });
});

test('prepared-source options do not change unrelated handwritten provenance or trigger metadata reads', async t => {
  const f = await fixture(t);
  await f.project();
  f.ctx.options = { preparedSources: { path: '/unsupported/source-map.json', sha256: 'invalid' } };
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: '.opencode/agents/reviewer.md', sourceDigest: hash(f.state.system),
  });
  assert.equal(f.traces.flat().some(query => query.path.includes('source-map.json')), false);
});

test('raw legacy plan-reviewer reasoningEffort preserves body and raw-file lineage', async t => {
  const raw = await fs.readFile(new URL('../../../private_dot_config/opencode/agents/plan-reviewer.md', import.meta.url), 'utf8');
  const f = await fixture(t);
  f.state.agentID = 'plan-reviewer';
  f.state.system = raw.slice(raw.indexOf('\n---\n') + 5).trim();
  assert.equal(markdownBody(raw), f.state.system);
  await f.managed('agents/plan-reviewer.md', raw);
  assert.deepEqual(await f.resolver().resolve('plan-reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/agents/plan-reviewer.md', sourceDigest: hash(raw),
  });
  for (const value of ['', 'unsupported', '{value: high}', '[high]', '&effort high', 'high\nreasoningEffort: high', '\n  value: high']) {
    assert.equal(markdownBody(raw.replace('reasoningEffort: high', `reasoningEffort: ${value}`)), undefined);
  }
});

test('source-root symlink alias preserves relative ownership', async t => {
  const f = await fixture(t);
  if (!await directorySymlinkAvailable(t, f.temporary)) return;
  await f.managed('agents/reviewer.md');
  const alias = path.join(f.temporary, 'alias');
  await fs.symlink(f.sourceRoot, alias, 'dir');
  const execute = async (command, args) => command === 'git' ? f.worktree : args.length === 1 ? alias :
    path.join(alias, 'private_dot_config/opencode/agents/reviewer.md');
  assert.deepEqual(await f.resolver({ execute }).resolve('reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/agents/reviewer.md', sourceDigest: hash(f.state.system),
  });
});

test('active worktree ancestors are discovered without consulting common project root', async t => {
  const f = await fixture(t);
  await f.project();
  f.ctx.location.directory = path.join(f.worktree, 'nested/working');
  await fs.mkdir(f.ctx.location.directory, { recursive: true });
  assert.ok((await f.resolver().resolve('reviewer')).sourceDigest);
  assert.ok(f.state.commands.every(([, , cwd]) => cwd === f.ctx.location.directory));
});

const omissions = {
  duplicate: async f => { await f.project(); await f.managed('agents/reviewer.md'); },
  inline: async f => { await f.project(); await f.config({ agents: { reviewer: { system: f.state.system } } }); },
  composite: async f => { await f.config({ agents: { reviewer: { system: '{file:a} extra' } } }); },
  collision: async f => { await f.managed('prompts/reviewer.md'); await f.config({ agents: { reviewer: { system: '{file:prompts/reviewer.md}' } }, agent: { reviewer: { prompt: '{file:prompts/reviewer.md}' } } }); },
  'duplicate refs': async f => { await f.managed('prompts/reviewer.md'); const raw = { agents: { reviewer: { system: '{file:prompts/reviewer.md}' } } }; await f.config(raw); await f.config(raw, path.join(f.global, 'opencode.json')); },
  missing: async f => { await f.config({ agent: { reviewer: { prompt: '{file:prompts/missing.md}' } } }); },
  malformed: async f => { await f.project(); await f.config('{/* unterminated'); },
  'duplicate config keys': async f => { await f.project(); await f.config('{"agents":{},"agents":{}}'); },
  'oversized definition': async f => { await f.project(undefined, 'x'.repeat(MIB + 1)); },
  'oversized config': async f => { await f.project(); await f.config(' '.repeat(MIB + 1)); },
  'name override': async f => { await f.project(undefined, `---\nname: reviewer\n---\n${f.state.system}`); },
  'body override': async f => { await f.project(undefined, `---\nsystem: override\n---\n${f.state.system}`); },
  'unsupported frontmatter': async f => { await f.project(undefined, `---\n\"name\": reviewer\n---\n${f.state.system}`); },
  'malformed frontmatter': async f => { await f.project(undefined, `---\ndescription: x\n${f.state.system}`); },
  'environment expansion': async f => { await f.project(); await f.config({ agents: { reviewer: { system: '{env:PRIVATE}' } } }); },
  'interpolated agent name': async f => { await f.project(); await f.config({ agents: { '{file:name.txt}': { system: 'inline override' } } }); },
  'content override': async f => { await f.project(); f.env.OPENCODE_CONFIG_CONTENT = '{}'; },
  'out of root': async f => { await f.config({ agents: { reviewer: { system: '{file:../../../outside.md}' } } }); },
  'generated marker unmapped': async f => { f.state.system = '<!-- Generated by agentic-tooling. -->'; await f.project(); },
  'wrong effective text': async f => { await f.project(undefined, 'Different source'); },
  'no source built-in': async () => {},
  'directory special file': async f => { await fs.mkdir(path.join(f.worktree, '.opencode/agents/reviewer.md'), { recursive: true }); },
  'source symlink escape': async f => {
    await f.managed('agents/reviewer.md');
    const source = path.join(f.sourceRoot, 'private_dot_config/opencode/agents/reviewer.md');
    await fs.unlink(source);
    const outside = await f.write(path.join(f.temporary, 'outside.md'), f.state.system);
    await fs.symlink(outside, source);
  },
};
for (const [name, prepare] of Object.entries(omissions)) {
  test(`omit ${name} without leaking source text or paths`, async t => {
    const f = await fixture(t);
    await prepare(f);
    assert.deepEqual(await f.resolver().resolve('reviewer'), {});
    assert.deepEqual(f.state.warnings, ['source-unavailable']);
  });
}

for (const variant of ['duplicate', 'wrong-kind', 'bad-source', 'bad-digest', 'malformed', 'oversized']) {
  test(`omit ${variant} manifest`, async t => {
    const f = await fixture(t);
    await f.project();
    const entry = { kind: 'agent', path: '.opencode/agents/reviewer.md', source: 'agents/reviewer.yaml', sourceDigest: hash('canonical') };
    if (variant === 'wrong-kind') entry.kind = 'skill';
    if (variant === 'bad-source') entry.source = '../escape.yaml';
    if (variant === 'bad-digest') entry.sourceDigest = 'sha256:invalid';
    const content = variant === 'malformed' ? '{' : variant === 'oversized' ? ' '.repeat(4 * MIB + 1) :
      JSON.stringify({ schemaVersion: 1, files: variant === 'duplicate' ? [entry, entry] : [entry] });
    await f.write(path.join(f.worktree, '.agentic-tooling/generated-manifest.json'), content);
    assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  });
}

test('missing capability has no discovery side effects', async t => {
  const f = await fixture(t);
  delete f.ctx.agent;
  const io = new Proxy({}, { get() { throw new Error('unexpected-io'); } });
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
  assert.deepEqual(f.state.commands, []);
  assert.deepEqual(f.state.warnings, ['source-capability-unavailable']);
});

for (const variant of ['changing', 'ambiguous', 'error', 'wrong-agent', 'wrong-location', 'spoof']) {
  test(`public API ${variant} cannot fabricate a pair`, async t => {
    const f = await fixture(t);
    await f.project();
    let calls = 0;
    f.ctx.agent.get = async () => {
      calls++;
      if (variant === 'error') throw new Error('private raw body/path/token');
      if (variant === 'ambiguous') return { data: [{ id: 'reviewer', system: f.state.system }] };
      return { location: { directory: variant === 'wrong-location' ? '/other' : f.worktree }, data: {
        id: variant === 'wrong-agent' ? 'other' : 'reviewer',
        system: variant === 'changing' && calls > 1 ? 'changed' : variant === 'spoof' ? undefined : f.state.system,
        sourceDefinition: 'fake.yaml', sourceDigest: hash('fake'),
      } };
    };
    assert.deepEqual(await f.resolver().resolve('reviewer'), {});
    assert.deepEqual(f.state.warnings, ['source-unavailable']);
  });
}

test('entry budget uses streaming opendir and fails at exhaustion', async t => {
  const f = await fixture(t);
  await f.project();
  const folder = path.join(f.worktree, '.opencode/agents');
  await Promise.all(Array.from({ length: 512 }, (_, i) => f.write(path.join(folder, `unrelated-${i}.md`), 'unused')));
  let readdirCalled = false, entriesRead = 0;
  const opened = [];
  const io = { ...fs,
    readdir(...args) { readdirCalled = true; return fs.readdir(...args); },
    async opendir(directory, options) {
      opened.push({ directory, options });
      const handle = await fs.opendir(directory, options);
      return {
        async read() {
          const entry = await handle.read();
          if (entry) entriesRead++;
          return entry;
        },
        close: () => handle.close(),
      };
    },
  };
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
  assert.equal(readdirCalled, false);
  assert.ok(opened.some(entry => entry.directory === folder));
  assert.ok(opened.every(entry => entry.options.bufferSize === 1));
  assert.ok(entriesRead > 0 && entriesRead <= 512);
});

test('Markdown and ancestor depth exhaustion fail closed', async t => {
  const f = await fixture(t);
  await f.project('.opencode/agents/a/b/c/d/e/reviewer.md');
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  f.ctx.location.directory = path.join(f.worktree, ...Array(16).fill('deep'));
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
});

for (const mode of ['unreadable', 'growth', 'special', 'mutate-config', 'mutate-candidate', 'mutate-manifest']) {
  test(`${mode} during bounded I/O omits pair`, async t => {
    const f = await fixture(t);
    const file = await f.project();
    const config = await f.config('{}');
    const manifest = path.join(f.worktree, '.agentic-tooling/generated-manifest.json');
    if (mode === 'mutate-manifest') await f.write(manifest, JSON.stringify({ schemaVersion: 1, files: [] }));
    let opens = 0;
    const io = { ...fs,
      async lstat(target) {
        const stat = await fs.lstat(target);
        if (mode === 'special' && target === file) return { ...stat, isFile: () => false };
        return stat;
      },
      async open(target, flags) {
        if (target === file) {
          opens++;
          if (mode === 'unreadable') throw Object.assign(new Error('private error'), { code: 'EACCES' });
        }
        const handle = await fs.open(target, flags);
        if (mode === 'growth' && target === file && opens === 1) await fs.appendFile(file, 'growth');
        if (target === file && opens === 2) {
          if (mode === 'mutate-config') await fs.appendFile(config, ' ');
          if (mode === 'mutate-candidate') await fs.appendFile(file, ' ');
        }
        if (target === file && opens === 3 && mode === 'mutate-manifest') await fs.appendFile(manifest, ' ');
        return handle;
      },
    };
    assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
    assert.deepEqual(f.state.warnings, ['source-unavailable']);
  });
}

for (const mode of ['deadline', 'cancel', 'dispose']) {
  test(`${mode} bounds pending work and ignores late API result`, async t => {
    const f = await fixture(t);
    await f.project();
    let release;
    f.ctx.agent.get = () => new Promise(resolve => { release = resolve; });
    const resolver = f.resolver(), controller = new AbortController();
    const result = resolver.resolve('reviewer', { signal: controller.signal, deadline: Date.now() + 30 });
    await new Promise(resolve => setImmediate(resolve));
    if (mode === 'cancel') controller.abort();
    if (mode === 'dispose') resolver.dispose();
    assert.deepEqual(await result, {});
    const commandCount = f.state.commands.length;
    release?.({ location: { directory: f.worktree }, data: { id: 'reviewer', system: f.state.system } });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(f.state.commands.length, commandCount);
    resolver.dispose();
    assert.deepEqual(await resolver.resolve('reviewer'), {});
  });
}

test('each observation freshly verifies bytes without caching or source-field trust', async t => {
  const f = await fixture(t);
  const file = await f.project();
  const resolver = f.resolver();
  const first = await resolver.resolve('reviewer');
  f.state.system = 'New synthetic definition';
  await fs.writeFile(file, f.state.system);
  const second = await resolver.resolve('reviewer');
  assert.equal(first.sourceDigest, hash('Synthetic primary definition.'));
  assert.equal(second.sourceDigest, hash(f.state.system));
  assert.notEqual(first.sourceDigest, second.sourceDigest);
  assert.deepEqual(Object.keys(second).sort(), ['sourceDefinition', 'sourceDigest']);
});

test('frontmatter unsupported forms are rejected conservatively', () => {
  for (const text of ['---\nname: changed\n---\nbody', '---\n  name: changed\n---\nbody', '---\nmodel: &anchor value\n---\nbody', '---\ndescription: [malformed\n---\nbody', '\uFEFFbody']) {
    assert.equal(markdownBody(text), undefined);
  }
});

test('generated-style nested permission frontmatter retains the primary body', async t => {
  const f = await fixture(t);
  const bytes = `---\ndescription: Synthetic reviewer\nmode: primary\npermission:\n  edit:\n    "*": allow\n    "*.env": deny\n  bash: ask\n---\n${f.state.system}`;
  await f.project(undefined, bytes);
  assert.equal((await f.resolver().resolve('reviewer')).sourceDigest, hash(bytes));
});

test('explicit project reference resolves relative to its declaring document', async t => {
  const f = await fixture(t);
  await f.project('.opencode/prompts/reviewer.txt');
  await f.config({ agents: { reviewer: { system: '{file:prompts/reviewer.txt}' } } }, path.join(f.worktree, '.opencode/opencode.jsonc'));
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: '.opencode/prompts/reviewer.txt', sourceDigest: hash(f.state.system),
  });
});

test('configured source directory discovers a managed uniquely named agent', async t => {
  const f = await fixture(t);
  const alternate = path.join(f.temporary, 'alternate');
  const file = await f.write(path.join(alternate, 'agents/reviewer.md'), f.state.system);
  const source = await f.write(path.join(f.sourceRoot, 'agents/reviewer.md'), f.state.system);
  f.env.OPENCODE_CONFIG_DIR = alternate;
  const execute = async (command, args) => {
    if (command === 'git') return f.worktree;
    if (args.length === 1) return f.sourceRoot;
    assert.equal(args[1], file);
    return source;
  };
  assert.equal((await f.resolver({ execute }).resolve('reviewer')).sourceDefinition, 'agents/reviewer.md');
});

test('cancelled regular-file open closes the late handle', async t => {
  const f = await fixture(t);
  const file = await f.project();
  const controller = new AbortController();
  let closed = false;
  const io = { ...fs, async open(target, flags) {
    const handle = await fs.open(target, flags);
    if (target !== file) return handle;
    controller.abort();
    return { ...handle, close: async () => { closed = true; await handle.close(); } };
  } };
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer', { signal: controller.signal }), {});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(closed, true);
});

for (const mode of ['non-regular', 'stat-error']) {
  test(mode === 'non-regular' ? 'special-file replacement between validation and open is rejected and closed' :
    'post-transfer stat error is sanitized and closes the acquired regular-file handle', async t => {
    const f = await fixture(t);
    const file = await f.project();
    const observedFlags = [];
    let acquired, statCalls = 0, closeCalls = 0, closed = false;
    const io = { ...fs, async open(target, flags) {
      const handle = await fs.open(target, flags);
      if (target !== file) return handle;
      acquired = handle;
      observedFlags.push(flags);
      return {
        async stat() {
          statCalls++;
          if (mode === 'stat-error') throw new Error('synthetic post-transfer stat failure');
          return { isFile: () => false };
        },
        async close() { closeCalls++; await handle.close(); closed = true; },
      };
    } };
    const resolver = f.resolver({ io });
    let observation;
    try {
      observation = resolver.observe('reviewer');
      const result = await observation.result;
      assert.equal(await observation.settled, undefined);
      assert.deepEqual(result, {});
      assert.ok(acquired);
      assert.equal(observedFlags.length, 1);
      assert.equal(statCalls, 1);
      assert.equal(closeCalls, 1);
      assert.equal(closed, true);
      if (Number.isInteger(constants.O_NONBLOCK) && constants.O_NONBLOCK !== 0) {
        assert.ok(observedFlags[0] & constants.O_NONBLOCK);
      } else {
        t.diagnostic(`not verified on ${process.platform === 'win32' ? 'windows' : process.platform}: native O_NONBLOCK unavailable; rejection and explicit cleanup remain verified`);
      }
    } finally {
      resolver.dispose();
      if (acquired && !closed) await acquired.close();
      await observation?.settled;
    }
  });
}

test('inflight bound admits at most 128 lookups and disposal releases callers', async t => {
  const f = await fixture(t);
  f.ctx.agent.get = () => new Promise(() => {});
  const resolver = f.resolver();
  const pending = Array.from({ length: 128 }, () => resolver.resolve('reviewer'));
  assert.deepEqual(await resolver.resolve('reviewer'), {});
  resolver.dispose();
  assert.ok((await Promise.all(pending)).every(result => Object.keys(result).length === 0));
});

test('config declaration budget counts unrelated agents', async t => {
  const f = await fixture(t);
  await f.project();
  await f.config({ agents: Object.fromEntries(Array.from({ length: 513 }, (_, i) => [`unused-${i}`, {}])) });
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
});

test('expired deadline performs no discovery', async t => {
  const f = await fixture(t);
  assert.deepEqual(await f.resolver().resolve('reviewer', { deadline: Date.now() - 1 }), {});
  assert.deepEqual(f.state.commands, []);
});

test('manifest symlink cannot import another owners mapping', async t => {
  const f = await fixture(t);
  await f.project();
  const outside = await f.write(path.join(f.temporary, 'other-manifest.json'), JSON.stringify({ schemaVersion: 1, files: [{
    kind: 'agent', path: '.opencode/agents/reviewer.md', source: 'agents/spoof.yaml', sourceDigest: hash('spoof'),
  }] }));
  await fs.mkdir(path.join(f.worktree, '.agentic-tooling'));
  await fs.symlink(outside, path.join(f.worktree, '.agentic-tooling/generated-manifest.json'));
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
});

test('secret-looking explicit reference is rejected before opening it', async t => {
  const f = await fixture(t);
  const target = await f.managed('credentials.json', f.state.system);
  await f.config({ agents: { reviewer: { system: '{file:credentials.json}' } } });
  const realpathAttempts = [], openAttempts = [];
  const io = { ...fs,
    realpath(file) { realpathAttempts.push(file); return fs.realpath(file); },
    open(file, flags) { openAttempts.push(file); return fs.open(file, flags); },
  };
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
  assert.equal(realpathAttempts.includes(target), false);
  assert.equal(openAttempts.includes(target), false);
});

test('directory changes during lookup invalidate discovery', async t => {
  const f = await fixture(t);
  const file = await f.project();
  let opens = 0;
  const io = { ...fs, async open(target, flags) {
    const handle = await fs.open(target, flags);
    if (target === file && ++opens === 2) await f.write(path.join(f.worktree, '.opencode/agents/new.md'), 'new');
    return handle;
  } };
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
});

for (const source of ['native', 'legacy', 'project-markdown']) {
  for (const unrelated of ['provider', 'other-agent', 'comments', 'combined']) {
    test(`${source} source survives unrelated ${unrelated} placeholders without secret interpolation`, async t => {
      const f = await fixture(t);
      const config = source === 'project-markdown' ? {} : {
        [source === 'native' ? 'agents' : 'agent']: {
          reviewer: { [source === 'native' ? 'system' : 'prompt']: '{file:prompts/reviewer.md}' },
        },
      };
      if (source === 'project-markdown') await f.project();
      else await f.managed('prompts/reviewer.md');
      if (['provider', 'combined'].includes(unrelated)) {
        config.provider = { synthetic: { options: { apiKey: '{env:SYNTHETIC_KEY}', '{env:UNRELATED_KEY}': '{file:credentials.json}' } } };
        config.model = '{env:UNRELATED_MODEL}';
        config.plugin = ['{env:UNRELATED_PLUGIN}'];
      }
      if (['other-agent', 'combined'].includes(unrelated)) {
        config.agents ??= {};
        config.agent ??= {};
        config.agents.other = { system: '{env:UNRELATED_NATIVE_PROMPT}', request: { body: { '{env:UNRELATED_KEY}': 'ignored' } } };
        config.agent.other = { prompt: '{file:unrelated-secret.md}' };
      }
      const comments = ['comments', 'combined'].includes(unrelated) ?
        '// {env:COMMENT_ONLY} {file:comment-only.md}\n/* "{env:COMMENT_AGENT}": { "system": "{file:comment-source.md}" } */\n' : '';
      await f.config(comments + JSON.stringify(config));
      const accessed = [];
      const env = new Proxy(f.env, { get(target, name) {
        accessed.push(name);
        assert.ok(!/SYNTHETIC|UNRELATED|COMMENT/.test(String(name)));
        return target[name];
      } });
      const io = { ...fs, open(file, flags) {
        assert.ok(!/credentials\.json|unrelated-secret\.md|comment-(?:only|source)\.md/.test(file));
        return fs.open(file, flags);
      } };
      assert.deepEqual(await f.resolver({ env, io }).resolve('reviewer'), {
        sourceDefinition: source === 'project-markdown' ? '.opencode/agents/reviewer.md' : 'private_dot_config/opencode/prompts/reviewer.md',
        sourceDigest: hash(f.state.system),
      });
      assert.ok(accessed.length > 0);
      assert.deepEqual(f.state.warnings, []);
    });
  }
}

for (const [section, field] of [['agents', 'system'], ['agent', 'prompt']]) {
  for (const dynamic of ['section-env', 'section-file', 'identity-env', 'identity-file', 'primary-key-env', 'primary-key-file', 'primary-value-env', 'primary-value-file-env']) {
    test(`${section} rejects ${dynamic} substitution affecting the observed source`, async t => {
      const f = await fixture(t);
      await f.project();
      let config;
      if (dynamic.startsWith('section-')) {
        config = { [`{${dynamic.endsWith('env') ? 'env:SECTION' : 'file:section.txt'}}`]: { reviewer: { [field]: 'override' } } };
      } else if (dynamic.startsWith('identity-')) {
        config = { [section]: { [`{${dynamic.endsWith('env') ? 'env:AGENT_NAME' : 'file:name.txt'}}`]: { [field]: 'override' } } };
      } else if (dynamic.startsWith('primary-key-')) {
        config = { [section]: { reviewer: { [dynamic.endsWith('env') ? '{env:PRIMARY_KEY}' : '{file:primary-key.txt}']: 'override' } } };
      } else {
        config = { [section]: { reviewer: { [field]: dynamic.endsWith('file-env') ? '{file:{env:CURRENT_PATH}}' : '{env:CURRENT_PROMPT}' } } };
      }
      await f.config(config);
      assert.deepEqual(await f.resolver().resolve('reviewer'), {});
      assert.deepEqual(f.state.warnings, ['source-unavailable']);
    });
  }
}

test('unrelated placeholder config bytes are still rechecked for changes', async t => {
  const f = await fixture(t);
  const candidate = await f.project();
  const config = await f.config({ provider: { synthetic: { options: { apiKey: '{env:SYNTHETIC_KEY}' } } } });
  let opens = 0;
  const io = { ...fs, async open(file, flags) {
    const handle = await fs.open(file, flags);
    if (file === candidate && ++opens === 2) await fs.appendFile(config, ' ');
    return handle;
  } };
  assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
});

test('deadline-separated waves retain slots for unresolved I/O until actual settlement', async t => {
  const f = await fixture(t);
  const held = [], observations = [], admissions = [];
  let active = 0, maximum = 0;
  let settled = 0, notifyDrain = () => {};
  const unhandled = [];
  const listener = error => unhandled.push(error);
  const bounded = async promise => {
    let timer;
    try {
      return await Promise.race([promise, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('source wave barrier timed out')), 5000);
      })]);
    } finally { clearTimeout(timer); }
  };
  const io = { ...fs, realpath() {
    active++;
    maximum = Math.max(maximum, active);
    return new Promise((resolve, reject) => {
      let released = false;
      held.push({
        resolve: () => { if (!released) { released = true; active--; resolve(f.global); } },
        reject: () => { if (!released) { released = true; active--; reject(new Error('synthetic late I/O failure')); } },
      });
      for (const admission of admissions) if (held.length >= admission.total) admission.resolve();
    });
  } };
  const resolver = f.resolver({ io });
  const wave = async (count, total) => {
    const admitted = new Promise(resolve => {
      if (held.length >= total) resolve();
      else admissions.push({ total, resolve });
    });
    const batch = Array.from({ length: count }, () => resolver.observe('reviewer'));
    observations.push(...batch);
    for (const observation of batch) void observation.settled.then(() => { settled++; notifyDrain(); });
    await bounded(admitted);
    assert.equal(held.length, total);
    const results = await bounded(Promise.all(batch.map(observation => observation.result)));
    assert.ok(results.every(result => Object.keys(result).length === 0));
  };
  process.on('unhandledRejection', listener);
  try {
    await wave(48, 48);
    assert.equal(held.length, 48);
    assert.equal(active, 48);
    assert.equal(settled, 0);
    await wave(48, 96);
    assert.equal(held.length, 96);
    assert.equal(active, 96);
    assert.equal(settled, 0);
    await wave(48, 128);
    assert.equal(held.length, 128);
    await wave(48, 128);
    assert.equal(held.length, 128);
    assert.equal(active, 128);
    const drainedTotal = settled + 16;
    const drained = new Promise(resolve => {
      notifyDrain = () => { if (settled >= drainedTotal) resolve(); };
    });
    for (const [index, entry] of held.slice(0, 16).entries()) {
      if (index % 2) entry.reject();
      else entry.resolve();
    }
    await bounded(drained);
    assert.equal(active, 112);
    await wave(48, 144);
    assert.equal(held.length, 144);
    assert.equal(active, 128);
    assert.equal(maximum, 128);
    resolver.dispose();
    assert.deepEqual(await bounded(resolver.resolve('reviewer')), {});
    for (const entry of held.slice(16)) entry.reject();
    await bounded(Promise.all(observations.map(observation => observation.settled)));
    assert.equal(active, 0);
    assert.equal(held.length, 144);
  } finally {
    resolver.dispose();
    for (const entry of held) entry.reject();
    try {
      await bounded(Promise.all(observations.map(observation => observation.settled)));
      await bounded(new Promise(resolve => setImmediate(resolve)));
      assert.equal(active, 0);
      assert.deepEqual(unhandled, []);
    } finally { process.off('unhandledRejection', listener); }
  }
});

test('capacity includes late owned handle cleanup after caller timeout', async t => {
  const f = await fixture(t);
  const candidate = await f.project();
  const held = [];
  const io = { ...fs, async open(file, flags) {
    const handle = await fs.open(file, flags);
    if (file !== candidate) return handle;
    return {
      stat: () => handle.stat(),
      read: (...args) => handle.read(...args),
      close: () => new Promise((resolve, reject) => held.push(async () => {
        try { await handle.close(); resolve(); } catch (error) { reject(error); }
      })),
    };
  } };
  const resolver = f.resolver({ io });
  const wave = () => Promise.all(Array.from({ length: 64 }, () => resolver.resolve('reviewer', { deadline: Date.now() + 1000 })));
  await wave();
  assert.equal(held.length, 64);
  await wave();
  assert.equal(held.length, 128);
  await wave();
  assert.equal(held.length, 128);
  resolver.dispose();
  assert.deepEqual(await resolver.resolve('reviewer'), {});
  await Promise.all(held.map(close => close()));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(held.length, 128);
});

for (const mode of ['deadline', 'cancel']) {
  test(`observe result precedes actual settlement on ${mode}`, async t => {
    const f = await fixture(t);
    let release, entered;
    const started = new Promise(resolve => { entered = resolve; });
    const io = { ...fs, realpath() {
      entered();
      return new Promise(resolve => { release = resolve; });
    } };
    const resolver = f.resolver({ io }), controller = new AbortController();
    const observation = resolver.observe('reviewer', { signal: controller.signal, deadline: Date.now() + 40 });
    assert.deepEqual(Object.keys(observation).sort(), ['result', 'settled']);
    assert.ok(observation.result instanceof Promise);
    assert.ok(observation.settled instanceof Promise);
    let drained = false;
    void observation.settled.then(() => { drained = true; });
    await started;
    if (mode === 'cancel') controller.abort();
    assert.deepEqual(await observation.result, {});
    assert.equal(drained, false);
    release(f.global);
    assert.equal(await observation.settled, undefined);
    assert.equal(drained, true);
    resolver.dispose();
  });
}

test('observe settlement includes held handle cleanup after cancellation and disposal', async t => {
  const f = await fixture(t);
  const candidate = await f.project();
  let entered, finish;
  const closing = new Promise(resolve => { entered = resolve; });
  const io = { ...fs, async open(file, flags) {
    const handle = await fs.open(file, flags);
    if (file !== candidate) return handle;
    return {
      stat: () => handle.stat(), read: (...args) => handle.read(...args),
      close: () => new Promise((resolve, reject) => {
        finish = async () => {
          try { await handle.close(); resolve(); } catch (error) { reject(error); }
        };
        entered();
      }),
    };
  } };
  const resolver = f.resolver({ io }), controller = new AbortController();
  const observation = resolver.observe('reviewer', { signal: controller.signal });
  let drained = false;
  void observation.settled.then(() => { drained = true; });
  await closing;
  controller.abort();
  assert.deepEqual(await observation.result, {});
  assert.equal(drained, false);
  resolver.dispose();
  const disposed = resolver.observe('reviewer');
  assert.deepEqual(await disposed.result, {});
  assert.equal(await disposed.settled, undefined);
  assert.equal(drained, false);
  await finish();
  assert.equal(await observation.settled, undefined);
  assert.equal(drained, true);
});

for (const mode of ['omission', 'lookup-error', 'cleanup-error', 'success']) {
  test(`observe ${mode} is drained when its normal result completes`, async t => {
    const f = await fixture(t);
    let io = fs;
    if (['cleanup-error', 'success'].includes(mode)) await f.project();
    if (mode === 'lookup-error') f.ctx.agent.get = async () => { throw new Error('synthetic private lookup failure'); };
    if (mode === 'cleanup-error') {
      io = { ...fs, async open(file, flags) {
        const handle = await fs.open(file, flags);
        return { stat: () => handle.stat(), read: (...args) => handle.read(...args), async close() {
          await handle.close();
          throw new Error('synthetic private cleanup failure');
        } };
      } };
    }
    const observation = f.resolver({ io }).observe('reviewer');
    let drained = false;
    void observation.settled.then(() => { drained = true; });
    const result = await observation.result;
    assert.equal(drained, true);
    assert.equal(await observation.settled, undefined);
    if (mode === 'success') assert.equal(result.sourceDigest, hash(f.state.system));
    else assert.deepEqual(result, {});
  });
}

test('observe no-work cases settle without issuing I/O', async t => {
  const f = await fixture(t);
  const io = new Proxy({}, { get() { throw new Error('unexpected-io'); } });
  const resolver = f.resolver({ io });
  const aborted = new AbortController();
  aborted.abort();
  const observations = [
    resolver.observe('../invalid'),
    resolver.observe('reviewer', { deadline: Date.now() - 1 }),
    resolver.observe('reviewer', { signal: aborted.signal }),
  ];
  delete f.ctx.agent;
  observations.push(resolver.observe('reviewer'));
  resolver.dispose();
  observations.push(resolver.observe('reviewer'));
  for (const observation of observations) {
    let drained = false;
    void observation.settled.then(() => { drained = true; });
    assert.deepEqual(await observation.result, {});
    assert.equal(drained, true);
    assert.equal(await observation.settled, undefined);
  }
  assert.deepEqual(f.state.commands, []);
});

test('observe and resolve share actual pending capacity and recover only after drain', async t => {
  const f = await fixture(t);
  const held = [], unhandled = [];
  const listener = error => unhandled.push(error);
  const initialAbort = new AbortController(), recoveredAbort = new AbortController();
  let admitInitial, admitRecovered;
  const initialIssued = new Promise(resolve => { admitInitial = resolve; });
  const recoveredIssued = new Promise(resolve => { admitRecovered = resolve; });
  const bounded = async promise => {
    let timer;
    try {
      return await Promise.race([promise, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('source capacity barrier timed out')), 5000);
      })]);
    } finally { clearTimeout(timer); }
  };
  let issued = 0;
  const io = { ...fs, realpath() {
    issued++;
    const promise = new Promise((resolve, reject) => held.push({ resolve, reject }));
    if (issued === 128) admitInitial();
    if (issued === 129) admitRecovered();
    return promise;
  } };
  const resolver = f.resolver({ io });
  const observations = [], direct = [];
  let recovered;
  process.on('unhandledRejection', listener);
  try {
    observations.push(...Array.from({ length: 64 }, () => resolver.observe('reviewer', { signal: initialAbort.signal })));
    direct.push(...Array.from({ length: 64 }, () => resolver.resolve('reviewer', { signal: initialAbort.signal })));
    let settled = 0;
    for (const observation of observations) void observation.settled.then(() => { settled++; });
    await bounded(initialIssued);
    assert.equal(issued, 128);
    initialAbort.abort();
    const results = await bounded(Promise.all([...observations.map(value => value.result), ...direct]));
    assert.ok(results.every(value => Object.keys(value).length === 0));
    assert.equal(settled, 0);
    const denied = resolver.observe('reviewer');
    observations.push(denied);
    assert.deepEqual(await bounded(denied.result), {});
    assert.equal(await bounded(denied.settled), undefined);
    assert.equal(issued, 128);
    for (const [index, entry] of held.entries()) {
      if (index % 2) entry.reject(new Error('synthetic late failure'));
      else entry.resolve(f.global);
    }
    await bounded(Promise.all(observations.map(value => value.settled)));
    await bounded(new Promise(resolve => setImmediate(resolve)));
    assert.equal(settled, 64);
    recovered = resolver.observe('reviewer', { signal: recoveredAbort.signal });
    let drained = false;
    void recovered.settled.then(() => { drained = true; });
    await bounded(recoveredIssued);
    assert.equal(issued, 129);
    recoveredAbort.abort();
    assert.deepEqual(await bounded(recovered.result), {});
    assert.equal(drained, false);
    resolver.dispose();
    assert.equal(drained, false);
    held[128].reject(new Error('synthetic failure after disposal'));
    assert.equal(await bounded(recovered.settled), undefined);
    assert.equal(drained, true);
    const disposed = resolver.observe('reviewer');
    assert.deepEqual(await bounded(disposed.result), {});
    assert.equal(await bounded(disposed.settled), undefined);
    assert.equal(issued, 129);
  } finally {
    resolver.dispose(); initialAbort.abort(); recoveredAbort.abort();
    for (const entry of held) entry.reject(new Error('synthetic capacity fixture cleanup'));
    try {
      await bounded(Promise.all([...observations.map(value => value.settled), ...direct, recovered?.settled]));
      await bounded(new Promise(resolve => setImmediate(resolve)));
      assert.deepEqual(unhandled, []);
    } finally { process.off('unhandledRejection', listener); }
  }
});

function scriptAncestorFile(f, rel, bytes, ancestor = path.dirname(f.temporary)) {
  const file = path.join(ancestor, rel);
  let current = path.dirname(file);
  while (current !== ancestor) {
    f.ancestry.set(current, { type: 'directory' });
    current = path.dirname(current);
  }
  f.ancestry.set(file, bytes);
  return file;
}

const queries = f => f.traces.flat();
const openedPath = (f, file) => queries(f).some(query => ['open', 'read'].includes(query.operation) && query.path === file);

test('ancestry facade never delegates external metadata or contents to injected I/O', async t => {
  const f = await fixture(t);
  const attempted = [];
  const injected = new Proxy({}, { get(_, operation) { return (...args) => { attempted.push({ operation, args }); throw new Error('delegate forbidden'); }; } });
  const file = scriptAncestorFile(f, 'opencode.jsonc', '{"provider":{"synthetic":{"apiKey":"{env:SYNTHETIC}"}}}');
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], io: injected, entries: f.ancestry });
  assert.equal(await facade.io.realpath(file), file);
  const handle = await facade.io.open(file);
  const stat = await handle.stat();
  const buffer = Buffer.alloc(stat.size);
  await handle.read(buffer, 0, buffer.length, 0);
  await handle.close();
  assert.match(buffer.toString(), /SYNTHETIC/);
  await assert.rejects(facade.io.realpath(path.join(path.dirname(f.temporary), 'opencode.json')), { code: 'ENOENT' });
  assert.deepEqual(attempted, []);
  assert.ok(facade.trace.every(query => query.external));
});

for (const operation of ['stat', 'open', 'opendir', 'readdir', 'realpath']) {
  test(`scripted ${operation} follows symlink chains with target-operation evidence`, async t => {
    const f = await fixture(t), parent = path.dirname(f.temporary);
    const first = path.join(parent, 'facade-first'), second = path.join(parent, 'facade-second');
    const target = path.join(parent, 'facade-target');
    const directory = ['opendir', 'readdir'].includes(operation);
    const entries = new Map([
      [first, { type: 'symlink', target: path.basename(second) }],
      [second, { type: 'symlink', target: path.basename(target) }],
      [target, directory ? { type: 'directory', entries: [{ name: 'synthetic.md', type: 'file' }] } : 'Synthetic target bytes'],
    ]);
    const delegated = [];
    const injected = new Proxy({}, { get(_, name) { return (...args) => { delegated.push({ operation: name, args }); throw new Error('unexpected delegate'); }; } });
    const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], io: injected, entries });
    const result = await facade.io[operation](first, operation === 'open' ? 'r' : operation === 'readdir' ? { withFileTypes: true } : undefined);
    if (operation === 'stat') assert.equal(result.isFile(), true);
    if (operation === 'realpath') assert.equal(result, target);
    if (operation === 'open') {
      const buffer = Buffer.alloc((await result.stat()).size);
      await result.read(buffer, 0, buffer.length, 0);
      await result.close();
      assert.equal(buffer.toString(), 'Synthetic target bytes');
    }
    if (operation === 'opendir') {
      assert.equal((await result.read()).name, 'synthetic.md');
      assert.equal(await result.read(), null);
      await result.close();
    }
    if (operation === 'readdir') {
      assert.deepEqual(result.map(entry => entry.name), ['synthetic.md']);
      assert.deepEqual(await facade.io.readdir(first), ['synthetic.md']);
    }
    assert.ok(facade.trace.some(query => query.operation === operation && query.path === second));
    assert.ok(facade.trace.some(query => query.operation === operation && query.path === target));
    assert.ok(facade.trace.every(query => query.external));
    assert.deepEqual(delegated, []);
  });
}

test('scripted final-link lstat and readlink never follow the target', async t => {
  const f = await fixture(t), parent = path.dirname(f.temporary);
  const link = path.join(parent, 'facade-link'), target = path.join(parent, 'facade-target');
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], entries: new Map([
    [link, { type: 'symlink', target: path.basename(target) }], [target, 'Synthetic target bytes'],
  ]) });
  assert.equal((await facade.io.lstat(link)).isSymbolicLink(), true);
  assert.equal(await facade.io.readlink(link), path.basename(target));
  assert.ok(!facade.trace.some(query => query.path === target));
});

test('scripted O_NOFOLLOW open rejects the final link with ELOOP before target access', async t => {
  if (!Number.isInteger(constants.O_NOFOLLOW) || constants.O_NOFOLLOW === 0) {
    t.skip(`not verified on ${process.platform === 'win32' ? 'windows' : process.platform}: native O_NOFOLLOW unavailable`);
    return;
  }
  const f = await fixture(t), parent = path.dirname(f.temporary);
  const link = path.join(parent, 'facade-link'), target = path.join(parent, 'facade-target');
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], entries: new Map([
    [link, { type: 'symlink', target }], [target, 'Synthetic target bytes'],
  ]) });
  await assert.rejects(facade.io.open(link, constants.O_RDONLY | constants.O_NOFOLLOW), { code: 'ELOOP' });
  assert.ok(!facade.trace.some(query => query.path === target));
});

test('scripted parent links are followed for child access', async t => {
  const f = await fixture(t), parent = path.dirname(f.temporary);
  const alias = path.join(parent, 'facade-alias'), target = path.join(parent, 'facade-directory');
  const file = path.join(target, 'body.md'), link = path.join(target, 'leaf-link');
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], entries: new Map([
    [alias, { type: 'symlink', target }], [target, { type: 'directory' }],
    [file, 'Synthetic child bytes'], [link, { type: 'symlink', target: 'body.md' }],
  ]) });
  const handle = await facade.io.open(path.join(alias, 'body.md'), constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  const buffer = Buffer.alloc((await handle.stat()).size);
  await handle.read(buffer, 0, buffer.length, 0);
  await handle.close();
  assert.equal(buffer.toString(), 'Synthetic child bytes');
  assert.equal(await facade.io.realpath(path.join(alias, 'leaf-link')), file);
  const start = facade.trace.length;
  assert.equal((await facade.io.lstat(path.join(alias, 'leaf-link'))).isSymbolicLink(), true);
  assert.equal(await facade.io.readlink(path.join(alias, 'leaf-link')), 'body.md');
  assert.ok(facade.trace.some(query => query.operation === 'open' && query.path === file));
  assert.ok(facade.trace.slice(start).some(query => query.path === link));
  assert.ok(!facade.trace.slice(start).some(query => query.path === file));
});

test('scripted symlink cycles terminate with ELOOP for following operations', async t => {
  const f = await fixture(t), parent = path.dirname(f.temporary);
  const first = path.join(parent, 'facade-cycle-one'), second = path.join(parent, 'facade-cycle-two');
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], entries: new Map([
    [first, { type: 'symlink', target: second }], [second, { type: 'symlink', target: first }],
  ]) });
  for (const operation of ['stat', 'open', 'opendir', 'readdir', 'realpath']) {
    const start = facade.trace.length;
    await assert.rejects(facade.io[operation](first, operation === 'open' ? 'r' : undefined), { code: 'ELOOP' });
    assert.ok(facade.trace.length - start <= 42);
  }
});

test('an unscripted outside-scratch symlink target stays synthetic and is traced', async t => {
  const f = await fixture(t);
  const link = path.join(f.temporary, 'facade-link'), target = path.join(path.dirname(f.temporary), 'facade-absent');
  const delegated = [];
  const injected = new Proxy({}, { get(_, operation) { return (...args) => { delegated.push({ operation, args }); throw new Error('unexpected delegate'); }; } });
  const facade = createSourceAncestryIO({ scratchRoots: [f.temporary], io: injected, entries: new Map([
    [link, { type: 'symlink', target }],
  ]) });
  await assert.rejects(facade.io.open(link, 'r'), { code: 'ENOENT' });
  assert.ok(facade.trace.some(query => query.operation === 'open' && query.path === target && query.external));
  assert.deepEqual(delegated, []);
});

test('successful discovery traces synthetic ancestry through filesystem root', async t => {
  const f = await fixture(t);
  await f.project();
  assert.ok((await f.resolver().resolve('reviewer')).sourceDigest);
  const trace = queries(f);
  const root = path.parse(f.worktree).root;
  for (const name of ['opencode.json', 'opencode.jsonc', '.opencode']) {
    assert.ok(trace.some(query => query.operation === 'lstat' && query.path === path.join(root, name)));
  }
  assert.ok(trace.some(query => query.external));
  assert.ok(!trace.some(query => /(?:^|[\\/])(?:\.claude|\.agents|\.env|\.ssh)(?:[\\/]|$)/.test(query.path)));
});

for (const global of [false, true]) {
  for (const folder of ['mode', 'modes']) {
    test(`${global ? 'global' : 'project'} flat ${folder} is a negative same-body competitor without body reads`, async t => {
      const f = await fixture(t);
      await f.project();
      const bytes = `\r\n${f.state.system}\r\n`;
      const file = global ? await f.managed(`${folder}/reviewer.md`, bytes) : await f.project(`.opencode/${folder}/reviewer.md`, bytes);
      assert.deepEqual(await f.resolver().resolve('reviewer'), {});
      assert.equal(openedPath(f, file), false);
    });
  }
}

for (const global of [false, true]) {
  test(`${global ? 'global' : 'project'} top-level legacy mode declaration is negative-only`, async t => {
    const f = await fixture(t);
    await f.project();
    const file = global ? await f.managed('prompts/mode.md', ` ${f.state.system}\r\n`) : await f.project('.opencode/prompts/mode.md', ` ${f.state.system}\r\n`);
    const config = { mode: { reviewer: { prompt: `{file:${file}}` } } };
    await f.config(config, path.join(global ? f.global : f.worktree, 'opencode.jsonc'));
    assert.deepEqual(await f.resolver().resolve('reviewer'), {});
    assert.equal(openedPath(f, file), false);
  });
}

for (const section of ['agents', 'agent', 'mode']) {
  for (const nested of [false, true]) {
    test(`above-Git ${nested ? '.opencode' : 'direct'} ${section} declaration omits without expanding its reference`, async t => {
      const f = await fixture(t);
      await f.project();
      const target = path.join(path.dirname(f.temporary), 'never-read-primary.md');
      const field = section === 'agents' ? 'system' : 'prompt';
      const file = scriptAncestorFile(f, `${nested ? '.opencode/' : ''}opencode.jsonc`, JSON.stringify({ [section]: { reviewer: { [field]: `{file:${target}}` } } }));
      assert.deepEqual(await f.resolver().resolve('reviewer'), {});
      assert.equal(openedPath(f, file), true);
      assert.ok(!queries(f).some(query => query.path === target));
      assert.ok(!f.state.commands.some(([command]) => command === 'chezmoi'));
    });
  }
}

test('duplicate eligible Markdown root aliases emit one verified physical source', async t => {
  const f = await fixture(t);
  if (!await directorySymlinkAvailable(t, f.temporary)) return;
  await f.managed('agents/reviewer.md');
  const alias = path.join(f.temporary, 'markdown-alias');
  await fs.symlink(f.global, alias, 'dir');
  f.env.OPENCODE_CONFIG_DIR = alias;
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/agents/reviewer.md', sourceDigest: hash(f.state.system),
  });
});

test('a canonical ancestor root already reached through an eligible alias stays eligible', async t => {
  const f = await fixture(t);
  if (!await directorySymlinkAvailable(t, f.temporary)) return;
  const canonical = path.join(f.temporary, '.opencode');
  await fs.mkdir(canonical);
  await fs.rmdir(f.global);
  await fs.symlink(canonical, f.global, 'dir');
  await f.managed('agents/reviewer.md');
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/agents/reviewer.md', sourceDigest: hash(f.state.system),
  });
});

test('ambiguity alias to an unverified missing configured root is unavailable', async t => {
  const f = await fixture(t);
  await f.project();
  const missingRoot = path.join(f.temporary, 'missing-config');
  f.env.OPENCODE_CONFIG_DIR = missingRoot;
  f.ancestry.set(path.join(path.dirname(f.temporary), '.opencode'), { type: 'symlink', target: missingRoot });
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
});

for (const mutation of ['directory-disappears', 'directory-mutates', 'mode-appears']) {
  test(`negative ${mutation} evidence is rechecked before emission`, async t => {
    const f = await fixture(t);
    const candidate = await f.project();
    const ancestor = path.dirname(f.temporary), base = path.join(ancestor, '.opencode');
    scriptAncestorFile(f, '.opencode/agents/other.md', 'unused');
    let opens = 0;
    const io = { ...fs, async open(file, flags) {
      const handle = await fs.open(file, flags);
      if (file === candidate && ++opens === 2) {
        if (mutation === 'directory-disappears') f.ancestry.delete(path.join(base, 'agents'));
        if (mutation === 'directory-mutates') f.ancestry.set(path.join(base, 'agents'), { type: 'directory', mtimeMs: 2 });
        if (mutation === 'mode-appears') scriptAncestorFile(f, '.opencode/modes/reviewer.md', f.state.system);
      }
      return handle;
    } };
    assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
    assert.equal(opens, 2);
  });
}

test('synchronous cancellation while issuing I/O still awaits actual settlement', async t => {
  const f = await fixture(t), controller = new AbortController();
  let rejectIO, entered;
  const issued = new Promise(resolve => { entered = resolve; });
  const io = { ...fs, realpath() {
    controller.abort();
    entered();
    return new Promise((_, reject) => { rejectIO = reject; });
  } };
  const observation = f.resolver({ io }).observe('reviewer', { signal: controller.signal });
  let drained = false;
  void observation.settled.then(() => { drained = true; });
  await issued;
  assert.deepEqual(await observation.result, {});
  assert.equal(drained, false);
  rejectIO(new Error('synthetic late issued I/O failure'));
  assert.equal(await observation.settled, undefined);
  assert.equal(drained, true);
});

for (const folder of ['agent', 'agents', 'mode', 'modes']) {
  test(`above-Git ${folder} Markdown is metadata-only and never an emitted owner`, async t => {
    const f = await fixture(t);
    const nested = ['agent', 'agents'].includes(folder);
    if (nested) f.state.agentID = 'nested/reviewer';
    await f.project(`.opencode/agents/${f.state.agentID}.md`);
    const file = scriptAncestorFile(f, `.opencode/${folder}/${f.state.agentID}.md`, `---\r\ndescription: External synthetic\r\n---\r\n${f.state.system}\r\n`);
    assert.deepEqual(await f.resolver().resolve(f.state.agentID), {});
    assert.equal(openedPath(f, file), false);
    assert.ok(queries(f).some(query => query.operation === 'opendir' && query.path === path.dirname(file)));
    assert.ok(!queries(f).some(query => query.path.includes('.agentic-tooling')));
  });
}

test('ancestor-only matching source never emits or requests owner mapping', async t => {
  const f = await fixture(t);
  const file = scriptAncestorFile(f, '.opencode/agents/reviewer.md', f.state.system);
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  assert.equal(openedPath(f, file), false);
  assert.ok(!f.state.commands.some(([command]) => command === 'chezmoi'));
});

for (const source of ['native', 'legacy', 'markdown']) {
  test(`${source} stays positive with unrelated ancestor placeholders, modes and comments`, async t => {
    const f = await fixture(t);
    if (source === 'markdown') await f.project();
    else {
      await f.managed('prompts/reviewer.md');
      await f.config({ [source === 'native' ? 'agents' : 'agent']: { reviewer: { [source === 'native' ? 'system' : 'prompt']: '{file:prompts/reviewer.md}' } } });
    }
    scriptAncestorFile(f, 'opencode.jsonc', '// {env:COMMENT}\n' + JSON.stringify({
      provider: { synthetic: { options: { apiKey: '{env:SYNTHETIC_KEY}', '{env:PROVIDER_KEY}': '{file:no-read}' } } },
      model: '{env:MODEL}', plugin: ['{env:PLUGIN}'],
      agents: { other: { system: '{env:OTHER_NATIVE}' } }, agent: { other: { prompt: '{file:no-read}' } },
      mode: { other: { prompt: '{env:OTHER_MODE}' } },
    }));
    const other = scriptAncestorFile(f, '.opencode/agents/other.md', '{env:OTHER_BODY}');
    scriptAncestorFile(f, '.opencode/modes/other.md', '{file:no-read}');
    const pair = await f.resolver().resolve('reviewer');
    assert.deepEqual(pair, { sourceDefinition: source === 'markdown' ? '.opencode/agents/reviewer.md' : 'private_dot_config/opencode/prompts/reviewer.md', sourceDigest: hash(f.state.system) });
    assert.equal(openedPath(f, other), false);
  });
}

test('nested mode files outside the flat host shape are not competitors', async t => {
  const f = await fixture(t);
  await f.project();
  const file = scriptAncestorFile(f, '.opencode/modes/nested/reviewer.md', f.state.system);
  assert.ok((await f.resolver().resolve('reviewer')).sourceDigest);
  assert.equal(openedPath(f, file), false);
  assert.ok(!queries(f).some(query => query.operation === 'opendir' && query.path === path.dirname(file)));
});

test('configured eligible aliases deduplicate only verified physical root identity', async t => {
  const f = await fixture(t);
  if (!await directorySymlinkAvailable(t, f.temporary)) return;
  await f.managed('prompts/reviewer.md');
  await f.config({ agents: { reviewer: { system: '{file:prompts/reviewer.md}' } } });
  const alias = path.join(f.temporary, 'global-alias');
  await fs.symlink(f.global, alias, 'dir');
  f.env.OPENCODE_CONFIG_DIR = alias;
  assert.deepEqual(await f.resolver().resolve('reviewer'), {
    sourceDefinition: 'private_dot_config/opencode/prompts/reviewer.md', sourceDigest: hash(f.state.system),
  });
});

test('an eligible global root encountered through an ancestor alias remains eligible', async t => {
  const f = await fixture(t);
  await f.managed('agents/reviewer.md');
  const base = path.join(path.dirname(f.temporary), '.opencode');
  f.ancestry.set(base, { type: 'symlink', target: f.global });
  const pair = await f.resolver().resolve('reviewer');
  assert.deepEqual(pair, { sourceDefinition: 'private_dot_config/opencode/agents/reviewer.md', sourceDigest: hash(f.state.system) });
  assert.ok(!queries(f).some(query => query.path.startsWith(base + path.sep)));
});

test('distinct eligible roots with identical primary text remain a collision', async t => {
  const f = await fixture(t);
  await f.managed('agents/reviewer.md', f.state.system);
  await f.project(undefined, `\r\n${f.state.system}\r\n`);
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
});

test('ancestor inspection never expands eligible reference confinement', async t => {
  const f = await fixture(t);
  const target = scriptAncestorFile(f, '.opencode/prompts/reviewer.md', f.state.system);
  await f.config({ agents: { reviewer: { system: `{file:${target}}` } } });
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  assert.ok(!queries(f).some(query => query.path === target));
});

for (const mode of ['unreadable', 'malformed', 'oversized', 'growing', 'missing-appears', 'disappears', 'mutates', 'directory-appears']) {
  test(`ancestor ${mode} evidence cannot establish uniqueness`, async t => {
    const f = await fixture(t);
    const candidate = await f.project();
    const ancestor = path.dirname(f.temporary), file = path.join(ancestor, 'opencode.jsonc');
    if (mode === 'unreadable') f.ancestry.set(file, Object.assign(new Error('synthetic unreadable'), { code: 'EACCES' }));
    else if (mode === 'malformed') f.ancestry.set(file, '{"agents":');
    else if (mode === 'oversized') f.ancestry.set(file, { type: 'file', size: MIB + 1 });
    else if (mode === 'growing') {
      let growing = false;
      f.ancestry.set(file, ({ operation }) => {
        if (operation === 'read') growing = true;
        return { type: 'file', bytes: growing ? '{} ' : '{}' };
      });
    } else if (['disappears', 'mutates'].includes(mode)) f.ancestry.set(file, '{}');
    let opens = 0;
    const io = { ...fs, async open(target, flags) {
      const handle = await fs.open(target, flags);
      if (target === candidate && ++opens === 2) {
        if (mode === 'missing-appears') f.ancestry.set(file, '{}');
        if (mode === 'disappears') f.ancestry.delete(file);
        if (mode === 'mutates') f.ancestry.set(file, '{} ');
        if (mode === 'directory-appears') f.ancestry.set(path.join(ancestor, '.opencode'), { type: 'directory' });
      }
      return handle;
    } };
    assert.deepEqual(await f.resolver({ io }).resolve('reviewer'), {});
    if (['unreadable', 'malformed', 'oversized', 'growing'].includes(mode)) assert.equal(opens, 0);
    else assert.equal(opens, 2);
  });
}

for (const location of ['config', 'root', 'nested-directory', 'ancestor']) {
  test(`unsafe ${location} symlink never queries its target`, async t => {
    const f = await fixture(t);
    await f.project();
    const ancestor = path.dirname(f.temporary), target = path.join(ancestor, 'unapproved-target');
    const node = { type: 'symlink', target };
    if (location === 'config') f.ancestry.set(path.join(ancestor, 'opencode.jsonc'), node);
    if (location === 'root') f.ancestry.set(path.join(ancestor, '.opencode'), node);
    if (location === 'nested-directory') {
      scriptAncestorFile(f, '.opencode/agents/unrelated.md', 'unused');
      f.ancestry.set(path.join(ancestor, '.opencode/agents/escape'), node);
    }
    if (location === 'ancestor') f.ancestry.set(ancestor, node);
    assert.deepEqual(await f.resolver().resolve('reviewer'), {});
    assert.deepEqual(queries(f).filter(query => query.path === target || query.path.startsWith(target + path.sep)), []);
  });
}

test('filesystem-root completion shares the sixteen-level budget with the worktree walk', async t => {
  const f = await fixture(t);
  await f.project();
  const root = path.parse(f.worktree).root;
  const worktreeLevels = path.relative(root, f.worktree).split(path.sep).filter(Boolean).length + 1;
  const nestedLevels = Math.max(0, 17 - worktreeLevels);
  assert.ok(nestedLevels + 1 <= 16);
  assert.ok(worktreeLevels + nestedLevels > 16);
  f.ctx.location.directory = path.join(f.worktree, ...Array(nestedLevels).fill('nested'));
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  assert.equal(queries(f).length, 0);
});

for (const depth of [4, 5]) {
  test(`ancestor Markdown depth ${depth} ${depth === 4 ? 'is inspected without bodies' : 'exhausts discovery'}`, async t => {
    const f = await fixture(t);
    await f.project();
    const file = scriptAncestorFile(f, `.opencode/agents/${Array(depth).fill('nested').join('/')}/other.md`, 'unused');
    const pair = await f.resolver().resolve('reviewer');
    if (depth === 4) assert.equal(pair.sourceDigest, hash(f.state.system));
    else assert.deepEqual(pair, {});
    assert.equal(openedPath(f, file), false);
  });
}

test('ancestor entries consume the same total entry budget as eligible discovery', async t => {
  const f = await fixture(t);
  await f.project();
  scriptAncestorFile(f, '.opencode/agents/other.md', 'unused');
  const folder = path.join(path.dirname(f.temporary), '.opencode/agents');
  f.ancestry.set(folder, { type: 'directory', entries: Array.from({ length: 512 }, (_, index) => ({ name: `other-${index}.md`, type: 'file' })) });
  assert.deepEqual(await f.resolver().resolve('reviewer'), {});
  const reads = queries(f).filter(query => query.operation === 'dir-read' && query.path === folder);
  assert.ok(reads.length > 0 && reads.length < 512);
});

for (const section of ['agents', 'agent', 'mode']) {
  for (const structure of ['dynamic-identity', 'dynamic-primary-key', 'invalid-section']) {
    test(`ancestor ${section} ${structure} remains unavailable`, async t => {
      const f = await fixture(t);
      await f.project();
      const config = structure === 'invalid-section' ? { [section]: '{env:SECTION}' } : structure === 'dynamic-identity' ?
        { [section]: { '{env:NAME}': { system: 'unknown' } } } : { [section]: { reviewer: { '{file:field.txt}': 'unknown' } } };
      scriptAncestorFile(f, 'opencode.jsonc', JSON.stringify(config));
      assert.deepEqual(await f.resolver().resolve('reviewer'), {});
    });
  }
}
