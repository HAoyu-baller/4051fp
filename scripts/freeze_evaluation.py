#!/usr/bin/env python3
"""Freeze the evaluated intervention before held-out execution; later verify it."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "manifests/evaluation_freeze.json"
FILES = [
    "scripts/run_experiment.py", "scripts/run_eval_shard.sh", "scripts/freeze_evaluation.py",
    "scripts/analyze_comparison.py", "scripts/summarize.py", "scripts/audit_run.py", "scripts/audit_suite.py",
    "manifests/model.json", "manifests/splits_final.json", "manifests/data_sources_legacy.json",
    "manifests/provenance_correction.json", "prompts/reflection_c_final.txt", "notes/analysis_plan.md",
    "notes/c_design_decision.md", "vendor/reflexion/SOURCE.json",
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(relative):
    return json.loads((ROOT / relative).read_text())


def create():
    if TARGET.exists():
        raise FileExistsError("Freeze already exists; do not rewrite a preregistration")
    for path in (ROOT / "runs").glob("*/metadata.json"):
        if json.loads(path.read_text()).get("split") == "eval":
            raise RuntimeError(f"Held-out execution already initialized: {path}")
    analysis = read("outputs/dev-analysis/analysis.json")
    if not analysis.get("formal_comparison_allowed") or analysis.get("errors"):
        raise RuntimeError("Complete compatible development comparison is required")
    audit = read("outputs/audits/dev-abc-suite.json")
    if audit.get("status") != "pass" or not audit.get("actual_first_attempt_pairing_verified"):
        raise RuntimeError("Development execution audit is incomplete or failed")
    legacy, final_manifest = read("manifests/splits_legacy.json"), read("manifests/splits_final.json")
    for split in ("dev", "eval"):
        if legacy[split] != final_manifest[split]:
            raise RuntimeError("Final source correction must not alter any task entry")
    if read("logs/command_compatibility_legacy.json").get("passed") is not True:
        raise RuntimeError("Legacy command compatibility check did not pass")
    instruction = (ROOT / "prompts/reflection_c_v1.txt").read_bytes()
    final_prompt = ROOT / "prompts/reflection_c_final.txt"
    with final_prompt.open("xb") as stream:
        stream.write(instruction)
    from run_experiment import verify_vendor
    vendor_hashes = verify_vendor()
    hashes = {name: sha(ROOT / name) for name in FILES}
    meta = read("runs/dev-c-v1-shard0/metadata.json")
    if meta["runner_sha256"] != hashes["scripts/run_experiment.py"]:
        raise RuntimeError("Runner changed since development")
    if meta["c_instruction_sha256"] != sha(final_prompt):
        raise RuntimeError("Final instruction differs from the tested candidate")
    settings = {k: meta[k] for k in ["model_source", "packages", "seed", "seed_rule", "context_limit",
                "action_max_tokens", "reflection_max_tokens", "max_attempts", "max_actions", "do_sample",
                "dtype", "attention", "action_backend", "action_assistant_prefill", "reflection_backend",
                "task_shards", "task_shard_rule"]}
    record = {
        "schema_version": 1, "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "One final C instruction selected using development data only, before held-out model execution",
        "selection_rule": "Retain the valid single candidate independent of development score, as recorded before its run",
        "development_observation": {"tasks": 10, "first_attempt_success": {"A": 2, "B": 2, "C": 2},
                                    "final_success": {"A": 2, "B": 4, "C": 3}},
        "development_evidence": {
            "analysis_sha256": sha(ROOT / "outputs/dev-analysis/analysis.json"),
            "audit_sha256": sha(ROOT / "outputs/audits/dev-abc-suite.json"),
            "same_actual_first_attempts_verified": True,
        },
        "expected_eval_tasks": 30, "conditions": ["A", "B", "C"],
        "eval_task_ids": [x["task_id"] for x in final_manifest["eval"]],
        "settings": settings, "file_sha256": hashes, "vendor_file_sha256": vendor_hashes,
        "source_correction_changes_task_inputs": False,
        "hardware": "One RTX 5090 per shard; two disjoint shards; count both card-hours",
    }
    with TARGET.open("x") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return record


def check():
    record = json.loads(TARGET.read_text())
    changed = [p for p, value in record["file_sha256"].items() if not (ROOT / p).is_file() or sha(ROOT / p) != value]
    from run_experiment import verify_vendor
    if verify_vendor() != record["vendor_file_sha256"]:
        changed.append("vendor/reflexion content")
    if changed:
        raise RuntimeError(f"Frozen inputs changed: {changed}")
    print(json.dumps({"freeze_valid": True, "frozen_at_utc": record["frozen_at_utc"],
                      "freeze_sha256": sha(TARGET), "expected_eval_tasks": record["expected_eval_tasks"]}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--create", action="store_true")
    group.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.create:
        create()
    check()


if __name__ == "__main__":
    main()
