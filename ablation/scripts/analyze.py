#!/usr/bin/env python3
"""Recompute the exploratory D/E ablation from the saved task records."""
import csv
import io
import json
import math
from pathlib import Path
import random
import tarfile

ROOT = Path(__file__).resolve().parents[2]
ABLATION = ROOT / "ablation"
FIELDS = ("model_calls", "input_tokens", "output_tokens")
CONTRASTS = (("D", "B"), ("E", "B"), ("C", "D"), ("C", "E"))


def percentile(values, probability):
    point = probability * (len(values) - 1)
    low = math.floor(point)
    high = math.ceil(point)
    return values[low] + (point - low) * (values[high] - values[low])


def bootstrap(differences):
    rng = random.Random(4051)
    size = len(differences)
    samples = sorted(
        sum(differences[rng.randrange(size)] for _ in range(size)) / size
        for _ in range(20_000)
    )
    return [percentile(samples, 0.025), percentile(samples, 0.975)]


def exact_mcnemar(first_only, second_only):
    discordant = first_only + second_only
    if not discordant:
        return 1.0
    tail = sum(math.comb(discordant, i)
               for i in range(min(first_only, second_only) + 1))
    return min(1.0, 2 * tail / 2 ** discordant)


def main():
    records = {condition: {} for condition in "ABCDE"}
    with (ROOT / "outputs/eval-analysis/per_task.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            assert row["status"] == "complete"
            records[row["condition"]][row["task_id"]] = {
                "first": row["first_attempt_success"] == "True",
                "success": row["success"] == "True",
                "cost": {field: int(row[field]) for field in FIELDS},
            }
    archive = ABLATION / "results-DE-20261214.tar.gz"
    gpu_hours = {}
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            if member.name.endswith("/result.json") and "/tasks/" in member.name:
                result = json.load(source.extractfile(member))
                condition = result["condition"]
                assert condition in "DE" and result["status"] == "complete"
                task = result["task_id"]
                assert task not in records[condition]
                records[condition][task] = {
                    "first": result["first_attempt_success"],
                    "success": result["success"],
                    "cost": {field: result["cost"][field] for field in FIELDS},
                }
            if member.name.endswith("/run_summary.json"):
                condition = member.name.split("/runs/eval-")[-1].split("/")[0]
                summary = json.load(source.extractfile(member))
                assert condition in "DE" and summary["status"] == "complete"
                gpu_hours[condition] = summary["gpu_resident_seconds"] / 3600
    tasks = sorted(records["A"])
    assert len(tasks) == 30 and all(sorted(records[c]) == tasks for c in records)
    assert all(records[c][task]["first"] == records["B"][task]["first"]
               for c in "DE" for task in tasks)
    conditions = {}
    for condition in "ABCDE":
        rows = list(records[condition].values())
        first = sum(row["first"] for row in rows)
        final = sum(row["success"] for row in rows)
        conditions[condition] = {
            "tasks": 30, "first_success": first, "final_success": final,
            "recovery": final - first, "initial_failures": 30 - first,
            **{field: sum(row["cost"][field] for row in rows) for field in FIELDS},
        }
    comparisons = {}
    for first, second in CONTRASTS:
        differences = [int(records[first][task]["success"])
                       - int(records[second][task]["success"]) for task in tasks]
        first_only = differences.count(1)
        second_only = differences.count(-1)
        both = sum(records[first][task]["success"] and records[second][task]["success"]
                   for task in tasks)
        comparisons[f"{first}-{second}"] = {
            "difference_pp": 100 * sum(differences) / 30,
            "paired_bootstrap_95_ci_pp": [100 * value for value in bootstrap(differences)],
            "first_only": first_only, "second_only": second_only,
            "both_success": both, "neither_success": 30 - both - first_only - second_only,
            "exact_mcnemar_p": exact_mcnemar(first_only, second_only),
        }
    previous = 0.0
    for index, key in enumerate(sorted(comparisons, key=lambda k: comparisons[k]["exact_mcnemar_p"])):
        previous = max(previous, min(1.0, (4 - index) * comparisons[key]["exact_mcnemar_p"]))
        comparisons[key]["holm_p"] = previous
    report = {
        "scope": "Post-hoc exploratory ablation on the original 30 held-out tasks",
        "conditions": conditions, "comparisons": comparisons,
        "gpu_card_hours": gpu_hours,
        "method": "Task-paired bootstrap, 20,000 draws, seed 4051; exact two-sided McNemar; Holm family of four new contrasts",
    }
    output = ABLATION / "outputs/analysis.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
