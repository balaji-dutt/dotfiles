<!-- markdownlint-disable MD007 MD013 MD023 MD031 MD032 MD034 MD040 MD041 MD051 -->
<!-- markdownlint-configure-file
{
  "no-trailing-spaces": false,
  "no-hard-tabs": true
}
-->

# Inventory: macOS

This page lists the main managed targets expected on macOS.

## Core Dotfiles

| Area | Target Path | Source Pattern |
| :--- | :--- | :--- |
| Bash | `~/.bashrc` | `dot_bashrc.tmpl` |
| Zsh | `~/.zshrc`, `~/.zsh_plugins.txt`, `~/.local/share/zsh-modern-cli-hints.zsh` | `dot_zshrc.tmpl`, `dot_zsh_plugins.txt.tmpl`, `dot_local/share/zsh-modern-cli-hints.zsh` |
| Git | `~/.gitconfig` | `dot_gitconfig.tmpl` |
| Markdownlint | `~/.markdownlint-cli2.jsonc` | `dot_markdownlint-cli2.jsonc` |
| Prompt | `~/.p10k.zsh`, `~/.local/config/.p10k.zsh` | `symlink_dot_p10k.zsh.tmpl`, `dot_local/config/dot_p10k.zsh` |
| Mise | `~/.config/mise/config.toml` | `private_dot_config/mise/symlink_config.toml.tmpl` |
| Starship | `~/.config/starship.toml` | `private_dot_config/starship.toml` |

## Tool-Specific Config

| Tool | Target Path | Source Pattern |
| :--- | :--- | :--- |
| Claude | `~/.claude/**` | `dot_claude/**` |
| OpenCode | `~/.config/opencode/**` | `private_dot_config/opencode/**` |
| Agent of Empires | `~/.config/agent-of-empires/config.toml` | `private_dot_config/agent-of-empires/modify_config.toml` |
| Doom Emacs | `~/.config/doom/**` | `private_dot_config/doom/**` |
| LazyGit | `~/Library/Application Support/lazygit/config.yml` | `private_Library/private_Application Support/lazygit/config.yml` |
| Sublime Merge | `~/Library/Application Support/Sublime Merge/Packages/**` | `private_Library/private_Application Support/Sublime Merge/Packages/**` |
| Espanso | `~/Library/Application Support/espanso/match/**` | `private_Library/private_Application Support/espanso/match/**` |

## macOS Services and Scripts

| Area | Target Path | Source Pattern |
| :--- | :--- | :--- |
| LaunchAgents | `~/Library/LaunchAgents/*.plist` | `private_Library/LaunchAgents/*.plist.tmpl` |
| User bin scripts | `~/bin/vnc_monitor.sh`, `~/bin/nfs_dot_clean.sh` | `bin/executable_vnc_monitor.sh`, `bin/executable_nfs_dot_clean.sh` |
| Promptfoo runtime | `~/bin/promptfoo`, `~/.local/share/promptfoo-runtime/**` | `bin/executable_promptfoo`, `configs/promptfoo-runtime/**`, `.chezmoiscripts/run_onchange_after_install_promptfoo_runtime.sh.tmpl` |
| Devcontainer launcher | `~/bin/devcontainer-launch` | `bin/executable_devcontainer-launch.tmpl` |
| Browser policy profiles | `~/.local/share/dotfiles/browser-policies/justthebrowser/*.mobileconfig` | `.chezmoiscripts/run_onchange_after_browser-policies.sh.tmpl`, `configs/browser-policies/**` |
| NFS client defaults | `/etc/nfs.conf` | `.chezmoiscripts/run_after_macos-nfs-config.sh.tmpl` |
| Home SSH toggle (opt-in) | `/Library/LaunchDaemons/com.user.home-ssh.plist`, `/usr/local/libexec/dotfiles-home-ssh`, `/usr/local/etc/dotfiles-home-ssh.conf`, `/etc/ssh/sshd_config.d/050-dotfiles-home-ssh.conf` | `.chezmoiscripts/run_after_macos-home-ssh.sh.tmpl`, `configs/macos-home-ssh/**` |
| FirefoxPWA refresh | `~/bin/ffpwa-refresh` | `bin/executable_ffpwa-refresh`, `.chezmoiscripts/run_after_macos-ffpwa-runtime.sh.tmpl` |
| OpenUsage telemetry | `~/.config/openusage/hooks/claude-hook.sh`, `~/.config/opencode/plugins/openusage-telemetry.ts` | `.chezmoiscripts/run_after_macos-openusage-integrations.sh.tmpl` |

## FirefoxPWA Local Network Access

A FirefoxPWA web app for a LAN host can fail to connect while regular Firefox
opens the same URL and the app is switched on under System Settings > Privacy &
Security > Local Network. firefoxpwa compiles a launcher for each web app
without signing the finished bundle, so macOS identifies the running launcher as
`loader` and does not apply the permission saved under the app's bundle ID.

`ffpwa-refresh sites` signs every launcher with its own bundle ID after updating
the web apps, and `runtime` and `auto` finish with the same step. macOS keeps a
saved permission when a launcher is rebuilt and signed this way. Updating a web
app any other way, such as from the browser extension, rebuilds its launcher
unsigned. Quit all web apps, then sign the launchers again:

```sh
ffpwa-refresh sign
```

If the app still cannot connect:

1. Quit it, select its entry in the Local Network list, and click **-**.
2. Open it from its icon and click **Allow** when macOS asks. The first page
   load can fail while the prompt is open, so reload the page.

To check whether the launcher is the cause, quit the app and start it from a
terminal that has Local Network access. This bypasses the launcher:

```sh
firefoxpwa site launch --direct-launch <web-app-id>
```

`firefoxpwa profile list` prints the web app IDs.

## OpenUsage Telemetry

The Brewfile installs two unrelated products named OpenUsage: the
`janekbaraniewski/tap/openusage` formula provides the `openusage` CLI, while
the `openusage` cask installs `OpenUsage.app`. They are functionally unrelated,
but their shared Homebrew token can cause formula installs and upgrades to
skip linking the CLI. `brew-update-all` repairs that link. Outside the wrapper,
recover it with:

```sh
brew link janekbaraniewski/tap/openusage
```

Each macOS `chezmoi apply` asks the installed formula to render its bundled
Claude Code hook and OpenCode plugin in a temporary config root, then refreshes
the targets listed above only when their contents change. Claude registration
is added only to the rendered host settings; OpenCode discovers its plugin from
the global `plugins/` directory. Restart both harnesses after an integration
refresh.

OpenUsage 0.24.2 can report the OpenCode integration as `PARTIAL` even while
telemetry is working. Its detector checks only strict JSON in `opencode.json`
and does not recognize this repo's supported `opencode.jsonc` plus global
`plugins/` auto-discovery. Do not add a second `opencode.json` only to satisfy
the badge. Instead, verify the daemon's OpenCode snapshot after OpenCode
activity; `status` should be `OK`, `telemetry_last_event_at` should be recent,
and `telemetry_event_count` should increase:

```sh
openusage export --output - --source daemon \
  | jq '.snapshots[] | select(.provider_id == "opencode") |
      {status, telemetry_last_event_at: .attributes.telemetry_last_event_at,
       telemetry_event_count: .diagnostics.telemetry_event_count}'
```

## NFS Client Default

Each `chezmoi apply` checks `/etc/nfs.conf` and sets the macOS-wide NFS client
default to `nfs.client.mount.options = vers=4`. The hook preserves unrelated
settings and requests administrator access only when the file needs an update.

Existing mounts keep their negotiated version until they are disconnected and
remounted. After remounting, verify the active mount protocol with:

```sh
nfsstat -m
```

## NFS AppleDouble Cleanup

The `com.user.nfs-dot-clean` LaunchAgent runs `~/bin/nfs_dot_clean.sh` every
5 minutes and on mount events. Configure local cleanup roots in
`~/.config/nfs-dot-clean/paths`, one path per line. Blank lines and `#`
comments are ignored.

Enable or update the job on a macOS host:

```sh
chezmoi apply
mkdir -p ~/.config/nfs-dot-clean
$EDITOR ~/.config/nfs-dot-clean/paths
if ! launchctl print gui/$(id -u)/com.user.nfs-dot-clean >/dev/null 2>&1; then
  launchctl bootstrap gui/$(id -u) \
    ~/Library/LaunchAgents/com.user.nfs-dot-clean.plist
fi
launchctl kickstart -k gui/$(id -u)/com.user.nfs-dot-clean
```

If the LaunchAgent log reports `Operation not permitted`, macOS privacy
controls are probably blocking the launchd-started shell from accessing the
NFS volume. Grant Full Disk Access to `/bin/bash` and `/usr/sbin/dot_clean` in
System Settings, then run the `launchctl kickstart` command again.

## Container Build Sync (macOS)

On macOS, container build files are synced to:

- `~/Documents/development/container-dotfiles/**`

See `docs/devcontainers.md` for build/runtime details.

## Verify On This Machine

```sh
chezmoi managed
chezmoi diff --verbose
```
