# macOS OpenCode v2 shared-source handoff

**NOT READY for operational cutover.** Existing `dots-366p` covers inactive
source staging. OpenCode **1.19.6 remains active and Homebrew-pinned** on the
observed Mac. This packet grants no publication, installation, launch or home
apply authority. The approved shared-source revision is attached to `dots-366p`.
It supersedes persistent Mac-private project patches and root enrollment.

Shared project changes are reviewed source proposals only until **the final v1
staging session and all relevant v1 clients/servers exit**, and each repository
approves its own publication. Save the reviewed durable handoff before that exit. Original
private proposal captures are temporary construction evidence, not a durable
sealed ready handoff. Integration checkpoint `711f9102` is committed; no
reviewed/landed identity is recorded for the helper/global/shared-source staging
increment. Do not substitute that checkpoint for the required identities.

## Publication and ordinary use

- Dotfiles, agentic-tooling (AT) and homelab-IaC (HL) use normal reviewed project
  source commits, each under its own ownership, tracking, review and explicit
  commit/landing approvals. Preparation here writes no other checkout.
- New worktrees inherit migrated tracked configuration from their starting
  commit. Old branches/worktrees must incorporate it through normal Git workflow
  before OpenCode use. V2 project source is not v1-compatible.
- Normal launches require no operator helper, `check-launch`, receipt,
  `active.json`, root registry or enrollment and perform no project writes.
  The helper is one-time source/publication-check,
  maintenance and recovery tooling, not a generic daily writer or installer.
- Mac goes first; other installations follow sequentially under separate scope.
  Normal use remains paused until rollout completes, or an explicit revised
  pause/scope decision. Controlled Mac first-launch acceptance is migration work.
- `opencode_macos_v2` remains default-off and Darwin-only. It selects global
  deployment/recovery, not projects. WSL/Linux, Windows and the independent
  container v1 mirror are not silently migrated.

## Frozen inputs and current source artifacts

The historical `configs/opencode-v2/macos-2.4.5/` packet remains immutable. Its
input captures are main `c145e24095d06a397e6a596d24cbc981ebb7372e` and plugin
source `b14feacf48dcf6abbc1ef37fadd6185866adc35d`, not a merged source tree.
Its owner blocked rows and withheld aggregate are historical records, not current
activation instructions or a reason to rewrite completed preparation.

Current source is under `configs/opencode-v2/macos-deployment/`:

| Artifact | Authority and limit |
| --- | --- |
| `release.json` | Inspected official stable release identity; refreeze/recheck at operator preflight |
| `deployment-targets.json` | Exact 61-target global runtime closure and modes, including four native compatibility packages, resolver and five support helpers |
| `global-retirements.json` | Exact forward/inverse owned-target lists for the one-time helper |
| `public-contracts.json` | Pinned loader, local dependency, quota, search and webfetch source contracts |
| `server.jsonc.tmpl.source`, `host-effective-agents.jsonc.source` | Selected server configuration and explicit post-global-Markdown overlay |
| `client-merge.json.source` | Private single-`cli.json` merge; not a managed replacement |
| `source-map.json`, `attestation-options.json.source` | Pinned two-specialist managed-wrapper bindings |
| `v1/opencode.jsonc.source` | Exact committed inherited-model reference, not the selection/include template |

Missing runtime sources/imports, wrong hashes/modes or incomplete dependency
closure are source-preflight failures. Managed wrappers select the source without
changing owner payloads. Canonical synchronization retains narrow Mac exclusions
and the separate container v1 mirror.

### Consumer intake and source qualification

`configs/opencode-v2/macos-2.4.5/specialist-intake/` retains two native specialist
bases plus six complete skill bundles, **22 unchanged owner payloads** from
`2b25ddf1fab5d056a6819af59d8ec5176b9cc90a`. Owner manifest raw SHA-256 is
`acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872`.
Generator `e5c3140552da31b99e553acb0a49899a66c55d57` and native reference
`891bb1ba27226896e237752663fa4d9e5067ed1d` remain distinct identities.
The bundle-content hold is closed; native-live Promptfoo remains unavailable
without SDK/legacy fallback. No new generator/ledger programme is required.

Global native skill bundles use individual `~/.config/opencode/skill/<id>`
directories. Pinned source places explicit selections after automatic AT sources.
AT's private retain-and-compose proposal preserves the existing ordered skill
prefix, **including `./skills`**, in the same declaring document, then appends
exactly `plugin-developer`, `prompt-engineer`, `prompt-evaluator`,
`prompt-optimizer`, `skill-creator`, `skill-reviewer` as six individual global
paths. Generated consumers, ledger, canonical and Claude bytes stay untouched.
The sole new repo-owned instruction is the short native tool vocabulary mapping;
it does not widen policy. AT local review/publication approval and proof of actual
native winning definitions/skill loading remain required. An approval boolean
does not replace the repository's process. DF/HL private proposals likewise
remain inactive; HL must preserve its complete operational agents, nineteen
domain roles, Ansible pair/re-exports and planner symlink, not install neutral bases
as complete definitions.

The sole canonical source-pair contract is
[docs/git-agent-attestation.md](../git-agent-attestation.md#v2-prepared-specialist-source-map),
including the deployed map/options and exact two include wrappers. Offline
producer→unmodified commit-wrapper→Git proofs are not live-host qualification.

## Explicit per-checkout dependency preparation

Every enabled local review-loop package in **each DF/AT/HL checkout and new
worktree** must have its destination/resolution layout prepared before controlled
first launch. Git commits do not carry ignored `node_modules`.

The bounded prerequisite is explicit offline frozen preparation/hydration using
**Node 24+, pnpm 11.0.8, `jsonc-parser@3.3.1`, `picomatch@4.0.7`**, frozen package
metadata and lockfile, scripts/hooks disabled and credential-free isolation.
Use only an explicitly supplied already-prepared offline input/store. Qualify the
actual enabled package's resolution destination; a detached test bundle is not
an installed layout. Missing tools/input/evidence leaves this prerequisite open.
No implicit on-launch install, ambient/research-cache substitution, cache fallback,
guard relaxation or denied-command reformulation is permitted.

## Preserved configuration choices

Only the default profile is selected (`chatgpt` is its existing alias). Composed
profiles and API-profile redesign remain deferred; `Plan-Trial` is default-only.
Both Mac launchers preserve argument forwarding, Plannotator pin and manual/auto
behavior, reject conflicting `OPENCODE_CONFIG` and nonempty `OPENCODE_CONFIG_DIR`,
and select the explicit host overlay after global Markdown. Project sources follow.

| Identity | Model / variant |
| --- | --- |
| `plan`, `build`, DF `Plan-Trial` | `openai/gpt-6.1-sol` / `high` |
| `plan-GPT-xhigh`, `agent-engineer`, `special-builder` | `openai/gpt-6.1-sol` / `xhigh` |
| Hand-owned global `plan-reviewer` | `openai/gpt-6-astra` / `high` |
| `beads-issue-author`, `beads-backlog-manager` | `opencode-go/qwen3.7-plus` / undeclared |
| `dotfiles-reviewer` | `claude-agent/claude-opus-5-5` / `high` |

Preserve each repository's additional per-agent models/variants, ordered rules,
named delegates, reviewer leaves, manager-only HL Beads and MCP/domain lanes.
Explicit delegation depths are DF/AT **1**, HL **2**. Restricted `execute` and
`opencode_api` denies and allowed direct-tool fallback remain. `--auto` settles
ordinary asks once; configured denies survive. No invented variant or fallback
model fills a missing catalog route. HL `infra-reviewer-deep` retains an absent
model and explicit xhigh; the captured global default is source evidence only.

These permission/depth/`--auto` and routing contracts are **source-backed only**.
Actual native enforcement, account/catalog support and winning definitions remain
**UNVERIFIED**; source composition and synthetic fixtures are not runtime acceptance.

Only named Claude temperatures are unset: AT `workflow-steward`,
`architecture-reviewer`, `refactoring-steward`, `plan-reviewer`, `test-strategist`,
`repo-reviewer`, `docs-writer`; HL `change-steward`, `architecture-reviewer`,
`infra-reviewer`, `plan-reviewer`, `terraform-builder`; none in DF.
Non-Claude temperature augmentation remains project-only: AT DeepSeek high/xhigh
0.2; HL DeepSeek high 0.2/xhigh 0, Qwen 0.3 and Terra 0.2. Preserve real reasoning
and routes, without redundant reasoning copies.

Before augmentation is effective or user work begins, capture a real pre-overlay
baseline. Where committed final source is already present, the one-time helper
transitions only the exact sampling-owned document to its reviewed base image,
journals interruption/conflicts, then restores the committed final image for
post-capture and verifies restoration before normal use. This is not ongoing
project publication. Maintenance capture owns a fresh foreground native `serve`
child on loopback/port 0, checks `/api/info` version/PID and advertised URLs, and
binds location through repeated `api location.get`, `model.list`, `agent.list`
reads. PID and advertised URLs are **self-reported API metadata**, bound to the
retained child and pinned source, not kernel socket-owner or process-image
attestation. Artifact provenance remains a separate qualification; no existing
daemon is adopted.

Fresh transient authentication is supplied only to the owned server/API/runtime
children, never command arguments or persisted environment digests. Requests and
output capture are bounded. Cleanup terminates/waits only the retained child,
with bounded kill escalation and reader shutdown; unverified cleanup fails the
phase. API validation evidence uses the strict `private-sampling-evidence-v1`
projection: approved identities and numeric temperature facts, plus keyed
fingerprints instead of arbitrary catalog fields, headers, prompts, diagnostics
or environment values. Raw responses remain transient on success and failure.

Each private handoff has a separate owned `0600`
`catalog-comparison-key.json`. Preserve that key during durable sealing and for
receipt reuse; missing or mismatched keys stop reuse rather than being replaced.
The domain-separated HMAC fingerprints are comparisons, not encryption or native
attestation. Legacy raw-response journals require separate private reconciliation;
the helper does not silently reserialize them. Authorized committed-source and
global-retirement recovery preimages remain separate private recovery data.

These records are bounded observations, not an all-files atomic transaction or
proof of native account/runtime behavior. Human acceptance gates remain required.

Exact initial pins are **DCP 3.2.2, quota 6.3.0, Plannotator plugin and CLI
0.29.20, CC Safety Net 2.12.7, EnvSitter 0.1.1, notifier 1.3.3**. Keep first-party
Claude Agent, not ex-machina/auth-choice. Search remains OpenAI login → configured
Anthropic API key, preserving search models; do not borrow Claude login or add
Anthropic OAuth. Staged browser versus actual supported browser/headless method
requires operator reconciliation without credential inspection in this phase.

Merge the private single `cli.json`, preserving unrelated preferences and removing
only duplicate server-owned package registrations. Use targeted
`-opencode.notifications`, never wildcard client enablement. Preserve existing Mac
notifier/AoE focus ownership. Quota's exact finite 6.3.0 catalog complement leaves
only OpenAI/Anthropic/OpenCode-Go eligible; the all-row expanded sidebar is accepted.

Source-configured `webfetch` grants do not create a native standalone tool; direct
fallback cannot promise to restore it. No concrete required workflow loss was
found. Report any actual required loss before requesting broader permissions.
The seven approved retirements—table formatter, Anthropic quota shim, feature-CI
reminder, editor Markdownlint suppression, event tap, AT planning guard and HL
bridge-path guard—occur only at the future publication/deployment boundary.
DCP and the underlying planning/CI responsibilities remain retained.

## One-time global retirement and helper interface

`.chezmoiremove` is the original raw **56-line** file. Ignore membership suppresses
removal; it does not delete installed legacy targets. Migration retirement is an
explicit exact-owned-file action by `global_retirements`, using the public
`global-retirements.json`, not a claimed `.chezmoiremove` effect.

The current entry point is `assets/opencode-macos-cutover.py`, invoked with
Python. Its CLI verbs are `prepare` (`--spec`, `--output`), `check` (`--handoff`),
`seal` (`--handoff`, `--landing-root`, `--reviewed`, `--landed`) and `operator`.
These are interface descriptions, **not commands to run now**. `seal` requires
actual reviewed/landed identities and saves a private durable inert handoff outside
temporary/AoE worktrees. Temporary proposal captures do not meet that condition.

Future operator phases are `select`, `retire-globals`, `confirm-globals`,
`sampling-base`, `validate`, `sampling-final`, `accept`; recovery uses `deselect`,
`sampling-restore`, `recover-globals`. `validate` additionally requires `--check`,
`--cwd`, `--binary` for the manifest's exact maintenance check. Each phase requires
fresh real-TTY confirmation and its private evidence gates. Acceptance writes
`maintenance-acceptance.json`, never ordinary-launch authorization.

`select` qualifies exact v1 preimages with read-only rendering. `retire-globals`
removes qualified legacy files and stages selected renders. Separately approved
targeted chezmoi apply excludes scripts; `confirm-globals` verifies every selected
image/mode and the private client merge. No directory/wildcard/unmanaged deletion
is allowed. Private journals retain exact bytes and intent/done around unlink,
including interrupted removal before/after unlink and inverse conflicts. Missing
postimages are conflicts, not assumed removals. Disposable-home evidence is in the
status document; it is not a real-home apply.

## Future package, state and source recovery boundary

Execution requires fresh approval after all v1 clients, **including the final v1
staging session**, exit and restart/updater/apply races are suspended. Before any
v2 process opens existing storage, stop the relevant clients/services and obtain a
consistent private pre-v2 snapshot of applicable configuration and persistent
application boundaries, including SQLite WAL/sidecars, SHM/journals, external
databases and the selector preimage. Copying only a live `opencode.db` is not an
established consistent backup procedure. Verify the cold recovery set; default
XDG locations are not an inspected actual layout.

Database initialization can apply forward migrations, including changes to
existing records. Neither legacy config normalization nor a separate formula
name guarantees isolation or that v1 can read v2-written state.
`OPENCODE_CONFIG_DIR` changes config only, not all application storage. No reverse
migration or lossless downgrade guarantee was established. Qualify a supported
**exact v1.19.6 reinstall and working dependencies before removal**. A retained
archive/recipe, edited receipt, raw Cellar copy or Homebrew cache is not that proof.

Use official stable Homebrew v2 at final freeze, **no custom tap**. Current
source-qualified release is **2.7.0**, source
`0bca64a044e2313bc4120aabb9b7eef995dcee1c`, recipe
`b7c65077bd76d8fa0318d3cf05501864c39967a9`, arm64 published SHA-256
`241b846a3008c6b5ca091f50d9cedcfcebd21b298d51e9b83c451bb2821a055c`.
Archive bytes are not verified for this selection. Recheck exact recipe/tag/digest
and relevant delta at execution; never silently change release. Historical 2.4.5
owner/reference artifacts and retained v1/v2 archives stay untouched.

Future maintenance removes official v1 before installing frozen official v2,
then verifies version/PATH/link/pin/self-update and reconciles holds before
scripts-excluded global deployment and controlled first launch. No custom tap or
unlink-only coexistence assumption. Actual package recovery, backup, installation,
native acceptance and private client merge have **not** been performed.

The Plannotator version file is not its executable. The operator window must
retain the prior CLI executable, version and installation ownership, install the
verified selected `0.29.20` CLI through the reviewed installer/artifact, and check
the actual CLI version before acceptance. Scripts-excluded global apply does not
perform that installation. V1 recovery must restore the prior working CLI and its
pin together; restoring the pin alone does not establish CLI compatibility.

After selected deployment, use a fresh login shell or explicitly reload the
managed profile before controlled first-launch checks, so cached v1 shell
functions and environment selection do not survive into the v2 validation path.

Rollback also requires configuration-only source recovery commits tied to actual
migration commits, HEAD and owned working-tree images. Preserve unrelated product
changes and refuse conflicting config edits; no reset/clean or wholesale
`.opencode` restore. The helper checks recovery bindings but does not publish or
revert source. Coordinate pause/approval if source recovery affects other migrated
installations; v1 cannot resume against v2 project source. Stop v2, retain v2-era
state separately, restore selector before recovery/automation, restore interrupted
sampling to committed final before approved source recovery, then recover exact
global preimages and compatible v1 package/pre-v2 state. Restored v1 omits later
v2 sessions/history as the user accepted; no lossless downgrade/import promise.

## Evidence and handoff limits

See `docs/automation/opencode-v2-status.md` for observed source/repository checks
and their platform limits. Source-ready-for-publication, when earned, must name
exact identities and prerequisites separately from operational acceptance. AT
local publication and actual native winning definitions, per-checkout dependency
hydration, package/state recovery and account/runtime gates remain explicit.
No WIP cleanup, issue closure or overall cross-platform execution guide follows
from this packet. Composed profiles, history/workspace-ID, native PowerShell rich
attestation and new receipt deferrals are not reopened as blanket Mac gates.
