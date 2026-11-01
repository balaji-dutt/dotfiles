import { randomUUID } from "node:crypto";
import { tokenKey } from "./grammar.mjs";

export class Admission {
  constructor({ store, root, policy, submit, diagnostic, now = Date.now, timers = globalThis }) {
    Object.assign(this, { store, root, policy, submit, diagnostic, now, timers });
    this.pending = new Map();
    this.inFlight = new Set();
    this.active = true;
  }

  schedule(token, delay = 500) {
    if (!this.active || this.pending.has(token) || this.inFlight.has(token)) return;
    const timer = this.timers.setTimeout(() => {
      this.pending.delete(token);
      void this.run(token).catch((error) => this.diagnostic(error.message));
    }, delay);
    timer?.unref?.();
    this.pending.set(token, timer);
  }

  async run(token) {
    if (!this.active || this.inFlight.has(token)) return;
    this.inFlight.add(token);
    let retry;
    let exhausted = false;
    try {
      const current = (await this.store.read()).roots[this.root.key]?.gates[token];
      if (!this.active || !current?.pending.length) return;
      const existing = current.admission;
      if (existing?.version === current.version) {
        if (existing.status === "admitted" || existing.status === "exhausted") return;
        if (existing.nextAt > this.now()) {
          retry = existing.nextAt - this.now();
          return;
        }
      }
      let saved;
      await this.store.update((state) => {
        const gate = state.roots[this.root.key]?.gates[token];
        if (!gate || gate.version !== current.version) return;
        if (gate.admission?.version !== gate.version) {
          const id = `msg_${randomUUID()}`;
          const text = `@${this.policy.reviewerAgent}\n${this.policy.reviewLabel} review required.\n${tokenKey(this.policy.resultMarkerPrefix)}=${token}\nPending paths:\n${gate.pending.map((file) => `- ${file}`).join("\n")}\nReview the changes. End with exactly ${this.policy.resultMarkerPrefix}=PASS or ${this.policy.resultMarkerPrefix}=FAIL.\nGate clearing is best-effort, not verified review coverage.`;
          gate.admission = {
            id,
            version: gate.version,
            payload: { id, sessionID: gate.sessionID, text, delivery: "queue", resume: true },
            attempts: 0,
            status: "pending",
            nextAt: 0,
          };
        }
        const a = gate.admission;
        if (a.status !== "pending") return;
        if (a.nextAt > this.now()) {
          retry = a.nextAt - this.now();
          return;
        }
        if (a.attempts >= 3) {
          a.status = "exhausted";
          a.lastError = "manual-retry-required";
          exhausted = true;
          return;
        }
        a.attempts++;
        a.nextAt = this.now() + Math.min(4000, 1000 * 2 ** (a.attempts - 1));
        saved = structuredClone(a);
      });
      if (!saved) {
        if (this.active && exhausted) this.diagnostic("manual-retry-required");
        return;
      }
      if (!this.active) return;
      let admitted = false;
      try {
        const result = await this.submit(structuredClone(saved.payload));
        admitted =
          result?.id === saved.id &&
          result.sessionID === saved.payload.sessionID &&
          result.type === "user";
      } catch {
        admitted = false;
      }
      if (!this.active) return;
      await this.store.update((state) => {
        const gate = state.roots[this.root.key]?.gates[token];
        const a = gate?.admission;
        if (gate?.version !== saved.version || a?.id !== saved.id || a.status !== "pending") return;
        if (admitted) a.status = "admitted";
        else if (a.attempts >= 3) {
          a.status = "exhausted";
          a.lastError = "manual-retry-required";
        } else {
          a.lastError = "admission-rejected-or-uncertain";
          retry = Math.max(0, a.nextAt - this.now());
        }
      });
      if (!admitted)
        this.diagnostic(
          saved.attempts >= 3 ? "manual-retry-required" : "admission-rejected-or-uncertain",
        );
    } finally {
      this.inFlight.delete(token);
      if (retry !== undefined && this.active) this.schedule(token, retry);
    }
  }

  dispose() {
    this.active = false;
    for (const timer of this.pending.values()) this.timers.clearTimeout(timer);
    this.pending.clear();
  }
}
