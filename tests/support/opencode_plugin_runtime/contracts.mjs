import assert from "node:assert/strict";

export function terminalTool(events, generation, sessionID, callID, success) {
  return events.findLast((event) => {
    const data = event.properties ?? event.data;
    if (data?.sessionID !== sessionID) return false;
    if (generation === 2) return data.id === callID && event.type === (success ? "session.tool.success" : "session.tool.failed");
    return event.type === "message.part.updated" && data.part?.callID === callID && data.part.state?.status === (success ? "completed" : "error");
  });
}

export function permissionObservation({ events, records, sessionID, callID, drainMilliseconds, ready }) {
  assert.equal(ready, true, "permission subscription readiness is unproved");
  assert.ok(drainMilliseconds >= 5000, "permission observation drain is incomplete");
  const asked = events.findIndex((event) => event.type === "permission.asked" && (event.properties ?? event.data)?.sessionID === sessionID);
  assert.ok(asked >= 0, "eligible permission request was not observed");
  const request = events[asked].properties ?? events[asked].data;
  assert.equal(request.tool?.callID ?? request.source?.id, callID);
  assert.ok(request.tool?.messageID ?? request.source?.messageID, "permission message correlation is missing");
  const replied = events.findIndex((event, index) => index > asked && event.type === "permission.replied" && (event.properties ?? event.data)?.requestID === request.id && (event.properties ?? event.data)?.sessionID === sessionID);
  assert.ok(replied > asked, "correlated permission reply was not observed");
  const pluginAsked = records.findIndex((item) => item.kind === "plugin-event" && item.type === "permission.asked" && item.data?.id === request.id);
  const pluginReplied = records.findIndex((item) => item.kind === "plugin-event" && item.type === "permission.replied" && item.data?.requestID === request.id);
  const effect = records.findIndex((item) => item.kind === "effect" && item.sessionID === sessionID);
  assert.ok(pluginAsked >= 0 && pluginReplied > pluginAsked && effect > pluginReplied, "effect preceded correlated plugin permission reply");
  return { ready, requestID: request.id, callID, asked_index: asked, replied_index: replied, drain_milliseconds: drainMilliseconds };
}
