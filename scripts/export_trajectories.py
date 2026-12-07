#!/usr/bin/env python3
"""Export real environment events for case review; never parse prompt examples."""
import argparse
import hashlib
import json
from pathlib import Path


def export_run(run):
    metadata = json.loads((run / "metadata.json").read_text())
    rows = []
    for result_path in sorted((run / "tasks").glob("*/result.json")):
        result = json.loads(result_path.read_text())
        if result.get("status") != "complete":
            continue
        event_path = result_path.with_name("events.jsonl")
        events = [(line, json.loads(text)) for line, text in enumerate(event_path.read_text().splitlines(), 1)]
        attempts = []
        for item in result["attempts"]:
            ix = item["attempt_index"]
            # Choose the execution segment that produced the completed attempt,
            # preserving earlier interrupted executions in the original log.
            ends = [(line, e) for line, e in events if e["type"] == "attempt_end" and e["attempt_index"] == ix]
            if not ends:
                raise ValueError(f"No completion event for {event_path} attempt {ix}")
            end_line, _ = ends[-1]
            starts = [(line, e) for line, e in events if e["type"] == "attempt_start" and e["attempt_index"] == ix and line < end_line]
            if not starts:
                raise ValueError(f"No start event for {event_path} attempt {ix}")
            start_line, start = starts[-1]
            steps = [{"event_line": line, **{k: e[k] for k in
                       ("action_index", "action", "raw_observation", "model_observation", "won", "done")}}
                     for line, e in events if start_line < line < end_line and e["type"] == "env_step"]
            reflections = [{"event_line": line, "text": e["raw_output"], "output_tokens": e["output_tokens"]}
                           for line, e in events if start_line < line < end_line and e["type"] == "model_call"
                           and e["purpose"] == "reflection" and "raw_output" in e]
            attempts.append({"attempt_index": ix, "start_event_line": start_line, "end_event_line": end_line,
                             "initial_state": start["initial_state"], "initial_observation": start["raw_initial_observation"],
                             "memory": start["memory"], "steps": steps, "reflections": reflections,
                             "success": item["success"], "termination_reason": item["termination_reason"]})
        rows.append({"run": str(run), "run_id": metadata["run_id"], "split": metadata["split"],
                     "task_id": result["task_id"], "condition": result["condition"],
                     "success": result["success"], "first_attempt_success": result["first_attempt_success"],
                     "event_path": str(event_path), "event_sha256": hashlib.sha256(event_path.read_bytes()).hexdigest(),
                     "attempts": attempts})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", nargs="+", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    rows = [r for run in args.runs for r in export_run(run)]
    keys = [(r["task_id"], r["condition"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate task-condition: supply only disjoint runs from one experiment")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"purpose": "Actual event-only case-review export; excludes all few-shot examples",
                                     "records": rows}, ensure_ascii=False, indent=2) + "\n")
    print(f"Exported {len(rows)} completed task-condition trajectories to {args.output}")


if __name__ == "__main__":
    main()
