<!-- markdownlint-disable MD007 MD013 MD023 MD031 MD032 MD034 MD040 MD041 MD051 -->
<!-- markdownlint-configure-file
{
  "no-trailing-spaces": false,
  "no-hard-tabs": true
}
-->

# Continuous Integration

GitLab CI provides a clean Linux check for short-lived feature branches and an
opt-in native Windows lane. An advisory GitHub Actions matrix runs the `fast`
suite on hosted Linux, macOS, and Windows for commits the push mirror carries
(see [GitHub mirror matrix](#github-mirror-matrix-advisory)). CI is not a
multi-device file-distribution system:
Git remains responsible for moving commits between devices, while CI verifies a
pushed commit independently of the development host.

The policy favors useful feedback within the GitLab Free compute allowance;
the GitHub matrix runs on the public-repo allowance and costs nothing here.
Only the `fast` Linux suite is automatic. Full Linux, Windows, and disposable
devcontainer runs are manual, and superseded automatic jobs are interruptible.

## Agent worktree workflow

OpenCode and Claude use global post-commit adapters that remain inactive unless
the current non-main repository has an executable `agent-wt-merge` helper and a
valid GitLab pipeline policy. A successful `oc-commit` or `cc-commit` that changes HEAD
injects guidance for the active agent; it does not publish anything.

The steps below apply to this repository's GitLab-policy mode. A copied helper
without either supported policy advertises only `inspect`, `ff`, and `no-ff`,
works without a pipeline runtime or `gh`, and merges locally with best-effort
fetching. GitHub repositories explicitly opt in with `configs/pipeline-guard.json`
as described below; workflow files alone do not opt in.
The global skill follows the selected helper's `Commands:` rows, not incidental
mentions of CI commands in its help text. Broken configured CI fails closed.

1. Develop and commit on a short-lived feature branch.
2. Separately approve publication and monitoring:

   ```sh
   "<main-worktree>/assets/agent-wt-merge" prepare-ci
   ```

   The helper captures the feature tip, performs a normal exact-SHA push to the
   same-named remote feature branch, verifies the advertisement, and polls
   `linux-fast` every 15 seconds for up to 15 minutes. It never pushes main,
   another branch, or tags.
3. After exact-SHA success, use `agent-wt-merge inspect` and the selected `ff`
   or `no-ff` command. The merge command fetches and rechecks publication and CI
   before changing local main.
4. After a real CI-backed merge, the helper exact-lease-deletes the remote
   feature branch before Beads closure. A bypass retains it. Local worktree and
   feature-branch cleanup remains separately permissioned.
5. Additional independent features may land on ahead-only local main without
   pushing between merges. Finish the batch before preparing its final SHA.
6. If the helper or push guard requires exact main-tip evidence, separately run
   `agent-wt-merge prepare-main-ci` from main before pushing.
   A no-ff tip directly based on advertised remote main can use feature-parent
   evidence; a two-parent batch tip requires its own successful job. Main
   preparation never pushes main or tags.
7. Push main, or retry the original push if it was blocked. The managed
   `pre-push` hook verifies the required SHA before Git sends the separately
   requested update.

Do not rebase or pull with rebase after the local merge and before the guarded
main push. Replaying the commit changes its SHA and invalidates exact-SHA
evidence. The managed repository-opt-in `pre-rebase` hook blocks this operation
when guarded main has commits that are absent from its policy remote-tracking
ref. It does not block non-main rebases or a main branch with no local-ahead
commits.

The OpenCode plugin and Claude hook are global adapters with repository-scoped
activation. They validate the local policy and derive the required job and
helper path from the current repository. They inspect local Git and inject
context only; they never call GitLab, push, merge, or delete refs. Restart
OpenCode after installing or changing its plugin because plugins are loaded at
session startup.

## Manual feature workflow

For a non-agent session, the equivalent publication step is:

```sh
git push -u origin HEAD
```

Wait for the exact commit's `linux-fast` job before using the merge helper. Do
not use a manual merge when the repository policy exists but the authoritative
helper is unavailable; that would omit the fresh CI, publication, remote-main,
and lease-cleanup checks.

## Preparing a batch for push

`agent-wt-merge` is also a human-facing command despite its name. After landing
several independent branches, local main may have a combined tip whose SHA has
never run CI. When the merge report or push guard identifies that SHA, finish
the intended batch and run from the clean, ahead-only main worktree:

```sh
./assets/agent-wt-merge prepare-main-ci
```

For an agent, this publication needs separate approval. The command reuses
successful exact-SHA evidence when available; otherwise it publishes only
`refs/heads/ci/main/<full-sha>`, polls `linux-fast`, and exact-lease-deletes the
temporary ref after real success and tip revalidation. Failure, timeout, bypass,
movement, or cleanup failure retains any published ref for diagnosis.

Then retry the original push separately, including its originally intended
flags such as `--follow-tags`. Neither the merge helper nor the push guard
pushes main or tags automatically. The guard does not create a CI ref or wait
for a job. Additional commits require successful evidence for the new SHA;
feature-job success or an earlier main result does not cover a changed batch.

## Rewritten main recovery

When guarded local main has unpushed commits and `origin/main` advances, use the
normal human pull alias from the main worktree:

```sh
gpls
```

`gpls` keeps its existing `git pull --rebase` behavior in generic repositories,
on non-guarded branches, and when guarded main is not both ahead and behind its
policy remote. For that exact divergence, it delegates to
`assets/guarded-main-sync`. Dirty worktrees are stashed first and identified by
their exact stash object ID.

The helper records the original tips in the Git common directory, rebases onto
the pinned advertised remote tip, and checks the rewritten SHA. It uses a
controlled internal `git rebase --no-verify`; this does not weaken the normal
`pre-rebase` hook or require a manual bypass. If evidence is absent, it publishes
only `<sha>:refs/heads/ci/main/<full-sha>` and polls for `linux-fast`. After real
success it revalidates local and remote state and exact-lease-deletes only an
unchanged temporary ref. Final recovery state is removed only after any `gpls`
stash is restored and dropped.

Rebase conflict, CI failure, timeout, override, remote movement, stash-restore
failure, and cleanup failure preserve recovery state and any applicable stash or
evidence ref. Inspect it with `./assets/guarded-main-sync status`, then use the
reported recovery action. After resolving a rebase conflict, run
`git rebase --continue` until the rebase finishes, then run
`./assets/guarded-main-sync resume` to validate the rewritten tip and obtain CI
evidence. `abort` is for an active rebase; `finalize` removes verified state
after restoring and dropping any recorded stash. If the sync was deliberately
abandoned, run `./assets/guarded-main-sync discard --confirm` once no rebase is
in progress. Discard leaves HEAD and the recorded stash untouched, and retains
state if a recorded CI ref cannot be safely cleaned. The helper never pushes
main or tags. After success, run the reported command separately:

```sh
git push
```

Humans and agents can also use `agent-wt-merge prepare-main-ci` for a clean
rewritten main that is already ahead and not diverged, with the same preparation
contract as a batch tip. Both paths obtain fresh exact-SHA evidence; patch
equivalence never reuses the original evidence.

When a branch has an open merge request, its MR pipeline owns `linux-fast`; the
parallel branch-push pipeline does not run a duplicate job. A `main` push also
does not automatically rerun `linux-fast`. Existing sync jobs continue to run on
`main` under their original rules.

The first merge that introduces a managed hook is a bootstrap exception: its
source copy is not installed into existing repositories until the Git-template
hook sync runs during a later `chezmoi apply`. Use the existing feature
publication and exact-SHA merge gate for that change; do not apply dotfiles
merely to make a source change testable.

## Pipeline rule table

| Pipeline context | `linux-fast` | Manual full and devcontainer jobs |
| --- | --- | --- |
| Feature push without an open MR | automatic, gating | manual, non-blocking |
| Feature push with an open MR | skipped; MR owns the SHA | manual, non-blocking |
| Non-Renovate merge request | automatic, gating | manual, non-blocking |
| `renovate/*` push or MR source | skipped | skipped |
| MR carrying the exact `renovate` label | skipped | skipped |
| `main` branch push | absent | manual, non-blocking |
| Scheduled pipeline | absent | manual, non-blocking |
| Web pipeline | absent | manual, non-blocking |
| Tag, API, trigger, or other source | absent | absent |

GitLab evaluates `rules` in order. Branch namespace is the primary Renovate
signal; the comma-delimited MR label is secondary. The targeted statusline,
Beads Kanban pin, and browser-policy sync jobs are separate and retain their
existing MR/push behavior, including on their Renovate branches.

## Jobs and artifacts

`linux-fast` and `linux-all` use the pinned full Debian image
`python:3.13.7-bookworm`. Before running tests, `linux-fast` downloads Node
24.21.0 for Linux x64 from nodejs.org, verifies the SHA-256 pinned in
`.gitlab-ci.yml`, and extracts only the Node executable. It also downloads
chezmoi 2.69.3 from the upstream GitHub release and verifies its pinned SHA-256
before installation. The `wsl2-pageant` tests need chezmoi to render their
fixture. Every declared capability of the selected Linux steps is required;
a missing tool fails rather than skipping its steps. When updating either
runtime pin, update its digest from the same release's upstream checksum file
(Node `SHASUMS256.txt`, chezmoi `checksums.txt`); a chezmoi bump also moves the
pins in `.github/workflows/platform-fast.yml`. `linux-fast` and `linux-all` set
`GIT_DEPTH: "0"` because `opencode-v2-preparation` reads historical baseline
commits that the project's default depth of 20 eventually drops. `linux-all`
installs no additional tools and requires only the capabilities named below:

```sh
./assets/run-tests.sh fast \
  --require-capabilities \
  --report-file ci-artifacts/linux-fast.json

./assets/run-tests.sh all \
  --require-capability bash \
  --require-capability git \
  --require-capability sh \
  --report-file ci-artifacts/linux-all.json
```

Neither command passes `--jobs`. `linux-fast` therefore runs up to as many
steps at once as Python's `os.cpu_count()` reports on the runner, capped at 4,
and `linux-all` runs one step at a time; see `docs/tooling/test-runner.md`.
To rule concurrency out while investigating a `linux-fast` failure, rerun the
command locally with `--jobs 1`.

`windows-all` is a manual job on GitLab's current Windows hosted-runner beta:

```powershell
pwsh -NoProfile -File ./assets/run-tests.ps1 all `
  --require-capability git `
  --require-capability pwsh `
  --report-file ci-artifacts/windows-all.json
```

`sh` is deliberately not in that `--require-capability` list even though
`agent-worktree-merge` declares it. A default Git for Windows install puts `cmd`
on `PATH` but not `usr/bin`, so `sh.exe` may be absent on the hosted runner. A
hard requirement would fail the whole job for that PATH gap rather than skip one
step, and a job that fails for environment reasons gets ignored. The step skips
with a stated reason instead.

The runner tag is `saas-windows-medium-amd64`; the job deliberately has no
container `image` because the hosted Windows executor does not support one. If
GitLab changes beta or subscription availability, a self-hosted Windows runner
can reuse the same command and capability contract.

### Why `windows-all` stays advisory

`windows-all` keeps `allow_failure: true`, and `tests/test_gitlab_ci.py` pins
that. The historical Windows measurement at `51ad959a` recorded 13 failing
`fast` steps unrelated to any one change — among them
`agent-attestation-windows`, `automation-provenance`, `test-runner`, and
`remind-beads-hook` — which made a blocking job unsuitable then.

After the portability fixes in `672aa7a1` (`dots-4jy.10.22`), GitHub-hosted
Windows `fast` reports recorded 27 passed, 5 platform-excluded skips, and 0
failed on consecutive `main` landings:
[run 38046378227](https://github.com/balaji-dutt/dotfiles/actions/runs/38046378227)
at `672aa7a1` and
[run 38047582104](https://github.com/balaji-dutt/dotfiles/actions/runs/38047582104)
at `105c2051`. Runs `38111656161` and `38111980723` confirmed the same totals
on 2026-10-11. Each Windows report had exit code 0, and its fast-suite step
succeeded; workflow success alone is insufficient under `continue-on-error`.
These hosted `fast` results do not verify the broader GitLab `windows-all`
suite or local MacBook/native-Windows runs.

Per-module Windows coverage remains visible where it can block.
`configs/automation-test-inventory.json` records the real
platform set for each covered entry, and `tests/test_automation_test_inventory.py`
asserts the merge-helper suite does not run on a platform its entry omits. That
check lives in the `fast` suite, which does block. Changing `allow_failure`
requires a separate enforcement decision; `dots-4jy.10.21` tracks the CI spike
and follow-up decisions.

`devcontainer-smoke` is a manual, non-blocking job that requires a self-hosted
runner carrying the `devcontainer-smoke` tag, Docker, the Dev Container CLI,
Python 3, and the preloaded `homelab-iac:base` image. It does not use a job image
or pull one:

```sh
DEVCONTAINER_SMOKE=1 \
DEVCONTAINER_SMOKE_ARTIFACTS=ci-artifacts/devcontainer-smoke \
python3 assets/devcontainer-smoke.py --run
```

The job remains pending when no matching runner is provisioned; its presence is
not evidence that a smoke run occurred. A run uses only repository sources,
synthetic temporary inputs, and a unique persistent volume. Docker networking is
disabled, commands are bounded, and cleanup plus diagnostics run after failures.

Artifacts are uploaded even when tests fail and expire after seven days. Their
JSON records selected steps, registered `covers` paths, skips, failures, and the
overall exit code. This is suite-registration coverage, not line or branch
coverage. The automatic fast suite also enforces the automation inventory's
classification, risk, and critical-behavior declarations; see
`docs/tooling/automation-coverage-policy.md`.

No CI cache is configured. `linux-fast` setup requires network access to
nodejs.org and GitHub release assets (including download redirects); the tests
themselves require no credentials, production Beads database, or live network.

The fast lane has 33 registered steps. Further admissions
require representative hosted timing within a provisional 75-second whole-job
target and a combined namespace forecast of at most 320 compute minutes per
month, including the separate Renovate runner. This reserves 80 of the shared
400 minutes. Setup and retries count toward the budget; local container timing
does not establish hosted performance. The hard job timeout remains 10 minutes.

## GitHub mirror matrix (advisory)

`.github/workflows/platform-fast.yml` runs `./assets/run-tests.sh fast
--require-capabilities` (the PowerShell entrypoint on Windows) on
`ubuntu-latest`, `macos-latest`, and `windows-latest`, and uploads each
platform's `--report-file` JSON as an artifact for seven days. No lane passes
`--jobs`, so each runs `fast` at the runner's default job count. On
`windows-latest` that is the only automated run of concurrent steps on native
Windows. A local native Windows checkout verified them once, on 2026-12-06 at
`c145e240`: three `fast` runs at one job and three at four had the same step
results and the same 861 case outcomes. The workflow exists to
answer a question GitLab Free cannot: what the `fast` suite does on hosted
macOS and Windows. The answer feeds the decision on whether to make GitHub the
canonical forge; it is not a merge gate.

When it runs: GitLab push-mirrors protected branches, which today means only
`main`, to `github.com/balaji-dutt/dotfiles`, so the matrix runs after each
landing and on manual dispatch from the Actions tab. The `push` trigger ignores
`renovate/**` so a wider mirror later would not spend macOS queue time on
dependency bumps. Superseded runs are cancelled on every ref except `main`, so
each landing keeps its own data point. Actions must be enabled on the mirror
repository once.

Why it cannot gate: the merge helper selects its provider from
`configs/pipeline-guard.json`, which does not exist here, and a main-only
mirror can never supply the feature-branch and `ci/<main>/<sha>` evidence the
GitHub contract needs (see [GitHub Actions opt-in](#github-actions-opt-in)).
`tests/test_github_workflows.py` asserts the policy file stays absent.

Why Windows is `continue-on-error`: the initial rollout had known Windows
`fast` failures, so an advisory Windows job preserved the macOS and Linux
signal. The hosted Windows lane now has verified zero-failure runs (see
[Why `windows-all` stays advisory](#why-windows-all-stays-advisory)); removing
`continue-on-error` remains a separate decision under `dots-4jy.10.21`.
Linux and macOS do fail the workflow; a red run there is the data this matrix
collects. Runtimes are pinned to the GitLab lane (Python 3.13,
Node 24.21.0) so a difference is a platform difference. Actions are pinned by
major tag; Renovate's `enabledManagers` allowlist excludes `github-actions`,
so those pins only move by hand.

Linux and macOS install chezmoi 2.69.3 from the upstream release with a pinned
SHA-256 for each runner architecture, verify it before installation, and add
`~/.local/bin` to `GITHUB_PATH`. Windows downloads `chezmoi-windows-amd64.exe`
from the same release, verifies its pinned SHA-256 with `Get-FileHash`, and
adds a directory under `RUNNER_TEMP` to `GITHUB_PATH`. This supplies the
required chezmoi capability for template-rendering tests, including
`wsl2-pageant` and `opencode-v2-isolation-render`. A chezmoi version bump
updates both version pins and all four checksums in `platform-fast.yml`.

Checkout uses `fetch-depth: 0` because `opencode-v2-preparation` reads its
baseline commits with `git show`; a depth-1 clone fails with
`Git query failed: show`.

Reading results:

```sh
gh run list -R balaji-dutt/dotfiles --workflow platform-fast.yml --limit 10
gh run download -R balaji-dutt/dotfiles <run-id>
```

Record per run: wall time per OS, the failing step ids from each
`fast-<os>.json`, and whether a failure is a test fixture gap or a product
difference. The spike ends when three consecutive runs on `main` give a stable
answer per platform; the forge decision and any Windows fixes are separate
Beads (`dots-4jy.10.21` tracks the spike).

## Main-push guard

`configs/gitlab-pipeline-guard.json` opts this repository into the managed
`pre-push` hook. The Python helper queries the GitLab API for project `44618209`
and requires an exact successful `linux-fast` job.

- A linear `main` tip checks the pushed tip SHA.
- A normal no-ff merge whose first parent is the advertised remote `main` checks
  its second, feature-parent SHA.
- Another two-parent tip checks the exact pushed main SHA, provided advertised
  remote main is its ancestor. This covers several local landings in one push.
- Non-fast-forward, octopus, missing-object, and unsupported histories fail
  rather than selecting a commit heuristically.

The single-merge feature-parent policy does not test changes made only while
resolving that merge. Push the feature branch again after amending its tip, or
use a manual full lane when integrated-tree behavior needs validation. Batch-tip
validation checks the integrated main commit rather than substituting success
from either feature parent.

The check fails closed when the pipeline is absent, pending, failed, or
unreachable. A non-successful main-tip job reports the required SHA and points
to explicit `prepare-main-ci` from main, followed by a separate retry of the
original push. Failed jobs still require investigation; preparation does not
turn failure into success.

SSH authentication for Git fetch/push does not authenticate REST requests. For
HTTPS policies, the checker prefers `glab` with credentials for the explicit
policy hostname, including its port. It runs a bounded, token-free
`glab auth status --hostname HOST --output json` probe once per check. A known
credential source selects glab even if that probe's API request failed; an
ambiguous result, timeout, credential-store failure, or conflicting API routing
blocks rather than downgrading to anonymous access. The checker never extracts
tokens, reads glab configuration files, or prints raw CLI diagnostics. API
requests use absolute policy URLs, not the remote's default GitLab context.

A missing glab binary or recognized missing host login uses anonymous urllib.
Plaintext HTTP policies also use urllib without sending stored glab credentials.
Structured results report the transport and fallback reason; PASS/error messages
identify the transport. glab 1.124.0 is
the inspected output-contract baseline, not a version pin: additive metadata is
accepted, while incompatible output fails closed. Tests do not require glab,
and this guard does not install it on native Windows or other platforms.

The same checker exposes a machine-readable exact-SHA mode to the shared
pipeline runtime used by `agent-wt-merge` and `guarded-main-sync`. Its outcomes
are `success`, `retryable`, `terminal`, `error`, and `bypass`. Missing/active
required jobs and HTTP 429, 502, and 503 are retryable; authentication failures,
malformed responses, and other request errors block. Status and retry headers
are read before parsing the body, including HTML rate-limit responses. Known
pipeline URLs remain available when a later jobs request fails.

Valid `Retry-After` seconds or HTTP dates produce an earliest-retry UTC instant
and duration, such as `Retry no earlier than 2026-11-01 14:30:00 UTC (in 27m 30s)`.
This is the server's retry floor, not a promise of passing CI. Missing, invalid,
or past values supply no usable server retry time. Pre-push checks once per
selected SHA and blocks promptly: it does not sleep, publish a CI ref, initiate
login, or bypass the gate.

Explicit `guarded-main-sync`, `prepare-ci`, and `prepare-main-ci` polling waits
at least the greater of the poll interval and the server retry delay, reporting
both when applicable. The initial check counts toward the 60-check cap.
`--poll-timeout` is one monotonic CI-phase budget covering login/API checks,
waits, and CI-ref publication; publication does not reset it. No further check
starts at/after the deadline. If the next legal retry cannot fit, polling stops
early with a budget-exhausted message rather than waiting out the whole budget.
`timeout_seconds` remains the per-request limit, shortened by the remaining
budget. This is not a whole-script watchdog: prior fetch/rebase and subsequent
cleanup/finalization are outside it, Git publication is not forcibly terminated,
and OS/network timeouts are not hard real-time guarantees.

CI failure or budget exhaustion retains existing guarded-sync recovery state,
the recorded stash, and any published owned CI ref; it does not push main/tags
or finalize recovery. The non-diverged exit-20 path creates no recovery state.
An empty recovery directory alone does not establish state loss; the historical
empty-directory incident has not been reproduced or explained.

For a deliberate temporary bypass, create the fixed override in the Git common
directory. It applies to all linked worktrees and remains active until removed:

```sh
override="$(git rev-parse --path-format=absolute --git-common-dir)/pipeline-guard.override"
touch "$override"
# perform the reviewed exceptional push
rm -f "$override"
```

```powershell
$common = git rev-parse --path-format=absolute --git-common-dir
$override = Join-Path $common 'pipeline-guard.override'
New-Item -ItemType File -Force $override | Out-Null
# perform the reviewed exceptional push
Remove-Item -Force $override
```

Every bypassed guarded push prints a warning. `git push --no-verify` is Git's
own broader escape hatch; neither mechanism is a security boundary.

The common-directory pipeline override does not authorize rebasing guarded
local main. Git's explicit `git rebase --no-verify` remains a reviewed escape
hatch because hooks are not a security boundary. A resulting rewritten main
must obtain fresh evidence through guarded `gpls` reconciliation or
`prepare-main-ci`; patch equivalence does not preserve exact-SHA
evidence.

For worktree merges, bypass does not count as CI success. The feature must still
be published at the exact SHA, and the remote feature ref is retained after the
local merge.

## GitHub Actions opt-in

Other repositories can use the same helper for feature gating, exact batch-main
preparation, and main-push enforcement with GitHub Actions. This does not change
dotfiles' active GitLab policy. Configure exactly one policy, in the authoritative
main worktree. The presence of both supported policy paths is an error.

Example `configs/pipeline-guard.json` in a consuming repository:

```json
{
  "$schema": "./schemas/pipeline-guard.v1.schema.json",
  "schema_version": 1,
  "provider": "github",
  "host": "github.com",
  "repository": "example/project",
  "guarded_remote": "origin",
  "guarded_ref": "refs/heads/main",
  "workflows": ["ci.yml"],
  "timeout_seconds": 5,
  "max_pages": 10
}
```

Replace the example repository and workflow selector. Select one to eight
numeric workflow IDs or filenames, not display names or job names. Selectors
are resolved to active workflow IDs and must be distinct. Every selected
workflow must complete with conclusion `success`; matrix sizes and optional or
conditional jobs remain the workflow's responsibility. Job details are progress
diagnostics, not a second acceptance rule. No YAML matrix reconstruction or
legacy commit-status rollup is used.

Workflows must accept `push` events for both feature branches and the reserved
`ci/<main>/<full-sha>` namespace. A main-only or pull-request-only workflow cannot
provide that evidence. Missing runs wait only within the helper's bounded
preparation timeout; the tool cannot distinguish delayed creation from a ref
that never triggers. It does not alter workflows, dispatch, or rerun them.

Git-expanded fetch and push URLs must unambiguously match the configured host
and repository. Ordinary HTTPS and `git@host:owner/repo.git` or
`ssh://git@host/owner/repo.git` URLs are supported; multiple destinations,
nonstandard ports, and unresolved SSH host aliases fail closed. Git URL rewrites
are checked after expansion, never changed by the helper.

### GitHub account selection

The backend calls `gh api` with an explicit host and repository. With no account
pin, normal `gh` environment/stored credential precedence applies. To use a
specific already-authenticated account in this clone, explicitly configure:

```sh
git config --local pipeline-guard.githubAccount bar
```

This selects only that stored account on the configured host; missing, expired,
or unauthorized access fails without trying another login. The helper isolates
the API-child environment and disables API debug output. It never switches the
global active account or writes tokens to arguments, logs, policies, or receipts.
Git transport authentication and commit authorship remain separate: this pin does
not choose an SSH key or change Git's credential helper. Account setup and pin
changes require explicit approval in agent sessions.

### GitHub landing and push evidence

Use `prepare-ci` with separate publication approval, then `inspect` and the
selected `ff`/`no-ff` merge. Evidence identifies repository, workflow, source ref,
exact SHA, `push` event, run ID, and attempt together. A same-SHA run on main or
another feature is not interchangeable. The newest eligible run and its current
attempt must remain consistent; old green attempts cannot mask a new failure.
Already-published SHAs can reuse matching evidence but may not trigger new runs.

Before deleting a successfully merged remote feature, the helper stores a
receipt under `<git-common-dir>/agent-wt-merge/evidence/v1/`. This clone-local
store is shared by linked worktrees and human/agent invocations, survives feature
worktree removal, and is outside `.opencode` and `.claude`. It contains references,
not cached success. Receipt-write failure after landing is reported as a partial
failure, retains the feature ref, and does not suppress independent Beads results.
Do not retry or roll back the landed merge.

The managed pre-push hook resolves the checked-out main worktree's policy and
checker even when invoked from an older feature worktree. It checks current
remote destination, advertised main, topology, policy, and remotely revalidated
receipt identity; it never publishes, polls, prunes, dispatches, or reruns CI.
A linear/single landing can use its feature receipt. A batched two-parent tip
requires exact final-main evidence from `ci/<main>/<full-sha>`. Main preparation
can also supply this deterministic evidence when a feature receipt is missing.
Corrupt or unverifiable metadata blocks and needs operator investigation.

Finish a batch, then separately approve `prepare-main-ci` from clean, ahead-only
main if needed. It publishes or reuses only the reserved exact-tip identity,
persists the receipt, revalidates tips, and lease-deletes the temporary ref after
real success. Retry the originally intended push separately. A later commit needs
evidence for its new SHA. GitHub has no `pipeline-guard.override` bypass; GitLab
job semantics and its explicit override remain unchanged. GitLab post-commit
reminders, pre-rebase protection, and guarded `gpls` reconciliation do not activate
for this GitHub policy.

### Receipt cleanup

From an attached main or feature worktree, preview with the authoritative helper:

```sh
"<main-worktree>/assets/agent-wt-merge" prune-evidence --json
```

Preview reports the store and eligibility reasons and may fetch main, but deletes
nothing. Only after separate approval run the same command with `--apply --json`.
Apply rechecks remote ancestry, local main, policy, record contents, and concurrent
operations. Only receipts whose recorded landing is included in fresh remote main
can be removed. Unassociated preparation, unpushed work, uncertain remote state,
and active operations retain records. Age is not an expiry rule, and a successful
pre-push check is not proof that the push succeeded. No Git refs, worktrees, or
GitHub runs are deleted. Stale locks/active markers require operator review; do
not break them automatically or hand-edit receipts to authorize a push.

### Install the complete GitHub contract

Local-only mode needs `agent-wt-merge` plus `resolve-python3`, which its `#!/bin/sh`
entry point execs to find an interpreter. That pair is not sufficient for GitHub
gating. An opted-in repository needs these files from the same reviewed revision:

- `assets/agent-wt-merge` and executable `assets/resolve-python3`;
- `assets/check-pipeline.py`, `assets/pipeline_guard.py`;
- `assets/pipeline_policy.py`, `assets/pipeline_runtime.py`;
- `assets/github_pipeline.py`, `assets/pipeline_evidence.py`;
- `assets/gitlab_pipeline_runtime.py` and `assets/check-gitlab-pipeline.py`, whose
  shared exact-ref and topology primitives are reused without opting into GitLab;
- `configs/schemas/pipeline-guard.v1.schema.json` and the repository's own policy.

Keep the helper executable. Python 3, Git, and an authenticated `gh` with stored
account selection support are runtime prerequisites. Install the reviewed managed
`pre-push` template as well: source files alone do not enforce a clone's pushes.

A GitHub-gated repository that upgrades across the `dots-iwon` helper revision by
way of `--update-main` can orphan one `.active-*` evidence marker: the pre-upgrade
helper handed its operation token to the replacement process through the
environment, and the new helper starts its own operation instead of inheriting
one. A leftover marker blocks `prune-evidence` for every record until it is
removed. Check `<git-common-dir>/agent-wt-merge/evidence/v1` for an `.active-*`
file with no running owner after that one upgrade. This cannot arise in a
GitLab-gated or local-only repository, which never create markers.
The existing `assets/git-template-hook-sync.py` reconciliation installs or updates
owned template copies, preserves custom hooks and valid `core.hooksPath`, and
reports cases needing manual integration. See
[existing-repository hook installation](../git-ai-coauthor.md#existing-repositories).
A normal dotfiles apply includes reconciliation and can affect several clones;
do not run it merely to test source changes or without deployment approval.

Agent skills are deployed through normal chezmoi-managed paths and mirrored
container assets. Restart OpenCode after deploying changed skills. Do not infer
GitHub enforcement from a global skill being present, an old installed hook, or
a preserved custom hook that has not integrated the guard.

The registered `github-pipeline` suite uses fake `gh`, synthetic tokens, and local
bare Git remotes with a fixture SSH transport; default tests require no live
GitHub access. It runs on POSIX lanes, not native Windows. A live consumer pilot
requires separate approval of the clone, policy, account, hook installation,
meaningful test commits, exact feature/temporary refs, and cleanup ownership.
Beads-Kanban is a worked example, never a hardcoded repository or matrix contract.

## Platform matrix and gaps

| Platform | CI status | Canonical command | Requirement or gap |
| --- | --- | --- | --- |
| Linux | automatic fast; manual all | `./assets/run-tests.sh fast` / `all` | GitLab Debian hosted runner; advisory `platform-fast` on the GitHub mirror |
| WSL2 | represented by Linux, not native | `./assets/run-tests.sh all` | no hosted WSL2 runner; Linux does not prove `op.exe` versus `op` selection. Local native evidence: `./assets/peer-env test all <suite>` from macOS while the WSL2 peer is reachable (`docs/tooling/peer-environments.md`) |
| Native Windows | manual all | `pwsh -NoProfile -File ./assets/run-tests.ps1 all` | current Windows hosted-runner beta or equivalent self-hosted tag; advisory `fast` via `platform-fast` on the GitHub mirror. Local native evidence: `./assets/peer-env test all <suite>` from macOS or WSL2 while a Windows peer is reachable; that run is inside an sshd session and does not verify link-following (`docs/tooling/peer-environments.md`, "Windows serving") |
| macOS | local only; advisory `fast` on the GitHub mirror | `./assets/run-tests.sh all` | hosted macOS is not available on the GitLab Free plan; `platform-fast` runs `fast` on GitHub-hosted macOS after each landing. From WSL2, `./assets/peer-env test all <suite>` runs it on the MacBook while it is reachable |
| Devcontainer | manual, non-blocking when a tagged runner exists | `DEVCONTAINER_SMOKE=1 python3 assets/devcontainer-smoke.py --run` | requires a self-hosted `devcontainer-smoke` runner with the preloaded image; otherwise the registered live step skips locally |

Missing optional tools remain explicit runner skips unless a lane names them
with `--require-capability`. A platform is not reported as passing when no runner
has executed its command, and the advisory GitHub matrix does not count as the
canonical pass for any row.
