# Agents and endpoints

```sh
rlebench run TARGET... -a AGENT -m PROVIDER/MODEL -e VENDOR/LANE --device cuda:0
```

Agent aliases and endpoint names match `../RLE-Bench`. Endpoint selection is
independent of the agent: `cc -e kimi/kimi-code` runs Claude Code against Kimi.
`-e` configures the model server, not the RoboEnv simulation service.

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
Other Harbor agents (such as `opencode`, `gemini-cli`, or `aider`) and
`module:Class` adapters retain their own credential conventions; omit `-e`.
Launching any model-backed agent also requires the request-policy integration
below. `oracle` needs no model, but the task must provide a solution script.
The curated RoboCasa tasks do not ship oracle solutions.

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

## Agent options

The benchmark request policy is up to **50 retries** of a
retryable model request in the same session (51 attempts), with native backoff
and the existing task timeout. Completed tools and robot actions are not replayed.
Whole-task Harbor retries remain disabled. Failed requests without returned usage
are excluded from token totals; returned usage is counted even on a failed
response. A recovered error does not invalidate usage or block other tasks.
Successful responses missing usage, inconsistent totals, and failed execution
remain distinct errors. Original logs are retained.

`agent_adapters/request_policy.py` applies this contract at the common launch
entry point. Kinex uses Pi's session retry loop with provider retries disabled.
Stock Codex uses its native Responses/SSE recovery loop with
`stream_max_retries=50` and `request_max_retries=0`, avoiding multiplied retries
and a separate WebSocket fallback budget. Its native OpenAI provider is configured
under `rlebench-openai` because Codex reserves built-in provider IDs. Authentication,
the selected model, effort, and service tier are preserved.

Claude Code uses Harbor's native adapter through `ClaudeCodeAgent`, with
`CLAUDE_CODE_MAX_RETRIES=50` and `CLAUDE_CODE_RETRY_WATCHDOG=1`. Without the
watchdog, Claude Code clamps this setting to 15. Its native 429/529 capacity
recovery is a separate time-based policy, **not a 50-retry cap**. The adapter
requires Claude Code >=2.1.295 and sets
`CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS=28800000`; `capacity_retry_wait_ms` in
agent JSON overrides that wait limit. The task's existing wall timeout also
applies. Native recovery/exhaustion probes must preserve completed tool actions.
The selected model and explicit effort apply to subagents as well; model aliases
are pinned and automatic model fallback is disabled.

Claude usage is deduplicated by message ID across native main and subagent
sessions, then reconciled per model against the last cumulative `modelUsage`.
The per-turn `result.usage` omits subagent usage and is not a campaign total.
Normalized input tokens include fresh input, cache reads and cache writes;
cache counts are subsets and are not added again. Claude's synthesized zero
thinking counts cannot prove a provider-reported zero, so missing reasoning
coverage stays unknown. Returned usage survives execution errors, while missing
sessions or mismatched totals fail the complete-usage gate. Native list-price
cost is exported as an estimate; actual account charges remain unknown.

Other agents must implement `configure_request_policy(options, policy)` on a
`module:Class` adapter, returning native Harbor kwargs. `policy` supplies
`max_request_retries` and `usage_accounting`; the adapter must implement them in
its native request loop and expose reported usage. Validate recovery, exhaustion,
and preservation of completed tools before enabling it. Unintegrated Harbor/ACP
agents fail before launch instead of silently using their default retry limits.
This includes Gemini, OpenCode and Grok until their native policies
are verified; an environment variable alone is not proof (some CLIs clamp the
limit or enable unbounded capacity retries). `oracle` is exempt.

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

The adapter invokes Kinex's `createApplication` and Pi's `runPrintMode` in auto
mode, retaining Kinex application policies and Pi's model loop. It retains the Pi session
as `session.jsonl`. It projects messages, tools and usage into `trace.json` for
RLE reporting. Pi cache-read/write tokens are included once in total input;
reasoning-token counts are unknown when Pi does not report them separately.
Kinex validates the requested reasoning effort for the selected model.
`reasoning_effort` is also accepted, matching Harbor's Codex option. Conflicting
values fail before execution. Omission preserves the provider's native default.

Kinex has no outer model-loop cap; finite `max_steps` agent options are
rejected. The task's native control budget and Harbor safety timeout still apply.
Pi follows the common request policy above.
Automatic compaction keeps Kinex's native threshold. Model-controlled recording
remains disabled by default; optional owner recording is selected by the benchmark
configuration and applies equally to all agents.
The adapter records these settings in `effective-model.json` alongside the model,
effort, and requested service tier. For OpenAI, optional `service_tier` accepts
`default`, `fast`, or `priority`; omission leaves native provider selection intact.
RLE sets service tier through Pi's public payload hook (`fast` selects `priority`)
and writes `provider-requests.jsonl` with payload hashes and normalized terminal
usage. With SSE, raw provider terminal usage is authoritative. New runs use
`reported-responses` accounting: failed requests without returned usage are excluded
from token totals and do not invalidate a recovered episode or block dispatch.
Returned usage is still counted, including usage returned with a failed response.
Successful responses missing usage still fail strict validation. Raw request logs
are retained; audits without the new accounting marker retain their original scope.
It does not depend on branch-specific Kinex CLI flags or provider-audit patches.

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
