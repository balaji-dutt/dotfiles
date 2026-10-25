import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import tls from 'node:tls';
import { syncBuiltinESMExports } from 'node:module';
import { spawnSync } from 'node:child_process';
import { createCollector } from '../../../private_dot_config/opencode/compat/agent-attestation/collector.mjs';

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
export async function fixture(t, options = {}) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'attestation-v2-'));
  const root = path.join(temporary, 'v2');
  const receiptRoot = path.join(temporary, 'prior');
  const warnings = [];
  const ctx = {
    app: { version: '2.0.28' }, location,
    options: { enabled: true, handoffMode: 'command', dialect: 'bash', ...options },
    session: { get: async ({ sessionID }) => ({ id: sessionID, location: { directory: location.directory } }) },
  };
  const deps = { root, receiptRoot, env: {}, warn: code => warnings.push(code) };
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
          while (!queue.length && !signal.aborted) await new Promise(resolve => { wake = resolve; });
          return signal.aborted ? { done: true } : { done: false, value: queue.shift() };
        },
        async return() { return { done: true }; },
      };
    } },
  };
  return { ctx, hooks, disposed, push(event) { queue.push(event); wake?.(); }, get signal() { return signal; } };
}

export const shellQuote = value => `'${value.replaceAll("'", "'\\''")}'`;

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
