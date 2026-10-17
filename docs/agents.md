# Agents and endpoints

```sh
rlebench run TARGET... -a AGENT -m PROVIDER/MODEL -e VENDOR/LANE --device cuda:0
```

Endpoint selection is independent of the agent: `cc -e kimi/kimi-code` runs
Claude Code against Kimi. `-e` configures the model server. The table lists
endpoints supported for model-backed evaluation.

| Agent | Endpoint | Credential environment variables |
|---|---|---|
| `claude-code` / `cc` | `anthropic/api` (default) | `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` |
| `claude-code` / `cc` | `anthropic/claude-code` | `CLAUDE_CODE_OAUTH_TOKEN` |
| `claude-code` / `cc` | `zai/api`, `zai/api-cn` | `ZAI_API_KEY` or `GLM_API_KEY` |
| `claude-code` / `cc` | `kimi/kimi-code` | `KIMI_API_KEY` |
| `claude-code` / `cc` | `kimi/api`, `kimi/api-cn` | `MOONSHOT_API_KEY` |
| `claude-code` / `cc` | `deepseek/api` | `DEEPSEEK_API_KEY` |
| `claude-code` / `cc` | `google/vertex` | `ANTHROPIC_VERTEX_PROJECT_ID`, Application Default Credentials |
| `codex` / `codex-cli` | `openai/api` (default) | `OPENAI_API_KEY` |
| `codex` / `codex-cli` | `openai/codex` | `CODEX_FORCE_AUTH_JSON=1`; run `codex login` first |
| `kinex` | `openai/api`, `anthropic/api` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, respectively |
| `kinex` | `openai/codex` | Run `kinex`, then `/login` and select OpenAI Codex |
| `kinex` | `kimi/api`, `kimi/api-cn` | `MOONSHOT_API_KEY`; China also accepts `MOONSHOT_CN_API_KEY` |
| `kinex` | `google/vertex` | `ANTHROPIC_VERTEX_PROJECT_ID`, Application Default Credentials |

Kinex infers its endpoint from the model provider when `-e` is omitted.
Custom `module:Class` adapters retain their own credentials; omit `-e`. `oracle`
requires no model but needs a task solution script; curated RoboCasa tasks do
not provide one.

Kinex uses its native subscription login (not Codex CLI's `auth.json`):

```sh
kinex  # In the TUI: /login, then select OpenAI Codex
rlebench run task01/01-load-condiments-in-fridge -a kinex -m openai/MODEL -e openai/codex --device cuda:0
```

It reads `agent/auth.json` from Kinex's data directory (`KINEX_DATA_DIR`, otherwise
`${XDG_DATA_HOME:-~/.local/share}/kinex`); `KINEX_AUTH_JSON_PATH` overrides the file.
Only the `openai-codex` OAuth record enters the container. The endpoint recipe
selects Pi's `openai-codex/MODEL` provider; API-key runs use `openai/MODEL`. Refreshed credentials are
kept in memory for subsequent episodes; the host login file is read-only.
Sessions remain fresh for every episode.

## Claude on Vertex AI

```sh
export ANTHROPIC_VERTEX_PROJECT_ID=PROJECT CLOUD_ML_REGION=global  # region defaults to global
rlebench run task01 -a cc -m 'anthropic/MODEL[1m]' -e google/vertex --device cuda:0
rlebench run task01 -a kinex -m anthropic/MODEL -e google/vertex --device cuda:0
```

Both read Application Default Credentials (`GOOGLE_APPLICATION_CREDENTIALS`, otherwise
gcloud's `application_default_credentials.json`). The adapter copies that file into the
agent container as a 0600 file owned by the agent user; the host path is not forwarded and
Kinex removes the copy after each episode. The agent under test can read it, so prefer a
credential limited to Vertex AI. `[1m]` selects Claude Code's 1M-token context window;
Kinex uses the window in Pi's model catalog. Claude Code uses Vertex natively. Kinex keeps
Pi's Anthropic Messages client and its launcher sends those requests to the model's
`streamRawPredict` endpoint with a token from the same credentials.

Claude Code on Vertex AI uses the same `ClaudeCodeAgent` request policy, model pinning and
usage audit as the other Claude Code endpoints; only authentication differs. Kinex keeps
Pi's 50 retries.

## Custom servers

```sh
export OPENAI_API_KEY=...
export OPENAI_BASE_URL=https://gateway.example/v1
rlebench run task01 -a codex -m served-model -e openai/api --device cuda:0
```

Codex and Kinex also accept `OPENAI_API_BASE`. Claude Code and Kinex use
`ANTHROPIC_BASE_URL`. Kinex's Moonshot providers accept `MOONSHOT_BASE_URL` and
`MOONSHOT_CN_BASE_URL`.
OpenAI endpoints use the Responses API by default; Kinex custom model definitions
can select Pi's other supported APIs. Moonshot uses Pi's `moonshotai` and
`moonshotai-cn` provider IDs.

Bare served-model aliases work with a custom OpenAI/Anthropic base URL.
For other cases, use `provider/model`.
URLs and credentials must be reachable from the agent container; `localhost`
inside that container is not the host machine.

Endpoint recipes clear conflicting inherited authentication settings. Job files
reference credential environment variables instead of embedding their values.

## Request policy and usage

Model requests allow up to **50 same-session request retries** (51 attempts),
with native backoff and the task wall timeout. Completed tools and robot actions
are not replayed; whole-task Harbor retries are disabled.

| Adapter | Native recovery configuration |
|---|---|
| Kinex | Pi session retry loop; provider retries disabled |
| Codex | Responses/SSE `stream_max_retries=50`, `request_max_retries=0`; provider ID `rlebench-openai` |
| Claude Code | Harbor adapter with `CLAUDE_CODE_MAX_RETRIES=50` and retry watchdog; requires >=2.1.295 |

Claude Code's 429/529 capacity recovery is a separate time-based policy, not a
50-retry cap. Its watchdog wait defaults to 28,800,000 ms; `capacity_retry_wait_ms`
in agent JSON overrides it. The task deadline still applies. Explicit model and
effort settings also apply to subagents; automatic model fallback is disabled.

Model-backed evaluation supports Kinex, Codex and Claude Code with the recovery
settings above. Gemini, OpenCode and Grok are unavailable for model-backed runs
because their adapters do not support the required request recovery policy.
The `oracle` agent requires no model requests.

Usage follows `reported-responses`: count returned usage, including failed
responses; exclude failed requests with no returned usage. Recovered errors do
not invalidate usage. Successful responses missing usage and inconsistent totals
fail strict validation. Raw sessions and request logs retain their accounting
scope. Execution errors remain separate from native verdicts.

Usage is saved in `agent/usage-audit.json` and Harbor's
`AgentContext.metadata.token_usage`; reports read that sealed record. Native
sessions, request logs and `trajectory.json` retain the underlying evidence.
Conflicting totals or missing usage remain visible as validation failures.

| Counter | Meaning |
|---|---|
| `fresh_input_tokens` | Input tokens outside cache reads and writes |
| `cache_read_input_tokens` / `cached_input_tokens` | Tokens read from cache |
| `cache_write_input_tokens` | Tokens written to cache |
| `input_tokens` | Fresh input + cache reads + cache writes |
| `output_tokens` | Returned output tokens |
| `total_tokens` | Inclusive input + output |

Missing counters remain null. `known_fresh_input_tokens` is a partial subtotal
when coverage is incomplete; strict validation requires the full input breakdown.
The retained `uncached_input_tokens` field means fresh input plus cache writes.
Unreported reasoning counts remain unknown.

Claude Code usage includes main and subagent sessions, deduplicated by message ID
and reconciled against cumulative per-model totals. Kinex retains Pi session
counters and provider request records; session entries alone do not establish a
provider response count. Codex reconciles per-response counters with turn totals.
`cache_write_basis` identifies the source of cache-write counts.

Costs must price fresh input, cache reads, cache writes and output separately for
the applicable model and channel. Session counters, subscription usage and
list-price estimates do not establish account charges.

## Model settings

Set reasoning effort directly for each job. Codex and Kinex OpenAI endpoints
also accept an explicit service tier:

```sh
rlebench run task02 -a kinex -m openai/MODEL --reasoning-effort low --service-tier default
rlebench run task02 -a codex -m openai/MODEL --reasoning-effort low --service-tier default
```

`--service-tier default` disables Codex fast mode; `priority` enables it.
Omitted options keep the agent's defaults. These flags override corresponding
values in `--agent-config PATH`, an optional local JSON object of Harbor kwargs.
Use `-- --ak KEY=VALUE` for other Harbor options.

Claude Code compatible endpoints do not select a reasoning effort or override
the context window implicitly. Set effort with `--reasoning-effort` when supported
by the chosen model. A provider-specific context override can be supplied explicitly
in local agent JSON, for example
`{"extra_env": {"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "64000"}}`.
That value is an operator declaration; RLE does not infer the endpoint's capacity.

Kinex accepts `effort` and `models` in that JSON file. `models` is a native Pi
models document: `{"providers": {"PROVIDER": {"api": "openai-responses",
"baseUrl": "https://gateway.example/v1", "models": [{"id": "MODEL",
"reasoning": true, "input": ["text", "image"]}]}}}`. It is written to
`agent/models.json`.
RoboEnv tasks give Kinex a `.kinex` device workspace. Other agents and RoboBridge
tasks use the public SDK/CLI and Markdown references.

## Kinex runtime

Kinex runs in auto mode. Each episode retains its native `session.jsonl`,
exports messages, tools and usage to `trace.json`, produces a compact
`trajectory.json` containing usage-bearing session entries for Harbor,
and records model, effort, tier and runtime policy in `effective-model.json`.
Pi cache-read/write tokens enter input totals once; unreported reasoning counts
remain unknown. Conflicting `effort` and `reasoning_effort` values fail before
execution; omission preserves the provider default.

Kinex has no outer model-loop cap: finite `max_steps` options are rejected.
Native control limits and Harbor's wall timeout apply. Compaction uses Kinex's
native threshold. Model-controlled recording is disabled; optional owner
recording applies equally to every agent.

For OpenAI, agent JSON accepts `service_tier` values `default`, `fast` or `priority`
(`fast` maps to `priority`). Pi's payload hook applies the tier and records
`provider-requests.jsonl` with payload hashes and terminal usage. Raw SSE terminal
usage is retained for reconciliation with the sealed usage record.

The agent image includes the selected Kinex source and its dependencies.
Run `rlebench prepare` after updating the companion source to rebuild the image.
Kinex's robotics Python environment lives under `.kinex/python/`; shell commands
use the image's `/opt/agent-python` environment.
