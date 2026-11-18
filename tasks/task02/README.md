# Task 02: RoboTwin Hard with RLE instructions

The 50 RoboTwin tasks with `demo_randomized`, using rosbridge's pinned standard
RoboTwin source and the ALOHA AgileX robot. Each catalog ID ends in `-hard`.
Task01 remains the Easy (`demo_clean`) family; task03 remains RoboTwin 2.0-Plus.

Goals follow task01's reviewed RLE templates, with clarifications for release,
orientation and scene-specific target identity. The eight tasks with variable
targets bind public object descriptions or side assignments from initialization.
These are task requirements, not verifier code, target coordinates, tolerances,
or success feedback. Standard and Plus task success predicates were compared at
the pinned revisions; native grading is unchanged. Predicates that incompletely
check shaking, stamping or containment retain those limitations.

This is a distinct `hard-rle-instructions-v1` protocol. It retains Hard scene
randomization but replaces native `unseen` language with explicit RLE goals, so
results are not upstream Hard language-generalization scores. The same goals
are used by task03's RLE configuration, including `demo_language_plus`.

The manifest preserves the previously recorded Hard initialization seeds:
default seed 0 and 22 explicit overrides. These are the first initializable
seeds from the frozen Hard preparation, without expert-success filtering.
No new seed search is performed and runtime substitution is disabled. Each task
has one episode, 400–1,700 control steps at 25 Hz and an eight-hour wall limit.
The native expert prepass is initialization, outside the agent's control budget.
Standalone VLA's expert admission and variable-duration `take_action` remain a
different execution protocol.

```sh
rlebench list task02
rlebench prepare-sim task02 --provider rosbridge
rlebench prepare task02 --provider rosbridge --variant rle
rlebench run generated/task02-rle -a kinex -m openai/MODEL \
  --reasoning-effort high --device cuda:0 --dry-run
```

Prepare the native assets first as described in [rosbridge setup](../../docs/rosbridge.md).
Hard requires the additional pinned 10.97 GB background texture archive used by Plus;
an Easy-only asset cache is insufficient. `rosbridge prepare robotwin` prepares both scopes.
The simulator image is shared with task01's rosbridge provider, and must include
the updated Hard catalog and public context bindings. Older images containing
only the 50 Easy IDs are rejected. Preparation variants keep generated tasks
and agent images separate. Remove `--dry-run` to launch after checking the
prepared images and credentials.

The coordinator binds the instruction before the first model call. Native
episode evidence must identify `demo_randomized`; a clean initialization cannot
be scored as Hard. Instructions and native outcomes are retained separately.
