#!/usr/bin/env python3
"""Explicit-run, paired task-level P3 analysis; standard library only.

Example: --runs runs/eval-part1 runs/eval-part2 --split eval --output outputs/eval
Incompatible/duplicate inputs: exit 1. Partial outcome coverage: exit 2.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import NormalDist
import sys

from summarize import COST_FIELDS, number, summarize_run

CONDITIONS = ("A", "B", "C")
CONTRASTS = (("C", "B"), ("B", "A"), ("C", "A"))
SEED, RESAMPLES = 4051, 20000
ADMIN_FIELDS = {
    "conditions", "task_ids", "output", "output_dir", "run_id", "created_at_utc",
    "finished_at_utc", "manifest_path", "model_path", "data_root",
    "task_start", "task_end", "task_offset", "task_count",
    "task_range", "shard_index", "task_shard_index", "num_shards", "c_instruction_sha256",
}
REQUIRED_FIELDS = {
    "split", "manifest_sha256", "model_manifest_sha256", "model_source",
    "runner_sha256", "vendor_sha256", "vendor_file_hashes", "packages",
    "action_backend", "action_assistant_prefill", "reflection_backend",
    "seed", "seed_rule", "context_limit", "action_max_tokens",
    "reflection_max_tokens", "max_attempts", "max_actions", "do_sample",
    "dtype", "attention", "device",
}
PROMPT_FILES = (
    "alfworld_runs/prompts/alfworld_3prompts.json",
    "alfworld_runs/env_history.py", "alfworld_runs/generate_reflections.py",
    "alfworld_runs/reflexion_few_shot_examples.txt",
)


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def json_file(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def canonical_metadata(metadata):
    value = {k: v for k, v in metadata.items() if k not in ADMIN_FIELDS}
    if isinstance(value.get("model_source"), dict):
        value["model_source"] = {k: v for k, v in value["model_source"].items() if k != "path"}
    return value


def wilson(n, N):
    if not isinstance(n, int) or not isinstance(N, int) or N < 0 or not 0 <= n <= N:
        raise ValueError("Wilson requires integer 0 <= n <= N")
    if N == 0:
        return [None, None]
    z = NormalDist().inv_cdf(0.975)
    p, z2 = n / N, z * z
    center = (p + z2 / (2 * N)) / (1 + z2 / N)
    half = z * math.sqrt(p * (1 - p) / N + z2 / (4 * N * N)) / (1 + z2 / N)
    return [0.0 if n == 0 else max(0.0, center - half),
            1.0 if n == N else min(1.0, center + half)]


def proportion(n, N, scope):
    return {"n": n, "N": N, "rate": n / N if N else None,
            "wilson_95_ci": wilson(n, N), "scope": scope}


def exact_mcnemar(b, c):
    if any(not isinstance(x, int) or x < 0 for x in (b, c)):
        raise ValueError("Discordant counts must be nonnegative integers")
    m = b + c
    if m == 0:
        return 1.0
    # p=0.5 is symmetric, so the two-sided exact binomial p-value is a doubled tail.
    numerator = 2 * sum(math.comb(m, k) for k in range(min(b, c) + 1))
    return min(1.0, numerator / (2 ** m))


def quantile(sorted_values, probability):
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    return sorted_values[lower] + (position - lower) * (sorted_values[upper] - sorted_values[lower])


def paired_bootstrap(differences):
    if not differences:
        return None
    rng = random.Random(SEED)
    N = len(differences)
    values = sorted(sum(differences[rng.randrange(N)] for _ in range(N)) / N
                    for _ in range(RESAMPLES))
    degenerate = len(set(differences)) == 1
    return {"ci_95": [quantile(values, 0.025), quantile(values, 0.975)],
            "seed": SEED, "resamples": RESAMPLES, "method": "paired task percentile; linear quantiles",
            "degenerate": degenerate,
            "warning": "All observed task differences are identical; degenerate bootstrap bounds do not imply population certainty or equivalence."
            if degenerate else "Approximate pointwise interval; small samples and related tasks can limit coverage."}


def holm(pvalues):
    ordered = sorted(pvalues.items(), key=lambda item: (item[1], item[0]))
    adjusted, previous = {}, 0.0
    for index, (name, value) in enumerate(ordered):
        previous = max(previous, min(1.0, (len(ordered) - index) * value))
        adjusted[name] = previous
    return adjusted


def validate_inputs(paths, split, manifest_override=None):
    errors, warnings, missing = [], [], []
    metadata, resources, provenance = [], [], []
    seen_runs, declared, sessions = set(), {}, set()
    expected, expected_order = None, None
    reference, reference_config = None, None
    c_hashes = set()
    for path in paths:
        meta_path = path / "metadata.json"
        meta = json_file(meta_path)
        metadata.append(meta)
        provenance.append({"run": str(path), "metadata_sha256": sha_file(meta_path)})
        absent = sorted(k for k in REQUIRED_FIELDS if k not in meta or meta[k] is None)
        if absent:
            errors.append(f"{path}: missing required scientific metadata {absent}")
        model_source = meta.get("model_source")
        if not isinstance(model_source, dict) or not model_source.get("repo_id") or not model_source.get("revision"):
            errors.append(f"{path}: model repository/revision provenance missing")
        if meta.get("split") != split:
            errors.append(f"{path}: split is not {split}")
        run_id = meta.get("run_id")
        if not isinstance(run_id, str) or not run_id or run_id in seen_runs:
            errors.append(f"{path}: missing or duplicate run_id")
        seen_runs.add(run_id)
        task_ids, conditions = meta.get("task_ids"), meta.get("conditions")
        if (not isinstance(task_ids, list) or not task_ids or any(not isinstance(x, str) for x in task_ids)
                or len(set(task_ids)) != len(task_ids) or not isinstance(conditions, list) or not conditions
                or any(c not in CONDITIONS for c in conditions) or len(set(conditions)) != len(conditions)):
            errors.append(f"{path}: invalid task/condition roster")
            continue
        for c in conditions:
            for task in task_ids:
                key = (task, c)
                if key in declared:
                    errors.append(f"Duplicate task-condition {key}: {declared[key]} and {path}")
                declared[key] = str(path)
        if "C" in conditions:
            c_hash = meta.get("c_instruction_sha256")
            if not isinstance(c_hash, str) or len(c_hash) != 64:
                errors.append(f"{path}: C requires a nonempty SHA256 instruction identity")
            else:
                c_hashes.add(c_hash)
        vendor = meta.get("vendor_file_hashes", {})
        if not isinstance(vendor, dict) or any(not vendor.get(k) for k in PROMPT_FILES):
            errors.append(f"{path}: original prompts/examples/history formatter hashes missing")
        if meta.get("max_attempts") != 3 or meta.get("max_actions") != 30:
            errors.append(f"{path}: course action/retry budgets differ from 3 x 30")
        canonical = canonical_metadata(meta)
        if reference is None:
            reference = canonical
        else:
            changed = sorted(k for k in set(reference) | set(canonical)
                             if reference.get(k) != canonical.get(k) or (k in reference) != (k in canonical))
            if changed:
                errors.append(f"{path}: incompatible scientific metadata {changed}")
        source = path / "source/run_experiment.py"
        if source.is_file():
            source_hash = sha_file(source)
            provenance[-1]["runner_snapshot_sha256"] = source_hash
            if source_hash != meta.get("runner_sha256"):
                errors.append(f"{path}: source snapshot does not match runner_sha256")
        else:
            warnings.append(f"{path}: runner snapshot unavailable; identity checked from metadata only")
        config_path = path / "environment_config.json"
        if config_path.is_file():
            config = json_file(config_path)
            provenance[-1]["environment_config_sha256"] = sha_file(config_path)
            if reference_config is None:
                reference_config = config
            elif config != reference_config:
                errors.append(f"{path}: environment_config differs")
        else:
            missing.append(f"{path}: actual environment configuration unavailable")
        manifest_paths = [Path(manifest_override)] if manifest_override else []
        if meta.get("manifest_path"):
            manifest_paths.append(Path(meta["manifest_path"]))
        manifest_paths.append(Path(__file__).resolve().parents[1] / "manifests/splits.json")
        manifest_path = next((p for p in manifest_paths if p.is_file()), None)
        if manifest_path:
            manifest_hash = sha_file(manifest_path)
            if manifest_hash != meta.get("manifest_sha256"):
                errors.append(f"{path}: available manifest does not match recorded hash: {manifest_path}")
            manifest = json_file(manifest_path)
            entries = manifest.get(split)
            if not isinstance(entries, list):
                errors.append(f"{manifest_path}: requested split missing")
            else:
                ids = [e.get("task_id") if isinstance(e, dict) else e for e in entries]
                if any(not isinstance(t, str) for t in ids) or len(set(ids)) != len(ids):
                    errors.append(f"{manifest_path}: invalid or duplicate task IDs")
                else:
                    roster = set(ids)
                    if expected is not None and roster != expected:
                        errors.append("Frozen manifest rosters differ")
                    expected = roster
                    expected_order = ids
                    if not set(task_ids).issubset(roster):
                        errors.append(f"{path}: declared tasks outside frozen {split} roster")
                    if len(roster) != (10 if split == "dev" else 30):
                        errors.append(f"{manifest_path}: expected 10 dev or 30 eval tasks")
                    provenance[-1]["verified_manifest_path"] = str(manifest_path)
        summary_path = path / "run_summary.json"
        raw_resource = json_file(summary_path) if summary_path.is_file() else {}
        if summary_path.is_file():
            provenance[-1]["run_summary_sha256"] = sha_file(summary_path)
        if raw_resource and raw_resource.get("run_id") != run_id:
            errors.append(f"{path}: run_summary.run_id does not match metadata")
        for session in raw_resource.get("sessions", []):
            sid = session.get("session_id")
            if not sid or sid in sessions:
                errors.append(f"{path}: missing or duplicate GPU session_id")
            sessions.add(sid)
        resources.append(raw_resource)
    if len(c_hashes) > 1:
        errors.append("C-containing runs use different instruction hashes")
    if expected is None:
        missing.append("Frozen split manifest unavailable; cannot verify full intended task roster")
    return dict(errors=errors, warnings=warnings, partial_reasons=missing,
                metadata=metadata, resources=resources, provenance=provenance,
                expected=expected, expected_order=expected_order, declared=declared,
                compatibility_reference=reference)


def analyze(paths, split, manifest_override=None):
    validation = validate_inputs(paths, split, manifest_override)
    report = {"schema_version": 1, "created_at_utc": datetime.now(timezone.utc).isoformat(),
              "split": split, "status": "invalid" if validation["errors"] else "partial",
              "formal_comparison_allowed": False, "errors": validation["errors"],
              "warnings": validation["warnings"], "partial_reasons": validation["partial_reasons"],
              "provenance": validation["provenance"], "conditions": [], "comparisons": [],
              "per_task": [], "run_resources": [],
              "manifest_sha256": (validation["compatibility_reference"] or {}).get("manifest_sha256"),
              "manifest_task_order": validation["expected_order"],
              "inference_note": "Exploratory course-scale task-paired evidence. Intervals assume exchangeable tasks; "
              "related layouts/tasks and a single model/seed limit interpretation. No broad representativeness or equivalence claim.",
              "method": {"unit": "task", "primary": "C-B final success", "secondary": ["B-A", "C-A"],
                         "wilson": "95%, no continuity correction", "bootstrap_seed": SEED,
                         "bootstrap_resamples": RESAMPLES, "p_value": "two-sided exact McNemar",
                         "multiplicity_family": ["C-B", "B-A", "C-A"], "adjustment": "Holm",
                         "python_version": sys.version, "script_sha256": sha_file(__file__),
                         "summary_helper_sha256": sha_file(Path(__file__).with_name("summarize.py"))}}
    plan = Path(__file__).resolve().parents[1] / "notes/analysis_plan.md"
    report["method"]["analysis_plan_sha256"] = sha_file(plan) if plan.is_file() else None
    if report["errors"]:
        return report
    all_rows, measured_resources = [], []
    for path, raw_resource in zip(paths, validation["resources"]):
        run = summarize_run(path)
        if run["unexpected_results"]:
            report["errors"].append(f"{path}: unexpected result files not declared in metadata")
        if any(row["status"] == "duplicate" for row in run["per_task"]):
            report["errors"].append(f"{path}: duplicate result records for the same task-condition")
        report["warnings"].extend(run["issues"])
        all_rows.extend(run["per_task"])
        resource = dict(run["resources"], run=str(path), run_id=run["run_id"],
                        gpu_names=sorted({s.get("gpu_name", "unknown") for s in raw_resource.get("sessions", [])}))
        measured_resources.append(resource)
        source_hashes = []
        for result_path in sorted((path / "tasks").rglob("result.json")):
            source_hashes.append({"path": str(result_path.relative_to(path)), "sha256": sha_file(result_path)})
        next(p for p in report["provenance"] if p["run"] == str(path))["result_files"] = source_hashes
    if report["errors"]:
        report["status"] = "invalid"
        return report
    observed_roster = {task for task, _ in validation["declared"]}
    expected = validation["expected"] or observed_roster
    report["expected_task_ids"] = sorted(expected)
    report["expected_tasks"] = len(expected)
    rows_by_key = {(r["task_id"], r["condition"]): r for r in all_rows}
    if len(rows_by_key) != len(all_rows):
        report["errors"].append("Duplicate observed task-condition rows")
        report["status"] = "invalid"
        return report
    for c in CONDITIONS:
        for task_id in sorted(expected):
            if (task_id, c) not in rows_by_key:
                row = {"run": None, "run_id": None, "split": split, "condition": c,
                       "task_id": task_id, "status": "not_declared", "issue": "No supplied run covers this task-condition",
                       "first_attempt_success": None, "success": None, "attempts": None,
                       "result_path": None, "cost_source": None, **{field: None for field in COST_FIELDS}}
                all_rows.append(row)
                rows_by_key[(task_id, c)] = row
    complete_maps = {}
    for c in CONDITIONS:
        subset = [r for r in all_rows if r["condition"] == c]
        complete = [r for r in subset if r["status"] == "complete"]
        complete_maps[c] = {r["task_id"]: r for r in complete}
        condition_full = set(complete_maps[c]) == expected and validation["expected"] is not None
        scope = "full_frozen_split" if condition_full else "observed_complete_tasks_only; not full-split inference"
        failures = sorted(r["task_id"] for r in complete if not r["first_attempt_success"])
        cost = {}
        for field in COST_FIELDS:
            known = [r[field] for r in subset if r[field] is not None]
            cost[field] = {"observed_total": sum(known) if known else None,
                           "known_tasks": len(known), "expected_tasks": len(expected),
                           "complete": condition_full and len(known) == len(expected)}
        report["conditions"].append({
            "condition": c, "complete": condition_full, "expected_tasks": len(expected),
            "complete_tasks": len(complete), "missing_or_invalid_task_ids": sorted(expected - set(complete_maps[c])),
            "S1": proportion(sum(r["first_attempt_success"] for r in complete), len(complete), scope),
            "S3": proportion(sum(r["success"] for r in complete), len(complete), scope),
            "recovery": proportion(sum(r["success"] and not r["first_attempt_success"] for r in complete), len(failures), scope),
            "initial_failure_task_ids": failures, "cost": cost,
        })
        if not condition_full:
            report["partial_reasons"].append(f"{c}: incomplete frozen task set ({len(complete)}/{len(expected)})")
    formal = not report["partial_reasons"] and all(g["complete"] for g in report["conditions"])
    report["formal_comparison_allowed"] = formal
    report["status"] = "complete" if formal else "partial"
    for first, second in CONTRASTS:
        common = sorted(set(complete_maps[first]) & set(complete_maps[second]))
        diffs = [int(complete_maps[first][t]["success"]) - int(complete_maps[second][t]["success"]) for t in common]
        b, c = diffs.count(1), diffs.count(-1)
        both = sum(complete_maps[first][t]["success"] and complete_maps[second][t]["success"] for t in common)
        first_fail = {t for t in common if not complete_maps[first][t]["first_attempt_success"]}
        second_fail = {t for t in common if not complete_maps[second][t]["first_attempt_success"]}
        contrast = {"contrast": f"{first}-{second}", "role": "primary" if (first, second) == ("C", "B") else "secondary",
                    "status": "complete" if formal else "partial_descriptive_only",
                    "N": len(common), "paired_task_ids": common, "first_only_success": b,
                    "second_only_success": c, "both_success": both,
                    "neither_success": len(common) - both - b - c,
                    "paired_risk_difference": sum(diffs) / len(diffs) if diffs else None,
                    "bootstrap": paired_bootstrap(diffs) if formal and (first, second) == ("C", "B") else None,
                    "exact_mcnemar_p": exact_mcnemar(b, c) if formal else None,
                    "holm_p": None, "initial_failure_sets_equal": first_fail == second_fail if formal else None,
                    "note": "Recovery rates are not a paired contrast when their initial-failure sets differ. "
                    "Partial pair counts describe the available intersection only and are not the prespecified full-split estimate."}
        report["comparisons"].append(contrast)
    if formal:
        corrected = holm({c["contrast"]: c["exact_mcnemar_p"] for c in report["comparisons"]})
        for contrast in report["comparisons"]:
            contrast["holm_p"] = corrected[contrast["contrast"]]
    known_times = [r["gpu_resident_seconds"] for r in measured_resources if r["gpu_resident_seconds"] is not None]
    full_cost = all(r["gpu_residency_complete"] for r in measured_resources)
    report["resources"] = {
        "unique_runs": len(measured_resources), "runs_with_measured_residency": len(known_times),
        "observed_gpu_resident_seconds": sum(known_times) if known_times else None,
        "observed_gpu_card_hours": sum(known_times) / 3600 if known_times else None,
        "complete": full_cost, "is_lower_bound": not full_cost,
        "note": "Single-GPU run residency summed once per unique run; inference seconds are NOT added. "
                "Shared run/load overhead is not attributed to conditions. This selected-run subtotal excludes any unlisted pilots/setup."}
    report["per_task"] = sorted(all_rows, key=lambda r: (r["task_id"], r["condition"]))
    report["run_resources"] = measured_resources
    return report


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def save_report(report, output):
    output.mkdir(parents=True, exist_ok=True)
    (output / "analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    metrics = []
    for group in report["conditions"]:
        row = {k: group[k] for k in ("condition", "complete", "expected_tasks", "complete_tasks")}
        for key in ("S1", "S3", "recovery"):
            for part in ("n", "N", "rate", "scope"):
                row[f"{key}_{part}"] = group[key][part]
            row[f"{key}_wilson_lower"], row[f"{key}_wilson_upper"] = group[key]["wilson_95_ci"]
        for key in COST_FIELDS:
            row[key] = group["cost"][key]["observed_total"]
            row[key + "_known_tasks"] = group["cost"][key]["known_tasks"]
            row[key + "_complete"] = group["cost"][key]["complete"]
        metrics.append(row)
    write_csv(output / "condition_metrics.csv", metrics, list(metrics[0]) if metrics else ["condition", "complete"])
    contrasts = []
    for contrast in report["comparisons"]:
        row = {k: v for k, v in contrast.items() if k not in ("paired_task_ids", "bootstrap")}
        bounds = contrast["bootstrap"]["ci_95"] if contrast["bootstrap"] else [None, None]
        row["paired_bootstrap_lower"], row["paired_bootstrap_upper"] = bounds
        contrasts.append(row)
    write_csv(output / "paired_comparisons.csv", contrasts, list(contrasts[0]) if contrasts else ["contrast", "status"])
    task_fields = ["task_id", "condition", "run", "status", "first_attempt_success", "success", "attempts", "issue", *COST_FIELDS]
    write_csv(output / "per_task.csv", report["per_task"], task_fields)
    resource_fields = ["run", "run_id", "gpu_resident_seconds", "gpu_resident_hours", "gpu_residency_complete",
                       "gpu_resident_seconds_is_lower_bound", "peak_gpu_memory_bytes", "source"]
    write_csv(output / "run_resources.csv", report["run_resources"], resource_fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", required=True, type=Path)
    parser.add_argument("--split", choices=("dev", "eval"), required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, help="Optional frozen manifest for relocated run copies")
    args = parser.parse_args()
    paths = [p.resolve(strict=True) for p in args.runs]
    if args.manifest and not args.manifest.is_file():
        parser.error("Explicit --manifest file does not exist")
    if len(set(paths)) != len(paths):
        parser.error("The same run directory was supplied more than once")
    output = args.output.resolve()
    if any(output.is_relative_to(p) for p in paths):
        parser.error("Analysis output must be outside input run directories")
    try:
        report = analyze(paths, args.split, args.manifest)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.exit(1, f"Input validation failed: {exc}\n")
    save_report(report, output)
    print(json.dumps({"status": report["status"], "formal_comparison_allowed": report["formal_comparison_allowed"],
                      "errors": report["errors"], "partial_reasons": report["partial_reasons"],
                      "output": str(output)}, ensure_ascii=False))
    raise SystemExit({"invalid": 1, "partial": 2, "complete": 0}[report["status"]])


if __name__ == "__main__":
    main()
