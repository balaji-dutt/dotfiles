import { LIMITS } from "./state.mjs";
import { resolveRoot } from "./git.mjs";

const validID = (value) => typeof value === "string" && value.length > 0 && value.length <= 200;
export const callKey = (input) =>
  [input?.sessionID, input?.messageID, input?.id].every(validID)
    ? JSON.stringify([input.sessionID, input.messageID, input.id])
    : undefined;

export class Ownership {
  constructor(ctx, root, { now = Date.now, ttl = 300000 } = {}) {
    this.ctx = ctx;
    this.root = root;
    this.now = now;
    this.ttl = ttl;
    this.calls = new Map();
    this.sessions = new Map();
    this.blocked = new Set();
    this.unavailable = false;
    this.lookups = new Set();
    this.closed = false;
  }

  prune() {
    for (const [key, call] of this.calls)
      if (this.now() - call.at >= this.ttl) this.calls.delete(key);
    for (const [key, owner] of this.sessions)
      if (this.now() - owner.at >= this.ttl) this.sessions.delete(key);
  }

  async inspect(sessionID) {
    if (this.closed || this.unavailable || !validID(sessionID) || this.ctx.location.workspaceID)
      throw new Error("workspace-or-missing-session");
    const seen = new Set();
    const chain = [];
    let current = sessionID;
    for (let hops = 0; ; hops++) {
      if (hops > LIMITS.hops || seen.has(current)) throw new Error("parent-chain-unavailable");
      seen.add(current);
      if (this.blocked.has(current)) throw new Error("workspace-backed-session");
      const info = await this.lookup(current);
      if (this.closed) throw new Error("ownership-disposed");
      if (info?.id !== current || !info.location?.directory || info.location.workspaceID)
        throw new Error("session-unavailable");
      const root = await resolveRoot(info.location.directory);
      if (root.key !== this.root.key) throw new Error("conflicting-session-root");
      chain.push(info);
      if (!info.parentID) break;
      if (!validID(info.parentID)) throw new Error("invalid-parent");
      current = info.parentID;
    }
    return { info: chain[0], chain, rootSessionID: chain.at(-1).id, at: this.now() };
  }

  async before(input) {
    this.prune();
    const key = callKey(input);
    if (
      !key ||
      this.calls.has(key) ||
      this.calls.size >= LIMITS.associations ||
      typeof input.tool !== "string"
    )
      throw new Error("call-association-unavailable");
    const owner = await this.inspect(input.sessionID);
    if (this.closed) throw new Error("ownership-disposed");
    if (!this.sessions.has(input.sessionID) && this.sessions.size >= LIMITS.associations)
      throw new Error("session-association-limit");
    const call = {
      key,
      owner,
      tool: input.tool,
      input: structuredClone(input.input),
      at: this.now(),
      ids: { sessionID: input.sessionID, messageID: input.messageID, id: input.id },
    };
    this.calls.set(key, call);
    this.sessions.set(input.sessionID, owner);
    return call;
  }

  after(input) {
    this.prune();
    const key = callKey(input);
    const call = this.calls.get(key);
    if (!call || call.tool !== input.tool) throw new Error("unknown-or-expired-call");
    return call;
  }

  async child(call, sessionID) {
    const owner = await this.inspect(sessionID);
    if (
      owner.info.parentID !== call.ids.sessionID ||
      owner.rootSessionID !== call.owner.rootSessionID
    )
      throw new Error("unverified-child");
    this.prune();
    if (!this.sessions.has(sessionID) && this.sessions.size >= LIMITS.associations)
      throw new Error("session-association-limit");
    this.sessions.set(sessionID, owner);
    return owner;
  }

  known(sessionID) {
    this.prune();
    return this.sessions.get(sessionID);
  }
  async lookup(sessionID) {
    let timer;
    let cancel;
    const unavailable = new Promise((_, reject) => {
      cancel = () => reject(new Error("session-lookup-unavailable"));
      this.lookups.add(cancel);
      timer = setTimeout(cancel, LIMITS.gitMs);
      timer.unref?.();
    });
    try {
      return await Promise.race([this.ctx.session.get({ sessionID }), unavailable]);
    } finally {
      clearTimeout(timer);
      this.lookups.delete(cancel);
    }
  }
  reject(sessionID) {
    if (!validID(sessionID) || this.blocked.size >= LIMITS.associations) this.unavailable = true;
    else this.blocked.add(sessionID);
    this.sessions.delete(sessionID);
    for (const [key, call] of this.calls)
      if (call.owner.chain.some((info) => info.id === sessionID)) this.calls.delete(key);
  }
  dispose() {
    this.closed = true;
    for (const cancel of this.lookups) cancel();
    this.calls.clear();
    this.sessions.clear();
    this.blocked.clear();
  }
}
