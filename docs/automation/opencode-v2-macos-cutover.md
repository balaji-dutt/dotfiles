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
| `input-manifest.json` | Fourteen inert `.source` copies from committed main, public source references, and a withheld operational aggregate |
| `operational-matrix.json` | Required dotfiles identities and shared-host agentic-tooling/homelab prerequisites; unresolved mappings remain blocked |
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
captured v1 plugins or old search/auth examples. Prepared owner bodies remain
reference-only and byte-identical. Two withheld skill bundles are not replaced
with v1 files or fragments, and no canonical blocked flag is removed.

## Minimum operational decisions

Supported legacy normalization is a candidate where it preserves intent;
wholesale native conversion is not a prerequisite. The required matrix still
needs evidence or explicit decisions for:

- Exact Claude Agent model/effort mappings and unsupported sampling; preserve
  evidenced OpenAI, DeepSeek, Qwen and other routes. No implicit model fallback.
- Ordered permission rules, external-directory ask, sensitive paths, reviewer
  leaf restrictions, named delegates, specialist shell ask, child inheritance
  and permitted depth. Source-shape translation is not effective-policy proof.
- Required skill closure, including owner-withheld `plugin-developer` and
  `prompt-evaluator`. Any owner operational-emission extension needs its own
  approval; this packet does not create a competing renderer.
- Default/composed profiles, source-relative references, approved API/fallback
  remaps, default-only `Plan-Trial`, both Mac launchers and AoE approval mode.
  The synthetic tests exercise the captured main helpers, not live shell state.
- Source-pair composition with the eventual operational artifact layout.
  Existing point-time collector restoration is reused, not restarted; new
  preparation manifests and Markdown constructs are not automatically qualified.
- Shared-host repository prerequisites. Agentic-tooling and homelab are not
  silently excluded because their preparation happened in other sessions.

All required rows and the operational aggregate remain withheld. The exact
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

1. Resolve required matrix rows, withheld closure, client/plugin settings,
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
