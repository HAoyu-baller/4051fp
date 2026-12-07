#!/usr/bin/env python3
"""CPU-only command compatibility and reset probe; one fixed training task."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TRAIN_GAME = (
    "json_2.1.1/train/pick_and_place_simple-AlarmClock-None-Desk-307/"
    "trial_T20190907_072303_146844/game.tw-pddl"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--expected-command", choices=["put", "move"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Preserve the existing probe: {args.output}")
    data = args.data_root.resolve()
    game = data / TRAIN_GAME
    os.environ["ALFWORLD_DATA"] = str(data)
    from alfworld.agents.environment.alfred_tw_env import AlfredTWEnv
    config = yaml.safe_load((ROOT / "vendor/reflexion/alfworld_runs/base_config.yaml").read_text())
    config["dataset"]["eval_ood_data_path"] = str(game.parent)
    config["env"]["domain_randomization"] = False
    builder = AlfredTWEnv(config, train_eval="eval_out_of_distribution")
    assert len(builder.game_files) == 1
    env = builder.init_env(batch_size=1)
    commands = ["go to bed 1", "take book 1 from bed 1", "go to desk 1",
                "put book 1 in/on desk 1" if args.expected_command == "put"
                else "move book 1 to desk 1"]
    record = {"purpose": "CPU training-task interface test, excluded from agent outcomes",
              "gamefile": str(game), "gamefile_sha256": hashlib.sha256(game.read_bytes()).hexdigest(),
              "expected_command": args.expected_command, "repetitions": []}
    try:
        for _ in range(2):
            observations, info = env.reset()
            item = {"initial_observation": observations[0], "steps": []}
            for command in commands:
                observations, rewards, done, info = env.step([command])
                item["steps"].append({"action": command, "observation": observations[0],
                                      "won": bool(info["won"][0])})
            record["repetitions"].append(item)
        record["same_observed_trajectory_after_reset"] = record["repetitions"][0] == record["repetitions"][1]
        steps = record["repetitions"][0]["steps"]
        record["pickup_confirmed"] = "You pick up the book 1" in steps[1]["observation"]
        record["placement_confirmed"] = ("You put the book 1" in steps[-1]["observation"]
                                           or "You move the book 1" in steps[-1]["observation"])
        record["passed"] = all(record[k] for k in ["same_observed_trajectory_after_reset", "pickup_confirmed", "placement_confirmed"])
    finally:
        env.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: v for k, v in record.items() if k != "repetitions"}, indent=2))
    return 0 if record["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
