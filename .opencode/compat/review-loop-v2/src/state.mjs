import { createHash } from "node:crypto";

export const LIMITS = Object.freeze({
  roots: 128,
  paths: 4096,
  bytes: 2 * 1024 * 1024,
  lockMs: 2000,
  associations: 128,
  hops: 16,
  snapshotBytes: 64 * 1024 * 1024,
  gitMs: 15000,
});
export const digest = (value) => createHash("sha256").update(value).digest("hex");
export const emptyState = () => ({ schema: 1, roots: {} });

export function safeRelative(file) {
  return (
    typeof file === "string" &&
    file.length > 0 &&
    file.length <= 4096 &&
    !file.includes("\0") &&
    !file.includes("\\") &&
    !file.startsWith("/") &&
    !/^[A-Za-z]:/.test(file) &&
    file.split("/").every((part) => part && part !== "." && part !== "..")
  );
}

export function validate(state) {
  const record = (value) => value && typeof value === "object" && !Array.isArray(value);
  if (!record(state) || state.schema !== 1 || !record(state.roots))
    throw new Error("corrupt-state");
  if (Object.keys(state.roots).length > LIMITS.roots) throw new Error("root-limit");
  let count = 0;
  for (const [key, root] of Object.entries(state.roots)) {
    if (
      !/^[a-f0-9]{64}$/.test(key) ||
      !record(root) ||
      typeof root.worktree !== "string" ||
      !record(root.gates)
    )
      throw new Error("corrupt-root");
    for (const [token, gate] of Object.entries(root.gates)) {
      if (
        !/^v2\.[a-f0-9]{64}$/.test(token) ||
        !record(gate) ||
        typeof gate.sessionID !== "string" ||
        !gate.sessionID ||
        !Number.isSafeInteger(gate.version) ||
        gate.version < 1 ||
        !Array.isArray(gate.pending) ||
        gate.pending.some((file) => !safeRelative(file)) ||
        new Set(gate.pending).size !== gate.pending.length
      )
        throw new Error("corrupt-gate");
      count += gate.pending.length;
      if (gate.admission !== undefined) {
        const a = gate.admission;
        if (
          !record(a) ||
          !/^msg_[A-Za-z0-9_-]+$/.test(a.id) ||
          !Number.isSafeInteger(a.version) ||
          a.version < 1 ||
          !Number.isSafeInteger(a.attempts) ||
          a.attempts < 0 ||
          a.attempts > 3 ||
          !["pending", "admitted", "exhausted"].includes(a.status) ||
          !Number.isFinite(a.nextAt) ||
          !record(a.payload) ||
          a.payload.id !== a.id ||
          a.payload.sessionID !== gate.sessionID ||
          typeof a.payload.text !== "string"
        )
          throw new Error("corrupt-admission");
      }
    }
  }
  if (count > LIMITS.paths) throw new Error("path-limit");
  if (Buffer.byteLength(JSON.stringify(state)) > LIMITS.bytes) throw new Error("state-byte-limit");
  return state;
}

export function mark(state, root, sessionID, paths) {
  if (!paths.length || paths.some((file) => !safeRelative(file)))
    throw new Error("invalid-pending-path");
  const token = `v2.${digest(`${root.key}\0${sessionID}`)}`;
  const record = (state.roots[root.key] ??= { worktree: root.worktree, gates: {} });
  if (record.worktree !== root.worktree) throw new Error("root-mismatch");
  const gate = (record.gates[token] ??= { sessionID, version: 0, pending: [] });
  gate.version++;
  gate.pending = [...new Set([...gate.pending, ...paths])].sort();
  validate(state);
  return token;
}
