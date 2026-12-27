<!-- markdownlint-disable MD007 MD013 MD023 MD031 MD032 MD034 MD040 MD041 MD051 -->
<!-- markdownlint-configure-file
{
  "no-trailing-spaces": false,
  "no-hard-tabs": true
}
-->

# Package Wrappers and Auto-Commit Flows

Shell wrappers in dotfiles can update package manifests and create git commits automatically.

## Package Manager Wrappers

| Tool | Wrapper Function | Manifest / Artifact | Behavior |
| :--- | :--- | :--- | :--- |
| Homebrew | `brew` | `brewfile.txt` | Updates Brewfile and commits on install/remove/tap changes. |
| Mise | `mise` | `configs/mise.toml` | Commits global or local mise changes depending on context. |
| uv | `uv` | `configs/uv_tools.txt` | Updates uv tool list and commits tool operations. |
| npm | `npm` | `configs/npm_globals*.txt` | Updates npm global package lists and commits changes. |
| npx | `npx` | none | Pass-through wrapper that enforces native Linux resolution on WSL2. |
| bun | `bun` | `configs/bun_globals.txt` | Tracks bun global package operations and commits updates. |
| bunx | `bunx` | `$XDG_STATE_HOME/bunx/commands.log` (or `~/.local/state/bunx/commands.log`) | Audits successful command usage only (no auto-commit behavior). |

On WSL2, wrappers prefer native Linux executables and reject `/mnt/<drive>/...`
Windows-mounted shims for tool-managed commands.

On macOS, `brew-update-all` repairs the
`janekbaraniewski/tap/openusage` formula link after formula upgrades. Homebrew
can suppress that link because the unrelated `openusage` cask has the same
token. Brewfile regeneration also preserves the formula's explicit
`link: true` setting; it does not restore the entry after the formula is
uninstalled.

On macOS, `brew install`, `brew upgrade`, and `brew cu` also check OneDrive, and
so does `brew-update-all`. They warn when the installed build is older than the
last one that ran, because OneDrive cannot open a sync database written by a
newer build. They also warn when `OneDrive.app` is missing while Homebrew still
lists the `onedrive` cask as installed. The warning does not change the exit
code.

`onedrive_repair` reinstalls OneDrive from Microsoft's CDN after checking the
package signature and asking for confirmation. It selects the last build that
ran, or the `onedrive` cask's build when the exact version is unknown and the
cask is not older. Pass a version to override that choice, for example
`onedrive_repair 26.145.0728.0010`.

## Safety Notes

- Review auto-generated commits before pushing.
- Do not use these wrappers in repositories where automated commits are undesirable.
- Never commit secrets from environment-derived files.
- WSL2 package hydration is owned by `ansible/wsl-playbook.yml`; the generic
  package hydration hook is for non-WSL hosts.
