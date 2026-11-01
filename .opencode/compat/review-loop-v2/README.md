# Private inactive review loop v2

One shared native server plugin, default-disabled. This is a private lineage,
not an agentic-tooling generated artifact or a public/MIT plugin source.
The package is outside plugin autodiscovery and is not referenced by active
configuration. Its only runtime dependencies are the package-local frozen
`picomatch` and `jsonc-parser` versions. No startup installer exists here.

## Evidence and limits

The implementation follows static public source at OpenCode v2.2.0,
`1097e2668b1e08ad63bdf0b1c4860b9bc01e420c`:

- `packages/plugin/src/promise/{plugin,tool,adapter}.ts`: structural native
  default definition, setup cleanup, exact tool-hook IDs and live subscription.
- `packages/schema/src/{session,session-message,session-event}.ts` and
  `packages/protocol/src/groups/event.ts`: session/parent/agent and completion
  boundaries; wire locations omit workspace identity.
- `packages/core/src/tool/plugin/{edit,write,patch,shell,subagent}.ts`:
  mutation outputs and completed/running results.
- `packages/protocol/src/groups/session.ts:337-356`,
  `packages/core/src/session/{session,inbox}.ts`: prompt admission and bounded
  first-wins reconciliation while matching pending/promoted records remain.

Source base: <https://github.com/anomalyco/opencode/tree/1097e2668b1e08ad63bdf0b1c4860b9bc01e420c>.
This is a contract snapshot, not a patch whitelist or runtime certification.
Tests use handwritten fakes, not captured host output. No OpenCode/SDK/provider
has been installed or run to verify this package.

Clearing is **best-effort marker clearing, not verified review coverage**.
Exact terminal PASS grammar, scoped target tokens and an explicit bare-marker
compatibility switch preserve the existing limitation: an empty-diff PASS after
committing pending work can clear without proving earlier changes were reviewed.
There is no mandatory scope header, freshness/origin proof, per-file PASS
composition, historical recovery, hard Stop veto, or retry-until-PASS loop.

Only exact locally observed session/message/call associations and verified parent
relationships establish ownership. Directory matching alone does not. Unknown,
workspace-backed, reload-unobserved, or manual/background routes without enough
ownership/completion evidence report unavailable and cannot clear. Live streams
are volatile, have no history bridge here, and cannot prove complete visibility.
Only completed reviewer tool output or an observed reviewer step plus execution
completion is eligible; prompt/config/reasoning and text-block boundaries are not.
Native v2 has edit/write/patch outputs, not the legacy global file-event ownership
route. External/manual mutations are an explicit consumer rollout blocker.

Root reminders require a local tool association or verified child proof for the
root itself. A root whose mutations all came from children keeps the gates pending
but gets no automatic reminder. Refused or expired associations can under-mark new
mutations with only a diagnostic. Event-stream failure degrades reminders and text
clearing until a new plugin instance; there is no automatic reconnect.

Optional shell observation is one implementation. Initial adoption enables it
only in dotfiles; the other profiles leave it off. It observes Git-dirty files,
content/executable-bit/symlink identity rather than mtime: read-only operations,
touch and unchanged dirt do not mark. Dirt removed from the AFTER snapshot does
not mark. Unknown/running/expired completion and unreadable/over-budget files
report incomplete coverage, never successful review. Background reconciliation
requires the exact locally retained shell association and observed completion.

Idle reminders go only to a safely owned non-reviewer root. The same `msg_` ID,
unchanged submitted payload and attempt budget are persisted before submission.
Uncertain failures/restarts reuse them, at most three attempts with bounded
backoff. Exhaustion leaves work pending with a manual-retry diagnostic. Once
admitted, model failure or a persistent gate does not cause another reminder.
Host hooks may transform the submitted prompt. Bounded host reconciliation is
not exactly-once hooks, model success, or a guarantee after cancel/delete/reset.
Cleanup cannot retract already admitted input.

State lives under `$XDG_STATE_HOME/review-loop-v2/` (otherwise the user's private
local state directory), outside the worktree. It never reads, migrates or deletes
v1/Claude gates. Lock contention, corruption, exhausted disk and bounds preserve
existing gates and never produce an empty success, but refused state updates can
leave new mutations unrecorded with only a diagnostic. Unresolved work is never
evicted; clearing the last gate releases its root record. Bounds: 128 root records,
4,096 pending paths, 2 MiB serialized state, 128 associations, 16 parent hops,
five-minute association lifetime, 15-second session lookups, 64 MiB snapshots,
15-second Git commands and two-second lock wait. Live or unknown-owner locks are
never stolen. A stale lock stops all state updates until an operator verifies no
owner is active and removes it. Corrupt state requires operator investigation,
not automatic reset. Filesystem syscalls are not hard-interruptible.

Call associations expire five minutes after the before hook; completion does not
refresh them. A longer-running subagent's structured reviewer result is ignored;
the text route still needs its own live ownership and completion evidence. Root
reminders stop when the root's local session association expires. Association
expiry never expires an existing gate.

## Inactive options and consumer policy

`options.inactive.json` is an owner handoff record, **not active host config**.
Its source points to this canonical package. Consumer options/policy stay outside
the immutable exported snapshot; examples of the option values are:

```json
{
  "enabled": false,
  "policyPath": ".opencode/opencode-tooling.config.jsonc",
  "capabilities": {
    "shellObservation": false,
    "bareMarkerCompatibility": true
  }
}
```

Both capabilities default to false if omitted. Policy must explicitly retain the
consumer's reviewer, marker prefix, label, exemptions and watch kinds. Positive
exemptions are reduced by matching negations. Exemptions may route work to separate
domain controls; they do not waive those controls. Legacy path settings and editor
headers are not acted on by this engine.

The host-major gate rejects unknown, local, malformed and non-2 versions before
dependencies, hooks, state or network are touched. Capabilities do not replace
the major gate. This does not authorize global startup or activation.

## Own-code verification

Node 24 and the already selected Corepack/pnpm 11.0.8 are required. Dependency
preparation is a separately controlled step: only in a detached disposable package
outside all workspaces, isolated HOME/XDG, public registry, scripts and pnpm hooks
disabled. Never install at the owner root or from plugin setup. Generate the local
lock with pnpm and review it; frozen preparation must not change it.

```sh
TMPDIR=<approved-scratch> node tools/verify.mjs <prepared-package>
```

`<prepared-package>` contains byte-identical `package.json` and `pnpm-lock.yaml`
plus the real frozen `node_modules` (jsonc-parser 3.3.1 and picomatch 4.0.7).
The macOS runner verifies process/child network denial using loopback controls,
checks internal dependency resolution and symlinks, then tests a copy outside the
workspace in isolated HOME/XDG/state and disposable Git repositories. It refuses
missing tooling or drift, never installs, and does not execute host/plugin SDKs.
The plain `test` script is only the low-level runner, not a substitute for this
isolation gate. No Linux/Windows isolation equivalence is claimed.

Root checks do not discover this package. Focused formatting uses the existing
owner Prettier binary with `--ignore-path /dev/null`; do not add a dev dependency.

## Explicit snapshots

Run the helper from the canonical owner checkout, never against a real consumer
without that repository's separate rooted approval:

```sh
node tools/snapshot.mjs export <target> <full-reviewed-owner-commit>
node tools/snapshot.mjs check <target> <full-reviewed-owner-commit>
node tools/snapshot.mjs update <target> <full-reviewed-owner-commit>
```

The caller supplies the real reviewed commit; the tool checks commit existence,
clean package source and exact committed bytes, not whether humans reviewed it.
Owner-phase tests use fixture commits only. No dirty source can masquerade as a
future commit. Exact allowlist: package metadata/lock, this README and the eleven
runtime modules. Tests, policy fixtures, options, helpers and dependencies are not
exported. `snapshot.json` records schema/package version, canonical commit and
repo-relative package path, per-file SHA-256 and a content digest; it is not
included in its own hash and contains no machine paths.

First adoption refuses unexpected contents, except explicit preserved entries
`node_modules`, `.runtime`, `options.inactive.json` and `policy.jsonc`. Updates
validate existing provenance against the canonical Git commit and verify all old
owned bytes before replacing only owned files. Unknown drift, traversal,
symlinks/escapes and unmanaged collisions refuse the operation. Unmanaged data,
policy/options and installed dependency trees are preserved, never installed or
deleted. `check` reports missing, modified, stale and obsolete owned files.
Publication replaces individual files atomically and writes the manifest last;
an interrupted multi-file update requires operator recovery and is not a
transactional rollback guarantee. A target-local lock excludes concurrent helper
runs; unrelated processes must not mutate the target during an operation.

Later consumer configuration must reference its **local snapshot path**, never a
registry spec: the host can install missing configured registry packages at
startup (<https://opencode.ai/v2/docs/plugins/>). Any actual upgrade must first
retire/disable that consumer's three v1 entries and explicitly reconcile old
pending work; do not run both implementations. Other plugins/domain workflows
remain outside this package. An owner update with stale consumers is not
migration complete; each adoption requires its own rooted approval and review.

All owner source and snapshots remain excluded from PX/public/MIT inputs absent
separate explicit IP authorization.

- not verified on wsl2: deferred under dots-l1uu
- not verified on windows: no peer configured
