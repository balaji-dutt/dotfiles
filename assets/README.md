<!-- markdownlint-disable MD007 MD013 MD023 MD031 MD032 MD034 MD040 MD041 MD051 -->
<!-- markdownlint-configure-file
{
  "no-trailing-spaces": false,
  "no-hard-tabs": true
}
-->

# assets/

This directory contains repo-only helper scripts for this repository.

Detailed audit documentation lives in `docs/tooling/cz-audit.md`. The
agent-facing worktree merge helper is documented in
`docs/agents/worktree-merge-helper.md`.

## Common Commands

Run from the repository root.

### Browser policy sync

```sh
python3 assets/sync-browser-policies.py --check
python3 assets/sync-browser-policies.py --write
```

No mode flag is equivalent to `--write`.

### Better Beads Kanban pin sync

Renovate bumps only the version sentinel in the three VSIX install sites; the
tag and asset name are derived from it inside each script, and the release
checksum is the one value Renovate cannot compute.

```sh
./assets/sync-beads-kanban-pin.sh --check
./assets/sync-beads-kanban-pin.sh --write
```

No mode flag is equivalent to `--write`. Both modes read the pinned version from
the two `run_onchange_after_install_better_beads_kanban.*.tmpl` scripts and the
homelab-IaC `devcontainer-common.sh`, fail if the three disagree, then
resolve the checksum from the release's `SHA256SUMS` asset (falling back to
hashing the VSIX). CI runs `--write` on `renovate/beads-kanban-*` branches and
`--check` everywhere else — see
`docs/automation/renovate-gitlab-runner-setup.md`.

### Beads release-note check

Before a core Beads client update can automerge, compare the host and
devcontainer pins and inspect every newer upstream release for incident
language:

```sh
python3 assets/check-beads-release-notes.py
```

The helper requires the `beads_version` pin in `.chezmoidata.yaml` and the
`@beads/bd` pin in the homelab-IaC `npm_packages.txt` file to be identical. It
then queries the public GitHub releases API and fails closed on input, API, or
rate-limit errors. Set `GITHUB_TOKEN` or `GH_TOKEN` when an authenticated API
request is needed; unauthenticated requests are supported.

For deterministic local testing, provide a GitHub releases JSON array without
contacting the network:

```sh
python3 assets/check-beads-release-notes.py \
  --releases-file <path-to-releases.json>
```

The fixture path is an input seam; the repository does not keep a live release
snapshot. Exit status 0 is clean, 1 means newer release notes contain an
incident term that has not been acknowledged in
`configs/beads-release-note-acks.json`, and 2 means the pins, release data, or
acknowledgement file could not be trusted.

The helper also prints the notes for every release between the pin at
`--base-ref` and the proposed pin. The default ref is
`origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME`, then
`origin/$CI_DEFAULT_BRANCH`, then `origin/main`. That output is
informational. With `--releases-file`, pass
`--changelog-file <path-to-CHANGELOG.md>` to include the changelog sections
without contacting the network.

CI runs this check only for `renovate/beads-core-*` push and merge request
pipelines. Better Beads Kanban uses the separate `renovate/beads-kanban-*`
dispatch.

### Beads and Dolt toolchain fetch

`assets/beads-toolchain.py` reads the `beads_version` and `dolt_version` pins
and fetches those exact upstream release binaries into a private directory.
It never touches the installed `bd` or `dolt`. Linux and macOS only.

```sh
python3 assets/beads-toolchain.py pins
python3 assets/beads-toolchain.py pins --ref origin/renovate/beads-core-clients
python3 assets/beads-toolchain.py fetch --bd 1.3.4 --dolt 2.7.3 --prefix <dir>
```

Run `pins` from the repository root, or pass `--repo-root`. It prints both
pins as JSON, from the working tree or from a git ref. `fetch` downloads each
release archive from GitHub, checks it against the sha256 digest the GitHub
releases API publishes for that asset, unpacks only the one binary into
`<dir>/bin`, and confirms that binary reports the requested version. A release
without a published digest is refused.

`<dir>` must be new, empty, or one this helper created (it leaves a
`.beads-toolchain` marker), so a mistyped prefix such as `~/.local` is refused
and the installed binaries stay as they are. A prefix that already holds the
requested, verified version is reused without downloading; the digest lookup
still needs the GitHub API.

Exit status 0 is success and 2 means bad input or a download that could not be
trusted. Set `GITHUB_TOKEN` or `GH_TOKEN` for an authenticated API request; the
token is never sent to the download hosts.

### Beads and Dolt upgrade rehearsal

`assets/beads-upgrade-rehearsal.py` copies the live Beads database, runs the
proposed `bd` and `dolt` on the copy, and reports whether the data and this
repo's helpers survive. Run it on the machine that hosts the Dolt database
before merging a `renovate/beads-core-*` merge request. Linux and macOS only.

```sh
python3 assets/beads-upgrade-rehearsal.py \
  --ref origin/renovate/beads-core-clients --stop-server
```

It stops the live Dolt server only for the duration of one copy, and only with
`--stop-server`. Everything else runs against the copy, in a scratch project
with no Dolt remotes. Exit status 0 is `RESULT: PASS`, 1 means a check failed
or the run crashed, and 2 means it refused before running the proposed
binaries. See `docs/beads.md` **Upgrade rehearsal** for the checks, the
restore point, and the merge checklist.

### Plannotator slash-command sync

Plannotator's slash commands ship as files upstream installs outside chezmoi:
`scripts/install.sh` copies the Claude skills into `~/.claude/skills`, and the
`@plannotator/opencode` package's `postinstall` drops its command stubs into
`~/.config/opencode/commands`. This repo runs neither, so the six files are
vendored and applied by chezmoi instead.

```sh
python3 assets/sync-plannotator-assets.py --check
python3 assets/sync-plannotator-assets.py --write
```

No mode flag is equivalent to `--write`. Both modes read
`configs/plannotator-assets.json` and fetch from the tag matching
`plannotator_version` in `.chezmoidata.yaml`; `--check` reports drift without
writing. After `--write`, run `bash ./assets/sync-devcontainer-assets.sh` to
mirror the Claude skills into container-dotfiles.

See `docs/plannotator.md` for why the upstream installer is bypassed.

### AI tooling drift check

Checks active MCP runtime declarations against the support matrix without
changing files or contacting external services:

```sh
python3 assets/check-ai-tooling.py
```

```powershell
py -3 assets/check-ai-tooling.py
```

See `docs/inventory/ai-tooling.md` for the scan boundary, update checklist, and
native-Windows preflight.

### Automation test inventory

Checks that every tracked automation candidate has exactly one ownership and
test-suite classification, without changing files or contacting external
services:

```sh
python3 assets/check-automation-test-inventory.py
```

```powershell
py -3 assets/check-automation-test-inventory.py
```

Use `--list-candidates` to review the tracked census and `--update-candidates`
to record it in `configs/automation-candidates.txt`.

### Test selection completeness

Checks, from source alone, that the steps in `configs/test-suites.json` select
every concrete unittest class once per platform:

```sh
python3 assets/check-test-selection.py
```

```powershell
py -3 assets/check-test-selection.py
```

See `docs/tooling/test-runner.md` for the rules and the reviewed exceptions.
See `docs/inventory/automation-testing.md` for discovery rules, classifications,
and the update workflow. Risk tiers, critical branch matrices, and new-script
review criteria are documented in `docs/tooling/automation-coverage-policy.md`.

### Automation provenance

Checks generated outputs, tracked devcontainer mirrors, derived Promptfoo pins,
Espanso render chains, statusline copies, and upstream-derived unslop copies
without changing files or contacting external services:

```sh
python3 assets/check-automation-provenance.py
```

```powershell
py -3 assets/check-automation-provenance.py
```

See `docs/inventory/automation-provenance.md` for authorities, accepted
divergences, offline boundaries, and the update workflow.

### Test suites

Runs repository tests through the same isolated suite contract on POSIX and
PowerShell hosts. No suite argument selects the fast suite:

```sh
./assets/run-tests.sh
./assets/run-tests.sh integration
./assets/run-tests.sh --list all
```

```powershell
pwsh -NoProfile -File ./assets/run-tests.ps1
pwsh -NoProfile -File ./assets/run-tests.ps1 integration
pwsh -NoProfile -File ./assets/run-tests.ps1 --list all
```

Available suites are `fast`, `integration`, `render`, `provenance`, `platform`,
and `all`. See `docs/tooling/test-runner.md` for capability skips, reports, exit
codes, suite registration, and fixture contracts. GitLab jobs and the guarded
feature-push workflow are documented in `docs/tooling/continuous-integration.md`.

### Peer environments

Runs this repo's audit and test suites on POSIX peers (macOS, Linux, WSL2)
against a snapshot of the current working tree, when that machine is awake.
`all` means every reachable other environment; agents should always use it,
and `fast` is the suite unless the changed test lives only in another one.
Runs remove their detached worktree and namespace ref by default, retaining
private diagnostics separately; `--keep-worktree` retains a run for debugging.
Update the peer's installed server to advertise `run-lifecycle-v1` before
using this client. The default execution budget is 900 seconds; the terminal
tool needs a longer budget (at least 25 minutes for one peer).

```sh
./assets/peer-env probe
./assets/peer-env audit all assets/cz-audit.sh dot_bashrc.tmpl
./assets/peer-env test all fast
./assets/peer-env clean all
./assets/peer-env config
```

On native Windows, from PowerShell, use Python 3.10+:
`py -3 ./assets/peer-env probe`, `py -3 ./assets/peer-env audit all <path>`,
and `py -3 ./assets/peer-env test all fast`. The helper explicitly uses Windows
OpenSSH, not Git's MSYS SSH. Native destinations, Pageant pipe selection, and
host-key trust must already be configured; see the Windows prerequisites in
`docs/tooling/peer-environments.md`.

A native Windows host can also serve. Its key's forced command names
`peer_env_windows_launcher.py`, copied to a folder only administrators can
write, which starts `peer-env serve` unelevated; `serve` refuses to run from
an elevated session. Windows peers are restricted-only, and the `via` config
key is gone. See "Windows serving" in the same document for the owner
checklist and the link-following limit.

Peers are listed in `~/.config/dotfiles/peer-envs.json`, which the private
dotfiles repo applies. The peer side is `peer-env serve`, pinned as the forced
command of a dedicated SSH key, so a client can only request the audit and
test entrypoints; those run from the pushed snapshot, so the key grants code
execution as the peer user through snapshot content, bounded by the scrubbed
environment and the absence of a shell. Exit 3 means nothing ran; copy the `report "..."` line the
command printed into the final response and move on. See
`docs/tooling/peer-environments.md` for the config schema, SSH setup, the
protocol, and what the helper never does.

### Disposable devcontainer smoke

Runs the production persistence and materialization phases in a disposable
container with synthetic read-only inputs and a uniquely named volume. The
required image must already exist; the harness disables pulls and networking:

```sh
DEVCONTAINER_SMOKE=1 python3 assets/devcontainer-smoke.py --probe
DEVCONTAINER_SMOKE=1 python3 assets/devcontainer-smoke.py --run
```

The probe creates no containers, volumes, or temporary files. The live run is
POSIX-only, has bounded commands, always removes its owned container and volume,
and writes diagnostics under `ci-artifacts/devcontainer-smoke/`.

### Claude MCP registration

Registers the user-scope Claude MCP servers declared in `configs/claude-mcp.json`.
Normally invoked for you — by the chezmoi hook
`run_onchange_after_claude_mcp_servers.sh.tmpl` on macOS/Linux/WSL2 applies, and
by the homelab-IaC devcontainer over its read-only `/tmp/host-dotfiles` mount.
Run it by hand to preview or reapply:

```sh
CLAUDE_MCP_DRY_RUN=1 python3 assets/claude-mcp-apply.py configs/claude-mcp.json
python3 assets/claude-mcp-apply.py configs/claude-mcp.json
```

Windows has a separate PowerShell implementation inside
`.chezmoiscripts/run_onchange_after_claude_mcp_servers.ps1.tmpl`. See
`docs/automation/claude-mcp.md`.

### Orphaned CBM index pruning

`cbm-prune-orphans.py` deletes codebase-memory-mcp indexes whose repository
root no longer exists, such as removed agent worktrees. The POSIX and Windows
`zz-prune-codebase-memory-mcp` apply hooks run it with `--apply` on every
`chezmoi apply` and protect the chezmoi working tree. An index is deleted only
when its root is absent and either the root's parent directory exists and is
not empty, or the nearest existing ancestor lies inside a Git working tree.
Indexes on an unmounted volume outside any checkout are kept. A root that
cannot be checked is kept too. Without `--apply` it only reports:

```sh
python3 -I assets/cbm-prune-orphans.py
python3 -I assets/cbm-prune-orphans.py --apply --keep "$(chezmoi source-path)"
```

The Windows hook probes `python3`, `python`, then `py -3` for Python 3.9+ and
prefers `~/.local/codebase-memory-mcp.exe`. Windows drive/share roots and
incompletely qualified paths are kept; `--keep` is case-insensitive there.
A missing interpreter or binary skips pruning. A CLI error or 180-second
timeout warns and skips while another CBM process runs, otherwise it fails. A
binary that also fails `--version` is reported as broken and always fails.
See `docs/automation/claude-mcp.md`.

### Existing Git hook sync

`git-template-hook-sync.py` copies the hooks from the managed Git template into
existing repositories. The POSIX and Windows `20-git-template-hooks` apply
hooks invoke it with the standard development roots on every `chezmoi apply`.

The helper stores content-hash ownership beside each repository's Git hooks. It
updates or removes only unchanged owned copies, adopts byte-identical hooks,
and migrates exact historical `prepare-commit-msg` copies identified by a
hook-name-specific SHA-256 allowlist. Unknown, locally edited, and unrelated
hooks are preserved. Valid custom `core.hooksPath` values are reported and left
alone.

Repositories rejected by Git's `safe.directory` ownership check are skipped
with an informational message. Trust must be granted deliberately through Git
configuration; the helper never weakens or bypasses that check.

This repository also opts into managed `pre-push` and `pre-rebase` checks. The
first requires a successful GitLab `linux-fast` job before `origin/main` is
pushed; the second blocks rewriting guarded local main while it has unpushed
commits. Both are no-ops in repositories without
`configs/gitlab-pipeline-guard.json`; see
`docs/tooling/continuous-integration.md` for normal use and explicit escape
hatches. Agent worktree sessions use `agent-wt-merge prepare-ci` before merging.
For humans, `gpls` delegates to `guarded-main-sync` only when policy-guarded main
is both ahead and behind its remote. It performs a recorded rebase, publishes
and monitors only the rewritten exact tip on a reserved temporary ref, restores
an exact dirty-worktree stash, and reports the separate final `git push`.
If a rebase conflicts, finish `git rebase --continue` and run
`./assets/guarded-main-sync resume` before finalizing. For an abandoned sync
without an active rebase, `./assets/guarded-main-sync discard --confirm` removes
recovery state without changing HEAD or dropping the recorded stash; it retains
state when a recorded CI ref cannot be safely cleaned. Use `abort` during an
active rebase and `finalize` only after CI verification and stash restoration.
`agent-wt-merge prepare-main-ci` remains the agent-facing compatibility command
for a clean rewritten main that is already ahead and not diverged. None of these
commands pushes main or tags.

For a targeted reconciliation, pass the template directory and one or more
roots explicitly:

```sh
python3 assets/git-template-hook-sync.py \
  --template-hooks-dir "$HOME/.config/git/template/hooks" \
  --repo-root "$HOME/Documents/development"
```

`--root-timeout SECONDS` scans each root in its own process and prints a summary
per root. A root that does not finish in time, such as a stalled network mount,
is skipped with a warning and does not fail the run. Synchronization errors in
any root still exit 1. The POSIX apply hook passes `--root-timeout 60`; the
Windows hook sets no limit.

### macOS / Linux / WSL2

```sh
./assets/cz-audit.sh check <repo-relative-path>
```

### Windows (PowerShell 7)

```powershell
pwsh ./assets/cz-audit.ps1 check <repo-relative-path>
```

### Examples

```sh
./assets/cz-audit.sh check dot_bashrc
./assets/cz-audit.sh check .chezmoiignore
./assets/cz-audit.sh check .chezmoi.toml.tmpl
./assets/cz-audit.sh check ansible/site.yml
pwsh ./assets/cz-audit.ps1 check bootstrap-wsl.sh
```

## Beads sync

The interactive shell wrappers redirect exact `bd dolt pull` and `bd dolt push`
commands to the helper. Pull avoids the dirty-table merge bug; push verifies a
Dolt remote before doing any push work. Every other `bd` operation is unaffected.

Agents bypass the interactive wrapper with `command bd` on POSIX or `bd.exe` on
native Windows. They must invoke the helper explicitly when synchronization is
intended rather than sourcing shell startup files.

### macOS / Linux / WSL2

With direnv loaded inside this repository, `assets/` is on `PATH`, so an
interactive shell can use the extensionless launcher:

```sh
beads-sync status
beads-sync pull
beads-sync push
```

Without direnv, including in agent and non-interactive shells, keep using the
explicit entrypoint (for example, `./assets/beads-sync.sh status`).

### Windows peer mode (PowerShell 7)

These commands apply only to a Windows checkout that owns a local Dolt
database:

```powershell
pwsh -NoProfile -File ./assets/beads-sync.ps1 status
pwsh -NoProfile -File ./assets/beads-sync.ps1 pull
pwsh -NoProfile -File ./assets/beads-sync.ps1 push
```

This repository's native Windows checkout runs in client mode and deliberately
has no local Dolt database. The PowerShell helper therefore refuses these
commands and prints the corresponding WSL2-host command; run
`./assets/beads-sync.sh` from the WSL2 checkout instead.

Commands are `status`, `clean`, `pull`, `push`, `init`; both accept a dry-run
and a backup flag (`init` rejects backup — there is no database to export at
that point). The helper refuses to reset any table that is not listed in
`dolt_ignore`. `init` rebuilds a wedged peer from the sync remote after
`.beads/dolt` has been moved aside — see the Recovery section of
`docs/beads.md`.

## Agent Worktree Merges

Agents landing a feature worktree should use the repo-local helper instead of
generating ad hoc shell or Python snippets. The agent skills invoke the copy
from the checked-out main worktree while keeping the feature worktree as the
current directory. A manual feature-local invocation delegates to that main
copy when available:

```sh
./assets/agent-wt-merge inspect --fetch --json
./assets/agent-wt-merge ff --actor opencode
```

See `docs/agents/worktree-merge-helper.md` for the full workflow and safety
rules.
