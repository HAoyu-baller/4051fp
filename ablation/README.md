# Exploratory reflection ablation (14 December 2026)

The original [A/B/C study](../README.md) compared no reflection, original Reflexion, and a revised Evidence / Failure / Plan instruction. This post-hoc study uses the **same 30 held-out task IDs** to examine the content change and a soft 100-word request separately. The held-out results were already known before D/E were designed, so these are exploratory comparisons.

| Condition | Reflection instruction | Explicit 100-word request |
|---|---|---|
| B | Original Reflexion | No |
| D | Original Reflexion | Yes |
| E | C's other content instructions | No |
| C | C's full instruction | Yes |

The [ablation runner](scripts/run_experiment.py) is a copy of the original runner with only two additions. D inserts `Keep your entire response to at most 100 words.` immediately before the original examples marker. E uses [reflection_e.txt](prompts/reflection_e.txt), which removes only the word-count clause from [C's frozen prompt](../prompts/reflection_c_final.txt). The [B-to-D](prompts/b_to_d.diff) and [C-to-E](prompts/c_to_e.diff) diffs expose these changes. The 100-word request does not truncate responses. All reflection groups keep the 256-token generation cap, model weights, action prompt, examples, memory mechanism, decoding, task list, seeds, and task budgets.

## Completed results

| Condition | First success | Success within three attempts | Recovery after initial failure | Model calls | Input tokens | Output tokens |
|---|---:|---:|---:|---:|---:|---:|
| A | 5/30 | 5/30 | 0/25 | 2,090 | 4,188,359 | 46,258 |
| B | 5/30 | 12/30 | 7/25 | 1,956 | 4,352,391 | 52,543 |
| C | 5/30 | 14/30 | 9/25 | 1,873 | 3,942,966 | 43,581 |
| D | 5/30 | 12/30 | 7/25 | 1,845 | 3,860,493 | 42,843 |
| E | 5/30 | 14/30 | 9/25 | 1,847 | 3,953,724 | 43,821 |

| Paired contrast | Difference | Paired bootstrap 95% CI | Exact McNemar p | Holm p |
|---|---:|---:|---:|---:|
| D−B | 0.0 pp | [−20.0, +20.0] pp | 1.000 | 1.000 |
| E−B | +6.7 pp | [−13.3, +26.7] pp | 0.754 | 1.000 |
| C−D | +6.7 pp | [−10.0, +26.7] pp | 0.727 | 1.000 |
| C−E | 0.0 pp | [−16.7, +16.7] pp | 1.000 | 1.000 |

The four new contrasts use one exploratory Holm family. D and B each solved 12 tasks, but only eight successes overlap. E and C each solved 14, with 11 overlapping successes. None of the new success-rate contrasts establishes an advantage. D used 18.5% fewer output tokens than B in this workload. The task outcome can change how many actions and retries occur, so total token differences do not isolate reflection length as their sole cause.

There were 47 B reflections, 45 D, 43 E, and 43 C. The counts reaching the shared 256-token cap were 45, 0, 2, and 0, respectively. With whitespace-separated word counting, the counts over 100 words were 47, 6, 14, and 2. This word rule is descriptive; no word-length validator was used online.

## Task-paired token audit

The [event-level audit](scripts/audit_tokens.py) reads the original A/B/C and new D/E archives, checks each task's call totals against its recorded result, and exports [one row per task](outputs/per_task_tokens.csv), [one row per reflection](outputs/per_reflection.csv), and [full paired results](outputs/token_audit.json). E has **no 100-word instruction or word-count truncation**. Like B/C/D, it does have the shared `max_new_tokens=256` reflection cap. Its run metadata and every saved reflection call confirm that value.

| Condition | Reflections | Mean words | Median words | Mean reflection output tokens | Hit 256-token cap | Action output tokens | Reflection output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| B | 47 | 176.3 | 178 | 255.5 | 45/47 | 40,535 | 12,008 |
| C | 43 | 67.2 | 66 | 97.1 | 0/43 | 39,405 | 4,176 |
| D | 45 | 78.4 | 77 | 100.6 | 0/45 | 38,317 | 4,526 |
| E | 43 | 87.6 | 72 | 125.2 | 2/43 | 38,438 | 5,383 |

D and B share only 8 of their 12 successful task IDs: 4 are D-only and 4 B-only. E and C share 11 of their 14 successful task IDs: 3 are E-only and 3 C-only. The exact IDs are in `token_audit.json`. Thus equal aggregate success does not mean identical solved tasks.

For D−B, reflection output fell by 7,482 tokens across 30 tasks (−249.4 per task, task-paired bootstrap 95% CI [−295.3, −200.3]); action output fell by 2,218 (−73.9 per task, CI [−174.7, 18.4]). For E−C, reflection output rose by 1,207 tokens (+40.2 per task, CI [+10.4, +71.8]), while action output fell by 967 (−32.2 per task, CI [−152.9, +81.2]). Their combined output differed by only +240 tokens, explaining why the total output counts look similar. Their input counts are dominated by action prompts (E: 3,837,509 action input vs. 116,215 reflection input; C: 3,826,221 vs. 116,745), making total input counts still less informative about reflection length.

The cleaner prompt comparison uses the first reflection after the same initial failure on 25 paired task IDs. D−B was −151.5 output tokens per first reflection (95% CI [−160.1, −142.2]; exact sign-test p < .001). E−C was +12.4 (95% CI [−5.4, +29.6]; exact sign-test p = .541). The sign test evaluates the direction count, whereas the bootstrap interval estimates the mean task difference; these answer different questions. Later action outcomes can change the number and content of reflections, so the all-call differences are workload costs rather than a pure prompt effect. All 43 E reflections contain the three requested field labels, as do all 43 C reflections. This syntactic check does not establish factual correctness or semantic completeness. These post-hoc tests are exploratory. In particular, E is much shorter than the original B prompt despite lacking a 100-word request, but it is not established as shorter than C.

D and E each completed all 30 tasks with no run error. Their first attempts matched the corresponding original B task on initial state, seed, rendered action prompt, action sequence, feedback, and outcome for all 30 tasks. D used 0.419 and E 0.424 measured RTX 5090 card-hours. These new runs were launched directly on the held-out roster. A separate development smoke test and human reflection-quality annotations were not completed for this addendum, so no claim about diagnostic accuracy is made from the ablation.

## Data and reproduction

- [Raw D/E archive](results-DE-20261214.tar.gz) contains 60 complete task records, events, checkpoints, initial states, run metadata, GPU summaries, prompts, the exact runner, and launch logs. SHA-256: `0ceba236e4b470e64a4cab193a4debafb759507cf18a0f44323af0e8a957b8e9`.
- [manifest.json](manifest.json) records original and modified runner hashes, prompt hashes, the task-list hash, and GPU assignments. The original A/B/C raw archive remains under [artifacts](../artifacts/).
- [analysis.json](outputs/analysis.json) is regenerated from the saved records by `python3 ablation/scripts/analyze.py` using only Python's standard library. It checks all 150 task-condition outcomes and computes paired bootstrap intervals with 20,000 resamples and seed 4051, exact two-sided McNemar tests, and Holm correction.

The model was not trained or fine-tuned. The script is an **inference runner**. For a new run, extract the D/E archive, provide the original model weights and prepared games described in [REPRODUCING](../docs/REPRODUCING.md), and use a separate output directory. The historical frozen A/B/C data should remain intact.
