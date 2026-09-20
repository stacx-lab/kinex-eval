"""Check all selected native scenes and retained evidence without a model."""

import argparse
import json
from pathlib import Path

import yaml
from harness.coordinator import Coordinator
from roboenv.client import Client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = []
    for task in sorted(args.tasks.iterdir()):
        if not (task / "environment/sim/coordinator.json").exists():
            continue
        config = json.loads((task / "environment/sim/coordinator.json").read_text())
        sim = task / "environment/sim"
        config["catalog"] = str(sim / "catalog")
        config["port"] = 0
        config["advertise_host"] = "127.0.0.1"
        config["episodes"] = [{**e, "yaml": str(sim / Path(e["yaml"]).name)}
                              for e in config["episodes"]]
        owner = Coordinator(config, args.output / task.name)
        try:
            # Every selected official state must initialize before paid evaluation.
            for index in range(1, len(config["episodes"]) + 1):
                owner.start_next()
                client = Client(owner.running.record["socket"],
                                session=owner.running.record["session"], generation=0)
                observation = client.request("observe")
                spec = yaml.safe_load(Path(config["episodes"][index - 1]["yaml"]).read_text())
                assert observation["initialization"]["init_state_index"] == index - 1
                assert observation["initialization"]["task_id"] == spec["backend_kwargs"]["task_id"]
                assert observation["budget"]["used"] == 5
                record = owner.finish(index)
                assert record["valid"] and record["terminal"]["status"]["terminal"]
                manifest = owner.private / f"episode_{index:02d}/evidence/recording/manifest.json"
                recording = json.loads(manifest.read_text())
                assert recording["complete"] and recording["states"] >= 2
                rows.append({"task": spec["id"], "seed": spec["seed"],
                             "initialization": record["initialization"],
                             "budget": record["terminal"]["status"]["budget"],
                             "recording": str(manifest)})
                print(json.dumps(rows[-1]), flush=True)
        finally:
            owner.close()
    (args.output / "smoke.json").write_text(json.dumps({"passed": True, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
