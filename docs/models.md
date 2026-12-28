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
| `pi` (default) | The provider recipes below | Native session, Pi request audit, Harbor trajectory and cost audit |
| `codex` | `openai/MODEL` with `-e openai/api` or `-e openai/codex` for the Codex CLI login | Native JSONL events and a job result |
| `claude` | `anthropic/MODEL -e anthropic/api` | Native JSONL events and a job result |
| `antigravity` | `google/MODEL` and a local Antigravity login. Install `agy` before preparing the image | Native JSONL events and a job result |

Pi runs the same standalone application factory as `kinex` with an isolated agent directory.
The Python image installs Kinex from the frozen checkout and runs Pi from the installed wheel.
Node follows the minimum declared by the bundled Pi package. The SDK uses its npm lockfile.
Pi calls the Python session through private pipes. The other hosts use `kinex run` and stdio MCP in private homes.
The Pi audit launcher observes provider requests. Set `capture_initial_request` to true in the local agent JSON
to record the first Responses request's developer and user text and tool schemas.
Treat logs as private. The default leaves this capture off.

Only Pi has the per-request accounting required by RoboDojo. Other hosts can run
diagnostic trials and retain native evidence. They cannot produce accepted RoboDojo
scores. Only Pi supports a HandsOn model-call cap. The following sections describe Pi.

For unattended trials, Claude Code gets permission to call the Kinex MCP tools.
Codex runs only in the disposable agent container. It relies on Docker for
isolation and disables its nested sandbox and approval prompts in a temporary
profile. The adapter leaves your interactive settings untouched.

## Subscription login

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

Usage is Pi's own: the counters of the session's messages (`usage_source: pi-normalized`). Under the default
`reported-responses` accounting, failed requests count when they returned usage; RoboDojo's
`successful-responses` accounting excludes messages that ended in an error, an abort or a length stop. Session
entries do not identify provider responses, so `response_count` stays null and `usage_message_count` counts
messages. Usage is sealed in `agent/usage-audit.json` and Harbor's `AgentContext.metadata.token_usage`, and
reports read that record. Conflicting totals and missing usage remain visible as validation failures.

| Counter | Meaning |
|---|---|
| `fresh_input_tokens` | Input tokens outside cache reads and writes |
| `cache_read_input_tokens` / `cached_input_tokens` | Tokens read from cache |
| `cache_write_input_tokens` | Tokens written to cache |
| `input_tokens` | Fresh input + cache reads + cache writes |
| `output_tokens` | Returned output tokens, reasoning included |
| `total_tokens` | Inclusive input + output |

Missing counters remain null. `known_fresh_input_tokens` is a partial subtotal when coverage is incomplete;
strict validation requires the full input breakdown. `uncached_input_tokens` is fresh input plus cache writes.
Unreported reasoning counts remain unknown. With a `pricing` table, `agent/cost-audit.json` prices fresh input,
cache reads, cache writes and output separately per request; these are API-equivalent estimates, not account
charges.

## Session evidence

Each episode keeps Kinex's native `session.jsonl`, `trace.json` (messages, tools and usage), a compact
`trajectory.json` of usage-bearing entries for Harbor, and `effective-model.json` with the model, effort, tier,
Kinex revision and request policy. `provider-requests.jsonl` is the launcher's log of each request's payload
hash, effort and tier, how Pi reported it ended, and whether the session finished. The trace includes the
initial system prompt sections and later section updates or removals.

The agent image contains the frozen Kinex source and its dependencies; run `kinex-eval prepare` after updating
Kinex to rebuild it. Kinex receives Kinex-Sim's ROS device profiles in a `.kinex` workspace, its robotics Python
environment lives under `.kinex/python/`, and shell commands use the image's `/opt/agent-python`.
