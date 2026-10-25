import assert from 'node:assert/strict';
import test from 'node:test';
import plugin from '../../../private_dot_config/opencode/compat/dcp-output/server.js';
import { compactContext, filterAnthropic } from '../../../private_dot_config/opencode/compat/dcp-output/filter.mjs';

const encode = new TextEncoder();
const frame = (data) => `event: ${data.type}\ndata: ${JSON.stringify(data)}\n\n`;
const begin = () => ({ type: 'message_start', message: { id: 'synthetic', type: 'message', role: 'assistant', content: [], usage: { input_tokens: 100 } } });
function sequence(texts, reason = 'end_turn') {
  return [begin(), ...texts.flatMap((text, index) => [{ type: 'content_block_start', index, content_block: { type: 'text', text: '' } }, { type: 'content_block_delta', index, delta: { type: 'text_delta', text } }, { type: 'content_block_stop', index }]), { type: 'message_delta', delta: { stop_reason: reason, stop_sequence: null }, usage: { output_tokens: 20 } }, { type: 'message_stop' }];
}
function response(events, size = 1) {
  const bytes = encode.encode(events.map(frame).join('')); let offset = 0;
  return new Response(new ReadableStream({ pull(controller) { if (offset === bytes.length) controller.close(); else { const end = Math.min(offset + size, bytes.length); controller.enqueue(bytes.subarray(offset, end)); offset = end; } } }), { headers: { 'content-type': 'text/event-stream', 'content-digest': 'synthetic' } });
}
function parsed(text) { return text.split(/\r?\n\r?\n/).filter((part) => part.includes('data:')).map((part) => JSON.parse(part.split('\n').filter((line) => line.startsWith('data:')).map((line) => line.slice(5)).join('\n'))); }
const text = (items) => items.map((item) => item.delta?.type === 'text_delta' ? item.delta.text : item.content_block?.type === 'text' ? item.content_block.text : '').join('');

test('terminal cleanup is scoped and preserves inline, quoted, fenced and nonfinal text', async () => {
  for (const [input, expected] of [['Answer\n@12@', 'Answer\n'], ['Inline @12@ λ', 'Inline @12@ λ'], ['```\n@12@\n```', '```\n@12@\n```'], ['> quoted\n@12@', '> quoted\n@12@'], ['    @12@', '    @12@'], ['@b12@', '@b12@']]) {
    const source = response(sequence([input])), result = filterAnthropic(source);
    assert.equal(result.headers.has('content-digest'), false);
    const events = parsed(await result.text()); assert.equal(text(events), expected);
    assert.equal(events.find((item) => item.type === 'message_delta').delta.stop_reason, 'end_turn');
    assert.equal(events.find((item) => item.type === 'message_delta').usage.output_tokens, 20);
    assert.equal(source.body.locked, false);
  }
  assert.equal(text(parsed(await filterAnthropic(response(sequence(['Nonfinal\n@11@\n', 'Final\n@12@']))).text())), 'Nonfinal\n@11@\nFinal\n');
  assert.equal(text(parsed(await filterAnthropic(response(sequence(['Answer\n@12@'], 'max_tokens'))).text())), 'Answer\n@12@');
});

test('tool arguments, thinking signatures and usage are not rewritten', async () => {
  const events = [begin(), { type: 'content_block_start', index: 0, content_block: { type: 'thinking', thinking: '' } }, { type: 'content_block_delta', index: 0, delta: { type: 'thinking_delta', thinking: '@12@' } }, { type: 'content_block_delta', index: 0, delta: { type: 'signature_delta', signature: 'synthetic-signature' } }, { type: 'content_block_stop', index: 0 }, { type: 'content_block_start', index: 1, content_block: { type: 'tool_use', id: 'synthetic-call', name: 'fixture_echo', input: {} } }, { type: 'content_block_delta', index: 1, delta: { type: 'input_json_delta', partial_json: '{"value":"@12@ λ"}' } }, { type: 'content_block_stop', index: 1 }, { type: 'message_delta', delta: { stop_reason: 'tool_use' }, usage: { output_tokens: 20 } }, { type: 'message_stop' }];
  assert.deepEqual(parsed(await filterAnthropic(response(events)).text()), events);
});

test('malformed, truncated and overflowing streams cannot publish a cleaned successful finish', async () => {
  const examples = [sequence(['Answer\n@12@']).slice(0, -1), sequence(['Answer\n@12@']).filter((item) => item.type !== 'content_block_stop'), sequence([`@${'1'.repeat(65536)}@`])];
  for (const events of examples) {
    const reader = filterAnthropic(response(events, 16384)).body.getReader(); let output = '';
    await assert.rejects((async () => { for (;;) { const next = await reader.read(); if (next.done) break; output += new TextDecoder().decode(next.value); } })());
    assert.equal(output.includes('event: message_stop'), false);
    assert.equal(output.includes('event: message_delta'), false);
  }
});

test('cancellation retains the original reason and finalizes the owned reader once', async () => {
  const abort = new AbortController(), reason = new Error('synthetic abort'); let cancelled = false, finalized = 0;
  const source = new Response(new ReadableStream({ pull() { return new Promise(() => {}); }, cancel(value) { cancelled = value === reason; } }));
  const result = filterAnthropic(source, { signal: abort.signal, onFinalize() { finalized++; } });
  const pending = result.body.getReader().read(); const observed = assert.rejects(pending, (error) => error === reason);
  abort.abort(reason); await observed;
  assert.equal(cancelled, true); assert.equal(finalized, 1);
});

test('compact numbering recognition is structural and disabled means no registration', async () => {
  const body = { system: [{ type: 'text', text: 'context management environment-injected metadata `@b1@` `@blocked@`' }], messages: [{ role: 'user', content: 'User\n@1@ [low]' }, { role: 'assistant', content: [{ type: 'text', text: 'Assistant\n@2@ [high]' }] }] };
  assert.equal(compactContext(body), true);
  const quoted = structuredClone(body); quoted.messages[1].content[0].text = '> example\n@2@'; assert.equal(compactContext(quoted), false);
  assert.equal(compactContext({ messages: body.messages }), false);
  assert.equal(await plugin.setup({ app: { version: '2.0.28' }, options: {}, get session() { assert.fail('disabled plugin registered'); } }), undefined);
});
