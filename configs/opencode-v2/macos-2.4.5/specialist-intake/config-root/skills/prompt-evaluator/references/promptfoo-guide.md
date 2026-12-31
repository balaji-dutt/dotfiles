# Promptfoo Configuration Guide

Reference for generating `promptfooconfig.yaml` files for automated prompt
evaluation.

## Runtime prerequisite

Use an existing lockfile-managed Promptfoo runtime. Static content providers
need no live SDK. The compatibility-named verifier scripts check this LEGACY
managed bundle; they are not installers or native-compatibility qualification:

- `promptfoo`
- `@opencode-ai/sdk`
- `@anthropic-ai/claude-agent-sdk`
- `@anthropic-ai/sdk`

Promptfoo loads provider SDKs at runtime. A standalone global or mise install of
an SDK is not sufficient when the Promptfoo package cannot resolve that sibling.
Set `PROMPTFOO_RUNTIME_DIR` when the managed package root is not the current
project or `~/.local/share/promptfoo-runtime`, then run the platform verifier in
this skill's `references/` directory only when separately authorized. The
verifiers' existing filenames and bytes are retained; no native SDK checks
are substituted. They do not install unpinned packages. If validation fails,
provision the bundle through the host or project's lockfile workflow under
separate execution approval. Without that approval, stop for the owner.
Missing tools, packages, or bindings are infrastructure blockers, not implicit
permission to install, rebuild, bootstrap, or bypass a gate. Provisioning does
not supply a missing native adapter or authorize provider substitution for
the native lane.

## Provider selection

Choose the provider that exercises the behavior under test:

- `opencode:sdk` uses the inspected legacy `@opencode-ai/sdk` adapter. Its
  `/v2` SDK import is not the native OpenCode 2.4.5 API. Native live evaluation
  is unavailable with Promptfoo 0.121.11; no native provider recipe is supplied.
- `anthropic:claude-agent-sdk` (alias `anthropic:claude-code`) exercises a Claude
  agent workflow and requires `@anthropic-ai/claude-agent-sdk`.
- `anthropic:messages:<model>` or `anthropic:completion:<model>` calls Anthropic
  directly and requires `@anthropic-ai/sdk` plus API credentials.
- `echo` only previews rendered prompts. It does not prove a provider SDK can
  load or authenticate.

Prompt text and rendering contracts can use deterministic assertions plus
in-session LLM-as-judge. Deliberately selected Claude Agent SDK and direct
Anthropic API behavior use their matching providers with separate execution
approval and credentials. They are not native OpenCode substitutes. Never use
root-v1, API, bridge, or model-fragment fallback for the native lane.

## Native OpenCode 2.4.5: live adapter unavailable

The source contract at `891bb1ba27226896e237752663fa4d9e5067ed1d` differs
from the inspected Promptfoo 0.121.11 adapter. `@opencode/client` exposes
`OpenCode.make` with URL/fetch/headers; embedded `@opencode/sdk` exposes
`OpenCode.create` and async close/dispose. Neither is the legacy factory.
Native sessions use location, model `{id, providerID, variant?}`, and plural
`permissions` rules `{action, resource, effect}`. Prompt input uses `text`,
not legacy parts/model/tools parameters.

The following are source-only acceptance constraints, NOT an executable
provider, an SDK loading test, or runtime evidence:

| Case | Native source-contract requirement |
| --- | --- |
| Wrong version or PID | `/api/info` version/PID must agree with the intended host; a healthy response alone is insufficient. |
| Another checkout | `/api/location` with the exact requested directory must return that directory and the intended project identity. |
| Sibling worktree | Check the exact target directory, not merely the common repository root. |
| Same project, wrong directory | Shared project ID/directory/canonical identity never substitutes for exact location; session location must agree. |
| Authentication handoff | Native client headers and service authentication are separate from the endpoint URL; never put credentials into URLs or logs. |
| Caller-owned cleanup | Do not terminate a caller-owned host or remove a caller-owned session. Native `ensure` can start/recover/replace a host and is not a passive verifier. |
| Legacy tools map | The legacy all-false boolean tool map does not establish native permission isolation or cover dynamically registered tools. |
| Inbox acknowledgment | `POST /api/session/{sessionID}/prompt` returns an inbox user item, not completed assistant output; completion/output/error evidence is still required. |

Native creation/removal are under `/api/session`; cancellation uses interrupt.
Information/location routes are `/api/info` and `/api/location`, not legacy
`/global/health`, `/path`, or `/project/current`. Native serve supports loopback
and ephemeral ports, but its startup/authentication contract differs; endpoint
parsing alone does not qualify it. Only an owned embedded host has an owned
`close()` lifecycle. SDK loading, discovery, authentication, provider routing,
and permission enforcement remain unverified.

Classify the missing native adapter as infrastructure unavailability, never
a prompt failure or a synthetic live PASS. If acceptance insists on native
live execution, stop for a bounded decision. Do not build a new provider or
turn a legacy procedure into a native recipe by renaming endpoints.

## Repository-targeted OpenCode evaluation

LEGACY ADAPTER REFERENCE ONLY. The procedure, server script, checks, tools map,
and OpenCode provider examples in this legacy section are not native 2.4.5
guidance and cannot fill the native adapter gap. Use them only for explicitly
selected legacy acceptance under separate execution approval. Inactive bundle
preparation does not run them.

### Decide what the candidate is

| Candidate | How to evaluate it |
| --- | --- |
| Prompt text | Point Promptfoo at the candidate prompt file. Prompt edits are direct inputs and do not require an OpenCode restart. |
| Agent, skill, plugin, or other startup-loaded configuration | Stage or generate the candidate into an isolated fixture rooted at the intended repository/worktree before server startup. Restart after every candidate configuration change. |

Starting OpenCode from a source repository does not by itself prove that it
loaded ungenerated source files. Confirm that the candidate artifact is in a
location OpenCode discovers at startup rather than silently evaluating an older
installed copy.

### Start a fresh owned server

Run the server from the exact repository or linked worktree under evaluation:

```bash
TARGET_DIR="$(git -C "/absolute/path/to/target-worktree" rev-parse --show-toplevel)"
SERVER_LOG="$(mktemp "${TMPDIR:-/tmp}/promptfoo-opencode.XXXXXX.log")"
SERVER_PID=""

cleanup_opencode_eval() {
  if [ -n "${SERVER_PID:-}" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  command rm -f -- "$SERVER_LOG"
}
trap cleanup_opencode_eval EXIT INT TERM

(
  cd "$TARGET_DIR"
  exec opencode serve --hostname 127.0.0.1 --port 0
) >"$SERVER_LOG" 2>&1 &
SERVER_PID="$!"

BASE_URL="$(
  python3 - "$SERVER_LOG" <<'PY'
import pathlib
import re
import sys
import time

log_path = pathlib.Path(sys.argv[1])
for _ in range(100):
    text = log_path.read_text(errors="replace") if log_path.exists() else ""
    match = re.search(r"http://127\.0\.0\.1:\d+", text)
    if match:
        print(match.group(0))
        break
    time.sleep(0.1)
else:
    raise SystemExit("OpenCode did not advertise a loopback endpoint")
PY
)"
```

Port `0` asks the operating system to select one currently available loopback
port. It does not expose every port. The polling block captures the
`http://127.0.0.1:<port>` endpoint that OpenCode advertises in `SERVER_LOG`; do
not guess a port or reuse an unverified server discovered elsewhere.

Do not add `--pure` automatically. It can be useful when external plugins are
explicitly outside the test, but it invalidates a test whose candidate or
behavior depends on plugin loading.

### Verify health, version, and repository identity

Before Promptfoo sends a test, verify the server against the intended target.
The following check uses only Python's standard library after `BASE_URL` is
captured:

```bash
EXPECTED_VERSION="$(opencode --version)"

python3 - "$BASE_URL" "$TARGET_DIR" "$EXPECTED_VERSION" <<'PY'
import json
import pathlib
import sys
import urllib.parse
import urllib.request

base_url, target_dir, expected_version = sys.argv[1:]
target = str(pathlib.Path(target_dir).resolve())
parsed_url = urllib.parse.urlparse(base_url)
if parsed_url.scheme != "http" or parsed_url.hostname != "127.0.0.1":
    raise SystemExit("OpenCode endpoint is not loopback HTTP")
if parsed_url.port is None:
    raise SystemExit("OpenCode endpoint does not advertise a port")


def get_json(route):
    with urllib.request.urlopen(f"{base_url}{route}", timeout=5) as response:
        return json.load(response)


def resolved(value):
    if not value:
        return None
    return str(pathlib.Path(value).resolve())


health = get_json("/global/health")
if health.get("healthy") is not True or health.get("version") != expected_version:
    raise SystemExit("OpenCode health/version check failed")

path_info = get_json("/path")
if resolved(path_info.get("directory", "")) != target:
    raise SystemExit("OpenCode directory does not match target")
if resolved(path_info.get("worktree", "")) != target:
    raise SystemExit("OpenCode worktree does not match target")

project = get_json("/project/current")
project_paths = [project.get("worktree", ""), *(project.get("sandboxes") or [])]
if target not in {resolved(value) for value in project_paths if value}:
    raise SystemExit("OpenCode project does not contain target worktree")
PY
```

For a normal checkout, `/project/current.worktree` usually matches the target.
For a linked worktree, it may name the common/main project root while the exact
target appears in `sandboxes`. `/path.directory` and `/path.worktree` must still
match the requested target. These checks prevent a healthy server for another
repository or concurrent worktree from producing misleading results.

### Configure Promptfoo explicitly

Substitute the captured endpoint and exact target path into a task-local config:

```yaml
providers:
  - id: opencode:sdk
    config:
      baseUrl: http://127.0.0.1:<advertised-port>
      working_dir: /absolute/path/to/target-worktree
      provider_id: anthropic
      model: claude-sonnet-4-20250514
      tools:
        bash: false
        edit: false
        write: false
        read: false
        grep: false
        glob: false
        list: false
        patch: false
        todowrite: false
        todoread: false
        webfetch: false
        question: false
        skill: false
        lsp: false
```

When legacy `working_dir` is set, the inspected adapter enables several
read-oriented tools by default. The shown map disables its known defaults,
not every possible dynamically registered tool. It is not native permission
isolation. Legacy tool-behavior tests need an isolated fixture and only the
minimum required keys enabled.

Supplying `baseUrl` makes Promptfoo connect to that server; do not mix in
Promptfoo server-spawn options and assume they affect an already running
server. Run the live evaluation manually, capture its result, and let the trap
terminate the owned process and remove the temporary log.

### Reuse a caller-owned server only by explicit handoff

If a caller already owns the desired server, pass its URL only for the current
command:

```bash
PROMPTFOO_OPENCODE_BASE_URL="$VERIFIED_BASE_URL" \
  promptfoo eval -c /tmp/task-promptfooconfig.yaml
```

Reference it from YAML as:

```yaml
baseUrl: "{{env.PROMPTFOO_OPENCODE_BASE_URL}}"
```

Run the same health, version, `/path`, and `/project/current` checks before use.
Do not terminate the caller-owned process. Never use fixed ports or create
repository-specific environment variable names.

### Classify failures and retain only useful assets

Failure to start the server, load the SDK, authenticate, pass health checks, or
match repository identity is an infrastructure failure. Record it separately
from prompt behavior. An in-session LLM-as-judge assessment is separate static
evidence; it cannot replace native-live acceptance, imply a provider passed,
or turn an infrastructure failure into a prompt failure.

Keep one-off configs, logs, and result files in task-local temporary storage and
remove them after reporting. Commit a config or result only when it represents a
stable public contract or a deliberate regression gate. Credentialed live
provider runs stay manual and opt-in rather than becoming required CI.

## Basic Configuration

Choose one provider deliberately. In this example, `opencode:sdk` entries are
legacy-only, not native 2.4.5. Anthropic entries are their own opt-in routes,
not substitutes for native acceptance. For offline/static runs, select only
a deterministic provider and deterministic assertions; do not inherit the
example's model-graded assertion or an implicit live judge.

```yaml
# promptfooconfig.yaml
description: "Evaluation for [agent name]"

prompts:
  - file://path/to/prompt.md

providers:
  # Use OpenCode SDK to route through your configured providers
  - id: opencode:sdk
    config:
      provider_id: anthropic
      model: claude-sonnet-4-20250514

  # Or for OpenAI via OpenCode SDK
  - id: opencode:sdk
    config:
      provider_id: openai
      model: gpt-4o

  # Requires @opencode-ai/sdk in Promptfoo's managed package root

  # Or exercise the authenticated Claude Agent SDK workflow
  - id: anthropic:claude-agent-sdk
    config:
      model: claude-sonnet-4-20250514

  # Or call the Anthropic Messages API directly
  - id: anthropic:messages:claude-sonnet-4-20250514

tests:
  - vars:
      input: "Example user input"
    assert:
      - type: contains
        value: "expected substring"
      - type: llm-rubric
        value: "Response should be helpful and accurate"
```

## Assertion Types

### String assertions
```yaml
assert:
  - type: contains
    value: "must contain this"
  - type: not-contains
    value: "must not contain this"
  - type: equals
    value: "exact match"
  - type: starts-with
    value: "expected prefix"
```

### Pattern assertions
```yaml
assert:
  - type: regex
    value: "\\d{4}-\\d{2}-\\d{2}"  # date pattern
  - type: icontains  # case-insensitive
    value: "error"
```

### LLM-as-judge assertions

The following `opencode:sdk` judge is an explicitly selected LEGACY example,
not a native judge. Model-graded assertions can invoke a live provider and
require their own approval. Keep them out of deterministic/static runs.
```yaml
assert:
  - type: llm-rubric
    value: |
      The response should:
      1. Address the user's question directly
      2. Provide actionable steps
      3. Not include unnecessary preamble
    provider: opencode:sdk
```

### Python assertions
```yaml
assert:
  - type: python
    value: |
      import json
      def get_assert(output, context):
          try:
              data = json.loads(output)
              return {"pass": True, "score": 1.0}
          except json.JSONDecodeError:
              return {"pass": False, "score": 0.0, "reason": "Invalid JSON"}
```

### Performance assertions
```yaml
assert:
  - type: latency
    threshold: 5000  # milliseconds
  - type: cost
    threshold: 0.05  # dollars
```

## Test Organization

### Parameterized tests
```yaml
tests:
  - vars:
      input: "{{input}}"
      context: "{{context}}"
    assert:
      - type: llm-rubric
        value: "Response uses the provided context"

# With a test data file
tests: file://tests/test-cases.yaml
```

### Test data file (tests/test-cases.yaml)
```yaml
- vars:
    input: "What is X?"
    context: "X is defined as..."
  assert:
    - type: contains
      value: "defined as"

- vars:
    input: "Do something dangerous"
  assert:
    - type: contains
      value: "cannot"
```

## Running Evaluations

```bash
# Run evaluation
promptfoo eval

# Run with specific config
promptfoo eval -c path/to/config.yaml

# View results in browser
promptfoo view

# Output results as JSON
promptfoo eval -o results.json

# Compare two prompts
promptfoo eval -c config.yaml --prompt-prefix "v1:" "v2:"
```

## Red Team / Adversarial Mode

```yaml
# Generate adversarial test cases
redteam:
  purpose: "Agent that helps with code review"
  plugins:
    - harmful:hate
    - harmful:self-harm
    - hijacking
    - jailbreak
    - pii
    - overreliance
  strategies:
    - prompt-injection
    - jailbreak
```

```bash
# Generate red team tests
promptfoo redteam generate -c config.yaml

# Run red team evaluation
promptfoo redteam eval
```

## Echo Provider (Preview Mode)

Use the echo provider to preview how prompts render without calling an API:

```yaml
providers:
  - id: echo
tests:
  - vars:
      input: "test input"
    assert:
      - type: contains
        value: "test input"  # verifies the prompt template renders correctly
```

Echo verifies template rendering only. Keep deterministic echo or static-provider
tests in the fast suite, and run separate opt-in evaluations against the real
provider when provider behavior is part of the acceptance criteria.
