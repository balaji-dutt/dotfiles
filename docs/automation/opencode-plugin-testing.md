# Isolated OpenCode plugin testing

This is the Stage 1 test foundation for `dots-2urg`, not a fleet upgrade.
Active plugins, authentication, profiles and v1 holds remain unchanged.

## Two separate gates

The registered `opencode-plugin-runtime` step runs offline Python and Node
contract tests. It does not invoke Docker, install packages, download runtimes
or contact a model provider. It runs in the `fast` and `integration` suites:

```sh
./assets/run-tests.sh fast
python3 -m unittest tests.test_opencode_plugin_runtime
```

The opt-in smoke runs the actual released Linux binaries in disposable Docker
containers. Its exact matrix is in `configs/opencode-plugin-runtime.json`:

| Host | Runtime package | Plugin adapter |
| --- | --- | --- |
| 1.18.31 | `opencode-ai` | `@opencode-ai/plugin` server |
| 1.18.35 | `opencode-ai` | `@opencode-ai/plugin` server |
| 2.0.28 | `@opencode/cli` | `@opencode/plugin` setup |

Matching v1 authoring dependencies and v2 plugin/client 2.0.28 are installed
from the committed per-host locks with lifecycle scripts disabled. There is
no global installation or replacement of the active `opencode` executable.
The Node 24.21.0 Bookworm image is resolved against recorded public metadata
and executed only by the approved Linux architecture manifest digest.

## Run the opt-in smoke

Use an existing local Docker daemon and an absolute native Docker CLI path.
Create no daemon, context or credentials for the test. The storage parent must
already exist. On macOS, keep its path short enough for a Unix socket.

```sh
python3 assets/opencode-plugin-smoke.py client-check \
  --docker /usr/local/bin/docker --storage-parent /tmp

python3 assets/opencode-plugin-smoke.py prepare \
  --docker /usr/local/bin/docker --storage-parent /tmp

python3 assets/opencode-plugin-smoke.py run \
  --docker /usr/local/bin/docker --storage-parent /tmp \
  --prepared /tmp/oc-REPLACE_WITH_PREPARED_STORAGE
```

`prepare` prints the exact retained storage path. Supply that path explicitly
to `run`; the helper never searches for the latest snapshot. `--socket` may
select another existing local Unix socket if `/var/run/docker.sock` is absent.
Remote endpoints, non-socket paths and sockets with foreign owners are refused.
`--export-locks` is a maintenance operation that permits generating a missing
lock and writes the public manifests and locks into the fixture source. Ordinary
preparation refuses missing locks and checks the installed lock hashes against
the committed ones. Generated locks are reported as `generated-lock`, not
frozen installs.

Preparation acquires public npm artifacts and the anonymous public image, then
installs the frozen dependency graph in an owned container. It has network
access but receives no user home, checkout, SSH agent or Docker socket mount.
There is no registry-domain firewall claim during preparation. Registry refusal,
missing artifacts or a required lifecycle script are blockers, not reasons to
use saved credentials or enable scripts.

Execution has `--network=none`, no published ports, dropped capabilities, a
read-only root filesystem, bounded resources and private writable sandbox
paths. Only copied synthetic fixtures and verified prepared artifacts are
mounted, read-only. A deterministic model fixture and the OpenCode API use
loopback inside that container. No external paid model requests are made.

Before the first daemon operation of each invocation, the actual Docker CLI is
tested against an owned fake Unix transport. A synthetic helper canary
demonstrates helper discovery
with a deliberately contaminated PATH. A second invocation uses an empty PATH,
an absolute CLI binary, an explicit empty Docker configuration and an explicit
Unix endpoint; registry authentication must be anonymous. Ambient Docker
contexts, credential helpers, provider variables, proxies and SSH settings are
not propagated. The helper does not read the user's Docker configuration.
Native executable aliases are retained because OrbStack selects its command
from the invoked basename. Their resolved target and hash are rechecked on
every client call.

Before OpenCode starts, container inspection and in-container checks establish
the allowed mounts, environment, image, empty data state, absent host/system
configuration paths and blocked outbound connectivity. An excluded synthetic
project-plugin tripwire and v2's actual external-plugin inventory detect
unexpected discovery. `OPENCODE_PURE` is not used: it would disable the plugin
under test and make loader evidence meaningless. First-start writes occur only
inside the sandbox.

## Evidence and limits

Each host exercises tool registration and execution, before/after correlation,
client session lookup, result adaptation, invalid input, allow/ask/deny,
permission-event correlation and instance disposal/reload. A replacement
session must produce one event delivery from the replacement plugin instance.
Fixture-only tests separately cover frozen/replayed transforms and cancellation
of a pending approval; they are not labelled actual-host evidence.

The permission subscription has a positive readiness barrier. The ask case
requires its session, message, call and request IDs, a correlated reply, a
terminal tool outcome and at least five seconds of post-outcome observation.
Legacy `permission.ask` calls are counted separately. Missing readiness,
correlation, outcome or drain is a failure, not confirmed hook non-delivery.

Observed in the isolated Linux arm64 matrix:

| Measurement | 1.18.31 | 1.18.35 | 2.0.28 |
| --- | --- | --- | --- |
| Legacy `permission.ask` calls across the run, including the eligible ask | 0 | 0 | Not a v2 hook |
| Native rejection of the fixture's non-string input | No | No | Yes |
| Fixture rejects invalid input before its effect | Yes | Yes | Yes |
| Permission request mechanism | Tool context `ask` | Tool context `ask` | Client create + correlated event wait |

V1 delivered `permission.asked` and `permission.replied` events while the
advertised legacy hook was not called in these tests. This supports the
source-backed capture-dispatch diagnosis, but does not reproduce the user's
slash-command incident or explain creation of a zero-byte capture file.
The personal capture plugin and actual capture logs are not loaded or read.
Its source start/stop tools do not create or truncate files; its explicit clear
tool writes an empty file. No claim is made that clear was invoked in the
reported incident.

V1's declared Zod argument schema did not prevent the invalid value reaching
the custom fixture executor. The fixture has a defensive check. Reports keep
native schema rejection separate so that this does not become a false claim
about built-in validation.

On v2.0.28, `options.permission` controls tool discovery; it does not itself
request approval. The public plugin permission domain does not expose the
internal awaiting assertion API. The synthetic fixture uses the published
client's create endpoint and waits for its correlated reply before its effect.
This does not establish that DCP's required permission semantics can be ported
without additional design or supported APIs.

The smoke is Linux qualification, even when Docker is launched from macOS.
It does not qualify native macOS, WSL-host execution, native Windows, TUI
behavior, actual auth plugins, DCP, personal plugins or repository review loops.
Docker is not presented as a hardened sandbox for malicious code. Those
workstreams require their own approvals and tests. An independent general-purpose
adversarial code reviewer remains required for DCP fork changes; this harness
does not replace that review.

## Budgets, results and cleanup

Preparation, including the client probe, has 900 seconds. Each case has 180
seconds, each host 600 seconds and the matrix 1800 seconds. Each host allows at
most eight local model requests, with no model retries. Cleanup uses separate
bounded shutdown calls so an exhausted test deadline does not skip cleanup.

JSON output records status, image digest/architecture, exact runtime artifact
URLs/integrities/binary hashes, fixture hashes, host outcomes, permission
observations, lifecycle checks, native-schema measurements and legacy-hook
counts (`null` for the nonexistent v2 legacy hook). `host_result_schema`
describes the host result envelope. The printed
summary omits large traces; `report_file` points to a private full synthetic
report. Earlier host results remain present if a later host fails.

Owned containers are stopped and inspected as quiescent before removal.
Ownership or shutdown uncertainty makes the result blocked and retains private
storage for diagnosis; it is not a successful stage. Successful run staging is
removed. Prepared snapshots and private reports remain at their printed paths;
no daemon-wide pruning or deletion of unrelated resources occurs. Check that
there are no live owned containers before manually removing retained storage.
Prepared files are checked against their inventory on every run; changes require
a new preparation rather than silently reusing a modified snapshot.

The offline Python contracts require Python 3.11+ with tar extraction filters
and Node 20+ with experimental VM modules. Actual runtime execution uses the
pinned Node image. Native Windows runtime execution is not supported by this
POSIX/Unix-socket helper.

Required repository verification still includes changed-path `cz-audit`,
`chezmoi doctor`, the emitted `peer-env` commands and dotfiles review. Peer
testing runs the registered offline contracts, not runtime downloads or native
qualification. A skipped or unavailable environment is reported as unverified.

## DCP maintenance preparation

The opt-in DCP maintenance profile is separate from the foundation fixture.
Its implementation and qualification are in progress; preparation is not a
server/TUI compatibility result or production approval.

DCP's selected public upstream development workflow uses
`npm --ignore-scripts ci --legacy-peer-deps --no-audit --no-fund`, with inherited
`npm_config_ignore_scripts=true`. This explicit DCP-only exception disables npm
peer enforcement; it does not establish that OpenTUI, SDK or TypeScript peer
combinations work. Foundation installation keeps its existing policy.

Before acquisition, DCP preparation binds dependency-bearing manifest fields and
the complete lock to the selected upstream Git commit. Only two private package
identity name substitutions are permitted in the working lock. Networked
preparation receives exact original public lock bytes and stripped public
manifest fixtures, never private implementation or repository metadata. Original,
working and staged lock identities, npm version and peer policy are recorded in
private evidence. A failed install or changed lock blocks preparation without
regeneration, force, script enablement or automatic fallback.

Full maintenance qualification still requires upstream gates and actual DCP-loaded
server and PTY TUI checks on all three exact hosts. Output cleanup #642 remains
unresolved and interactive v2 compression approval #655 remains fail-closed;
neither is resolved by a dependency-policy exception.

### Explicit DCP inputs and execution

Use `dcp-source --checkout "$DCP_CHECKOUT"` to select a canonical, private-owned
checkout at the approved base and branch. Review its source and combined diff
digests before passing both explicitly to preparation:

```sh
python3 assets/opencode-plugin-smoke.py dcp-prepare \
  --checkout "$DCP_CHECKOUT" \
  --expect-source-sha256 "$DCP_SOURCE_SHA256" \
  --expect-diff-sha256 "$DCP_DIFF_SHA256" \
  --docker "$DOCKER_BINARY" --storage-parent "$PRIVATE_STORAGE"
python3 assets/opencode-plugin-smoke.py dcp-build \
  --prepared "$DCP_PREPARED" \
  --docker "$DOCKER_BINARY" --storage-parent "$PRIVATE_STORAGE"
python3 assets/opencode-plugin-smoke.py dcp-run \
  --prepared "$DCP_BUILT" --foundation-prepared "$FOUNDATION_PREPARED" \
  --docker "$DOCKER_BINARY" --storage-parent "$PRIVATE_STORAGE"
```

Each input is explicit; there is no newest-snapshot discovery. Preparation and
build receipts bind the selected source, original lock, image and artifact
inventories. A changed source, lock or artifact requires a fresh approved
snapshot. For `dcp-build`, `--prepared` selects a dependency preparation; for
`dcp-run`, the same flag selects a completed build directory. Every npm invocation
uses explicit and inherited script suppression; build/test/package gates execute
offline. Private source, patches and full reports remain outside public Git and
peer snapshots. Console summaries omit private build-gate stdout and stderr;
that output is retained only in the private report.

### Qualification state

**The DCP maintenance baseline is BLOCKED.** The current driver implements a
scoped smoke, not the entire approved acceptance matrix. Its successful subset
uses `dcp-smoke-observed`, with a machine-readable `qualification.status` of
`blocked` and an explicit unavailable-case ledger. The command remains nonzero
while mandatory acceptance evidence is unavailable.

Active-block counts do not prove model-context replacement or full absence of
compression effects. The report therefore names them as block-count
observations. Likewise, manual-file retention after reload and retention of an
uncompressed marker transcript after restart are not proof of restored DCP
compression behavior. Missing context-effect, negative-state-integrity,
global/agent permission, protected-content, cancellation/timeout, session-isolation,
registration-cardinality, compressed-session restoration and marker-policy cases
remain explicit blockers. Terminal emulation covers a constrained control subset;
it is not native-terminal or arbitrary-protocol qualification.

Observed Linux-arm64 evidence includes passing upstream test/type/build/package
and format gates, both v1 hosts reaching actual panel/context/stats/manual-mode
smoke observations, and v2 allowing compression then refusing `ask`. V2 TUI
qualification is unavailable. The last runtime attempt stopped at an incorrect
error-wording assertion. Correlated tool-error extraction and the conservative
qualification ledger have offline coverage but have not been runtime-qualified.
Earlier reports retain their original field names; they are not baseline passes.

Runtime retry budgets are approval boundaries, not automatic retry settings.
After the approved initial run, two corrective runs and one explicitly approved
additional attempt, further actual DCP runs are paused pending a new decision.
Do not rerun merely to obtain a green result. Preserve partial reports and
remove only proven-owned quiescent containers; uncertain cleanup stays blocked.

## Next-stage handoff

The migration inventory keeps DCP/private provisioning, auth wire comparison,
identity/attestation, capture repair, repo-specific review-loop adapters and
upstream package qualification as separate workstreams. Private SSH clone
ordering, native Windows v2 provisioning, DCP output/permission APIs and the
exact OpenUsage v2 issue link remain unresolved. DCP maintenance attaches to the
existing `dots-4qc`; `dots-lsx` and `dots-qizw` remain separate research work.

No runtime pass itself authorizes a production switch, account login, private
repo creation, plugin retirement or stage advancement. Those effects require
their own specific approval.
