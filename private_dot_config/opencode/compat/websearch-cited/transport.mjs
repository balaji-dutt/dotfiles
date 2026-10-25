import { check, waiting } from './credentials.mjs';

const prompt = (query) => `perform web search on "${query}". Return results with inline citations (**only** source index like [1], no URL in the answer) and end with a Sources list of URLs.`;
const empty = (query) => `No search results or information found for query: "${query}"`;
const noOutput = (query) => `Web search completed for "${query}", but no results were returned.`;
function responseText(payload, router = false) {
  if (router && typeof payload?.output_text === 'string' && payload.output_text.trim()) return payload.output_text;
  let combined = '';
  for (const item of payload?.output ?? []) {
    if (router && item?.type !== 'message') continue;
    for (const part of item?.content ?? []) {
      if (part?.type !== 'output_text') continue;
      if (typeof part.text === 'string') combined += part.text;
      else if (!router && typeof part.text?.value === 'string') combined += part.text.value;
    }
  }
  return combined;
}
function anthropic(payload, query) {
  let combined = '';
  const sources = new Map();
  for (const block of payload?.content ?? []) {
    if (block?.type !== 'text') continue;
    combined += typeof block.text === 'string' ? block.text : '';
    for (const citation of block.citations ?? []) {
      if (typeof citation?.url !== 'string' || !citation.url.trim()) continue;
      const url = citation.url.trim();
      if (!sources.has(url)) sources.set(url, { index: sources.size + 1, title: typeof citation.title === 'string' && citation.title.trim() || 'Untitled' });
      combined += `[${sources.get(url).index}]`;
    }
  }
  if (!combined.trim()) return empty(query);
  if (sources.size) combined += '\n\nSources:\n' + [...sources].map(([url, { index, title }]) => `[${index}] ${title} (${url})`).join('\n');
  return combined;
}
function google(payload, query) {
  const candidate = payload?.candidates?.[0];
  let text = (candidate?.content?.parts ?? []).filter((part) => !part?.thought && typeof part?.text === 'string').map((part) => part.text).join('');
  if (!text.trim()) return empty(query);
  const metadata = candidate?.groundingMetadata;
  const sources = metadata?.groundingChunks;
  if (!Array.isArray(sources) || !sources.length) return text;
  const insertions = (metadata.groundingSupports ?? []).filter((support) => Number.isInteger(support?.segment?.endIndex) && support.segment.endIndex >= 0 && Array.isArray(support.groundingChunkIndices)).map((support) => ({
    index: support.segment.endIndex,
    marker: [...new Set(support.groundingChunkIndices)].filter((index) => Number.isInteger(index) && index >= 0 && index < sources.length).sort((a, b) => a - b).map((index) => `[${index + 1}]`).join(''),
  })).sort((a, b) => b.index - a.index);
  const encoder = new TextEncoder(), bytes = encoder.encode(text), parts = [];
  let last = bytes.length;
  for (const insertion of insertions) {
    const position = Math.min(insertion.index, last);
    parts.unshift(bytes.subarray(position, last));
    parts.unshift(encoder.encode(insertion.marker));
    last = position;
  }
  parts.unshift(bytes.subarray(0, last));
  const joined = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
  let offset = 0;
  for (const part of parts) { joined.set(part, offset); offset += part.length; }
  text = new TextDecoder().decode(joined);
  return text + '\n\nSources:\n' + sources.map((source, index) => `[${index + 1}] ${source?.web?.title?.trim() || 'Untitled'} (${source?.web?.uri?.trim() || 'No URI'})`).join('\n');
}
async function read(response, signal) {
  const reader = response.body?.getReader();
  if (!reader) return '';
  let bytes = 0, complete = false;
  const chunks = [];
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener('abort', cancel, { once: true });
  try {
    for (;;) {
      const next = await waiting(() => reader.read(), signal);
      if (next.done) { complete = true; break; }
      bytes += next.value.byteLength;
      if (bytes > 8 * 1024 * 1024) throw new Error('websearch_cited response limit.');
      chunks.push(next.value);
    }
    const joined = new Uint8Array(bytes);
    let offset = 0;
    for (const chunk of chunks) { joined.set(chunk, offset); offset += chunk.length; }
    return new TextDecoder().decode(joined);
  } finally {
    signal.removeEventListener('abort', cancel);
    if (!complete) cancel();
    try { reader.releaseLock(); } catch {}
  }
}
export async function search(selection, auth, query, signal) {
  check(signal);
  const { transport, model, settings } = selection;
  let url, body;
  const headers = { 'Content-Type': 'application/json' };
  if (transport === 'openai') {
    url = auth.oauth ? 'https://chatgpt.com/backend-api/codex/responses' : 'https://api.openai.com/v1/responses';
    headers.Authorization = `Bearer ${auth.token}`;
    headers['OpenAI-Beta'] = 'responses=experimental';
    if (auth.oauth) {
      headers.originator = 'opencode';
      if (auth.accountID) headers['chatgpt-account-id'] = auth.accountID;
    }
    body = {
      model, instructions: 'You are an AI assistant answering a single web search query for the user.',
      input: [{ role: 'user', content: [{ type: 'input_text', text: prompt(query) }] }],
      tools: [{ type: 'web_search' }], include: ['web_search_call.action.sources'],
      store: false, stream: true, tool_choice: 'auto', parallel_tool_calls: true,
    };
    if (settings.reasoningEffort || settings.reasoningSummary) body.reasoning = { effort: settings.reasoningEffort, summary: settings.reasoningSummary };
    if (settings.textVerbosity) body.text = { verbosity: settings.textVerbosity };
  } else if (transport === 'anthropic') {
    if (auth.oauth) throw new Error('websearch_cited unsupported authentication.');
    url = 'https://api.anthropic.com/v1/messages';
    headers['x-api-key'] = auth.token;
    headers['anthropic-version'] = '2023-06-01';
    body = { model, max_tokens: 4096, messages: [{ role: 'user', content: query }], tools: [{ type: 'web_search_20260209', name: 'web_search' }] };
  } else if (transport === 'google') {
    if (auth.oauth) throw new Error('websearch_cited unsupported authentication.');
    url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`;
    headers['x-goog-api-key'] = auth.token;
    headers['User-Agent'] = 'antigravity/1.11.5 windows/amd64';
    headers['X-Goog-Api-Client'] = 'google-cloud-sdk vscode_cloudshelleditor/0.1';
    headers['Client-Metadata'] = '{"ideType":"IDE_UNSPECIFIED","platform":"PLATFORM_UNSPECIFIED","pluginType":"GEMINI"}';
    body = { contents: [{ role: 'user', parts: [{ text: query }] }], tools: [{ googleSearch: {} }] };
  } else {
    if (auth.oauth) throw new Error('websearch_cited unsupported authentication.');
    url = 'https://openrouter.ai/api/v1/responses';
    headers.Authorization = `Bearer ${auth.token}`;
    body = { model, input: prompt(query), plugins: [{ id: 'web', search_prompt: prompt(query) }], store: false, stream: false };
  }
  const response = await waiting(() => {
    const request = fetch(url, { method: 'POST', headers, body: JSON.stringify(body), signal, redirect: 'error' });
    void request.then((late) => { if (signal.aborted) void late.body?.cancel().catch(() => {}); }, () => {});
    return request;
  }, signal);
  check(signal);
  if (!response.ok) { void response.body?.cancel().catch(() => {}); throw new Error('websearch_cited provider request failed.'); }
  const raw = await read(response, signal);
  check(signal);
  let payload;
  if (transport === 'openai' && !raw.trim().startsWith('{') && !raw.trim().startsWith('[')) {
    for (const line of raw.split('\n')) {
      if (!line.startsWith('data: ')) continue;
      try {
        const event = JSON.parse(line.slice(6));
        if (['response.done', 'response.completed'].includes(event.type)) { payload = event.response; break; }
      } catch {}
    }
    if (!payload) throw new Error('websearch_cited invalid response.');
  } else payload = JSON.parse(raw);
  if (transport === 'anthropic') return anthropic(payload, query);
  if (transport === 'google') return google(payload, query);
  const text = responseText(payload, transport === 'openrouter');
  return text.trim() ? text : noOutput(query);
}
