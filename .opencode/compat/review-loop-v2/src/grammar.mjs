export function tokenKey(prefix) {
  return `${prefix.endsWith("_RESULT") ? prefix.slice(0, -7) : prefix}_GATE`;
}

export function meaningfulLines(text) {
  if (typeof text !== "string") return [];
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const output = [];
  let metadata = false;
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i].trim();
    if (!line) continue;
    if (line === "</task_metadata>") {
      metadata = true;
      continue;
    }
    if (metadata) {
      if (line === "<task_metadata>") metadata = false;
      continue;
    }
    if (
      ["<task_metadata>", "<task_result>", "</task_result>"].includes(line) ||
      /^(task_id:|to resume:)/i.test(line) ||
      /delegate_task\(/i.test(line) ||
      line.startsWith("▣")
    )
      continue;
    output.push(line);
  }
  return output.reverse();
}

export function terminal(text, prefix) {
  const lines = meaningfulLines(text);
  const markers = lines.filter((line) => line === `${prefix}=PASS` || line === `${prefix}=FAIL`);
  if (markers.length !== 1 || markers[0] !== lines.at(-1)) return "none";
  return markers[0] === `${prefix}=PASS` ? "PASS" : "FAIL";
}

export function decide(text, policy, scopedTokens) {
  if (terminal(text, policy.resultMarkerPrefix) !== "PASS")
    return { action: "keep", reason: "not-terminal-pass" };
  const delimiter = `${tokenKey(policy.resultMarkerPrefix)}=`;
  const fragments = text.split(delimiter).slice(1);
  if (fragments.length) {
    const candidates = fragments.map((fragment) => fragment.trimStart().split(/[\s'"<>`]/)[0]);
    if (
      candidates.some(
        (token) =>
          !token ||
          !/^[A-Za-z0-9_.-]+$/.test(token) ||
          token.includes("..") ||
          !scopedTokens.includes(token),
      )
    ) {
      return { action: "keep", reason: "invalid-or-unowned-token" };
    }
    return { action: "clear", tokens: [...new Set(candidates)], reason: "target-token" };
  }
  return policy.bareMarkerCompatibility
    ? { action: "clear", tokens: scopedTokens, reason: "bare-compat" }
    : { action: "keep", reason: "bare-disabled" };
}
