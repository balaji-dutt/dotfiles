import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';
import entry from '../../../private_dot_config/opencode/compat/auth-choice/server.js';
import output from '../../../private_dot_config/opencode/compat/dcp-output/server.js';
import { correctedBody, helperBehavior, setupChoice } from '../../../private_dot_config/opencode/compat/auth-choice/compat.mjs';

class AliasTable {
  encode(name) { return `mcp_H${createHash('sha256').update(name).digest('base64url')}`; }
  dispose() {}
}
function helper(fixed = false) {
  return {
    ToolNameAliasTable: AliasTable,
    rewriteRequestBody(text, _, aliases) {
      const value = JSON.parse(text);
      value.tools = value.tools.map((tool) => ({ ...tool, name: aliases.encode(tool.name) }));
      if (fixed) value.tool_choice.name = aliases.encode(value.tool_choice.name);
      value.messages = [{ role: 'user', content: 'discard this synthetic helper transformation' }];
      return JSON.stringify(value);
    },
  };
}
const original = () => ({ tools: [{ name: 'compress', input_schema: { type: 'object' } }], tool_choice: { type: 'tool', name: 'compress', disable_parallel_tool_use: true }, messages: [{ role: 'user', content: 'retained instructions' }] });

test('v1 adapters do not evaluate the v2-only upstream dependency', async () => {
  assert.deepEqual(await entry.server(), {});
  assert.deepEqual(await output.server(), {});
  const context = { app: { version: '1.18.35' }, get session() { assert.fail('v2 API read'); } };
  assert.equal(await entry.setup(context), undefined);
  assert.equal(await output.setup(context), undefined);
  assert.equal(await output.setup({ app: { version: '2.0.28' }, options: {}, get session() { assert.fail('disabled output registered'); } }), undefined);
});

test('synthetic helper contract repairs only the named choice and recognizes a future fixed helper', () => {
  assert.equal(helperBehavior(helper()), 'repair');
  assert.equal(helperBehavior(helper(true)), 'upstream-fixed');
  assert.throws(() => helperBehavior({ ToolNameAliasTable: AliasTable, rewriteRequestBody: (text) => text }));
  const value = original(), expected = structuredClone(value);
  expected.tool_choice.name = new AliasTable().encode('compress');
  assert.deepEqual(JSON.parse(correctedBody(JSON.stringify(value), helper(), 'repair')), expected);
  assert.equal(correctedBody(JSON.stringify(value), helper(true), 'upstream-fixed'), null);
  for (const choice of [{ type: 'auto' }, { type: 'any' }, { type: 'none' }]) assert.equal(correctedBody(JSON.stringify({ ...value, tool_choice: choice }), helper(), 'repair'), null);
  const unknown = original(); unknown.tool_choice.name = 'missing';
  assert.throws(() => correctedBody(JSON.stringify(unknown), helper(), 'repair'));
});

async function fixture(run) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'opencode-compat-contract-'));
  const manifest = path.join(root, 'node_modules/@ex-machina/opencode-anthropic-auth/package.json');
  fs.mkdirSync(path.dirname(manifest), { recursive: true });
  fs.writeFileSync(manifest, JSON.stringify({ name: '@ex-machina/opencode-anthropic-auth', version: '2.4.7' }));
  const loader = path.join(root, 'auth/server.js');
  fs.mkdirSync(path.dirname(loader)); fs.writeFileSync(loader, 'synthetic fixture entry');
  let callback, disposed = false;
  const inventory = [
    { id: 'anthropic-tool-choice-compat', features: { server: true }, source: { type: 'local', path: path.join(root, 'server.js') }, state: { status: 'active' } },
    { id: 'ex-machina.anthropic-auth', features: { server: true }, source: { type: 'local', path: loader }, state: { status: 'active' } },
  ];
  const context = { app: { version: '2.7.19' }, plugin: { list: async () => ({ location: { directory: root }, data: inventory }) }, integration: { connection: { active: async () => ({ id: 'synthetic' }), resolve: async () => ({ type: 'oauth', methodID: 'claude-max' }) } }, session: { hook: async (name, value) => { assert.equal(name, 'http.request'); callback = value; return { dispose() { disposed = true; } }; } } };
  const cleanup = await setupChoice(context, pathToFileURL(root + path.sep), helper());
  try { await run({ context, callback, inventory, cleanup }); }
  finally { await cleanup(); assert.equal(disposed, true); fs.rmSync(root, { recursive: true }); }
}
function event(signal) { return { model: { providerID: 'anthropic' }, request: new Request('https://api.anthropic.com/v1/messages', { method: 'POST', body: JSON.stringify(original()), signal }) }; }

test('public inventory envelope, OAuth gating and same-install activation order are required', async () => {
  await fixture(async ({ callback, context, inventory }) => {
    const value = event(); await callback(value);
    assert.equal(JSON.parse(await value.request.text()).tool_choice.name, new AliasTable().encode('compress'));
    context.integration.connection.resolve = async () => ({ type: 'api', key: 'synthetic' });
    const plain = event(), previous = plain.request; await callback(plain); assert.equal(plain.request, previous);
    context.integration.connection.resolve = async () => ({ type: 'oauth', methodID: 'claude-max' });
    context.plugin.list = async () => inventory;
    await assert.rejects(callback(event()), /compatibility unavailable/);
    context.plugin.list = async () => ({ location: {}, data: [...inventory].reverse() });
    await assert.rejects(callback(event()), /compatibility unavailable/);
  });
});

test('pending public lookup follows disposal without modifying the original request', async () => {
  await fixture(async ({ callback, context, cleanup }) => {
    let entered;
    const ready = new Promise((resolve) => { entered = resolve; });
    context.integration.connection.active = () => { entered(); return new Promise(() => {}); };
    const value = event(), previous = value.request;
    const pending = callback(value); const observed = assert.rejects(pending);
    await ready; await cleanup(); await observed; assert.equal(value.request, previous);
  });
});
