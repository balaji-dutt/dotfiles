const invalid = () => { throw new Error('websearch_cited invalid options.'); };
export const record = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
function fields(value, allowed) {
  if (!record(value) || Object.keys(value).some((key) => !allowed.includes(key))) invalid();
}
const identifier = (value) => typeof value === 'string' && /^[a-z][a-z0-9-]{0,63}$/.test(value);
const methods = ['chatgpt-browser', 'chatgpt-headless'];
const transports = ['openai', 'anthropic', 'google', 'openrouter'];
function settings(value, transport) {
  const allowed = transport === 'openai' ? {
    reasoningEffort: ['none', 'minimal', 'low', 'medium', 'high', 'xhigh'],
    reasoningSummary: ['auto', 'concise', 'detailed'],
    textVerbosity: ['low', 'medium', 'high'],
  } : {};
  fields(value, Object.keys(allowed));
  for (const [key, entry] of Object.entries(value)) if (!allowed[key].includes(entry)) invalid();
  return { ...value };
}
function source(value, selection) {
  if (value?.type === 'env') {
    fields(value, ['type', 'name']);
    if (typeof value.name !== 'string' || !/^[A-Z_][A-Z0-9_]{0,127}$/.test(value.name)) invalid();
    if (selection.id === 'anthropic-api' && value.name !== 'ANTHROPIC_API_KEY') invalid();
  } else if (value?.type === 'integration') {
    fields(value, ['type', 'integrationID', 'kind', 'methodID', 'acknowledgeRefresh']);
    if (!transports.includes(value.integrationID) || value.integrationID !== selection.transport || selection.id === 'anthropic-api') invalid();
    if (value.kind === 'oauth') {
      if (selection.transport !== 'openai' || !methods.includes(value.methodID) || value.acknowledgeRefresh !== true) invalid();
    } else if (value.kind !== 'key' || 'methodID' in value || 'acknowledgeRefresh' in value) invalid();
  } else invalid();
  return { ...value };
}
export function validateOptions(value) {
  fields(value, ['enabled', 'version', 'selections']);
  if (typeof value.enabled !== 'boolean' || value.version !== 1 || !Array.isArray(value.selections) || value.selections.length < 1 || value.selections.length > 16) invalid();
  const ids = new Set();
  const selections = Array.from(value.selections, (entry) => {
    fields(entry, ['id', 'transport', 'model', 'settings', 'sources']);
    if (!identifier(entry.id) || ids.has(entry.id) || !transports.includes(entry.transport)) invalid();
    if (entry.id === 'anthropic-api' && entry.transport !== 'anthropic') invalid();
    ids.add(entry.id);
    if (typeof entry.model !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/.test(entry.model) || entry.model.includes('://')) invalid();
    if (!Array.isArray(entry.sources) || entry.sources.length < 1 || entry.sources.length > 8) invalid();
    const sources = Array.from(entry.sources, (item) => source(item, entry));
    const keys = sources.map((item) => item.type === 'env' ? `env:${item.name}` : `integration:${item.integrationID}`);
    if (new Set(keys).size !== keys.length) invalid();
    return { id: entry.id, transport: entry.transport, model: entry.model, settings: settings(entry.settings ?? {}, entry.transport), sources };
  });
  return { enabled: value.enabled, version: 1, selections };
}
