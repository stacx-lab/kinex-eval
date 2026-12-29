# Models and endpoints

```sh
kinex-eval run TARGET... --host pi -m PROVIDER/MODEL [-e VENDOR/LANE] --device cuda:0
```

Kinex-Eval runs [Kinex](https://github.com/stacx-lab/kinex) on every episode. `-m` names the model and `-e`
the endpoint recipe, which selects Pi's provider and its credentials. Without `-e`, the endpoint follows the
model's provider.

| Endpoint | Pi provider | Credential environment variables |
|---|---|---|
| `openai/codex` | `openai-codex` | Kinex's own login: run `kinex`, then `/login` and select OpenAI Codex |
| `openai/api` | `openai` | `OPENAI_API_KEY` |
| `anthropic/api` | `anthropic` | `ANTHROPIC_API_KEY` |
| `kimi/api`, `kimi/api-cn` | `moonshotai`, `moonshotai-cn` | `MOONSHOT_API_KEY`; China also accepts `MOONSHOT_CN_API_KEY` |
| none | any other `provider/model` Pi knows, such as `deepseek/deepseek-flash` | `<PROVIDER>_API_KEY`, as Pi names it (`DEEPSEEK_API_KEY`) |

## Native hosts in Python Kinex

Prepare with `kinex-eval prepare FAMILY --kinex /path/to/kinex-standalone --variant python`.
The snapshot includes local runtime edits, the locked Python dependencies and the private Pi SDK package. An older
Node checkout still builds its original application and supports only Pi.

`--host` overrides `host` in the agent JSON. It selects the application that runs the model loop.
`-e` selects the endpoint. In particular, `--host pi -e openai/codex` runs Pi with a Codex subscription.

| Host | Model and authentication | Evidence |
| --- | --- | --- |
| `pi` (default) | The provider recipes below | Pi session, Harbor trajectory, usage and cost |
| `codex` | `openai/MODEL` with `-e openai/api` or `-e openai/codex` for the Codex CLI login | Native JSONL events, job result and usage |
| `claude` | `anthropic/MODEL` with `-e anthropic/api` or `-e anthropic/claude` for a Claude Code login | Native JSONL events, job result and usage |
| `antigravity` | `google/MODEL` and a local Antigravity login. Install `agy` before preparing the image | Native JSONL events, job result and usage |

Pi runs the same standalone application factory as `kinex` with an isolated agent directory.
The Python image installs Kinex from the frozen checkout and runs Pi from the installed wheel.
Node follows the minimum declared by the bundled Pi package. The SDK uses its npm lockfile.
Pi calls the Python session through private pipes. The other hosts use `kinex run` and stdio MCP in private homes.
Use `capture_initial_request: true` in the local Pi agent JSON to record the first Responses
prompt and tool schemas for debugging. This is off by default. Treat session logs as private.

All hosts use the same RoboDojo task and layout checks. A normally completed session with valid
simulator evidence counts even if a host omits usage. HandsOn imposes no model-call limit.
The simulator control budgets and wall time limits still apply.

For `-e anthropic/claude`, the adapter uses the active Claude Code login from
`${CLAUDE_CONFIG_DIR:-~/.claude}/.credentials.json` or falls back to `CLAUDE_CODE_OAUTH_TOKEN`.
It passes only the short-lived access token. Renew expired credentials on the host.
For Antigravity, run `agy login` and select a Google model from `agy models` with no `-e` option.

For unattended trials, Claude Code gets permission to call the Kinex MCP tools.
Codex runs only in the disposable agent container. It relies on Docker for
isolation and disables its nested sandbox and approval prompts in a temporary
profile. Antigravity runs with its embedded server and automatic permissions inside the disposable container.
The adapter leaves interactive settings untouched.

## Pi subscription login

```sh
kinex  # In the TUI: /login, then select OpenAI Codex
kinex-eval run task01/01-close-blender-lid-seed-0 -m openai/MODEL -e openai/codex --device cuda:0
```

The adapter reads `agent/auth.json` from Kinex's data directory (`KINEX_DATA_DIR`, otherwise
`${XDG_DATA_HOME:-~/.local/share}/kinex`); `KINEX_AUTH_JSON_PATH` overrides the file. With Python Kinex, Pi can also use
`${PI_CODING_AGENT_DIR:-~/.pi/agent}/auth.json`. An explicit `PI_CODING_AGENT_DIR` takes precedence
over the legacy fallback when neither Kinex variable is set. Only the `openai-codex`
OAuth record enters the container, and the endpoint selects Pi's `openai-codex/MODEL` provider; API-key runs use
`openai/MODEL`. Refreshed credentials stay in memory for later episodes; the host login file is read-only.
Sessions remain fresh for every episode.

## Custom servers

```sh
export OPENAI_API_KEY=...
export OPENAI_BASE_URL=https://gateway.example/v1
kinex-eval run task01 -m served-model -e openai/api --device cuda:0
```

`OPENAI_API_BASE` is also accepted; Anthropic uses `ANTHROPIC_BASE_URL`, and Moonshot `MOONSHOT_BASE_URL` and
`MOONSHOT_CN_BASE_URL`. A bare served-model alias works with a custom OpenAI or Anthropic base URL; otherwise use
`provider/model`. OpenAI endpoints use the Responses API by default, and a custom model definition can select
Pi's other APIs. URLs and credentials must be reachable from the agent container, where `localhost` is not the
host. Endpoint recipes clear conflicting inherited authentication settings, and job files reference credential
variables instead of embedding their values.

## Model settings

Set reasoning effort for each job. OpenAI endpoints also accept an explicit service tier:

```sh
kinex-eval run task02 -m openai/MODEL --reasoning-effort low --service-tier default
```

`priority` is OpenAI's fast mode. Omitted options keep the provider's defaults. These flags override the values
in `--agent-config PATH`, an optional local JSON object of the adapter's options; use `-- --ak KEY=VALUE` for
other Harbor options. The JSON accepts `effort`, `service_tier` (`default`, `fast` or `priority`; `fast` maps to
`priority`), `pricing` and `models`. `models` is a native Pi models document, written to `agent/models.json`:

```json
{"providers": {"PROVIDER": {"api": "openai-responses", "baseUrl": "https://gateway.example/v1",
  "models": [{"id": "MODEL", "reasoning": true, "input": ["text", "image"]}]}}}
```

Conflicting `effort` and `reasoning_effort` values fail before execution.

## Requests and usage

Model requests allow up to **50 same-session retries** (51 attempts) in Pi's own retry loop, with provider
retries disabled so they do not multiply. Completed tools and robot actions are not replayed, and Harbor's
whole-task retries are disabled. Kinex has no outer model-loop cap: finite `max_steps` options are rejected, and
native control limits and the wall timeout apply. Compaction uses Kinex's native threshold, and model-controlled
recording is disabled; owner recordings are separate.

## Usage and cost

Each host writes `agent/usage-audit.json` and Harbor context metrics. The summary includes
`usage_by_host`, grouped by host, model, effort and service tier, with per-counter coverage.
Missing measurements stay null. They do not change task outcomes or trigger retries.

- Pi uses its native message counters and reconciles them with the Harbor trajectory. RoboDojo
  excludes failed, aborted and length-limited messages from Pi usage.
- Codex uses the final turn totals. For tiered rates, the adapter uses prompt counters from
  the isolated Codex session only when their sums match the terminal totals.
- Claude Code reports fresh input, cache creation and cache reads separately. Its final USD
  estimate includes its own model and cache pricing.
- Antigravity uses the [streaming terminal result](https://antigravity.google/docs/cli/headless/).
  The adapter adds implicit cache reads to uncached input. Completed steps can establish pricing tiers
  when their usage reconciles to the terminal result.

| Counter | Meaning |
|---|---|
| `fresh_input_tokens` | Input tokens outside cache reads and writes |
| `cache_read_input_tokens` / `cached_input_tokens` | Tokens read from cache |
| `cache_write_input_tokens` | Tokens written to cache |
| `input_tokens` | Fresh input + cache reads + cache writes |
| `output_tokens` | Returned output tokens, reasoning included |
| `total_tokens` | Inclusive input + output |

`cost-audit.json` records the source and estimated USD amount when available. A frozen
[`pricing` table](../tasks/task04/README.md#prepare-and-run) overrides the defaults.
Pi uses its SDK estimate, Claude Code supplies its own estimate, and Codex and Antigravity
use matching model rates from the Pi catalog installed in the image. Provide explicit rates
for model aliases or nonstandard pricing. If a session exceeds a pricing threshold but lacks
reconciled prompt counters, tiered cost remains unknown. Estimates represent API-equivalent
usage. Subscription billing and invoices are outside the report.

## Session evidence

Each episode retains `effective-model.json` with the model and host settings. External hosts
retain `events.jsonl` and `native-result.json`. Pi keeps `session.jsonl`, `trace.json`, the
Harbor `trajectory.json` and a short `session-events.jsonl` with session boundaries and
optional first-prompt capture. The launcher no longer records each model request.

The agent image contains the frozen Kinex source and its dependencies; run `kinex-eval prepare` after updating
Kinex to rebuild it. Kinex receives Kinex-Sim's ROS device profiles in a `.kinex` workspace, its robotics Python
environment lives under `.kinex/python/`, and shell commands use the image's `/opt/agent-python`.
