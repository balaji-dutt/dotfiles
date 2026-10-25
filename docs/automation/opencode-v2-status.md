# OpenCode v2 plugin migration status

## Delivered: inactive compatibility assets

The [compatibility bundle](../../private_dot_config/opencode/compat/USAGE.md)
contains an auth named-tool-choice sidecar and a DCP output sidecar, with exact
container mirrors and focused packaging, filtering and materialization tests.
They are outside plugin autodiscovery and remain unregistered. Dependency
provisioning is explicit; apply, startup and container lifecycle do not install
the auth dependency or activate either sidecar.

- **Auth choice:** the sidecar and thin v2-only activation loader share one
  unmodified upstream auth installation. Actual upstream request/response module
  tests and the isolated packaging check passed with synthetic credentials.
  The packaged sidecar has not been qualified through live OAuth. The earlier
  live round-trip used a source-patched auth copy, not this sidecar.
- **DCP output:** an actual OpenCode 2.0.28 host with unmodified DCP 3.2.0 passed
  default-allow compression and the separate response filter against a synthetic
  Anthropic Messages HTTP/SSE provider. Streamed/saved text, literals, tool
  integrity, usage/finish data and restart readback were checked. This is not
  universal provider, WebSocket, native TUI or fleet qualification.
- **Version policy:** runtime eligibility uses supported major versions and
  capability checks, not a patch-version whitelist. Exact proof versions and the
  frozen auth lock identify the tested snapshot. Dependency updates need the
  focused compatibility checks before activation.

Both sidecars have v1 no-op adapters. The bundled upstream auth **2.x loader is
v2-only**; replacing the current v1 bridge would instead require a separately
validated upstream 1.x route. Existing bridge registrations, profiles, version
holds and other active configuration have not been migrated.

DCP #642 cleanup is opt-in and scoped to the supported output protocol. A bare
terminal marker can also be intentional; that ambiguity is an activation policy
decision. DCP #655 concerns the unsupported v2 `ask` approval path and is not an
unavoidable failure of the tested default-`allow` path. Neither sidecar adds an
approval mechanism.

## Next: agent identity

Retain both model self-identity injection and the `agent_attribution` tool,
separately from commit attestation. Recheck upstream support before choosing an
update or local adapter, then validate the required behavior on both host
generations. This port is not implemented by the compatibility bundle.

## Next: local `websearch_cited`

The tool is registered by the local
[websearch compatibility plugin](../../private_dot_config/opencode/plugins/opencode-websearch-cited-compat.js),
not by a prompt or a configured upstream search plugin. Its current registration
uses the v1 config/tool hooks. A v2 adapter remains outstanding; preserve the
public tool name, provider selection/fallback, citations and cancellation behavior.

## Parked work and remaining decisions

The private DCP permission/cancellation experiments remain preserved reference
work, not deployed dependencies of these two sidecars. This does not declare
every experimental change obsolete. The unused pending broad acceptance
framework was removed from the proposed delivery after archival; committed
testing foundations and the earlier blocked baseline remain intact. The
[testing runbook](opencode-plugin-testing.md) describes that retained baseline,
not full migration readiness.

Lockfile upkeep is tracked by **dots-swro: Define compatibility auth lockfile
upkeep**. It will decide canonical ownership, mirror updates, cadence or
automation, review checks and rollback. There is one logical canonical lock and
an identical generated container copy, not two independently maintained graphs.

Other plugin and repository-specific review-loop work, focused-session
notifications, v2 configuration, provisioning and platform rollout remain
separate workstreams. No global switch, pilot, activation or private-fork
retirement follows from packaging or this status note. Required peer validation
remains deferred/blocked; synthetic tests and rendered Windows admissions do not
establish native-platform readiness.
