#!/usr/bin/env python3
"""CPU scripted training tutorial; not an agent experiment or model result."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

import yaml

from check_environment_commands import ROOT, TRAIN_GAME


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data-legacy")
    parser.add_argument("--output", type=Path, default=ROOT / "logs/training_tutorial_legacy.json")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Preserve the existing tutorial: {args.output}")
    data = args.data_root.resolve(strict=True)
    game = data / TRAIN_GAME
    assert "/train/" in str(game)
    os.environ["ALFWORLD_DATA"] = str(data)
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    from alfworld.agents.environment.alfred_tw_env import AlfredTWEnv

    config = yaml.safe_load((ROOT / "vendor/reflexion/alfworld_runs/base_config.yaml").read_text())
    # Restrict the official environment's discovery to this one training folder.
    config["dataset"]["eval_ood_data_path"] = str(game.parent)
    config["env"]["domain_randomization"] = False
    builder = AlfredTWEnv(config, train_eval="eval_out_of_distribution")
    assert len(builder.game_files) == 1
    assert Path(builder.game_files[0]).resolve() == game.resolve()
    env = builder.init_env(batch_size=1)
    commands = ["go to sidetable 1", "take alarmclock 1 from sidetable 1",
                "go to desk 1", "put alarmclock 1 in/on desk 1"]
    record = {
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "CPU training tutorial demonstrating the complete goal and won signal",
        "split": "train",
        "task_id": TRAIN_GAME,
        "gamefile": str(game),
        "gamefile_sha256": hashlib.sha256(game.read_bytes()).hexdigest(),
        "model_result": False,
        "excluded_from_all_agent_metrics": True,
        "model_calls": 0,
        "gpu_seconds": 0,
        "plan_source": "Fixed manual script authored after inspecting this training task's PDDL; not model-generated. No development or held-out gold was read for this tutorial.",
        "steps": [],
    }
    try:
        observations, info = env.reset()
        record["initial_observation"] = observations[0]
        for command in commands:
            observations, rewards, done, info = env.step([command])
            record["steps"].append({"action": command, "observation": observations[0],
                                    "reward": float(rewards[0]), "done": bool(done[0]),
                                    "won": bool(info["won"][0])})
        record["success"] = record["steps"][-1]["won"]
        record["success_criterion"] = "info['won'][0], not done"
    finally:
        env.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({"output": str(args.output), "success": record["success"],
                      "model_result": False, "steps": len(record["steps"])}))
    return 0 if record["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
