import { parse } from "jsonc-parser";
import picomatch from "picomatch";

const events = new Set(["file.edited", "file.deleted", "file.renamed", "file.moved"]);

export function parsePolicy(text, capabilities = {}) {
  const errors = [];
  const value = parse(text, errors, { allowTrailingComma: true });
  if (errors.length || !value || typeof value !== "object" || Array.isArray(value))
    throw new Error("invalid-policy");
  for (const key of [
    "reviewerAgent",
    "resultMarkerPrefix",
    "sentinelBase",
    "enforcerStateBase",
    "reviewLabel",
  ]) {
    if (typeof value[key] !== "string" || !value[key].trim() || value[key].length > 200)
      throw new Error(`invalid-policy-${key}`);
  }
  if (!/^[A-Za-z0-9_]+$/.test(value.resultMarkerPrefix)) throw new Error("invalid-marker-prefix");
  for (const key of ["sentinelBase", "enforcerStateBase"]) {
    if (!/^[A-Za-z0-9_.-]+$/.test(value[key]) || value[key].includes(".."))
      throw new Error("invalid-policy-basename");
  }
  const patterns = value.exemptPaths ?? [];
  const watch = value.watchEvents ?? ["file.edited"];
  if (
    !Array.isArray(patterns) ||
    patterns.some((p) => typeof p !== "string" || !p || p.length > 4096) ||
    !Array.isArray(watch) ||
    watch.some((e) => !events.has(e))
  )
    throw new Error("invalid-policy-lists");
  for (const key of ["shellObservation", "bareMarkerCompatibility"]) {
    if (capabilities[key] !== undefined && typeof capabilities[key] !== "boolean")
      throw new Error("invalid-capability");
  }
  const positive = patterns
    .filter((p) => !p.startsWith("!"))
    .map((p) => picomatch(p, { dot: true }));
  const negative = patterns
    .filter((p) => p.startsWith("!"))
    .map((p) => picomatch(p.slice(1), { dot: true }));
  return Object.freeze({
    reviewerAgent: value.reviewerAgent,
    resultMarkerPrefix: value.resultMarkerPrefix,
    sentinelBase: value.sentinelBase,
    enforcerStateBase: value.enforcerStateBase,
    reviewLabel: value.reviewLabel,
    debugEnvVar: typeof value.debugEnvVar === "string" ? value.debugEnvVar : "",
    shellObservation: capabilities.shellObservation === true,
    bareMarkerCompatibility: capabilities.bareMarkerCompatibility === true,
    isExempt: (file) =>
      positive.some((match) => match(file)) && !negative.some((match) => match(file)),
    watches: (kind) => watch.includes(kind),
  });
}
