# Unified RoboTwin entry

Use `robotwin` with the existing `list`, `prepare-sim`, `prepare`, `generate`,
`run`, `clean` and `clean-sim` commands. The entry resolves versioned manifests
and catalogs through the shared task harness; it does not copy task definitions.
The default is **Easy, RLE instructions**. The task01, task02 and task03 family
commands and defaults remain available.

| Option | Values | Effect |
| --- | --- | --- |
| `--suite` | `easy`, `hard`, `plus` | Standard clean, standard randomized, or separately pinned Plus |
| `--instructions` | `rle`, `native` | Reviewed RLE goals or scene-generated native language; default `rle` |
| `--plus-config` | `all` or one or more names below | Select Plus task/configuration pairs; default `all` |
| `--provider` | `rosbridge` | Accepted for existing commands; rosbridge is the only provider |
| `--variant` | An experiment name | Append an isolated namespace for preparation, generation, run and cleanup |
| `--config` | A complete benchmark manifest | Custom protocol, including budgets, seeds or extensions; omit `--instructions` |
| `--ids` | Full task IDs | Further restrict the selected preset; IDs outside its configuration filter are rejected |

Plus configuration names are `demo_clean`, `demo_background_plus`, `demo_camera`,
`demo_language_plus`, `demo_light`, `demo_objects_plus`, `demo_robot_state` and
`demo_vision_noise`. `all` must be used by itself. Use `list` to see the full task
IDs, effective protocol, generated task directory and prepared receipt path.

```sh
rlebench list robotwin --suite hard
rlebench list robotwin --suite plus --instructions native
rlebench list robotwin --suite plus --plus-config demo_language_plus demo_camera

# Prepare provider assets first; see rosbridge.md for storage and prerequisites.
rosbridge prepare robotwin --project ../rosbridge
rlebench prepare-sim robotwin --suite hard
rlebench prepare robotwin --suite hard --instructions rle
rlebench run robotwin --suite hard --instructions rle \
  -a kinex -m openai/MODEL --reasoning-effort high --device cuda:0 --dry-run

rosbridge prepare robotwin-plus --project ../rosbridge
rlebench prepare-sim robotwin --suite plus
rlebench prepare robotwin --suite plus --instructions rle --plus-config demo_language_plus
rlebench run robotwin --suite plus --instructions rle --plus-config demo_language_plus \
  -a kinex -m openai/MODEL --reasoning-effort high --device cuda:0 --dry-run
```

Remove `--dry-run` to evaluate prepared images. Repeat the same selection options
when running, regenerating or cleaning a preset. `generate robotwin` infers its
prepared receipt; an explicit `--prepared` must match the preset and namespace.
`prepare --out` may relocate the receipt; generated tasks still use the displayed
namespace. `run` also accepts that generated directory directly. For custom
manifests, repeat `--config` on `prepare`, `generate` and `run`; configuration
content hashes distinguish their namespaces. `--variant` appends to the preset
namespace, so using the same experiment name never merges native and RLE tasks.

```sh
rlebench generate robotwin --suite hard --instructions rle
rlebench clean robotwin --suite hard --instructions rle --dry-run
```

Easy resolves task01, Hard task02 and Plus task03. Each preserves its manifest's task IDs, ordering, episode count, seeds,
task-specific limits and native success criteria. Easy and Hard share the
standard simulator image; Plus retains its separate backend and image. Cleaning
a simulator base affects all presets sharing that base. Use `clean-sim --dry-run`
to inspect its scope.

RLE selects the existing Easy goals, `hard-rle-instructions-v1`, or
`plus-rle-instructions-v2`. Native Easy/Hard uses upstream `seen`/`unseen`
language generated after initialization, requested through rosbridge's
`native_instruction` launch option. This needs a simulator base built from a
rosbridge source that supports it. Native Plus retains its original language pools.
The `task03` family defaults to native instructions; the `robotwin` entry defaults
to RLE for every suite.

RLE language-plus replaces R1/R2/R3 wording with explicit goals and is a separate
instruction protocol. These Kinex device-control presets retain their existing initialization and 25 Hz control
budgets; standalone VLA's expert admission and variable-duration `take_action`
remain a different execution protocol. No suite selection changes a verifier.
