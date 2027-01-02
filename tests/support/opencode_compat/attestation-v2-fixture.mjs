import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import tls from 'node:tls';
import { syncBuiltinESMExports } from 'node:module';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createCollector } from '../../../private_dot_config/opencode/compat/agent-attestation/collector.mjs';
import { createSourceAncestryIO } from './source-ancestry-fixture.mjs';

export function denyNetwork() {
  const deny = () => { throw new Error('offline-only'); };
  globalThis.fetch = deny;
  http.request = http.get = https.request = https.get = net.connect = net.createConnection = tls.connect = deny;
  syncBuiltinESMExports();
}

export const location = { directory: '/synthetic/worktree' };
export const started = (sessionID = 'root', assistantMessageID = 'message', agent = 'build', model = 'model') => ({
  id: `event-${assistantMessageID}`, created: 1, type: 'session.step.started', location,
  durable: { aggregateID: sessionID, seq: 1, version: 1 },
  data: { sessionID, assistantMessageID, agent, model: { providerID: 'fixture', id: model }, started: 1 },
});
export const ended = (sessionID = 'root', assistantMessageID = 'message', output = 1, reasoning = 0) => ({
  id: `end-${assistantMessageID}`, created: 2, type: 'session.step.ended', location,
  durable: { aggregateID: sessionID, seq: 2, version: 1 },
  data: { sessionID, assistantMessageID, finish: 'stop', cost: 0,
    tokens: { input: 5, output, reasoning, cache: { read: 0, write: 0 } } },
});
export const invocation = (sessionID = 'root', messageID = 'message', id = 'call', command = "oc-commit -m 'fixture'") => ({
  tool: 'bash', sessionID, messageID, id, agent: 'build',
  input: { command, description: 'synthetic fixture', timeout: 1000 },
});
export function payload(call) {
  const match = /^AI_ATTESTATION_JSON='([^']+)' /.exec(call.input.command);
  return match ? JSON.parse(match[1]) : undefined;
}
export async function fixture(t, options = {}, dependencies = {}) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'attestation-v2-'));
  const root = path.join(temporary, 'v2');
  const receiptRoot = path.join(temporary, 'prior');
  const warnings = [];
  const ctx = {
    app: { version: '2.0.28' }, location,
    options: { enabled: true, handoffMode: 'command', dialect: 'bash', ...options },
    session: { get: async ({ sessionID }) => ({ id: sessionID, location: { directory: location.directory } }) },
  };
  const deps = { root, receiptRoot, env: {}, warn: code => warnings.push(code), ...dependencies };
  let collector = createCollector(ctx, deps);
  t.after(async () => { collector.dispose(); await fs.rm(temporary, { recursive: true, force: true }); });
  return {
    temporary, root, receiptRoot, ctx, deps, warnings,
    get collector() { return collector; },
    restart() { collector.dispose(); collector = createCollector(ctx, deps); return collector; },
  };
}

export function subscriptionContext() {
  const hooks = new Map();
  const disposed = [];
  const queue = [];
  let wake;
  let signal;
  let failure;
  let finished = false;
  const ctx = {
    app: { version: '2.1.4' }, location, options: { enabled: true },
    session: { get: async ({ sessionID }) => ({ id: sessionID, location: { directory: location.directory } }) },
    tool: { hook: async (name, fn) => {
      hooks.set(name, fn);
      return { dispose() { disposed.push(name); hooks.delete(name); } };
    } },
    event: { subscribe: options => {
      signal = options.signal;
      signal.addEventListener('abort', () => wake?.(), { once: true });
      return {
        [Symbol.asyncIterator]() { return this; },
        async next() {
          while (!queue.length && !signal.aborted && !failure && !finished) await new Promise(resolve => { wake = resolve; });
          if (failure) throw failure;
          return signal.aborted || finished ? { done: true } : { done: false, value: queue.shift() };
        },
        async return() { return { done: true }; },
      };
    } },
  };
  return { ctx, hooks, disposed, push(event) { queue.push(event); wake?.(); },
    fail() { failure = new Error('synthetic private stream failure'); wake?.(); },
    finish() { finished = true; wake?.(); }, get signal() { return signal; } };
}

export const shellQuote = value => `'${value.replaceAll("'", "'\\''")}'`;

export const preparedBoundary = 'configs/opencode-v2/macos-2.4.5/specialist-intake/';
export const deployedBoundary = 'configs/opencode-v2/macos-deployment/';

export async function preparedOptionsArtifact() {
  return JSON.parse(await fs.readFile(new URL('../../../' + preparedBoundary + 'overlays/attestation-options.jsonc.source', import.meta.url), 'utf8'));
}

export async function deployedOptionsArtifact() {
  return JSON.parse(await fs.readFile(new URL('../../../' + deployedBoundary + 'attestation-options.json.source', import.meta.url), 'utf8'));
}

export async function stageDeployedSources(root, configDirectory) {
  const prepared = await stagePreparedIntake(root);
  const mapBytes = await fs.readFile(new URL('../../../' + deployedBoundary + 'source-map.json', import.meta.url));
  const artifact = await deployedOptionsArtifact();
  const { digest } = await import('../../../private_dot_config/opencode/attestation/shared/records.mjs');
  assert.equal(artifact.enabled, false);
  assert.equal(artifact.preparedSources.path, deployedBoundary + 'source-map.json');
  assert.equal(artifact.preparedSources.sha256, digest(mapBytes).slice(7));
  await fs.mkdir(path.join(root, deployedBoundary), { recursive: true });
  await fs.writeFile(path.join(root, artifact.preparedSources.path), mapBytes);
  const wrappers = [];
  for (const id of ['agent-engineer', 'special-builder']) {
    const rel = `private_dot_config/opencode/agent/${id}.md.tmpl`;
    const includePath = preparedBoundary + `config-root/agents/${id}.md`;
    const expected = Buffer.from(`{{- include "${includePath}" -}}\n`);
    let actual;
    try { actual = await fs.readFile(new URL('../../../' + rel, import.meta.url)); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
    if (actual) assert.deepEqual(actual, expected);
    wrappers.push({ path: rel, actual: Boolean(actual) });
    await fs.mkdir(path.dirname(path.join(root, rel)), { recursive: true });
    await fs.writeFile(path.join(root, rel), actual ?? expected);
    await fs.mkdir(path.join(configDirectory, 'agent'), { recursive: true });
    await fs.copyFile(path.join(root, includePath), path.join(configDirectory, 'agent', `${id}.md`));
  }
  return { ...prepared, map: JSON.parse(mapBytes), artifact, options: artifact.preparedSources, wrappers };
}

export async function stagePreparedIntake(root) {
  const source = new URL('../../../' + preparedBoundary, import.meta.url);
  const intakeBytes = await fs.readFile(new URL('metadata/intake.json', source));
  const intake = JSON.parse(intakeBytes);
  assert.equal(intake.files.length, 22);
  const { digest } = await import('../../../private_dot_config/opencode/attestation/shared/records.mjs');
  const mapBytes = await fs.readFile(new URL('metadata/source-map.json', source));
  const artifact = await preparedOptionsArtifact();
  assert.equal(artifact.enabled, false);
  assert.equal(artifact.preparedSources.path, preparedBoundary + 'metadata/source-map.json');
  assert.equal(artifact.preparedSources.sha256, digest(mapBytes).slice(7));
  for (const rel of [...intake.files.map(row => row.path.slice(preparedBoundary.length)),
    'metadata/intake.json', 'metadata/source-map.json', 'metadata/preparation-manifest.json']) {
    assert.ok(!rel.split('/').includes('..'));
    const target = path.join(root, preparedBoundary, rel);
    await fs.mkdir(path.dirname(target), { recursive: true });
    await fs.copyFile(new URL(rel, source), target);
  }
  return { intake, map: JSON.parse(mapBytes), options: artifact.preparedSources, artifact };
}

export async function wrapperHarness(directory) {
  const bin = path.join(directory, 'bin');
  const home = path.join(directory, 'home');
  const observed = path.join(directory, 'executed.json');
  await fs.mkdir(bin);
  await fs.mkdir(home);
  const observer = path.join(bin, 'observer.mjs');
  await fs.writeFile(observer, `import fs from 'node:fs';
const args = process.argv.slice(2);
const index = args.indexOf('-F');
const observation = { args, payload: process.env.AI_ATTESTATION_JSON, home: process.env.HOME,
  body: index < 0 ? undefined : fs.readFileSync(args[index + 1], 'utf8') };
fs.writeFileSync(process.env.FIXTURE_OBSERVED, JSON.stringify(observation));
process.stdout.write(JSON.stringify(observation));
process.exit(Number(process.env.FIXTURE_EXIT ?? 0));
`);
  await fs.writeFile(path.join(bin, 'oc-commit'), `#!/bin/bash\nexec ${shellQuote(process.execPath)} ${shellQuote(observer)} "$@"\n`, { mode: 0o700 });
  const env = { HOME: home, XDG_STATE_HOME: path.join(home, 'state'), XDG_CONFIG_HOME: path.join(home, 'config'),
    PATH: bin, FIXTURE_OBSERVED: observed };
  return {
    env, observed,
    execute(command, additions = {}) {
      return spawnSync('/bin/bash', ['--noprofile', '--norc', '-c', command], {
        cwd: directory, env: { ...env, ...additions }, encoding: 'utf8', timeout: 3000,
        maxBuffer: 65536, stdio: ['ignore', 'pipe', 'pipe'],
      });
    },
  };
}

export async function actualWrapperHarness(directory, t, {
  wrapperSource = fileURLToPath(new URL('../../../bin/executable_oc-commit', import.meta.url)),
} = {}) {
  if (process.platform === 'win32') {
    t.skip('not verified on native Windows: producer-wrapper proof requires POSIX /bin/bash');
    return;
  }
  const probe = command => spawnSync('/bin/bash', ['--noprofile', '--norc', '-c', command], {
    cwd: directory, env: { PATH: process.env.PATH ?? '' }, encoding: 'utf8', timeout: 3000,
  });
  const bash = probe(':');
  if (['ENOENT', 'ENOTDIR', 'EACCES'].includes(bash.error?.code)) {
    t.skip('not verified: producer-wrapper proof requires executable /bin/bash');
    return;
  }
  if (bash.error || bash.status !== 0) throw new Error('producer-wrapper Bash prerequisite probe failed');
  for (const tool of ['git', 'jq']) {
    const result = probe(`command -v ${tool}`);
    if (!result.error && result.status === 1) {
      t.skip(`not verified: producer-wrapper proof requires ${tool} on PATH`);
      return;
    }
    if (result.error || result.status !== 0) throw new Error(`producer-wrapper ${tool} prerequisite probe failed`);
  }
  const bin = path.join(directory, 'actual-bin');
  const home = path.join(directory, 'actual-home');
  let repository = path.join(directory, 'repository');
  await fs.mkdir(bin);
  await fs.mkdir(home);
  await fs.mkdir(repository);
  repository = await fs.realpath(repository);
  const sourceBytes = await fs.readFile(wrapperSource);
  const sourceMode = (await fs.stat(wrapperSource)).mode;
  const wrapper = path.join(bin, 'oc-commit');
  await fs.copyFile(wrapperSource, wrapper);
  await fs.chmod(wrapper, 0o700);
  const staged = await fs.lstat(wrapper);
  assert.equal(staged.isFile(), true);
  assert.equal(staged.isSymbolicLink(), false);
  assert.equal(staged.mode & 0o777, 0o700);
  assert.deepEqual(await fs.readFile(wrapper), sourceBytes);
  assert.deepEqual(await fs.readFile(wrapperSource), sourceBytes);
  assert.equal((await fs.stat(wrapperSource)).mode, sourceMode);
  const env = { HOME: home, XDG_CONFIG_HOME: path.join(home, 'config'), XDG_STATE_HOME: path.join(home, 'state'),
    PATH: `${bin}:${process.env.PATH}`, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null',
    GIT_TERMINAL_PROMPT: '0', GIT_CONFIG_COUNT: '1', GIT_CONFIG_KEY_0: 'core.hooksPath', GIT_CONFIG_VALUE_0: '/dev/null' };
  function execute(command) {
    const result = spawnSync('/bin/bash', ['--noprofile', '--norc', '-c', command], {
      cwd: repository, env, encoding: 'utf8', timeout: 10000, maxBuffer: 65536,
    });
    if (result.error || result.status !== 0) throw new Error(`offline fixture command failed: ${result.error?.code ?? result.status}: ${result.stderr}`);
    return result.stdout;
  }
  execute('command -v git && command -v jq && jq --version');
  execute('git init -q');
  await fs.writeFile(path.join(repository, 'fixture.txt'), 'synthetic\n');
  execute('git add fixture.txt');
  return { env, repository, wrapper, execute };
}

export async function until(predicate) {
  for (let i = 0; i < 1000; i++) {
    if (await predicate()) return;
    await new Promise(resolve => setTimeout(resolve, 2));
  }
  throw new Error('fixture transition unavailable');
}

export function sourceObserver(operation, dispose = () => {}) {
  return {
    observe(agentID, options) {
      const work = Promise.resolve().then(() => operation(agentID, options));
      const settled = work.then(() => {}, () => {});
      const signal = AbortSignal.any([options.signal, AbortSignal.timeout(Math.max(0, Math.floor(options.deadline - Date.now())))]);
      let abort;
      const cancelled = new Promise(resolve => {
        abort = () => resolve({});
        signal.addEventListener('abort', abort, { once: true });
        if (signal.aborted) abort();
      });
      const result = Promise.race([work.catch(() => ({})), cancelled]).then(value => {
        signal.removeEventListener('abort', abort);
        return value;
      });
      return { result, settled };
    },
    dispose,
  };
}

export async function sourceAncestryFixture(temporary, { io = { ...fs }, entries = new Map() } = {}) {
  const scratchRoots = [path.resolve(temporary), await fs.realpath(temporary)];
  const delegated = [], externalSurface = new Set(entries.keys());
  for (const root of scratchRoots) {
    let ancestor = path.dirname(root);
    while (true) {
      for (const suffix of ['', 'opencode.json', 'opencode.jsonc', '.opencode', '.opencode/opencode.json',
        '.opencode/opencode.jsonc', '.opencode/agent', '.opencode/agents', '.opencode/mode', '.opencode/modes']) {
        externalSurface.add(path.join(ancestor, suffix));
      }
      if (path.dirname(ancestor) === ancestor) break;
      ancestor = path.dirname(ancestor);
    }
  }
  const guarded = {};
  for (const operation of ['realpath', 'stat', 'lstat', 'readlink', 'open', 'opendir', 'readdir']) {
    guarded[operation] = (input, ...args) => {
      const file = path.resolve(input);
      const external = !scratchRoots.some(root => {
        const relative = path.relative(root, file);
        return !path.isAbsolute(relative) && !relative.split(path.sep).includes('..');
      });
      delegated.push({ operation, path: file, external });
      if (external) throw new Error('source fixture attempted non-scratch I/O');
      return io[operation](input, ...args);
    };
  }
  return { ...createSourceAncestryIO({ scratchRoots, io: guarded, entries }), delegated, externalSurface, scratchRoots };
}
