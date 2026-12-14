#!/usr/bin/env python3
"""Audit held-out B/C/D/E calls directly from immutable event archives."""
import csv
import io
import json
import math
from pathlib import Path
import random
import re
import tarfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ablation/outputs"
CONDITIONS = "BCDE"
CONTRASTS = (("D", "B"), ("E", "C"), ("E", "B"), ("C", "D"))
METRICS = ("action_input", "action_output", "reflection_input", "reflection_output",
           "total_input", "total_output", "total_tokens")


def quantile(sorted_values, fraction):
    pos = fraction * (len(sorted_values) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_values[lo] + (pos - lo) * (sorted_values[hi] - sorted_values[lo])


def paired_interval(diffs, seed):
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(20000))
    return [quantile(means, .025), quantile(means, .975)]


def sign_test(diffs):
    positive = sum(d > 0 for d in diffs)
    negative = sum(d < 0 for d in diffs)
    n = positive + negative
    if not n:
        return {"positive": 0, "negative": 0, "ties": len(diffs), "exact_p": 1.0}
    tail = sum(math.comb(n, k) for k in range(min(positive, negative) + 1))
    return {"positive": positive, "negative": negative, "ties": len(diffs) - n,
            "exact_p": min(1.0, 2 * tail / 2**n)}


def main():
    records = {c: {} for c in CONDITIONS}
    archives = (ROOT / "artifacts/runs.tar.gz", ROOT / "ablation/results-DE-20261214.tar.gz")
    for archive in archives:
        with tarfile.open(archive, "r:gz") as source:
            for member in source:
                if not member.name.endswith("/events.jsonl") or "/eval-" not in member.name:
                    continue
                condition = member.name.rsplit("_", 1)[-1].split("/")[0]
                if condition not in CONDITIONS:
                    continue
                calls = []
                for line in source.extractfile(member):
                    event = json.loads(line)
                    if event.get("type") == "model_call":
                        calls.append(event)
                assert calls and all(e["status"] == "ok" for e in calls), member.name
                task_id = calls[0]["task_id"]
                assert task_id not in records[condition], (condition, task_id)
                assert all(e["task_id"] == task_id and e["condition"] == condition for e in calls)
                costs = {}
                for purpose in ("action", "reflection"):
                    group = [e for e in calls if e["purpose"] == purpose]
                    costs[purpose + "_input"] = sum(e["input_tokens"] for e in group)
                    costs[purpose + "_output"] = sum(e["output_tokens"] for e in group)
                costs["total_input"] = costs["action_input"] + costs["reflection_input"]
                costs["total_output"] = costs["action_output"] + costs["reflection_output"]
                costs["total_tokens"] = costs["total_input"] + costs["total_output"]
                reflections = [e for e in calls if e["purpose"] == "reflection"]
                assert all(e["max_new_tokens"] == 256 for e in reflections)
                records[condition][task_id] = {"costs": costs, "reflections": reflections,
                                                "action_calls": len(calls) - len(reflections)}
    with (ROOT / "outputs/eval-analysis/per_task.csv").open(newline="") as source:
        for row in csv.DictReader(source):
            if row["condition"] in "BC":
                item = records[row["condition"]][row["task_id"]]
                item["success"] = row["success"] == "True"
                assert item["costs"]["total_input"] == int(row["input_tokens"])
                assert item["costs"]["total_output"] == int(row["output_tokens"])
    with tarfile.open(archives[1], "r:gz") as source:
        for member in source:
            if not member.name.endswith("/result.json") or "/tasks/" not in member.name:
                continue
            result = json.load(source.extractfile(member))
            item = records[result["condition"]][result["task_id"]]
            item["success"] = result["success"]
            assert item["costs"]["total_input"] == result["cost"]["input_tokens"]
            assert item["costs"]["total_output"] == result["cost"]["output_tokens"]
    tasks = sorted(records["B"])
    assert len(tasks) == 30 and all(sorted(records[c]) == tasks for c in CONDITIONS)

    OUT.mkdir(exist_ok=True)
    with (OUT / "per_task_tokens.csv").open("w", newline="") as dest:
        writer = csv.writer(dest)
        writer.writerow(["task_id", "condition", "success", "action_calls", "reflection_calls", *METRICS])
        for task in tasks:
            for c in CONDITIONS:
                item = records[c][task]
                writer.writerow([task, c, item["success"], item["action_calls"],
                                 len(item["reflections"]), *(item["costs"][k] for k in METRICS)])
    with (OUT / "per_reflection.csv").open("w", newline="") as dest:
        writer = csv.writer(dest)
        writer.writerow(["task_id", "condition", "attempt_index", "words_whitespace",
                         "words_regex", "input_tokens", "output_tokens", "hit_256_cap",
                         "has_evidence_failure_plan_labels"])
        for task in tasks:
            for c in CONDITIONS:
                for e in records[c][task]["reflections"]:
                    raw = e["raw_output"]
                    writer.writerow([task, c, e["attempt_index"], len(raw.split()),
                                     len(re.findall(r"\b[\w]+(?:[-'][\w]+)*\b", raw)),
                                     e["input_tokens"], e["output_tokens"],
                                     e["output_tokens"] == 256,
                                     all(re.search(r"(?im)^\s*(?:\*\*)?" + label + r"\s*:", raw)
                                         for label in ("Evidence", "Failure", "Plan"))])

    summary = {"scope": "Held-out 30-task exploratory post-hoc audit; costs are task-paired",
               "word_rule": "Python str.split whitespace count; regex alternative is in per_reflection.csv",
               "conditions": {}, "success_overlap": {}, "paired_costs": {},
               "paired_first_reflection": {}}
    for c in CONDITIONS:
        items = [records[c][task] for task in tasks]
        refs = [e for item in items for e in item["reflections"]]
        lengths = sorted(e["output_tokens"] for e in refs)
        words = sorted(len(e["raw_output"].split()) for e in refs)
        summary["conditions"][c] = {
            "success": sum(item["success"] for item in items),
            "action_calls": sum(item["action_calls"] for item in items),
            "reflection_calls": len(refs),
            "reflection_words_mean": sum(words) / len(words),
            "reflection_words_median": quantile(words, .5),
            "reflection_words_q1_q3": [quantile(words, .25), quantile(words, .75)],
            "reflection_tokens_mean": sum(lengths) / len(lengths),
            "reflection_tokens_median": quantile(lengths, .5),
            "reflection_tokens_q1_q3": [quantile(lengths, .25), quantile(lengths, .75)],
            "reflection_256_cap_count": sum(e["output_tokens"] == 256 for e in refs),
            "reflection_256_cap_fraction": sum(e["output_tokens"] == 256 for e in refs) / len(refs),
            "reflection_over_100_words_count": sum(len(e["raw_output"].split()) > 100 for e in refs),
            "cost_totals": {k: sum(item["costs"][k] for item in items) for k in METRICS},
        }
    for first, second in (("D", "B"), ("E", "C")):
        first_only = [t for t in tasks if records[first][t]["success"] and not records[second][t]["success"]]
        second_only = [t for t in tasks if records[second][t]["success"] and not records[first][t]["success"]]
        both = [t for t in tasks if records[first][t]["success"] and records[second][t]["success"]]
        summary["success_overlap"][first + "-" + second] = {
            "both_count": len(both), "first_only": first_only, "second_only": second_only}
        common = [t for t in tasks if records[first][t]["reflections"] and records[second][t]["reflections"]]
        assert len(common) == 25
        first_ref = {}
        for metric, value in (("output_tokens", lambda e: e["output_tokens"]),
                              ("words_whitespace", lambda e: len(e["raw_output"].split()))):
            diffs = [value(records[first][t]["reflections"][0]) -
                     value(records[second][t]["reflections"][0]) for t in common]
            first_ref[metric] = {"mean_difference": sum(diffs) / 25,
                                 "paired_bootstrap_95_ci": paired_interval(diffs, 9051 + len(metric)),
                                 "two_sided_exact_sign_test": sign_test(diffs)}
        summary["paired_first_reflection"][first + "-" + second] = {
            "n_common_initial_failures": len(common), **first_ref}
    for j, (first, second) in enumerate(CONTRASTS):
        report = {}
        for k, metric in enumerate(METRICS):
            diffs = [records[first][t]["costs"][metric] - records[second][t]["costs"][metric]
                     for t in tasks]
            report[metric] = {"mean_difference_per_task": sum(diffs) / 30,
                              "total_difference": sum(diffs),
                              "paired_bootstrap_95_ci": paired_interval(diffs, 4051 + j*100 + k),
                              "two_sided_exact_sign_test": sign_test(diffs)}
        summary["paired_costs"][first + "-" + second] = report
    summary["inference_note"] = ("20,000 task-paired bootstrap draws, percentile CI; exact two-sided sign test "
                                 "ignores ties and tests the direction count, not the mean difference. "
                                 "Reflection-call counts depend on prior action outcomes. "
                                 "No human judgment of reflection completeness is included.")
    (OUT / "token_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
