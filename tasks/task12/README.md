# Task 12: ChemLab instruments

Four instrument tasks use RoboEnv's Isaac Lab environment and the released
ChemLab instrument runtimes: hood light/fan/sash, water activity temperature,
hotplate stirring, and balance power/stability. There is no robot. Agents inspect
live public device profiles and call instrument commands through the normal
RoboEnv/Kinex interface. No scripted solution is placed in the agent workspace.

The catalog preserves RoboEnv's original instructions, initialization and native
goals. Each task runs one fresh seed-0 episode in realtime with no native frame
limit, stop on native success, an eight-hour safety timeout and recording enabled.
The clock advances while the agent reasons. The owner checks reset state, task,
asset and implementation identities before exposing the environment; only its
sealed terminal evidence determines the result. Recordings are separate evidence.

This family requires the ChemLab implementation in RoboEnv PR #114 (evaluation
source: `123af1cd61eb22e3a6107275b65525382bde8009`) and the complete
`MBZUAI/ChemLab-Assets` release at
`a6c006f921c9bee62f5585dd7f769163a7f51573`. The simulator image contains all
203 released instruments, their geometry/contracts/runtimes and pinned runtime
dependencies. The four selected tasks do not measure all 203 instruments or the
deferred unpublished Matterix scene dependencies.

```sh
# Accept the NVIDIA license only if authorized for your installation.
export OMNI_KIT_ACCEPT_EULA=YES
# Use your existing asset cache, or let RoboEnv acquire the pinned Git/LFS depot.
export ROBOENV_ASSET_CACHE=/path/to/asset-cache
rlebench prepare-sim task12 --roboenv /path/to/ChemLab-enabled-RoboEnv
rlebench prepare task12 --roboenv /path/to/ChemLab-enabled-RoboEnv --kinex ../kinex
rlebench run task12 -a kinex -m openai-codex/gpt-6-astra \
  --reasoning-effort high --service-tier default --agent-config .local/kinex-sse.json \
  --device cuda:0
```

Use `{"transport":"sse","strict_usage":true}` in the local agent configuration.
The subscription endpoint uses Kinex's native OpenAI Codex login. Task retries
are disabled by the shared runner. Preserve native failure, model interruption,
usage coverage and media completeness as independent results.
