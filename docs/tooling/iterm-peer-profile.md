<!-- markdownlint-disable MD013 MD041 -->

# iTerm2 profile for SSH sessions to other workstations

Gives SSH sessions from the Mac to another personal workstation (native
Windows, a WSL2 distro) their own background colour. Claude Code and AoE
usually run inside those sessions, so the colour is chosen to stay clear of
what those TUIs draw.

## Colours

`configs/iterm/Peer Plum.itermcolors` is an iTerm2 colour preset: background
`#370e34`, with the foreground, cursor, and ANSI colours of "Aubergine Royale"
from [mbadolato/iTerm2-Color-Schemes](https://github.com/mbadolato/iTerm2-Color-Schemes)
(MIT).

The background has to satisfy three constraints:

- **Distinct from the other profiles.** Neutral grey, green, navy, and red are
  already in use. Violet and indigo measure close to navy, teal sits between
  green and navy, and brown sits next to Claude Code's orange.
- **Dark.** Claude Code's dim text is `rgb(136,136,136)`. It reaches a WCAG
  contrast of 4.65 on this background; a mid-tone background drops it under 3.
- **Clear of colours the TUI paints as backgrounds.** Claude Code fills diff
  lines with dark green and dark red tints and message blocks with neutral
  greys. A terminal background near any of those makes the block disappear.

The weakest ANSI colour (red) has a contrast of 7.3 against the background.

### Previewing a change

This recolours the current tab only and saves nothing. Run it in a plain iTerm2
tab, outside tmux, then start `claude` and look at a diff. Close the tab to
discard.

```sh
for kv in bg=370e34 fg=dedcd3 bold=dedcd3 link=a4bcef \
  curbg=e4c17d curfg=370e34 selbg=dedcd3 selfg=370e34 \
  black=151b1b red=ec92ac green=a7d2aa yellow=e4c17d \
  blue=a4bcef magenta=d7a1e5 cyan=7fd3c5 white=c5c9c0 \
  br_black=898c8c br_red=f1acc0 br_green=bcddbe br_yellow=ead09c \
  br_blue=baccf3 br_magenta=e1b8eb br_cyan=9eded3 br_white=d3d6cf
do printf '\033]1337;SetColors=%s\a' "$kv"; done
```

To try another background, send one more sequence:
`printf '\033]1337;SetColors=bg=301a38\a'`.

## Manual iTerm2 setup (not managed by chezmoi)

iTerm2 rewrites its plist from memory when it quits, so make these changes in
the GUI. All of them are on the profile used for workstation SSH sessions
(**HomeLab Clients**).

1. **Settings → Profiles → Colors → Color Presets… → Import…**, choose
   `configs/iterm/Peer Plum.itermcolors`, then pick **Peer Plum** from the same
   menu.
2. **Settings → Profiles → Advanced → Automatic Profile Switching:** add one
   rule for each name typed after `ssh`:

   ```text
   &*ssh *<name>*
   ```

3. **Settings → Profiles → Advanced → Triggers:** the profile must not contain
   a **Send Text** trigger that matches shell-prompt-shaped lines. An agent
   prints such lines in its output, and the trigger would type into the
   agent's input box.
4. **Settings → Profiles → General → Title:** choose **Session Name** and tick
   **Applications in terminal may change the title**, so a remote agent can
   name the tab. See [terminal tab titles](iterm-titles.md) for why title
   reporting stays off.

### How the rule matches

A rule that starts with `&` matches the tab's local foreground job. From
iTerm2 3.6 it is compared with that job's full command line, so
`&*ssh *<name>*` matches the `ssh` process running on the Mac. Consequences:

- Nothing is installed on the remote host. Shell integration and
  prompt-matching triggers both need a recognisable remote prompt, which a
  full-screen agent never shows.
- The pattern is anchored at each end unless that end is a `*`
  (`stringMatchesGlobPattern` in iTerm2's `NSStringITerm.m`). Keep both the
  leading and the trailing `*`: without them `&ssh <name>` matches only a
  command line that is exactly `ssh <name>`, and a stray trailing space in the
  rule matches nothing.
- `<name>` is the text as typed (the SSH alias), not the resolved address, and
  the match is case sensitive. One rule covers several aliases that share a
  stem.
- The tab returns to its original profile when `ssh` exits.
- `scp`, `rsync`, and `./assets/peer-env` runs against the same host tint the
  tab while they run, because they spawn a matching `ssh`.
- A job rule scores lower than a hostname rule. If a trigger reports a
  hostname bound to another profile, that profile wins.
- `ssh` started inside a local tmux pane does not switch the profile: the
  tab's foreground job is the tmux client.

Host names stay out of this repository; the rules live only in iTerm2's own
preferences.

## Verification

```sh
# 1. In a plain iTerm2 tab. The background turns plum within about a second,
#    and returns to the original colour after exit.
ssh <name>

# 2. No switch? From a second tab, print the command line iTerm2 is matching
#    and adjust the rule text to it.
ps -o command= -p "$(pgrep -n -x ssh)"
```

On the remote side, start `claude` and then `aoe`. The tab stays plum while
either is full screen, and diff lines, dim text, and message blocks remain
distinct from the background.
