# Inactive review-loop v2 snapshot adoption

## Scope and source

This is the dotfiles consumer of the standalone `review-loop-v2` package owned
by agentic-tooling. It is not an AgentSpec-generated artifact or a global
OpenCode plugin. The snapshot is outside plugin autodiscovery at
`.opencode/compat/review-loop-v2`, explicitly excluded from chezmoi deployment,
and not referenced by active OpenCode configuration.

| Field | Pinned value |
| --- | --- |
| Work item | `dots-djhe` |
| Canonical package | `agentic-tooling/plugins/review-loop-v2` |
| Canonical commit | `263c5a1137584b2840be6463c0a1d2012710de28` |
| Package version | `0.1.0` |
| Aggregate SHA-256 | `646f8fc6d39941f1768733bd6c731ecad3898f2062d6ef102bad30d88332ce2e` |

The user explicitly authorized public inclusion of this exact snapshot on
2026-10-31. That authorization does not grant MIT relicensing or blanket public
distribution of future versions. The exported README, notices and source bytes
remain unchanged, including the owner's publication restriction and historical
verification reports. Dependency licenses do not establish the review-loop
package's license.

## Payload and consumer options

The existing owner snapshot tool exports exactly 14 payload files:

- `README.md`, `package.json`, `pnpm-lock.yaml`
- `src/admission.mjs`, `src/coordinator.mjs`, `src/gate.mjs`, `src/git.mjs`
- `src/grammar.mjs`, `src/index.mjs`, `src/observe.mjs`, `src/ownership.mjs`
- `src/policy.mjs`, `src/state.mjs`, `src/store.mjs`

The generated fifteenth file, `snapshot.json`, records the source commit,
package identity, individual SHA-256 hashes and aggregate digest. It does not
hash itself. Owner tests, export tools and owner options are not payload files.

The frozen `package.json` has a narrow exception in `.opencode/.gitignore` so
Git-based snapshot transport includes it. The active `.opencode/package.json`
and runtime dependencies remain ignored.

The separately owned `options.inactive.json` is a handoff record, not an active
host configuration entry:

```json
{
  "source": "./.opencode/compat/review-loop-v2",
  "options": {
    "enabled": false,
    "policyPath": ".opencode/opencode-tooling.config.jsonc",
    "capabilities": {
      "shellObservation": true,
      "bareMarkerCompatibility": true
    }
  }
}
```

Dotfiles explicitly selects shell observation and bare-marker compatibility.
The existing policy remains authoritative for `dotfiles-reviewer`,
`DOTFILES_REVIEWER_RESULT`, the Dotfiles label, all four watched mutation kinds,
and exemptions including the `docs/agents/**` carve-back. The active v1 plugins,
their configuration and tests, and the shared policy are unchanged.

## Integrity and dependency-free checks

Run the registered consumer checks from the dotfiles checkout:

```sh
python3 -B -m unittest tests.test_review_loop_v2_consumer -v
```

Integrity checks use only Python's standard library and Git. They verify the
exact payload set, source identity, raw file hashes, disabled consumer options
and a separately pinned aggregate digest. Aggregate ordering matches the
owner's Node `localeCompare` order, rather than Python's default filename sort.
Coordinated payload and manifest edits cannot replace the independent pin.
Symlinks, unexpected tracked payloads, missing files and changed hashes fail.

With Node 24 or newer, the dependency-free fixture also checks disabled,
non-v2 and missing-capability setups without preparing dependencies. These
checks do not establish enabled behavior.

`repo-opencode-review-v2-integrity` runs in fast, integration and provenance;
`repo-opencode-review-v2-native` runs in fast and integration. The existing
v1 `repo-opencode-plugins` step remains separate. Imported runtime modules are
classified as vendored authority from the pinned agentic-tooling source, not
as an assertion of third-party or MIT licensing.

## Real-dependency synthetic wiring

Enabled consumer verification requires a separately prepared package outside
every workspace. Preparation uses already available Node 24 or newer and
pnpm 11.0.8, byte-identical snapshot package metadata and lockfile, a frozen
install, disabled lifecycle scripts and pnpm hooks, isolated package-manager
configuration and no inherited registry credentials. Only public dependency
registry access belongs to this preparation step; behavior tests are offline.

The resolved direct dependencies must be `jsonc-parser@3.3.1` and
`picomatch@4.0.7`. Never use active `.opencode/node_modules`, owner/research
caches, or implicit Corepack downloads as a substitute. Do not install into
the snapshot or run its exported `test` script: that script refers to owner
tests which are deliberately absent.

Supply the one explicit prepared-package input when available:

```sh
DOTFILES_REVIEW_LOOP_V2_PREPARED_PACKAGE=/absolute/prepared/package \
  python3 -B -m unittest tests.test_review_loop_v2_consumer -v
```

The wrapper validates package and lock bytes, direct dependency versions and
contained symlinks, then stages dependencies beside a disposable snapshot.
It uses a disposable Git repository, isolated HOME/XDG state, the actual
dotfiles policy and a fake native host. Ordinary Node network APIs are denied;
this is not the owner's OS/child-process network sandbox or a live OpenCode
qualification run.

The fixture exercises policy parsing, exemptions and negations, shell
observation on/off, mutation marking, root-idle reminder admission, and
completed configured-reviewer results clearing only the owned v2 gate. FAIL,
malformed results, invalid present tokens and foreign results must not clear
it. Existing v1 and Claude sentinels remain unchanged. Cleanup disposes the
fixture's registrations.

A missing prepared input skips only enabled wiring and reports it as
unverified. An explicitly supplied invalid package or failed fixture fails.
At least one local enabled pass is required before this adoption is complete;
integrity and inert checks are not substitutes.

The inactive import may be committed as a **verification-incomplete checkpoint**
without that enabled pass. This exception applies only to source preservation:
it does not waive adoption acceptance, authorize activation or claim that the
enabled fixture passed. Adopting without that test requires a later explicit
user decision.

## Current consumer evidence

**The required local enabled fixture passed without a waiver.** On the
integrated source, all ten consumer tests passed with no skips: eight integrity
tests, dependency-free inert loading and real-dependency enabled wiring. The
inert fixture covers 15 availability cases. The enabled result uses the actual
dotfiles policy, frozen dependencies and fake native host described above; it
does not establish live OpenCode loading, accounts or permission enforcement.

The original checkpoint was blocked by
[CC Safety Net #319](https://github.com/kenryu42/cc-safety-net/issues/319): an
exact-file exception allowed public preparation files, but the installation
was still refused before execution on `npm_config_userconfig=…/.npmrc`.
The installed 2.12.7 guard contains the released fix. Under explicit operator
approval, isolated frozen preparation subsequently installed only
`jsonc-parser@3.3.1` and `picomatch@4.0.7`, with lifecycle scripts and pnpm hooks
disabled. The operator removed the temporary exception; independent readback
confirmed empty allow paths and both protections enabled.

The runner and direct unittest import preserve the exact explicit prepared
package input through normal isolation. Missing input still skips enabled
wiring, so a fast-suite PASS without that input is not another enabled PASS.
The separate homelab fixture gap remains unverified; this result does not waive
or claim its execution. Deployment and actual activation remain separately
approved work.

The owner's immutable README contains its own historical platform results.
Those are not consumer verification results. Follow the current dotfiles
audit and managed-peer workflow; the old `dots-l1uu` deferral is closed.
Report missing prepared inputs on peers as wiring unverified, not as enabled
platform coverage.

## Updates, refusal and recovery

Use only the existing owner's `tools/snapshot.mjs` export/check/update workflow
with an explicitly reviewed full commit. A new pin also requires explicit
review of the publication boundary. Do not edit copied engine modules or add
another exporter. Engine defects belong with the owner and block adoption.

The owner helper refuses dirty or mismatched source, unexpected first-adoption
contents, modified owned payloads, traversal and symlink escapes. Updates
verify the old manifest and owned bytes before replacement while preserving
consumer options, policy, dependencies and unmanaged data.

Publication uses per-file atomic replacement with the manifest last; it is
not a whole-directory transaction. An interrupted update is an incomplete
state requiring operator reconciliation. Do not steal unknown locks, erase
unmanaged files or report a partial update as success.

## Limits and actual cutover

This remains **best-effort marker clearing, not verified review coverage**.
A terminal compatible PASS after pending work was committed can clear the
marker without proving that earlier committed work was reviewed. This
adoption adds no historical origin/freshness proof, per-file PASS composition,
hard Stop veto or retry-until-PASS mechanism.

Workspace-backed operation, unobserved or expired associations, manual and
external mutations, unsupported background paths, stream loss and unknown
locks retain the owner's limits. They can under-mark or leave gates pending;
unsupported required routes remain rollout blockers. Shell observations do
not establish exclusive causation between concurrent writers.

Static consumer review also identified owner follow-up questions about native
Windows state-file handling and invalidation of cached descendant ownership
after an ancestor is rejected. These have not been behaviorally reproduced in
this consumer. The frozen engine is unchanged; preserving it in a checkpoint
does not resolve or accept those questions for activation. Stale-lock operator
recovery is already an explicit owner limitation, not a new consumer fix.

Actual activation requires a separately approved cutover: reconcile old
pending gates, disable the three v1 review-loop entries before enabling the
single v2 entry, and coordinate agent/permission preparation and other local
v1 plugins. No native package is activated, no runtime version or hold is
changed, and no homelab adoption follows from this consumer snapshot.
