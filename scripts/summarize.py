#!/usr/bin/env python3
"""Summarize P3 runs without treating missing or interrupted tasks as failures.

One row per run/condition is written to summary.csv; per_task.csv retains missing
tasks. GPU residency is read once from each run_summary.json, never reconstructed
by adding task or inference times. Separate runs are never pooled for accuracy.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

COST_FIELDS = ("model_calls", "input_tokens", "output_tokens", "model_wall_seconds",
               "task_wall_seconds")


def number(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def read_json(path, issues):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        return value
    except (OSError, ValueError) as exc:
        issues.append(f"{path}: {exc}")
        return {}


def fraction(n, denominator, scope):
    return {"n": n, "N": denominator, "rate": n / denominator if denominator else None,
            "scope": scope}


def expected_tasks(metadata, run_dir, manifest_override, split_override, issues):
    ids = metadata.get("task_ids")
    if isinstance(ids, list) and all(isinstance(x, str) for x in ids):
        if len(set(ids)) != len(ids):
            issues.append("metadata.task_ids contains duplicates")
        return list(dict.fromkeys(ids)), True
    manifest_path = manifest_override or metadata.get("manifest_path")
    split = split_override or metadata.get("split")
    if manifest_path and split:
        path = Path(manifest_path)
        if not path.is_absolute():
            path = run_dir / path
        manifest = read_json(path, issues)
        entries = manifest.get(split)
        if isinstance(entries, list) and entries:
            ids = [x.get("task_id") for x in entries if isinstance(x, dict)]
            if len(ids) == len(entries) and all(isinstance(x, str) for x in ids):
                if len(set(ids)) != len(ids):
                    issues.append("manifest contains duplicate task IDs")
                return list(dict.fromkeys(ids)), True
    issues.append("Expected task roster unavailable; observed tasks are not the full denominator")
    return [], False


def validate_result(result):
    if result.get("status") != "complete":
        return f"result status is {result.get('status')!r}"
    if not isinstance(result.get("success"), bool):
        return "final success is missing or not boolean"
    if not isinstance(result.get("first_attempt_success"), bool):
        return "first-attempt success is missing or not boolean"
    attempts = result.get("attempts")
    if not isinstance(attempts, list) or not attempts:
        return "completed result has no attempts"
    budget = result.get("retry_budget", 3)
    action_budget = result.get("action_budget", 30)
    if budget != 3 or action_budget != 30:
        return "result does not use the course 3-attempt / 30-action budgets"
    if len(attempts) > budget:
        return "too many attempts"
    for index, attempt in enumerate(attempts, 1):
        if not isinstance(attempt, dict) or attempt.get("attempt_index") != index:
            return "attempt indexes must be consecutive and one-based"
        if not isinstance(attempt.get("success"), bool):
            return "attempt success missing or not boolean"
        if attempt["success"] and index != len(attempts):
            return "attempts continued after success"
        count = number(attempt.get("env_actions"))
        if count is None or count != int(count) or count > action_budget:
            return "missing or invalid environment-action count"
    if attempts[0]["success"] != result["first_attempt_success"]:
        return "first-attempt label disagrees with attempt record"
    if any(x["success"] for x in attempts) != result["success"]:
        return "final-success label disagrees with attempts"
    if not result["success"] and len(attempts) < budget:
        return "unsuccessful task ended before retry budget: incomplete, not a final failure"
    return None


def partial_cost_from_events(path, issues):
    """Measured lower-coverage costs for a task without a final result.

    A live/killed generation may not yet have a closing event, so these are
    observed costs only. No cost is invented for unfinished or malformed calls.
    """
    calls, sessions = {}, {}
    invalid_calls = False
    with path.open(encoding="utf-8") as stream:
        for lineno, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                issues.append(f"{path}:{lineno}: unfinished or invalid event ignored; cost is partial")
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "model_call":
                key = event.get("call_id")
                if not isinstance(key, str) or not key:
                    issues.append(f"{path}:{lineno}: model_call lacks a unique call_id")
                    invalid_calls = True
                    continue
                value = {k: number(event.get(k)) for k in
                         ("input_tokens", "output_tokens", "wall_seconds")}
                if event.get("status") == "error" or event.get("output_tokens_complete") is False:
                    # The runner may record zero as a placeholder after a CUDA
                    # error. That is not a measurement of zero output tokens.
                    value["output_tokens"] = None
                if key in calls and calls[key] != value:
                    issues.append(f"{path}:{lineno}: conflicting duplicate call_id")
                    invalid_calls = True
                calls[key] = value
            elif event.get("type") == "task_session_end":
                key = event.get("session_id")
                if isinstance(key, str) and key:
                    seconds = number(event.get("wall_seconds"))
                    if key in sessions and sessions[key] != seconds:
                        issues.append(f"{path}:{lineno}: conflicting task_session_end")
                        sessions[key] = None
                    else:
                        sessions[key] = seconds
    costs = {k: None for k in COST_FIELDS}
    if calls and not invalid_calls:
        costs["model_calls"] = len(calls)
        for field, dest in (("input_tokens", "input_tokens"),
                            ("output_tokens", "output_tokens"),
                            ("wall_seconds", "model_wall_seconds")):
            values = [x[field] for x in calls.values()]
            if all(x is not None for x in values):
                costs[dest] = sum(values)
    if sessions and all(x is not None for x in sessions.values()):
        costs["task_wall_seconds"] = sum(sessions.values())
    return costs


def summarize_run(run_dir, manifest_override=None, split_override=None):
    issues = []
    metadata_path = run_dir / "metadata.json"
    metadata = read_json(metadata_path, issues) if metadata_path.exists() else {}
    task_ids, roster_known = expected_tasks(
        metadata, run_dir, manifest_override, split_override, issues)
    expected = set(task_ids)
    conditions = metadata.get("conditions", ["A", "B"])
    if (not isinstance(conditions, list) or not conditions
            or any(x not in ("A", "B", "C") for x in conditions)):
        issues.append("Invalid condition list in metadata; using A/B for expected records")
        conditions = ["A", "B"]
    conditions = list(dict.fromkeys(conditions))
    records = defaultdict(list)
    unexpected = []
    for path in sorted((run_dir / "tasks").rglob("result.json")):
        result = read_json(path, issues)
        task_id, condition = result.get("task_id"), result.get("condition")
        if not isinstance(task_id, str) or condition not in conditions:
            unexpected.append(str(path))
            continue
        if roster_known and task_id not in expected:
            unexpected.append(str(path))
            continue
        records[(task_id, condition)].append((path, result))
    if unexpected:
        issues.append(f"Excluded {len(unexpected)} unexpected result files; see unexpected_results")
    if not roster_known:
        task_ids = sorted({key[0] for key in records})
    rows = []
    for condition in conditions:
        for task_id in task_ids:
            found = records[(task_id, condition)]
            row = {"run": str(run_dir), "run_id": metadata.get("run_id"),
                   "split": split_override or metadata.get("split"),
                   "condition": condition, "task_id": task_id,
                   "status": "missing", "issue": None,
                   "first_attempt_success": None, "success": None,
                   "attempts": None, "result_path": None, "cost_source": None}
            row.update({key: None for key in COST_FIELDS})
            if len(found) > 1:
                row["status"] = "duplicate"
                row["issue"] = "Duplicate results were excluded, not silently deduplicated"
                row["result_path"] = " | ".join(str(x[0]) for x in found)
            elif found:
                path, result = found[0]
                row["result_path"] = str(path)
                error = validate_result(result)
                row["issue"] = error
                row["status"] = "invalid_or_incomplete" if error else "complete"
                if not error:
                    row["first_attempt_success"] = result["first_attempt_success"]
                    row["success"] = result["success"]
                    row["attempts"] = len(result["attempts"])
                cost = result.get("cost", {})
                if not isinstance(cost, dict):
                    cost = {}
                # Preserve measured costs even for an incomplete/invalid result.
                # Never add costs from attempts again: result.cost is authoritative.
                for key in COST_FIELDS:
                    row[key] = number(cost.get(key))
                if (number(cost.get("failed_generation_calls")) or 0) > 0 or cost.get("output_tokens_complete") is False:
                    row["output_tokens"] = None
                    row["issue"] = (row["issue"] + "; " if row["issue"] else "") + (
                        "Output-token total not fully measured after generation errors; "
                        "raw result retains the observed lower bound")
                row["cost_source"] = "result.cost (includes historical interrupted calls)"
            else:
                task_hash = hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:16]
                events = run_dir / "tasks" / f"{task_hash}_{condition}" / "events.jsonl"
                if events.is_file():
                    row.update(partial_cost_from_events(events, issues))
                    row["status"] = "incomplete"
                    row["cost_source"] = "events.jsonl observed partial costs; unique call_id"
                    row["issue"] = "No final result; observed costs may exclude an unfinished call"
            rows.append(row)
    groups = []
    for condition in conditions:
        subset = [r for r in rows if r["condition"] == condition]
        complete = [r for r in subset if r["status"] == "complete"]
        finished = roster_known and len(complete) == len(task_ids) and bool(task_ids)
        scope = "all_expected_tasks" if finished else "observed_complete_tasks_only"
        first_failed = sorted(r["task_id"] for r in complete if not r["first_attempt_success"])
        first_n = sum(r["first_attempt_success"] for r in complete)
        final_n = sum(r["success"] for r in complete)
        recovered = sum(r["success"] and not r["first_attempt_success"] for r in complete)
        cost = {}
        for key in COST_FIELDS:
            known = [r[key] for r in subset if r[key] is not None]
            cost[key] = {"observed_total": sum(known) if known else None,
                         "known_task_count": len(known),
                         "expected_task_count": len(task_ids) if roster_known else None,
                         "complete": finished and len(known) == len(task_ids)}
        groups.append({
            "condition": condition, "complete": finished,
            "expected_tasks": len(task_ids) if roster_known else None,
            "complete_tasks": len(complete),
            "missing_tasks": sum(r["status"] == "missing" for r in subset),
            "incomplete_tasks": sum(r["status"] == "incomplete" for r in subset),
            "invalid_or_duplicate_tasks": sum(r["status"] not in ("complete", "missing", "incomplete") for r in subset),
            "first_attempt_success": fraction(first_n, len(complete), scope),
            "final_success": fraction(final_n, len(complete), scope),
            "recovery": fraction(recovered, len(first_failed), scope),
            "initially_failed_task_ids": first_failed,
            "failure_set_complete": finished, "cost": cost,
        })
    paired = None
    if "A" in conditions and "B" in conditions:
        by_condition = {c: {r["task_id"]: r for r in rows
                            if r["condition"] == c and r["status"] == "complete"}
                        for c in ("A", "B")}
        common = sorted(set(by_condition["A"]) & set(by_condition["B"]))
        group_lookup = {g["condition"]: g for g in groups}
        fully_observed = group_lookup["A"]["complete"] and group_lookup["B"]["complete"]
        same_failures = (group_lookup["A"]["initially_failed_task_ids"]
                         == group_lookup["B"]["initially_failed_task_ids"])
        paired = {
            "conditions": ["A", "B"], "complete": fully_observed,
            "paired_complete_tasks": len(common), "paired_task_ids": common,
            "A_only_final_success": sum(by_condition["A"][t]["success"]
                                        and not by_condition["B"][t]["success"] for t in common),
            "B_only_final_success": sum(by_condition["B"][t]["success"]
                                        and not by_condition["A"][t]["success"] for t in common),
            "both_final_success": sum(by_condition["A"][t]["success"]
                                      and by_condition["B"][t]["success"] for t in common),
            "neither_final_success": sum(not by_condition["A"][t]["success"]
                                         and not by_condition["B"][t]["success"] for t in common),
            "initial_failure_sets_equal": same_failures if fully_observed else None,
            "recovery_comparison_note": (
                "Both complete conditions have the same initial failure set."
                if fully_observed and same_failures else
                "Do not interpret condition-level recovery rates as a paired comparison: "
                "initial failure sets differ or are not completely observed."
            ),
        }
    resources_path = run_dir / "run_summary.json"
    resources_source = read_json(resources_path, issues) if resources_path.exists() else {}
    # A resumed run may list sessions and also their totals. Read totals ONCE;
    # never sum both the top-level total and the session values.
    residency = number(resources_source.get("gpu_resident_seconds"))
    peak = number(resources_source.get("peak_gpu_memory_bytes"))
    sessions = resources_source.get("sessions")
    finalized = (isinstance(sessions, list) and bool(sessions)
                 and all(isinstance(s, dict) and s.get("status") in
                         ("complete", "error", "budget_stopped") for s in sessions))
    residency_complete = (residency is not None and finalized
                          and resources_source.get("gpu_resident_seconds_complete") is not False)
    peak_complete = peak is not None and finalized
    resources = {
        "source": str(resources_path) if resources_path.exists() else None,
        "gpu_resident_seconds": residency,
        "gpu_resident_hours": residency / 3600 if residency is not None else None,
        "gpu_residency_complete": residency_complete,
        "gpu_resident_seconds_is_lower_bound": residency is not None and not residency_complete,
        "peak_gpu_memory_bytes": peak,
        "peak_gpu_memory_complete": peak_complete,
        "peak_gpu_memory_is_lower_bound": peak is not None and not peak_complete,
        "status": resources_source.get("status"),
        "note": "Run-level measured totals only; not duplicated per condition or reconstructed from inference time.",
    }
    if residency is None:
        issues.append("Measured GPU residency unavailable; do not infer it from inference/task wall times")
    elif not residency_complete:
        issues.append("GPU residency is a lower bound: a session is unfinalized or accounting completeness is unknown")
    outcomes_complete = all(g["complete"] for g in groups) and bool(groups) and not unexpected
    costs_complete = all(metric["complete"] for group in groups for metric in group["cost"].values())
    return {
        "run": str(run_dir), "run_id": metadata.get("run_id"),
        "split": split_override or metadata.get("split"),
        "manifest_sha256": metadata.get("manifest_sha256"),
        "complete": outcomes_complete and costs_complete and residency_complete and peak_complete,
        "outcomes_complete": outcomes_complete, "task_costs_complete": costs_complete,
        "conditions": groups, "paired_AB": paired, "resources": resources,
        "unexpected_results": unexpected, "issues": issues, "per_task": rows,
    }


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs_directory", nargs="?", type=Path)
    parser.add_argument("--runs-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--manifest", type=Path, help="Fallback task roster when metadata lacks task_ids")
    parser.add_argument("--split", choices=("dev", "eval"), help="Fallback split, must agree with run metadata")
    args = parser.parse_args()
    if bool(args.runs_directory) == bool(args.runs_dir):
        parser.error("Supply the runs directory once, positionally or with --runs-dir")
    root = (args.runs_directory or args.runs_dir).resolve(strict=True)
    run_dirs = sorted({p.parent for p in root.rglob("metadata.json")
                       if "tasks" not in p.relative_to(root).parts})
    if (root / "metadata.json").exists() or (root / "tasks").is_dir():
        run_dirs = sorted(set(run_dirs) | {root})
    if not run_dirs:
        parser.error("No run directories containing metadata.json or tasks/ found")
    runs = []
    for path in run_dirs:
        if args.split and (path / "metadata.json").is_file():
            metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
            if metadata.get("split") not in (None, args.split):
                parser.error(f"--split disagrees with {path}/metadata.json")
        runs.append(summarize_run(path, args.manifest, args.split))
    output = args.output_dir or root / "summaries"
    output.mkdir(parents=True, exist_ok=True)
    summary = {"schema_version": 1, "created_at_utc": datetime.now(timezone.utc).isoformat(),
               "complete": all(run["complete"] for run in runs),
               "note": "Runs are separate experiments. Partial rates describe completed tasks only; "
                       "missing tasks are never scored as failures. No results or costs are imputed.",
               "runs": runs}
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False,
                                                   indent=2, allow_nan=False) + "\n", encoding="utf-8")
    aggregate_rows = []
    for run in runs:
        for group in run["conditions"]:
            row = {"run": run["run"], "run_id": run["run_id"], "split": run["split"],
                   **{k: group[k] for k in ("condition", "complete", "expected_tasks",
                                           "complete_tasks", "missing_tasks", "incomplete_tasks",
                                           "invalid_or_duplicate_tasks")}}
            for metric in ("first_attempt_success", "final_success", "recovery"):
                for suffix in ("n", "N", "rate", "scope"):
                    row[f"{metric}_{suffix}"] = group[metric][suffix]
            for metric in COST_FIELDS:
                row[metric] = group["cost"][metric]["observed_total"]
                row[metric + "_known_tasks"] = group["cost"][metric]["known_task_count"]
                row[metric + "_complete"] = group["cost"][metric]["complete"]
            aggregate_rows.append(row)
    write_csv(output / "summary.csv", aggregate_rows, list(aggregate_rows[0]))
    all_rows = [row for run in runs for row in run["per_task"]]
    fields = ["run", "run_id", "split", "condition", "task_id", "status", "issue",
              "first_attempt_success", "success", "attempts", "result_path", "cost_source", *COST_FIELDS]
    write_csv(output / "per_task.csv", all_rows, fields)
    resource_rows = [{"run": run["run"], "run_id": run["run_id"],
                      "gpu_resident_seconds": run["resources"]["gpu_resident_seconds"],
                      "gpu_resident_hours": run["resources"]["gpu_resident_hours"],
                      "gpu_residency_complete": run["resources"]["gpu_residency_complete"],
                      "gpu_resident_seconds_is_lower_bound": run["resources"]["gpu_resident_seconds_is_lower_bound"],
                      "peak_gpu_memory_bytes": run["resources"]["peak_gpu_memory_bytes"],
                      "peak_gpu_memory_complete": run["resources"]["peak_gpu_memory_complete"],
                      "source": run["resources"]["source"]} for run in runs]
    write_csv(output / "resources.csv", resource_rows, list(resource_rows[0]))
    print(f"Summarized {len(runs)} run(s); complete={summary['complete']}; output={output}")


if __name__ == "__main__":
    main()
