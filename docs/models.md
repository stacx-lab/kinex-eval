# Models and endpoints

```sh
kinex-eval run TARGET... -m PROVIDER/MODEL [-e VENDOR/LANE] --device cuda:0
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

## Standalone Pi

Kinex-Eval supports only Pi. `-e openai/codex` selects Pi's subscription provider.
To prepare a Python Kinex checkout, run
`kinex-eval prepare FAMILY --kinex /path/to/kinex --variant python`.
The image installs the frozen Python source, the wheel's Pi application and its locked
npm dependencies. The Node version comes from the bundled Pi package.
An older Node checkout still builds its original Pi application.

Each episode runs the same application factory as `kinex` with an isolated agent directory.
Pi communicates with the Python session over private pipes. Set `"capture_initial_request": true`
in the local agent JSON to save the first Responses prompt and tool schemas for debugging.
This is off by default. Treat session logs as private.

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

Kinex-Eval reconciles Pi's session counters with the Harbor trajectory and writes
`agent/usage-audit.json` and Harbor context metrics. RoboDojo excludes failed, aborted
and length-limited messages from Pi usage. The summary groups completed, valid episodes
by model, reasoning effort and service tier in `usage_by_model`. Each metric records its
coverage. Missing measurements stay null and do not change task outcomes or trigger retries.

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
Without a pricing table, the evaluator uses Pi's SDK estimate when available.
Provide explicit rates for model aliases or nonstandard pricing. Estimates describe
API-equivalent usage. They exclude subscription fees.

## Session evidence

Each episode retains `effective-model.json` with the model settings, Pi's `session.jsonl`,
`trace.json`, the Harbor `trajectory.json` and a short `session-events.jsonl` with session
boundaries and optional first-prompt capture. The launcher skips per-request logging.

The agent image contains the frozen Kinex source and its dependencies; run `kinex-eval prepare` after updating
Kinex to rebuild it. Kinex receives Kinex-Sim's ROS device profiles in a `.kinex` workspace, its robotics Python
environment lives under `.kinex/python/`, and shell commands use the image's `/opt/agent-python`.
