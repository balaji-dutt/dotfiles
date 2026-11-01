export function available(ctx) {
  if (ctx?.options?.enabled !== true) return false;
  const version = ctx.app?.version;
  const prerelease = "(?:0|[1-9]\\d*|\\d*[A-Za-z-][0-9A-Za-z-]*)";
  const semver = new RegExp(
    `^2\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)(?:-${prerelease}(?:\\.${prerelease})*)?(?:\\+[0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*)?$`,
  );
  if (typeof version !== "string" || /local|unknown/i.test(version) || !semver.test(version))
    return false;
  return (
    typeof ctx.location?.directory === "string" &&
    typeof ctx.event?.subscribe === "function" &&
    typeof ctx.tool?.hook === "function" &&
    typeof ctx.session?.get === "function" &&
    typeof ctx.session?.prompt === "function"
  );
}
