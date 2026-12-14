# Reflection in ALFWorld: code and experimental results

[中文项目总结](docs/PROJECT_SUMMARY_ZH.md) · [Reproduction](docs/REPRODUCING.md) · [Source attribution](THIRD_PARTY_NOTICES.md)

**New:** [Exploratory D/E ablation with complete records and analysis](ablation/README.md) (14 December 2026). The original A/B/C evaluation below remains the frozen primary study.

This repository contains a completed AIAA4051 Project 3 study of inference-time reflection. A fixed **Qwen2.5-7B-Instruct** agent performs text-based household tasks in ALFWorld. We compare retries without reflection, original Reflexion, and one revised reflection instruction. **There is no model training or fine-tuning.**

The project reuses [Reflexion](https://github.com/noahshinn/reflexion) and adds local-model execution, controlled experiment management, logging, analysis, and a recorded trajectory viewer. It does not claim to introduce the Reflexion algorithm. Reports and posters are intentionally excluded.

## Experiment

| Condition | Retry behavior |
|---|---|
| A — No reflection | Reset the task and retry without memory of earlier attempts. |
| B — Original Reflexion | Use the original reflection instruction, examples, and text-memory mechanism. |
| C — Revised instruction | Replace only the reflection instruction with **Evidence / Failure / Plan**. |

The task, model, action prompt, examples, greedy decoding, seeds, reset procedure, and budgets are shared. Each task allows up to **3 attempts × 30 actual environment steps**. Success is determined by the environment's `won` signal. Physical state resets between attempts; B/C preserve reflection text. No memory crosses tasks.

There are **10 development tasks and 30 held-out tasks**. One C candidate was retained under a prewritten rule even though it scored below B on development. The method was frozen before held-out evaluation on 23 November 2026. This is one completed study with diagnostic, development, and evaluation runs, not ten independent replications.

## Results

| Condition | First attempt | Within three attempts | Recovery among initial failures |
|---|---:|---:|---:|
| A | 5/30 (16.7%) | 5/30 (16.7%) | 0/25 |
| B | 5/30 (16.7%) | 12/30 (40.0%) | 7/25 |
| C | 5/30 (16.7%) | 14/30 (46.7%) | 9/25 |

**C minus B: +6.7 percentage points**, paired task bootstrap 95% CI **[-13.3, +26.7]**, exact McNemar **p = 0.7266**. The observed count favors C, but its superiority is not established. Reflection improves recovery relative to the specified deterministic, memory-free control; the study does not compare against stochastic restarts or establish performance on physical robots.

![Held-out success with Wilson 95% intervals](outputs/eval-figures/figure1_success.png)

All 90 held-out task-condition records completed, totaling 230 attempts, 5,829 environment steps, and 5,919 model calls. The same 25 tasks failed initially in all conditions. Development final success was A 2/10, B 4/10, C 3/10 and is not pooled with held-out results.

| Measured held-out cost | A | B | C |
|---|---:|---:|---:|
| Model calls | 2,090 | 1,956 | 1,873 |
| Input tokens | 4,188,359 | 4,352,391 | 3,942,966 |
| Output tokens | 46,258 | 52,543 | 43,581 |

The two evaluation shards consumed **1.541 RTX 5090 card-hours**; all ten logged runs, including diagnostics, development, and model loading, consumed **2.435 card-hours**. These are measured totals on that hardware, not A6000 equivalents. C's lower token totals are descriptive for this workload, not a general efficiency guarantee.

## Explore the completed work

- Open [the offline replay](demo/replay.html) locally in a browser. It displays all 90 evaluation records, including failures. GitHub's file view does not execute HTML; download or clone first.
- Read [the case analysis](notes/eval_case_analysis.md): eight consecutive-attempt pairs across seven tasks. A successful retry can follow an incorrect explanation; useful advice can also go unexecuted.
- Inspect [task-level results](outputs/eval-analysis/per_task.csv), [paired comparisons](outputs/eval-analysis/paired_comparisons.csv), and [the full resource ledger](outputs/summary/resources.csv).
- Inspect [the frozen protocol](manifests/evaluation_freeze.json), [task roster](manifests/splits_final.json), and [exact C instruction](prompts/reflection_c_final.txt).

## Repository map

```text
scripts/       Experiment runner, audits, analysis, figures, input restoration
tests/         Runner and replay contract tests; optional tokenizer check
vendor/        Pinned Reflexion source and its original MIT license
manifests/     Model revision, task IDs, seeds, data sources, frozen protocol
prompts/       The single C candidate and its identical frozen instruction
outputs/       Completed statistics, scientific figures, trajectories and audits
notes/         Analysis plan, development decisions and behavioral case evidence
demo/          Standalone recorded replay of all 90 held-out records
logs/          CPU training tutorial and environment compatibility check
artifacts/     All 10 original runs in runs.tar.gz, with SHA-256 manifests
docs/          Chinese summary, reproduction guide and export provenance
```

The archive contains all 582 original run files, including 152 event logs: 90 held-out, 30 corrected development, and 32 diagnostic task-condition records. Diagnostic accuracy is excluded from formal comparisons, but its compute remains in the ledger. Compression preserves file contents and hashes.

## Verify and reproduce without a GPU

Run these commands from this directory on Linux/macOS (or Windows WSL), using Python 3.10 or newer. Node.js is optional for one replay navigation test; that test is skipped when Node is absent.

```sh
python3 scripts/freeze_evaluation.py --check
python3 -m unittest discover -s tests -p 'test_*.py' -v

# Verify the compressed records, then restore runs/.
(cd artifacts && shasum -a 256 -c runs.tar.gz.sha256)
tar -xzf artifacts/runs.tar.gz

python3 scripts/audit_suite.py \
  --runs runs/eval-final-shard0 runs/eval-final-shard1 \
  --manifest manifests/splits_final.json --split eval \
  --output reproduced/audit.json

python3 scripts/analyze_comparison.py \
  --runs runs/eval-final-shard0 runs/eval-final-shard1 \
  --manifest manifests/splits_final.json --split eval \
  --output reproduced/eval-analysis
```

These commands verify and reanalyze existing records. They do not call the model. Historical filesystem paths in immutable logs and manifests describe the original execution environment; the commands above use the local checkout. The original frozen launcher is kept for hash verification only; use the [portable reproduction instructions](docs/REPRODUCING.md) for new inference runs.

## Scope and attribution

This is a small, single-model comparison. C bundles evidence constraints, structure, brevity, reset reminders, and command-form guidance. B reached the shared 256-token reflection cap in 45/47 reflections, while C reached it in 0/43. The experiment does not isolate these components. Selected cases are explanatory examples, not frequency estimates or blinded human ratings.

Codex assisted with implementation, debugging, auditing, analysis, and documentation. Upstream Reflexion files retain their original MIT license; see [source attribution and licensing scope](THIRD_PARTY_NOTICES.md). Model weights, datasets, private connection instructions, course files, reports and posters are not included.
