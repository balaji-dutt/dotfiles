# OpenCode v2 plugin migration status

## macOS-first readiness packet: not ready for cutover

**dots-366p** records an inactive macOS-native packet at reference **2.4.5**
and upstream DCP **3.2.2**. The [Mac readiness runbook](opencode-v2-macos-cutover.md)
captures committed inputs, proposed exact plugin/client versions, retained public
v2/v1 archives and the required operational decisions. No runnable aggregate is
emitted. The exact inactive specialist intake closes the selected bundle-content,
model-mapping and source-layout gaps: two unchanged native bases plus six whole
skill bundles (22 files) from owner `2b25ddf1fab5d056a6819af59d8ec5176b9cc90a`.
All ten approved model/variant choices and the declared default document stream
are source-qualified with offline composition evidence. Native live Promptfoo
remains unavailable, not missing content. Owner 15 blocked rows/aggregate and
historical input packets stay frozen. Runtime policy/account/catalog, composed
profiles, AT/HL prerequisites, source
landing and full package/state recovery remain unresolved. OpenCode **1.19.6
remains active and Homebrew-pinned** on the observed Mac. See the runbook's
[consumer intake boundary](opencode-v2-macos-cutover.md#consumer-intake-and-source-qualification)
for exact artifacts, choices and checks.

That preparation reference remains immutable. The approved operator handoff
will freeze the official stable Homebrew v2 recipe at cutover, rather than
silently use the reference version as the installation target.

The dotfiles real-dependency enabled review-loop fixture passed on the
integrated source: **ten consumer tests passed, no skips**. The historical
CC Safety Net blocker is resolved and the temporary exception removed. Normal
isolation preserves only the explicit prepared-package input; ordinary suites
without it still report the enabled case as unverified. Homelab's reported
fixture gap is carried forward as directed, not claimed passed. See the
[consumer evidence record](opencode-v2-review-loop-adoption.md#current-consumer-evidence).

The planned route is first-party Claude Agent, not ex-machina/auth-choice; cited
search uses OpenAI login then a configured Anthropic API key. Seven retirements
remain future cutover actions. The older sidecar/proof records below describe
retained historical evidence, not the chosen Mac activation instructions.

## Delivered: inactive compatibility assets

The [compatibility bundle](../../private_dot_config/opencode/compat/USAGE.md)
contains auth named-tool-choice and DCP output sidecars, plus identity,
live-evidence attestation, cited-search and permission-capture adapters, with
exact container mirrors and focused offline packaging and materialization tests.
They are outside plugin autodiscovery and remain unregistered. Dependency
provisioning is explicit; apply, startup and container lifecycle do not install
the auth dependency or activate any adapter.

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

## Delivered offline: identity and live-evidence attestation

**dots-cucg** packages three disabled, unregistered v2 adapters. They do
not replace active v1 entrypoints, upstream registrations or commit wrappers.
Eligibility uses major versions and required capabilities, not exact patches.
The new adapters have not been qualified in an actual OpenCode host.

The identity adapter adds request-local agent identity and preserves built-in
model identity. **Full-history `agent_attribution` remains blocked and is not
registered.** The inspected public plugin context does not expose the complete
message history needed by that tool; primary identity is not package parity.

Attestation retains observed exact agent/model evidence, verified ancestry and
isolated `compat-v2` persistence. Completed positive-usage steps qualify; a
committing step can contribute provisional invocation-only evidence when bound
to its actual tool call. Same-session Plan-to-Build work and observed same-root
Plan descendants remain eligible without receipts. Unrelated sessions require
an explicitly selected verified receipt; new v2 receipt production is blocked.

The 2.0.28 public session location cannot verify a workspace ID. Workspace-scoped
collection and handoff therefore fail closed. Direct PowerShell rewriting remains
disabled pending separate qualification. Source pairs have the supported
observation-time restoration below; unsupported source cases still omit both
fields. Offline directory-only and disposable Bash-wrapper fixtures do not
establish actual-host event ordering, permission behavior or workspace readiness. See
[attestation boundaries](../git-agent-attestation.md#inactive-v2-producer).

### Prepared offline: point-time source restoration

**dots-qqca** restores supported `Source-Definition` + `Source-Digest` pairs as
verified point-time OpenCode primary-definition provenance at the first valid live
`session.step.started` observation. It does not prove the definition used by an
earlier request or retry: a request may have used A while its first observed step
verifies B. Ordinary providers and first-party Claude Agent use the same current
OpenCode primary-definition lookup, not a complete provider prompt.

Unsupported, ambiguous or competing definitions omit both fields; verified and
unavailable results freeze per assistant snapshot. Ancestor checks cannot add
source ownership. Legacy generated pairs retain manifest-asserted lineage rather
than independent output-integrity proof; the selected new intake separately
requires approved emitted-byte equality.
See the [point-time contract and bounds](../git-agent-attestation.md#v2-point-time-source-observations).

Offline synthetic ordinary, Claude Agent and generated-definition fixtures reach
actual adjacent trailers through the unmodified commit wrapper in disposable Git.
They cover source changes, retries, concurrency, resource accounting and lifecycle
failures, not native-host/provider/OAuth behavior. The package stays unregistered,
default-disabled and unapplied; active v1 is unchanged. Workspace ancestry,
PowerShell handoff, new v2 receipts and full-history attribution remain separate
gated work. This increment does not close prior `dots-u9ak`, `dots-cucg` or
`dots-4qc` work.

**dots-366p** adds an explicit pinned two-destination prepared map and bounded
native-frontmatter support. Both specialists have ordinary and synthetic Claude
Agent public-producer proofs through the unmodified temporary wrapper and real
disposable Git. This qualifies only point-time primary-definition pairs, not
the entire operational overlay/model/permission configuration or a deployed
host. Missing/invalid native mappings fail closed without handwritten fallback;
existing budgets, freeze, drain and negative-only ancestors remain. See the
[authoritative prepared-map contract](../git-agent-attestation.md#v2-prepared-specialist-source-map).
No older attestation work item is closed or reclassified by this increment.

## Delivered offline: local `websearch_cited`

The active tool is still registered by the local
[websearch compatibility plugin](../../private_dot_config/opencode/plugins/opencode-websearch-cited-compat.js),
not by a prompt or a configured upstream search plugin. The inactive v2 adapter
retains the name with explicit ordered selections and credential references,
targeted host resolution, citation formatting and caller-isolated cancellation.

Four API-key transports have v1 request/format parity fixtures. OpenAI browser
and headless OAuth have synthetic method/renewal fixtures; Anthropic and Google
OAuth remain blocked. Host resolution may refresh and persist credentials only
after an explicit refresh acknowledgement in options. Cancelling search cannot
abort that host-owned refresh, but prevents request/fallback continuation.

These are implementation and fixture states, **not actual-host or live-search
qualification**. The inactive example's Anthropic key is not a replacement for
the existing OAuth path. Restoring the approved provider/auth behavior remains
an activation gate; no provider downgrade or production switch is authorized.

## Prepared offline: opt-in permission capture

**dots-u9ak** adds a disabled, unregistered, dependency-free native-v2 recorder.
The active v1 recorder and its tests, permission-review skill and policies are
unchanged. Recording needs both package enablement and an explicit start from
the executing session; it is not enabled by an environment variable.

Public native-event fixtures reach nonempty redacted disk records and public
read/status controls, rather than directly invoking an unused legacy hook.
Exact-session/instance isolation, quoted-secret redaction, concurrent first
starts, bounded storage and stop/clear/disposal barriers have offline coverage.
This is not actual-host dispatch, TUI-rendering evidence or a completed audit.

Capture observes pending `permission.asked` requests only. It does not change
permission evaluation, recover history, enroll descendants or establish client
exclusivity. Current-instance tools cannot review old or custom logs. The
[capture usage contract](../../private_dot_config/opencode/compat/USAGE.md#opt-in-permission-capture)
documents controls, redaction limits and the separate activation decision.

## Imported and verified offline: repository review-loop v2

**dots-djhe** imports the immutable agentic-tooling snapshot at
`263c5a1137584b2840be6463c0a1d2012710de28` into the repo-only
`.opencode/compat/review-loop-v2`. This is separate from the managed global
compatibility bundle: it has no container mirror or active registration.
Consumer options remain disabled, with dotfiles shell observation and
bare-marker compatibility explicitly selected. Existing v1 review-loop
plugins, configuration, policy and tests are unchanged.

The [adoption record](opencode-v2-review-loop-adoption.md) documents the user's
specific public-inclusion authorization, without MIT relicensing or blanket
authorization for later snapshots. The unchanged review-loop checkpoint is
`bccfca43f23b330795b1980b0f91ca602724f917`. Its original enabled-test gap is now
closed without a waiver: the required local fixture passed using the actual
policy and frozen dependencies, and all ten consumer tests passed on the
integrated source. This is offline consumer evidence, not a live native-host
or provider qualification, activation or global migration readiness.

Clearing remains **best-effort marker clearing, not verified review coverage**.
The owner's workspace, association, background and manual/external mutation
limits remain; unsupported required routes are rollout blockers. Homelab
adoption and agent/permission uplift are separate tasks. No version bump,
activation or removal of the active v1 loop is authorized here.

## Parked work and remaining decisions

The private DCP permission/cancellation experiments remain preserved reference
work, not deployed dependencies of these two sidecars. This does not declare
every experimental change obsolete. The unused pending broad acceptance
framework was removed from the proposed delivery after archival; committed
testing foundations and the earlier blocked baseline remain intact. The
[testing runbook](opencode-plugin-testing.md) describes that retained baseline,
not full migration readiness.

**dots-swro: Define compatibility auth lockfile upkeep** is closed as superseded
by the first-party Claude Agent decision. Ex-machina/auth-choice activation and
its dependency-upkeep process are no longer planned for v2 cutover. Existing
inactive auth assets are retained; this does not remove the active v1 bridge or
authorize a provider/configuration switch.

The first-party Claude choice and the seven approved retirements
remain separate future cutover decisions; this integration executes none of them.
An overall migration guide is still deferred until those workstreams are ready.

Other plugin and repository-specific review-loop work, focused-session
notifications, v2 configuration, provisioning and platform rollout remain
separate workstreams. No global switch, pilot, activation or private-fork
retirement follows from packaging or this status note. Earlier peer-verification
deferrals are historical: `dots-l1uu` is closed, and new permission-capture work
uses the normal managed peer audit/test workflow. Neither that repo verification
nor synthetic tests and rendered Windows admissions establish native OpenCode
or native Windows runtime readiness.
