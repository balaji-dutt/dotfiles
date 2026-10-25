import { validateOptions, record } from './options.mjs';
import { credentialResolver, check, cancelled } from './credentials.mjs';
import { search } from './transport.mjs';

export default {
  id: 'dotfiles-websearch-cited-compat',
  server: async () => ({}),
  async setup(ctx) {
    if (ctx.options?.enabled !== true || !/^v?2\.\d+\.\d+(?:[-+].*)?$/.test(ctx.app?.version ?? '')) return;
    if (typeof ctx.tool?.transform !== 'function' || typeof ctx.integration?.connection?.active !== 'function' || typeof ctx.integration?.connection?.resolve !== 'function') return;
    const options = validateOptions(ctx.options);
    const disposal = new AbortController();
    const credentials = credentialResolver(ctx);
    let active = 0;
    const registration = await ctx.tool.transform((editor) => {
      if (disposal.signal.aborted) return;
      editor.add({
        name: 'websearch_cited',
        description: 'Performs a Gemini-style grounded web search: returns a concise digest with inline citations and a Sources list of URLs. NOTE: for LLM rate limits, DO NOT parallel this tool > 5',
        input: { type: 'object', properties: { query: { type: 'string', minLength: 1 } }, required: ['query'], additionalProperties: false },
        async execute(input, context) {
          if (!record(input) || Object.keys(input).length !== 1 || Object.keys(input)[0] !== 'query' || typeof input.query !== 'string' || !input.query.trim()) throw new Error('websearch_cited requires only a nonempty query string.');
          if (!context?.signal || active >= 128) throw new Error('websearch_cited unavailable.');
          const signal = AbortSignal.any([context.signal, disposal.signal, AbortSignal.timeout(30_000)]);
          check(signal);
          active++;
          try {
            for (const selection of options.selections) {
              check(signal);
              let auth;
              try {
                auth = await credentials(selection, signal);
                check(signal);
                const text = await search(selection, auth, input.query.trim(), signal);
                check(signal);
                return { content: [{ type: 'text', text }] };
              } catch {
                if (signal.aborted) throw cancelled();
              } finally { auth = undefined; }
            }
            throw new Error('websearch_cited failed for all configured selections.');
          } finally { active--; }
        },
      });
    });
    return async () => {
      if (disposal.signal.aborted) return;
      disposal.abort();
      await registration?.dispose?.();
    };
  },
};
