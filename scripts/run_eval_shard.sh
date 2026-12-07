#!/usr/bin/env bash
# Launch one frozen evaluation shard. Physical GPU selection is external.
# CUDA_VISIBLE_DEVICES=0 bash scripts/run_eval_shard.sh 0
# CUDA_VISIBLE_DEVICES=1 bash scripts/run_eval_shard.sh 1
set -u
if [ "$#" -ne 1 ]; then
  printf 'Usage: CUDA_VISIBLE_DEVICES=<one GPU> bash %s <0|1>\n' "$0" >&2
  exit 2
fi
case "$1" in 0|1) shard="$1" ;; *) printf 'Shard must be 0 or 1.\n' >&2; exit 2 ;; esac
if [ -z "${CUDA_VISIBLE_DEVICES:-}" ] || [[ "$CUDA_VISIBLE_DEVICES" == *,* ]]; then
  printf 'Set CUDA_VISIBLE_DEVICES to exactly one GPU before launching.\n' >&2
  exit 2
fi
cd /home/ruan/4051fp || exit 1
source ./env.sh
python scripts/freeze_evaluation.py --check || exit 1
run_dir="runs/eval-final-shard${shard}"
summary_dir="outputs/eval-final-shard${shard}"
audit_file="outputs/audits/eval-final-shard${shard}.json"
if [ ! -f prompts/reflection_c_final.txt ] || [ ! -f manifests/splits_final.json ]; then
  printf 'Freeze reflection_c_final.txt and splits_final.json before evaluation.\n' >&2
  exit 2
fi
if [ -e "$run_dir/metadata.json" ]; then
  printf 'Run already initialized; do not overwrite it. Resume explicitly with matching frozen arguments.\n' >&2
  exit 2
fi
mkdir -p "$run_dir/source"
cp scripts/run_experiment.py prompts/reflection_c_final.txt manifests/splits_final.json "$run_dir/source/" || exit 1
python scripts/run_experiment.py \
  --model models/Qwen2.5-7B-Instruct \
  --data-root data-legacy --splits manifests/splits_final.json --split eval \
  --conditions A B C --task-shards 2 --task-shard-index "$shard" \
  --reflection-instruction prompts/reflection_c_final.txt \
  --output "$run_dir" --gpu-budget-hours 6 --context-limit 8192 --seed 4051
run_exit=$?
python scripts/summarize.py --runs-dir "$run_dir" --output-dir "$summary_dir"
summary_exit=$?
python scripts/audit_run.py --run-dir "$run_dir" --output "$audit_file"
audit_exit=$?
printf 'shard=%s run_exit=%s summary_exit=%s audit_exit=%s\n' "$shard" "$run_exit" "$summary_exit" "$audit_exit"
if [ "$run_exit" -ne 0 ]; then exit "$run_exit"; fi
if [ "$summary_exit" -ne 0 ]; then exit "$summary_exit"; fi
exit "$audit_exit"
