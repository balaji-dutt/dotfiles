import assert from "node:assert/strict";

export function sessionCreatePayload(generation, directory) {
  assert.ok(generation === 1 || generation === 2, "unsupported host generation");
  return {
    title: "Synthetic DCP qualification",
    ...(generation === 2 ? { agent: "build", location: { directory } } : {}),
  };
}
