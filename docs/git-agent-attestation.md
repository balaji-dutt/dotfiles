# Git Agent Attestation

This document defines version 1 of this repository's Git trailer convention
for recording AI participation. It also defines the transient JSON handoff used
by harness producers and commit wrappers.

The convention records **self-asserted input provenance**. It helps reviewers
identify which tools, agents, models, and primary definitions materially shaped
a change. It is not evidence that those inputs were used faithfully or that the
result is correct.

## Participant model

An AI participant is an agent or model whose output materially informed the
committed content or its acceptance. Incidental tool calls are not participants.

The participant fields are:

- `tool`: the harness that supplied the participant. The preferred slugs are
  `opencode` and `claude-code`.
- `agent`: the configured agent identity, when known.
- `role`: the participant's contribution role. This is an open lowercase
  vocabulary; examples include `planner`, `editor`, `reviewer`, and `verifier`.
- `model`: the exact provider/model identifier, when runtime metadata exposes
  it.

These fields are independent of Git Author and Committer identity. They are
also independent of ordinary `Co-authored-by` conventions.

## Trailer format

Each participant is one contiguous, ordered group in the final Git trailer
block:

```text
AI-Participant: tool=<id>[; agent=<id>][; role=<role>][; model=<id>]
Source-Definition: <portable-relative-path>
Source-Digest: sha256:<64-lowercase-hex>
```

The source lines are optional, but they always appear as a pair immediately
after their `AI-Participant` line.

### Participant fields

V1 writers MUST follow these rules:

1. `tool` is required and appears first.
2. Known optional fields appear in `agent`, `role`, `model` order. Unknown or
   invalid fields are omitted, never emitted with empty values.
3. Fields are separated by a semicolon and one ASCII space (`; `).
4. Identifier values match `[A-Za-z0-9][A-Za-z0-9._:/@+-]*`. They are
   case-sensitive and contain no whitespace, control characters, semicolons,
   or equals signs.
5. A `role` additionally matches `[a-z0-9][a-z0-9-]*`.

Readers SHOULD tolerate unknown future participant subfields after the known
fields. V1 writers MUST emit only `tool`, `agent`, `role`, and `model`.

The exact degraded records for the supported harnesses are:

```text
AI-Participant: tool=opencode
AI-Participant: tool=claude-code
```

### Source pair

`Source-Definition` identifies the participant's primary agent definition.
`Source-Digest` identifies the exact bytes of that definition with lowercase
SHA-256.

A source path:

- uses `/` separators;
- has nonempty relative path segments;
- has no absolute prefix, backslashes, host details, empty segments, or `.` or
  `..` segments.

The two source lines are inseparable and immediately follow their participant.
An orphan line, an incomplete pair, or a pair separated from its participant is
semantically malformed. Consumers MUST ignore the malformed source claim.

### Multiple participants

Repeat the complete group for each participant. Groups appear in the order of
first material contribution. Writers remove only exact duplicate complete
records and preserve unrelated Git trailers and the relative order of valid
participant groups.

Existing malformed attestation lines do not constitute a valid record.

Git's trailer parser recognizes trailer syntax and preserves line order. It
does not enforce participant field grammar, group adjacency, or source-pair
completeness. Consumers that rely on those semantics must validate them
separately.

## Resolving source definitions

### Generated agents

For a generated agent definition:

1. Normalize the managed rendered path to `/` separators.
2. Exact-match that path to a `files[]` entry with `kind: "agent"` in
   `.agentic-tooling/generated-manifest.json`. Do not infer a match from the
   agent name.
3. Emit the entry's slash-normalized `source` as `Source-Definition` and its
   validated `sourceDigest` as `Source-Digest`.
4. Never substitute the entry's rendered-output `digest`.

The manifest `source` is relative to its owning source distribution. It can be
a portable identity without resolving to a file in this repository. The
`sourceDigest` pins the canonical generator input, not the rendered agent or
the complete runtime prompt stack.

### Hand-authored agents

For a hand-authored definition, emit its slash-normalized path relative to the
owning source root (the dotfiles source for managed global agents, or the Git
worktree for project-local `.opencode/agent(s)/*.md`). Hash the exact bytes of
that referenced file.
Equivalent commands include:

```sh
printf 'sha256:%s\n' "$(sha256sum -- "$definition" | cut -d ' ' -f1)"
printf 'sha256:%s\n' "$(shasum -a 256 -- "$definition" | cut -d ' ' -f1)"
```

```powershell
"sha256:$((Get-FileHash -Algorithm SHA256 -LiteralPath $filePath).Hash.ToLowerInvariant())"
```

If lookup, path validation, file access, hashing, or digest validation fails,
the writer omits both source trailers and retains the participant. Writers
never guess a source or block a commit because source provenance is unavailable.

## JSON handoff

The immutable structural contract is
[`configs/schemas/ai-attestation-handoff.v1.schema.json`](../configs/schemas/ai-attestation-handoff.v1.schema.json).
Both transports use the same JSON shape:

```json
{
  "schemaVersion": 1,
  "participants": [
    {
      "tool": "opencode",
      "agent": "special-builder",
      "role": "editor",
      "model": "openai/gpt-6-sol",
      "sourceDefinition": "agents/special-builder.yaml",
      "sourceDigest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
    }
  ]
}
```

Unknown subfields in parsed Git trailers are reader-forward-compatible.
Unknown properties in a v1 JSON handoff are invalid; changing the JSON shape
requires a new schema version. The v1 schema accepts at most eight participants,
128 characters per identifier, and 512 characters per source definition.

### Transports and precedence

- Direct transport: the invocation-scoped `AI_ATTESTATION_JSON` environment
  variable.
- State transport: a worktree-private file resolved with
  `git rev-parse --git-path ai-attestation-opencode.json` or
  `git rev-parse --git-path ai-attestation-claude-code.json`.

The environment payload wins over the matching state file. Consumers never
merge records from both transports.

Producers atomically write state immediately before invoking the commit
wrapper. A state path supports one pending invocation per tool and worktree;
concurrent invocations use the direct environment transport or serialize
access.

### Consumer lifecycle

Commit wrappers follow this fail-open lifecycle:

1. Prefer the environment payload when present; read the matching state payload
   only when the environment payload is absent. Raw UTF-8 input is limited to
   16 KiB.
2. Discard unreadable JSON, unknown schema versions, invalid top-level shapes,
   and oversized input.
3. Require a valid `tool` for each participant. Omit invalid optional fields
   and omit incomplete or invalid source fields together. Preserve array order
   and deduplicate exact records.
4. If no valid participant survives, emit the wrapper's own tool-only degraded
   record.
5. Remove or discard the matching state file before invoking Git, including
   when the environment payload wins or either payload is invalid. Remove
   `AI_ATTESTATION_JSON` from Git's child environment.

A failed or retried commit requires a fresh producer handoff. Stale metadata is
never reused. Git-path resolution or cleanup failure does not block a commit;
the wrapper continues with validated environment data or its tool-only fallback.

Handoff data MUST NOT contain prompts, source contents, secrets, or unrelated
session context. Exact OpenCode plugin APIs, Claude hook APIs, wrapper language
choices, and trailer injection code are outside this specification.

## Producer plugins

The managed OpenCode entry point is
`~/.config/opencode/plugins/opencode-agent-attestation.js`, with support modules
under `attestation/`. The Claude Code plugin is
`~/.claude/skills/agent-attestation/`; its rendered `.claude-plugin/plugin.json`
enables skills-directory plugin discovery as `agent-attestation@skills-dir`.
It owns its lifecycle hooks and has no `SKILL.md` or loose settings hooks.
On Windows, these paths are relative to the native user profile, not a WSL home.

Preview the relevant chezmoi targets before applying them. Apply only with
approval, then restart OpenCode and restart Claude Code or use `/reload-plugins`.
Both integrations require Node.js and Git. Source resolution additionally uses
chezmoi. POSIX commit wrappers need `jq` to consume rich handoffs; without it,
they commit with tool-only provenance. The POSIX attestation test step declares
`jq` as a required capability, and `linux-fast` installs it before running tests.
Native Windows commit commands require PowerShell 7 and the `.ps1`
wrappers; the refusing `.cmd` stubs are not supported. No Bash, WSL, `jq`, or
Unix hashing utility is required by the native Windows plugins themselves.

The active v1 OpenCode plugin supplies `AI_ATTESTATION_JSON` through its
invocation-local `shell.env` hook. Claude uses `PreToolUse` to rewrite a
recognized wrapper invocation, preserving other tool inputs without granting
permission. Run the direct wrapper as the entire shell command from the
repository working directory.
Both collectors also recognize a literal `agent-wt-merge no-ff` invocation
with a matching `--actor opencode|claude` (or `--actor=...`) and at least one
`-m`/`--message` paragraph. The helper carries the invocation-scoped payload
through delegation and an approved main update to the actor's commit wrapper.
POSIX/Git Bash supports a direct helper path; native PowerShell also supports
`python`/`python3 <helper>` and `py -3 <helper>`. The constrained Bash-to-`pwsh`
bridge accepts those literal Python forms. Other helper commands, actors,
interpreter flags, shell compounds, and explicit payload assignments do not
receive a producer handoff. A direct helper call without a recognized handoff
still commits with the wrapper's tool-only participant.
Supported forms include `command cc-commit -m 'message'`,
`oc-commit -m 'message'`, and `oc-commit -F 'message file'` in Bash, or
`& 'C:\path with spaces\cc-commit.ps1' -m 'message'` in PowerShell. Literal
single-quoted `-m` arguments can span lines; bare `-F <real-file>` invocations
also work when the file path is literal. PowerShell transport restores the
prior environment and preserves wrapper exit status. Claude's Bash tool also
supports a literal `pwsh` or `pwsh.exe` bridge:

```sh
cd "C:/repo" && pwsh -NoProfile -Command "& 'C:\repo\cc-commit.ps1' -m 'message'"
```

Only the Bash-to-PowerShell bridge accepts a prefix of one literal `cd`
(optionally with `--`) followed by `&&`; direct Bash wrapper calls do not.
The bridge accepts `-NoProfile`, `-NonInteractive`, and `-NoLogo` before
`-Command`, whose single literal argument must invoke the wrapper directly.
Quoted executable paths are supported. The payload is scoped to the `pwsh`
process; the directory change and original command text are preserved. This
route does not require enabling Claude's native PowerShell tool. Encoded
commands, execution-policy flags, additional commands, and dynamic PowerShell
arguments such as splats are not recognized.

Compounds such as `cd repo && cc-commit`, post-wrapper command chains,
heredocs (including `-F -` fed by a heredoc), dynamic executable expressions,
substitutions, redirects, and ambiguous commands do not receive the rich
producer handoff and can yield tool-only trailers. Explicit caller payloads
are not overwritten. Set the shell tool's working directory to the repository
for direct wrapper calls; run `git status` and `git log` in separate calls.

### Inactive v2 producer

`~/.config/opencode/compat/agent-attestation/` is a separate, disabled package
outside plugin autodiscovery. It does not replace the active v1 producer or
change the commit wrappers and handoff schema. Its `compat-v2` ledger namespace
does not migrate or consume the v1 contribution ledger.

Native step events supply exact agent/model snapshots. Completed steps require
positive output or reasoning usage and verified session ancestry before ledger
publication. Persistent records recover earlier observations, not unseen
history. The inspected plugin context has no complete history reader.
Workspace IDs must match at every ancestry hop; the inspected 2.0.28 public
session location is directory-only, so workspace-scoped collection and handoff
fail closed. Directory-only fixture success is not workspace qualification.

Command handoff requires `enabled: true`, `handoffMode: "command"` and an
explicit supported `dialect: "bash"`. It rewrites recognized literal commands
using the owning tool's identity. The rewrite is designed to precede normal
permission evaluation; actual-host ordering remains unqualified. It does not
guess ownership in the identity-free v2 shell environment hook. Serialized
metadata may be visible in commands, permission resources and job diagnostics.
An explicit caller payload is preserved; unsupported forms remain untouched.
The resolved host shell is not discovered automatically.

The current committing step may enter only that invocation's payload when its
observed snapshot owns the exact assistant/tool call. Actual wrapper execution
establishes participation; a before-hook attempt is not persisted and denied
tools do not fabricate completed evidence. Final usage arrives after tools
settle, so the hook does not wait for its own step to finish.

Observed same-session Plan-to-Build work and same-root Plan descendants remain
eligible under these evidence rules and participant bounds, without receipts.
Unrelated planning sessions still require explicit verified receipt selection
with matching issue, branch, worktree and `Refs:`. No new v2 receipt producer is
registered. Invocation alone, current model selection and newest-file guesses
do not establish planner contribution.

Direct PowerShell rewriting remains disabled pending execution-contract
qualification. Unavailable handoff evidence keeps the wrapper's tool-only
fallback. Full-history `agent_attribution` remains a separate blocked tool, and
workspace ancestry and new v2 receipts remain independently gated. Supported
source pairs follow the observation-time contract below.

#### V2 point-time source observations

`Source-Definition` + `Source-Digest` identify the verified OpenCode primary
definition at the **first valid live `session.step.started`** that creates the
existing `(sessionID, assistantMessageID)` snapshot. The public native
`ctx.agent.get` result is `{location, data: {id, system}}` for the event's observed
`agentID`. Ordinary providers and first-party Claude Agent use this same current
OpenCode primary definition; model identity is not source identity.

The pair does not prove bytes used by an earlier model request or retry, full
prompt ancestry, a ClaudeCode preset, faithful execution or diff correctness.
If request A ran before definition B became effective and its step is first
observed afterward, a verified pair describes B at observation time. There is
no `session.context` / `session.model.request` correlation, ClaudeCodeAgent
role-option machinery, history reader or client bridge.

Supported sources are unique global/project Markdown or native
`agents[id].system` / legacy `agent[id].prompt` file references with supported
expansion, portable owner paths and verified effective text. Bounded rechecks
omit detected changes; they are not an atomic transaction or proof against every
unobservable change. Raw handwritten bytes, including frontmatter and CRLF, are
hashed exactly. Generated definitions use the owning manifest's exact agent-path
mapping and canonical `source` / `sourceDigest`, never the rendered-output hash.
That canonical pair is lineage asserted by the owning manifest. Effective text
and current loaded/source-state bytes are checked. Legacy generated routes do
not independently establish generated-output digest equality or current
canonical-source integrity; the new selected intake additionally requires exact
approved emitted-byte equality under the bounded contract below.
Supported source-root links retain owner-path semantics. No universal source
support is claimed.

Missing, ambiguous, inline, composite or unsupported sources omit both fields
while keeping independently qualified participation. No secret interpolation is
performed; unrelated provider/model/plugin placeholders and comments do not
disable a valid source.

Source-eligible locations remain the configured global/source and active-worktree
roots. Legacy `mode` declarations and flat `mode` / `modes` Markdown definitions
are negative-only competitors, not additional source-pair routes. Above-worktree
ancestors are inspected only for `opencode.json[c]`, `.opencode/opencode.json[c]`
and matching `.opencode/{agent,agents,mode,modes}` definitions. Relevant declarations
or named Markdown files cause omission without expanding ancestor file references
or reading Markdown bodies. Ancestor-only locations cannot supply source owners,
candidate digests or manifests. Verified aliases of already eligible roots retain
their existing classification; distinct files with identical text remain competing
definitions.

The ancestor walk must reach filesystem root within the shared sixteen-level
budget. Inaccessible, malformed, unsafe, changing or incomplete inspection omits
the pair. Missing paths and inspected metadata are rechecked before emission;
unapproved symlink targets are not followed. This is bounded local definition
provenance, not exhaustive host-origin visibility or a precedence solver. It does
not enumerate system/MDM, remote/integration, `.claude`, `.agents`, credential
stores or arbitrary home caches.

The first verified **or unavailable** source result is frozen per assistant
snapshot. Duplicates and same-ID retries do not relookup or relabel it; a new ID
may capture a changed definition. Persisted sourced and unsourced records are
never retro-enriched. Lookup alone does not persist contribution, and cancelled
or denied provisional calls do not persist source participation.

The caller's bounded result and actual settlement are separate: ownership,
ledger, resolver and handle-cleanup work remains charged until drained. At most
128 actual source observations may be outstanding. Drained omissions/errors
release capacity, permitting new IDs after a transient timeout/drain; old IDs
remain frozen. Snapshot eviction or identity-forgetting, disposal and stream loss
can close source admission. Not every timeout permanently disables sources.

Limits are sixteen ancestor/config levels, Markdown depth four, 512 discovery
entries, 1 MiB per definition/config and 4 MiB per manifest, with growing/special
files and exhaustion rejected. Capture/handoff has a two-second total bound and
2,048 assistant/source snapshots; the existing sixteen ancestry hops and eight
participants / 16 KiB handoff remain. Issued kernel I/O has no hard interruptible
deadline guarantee. Source bodies are not persisted or logged.

Offline synthetic acceptance fixtures use public setup → `session.step.started` →
effective registry/source → qualified completion or recognized provisional handoff
→ unmodified `oc-commit` → actual adjacent source trailers in disposable Git.
Ordinary, first-party Claude and generated positives plus changes, retry,
concurrency, lifecycle, resource and configuration cases are fixture evidence,
not native-host/provider/OAuth qualification. Scripted ancestry I/O answers every
outside-scratch query synthetically; path traces verify that no ambient private
configuration, ancestor Markdown bodies or unrelated reference targets are read.
Default package options remain disabled and unapplied. The default-off Darwin
selection registers/enables the package in staged source only; active v1 is unchanged.

#### V2 prepared specialist source map

The `dots-366p` consumer adapter accepts one optional flat `preparedSources`
option with `path` and expected raw SHA-256. The shipped flat
`specialist-intake/overlays/attestation-options.jsonc.source` keeps `enabled: false`;
disabled setup performs no I/O and registers no hooks. Enabling is a separate
decision. Its map path is
`configs/opencode-v2/macos-2.4.5/specialist-intake/metadata/source-map.json`,
pinned to `93e74530816645126194b730248772634a2e7dd6bf50f021db9c46965c953dbb`.

The reference is relative to an **already verified source-owner root** and
restricted to this approved intake metadata boundary. Absolute paths, URLs,
environment expansion, arbitrary body binding and new discovery roots are not
supported. Native OpenCode reference authority is not source-owner authority;
neither the map nor an ancestor promotes a root or adds a reference allowance.

Acceptance requires all of the following within existing bounded reads/rechecks:

- Exact schema-1 map/intake identities, owner delivery
  `2b25ddf1fab5d056a6819af59d8ec5176b9cc90a` and native 2.4.5 reference
  `891bb1ba27226896e237752663fa4d9e5067ed1d`, kept distinct from generator
  implementation `e5c3140552da31b99e553acb0a49899a66c55d57`.
- The unchanged full owner manifest, raw SHA-256
  `acadacb02b5cc7f4a9339139ecc22fdfd2e8a614dce144b5c068d0ea3e515872`,
  plus the map's pinned intake metadata and exact selected subset.
- Exactly two keys: the portable source-state paths
  `configs/opencode-v2/macos-2.4.5/specialist-intake/config-root/agents/agent-engineer.md`
  and `configs/opencode-v2/macos-2.4.5/specialist-intake/config-root/agents/special-builder.md`.
  Each row must derive its destination, owner output path, canonical `source`,
  `sourceDigest` and emitted `digest` from the intake and owner manifest—not
  merely match an agent name.
- Loaded/source byte identity and approved emitted digest for these **new intake
  files**, effective body equality, the owner's
  `generated-by: agentic-tooling opencode-v2` marker and the bounded native
  permission-array frontmatter encoding. This parser is not general YAML or a
  policy evaluator; identity/body overrides, duplicate keys and unsupported or
  malformed syntax remain unavailable.
- Rechecks of every consulted map, intake, manifest and source file before
  emission. Missing, wrong-path, duplicate, conflicting, invalid or changing
  metadata and frontmatter/body/output mismatches omit **both source fields**.
  A native generated marker without a valid mapping never falls back to raw
  handwritten provenance.

The pair is the owner's canonical `source` / `sourceDigest`, not an overlay or
rendered-output hash. Output verification is an intake condition, not retroactive
integrity enforcement on previously accepted divergent legacy generated agents.
No owner checkout is required at observation time. The inactive intake is not
already deployed. The separately bounded managed layout below permits only its
two exact include wrappers; other relocations require explicit validation.

##### Managed deployment map and include wrappers

The current source-stage deployment options are
`configs/opencode-v2/macos-deployment/attestation-options.json.source`. Their flat
`preparedSources` selects `configs/opencode-v2/macos-deployment/source-map.json`
with raw SHA-256
`488faa446fdb8892f861271e2eb693c8fcff98df77bb409bfaf6eb9fb3069e83`.
The options artifact is disabled; the Darwin-selected server template explicitly
enables it. The global selector remains default-off, so neither source artifact
establishes live activation.

This schema-1 `dotfiles-native-deployed-source-map` binds **exactly two** rows:

| Source-state wrapper | Installed path relative to the verified config directory |
| --- | --- |
| `private_dot_config/opencode/agent/agent-engineer.md.tmpl` | `agent/agent-engineer.md` |
| `private_dot_config/opencode/agent/special-builder.md.tmpl` | `agent/special-builder.md` |

Each wrapper must be the exact single include directive for its matching
`configs/opencode-v2/macos-2.4.5/specialist-intake/config-root/agents/<id>.md`,
including the approved whitespace/newline, and match the row's `wrapperDigest`.
The row also binds `targetPath`, `includePath`, owner `outputPath`, canonical
`source` / `sourceDigest` and emitted `digest`. The installed Markdown must equal
the unchanged included payload bytes, whose emitted digest is checked separately
from the wrapper. Effective body equality and the bounded native-frontmatter
checks still apply. No template evaluation or arbitrary include is authorized.

The map pins the same immutable owner manifest and intake as above, including
intake raw SHA-256
`c549d07d5e3b413997a1c41593bfb2c8819eea562f802b6ee9074196efe2b0fe`.
Owner delivery, generator and native reference identities remain distinct. The
already verified chezmoi source-owner mapping supplies authority; options, a map
or an ancestor cannot promote a root. Missing/wrong mapping, wrapper, target,
payload, body or metadata omits both fields without handwritten fallback.
Consulted files remain subject to the same bounded rechecks. This adds no source
route for skills, overlays, arbitrary templates or generated consumers elsewhere.

The point-time contract above remains authoritative: first verified or
unavailable observation freezes, ancestors/modes are negative-only, outstanding
work remains charged through actual drain, and ledgers are never re-enriched.
Workspace, PowerShell handoff, new receipts and full-history limits are unchanged.
The map does not attest all effective overlays, models, permissions, the complete
prompt or an earlier request.

`attestation-prepared-sources.test.mjs` drives the actual candidate layout through
public producer setup, native events/effective lookup and qualified completion
or exact provisional handoff. Both specialist IDs have ordinary and synthetic
Claude Agent positives: **four cases** emit adjacent canonical pairs through a
byte-identical executable temporary copy of the unmodified wrapper and real
disposable Git. Negative metadata/body/mutation, unavailable freeze/new-ID
recovery, privacy, drain and legacy regressions remain offline fixtures with
synthetic ancestry and denied external network, not native-host qualification.
Managed-layout fixtures also exercise both IDs with ordinary and synthetic
Claude Agent producers through the unmodified wrapper into real disposable Git,
plus wrong-map/wrapper/body and competing-definition omissions. They retain
point-time assurance, frozen unavailable results, actual-drain accounting,
negative-only ancestors and all existing limits; they do not qualify a live host.
The [Mac runbook](automation/opencode-v2-macos-cutover.md#consumer-intake-and-source-qualification)
owns intake/composition and remaining readiness decisions; current source-check
evidence is recorded in `docs/automation/opencode-v2-status.md`.

### Evidence and limits

Records normally describe cumulative observed participation in one harness
session and its explicitly linked descendants, not proof of contribution to
each committed diff. Runtime responses supply models; selected defaults,
launch-only and synthetic messages do not. OpenCode excludes its housekeeping
agents. A model switch can produce another participant record. Unknown agent
names and roles are omitted. Complete identical records are deduplicated, and
only the first eight distinct records are emitted; overflow produces a partial
diagnostic.

Active v1 OpenCode source pairs require an unambiguous explicit `{file:...}` prompt
reference with exact chezmoi source mapping, or a uniquely named Markdown
agent in a scanned global or project-local agent directory. Both require
matching loaded and effective prompt text; Markdown definitions with duplicate
names or JSON prompt collisions are omitted. Repo-local Markdown definitions
are identified relative to their owning worktree, not the user's global
dotfiles. OpenCode 1.18.31 and 1.18.32 expand file references by
decoding UTF-8 and applying JavaScript `.trim()`; the resolver compares that
expansion exactly against both runtime values, without normalizing either.
Generated matches use the manifest's canonical source pair; hand-authored
definitions hash the unmodified source bytes, including boundary whitespace
and line endings. LF and CRLF checkouts can therefore have different digests.
Built-in, inline, historically reconciled, and ambiguous Markdown-agent
definitions lack source pairs. Claude Code hooks do not establish the loaded
definition path and bytes, so its plugin omits source pairs rather than
guessing from an agent name. These omissions do not discard verified
agent/model metadata.

### Cross-session Plan handoff

An OpenCode Plan approval can produce a private receipt when `submit_plan`
returns `Plan approved!` or `Plan approved with notes!` and a unique matching
assistant tool call exposes the actual Plan agent and runtime provider/model.
The receipt stores only the call identity, worktree, branch and participant
metadata; it does not store the plan, its hash or the approval text. A receipt
asserts that this Plan agent submitted an approved plan, not that it authored
every line. No receipt is inferred from a saved Plannotator plan or from an
unverified historical session. Missing evidence silently leaves the planner
out of a later handoff. A selected planner uses one of the eight participant
slots, so overflow can omit an observed current-session participant.

To use a receipt in a **later** Build session, the user must explicitly select
its 64-character ID and the Beads issue at handoff, then launch OpenCode in
that same worktree with `AI_ATTESTATION_PLAN_RECEIPT` and
`AI_ATTESTATION_PLAN_ISSUE` set to those values. The receipt ID is the basename
without `.json` under the private `opencode/approvals/` state directory below.
The plugin does not select the latest receipt. It validates the selected ID,
worktree and branch and requires a literal `Refs: <issue>` in the direct
`oc-commit` command. Worktree identity uses resolved filesystem paths, so
aliases for the same checkout share receipts. Receipts recorded with an
unresolved path alias require a new approval. When the checks pass, the earlier
Plan agent appears as
`AI-Participant: tool=opencode; agent=plan; role=planner; model=<observed>`
ahead of current-session participants, without a source pair. It indicates
that the approved Plan informed the later work; it is not a claim that the
planner ran in the committing session. The chosen issue is supplied by the
user, not inferred from the approval tool output. Do not use the receipt for
an unrelated issue or for a plan that did not inform the change. If either
variable is unset, the commit lacks a `Refs:` argument, or validation fails,
the normal session-only attestation is used.

OpenCode sends diagnostics to its structured logs under service
`agent-attestation`, once per code per plugin instance, without writing to the
terminal. `source-evidence-unavailable` uses debug level; collection failures
and limits use warning level. Source configuration codes distinguish oversized
files (`source-config-limit`), read or parse failures
(`source-config-unreadable`), and unexpected resolver failures
(`source-config-unavailable`). Logging failures do not block commits and have
no terminal fallback. Claude hook diagnostics use the hook runner's stderr.

Local state lives under `$XDG_STATE_HOME/agent-attestation` (falling back to
`~/.local/state/agent-attestation`) on POSIX and
`%LOCALAPPDATA%\agent-attestation` (falling back to the native profile's
`AppData\Local`) on Windows. It contains participant metadata and, for Claude,
explicit transcript paths and cursors, not transcript contents or prompts.
Windows directories inherit the user's ACL; POSIX modes do not establish a
Windows privacy boundary. Keep this state on private local storage supporting
hard links and atomic rename. Unsupported storage fails open with a diagnostic.

Collection has soft ceilings of 256 ledger sessions per harness and 2,048
records per ledger; Claude also limits session metadata to 256 entries. History
reconciliation limits descendants to 32, reads bounded pages or transcript
chunks, and stops scheduling work after its time budget. Caps and read failures
can yield partial or tool-only trailers. State is retained for resumed sessions;
there is no automatic eviction of potentially active sessions. To reclaim it,
stop all affected harness sessions before removing their attestation state.
That reset loses provenance history for later resumes. WSL and native Windows
state are independent and must not be translated or combined.

### Verification

Run `python3 -m unittest tests.test_agent_attestation` on POSIX. On native
Windows, run `pwsh -NoProfile -File tests/support/run_agent_attestation_windows.ps1
-SourceRoot <native-checkout>` as one command. The Windows runner stages a
temporary native-local fixture, runs Node tests and actual `.ps1` wrapper
commits, then cleans up. Use a native checkout rather than executing an unsigned
script over a WSL UNC path; do not change execution policy for this test.

Fixture validation has passed with Node 24.21, OpenCode's 1.18.31 API contract,
and native PowerShell 7.6.6/Git 2.55. Claude manifest validation passed on WSL
2.1.278 and Windows 2.1.268. Native fixtures also exercise Git Bash through
`pwsh` to the real `.ps1` wrapper. These checks do not establish live plugin
behavior. Live primary-plus-delegate commits passed for both harnesses on WSL
and native Windows, including Claude's default Bash-to-PowerShell route.
Model-switch and fresh-session isolation checks passed for both harnesses on
both platforms. OpenCode live source-pair checks passed on both platforms for
the hand-authored Plan prompt, matching each checkout's exact source-byte digest.
Claude source-pair emission is an explicitly deferred limitation of `dots-qt9`:
its documented hook metadata does not establish the loaded definition. Verified
Claude agent/model records remain available; both source fields are omitted
until a verifiable loaded-definition mechanism exists. This deferral is not a
successful source-pair check.

After approved activation, use an isolated repository to have a primary agent and a returned
delegate contribute, commit through the wrapper, and inspect trailers with the
command below. Repeat
after a model switch and in a separate session to check isolation; verify a
managed custom agent's source pair against the manifest or exact source bytes.
Do not count missing source evidence as a successful source-pair check.

## Examples

All digests below are illustrative values, not approved hashes or registry
entries.

### Generated agent

```text
AI-Participant: tool=opencode; agent=special-builder; role=editor; model=openai/gpt-6-sol
Source-Definition: agents/special-builder.yaml
Source-Digest: sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
```

### Hand-authored definition

```text
AI-Participant: tool=claude-code; agent=release-reviewer; role=reviewer; model=anthropic/claude-opus-5-5
Source-Definition: dot_claude/agents/release-reviewer.md
Source-Digest: sha256:abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

### Degraded record

```text
AI-Participant: tool=opencode
```

### Multiple participants

```text
AI-Participant: tool=opencode; agent=plan-GPT-xhigh; role=planner; model=openai/gpt-6-sol
Source-Definition: agents/plan-GPT-xhigh.yaml
Source-Digest: sha256:1111111111111111111111111111111111111111111111111111111111111111
AI-Participant: tool=opencode; agent=special-builder; role=editor; model=openai/gpt-6-sol
Source-Definition: agents/special-builder.yaml
Source-Digest: sha256:2222222222222222222222222222222222222222222222222222222222222222
AI-Participant: tool=claude-code; role=verifier; model=anthropic/claude-sonnet-5
```

Inspect the final trailer block with:

```sh
git log -1 --format=%B | git interpret-trailers --parse
```

This command checks Git trailer syntax and order only. It does not establish
semantic validity or the truth of any claim.

## Trust boundary and non-goals

These trailers and hashes are self-asserted input provenance. They do not prove:

- that the named runtime executed;
- that a model followed its prompt;
- that a definition was the effective rendered runtime input;
- that the full prompt, tool, or context stack is represented;
- that a source was reviewed or approved;
- that the resulting change is correct.

SHA-256 supports equality checking only when a verifier independently obtains
the claimed source bytes. Git commit signing covers the commit bytes, including
trailers, but does not make their statements true. Rebasing, amending,
cherry-picking, or manually editing a message can alter the records.

Known-hash registries, signatures over source definitions, execution traces,
compliance claims, usage dashboards, and philosophical authorship are out of
scope.

## Rollout relationship to AI coauthoring

This convention is the intended successor to this repository's AI-specific,
one-shot `Co-authored-by` automation. A static configured coauthor identity
cannot represent dynamic per-session model selection, multiple agents, roles,
or source-definition provenance.

The coauthor automation remains operational alongside the attestation wrappers;
its retirement is separately scoped work despite verified POSIX and PowerShell
parity. Removing that automation does not deprecate `Co-authored-by` for human
coauthors or external project workflows. See
[ADR 0003](decisions/0003-git-agent-attestation.md) for the architectural
decision. The GitHub attribution trailers for OpenCode and Renovate commits
are not part of that automation; see
[ADR 0004](decisions/0004-github-attribution-coauthor-trailers.md).
