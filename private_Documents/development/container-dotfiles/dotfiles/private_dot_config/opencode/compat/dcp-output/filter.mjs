const FRAME_LIMIT = 256 * 1024, HOLD_LIMIT = 64 * 1024;
const encoder = new TextEncoder();
const bounded = (text, limit) => { if (Buffer.byteLength(text) > limit) throw new Error('DCP output framing limit'); };
function delimited(bytes, size) {
  if (size < 2 || bytes[size - 1] !== 10) return false;
  let previous = size - 2;
  if (bytes[previous] === 13) previous--;
  return previous >= 0 && bytes[previous] === 10;
}
const delta = (index, text) => `event: content_block_delta\ndata: ${JSON.stringify({ type: 'content_block_delta', index, delta: { type: 'text_delta', text } })}\n\n`;
function replaced(raw, data) {
  const newline = raw.includes('\r\n') ? '\r\n' : '\n';
  let inserted = false;
  return raw.split(/\r?\n/).filter((line) => {
    if (!line.startsWith('data:')) return true;
    if (inserted) return false;
    inserted = true; return true;
  }).map((line) => line.startsWith('data:') ? `data: ${JSON.stringify(data)}` : line).join(newline);
}

class Lines {
  constructor() { this.open = null; this.quote = false; this.reset(); }
  reset() { this.beginning = true; this.leading = 0; this.character = null; this.run = 0; this.after = false; this.tail = false; this.valid = true; this.backtickInInfo = false; this.blank = true; this.first = true; }
  accept(character) {
    if (character === '\n') {
      if (this.blank) this.quote = false;
      if (this.valid && this.run >= 3) {
        if (!this.open && !(this.character === '`' && this.backtickInInfo)) this.open = { character: this.character, count: this.run };
        else if (this.open && this.character === this.open.character && this.run >= this.open.count && !this.tail) this.open = null;
      }
      this.reset(); return;
    }
    this.beginning = false;
    if (!/[ \t\r]/.test(character)) {
      this.blank = false;
      if (this.first && character === '>' && this.leading <= 3) this.quote = true;
      this.first = false;
    }
    if (!this.valid) return;
    if (!this.character) {
      if (character === ' ' && this.leading < 3) { this.leading++; return; }
      if (character === '`' || character === '~') { this.character = character; this.run = 1; return; }
      this.valid = false; return;
    }
    if (!this.after && character === this.character) { this.run++; return; }
    this.after = true;
    if (!/[ \t\r]/.test(character)) this.tail = true;
    if (character === '`') this.backtickInInfo = true;
  }
}

class Tail {
  constructor(lines) { this.lines = lines; this.pending = ''; this.stage = 'at'; }
  feed(text) {
    let visible = '';
    for (const character of text) {
      if (this.pending) {
        const digit = /[0-9]/.test(character);
        const accepts = this.stage === 'at' ? /[1-9]/.test(character) : this.stage === 'digits' ? digit || character === '@' : /[ \t\r\n]/.test(character);
        if (accepts) {
          this.pending += character;
          if (this.stage === 'at') this.stage = 'digits';
          else if (this.stage === 'digits' && character === '@') this.stage = 'trailing';
        } else {
          visible += this.pending; this.pending = '';
          if (this.lines.beginning && !this.lines.open && !this.lines.quote && character === '@') { this.pending = '@'; this.stage = 'at'; }
          else visible += character;
        }
      } else if (this.lines.beginning && !this.lines.open && !this.lines.quote && character === '@') { this.pending = '@'; this.stage = 'at'; }
      else visible += character;
      this.lines.accept(character); if (this.pending.length > HOLD_LIMIT) throw new Error('DCP output held suffix limit');
    }
    return visible;
  }
  candidate() { return !!this.pending && this.stage === 'trailing'; }
  release(drop) { const value = drop && this.candidate() ? '' : this.pending; this.pending = ''; return value; }
}

export function compactContext(body) {
  const system = typeof body.system === 'string' ? body.system : Array.isArray(body.system) ? body.system.filter((part) => part.type === 'text').map((part) => part.text).join('\n') : '';
  if (!system.includes('environment-injected metadata') || !system.includes('`@b1@`') || !system.includes('`@blocked@`') || !system.includes('context management')) return false;
  let last = 0, count = 0;
  for (const message of body.messages ?? []) {
    const parts = typeof message.content === 'string' ? [message.content] : Array.isArray(message.content) ? message.content.filter((part) => part.type === 'text').map((part) => part.text) : [];
    let reference = null;
    for (const text of parts) {
      if (typeof text !== 'string') continue;
      const footer = /(?:^|\n)@([1-9][0-9]*)@(?: \[(?:low|medium|high)\])?$/.exec(text);
      if (!footer) continue;
      const lines = new Lines(); for (const character of text.slice(0, footer.index + (footer[0].startsWith('\n') ? 1 : 0))) lines.accept(character);
      if (lines.open || lines.quote) continue;
      const value = Number(footer[1]);
      if (!Number.isSafeInteger(value) || reference !== null && reference !== value) return false;
      reference = value;
    }
    if (reference === null) continue;
    if (reference <= last) return false;
    last = reference; count++;
  }
  return count >= 2;
}

export async function supportsAnthropic(response, signal) {
  const reader = response.clone().body.getReader(), decoder = new TextDecoder('utf-8', { fatal: true });
  const buffer = new Uint8Array(FRAME_LIMIT);
  let size = 0, bytes = 0, frames = 0;
  let listener;
  const aborted = new Promise((_, reject) => { listener = () => reject(signal.reason); signal.addEventListener('abort', listener, { once: true }); });
  try {
    signal.throwIfAborted();
    for (;;) {
      const next = await Promise.race([reader.read(), aborted]);
      if (next.done) return false;
      for (const byte of next.value) {
        if (bytes++ >= FRAME_LIMIT || size >= FRAME_LIMIT) return false;
        buffer[size++] = byte;
        if (!delimited(buffer, size)) continue;
        if (++frames > 32) return false;
        const lines = decoder.decode(buffer.subarray(0, size)).replace(/\r\n/g, '\n').split('\n'); size = 0;
        const names = lines.filter((line) => line.startsWith('event:')).map((line) => line.slice(6).trim());
        const values = lines.filter((line) => line.startsWith('data:')).map((line) => line.slice(5).replace(/^ /, ''));
        if (!values.length) continue;
        const data = JSON.parse(values.join('\n'));
        if (names.length > 1 || names.length === 1 && names[0] !== data?.type) return false;
        if (data?.type === 'ping') continue;
        return data?.type === 'message_start' && data.message?.type === 'message' && data.message?.role === 'assistant';
      }
    }
  } catch { return false; }
  finally { signal.removeEventListener('abort', listener); void reader.cancel().catch(() => {}); try { reader.releaseLock(); } catch {} }
}

export function filterAnthropic(response, { signal, onFinalize = () => {} } = {}) {
  signal?.throwIfAborted();
  const reader = response.body.getReader(), decoder = new TextDecoder('utf-8', { fatal: true }), lines = new Lines();
  const blocks = new Map();
  let output = [], tail = null, textIndex = null, held = [], heldBytes = 0;
  let frameBuffer = new Uint8Array(FRAME_LIMIT), frameBytes = 0;
  let phase = 'new', reason = null, openIndex = null, eof = false, finalized = false, controller, reading;
  let chunk = null, offset = 0, frames = 0, removed = false, providerError = false;
  const emit = (value) => output.push(encoder.encode(value));
  function releaseLock() { try { reader.releaseLock(); } catch {} }
  function finish(status, cancelReason) {
    if (finalized) return;
    finalized = true; signal?.removeEventListener('abort', abort);
    if (status !== 'completed') void reader.cancel(cancelReason).catch(() => {});
    if (reading) void reading.then(releaseLock, releaseLock); else releaseLock();
    frameBuffer = null; frameBytes = 0; output = []; held = []; heldBytes = 0; tail = null; chunk = null; blocks.clear();
    try { onFinalize({ status, removed }); } catch {}
  }
  function abort() { if (!finalized) { controller.error(signal.reason); finish('cancelled', signal.reason); } }
  function queue(raw) { heldBytes += Buffer.byteLength(raw); if (heldBytes + (tail?.pending.length ?? 0) > HOLD_LIMIT) throw new Error('DCP output held control limit'); held.push(raw); }
  function flush(drop = false) {
    if (tail) {
      if (drop && tail.candidate()) removed = true;
      const value = tail.release(drop); if (value) emit(delta(textIndex, value));
    }
    for (const value of held) emit(value);
    held = []; heldBytes = 0; tail = null; textIndex = null;
  }
  function accept(raw) {
    if (++frames > 131072) throw new Error('DCP output frame count limit');
    bounded(raw, FRAME_LIMIT);
    const parts = raw.replace(/\r\n/g, '\n').trimEnd().split('\n');
    const names = parts.filter((line) => line.startsWith('event:')).map((line) => line.slice(6).trim());
    const values = parts.filter((line) => line.startsWith('data:')).map((line) => line.slice(5).replace(/^ /, ''));
    if (!values.length) { if (held.length) queue(raw); else emit(raw); return; }
    const data = JSON.parse(values.join('\n'));
    if (!data || typeof data.type !== 'string' || names.length > 1 || names.length === 1 && names[0] !== data.type) throw new Error('DCP output unsupported SSE envelope');
    if (phase === 'stopped' || providerError) throw new Error('DCP output data after terminal event');
    if (data.type === 'ping') { if (held.length) queue(raw); else emit(raw); return; }
    if (data.type === 'error') {
      if (phase === 'finishing') throw new Error('DCP output provider error after finish');
      flush(false); providerError = true; emit(raw); return;
    }
    if (data.type === 'message_start') { if (phase !== 'new' || data.message?.type !== 'message' || data.message?.role !== 'assistant' || !Array.isArray(data.message.content) || data.message.content.length) throw new Error('DCP output invalid message'); phase = 'content'; emit(raw); return; }
    if (phase === 'new') throw new Error('DCP output missing message start');
    if (data.type === 'content_block_start') {
      if (phase !== 'content' || openIndex !== null || !Number.isSafeInteger(data.index) || data.index < 0 || blocks.has(data.index) || blocks.size >= 256) throw new Error('DCP output invalid block start');
      const block = data.content_block;
      if (!block || !['text', 'tool_use', 'thinking', 'redacted_thinking'].includes(block.type) || block.type === 'tool_use' && (typeof block.id !== 'string' || !block.id || typeof block.name !== 'string' || !block.name || !block.input || typeof block.input !== 'object' || Array.isArray(block.input)) || block.type === 'thinking' && typeof block.thinking !== 'string' || block.type === 'redacted_thinking' && typeof block.data !== 'string') throw new Error('DCP output unsupported block shape');
      flush(false); openIndex = data.index; blocks.set(data.index, { type: data.content_block?.type, open: true });
      if (data.content_block?.type === 'text') {
        if (typeof data.content_block.text !== 'string') throw new Error('DCP output invalid text start');
        textIndex = data.index; tail = new Tail(lines);
        emit(replaced(raw, { ...data, content_block: { ...data.content_block, text: tail.feed(data.content_block.text) } }));
      } else emit(raw);
      return;
    }
    if (data.type === 'content_block_delta') {
      if (phase !== 'content' || openIndex !== data.index || !blocks.get(data.index)?.open) throw new Error('DCP output invalid block delta');
      if (data.delta?.type === 'text_delta') {
        if (!tail || textIndex !== data.index || typeof data.delta.text !== 'string') throw new Error('DCP output invalid text delta');
        emit(replaced(raw, { ...data, delta: { ...data.delta, text: tail.feed(data.delta.text) } }));
      } else {
        const kind = blocks.get(data.index).type, value = data.delta;
        if (!value || !(kind === 'tool_use' && value.type === 'input_json_delta' && typeof value.partial_json === 'string' || kind === 'thinking' && value.type === 'thinking_delta' && typeof value.thinking === 'string' || kind === 'thinking' && value.type === 'signature_delta' && typeof value.signature === 'string')) throw new Error('DCP output unsupported block delta');
        emit(raw);
      }
      return;
    }
    if (data.type === 'content_block_stop') {
      if (phase !== 'content' || openIndex !== data.index || !blocks.get(data.index)?.open) throw new Error('DCP output invalid block stop');
      blocks.get(data.index).open = false; openIndex = null;
      if (tail && data.index === textIndex && tail.candidate()) queue(raw);
      else { flush(false); emit(raw); }
      return;
    }
    if (data.type === 'message_delta') {
      if (phase !== 'content' || openIndex !== null) throw new Error('DCP output finish before block close');
      if (data.delta?.stop_reason != null) {
        if (typeof data.delta.stop_reason !== 'string') throw new Error('DCP output invalid finish');
        reason = data.delta.stop_reason; phase = 'finishing';
      }
      if (phase === 'finishing' || held.length) queue(raw); else emit(raw);
      return;
    }
    if (data.type === 'message_stop') {
      if (phase !== 'finishing' || openIndex !== null || reason === null) throw new Error('DCP output missing finish');
      queue(raw); phase = 'stopped'; return;
    }
    throw new Error('DCP output unsupported event');
  }
  let body;
  try {
    body = new ReadableStream({
      start(value) { controller = value; signal?.addEventListener('abort', abort, { once: true }); if (signal?.aborted) abort(); },
      async pull(value) {
        try {
          while (!output.length && !eof && !finalized) {
            if (providerError) { eof = true; break; }
            if (chunk && offset < chunk.byteLength) {
              while (offset < chunk.byteLength) {
                if (frameBytes >= FRAME_LIMIT) throw new Error('DCP output framing limit');
                frameBuffer[frameBytes++] = chunk[offset++];
                if (!delimited(frameBuffer, frameBytes)) continue;
                const raw = decoder.decode(frameBuffer.subarray(0, frameBytes)); frameBytes = 0;
                accept(raw); break;
              }
              continue;
            }
            chunk = null; reading = reader.read();
            let next; try { next = await reading; } finally { reading = null; }
            if (finalized) return;
            if (next.done) {
              if (decoder.decode(frameBuffer.subarray(0, frameBytes)).trim() || phase !== 'stopped') throw new Error('DCP output truncated response');
              flush(reason === 'end_turn'); eof = true; break;
            }
            chunk = next.value; offset = 0;
          }
          if (finalized) return;
          if (output.length) value.enqueue(output.shift());
          else if (eof) { value.close(); finish(providerError ? 'provider-error' : 'completed'); }
        } catch (error) { if (!finalized) { value.error(error); finish('failed', error); } }
      },
      cancel(reason) { finish('cancelled', reason); },
    });
    const headers = new Headers(response.headers);
    for (const name of ['content-length', 'content-md5', 'digest', 'content-digest', 'repr-digest', 'etag']) headers.delete(name);
    return new Response(body, { status: response.status, statusText: response.statusText, headers });
  } catch (error) { finish('failed', error); throw error; }
}
