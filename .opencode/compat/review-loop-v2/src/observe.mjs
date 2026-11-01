export function mutations(input) {
  if (input.status !== "completed") return [];
  const output = input.result?.output;
  if (input.tool === "write" && output?.operation === "write" && typeof output.target === "string")
    return [{ file: output.target, kind: "file.edited" }];
  if (["edit", "patch"].includes(input.tool) && Array.isArray(output?.files)) {
    return output.files
      .filter(
        (file) =>
          typeof file.file === "string" && ["added", "deleted", "modified"].includes(file.status),
      )
      .map((file) => ({
        file: file.file,
        kind: file.status === "deleted" ? "file.deleted" : "file.edited",
      }));
  }
  return [];
}

export function reviewerResult(input, reviewerAgent) {
  if (
    input.tool !== "subagent" ||
    input.status !== "completed" ||
    input.input?.agent !== reviewerAgent
  )
    return undefined;
  const output = input.result?.output;
  const metadata = input.result?.metadata;
  if (
    !output ||
    typeof output.sessionID !== "string" ||
    !["running", "completed"].includes(output.status) ||
    metadata?.sessionID !== output.sessionID ||
    metadata.status !== output.status
  )
    return undefined;
  if (output.status === "completed" && typeof output.output !== "string") return undefined;
  return { childID: output.sessionID, status: output.status, text: output.output };
}

export function shellState(input) {
  if (input.tool !== "shell" || input.status !== "completed") return { status: "unknown" };
  const output = input.result?.output;
  if (output?.status === "running" && typeof output.shellID === "string")
    return { status: "running", shellID: output.shellID };
  if (
    output?.status === "completed" ||
    (output && Number.isInteger(output.exit) && output.status !== "running")
  )
    return { status: "completed" };
  return { status: "unknown" };
}
