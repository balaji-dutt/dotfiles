const supported = value => Number(/^v?(\d+)\.\d+\.\d+(?:[-+].*)?$/.exec(value ?? '')?.[1]) >= 2;
const prefix = '<dotfiles-agent-identity>';
const suffix = '</dotfiles-agent-identity>';
const owned = part => part?.type === 'text' && typeof part.text === 'string' &&
  /^<dotfiles-agent-identity>\{"agent":"[A-Za-z0-9._:@+/-]+"\}<\/dotfiles-agent-identity>$/.test(part.text);

export default {
  id: 'dotfiles-agent-identity-compat',
  server: async () => ({}),
  async setup(ctx) {
    if (ctx.options?.enabled !== true || !supported(ctx.app?.version) || typeof ctx.session?.hook !== 'function') return;
    let disposed = false;
    const registration = await ctx.session.hook('context', request => {
      if (disposed || !Array.isArray(request.system) || typeof request.agent !== 'string' ||
          !/^[A-Za-z0-9][A-Za-z0-9._:@+/-]{0,127}$/.test(request.agent)) return;
      const text = `${prefix}${JSON.stringify({ agent: request.agent })}${suffix}`;
      const parts = request.system.filter(owned);
      if (parts.length === 1 && parts[0].text === text) return;
      request.system = request.system.filter(part => !owned(part));
      request.system.push({ type: 'text', text });
    });
    return async () => { if (disposed) return; disposed = true; await registration?.dispose?.(); };
  },
};
