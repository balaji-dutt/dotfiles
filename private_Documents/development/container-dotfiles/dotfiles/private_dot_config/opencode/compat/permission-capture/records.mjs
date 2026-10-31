export const LIMITS = Object.freeze({ inputText: 32768, text: 8192, array: 64, record: 65536, queued: 128,
  dedup: 4096, file: 8 * 1024 * 1024, response: 2 * 1024 * 1024, handles: 16 });

export const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const secret = '(?=[A-Za-z0-9_-]*(?:token|secret|password|passwd|api[_-]?key|credential|authorization))(?=(?<secretKey>[A-Za-z0-9_-]+))\\k<secretKey>';
const patterns = [
  [new RegExp(`"(${secret}\\s*=)(?:\\\\.|[^"\\\\])*"`, 'gi'), '$1[REDACTED]'],
  [new RegExp(`'(${secret}\\s*=)[^']*'`, 'gi'), '$1[REDACTED]'],
  [/\bBearer\s+[A-Za-z0-9._~+\/-]+=*/gi, 'Bearer [REDACTED]'],
  [/\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,})\b/g, '[REDACTED]'],
  [/(https?:\/\/)[^\s/@]+@/gi, '$1[REDACTED]@'],
  [new RegExp(`([?&]${secret}=)[^&#\\s"']*`, 'gi'), '$1[REDACTED]'],
  [new RegExp(`((?<![A-Za-z0-9_-])${secret}\\s*=\\s*)(?:"(?:\\\\.|[^"\\\\])*"|'[^']*'|[^\\s;]+)`, 'gi'), '$1[REDACTED]'],
  [new RegExp(`((?<![A-Za-z0-9_-])--${secret}(?:=|\\s+))(?:"(?:\\\\.|[^"\\\\])*"|'[^']*'|[^\\s;]+)`, 'gi'), '$1[REDACTED]'],
  [new RegExp(`(["']${secret}["']\\s*:\\s*)(?:"(?:\\\\.|[^"\\\\])*"|'[^']*'|[^,}\\s]+)`, 'gi'), '$1"[REDACTED]"'],
];

export function text(value, marks = {}) {
  if (typeof value !== 'string') return undefined;
  if (value.length > LIMITS.inputText || Buffer.byteLength(value) > LIMITS.inputText) {
    marks.omitted = true; marks.truncated = true;
    return '[OMITTED: raw text exceeds 32 KiB]';
  }
  let clean = value;
  for (const [pattern, replacement] of patterns) clean = clean.replace(pattern, replacement);
  if (Buffer.byteLength(clean) > LIMITS.text) {
    clean = Buffer.from(clean).subarray(0, LIMITS.text - 16).toString('utf8').replace(/\uFFFD$/u, '') + '[TRUNCATED]';
    marks.truncated = true;
  }
  return clean;
}

function strings(value, marks) {
  if (!Array.isArray(value)) return undefined;
  if (value.length > LIMITS.array) marks.truncated = true;
  const result = [];
  for (const entry of value.slice(0, LIMITS.array)) {
    if (typeof entry === 'string') result.push(text(entry, marks));
    else marks.omitted = true;
  }
  return result;
}

export function record(data, { persisted = false } = {}) {
  if (!object(data) || (persisted && data.schemaVersion !== 2) ||
      typeof data.sessionID !== 'string' || !data.sessionID ||
      typeof (persisted ? data.requestID : data.id) !== 'string' || !(persisted ? data.requestID : data.id) ||
      typeof data.action !== 'string' || !data.action || !Array.isArray(data.resources) ||
      (persisted && (typeof data.timestamp !== 'string' ||
        !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(data.timestamp)))) return undefined;
  const marks = { truncated: data.truncated === true, omitted: data.omitted === true };
  if (persisted && Object.keys(data).some(key => !['schemaVersion', 'timestamp', 'sessionID', 'requestID',
    'action', 'resources', 'save', 'message', 'source', 'metadata', 'truncated', 'omitted'].includes(key))) marks.omitted = true;
  if ((data.save !== undefined && !Array.isArray(data.save)) ||
      (data.message !== undefined && typeof data.message !== 'string') ||
      (data.metadata !== undefined && !object(data.metadata)) ||
      (data.source !== undefined && (!object(data.source) || data.source.type !== 'tool'))) marks.omitted = true;
  const result = { schemaVersion: 2, timestamp: persisted && typeof data.timestamp === 'string' &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(data.timestamp) ? data.timestamp : new Date().toISOString(),
  sessionID: text(data.sessionID, marks), requestID: text(persisted ? data.requestID : data.id, marks),
  action: text(data.action, marks), resources: strings(data.resources, marks) };
  const save = strings(data.save, marks);
  if (save) result.save = save;
  if (typeof data.message === 'string') result.message = text(data.message, marks);
  if (object(data.source) && data.source.type === 'tool') {
    result.source = { type: 'tool' };
    for (const key of ['messageID', 'id']) if (typeof data.source[key] === 'string') result.source[key] = text(data.source[key], marks);
    if (Object.keys(data.source).some(key => !['type', 'messageID', 'id'].includes(key)) ||
        ['messageID', 'id'].some(key => data.source[key] !== undefined && typeof data.source[key] !== 'string')) marks.omitted = true;
  }
  if (object(data.metadata)) {
    const metadata = {};
    for (const key of ['command', 'description', 'workdir']) {
      if (typeof data.metadata[key] === 'string') metadata[key] = text(data.metadata[key], marks);
    }
    if (Object.keys(metadata).length) result.metadata = metadata;
    if (Object.keys(data.metadata).some(key => !['command', 'description', 'workdir'].includes(key) ||
        typeof data.metadata[key] !== 'string')) marks.omitted = true;
  }
  if (marks.truncated) result.truncated = true;
  if (marks.omitted) result.omitted = true;
  if (Buffer.byteLength(JSON.stringify(result)) + 1 > LIMITS.record) {
    result.resources = []; delete result.save; delete result.message; delete result.metadata;
    result.truncated = true; result.omitted = true;
  }
  if (Buffer.byteLength(JSON.stringify(result)) + 1 > LIMITS.record) return undefined;
  return result;
}

export const counters = () => ({ observed: 0, filtered: 0, duplicate: 0, written: 0,
  dropped: 0, malformed: 0, errors: 0, gaps: 0 });
