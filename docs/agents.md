# Agents and endpoints

```sh
rlebench run TARGET... -a AGENT -m PROVIDER/MODEL -e VENDOR/LANE --device cuda:0
```

Endpoint selection is independent of the agent: `cc -e kimi/kimi-code` runs
Claude Code against Kimi. `-e` configures the model server. The table lists
endpoint recipes; model-backed runs require the request-policy support below.

| Agent | Endpoint | Credential environment variables |
|---|---|---|
| `claude-code` / `cc` | `anthropic/api` (default) | `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` |
| `claude-code` / `cc` | `anthropic/claude-code` | `CLAUDE_CODE_OAUTH_TOKEN` |
| `claude-code` / `cc` | `zai/api`, `zai/api-cn` | `ZAI_API_KEY` or `GLM_API_KEY` |
| `claude-code` / `cc` | `kimi/kimi-code` | `KIMI_API_KEY` |
| `claude-code` / `cc` | `kimi/api`, `kimi/api-cn` | `MOONSHOT_API_KEY` |
| `claude-code` / `cc` | `deepseek/api` | `DEEPSEEK_API_KEY` |
| `codex` / `codex-cli` | `openai/api` (default) | `OPENAI_API_KEY` |
| `codex` / `codex-cli` | `openai/codex` | `CODEX_FORCE_AUTH_JSON=1`; run `codex login` first |
| `antigravity-cli` / `agy` | `gemini/api` (default) | `GEMINI_API_KEY` |
| `grok-build` / `grok` | `xai/api` (default) | `XAI_API_KEY` |
| `grok-build` / `grok` | `xai/grok-build` | `GROK_FORCE_AUTH_JSON=1` or `GROK_AUTH_JSON_PATH` |
| `kinex` | `openai/api`, `anthropic/api` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, respectively |
| `kinex` | `openai/codex` | Run `kinex`, then `/login` and select OpenAI Codex |
| `kinex` | `kimi/api`, `kimi/api-cn` | `MOONSHOT_API_KEY`; China also accepts `MOONSHOT_CN_API_KEY` |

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

## Custom servers

```sh
export OPENAI_API_KEY=...
export OPENAI_BASE_URL=https://gateway.example/v1
rlebench run task01 -a codex -m served-model -e openai/api --device cuda:0
```

Codex and Kinex also accept `OPENAI_API_BASE`. Claude Code and Kinex use
`ANTHROPIC_BASE_URL`; Antigravity uses `GOOGLE_GEMINI_BASE_URL`. Kinex's Moonshot
providers accept `MOONSHOT_BASE_URL` and `MOONSHOT_CN_BASE_URL`.
OpenAI endpoints use the Responses API by default; Kinex custom model definitions
can select Pi's other supported APIs. Moonshot uses Pi's `moonshotai` and
`moonshotai-cn` provider IDs.

Bare served-model aliases work with a custom OpenAI/Anthropic base URL;
Antigravity also accepts bare model names. For other cases, use `provider/model`.
URLs and credentials must be reachable from the agent container; `localhost`
inside that container is not the host machine.

Endpoint recipes clear conflicting inherited authentication settings. Job files
reference credential environment variables instead of embedding their values.

## Request policy and usage

`agent_adapters/request_policy.py` allows up to **50 same-session request
retries** (51 attempts), with native backoff and the task wall timeout. Completed
tools and robot actions are not replayed; whole-task Harbor retries are disabled.

| Adapter | Native recovery configuration |
|---|---|
| Kinex | Pi session retry loop; provider retries disabled |
| Codex | Responses/SSE `stream_max_retries=50`, `request_max_retries=0`; provider ID `rlebench-openai` |
| Claude Code | Harbor adapter with `CLAUDE_CODE_MAX_RETRIES=50` and retry watchdog; requires >=2.1.295 |

Claude Code's 429/529 capacity recovery is a separate time-based policy, not a
50-retry cap. Its watchdog wait defaults to 28,800,000 ms; `capacity_retry_wait_ms`
in agent JSON overrides it. The task deadline still applies. Explicit model and
effort settings also apply to subagents; automatic model fallback is disabled.

Other agents must expose `configure_request_policy(options, policy)` on a
`module:Class` adapter and return native Harbor kwargs. Recovery, exhaustion and
preservation of completed tools must be verified. Gemini, OpenCode and Grok
currently fail this gate before launch; `oracle` is exempt.

Usage follows `reported-responses`: count returned usage, including failed
responses; exclude failed requests with no returned usage. Recovered errors do
not invalidate usage. Successful responses missing usage and inconsistent totals
fail strict validation. Raw sessions and request logs are retained; older audits
keep their recorded accounting scope. Execution errors remain separate from
native verdicts.

Claude usage is deduplicated by message ID across main/subagent sessions and
reconciled per model against final cumulative `modelUsage`. Input includes fresh,
cache-read and cache-write tokens once. Per-turn `result.usage` is not a campaign
total. Unreported reasoning counts remain unknown; native list-price cost is an
estimate, not an account charge.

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
Use `-- --ak KEY=VALUE` for other Harbor options. Do not commit per-run configs.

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
`agent/models.json`; no legacy Kinex model-map conversion is performed.
Only the Kinex adapter invokes the `.kinex` workspace hook. Other agents use
the default Markdown workspace.

## Kinex runtime

The adapter uses Kinex's `createApplication` and Pi's `runPrintMode` in auto mode.
It retains native `session.jsonl`, projects messages/tools/usage into `trace.json`,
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
usage is authoritative. This uses the shared request/usage policy above.

The shared agent image builds the selected local Kinex source using npm and the
exact Node version in `.nvmrc`. Its input identity includes the npm lockfile,
its declared workspace packages, assets and build scripts, including local changes.
Kinex's robotics Python environment lives under `.kinex/python/`; ordinary
shell commands keep the image's `/opt/agent-python` environment. The managed
interpreter is selected from that same Python installation. Rebuild with
`rlebench prepare` after changing these inputs; existing images do not update
when the companion checkout changes.

## Isolated source variants

Use `prepare FAMILY --variant LABEL --kinex SOURCE --kinex-ref REF` for a clean
Git revision, or omit `--kinex-ref` to freeze the current workspace, including
local edits. Neither operation switches branches or changes the companion.
Each variant owns `.local/prepared/FAMILY-LABEL`, `generated/FAMILY-LABEL` and
separate image tags/cleanup records. Source receipts include the commit, selection
mode and hashes of actual build files; images use immutable Docker identities.
Without `--variant`, the existing populated `third_party/kinex` staging is reused.

Pass the variant's prepared directory to `run`, still using `-a kinex`. Labels
identify experimental variants; they are not new Harbor agent implementations.
Use distinct job names/directories and preserve the prepared receipt and generated
task inputs with each campaign. Do not regenerate a taskset while jobs use it.
`clean FAMILY --variant LABEL` affects only that variant's managed outputs.
Models/effort belong to run options; task selection, episode seeds, initial states
and native budgets belong to `prepare --config PATH` / `--ids`.
