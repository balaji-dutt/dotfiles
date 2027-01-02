# Inactive OpenCode compatibility plugins

These files live outside `plugins/` and `plugin/`. The default-off Darwin-only
Mac v2 source selection registers identity, attestation, cited-search and capture;
it has not been applied or activated. Other configurations retain their separate
v1 contract. No dependencies are installed during apply, startup or ordinary launch.
The auth-choice and DCP-output sidecars remain parked for the selected Mac route.

## Contents and support boundary

| Directory | Purpose | Runtime target |
| --- | --- | --- |
| `auth-choice/` | Repair named tool choices before unmodified ex-machina auth | OpenCode 2.x and ex-machina auth 2.x, subject to capability checks |
| `auth-choice/auth/` | Re-export that same installation's upstream auth entry | OpenCode v2 only |
| `dcp-output/` | Remove a terminal standalone compact marker before display and persistence | OpenCode 2.x, active DCP 3.x, recognized Anthropic Messages HTTP/SSE |
| `agent-identity/` | Add request-local agent identity without replacing built-in model identity | Major 2+ with the primary context hook; no full-history attribution |
| `agent-attestation/` | Collect bounded live contribution evidence and optionally hand it to a commit wrapper | Major 2+ with native step events, tool hooks and verifiable session ancestry |
| `websearch-cited/` | Register cited search with explicit ordered credential references | Major 2 with tool transforms and targeted integration connection APIs |
| `permission-capture/` | Record explicitly opted-in pending permission requests for the executing session | Major 2 with native event subscription and tool transforms |

Our two sidecars have v1 no-op adapters. **The upstream 2.x auth loader does
not support v1.** Replacing the bridge while staying on OpenCode v1 would
require the separate ex-machina 1.x release line and separate validation.
Do not register this bundle's 2.x auth loader in a v1 configuration.

No upstream auth or DCP source is vendored or patched. The auth sidecar and
the one-line auth loader resolve the same target-local `node_modules` tree.
DCP output compatibility has no additional package dependencies.
The identity, attestation, search and capture packages are also dependency-free.
All four default to disabled and provide an inert v1 surface. They do not
resolve credentials, make requests or install anything during setup.

## Identity and attestation boundaries

`agent-identity` adds one owned structured text part on the primary context
hook, using that request's agent name. Agent switches and concurrent sessions
do not share remembered identities. It preserves built-in model identity.
It does **not** register `agent_attribution`: complete session history is not
available through the inspected plugin context. This is not full parity with
the upstream identity package.

`agent-attestation` records observed completed steps with positive output or
reasoning usage, exact runtime model/agent identity and verified parent links.
Its `compat-v2` ledger is separate from v1 state. Persisted records recover
previous observations, not missing history; no event replay, historical
backfill or cross-version ledger migration is claimed.

Same-root observed Plan descendants and same-session Plan-to-Build work can
contribute without a receipt. An unrelated planning session needs an explicitly
selected, already verified receipt with matching issue, branch, worktree and
commit reference. Invocation alone and configured model defaults are not
evidence. New v2 approval-receipt production remains blocked.

Collection requires verified directory and workspace ownership at every parent
hop. **The inspected 2.0.28 public session location is directory-only, so
workspace-scoped contexts fail closed for both persistence and handoff.**
Directory-only fixtures do not qualify workspace-scoped runtime collection.
Direct PowerShell rewriting remains disabled; unsupported handoffs retain the
wrapper's tool-only fallback. Supported source observations use the canonical
contract referenced below; unsupported sources omit both source fields while preserving
independently qualified participation.

Container materialization admits only the five existing support modules needed
by this package, not the full v1 attestation tree. Unmanaged target files are
preserved. Existing `attestation` or `attestation/shared` symlinks and
non-directory conflicts are refused without changing managed target assets.
The whole materialization run stops until those conflicts are resolved,
including runs that would otherwise only remove stale support files.

The options `enabled: true`, `handoffMode: "command"` and `dialect: "bash"`
are all needed for command handoff. The actual host shell is not discovered
automatically. Recognized literal wrapper commands receive invocation-local
metadata; other inputs are preserved. The rewrite is designed to run before
normal permission evaluation; actual-host ordering remains unqualified.
Metadata can appear in commands, permission resources, job displays or errors.
No secrets, prompt text or private absolute source paths belong in the payload.
An existing explicit payload is preserved.

The current committing step may supply provisional evidence only to that
invocation's payload when its exact observed step owns the tool call. It is
not persisted by a before-hook attempt: denial or cancellation does not invent
a completed contribution. Actual wrapper execution establishes participation;
the hook never waits for its own step's final usage. Offline Bash observer
wrappers exercise quoting and exit status, not OpenCode permission ordering.

Bounds are two seconds total per capture/handoff, sixteen ancestry hops, 128
actual outstanding operations and 2,048 assistant/source snapshots, with the
shared eight-participant / 16 KiB handoff limit. Disposal and elapsed deadlines
guard publication. Issued kernel I/O is not guaranteed interruptible, so this
is not a hard real-time I/O guarantee. Diagnostics contain bounded fixed codes,
not raw errors or secrets.

### Point-time primary-definition provenance

Source pairs identify the verified OpenCode primary definition at the first live
`session.step.started` observation; they are not proof of an earlier request or retry.
Unsupported or ambiguous sources omit both fields without dropping valid
participation. See “V2 point-time source observations” in the dotfiles repository's
`docs/git-agent-attestation.md` for supported sources, frozen results, bounds and evidence.

The inactive intake and Mac deployment each supply a pinned flat `preparedSources`
option for exactly the two specialists. The managed layout binds the exact include
wrappers, installed paths and unchanged payloads; a missing/invalid binding omits
both fields without handwritten fallback. In the dotfiles repository, see
“V2 prepared specialist source map” and “Managed deployment map and include wrappers”
in `docs/git-agent-attestation.md` for the sole authoritative contract. See
`docs/automation/opencode-v2-macos-cutover.md` for publication/maintenance boundaries
and `docs/automation/opencode-v2-status.md` for evidence and pending gates.

## Mac shared-source dependency prerequisite

In the dotfiles repository, `docs/automation/opencode-v2-macos-cutover.md`
owns the per-checkout offline dependency preparation contract.
Key versions: Node 24+, pnpm 11.0.8, `jsonc-parser@3.3.1`, `picomatch@4.0.7`.

## Explicit cited-search options

`websearch-cited/example-options.json` is an **inactive** options example, not
a registration. It preserves `openai → anthropic → anthropic-api` selection
order, but its Anthropic selection uses a host key, not legacy OAuth parity.
Do not copy it into active configuration as a migration shortcut.

Options require `version: 1`, explicit `enabled: true` and one to sixteen
unique ordered selections. Each specifies an ID, transport, model and one to
eight ordered credential sources. Sources are named environment variables or
selected host integration connections; literal keys, tokens, headers, auth
files, external references and unknown fields are rejected. Only OpenAI
reasoning effort, reasoning summary and text verbosity settings are allowed.
Provider catalog order and a reconstructed v1 merged config are not used.
`anthropic-api` accepts only the explicit `ANTHROPIC_API_KEY` environment source;
it does not silently borrow the Anthropic OAuth connection.

Host resolution uses only references returned by the selected integration's
`active()` call. OAuth requires the selected method and `acknowledgeRefresh:
true` **before** resolution. The host can refresh and persist credentials during
`resolve()`; kind/method validation occurs afterward and cannot undo that work.
The adapter neither activates credentials nor independently refreshes them.
Expired or unsupported resolved credentials fail safely.

| Search path | Implemented and offline fixture-tested | Actual host / live qualification |
| --- | --- | --- |
| OpenAI, Anthropic, Google and OpenRouter API keys | Yes, including v1 request/format parity fixtures | Not run |
| OpenAI `chatgpt-browser` and `chatgpt-headless` OAuth | Yes, with synthetic credentials and host-owned renewal | Not run |
| Anthropic/Google OAuth and other methods | Blocked; rejection coverage only | Not run |

Each invocation has a thirty-second deadline; 128 invocations and 32 unsettled
connection resolutions are allowed. Resolution is coalesced without evicting
pending work to start another refresh. Cancelling one caller does not cancel
another. Cancellation stops waiting, requests and fallback for that caller and
discards late results. The host resolver has no AbortSignal: an in-flight host
refresh may still finish and persist after cancellation. No cancellation claim
extends to that host-owned work.

The v2 transport derives request construction and citation formatting from v1
without importing or refactoring the active plugin. This temporary duplication
ends with approved v1 retirement or a separately approved shared-core extraction
that preserves both suites. Fixture parity is not provider eligibility, OAuth
account-safety or live grounded-search qualification.

## Opt-in permission capture

`permission-capture` is an inactive native-v2 replacement, not a repair of the
active v1 recorder. Offline fixtures exercise native setup, asynchronous event
delivery, nonempty redacted JSONL and the public controls. They do not establish
actual OpenCode dispatch, TUI rendering or completion of a permission audit.

The option `enabled: true` registers a live subscription and five tools; it
does **not** start recording. Only `permission_capture_start` with `confirm:
"start"` opts its own execution-context session into capture. There is no
environment-variable autostart, arbitrary session ID or custom file option.
The default `scope: "shell"` accepts the compatibility alias `"bash"`;
`scope: "all"` means all actions in this session, not the whole server.

| Control | Inputs and boundary |
| --- | --- |
| `permission_capture_start` | `confirm: "start"`, optional `scope`; repeated starts cannot silently change scope or replace a writer |
| `permission_capture_stop` | `confirm: "stop"`; refuse new records and drain accepted writes |
| `permission_capture_status` | No arguments; reports only this session's handle, readiness, counters and gaps |
| `permission_capture_read` | Optional `limit`, default 50 and maximum 500; first bounded records from this instance's current owned file |
| `permission_capture_clear` | `confirm: "clear permission capture"`; requires stopped and fully drained capture |

Only matching `permission.asked` requests are recorded, using the request ID
for deduplication. Evaluation, replies and automatic allow/deny decisions are
not capture records. A pending request does not prove a banner was rendered.
Other sessions are discarded before prompt fields are inspected. Children
require their own explicit start. Another client using the same session may
produce matching requests; this is session scope, not client exclusivity.

There are at most sixteen independent handles per plugin instance. Logs use
the private `opencode/permission-capture-v2/` state namespace, a random instance
directory and hashed-session file names. Each file is exclusively created and
operated through its owned descriptor. Owned POSIX directories/files use 0700/0600;
Windows ACL isolation is unverified. Same-OS-user isolation is not a security
boundary. Logs survive unload, but tools never discover, resume, read or clear
older-instance, v1 or custom logs. Older-log review needs a separate explicit
file task; no automatic session-history recovery is provided.

Only an absolute `XDG_STATE_HOME` is used; relative values fall back beneath
`HOME/.local/state`. Symlinks anywhere in the state path are refused, including
symlinked home or state-directory ancestors. Storage-initialization failure
leaves the instance unavailable until plugin reload; tools do not repair paths
or recover old files. A failed start without a file leaves that handle
unavailable until reload. Errored handles with an existing file may be cleared
after stopping and draining; successful clear resets their error, but does not
restore a failed event stream. Reload never recovers previous capture files.

Schema-v2 records contain bounded request/action/resources, optional save/message
and tool-source identifiers, and only `command`, `description` and `workdir`
metadata. Whole events, arbitrary metadata and environment snapshots are not
persisted. Known credential forms are redacted before queueing, disk and output;
valid stored JSON is filtered and sanitized again during reads. Redaction is
best effort, not a guarantee that arbitrary secrets are detectable. Truncated
or omitted fields are not a safe basis for broad permission rules.
Raw text exceeding 32 KiB UTF-8 is replaced wholesale with an omission marker
before redaction, with `omitted` and `truncated` flags; smaller sanitized fields
retain the 8 KiB output bound.
Response-level `limited`/`truncated` flags describe a shortened record prefix;
record-level flags describe field data.

Bounds are 128 queued records across handles, 4,096 deduplication IDs and 8 MiB
per file, 64 KiB per record, 8 KiB per text field, 64 array entries and 2 MiB
per tool response. Exhaustion or write failure stops new admission and reports
incomplete/error status while retaining accepted data. Counters distinguish
observed, filtered, duplicate, written, dropped, malformed, errors and gaps;
an empty file alone never establishes that no prompts occurred.

Stop, read and disposal use a two-second drain bound. Timeout reports
stopping/unavailable, not successful drain; restart and clear remain blocked
while work is pending. Successful clear has no older queued append following
it. An issued filesystem operation cannot be cancelled or rolled back, and a
partial write may remain visible. Disposal stops admission, aborts the iterator
and releases registrations; incomplete cleanup is reported while owned cleanup
settles. Stream termination disables capture and reports incomplete coverage.

The existing permission-review skill and active policies are not uplifted by
this package. At a separately approved cutover, disable the old recorder before
registering the replacement's five identically named controls.

## Explicit provisioning, not activation

After separately choosing to apply these assets, provision only the
installed auth package directory. Do not install into the chezmoi source,
the repository, or a read-only container source mount.

macOS, WSL/Linux, and an already materialized writable container target:

```sh
auth_root="$HOME/.config/opencode/compat/auth-choice"
npm --prefix "$auth_root" ci --ignore-scripts --no-audit --no-fund
```

Native PowerShell:

```powershell
$authRoot = Join-Path $HOME '.config/opencode/compat/auth-choice'
npm.cmd --prefix $authRoot ci --ignore-scripts --no-audit --no-fund
```

Use public-registry access and your intended npm configuration; an isolated
validation must instead set user/global configuration to **distinct** empty
files. Do not enable lifecycle scripts, add `--force`, install another runtime,
or regenerate the lock to bypass a refusal. Provisioning does not perform
OAuth login, load OpenCode, or activate either sidecar.

The manifest permits the 2.x auth line; the committed lock initially selects
`2.0.0-next.6`. `npm ci` consumes that selection without floating it. The
OpenCode v1 `latest` auth train is not the correct dependency here.
Target-local dependencies are ignored by Git, chezmoi and mirror generation;
container materialization preserves them without copying them from a source.

## Future v2 activation requires a separate decision

This is a path/order illustration, **not a complete configuration or an
instruction to edit the working configuration now**. Substitute the actual
installed config directory; use file URLs appropriate to the platform.

```json
{
  "plugins": [
    "file:///ABSOLUTE/CONFIG/opencode/compat/auth-choice",
    "file:///ABSOLUTE/CONFIG/opencode/compat/auth-choice/auth",
    {
      "package": "file:///ABSOLUTE/CONFIG/opencode/compat/dcp-output",
      "options": { "enabled": true }
    }
  ]
}
```

Keep the sidecar before its auth loader. Do not also load the original npm
auth registration: upstream setup must run once. Keep the chosen unmodified
DCP registration separately; this output sidecar does not install DCP.
For a locally activated DCP package, `dcpPackageRoot` must name its actual
package root so inventory can be bound to its entrypoint. Normal npm DCP
activation uses the public package inventory instead.

The auth hook checks current activation and OAuth applicability, changes only
the named choice, and leaves definitions/history for upstream's reverse map.
API-key, non-named and unrelated requests remain untouched. Unknown affected
behavior is unavailable rather than silently guessed. DCP output is both
unregistered and internally disabled unless `enabled: true` is supplied.

Activation changes are loaded at OpenCode startup: quit and restart only
after an independently reviewed activation/configuration change.

## Evidence and limitations

The initial proof used OpenCode `2.0.28`, unmodified ex-machina
`2.0.0-next.6` (revision `27e883afe139c1989bc1deb378fdba82f94dddf1`), and
unmodified DCP `3.2.0`. Twenty-four offline groups exercised the real auth
entrypoints, helper and request/response callbacks with synthetic credentials.
The sidecar itself has **not** been live-OAuth qualified; the earlier live
auth result used a separate local source patch.

The actual DCP server proof completed ten local synthetic model requests:
default-allow compression, context/state membership, streamed and saved
terminal-marker removal, literal/tool preservation, finish/usage integrity
and restart readback. This is not native TUI, fleet, other-provider or
WebSocket qualification, nor a reproduction of the original rare #642 cause.

Filtering requires active DCP plus a recognized compact-numbering structure;
that is structural recognition, not cryptographic provenance. A deliberately
bare final `@12@` inside that scope is indistinguishable from an unwanted
suffix and is removed. Inline, quoted, fenced and nonfinal-block literals are
preserved. Unrecognized protocols or numbering remain untouched and reported
unqualified. The filter does not fix #655's unsupported ask mechanism;
upstream default-allow compression was proven without an ask workaround.

## Updates and retirement

There is no runtime patch-version or release-hash whitelist. Major ranges
and public capabilities define eligibility, not a claim that every release
was tested. Deliberate dependency updates must refresh the frozen lock and
run the small actual-auth hook-chain regression before activation. The
helper-only probe cannot certify every possible upstream change.

When upstream repairs named choices, the supported fixed-helper behavior is
a no-op. Confirm that with the actual selected release, then remove the
sidecar registration while retaining auth. Already-clean DCP output passes
through; retire its sidecar only after streamed/saved behavior is confirmed
for the selected protocol. Neither retirement nor a production switch is
part of installing these inactive assets.

Experimental private-fork permission/cancellation work remains preserved as
reference. These two compatibility fixes do not require that fork, but do
not establish that every other experimental change is obsolete. This bundle
does not reuse Claude CLI credentials, guarantee subscription-account safety,
or change the existing v1 holds, profiles, review plugins or refresh sentinel.
