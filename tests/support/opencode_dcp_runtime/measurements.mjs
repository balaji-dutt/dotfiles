import assert from "node:assert/strict";

export function v2AskFailure(messages, callID) {
  const results = messages.filter((message) => message.role === "tool" && message.tool_call_id === callID);
  assert.equal(results.length, 1, "one correlated terminal tool result is required");
  const result = JSON.parse(results[0].content);
  const message = result?.error?.message;
  assert.equal(typeof message, "string");
  assert.match(message, /^DCP: compress permission 'ask' is not supported by OpenCode V2's public plugin API yet\./);
  assert.match(message, /Compression was not performed\./);
  return message;
}

export function qualificationLedger() {
  return {
    status: "blocked",
    required_cases: Object.fromEntries([
      "compression_context_effects", "negative_compression_state_integrity",
      "global_agent_permission_matrix", "protected_content", "cancellation_timeout",
      "session_isolation", "lifecycle_registration_cardinality", "compressed_session_restore",
      "manual_server_restore_after_reload", "marker_policy_examples",
    ].map((name) => [name, "unavailable"])),
  };
}
