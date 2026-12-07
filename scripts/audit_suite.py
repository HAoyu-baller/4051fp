#!/usr/bin/env python3
"""Audit actual first attempts across disjoint runs, including separate dev C."""
import argparse
import hashlib
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
import json
from pathlib import Path

from audit_run import Audit, overall


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", nargs="+", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--split", choices=["dev", "eval"], required=True)
    p.add_argument("--conditions", nargs="+", choices=["A", "B", "C"], default=["A", "B", "C"])
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if len(args.conditions) < 2 or len(args.conditions) != len(set(args.conditions)):
        raise ValueError("Supply at least two distinct conditions for a cross-condition audit")
    for run in args.runs:
        if args.output.resolve().is_relative_to(run.resolve()):
            raise ValueError("Audit output must be outside source runs")
    manifest = json.loads(args.manifest.read_text())
    manifest_hash = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    ids = [v["task_id"] for v in manifest[args.split]]
    if len(ids) != {"dev": 10, "eval": 30}[args.split] or len(ids) != len(set(ids)):
        raise ValueError("Expected the complete, unique 10-dev / 30-eval frozen roster")
    combined = Audit(args.runs[0])
    first, seen = {}, set()
    for run in args.runs:
        audit = Audit(run)
        meta = audit.read(run / "metadata.json") or {}
        if meta.get("split") != args.split:
            raise ValueError(f"Wrong split: {run}")
        if meta.get("manifest_sha256") != manifest_hash:
            raise ValueError(f"Supplied manifest differs from frozen run provenance: {run}")
        for task in meta.get("task_ids", []):
            if task not in ids:
                raise ValueError(f"Task outside manifest: {task}")
            for condition in meta.get("conditions", []):
                key = (task, condition)
                if key in seen:
                    raise ValueError(f"Duplicate task-condition: {key}")
                seen.add(key)
                first[key] = audit.task(task, condition)
        combined.checks.extend(audit.checks)
        combined.sources.extend(audit.sources)
    for task in ids:
        for condition in args.conditions:
            if (task, condition) not in seen:
                combined.check("expected_trajectory", "partial", "Missing task-condition from full frozen roster",
                               task_id=task, condition=condition)
        for left, right in combinations(args.conditions, 2):
            combined.pair(task, left, right, first.get((task, left)), first.get((task, right)))
    required_checks = {"paired_first_initial_state", "paired_first_seed", "paired_first_action_sequence",
                       "paired_first_won_sequence", "paired_first_model_request_rendered_prompt",
                       "paired_first_model_request_seed"}
    comparisons = [c for c in combined.checks if c["check"] in required_checks]
    expected_checks = len(ids) * len(list(combinations(args.conditions, 2))) * len(required_checks)
    pairing_verified = len(comparisons) == expected_checks and all(c["status"] == "pass" for c in comparisons)
    if not pairing_verified:
        combined.check("actual_pairing_coverage", "partial", "Not every planned first-attempt pair has complete matching executed evidence")
    report = {"schema_version": 1, "status": overall(combined.checks),
              "counts": dict(Counter(c["status"] for c in combined.checks)),
              "audited_at_utc": datetime.now(timezone.utc).isoformat(),
              "runs": [str(p) for p in args.runs], "split": args.split,
              "conditions": args.conditions, "expected_tasks": len(ids),
              "manifest_path": str(args.manifest), "manifest_sha256": manifest_hash,
              "actual_first_attempt_pairing_verified": pairing_verified,
              "scope": "Actual log audit across runs; configuration compatibility is separately checked by analyze_comparison.py.",
              "sources": combined.sources, "checks": combined.checks}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "counts": report["counts"], "output": str(args.output)}))
    return {"fail": 1, "partial": 2}.get(report["status"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
