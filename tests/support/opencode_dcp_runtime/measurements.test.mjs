import assert from "node:assert/strict";
import { test } from "node:test";
import { qualificationLedger, v2AskFailure } from "./measurements.mjs";

const error = "DCP: compress permission 'ask' is not supported by OpenCode V2's public plugin API yet. Compression was not performed.";
const terminal = { role: "tool", tool_call_id: "call_ask", content: JSON.stringify({ error: { message: error }, content: [] }) };

test("known ask blocker belongs to the correlated terminal tool error", () => {
  assert.equal(v2AskFailure([terminal], "call_ask"), error);
  for (const messages of [[], [terminal, terminal], [{ ...terminal, role: "user" }], [{ ...terminal, tool_call_id: "other" }], [{ ...terminal, content: error }], [{ ...terminal, content: JSON.stringify({ content: error }) }]]) {
    assert.throws(() => v2AskFailure(messages, "call_ask"));
  }
});

test("smoke measurements cannot silently satisfy missing acceptance cases", () => {
  const ledger = qualificationLedger();
  assert.equal(ledger.status, "blocked");
  assert.equal(Object.keys(ledger.required_cases).length, 10);
  assert.ok(Object.values(ledger.required_cases).every((value) => value === "unavailable"));
  ledger.required_cases.session_isolation = "observed";
  assert.equal(qualificationLedger().required_cases.session_isolation, "unavailable");
});
