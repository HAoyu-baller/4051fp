# Reproducing the existing study

## Inspect the saved results

No GPU or ML dependency is needed for the freeze check, standard-library audits, or statistical analysis. Use Python 3.10 or newer on Linux/macOS or Windows WSL; the runner imported by the freeze check uses `fcntl`. Node.js is optional for the replay navigation unit test. The repository README gives the commands. Extract `artifacts/runs.tar.gz` once to restore all original `runs/` paths. The expected source-file hashes are in `artifacts/runs_files.json`.

All original experiment files are unchanged. Paths in their metadata are historical provenance, not instructions to access a private server. The original `scripts/run_eval_shard.sh` is frozen evidence and has a machine-specific deployment path; it is not the portable launch entry point.

Use `reproduced/` for regenerated outputs so the archived outputs stay intact. A regenerated analysis JSON can differ in timestamp, local paths, and Python version while its numerical results remain identical.

## New inference on another Linux CUDA machine

New inference is optional. It is not needed to examine the completed project. The original stack was Python 3.10.21, torch 2.7.1+cu128, Transformers 4.51.3, ALFWorld 0.4.2, and TextWorld 1.7.0. Each BF16 7B model ran on one RTX 5090; two processes handled disjoint task shards.

```sh
python3.10 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -r requirements-project.txt
export PYTHONNOUSERSITE=1
export TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=4

python scripts/restore_fixed_inputs.py --restore-data --restore-model
python scripts/freeze_evaluation.py --check
python scripts/check_environment_commands.py --data-root data-legacy \
  --expected-command put --output reproduced/compatibility.json
```

Restoration downloads the recorded Qwen revision and official release 0.2.2 prepared games, verifies archive and task-input hashes, and does not alter manifests. The ALFWorld runtime remains 0.4.2. This pairing preserves the command grammar in the reused demonstrations. Using newer prepared games silently would change the experiment.

Choose available GPUs, then run one command per shard in separate terminals. Below is shard 0; change both shard index and output name for shard 1. Never overwrite the original completed runs.

```sh
mkdir -p runs/replication-shard0/source
cp scripts/run_experiment.py prompts/reflection_c_final.txt manifests/splits_final.json runs/replication-shard0/source/

CUDA_VISIBLE_DEVICES=0 python scripts/run_experiment.py \
  --model models/Qwen2.5-7B-Instruct --data-root data-legacy \
  --splits manifests/splits_final.json --split eval --conditions A B C \
  --task-shards 2 --task-shard-index 0 \
  --reflection-instruction prompts/reflection_c_final.txt \
  --output runs/replication-shard0 --gpu-budget-hours 6 \
  --context-limit 8192 --seed 4051
```

The runner defaults to the recorded 128/256 action/reflection token limits and 3 × 30 interaction budget. `--gpu-budget-hours` is a per-invocation stopping budget, not the measured cost or a project-wide cap. `--resume` validates configuration and resumes committed attempts; never run two processes into the same directory.

A fresh-machine inference run was not performed during this export. Hardware differences can affect reproducibility; treat a new run as a replication rather than adding it to the original 30-task estimate.

## Figures and recorded replay

The original artifact environment used NumPy 1.26.4 and Matplotlib 3.10.8. Install these only if regenerating figures. Analysis and audit scripts use the standard library.

```sh
python -m pip install numpy==1.26.4 matplotlib==3.10.8
python scripts/plot_results.py \
  --analysis reproduced/eval-analysis/analysis.json \
  --manifest manifests/splits_final.json --output reproduced/figures

python scripts/export_trajectories.py \
  --runs runs/eval-final-shard0 runs/eval-final-shard1 \
  --output reproduced/trajectories.json
python scripts/build_demo.py --input reproduced/trajectories.json \
  --output reproduced/replay.html \
  --expect-split eval --expect-tasks 30 --expect-conditions A B C

python scripts/summarize.py --runs-dir runs --output-dir reproduced/all-run-summary
```

`demo/replay.html` already contains the completed evaluation and works offline. It is a recorded replay, not live model inference. The resource summary uses all runs; only the two `eval-final` shards belong in the formal held-out comparison.
