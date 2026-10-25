export const failure = () => new Error('websearch_cited credential unavailable.');
export const cancelled = () => new Error('websearch_cited request cancelled.');
export function check(signal) { if (signal.aborted) throw cancelled(); }
export async function waiting(operation, signal) {
  check(signal);
  let listener;
  const abort = new Promise((_, reject) => {
    listener = () => reject(cancelled());
    signal.addEventListener('abort', listener, { once: true });
  });
  try {
    const result = await Promise.race([Promise.resolve().then(() => { check(signal); return operation(); }), abort]);
    check(signal);
    return result;
  } finally { signal.removeEventListener('abort', listener); }
}
const token = (value) => typeof value === 'string' && value.trim() && !/\s/.test(value.trim()) ? value.trim() : undefined;
export function credentialResolver(ctx) {
  const pending = new Map();
  function resolve(connection) {
    const key = connection.type === 'credential' ? `credential:${connection.id}` : `env:${connection.name}`;
    if (pending.has(key)) return pending.get(key);
    if (pending.size >= 32) throw failure();
    const promise = Promise.resolve().then(() => ctx.integration.connection.resolve(connection)).catch(() => { throw failure(); });
    pending.set(key, promise);
    void promise.then(() => pending.delete(key), () => pending.delete(key));
    return promise;
  }
  return async function credentials(selection, signal) {
    for (const source of selection.sources) {
      check(signal);
      try {
        if (source.type === 'env') {
          const key = token(process.env[source.name]);
          if (key) return { token: key, oauth: false };
          continue;
        }
        const connection = await waiting(() => ctx.integration.connection.active(source.integrationID), signal);
        check(signal);
        if (!connection) continue;
        if (connection.type === 'credential') {
          if (typeof connection.id !== 'string' || !connection.id || connection.method !== source.kind) throw failure();
        } else if (connection.type !== 'env' || source.kind !== 'key' || typeof connection.name !== 'string' || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(connection.name)) throw failure();
        if (connection.method === 'oauth' && source.acknowledgeRefresh !== true) throw failure();
        const value = await waiting(() => resolve(connection), signal);
        check(signal);
        if (value?.type !== source.kind) throw failure();
        if (value.type === 'key') {
          const key = token(value.key);
          if (!key) throw failure();
          return { token: key, oauth: false };
        }
        if (value.methodID !== source.methodID || !['chatgpt-browser', 'chatgpt-headless'].includes(value.methodID) || !Number.isFinite(value.expires) || value.expires <= Date.now()) throw failure();
        const access = token(value.access);
        const accountID = value.metadata?.accountID ?? value.metadata?.accountId;
        if (!access || accountID !== undefined && (typeof accountID !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(accountID))) throw failure();
        return { token: access, oauth: true, accountID };
      } catch {
        check(signal);
      }
    }
    throw failure();
  };
}
