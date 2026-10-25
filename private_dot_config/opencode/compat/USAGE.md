# Inactive OpenCode compatibility plugins

These files are managed assets, not active plugin registrations. They live
outside `plugins/` and `plugin/`, are not added to any current configuration,
and install no dependencies during chezmoi apply or container startup.
Your existing OpenCode v1 bridge and configuration remain unchanged.

## Contents and support boundary

| Directory | Purpose | Runtime target |
| --- | --- | --- |
| `auth-choice/` | Repair named tool choices before unmodified ex-machina auth | OpenCode 2.x and ex-machina auth 2.x, subject to capability checks |
| `auth-choice/auth/` | Re-export that same installation's upstream auth entry | OpenCode v2 only |
| `dcp-output/` | Remove a terminal standalone compact marker before display and persistence | OpenCode 2.x, active DCP 3.x, recognized Anthropic Messages HTTP/SSE |

Our two sidecars have v1 no-op adapters. **The upstream 2.x auth loader does
not support v1.** Replacing the bridge while staying on OpenCode v1 would
require the separate ex-machina 1.x release line and separate validation.
Do not register this bundle's 2.x auth loader in a v1 configuration.

No upstream auth or DCP source is vendored or patched. The auth sidecar and
the one-line auth loader resolve the same target-local `node_modules` tree.
DCP output compatibility has no additional package dependencies.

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
