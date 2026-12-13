from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from kinex_eval.cli import execute, parser
from kinex_eval.family_loader import load
from kinex_eval.io import write_json
from kinex_eval.task_harness.catalog import catalog, load_catalog

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = {"task01": 50, "task02": 40, "task03": 50, "task04": 42, "task05": 10, "task07": 50, "task08": 400}
CASA = [
    'close-blender-lid', 'close-fridge', 'close-toaster-oven-door',
    'coffee-setup-mug', 'navigate-kitchen', 'open-cabinet',
    'open-drawer', 'open-stand-mixer-head', 'pick-place-counter-to-cabinet',
    'pick-place-counter-to-stove', 'pick-place-drawer-to-counter', 'pick-place-sink-to-counter',
    'pick-place-toaster-to-counter', 'slide-dishwasher-rack', 'turn-off-stove',
    'turn-on-electric-kettle', 'turn-on-microwave', 'turn-on-sink-faucet',
    'deliver-straw', 'get-toasted-bread', 'kettle-boiling',
    'load-dishwasher', 'pack-identical-lunches', 'pre-soak-pan',
    'prepare-coffee', 'rinse-sink-basin', 'scrub-cutting-board',
    'searing-meat', 'set-up-cutting-station', 'stack-bowls-cabinet',
    'steam-in-microwave', 'stir-vegetables', 'store-leftovers-in-bowl',
    'wash-lettuce', 'arrange-bread-basket', 'arrange-tea',
    'bread-selection', 'categorize-condiments', 'cutting-tool-selection',
    'garnish-pancake', 'gather-tableware', 'heat-kebab-sandwich',
    'make-ice-lemonade', 'pan-transfer', 'portion-hot-dogs',
    'recycle-bottles-by-type', 'separate-freezer-rack', 'waffle-reheat',
    'wash-fruit-colander', 'weigh-ingredients',
]
TWIN = ["handover-block", "place-dual-shoes", "put-bottles-dustbin", "scan-object",
        "stack-bowls-three", "stack-blocks-three", "hanging-mug", "put-object-cabinet",
        "blocks-ranking-size", "lift-pot"]
LIBERO_SUITES = ("libero-10", "libero-spatial", "libero-object", "libero-goal")


@pytest.mark.parametrize("name", FAMILIES)
def test_formal_catalog(name):
    """Each family's curated tasks and protocol; their step limits are kinex-sim's catalog's (test_kinex_sim)."""
    family = load(ROOT, name)
    config = family.configuration()
    tasks = load_catalog(family.task_source())
    assert len(tasks) == FAMILIES[name]
    assert config.version == {"task01": "0.16.0-kinex-sim", "task03": "0.14.0-kinex-sim", "task04": "0.14.0-kinex-sim",
                              "task05": "0.14.0-kinex-sim", "task07": "0.15.0-kinex-sim",
                              "task08": "0.15.0-kinex-sim"}.get(name, "0.13.0-kinex-sim")
    # task01 runs two seeds; task04 samples two saved layouts per seed.
    assert config.protocol.episodes == {"task01": 2, "task04": 2}.get(name, 1)
    assert config.protocol.seeds == ((20, 21) if name == "task01" else (0,))
    assert config.protocol.safety_timeout_sec == (10800 if name == "task04" else 28800)
    scene = config.environment.get("scene")
    assert scene == ({"split": "target"} if name == "task01" else None)
    assert config.environment == {"stop_on_success": True, "recording": True,
                                  **({"scene": scene} if name == "task01" else {})}
    assert all(set(task) == {"id", "robot", "instruction"} for task, _ in tasks.values())
    selected = [task["id"] for task, _ in catalog(family.task_source(), config)]
    assert config.selection == "all" and selected == list(tasks)
    assert execute(parser().parse_args(["list", name]))["tasks"] == selected
    names = [task_id.split("/", 1)[1] for task_id in tasks]
    if name == "task01":
        assert names == CASA
        assert config.protocol.version == "independent-evaluation-v1"
        assert config.protocol.instruction_source == "native"
        assert config.protocol.memory_retention == "reset"
        assert not config.protocol.previous_episode_feedback
    elif name == "task02":
        assert names == [f"{suite}-{i:02d}" for suite in LIBERO_SUITES for i in range(1, 11)]
    elif name == "task03":
        names = [value.removesuffix("-aloha-agilex") for value in names]
        assert names[:len(TWIN)] == TWIN
        assert names[len(TWIN):] == sorted(set(names) - set(TWIN))
        # kinex-sim's seed k is upstream evaluation's k-th screened scene: seed 0 is valid for every task.
        assert not config.protocol.task_seeds
    elif name == "task04":
        assert config.protocol.version == "robodojo-v1"
        assert config.protocol.instruction_source == "native_detailed"
        assert {task["robot"] for task, _ in tasks.values()} == {"robodojo/robodojo-arx-x5"}
        assert list(config.protocol.evaluation["tasks"]) == list(tasks)
    elif name == "task07":
        # Hard is task03's tasks in order under demo_randomized; each run chooses reviewed or native language.
        assert names == [task_id.split("/", 1)[1] + "-hard" for task_id in load_catalog(load(ROOT, "task03").task_source())]
        assert not config.protocol.task_seeds and config.protocol.instruction_source == "launch"
        assert len(config.protocol.instruction_bindings) == 8 and len(config.protocol.instruction_overrides) == 50
    elif name == "task08":
        # Plus: task03's tasks under each of the eight configurations; each run chooses its language.
        twin = {task_id.split("/", 1)[1].removesuffix("-aloha-agilex")
                for task_id in load_catalog(load(ROOT, "task03").task_source())}
        assert {value.split("-aloha-agilex-", 1)[0] for value in names} == twin
        assert not config.protocol.task_seeds and config.backend == "robotwin-plus"
        assert config.protocol.instruction_source == "launch"
        assert len(config.protocol.instruction_bindings) == 64 and len(config.protocol.instruction_overrides) == 400
    elif name == "task05":
        assert {task["robot"] for task, _ in tasks.values()} == {"behavior/behavior-r1pro"}


def test_catalog_definitions_contain_only_curated_fields(tmp_path):
    path = tmp_path / "01-task/task.yaml"
    path.parent.mkdir()
    path.write_text(yaml.safe_dump({"id": "libero/task", "robot": "libero/panda", "instruction": "Go."}))
    assert list(load_catalog(tmp_path)) == ["libero/task"]
    path.write_text(yaml.safe_dump({"id": "libero/task", "robot": "libero/panda", "instruction": "Go.",
                                    "seed": 3}))
    with pytest.raises(ValueError, match="exactly id, robot and instruction"):
        load_catalog(tmp_path)


def test_empty_selection_requires_explicit_opt_in(tmp_path, monkeypatch):
    from kinex_eval import prepare

    family = load(ROOT, "task01")
    config = replace(family.configuration(), selection=[])
    config_path = tmp_path / "empty-selection.yaml"
    config_path.write_text(yaml.safe_dump(config.as_dict()))
    assert catalog(family.task_source(), config) == []
    task_id = next(iter(load_catalog(family.task_source())))
    assert [task["id"] for task, _ in catalog(family.task_source(), config, [task_id])] == [task_id]
    assert catalog(family.task_source(), replace(config, selection="all"), []) == []
    monkeypatch.setattr(prepare, "command", lambda *a, **kw: pytest.fail("No build may start"))
    with pytest.raises(ValueError, match="No tasks selected"):
        prepare.prepare(ROOT, family, tmp_path / "kinex-sim", tmp_path / "kinex",
                        tmp_path / "prepared", config=config_path)
    write_json(tmp_path / "inventory/tasks.json", [])
    with pytest.raises(ValueError, match="No tasks matched"):
        family.generate(config, family.task_source(), tmp_path / "inventory", tmp_path / "deployment.json",
                        tmp_path / "generated", agent_image="unused")
    assert not (tmp_path / "prepared").exists()
    assert not (tmp_path / "generated").exists()
