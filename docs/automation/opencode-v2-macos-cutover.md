# macOS OpenCode 2.4.5 readiness

**NOT READY for cutover.** This is the inactive `dots-366p` readiness packet,
not permission to install or run v2. OpenCode **1.19.6 remains active and
Homebrew-pinned**. The initial target is native Apple-silicon macOS, not WSL,
Windows or devcontainers. One host installation serves every repository used
through that binary and its global configuration.

## Frozen inputs and authority

The packet is `configs/opencode-v2/macos-2.4.5/`:

| Record | Meaning |
| --- | --- |
| `input-manifest.json` | Frozen historical packet: fourteen inert `.source` copies, public source references and a withheld operational aggregate |
| `operational-matrix.json` | Current consumer source qualification and remaining runtime/shared-host prerequisites; overall NOT READY |
| `specialist-intake/metadata/` | Exact selected owner intake, derived two-path source map and declared ordered consumer composition |
| `plugin-client-matrix.json` | Exact proposed initial package versions and unresolved client/options wiring; not executable configuration |
| `artifact-readiness.json` | Actual retained public formula/archive checksums and sizes; no claim of installed or restored binaries |
| `installed-package-observation.json` | Nonmutating Mac package metadata, not a backup or live-config audit |

The input captures are main `c145e24095d06a397e6a596d24cbc981ebb7372e` and
plugin source `b14feacf48dcf6abbc1ef37fadd6185866adc35d`. That plugin commit
is not an ancestor of the captured main. This packet is **not a merged source
tree**. Landing uses the existing approval-gated workflow, followed by checks
of the actual combined tree; neither source assembly nor matching hashes
authorizes a merge.

Copies preserve raw committed bytes, including source directives and old
registration examples. The `.source` suffix and non-executable mode keep
them quarantined, not installable. They are not instructions to activate the
captured v1 plugins or old search/auth examples. The historical packet stays
frozen. The separately pinned intake below supersedes its missing-bundle and
source-layout assessments for the selected consumer subset. No immutable owner
blocked row or aggregate flag is removed.

## Consumer intake and source qualification

The inactive tree is `configs/opencode-v2/macos-2.4.5/specialist-intake/`:

- `config-root/agents/{agent-engineer,special-builder}.md`: two unchanged native
  bases; one Markdown representation per ID, without duplicate JSONC bodies.
- `config-root/skills/`: six whole bundles, **20 files**: `prompt-engineer` (4),
  `prompt-optimizer` (3), `skill-creator` (3), `skill-reviewer` (2),
  `plugin-developer` (3), `prompt-evaluator` (5). The **bundle-content hold is
  closed**. Native live Promptfoo remains **unavailable**, with no SDK/legacy
  fallback or live PASS. This is a capability limit, not a new content request.
- `metadata/intake.json`, unchanged `preparation-manifest.json` and derived
  `source-map.json`: exact closure and independent pins, not runtime readiness.
- `overlays/{global-root,host-effective-agents,dotfiles-project}.jsonc.source`,
  `plan-reviewer.md.source` and `attestation-options.jsonc.source`: consumer-owned
  inactive projections, outside discovery and not directly installable.
- `metadata/source-documents.json`: exact declared paths, source scopes,
  references and normalized body/mode/permission order/count/hash tables.
  `metadata/loader-evidence.json` pins nine inert public 2.4.5 source fragments
  (112 lines). Their one upstream MIT notice applies to those fragments, not
  the owner payloads.

All **22 payload files** come from owner delivery
`2b25ddf1fab5d056a6819af59d8ec5176b9cc90a`. The unchanged full owner manifest's
raw SHA-256 is
`acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872`.
Generator implementation `e5c3140552da31b99e553acb0a49899a66c55d57`, native
reference `891bb1ba27226896e237752663fa4d9e5067ed1d` and consumer baseline
`23f09693bca8cfb9b4db147bcdf684cee369fd32` are distinct identities. Checks need
no owner checkout, installed dependencies or private artifact quarantine.
The owner's **15 blocked operational rows and withheld aggregate** stay unchanged;
consumer source qualification does not turn that owner state into readiness.

### Approved consumer selections

| Identity | Source-qualified model / variant |
| --- | --- |
| `plan`, `build`, `Plan-Trial` | `openai/gpt-6.1-sol` / `high` |
| `plan-GPT-xhigh`, `agent-engineer`, `special-builder` | `openai/gpt-6.1-sol` / `xhigh` |
| Hand-owned `plan-reviewer` | `openai/gpt-6-astra` / `high` |
| `beads-issue-author`, `beads-backlog-manager` | `opencode-go/qwen3.7-plus` / undeclared |
| `dotfiles-reviewer` | `claude-agent/claude-opus-5-5` / `high` |

Native selections use a structured model object, not an unsupported sibling
`variant`. Legacy `reasoningEffort` is projected to supported `variant`; the
hand-owned plan-reviewer projection uses that parser-supported basic field.
No API thinking/budget or new sampling values are introduced. Missing catalog
models/variants remain later startup/use failures, with no default fallback.

### Declared stream and policy boundary

Pinned loader fragments and offline composition qualify only this declared
default stream: **global documents → global Markdown → explicit host overlay →
dotfiles project documents → project Markdown**. Exact committed public references
close the other eight identities' bodies/instructions, including plan/build and
Beads lanes; this is not native-host discovery. Wrong path/stage/order and
same-document native/legacy duplication are rejected.

Canonical specialist bodies/permission rows occur once. Consumer global
delegation ends with unmatched `ask` plus `plan-reviewer: allow`; dotfiles
delegation ends with unmatched `deny` plus exactly `plan-reviewer`,
`dotfiles-reviewer`, `beads-issue-author`, `beads-backlog-manager`. Only the two
specialists' positive project shell grants become `ask`; existing asks/denies,
reviewer leaves, sensitive paths, dotenv exceptions and other lanes retain order.

Pinned source establishes inheritance of explicit parent **SESSION** rules,
not copying of parent **AGENT** permissions. Default depth remains 1.
Default CLI/`--auto` creates no wildcard session override; `--auto` settles
ordinary pending asks once and configured reviewer denies survive it. No new
no-auto enforcement gate is introduced. Native enforcement remains unverified.

Default selection leaves `OPENCODE_CONFIG_DIR` unset. A later explicit overlay
would use supported `OPENCODE_CONFIG` without overwriting an operator value,
preserving original declaring-file reference contexts and revalidating relocated
paths. Captured legacy **composed profiles remain blocked**: their composer does
not carry native Markdown bases plus this explicit host overlay. `Plan-Trial`
remains default-only. Unknown managed/content/higher layers, actual runtime,
account and catalog remain unverified. Six Go limits, search/auth and seven
retirements are unchanged.

### Prepared-source evidence and checks

The shipped flat options remain disabled; the referenced map/intake use schema 1:

```json
{
  "enabled": false,
  "preparedSources": {
    "path": "configs/opencode-v2/macos-2.4.5/specialist-intake/metadata/source-map.json",
    "sha256": "93e74530816645126194b730248772634a2e7dd6bf50f021db9c46965c953dbb"
  }
}
```

The map binds exactly the two portable specialist destinations to the intake and
owner manifest, with source-owner and native-reference identities kept separate.
It adds no discovery root or source authority. The authoritative
[prepared-source contract](../git-agent-attestation.md#v2-prepared-specialist-source-map)
documents acceptance, fail-closed behavior and point-time limits.

```sh
python3 -B -m unittest tests.test_opencode_v2_specialist_intake -v
node --test tests/support/opencode_compat/attestation-prepared-sources.test.mjs
python3 -B -m unittest tests.test_opencode_compat_packaging -v
```

Independent intake/composition evidence: **40 Python checks passed, no skips**.
Focused attestation evidence: **258 Node checks passed, no skips**, including
four actual producer-to-wrapper proofs: both IDs, each ordinary and synthetic
Claude Agent, reach adjacent canonical trailers through a byte-identical
temporary executable copy of the unmodified wrapper and real disposable Git.
Disabled actual shipped options register no hooks and perform no I/O. These
results prove the bounded observed-primary-definition source claim, not the
entire overlay/model/permission stream or an actual deployed runtime. Registry
coverage is Linux/macOS/WSL2; POSIX modes/symlinks make no native Windows claim.

## Minimum operational decisions

Supported legacy normalization is a candidate where it preserves intent;
wholesale native conversion is not a prerequisite. The required matrix still
needs evidence or explicit decisions for:

- Actual account/catalog/runtime support for the approved model/variant mappings
  above; preserve evidenced OpenAI, DeepSeek, Qwen and other routes without fallback.
- Ordered permission rules, external-directory ask, sensitive paths, reviewer
  leaf restrictions, named delegates, specialist shell ask, child inheritance
  and permitted depth. Source-shape translation is not effective-policy proof.
- Shared-host operational closure beyond this exact selected intake. Complete
  bundles do not make the unavailable native live Promptfoo lane available.
- Default/composed profiles, source-relative references, approved API/fallback
  remaps, default-only `Plan-Trial`, both Mac launchers and AoE approval mode.
  The synthetic tests exercise the captured main helpers, not live shell state.
- Eventual deployed source layout and runtime source observations. The exact
  inactive two-path layout is qualified offline; relocation needs revalidation.
- Shared-host repository prerequisites. Agentic-tooling and homelab are not
  silently excluded because their preparation happened in other sessions.

All required rows remain operationally blocked and the aggregate withheld. The exact
remaining decisions are in the matrix, not an authorization to tighten or
widen policy, change models, patch generated output or enable partial agents.

## Plugin and client choices

The proposed initial versions are DCP **3.2.2**, quota **6.3.0**, Plannotator
plugin and CLI **0.29.20**, CC Safety Net **2.9.1**, EnvSitter **0.1.1**, and
notifier **1.3.3**. Their public declared support is accepted; package metadata
and pinned source are not a new upstream-runtime qualification campaign.
Recheck these exact selections at the later execution boundary instead of
floating `latest` or ranges during the switch.

- Use first-party **Claude Agent**; do not activate ex-machina/auth-choice.
  Existing bridge configuration remains active only under v1 until cutover.
- Search intent is **OpenAI OAuth/login → configured Anthropic API key**,
  preserving search-model intent. No middle Anthropic OAuth fallback or
  borrowing the Claude Agent login. No credentials were read or resolved.
- Prefer upstream DCP 3.2.2. Its Responses cleanup is not universal Anthropic
  filtering. The private fork and optional local filter remain parked.
- Preserve quota's exact OpenAI/Anthropic/OpenCode-Go allowlist. A v6 denylist
  is not assumed equivalent. Settings/window/status/toast mappings remain open.
- v2.4.5 uses global **`cli.json`** for client settings, separate from server
  configuration. Existing live contents are unknown. Do not overwrite it or
  rely on automatic `tui.json` migration; resolve server-inherited versus
  explicit TUI registration and avoid duplicate package/options ownership.
- Wildcard client selectors and disabling built-in notifications remain
  **unapproved**, pending equivalent delivery/focus ownership reconciliation.

The seven approved retirements happen only at cutover: table formatter,
Anthropic quota shim, OpenCode feature-CI reminder, editor Markdownlint
suppression, event tap, agentic planning-guard plugin and homelab bridge-path
guard. Preserve planning restrictions, CI helper checks and DCP responsibilities.
No retirement is performed by this packet.

Dotfiles and homelab review-loop enabled tests remain **UNVERIFIED and
UNWAIVED**. Their existing inactive-checkpoint permission is not adoption
approval. Do not retry guard-denied preparation or bypass an `unshare` denial
as part of these source checks.

## Public artifacts and package recovery

Both immutable formulas and matching arm64 archives were retained outside Git,
with private ownership/modes and actual checksum verification. The public
record omits private paths and redirected signed-query data. No archive was
extracted, installed or executed. Recheck retained bytes immediately before
any separately approved cutover.

| Artifact | Expected SHA-256 |
| --- | --- |
| OpenCode 2.4.5 arm64 ZIP | `97077ee772f5ec5f6a5ab9c8365b1022c3fe83368f4aec83d38eb544dfb3400e` |
| OpenCode 1.19.6 arm64 ZIP | `c0be3f34dde2fdcb31b25120f303c6ed5b69b828f16e5e0fbecff21a882adda1` |

The retained recipe revision is
`anomalyco/homebrew-tap@0a387923d61aaa6a18955425fd1a11328cf30c83`.
The moving `anomalyco/tap/opencode-v2` name must still resolve to the approved
2.4.5 recipe at execution. A later pin prevents upgrades; it does not select a
historical version. If the formula moved, stop for an approved exact-recipe
installation method rather than silently install another version/channel.

The observed v1 formula is `anomalyco/tap/opencode`, linked and pinned at
1.19.6. Its receipt names ripgrep 15.2.0 and pcre2 10.49; currently linked
ripgrep is 16.0.0. Historical dependency-keg availability is **not verified**.
The complete keg/receipt, required dependency kegs, symlink/permission layout
and pin arrangement still need preservation and an approved restoration path.
A launcher copy or Homebrew cache is not a complete package rollback.

## Application-state recovery is separate

Selected-release public source establishes that database initialization can
apply forward migrations, including changes to existing records. Neither
legacy config normalization nor a separate formula name guarantees isolation
or that v1 can read v2-written state.

Upstream default roots are config `~/.config/opencode`, data
`~/.local/share/opencode`, state `~/.local/state/opencode` and cache
`~/.cache/opencode`. XDG overrides, `OPENCODE_DB` and channel-dependent database
names can alter the actual layout. `OPENCODE_CONFIG_DIR` changes config only,
not all application storage. These are documented defaults, **not inspected
live paths on this Mac**.

Before any v2 process opens existing storage, later authorized execution must
stop the relevant clients/services and obtain a consistent private pre-v2
snapshot of the applicable configuration and persistent application boundaries,
including SQLite WAL/sidecars. Copying only a live `opencode.db` is not an
established consistent backup procedure. No such backup has been made here.

Rollback restores the pre-v2 snapshot alongside the exact v1 package and
links/pin; do not point v1 at v2-written storage. This loses post-snapshot
history/state from the restored v1 environment. **User acceptance of that loss
or a separately justified alternative is required before cutover.** Retaining
v2-era state separately does not prove it can be imported into v1. No reverse
migration or lossless downgrade guarantee was established.

## Verification and its limits

Run the registered consumer checks:

```sh
python3 -B -m unittest tests.test_opencode_v2_macos_candidate -v
```

They verify fixed input identities, inert metadata, tamper rejection, proposed
artifact/plugin records and captured POSIX composition/launcher behavior in
synthetic HOME/XDG/Git fixtures. They do **not** inspect private quarantine
contents, certify executable archives, resolve real credentials, demonstrate
effective native permissions or prove that blocked operational rows work.
The registry runs this POSIX-oriented Mac readiness suite on macOS, Linux and
WSL2; it makes no native Windows execution or permission-mode claim.

`opencode debug config`, `debug agents` and `--standalone` are server-backed
at this release, not a no-plugin offline policy inspector. Do not run them
under this readiness authorization or report static checks as live policy
evidence. Required runtime checks belong to a separately approved boundary.

Repo audits, scoped source review, inventory/provenance and managed peer
results are reported in the implementation handback. Peer checks validate
source/tests only and must use `--no-agent-repair`; they do not deploy v2.
Missing or skipped required evidence remains explicit, even when a suite exits
zero. New compatibility gaps are assigned to an owner rather than silently
added to an unrelated session's implementation.

## Later execution checklist — not authorized here

1. Resolve remaining runtime/shared-host matrix rows, client/plugin settings,
   review-loop acceptance and actual integrated source. Explicitly select any
   temporary losses; do not reinterpret a preparation/checkpoint as a waiver.
2. Approve the exact package recipe, actual state boundaries and usable rollback.
   Capture private backups and dependency/package recovery before removal.
3. Close selected Mac sessions/services and prevent concurrent updater/chezmoi
   changes. Coordinate the always-run v1 hold and Brewfile transition; leaving
   the 1.x hook active would reject/reassert the old contract.
4. Follow the documented package transition: remove package-managed v1 before
   installing v2, verify approved recipe/version/PATH, and restore the approved
   hold strategy. An unlink-only coexistence plan is not established here.
5. Apply only the approved integrated configuration/dependencies. Disable old
   implementations before enabling replacements and reconcile pending gates.
   Keep v2-only shared files away from installations still running v1.
6. Perform normal startup/use checks of selected providers, agents, permission
   boundaries, delegation, MCP and required local plugins/review flows. No
   actual infrastructure mutation is needed for homelab checks. Stop on failure;
   do not relax permissions, guards or fixture requirements to continue.
7. On rollback, stop v2 and follow the approved package plus pre-v2 state/config
   restoration. Verify the resulting v1 version/PATH/pin and normal startup.

Other-platform rollout, the general workspace-ID study, accepted temporary
Windows PowerShell rich-attestation loss, low-priority new receipts, deferred
history attribution and parked container-capture coordination are not blanket
Mac prerequisites. A concrete selected-route failure is still reported. No
installation, backup, state migration, retirement, apply, merge, push or issue
closure is authorized by this document.
