# P3 analysis plan

This plan is written before inspecting held-out outcomes. Development results may
have informed the reflection instruction, so development analyses are exploratory.
The statistical unit is one fixed task, never an action, attempt, or repeated run.
No held-out outcome is used to choose a method, task, threshold, or analysis.

## Inclusion and compatibility

The analyst supplies an explicit list of run directories and selects either `dev`
or `eval`. Directory discovery and outcome-driven run selection are not allowed.
The expected frozen split contains 10 development or 30 evaluation tasks. Two
evaluation runs covering disjoint 15-task shards may be combined. Separate A/B and
C runs may be combined only when their experimental configuration is compatible.

Reject duplicate `(task_id, condition)` keys, including two runs declaring the
same key even if one lacks a final result. Do not silently choose a preferred
rerun or treat reruns as independent observations. Reject different split,
manifest/model provenance, runner code, action/reflection backend, original
prompt/example/history-formatter hashes, decoding, seeds, budgets, package
versions, or environment settings. Runtime paths, timestamps, selected task IDs,
conditions, output directories, and session identifiers are administrative.
The C instruction hash may differ from the null A/B value, but all C-containing
runs must use the same nonempty instruction hash. All other scientific metadata
must agree. Actual source snapshots and configuration files, when present, are
checked against their recorded identity or against each other.

Use the frozen manifest to verify the complete split roster. An unavailable
manifest, missing/invalid result, missing condition, unequal task sets, or a
subset smaller than the full split makes the analysis partial. Retain missing
rows; do not relabel them as failures or replace the intended sample with a
complete-case intersection. Partial analyses may report observed counts and
explicitly labeled descriptive pair counts, but no paired confidence interval,
McNemar p-value, or formal superiority statement. Full A/B/C inference requires
all three conditions on the same complete frozen task set. Outcome completeness
and resource-accounting completeness are separate checks.

## Outcomes and effect estimates

For each condition report first-attempt success `S1/N`, success by attempt three
`S3/N`, and recovery `(S3-S1)/(N-S1)`, with their integer numerators and
denominators and actual first-failure task IDs. Recovery is undefined when the
initial-failure denominator is zero. Report a 95% Wilson interval without
continuity correction for each observed proportion. For partial data these
intervals are explicitly conditional descriptions of observed completed tasks,
not inferences for the frozen full split. Distinct initial-failure sets preclude
a paired interpretation of condition-level recovery rates.

The primary contrast is final-success risk difference **C minus B**, defined as
the mean within-task binary difference. Resample whole task pairs with replacement
using `random.Random(4051)`, 20,000 bootstrap samples, and the 2.5th/97.5th
percentiles (linear interpolation between sorted bootstrap values). Preserve
pairing; do not independently resample conditions. The percentile interval is an
approximate small-sample interval. If all observed differences are identical,
report the resulting degenerate interval with an explicit warning that it does
not establish population certainty or equivalence.

Report the matched 2-by-2 final-outcome counts. Use the exact, two-sided McNemar
test: for `b` tasks where the first condition alone succeeds and `c` where the
second alone succeeds, condition on `m=b+c` and evaluate
`min(1, 2 * P[Binomial(m, 0.5) <= min(b,c)])`. If `m=0`, set `p=1` and state that
there are no discordant tasks; this is not proof of equivalence.

Secondary contrasts are B minus A and C minus A. Report paired descriptive risk
differences and discordant counts. When the full three-condition comparison is
available, also report their exact McNemar p-values and Holm-adjusted p-values
for the prespecified family `{C-B, B-A, C-A}`. Keep the unadjusted values visible
and do not select a favorable contrast after viewing results. The C-B bootstrap
interval is a pointwise 95% interval, not a simultaneous family-adjusted interval.
Do not use independent-proportion tests or treat attempts as extra sample size.

## Costs, scope, and interpretation

Per-condition costs sum actual task-level model calls, input/output tokens, and
inference seconds, including reflection and prior interrupted computation.
Unknown measurements remain unknown; observed lower bounds and coverage are
explicit. Do not substitute zero for unknown generation tokens.

GPU card-hours sum each unique run's measured residency exactly once, including
each run's recorded sessions. Do not add per-task inference seconds to residency
or multiply residency by the number of conditions. Duplicate run IDs or repeated
session IDs across input runs are rejected. A historical unfinalized session
makes the measured total a lower bound. Model-load overhead belongs to the run,
so shared run residency is not allocated to conditions without measurements.
The selected-run total is not automatically the complete project budget: other
pilots, setup runs, and abandoned experiments must remain in the project ledger.

All numerical analyses are exploratory course-scale evidence. Ten development
and thirty evaluation tasks, one model, and one configured seed provide limited
precision. Neither Wilson nor bootstrap intervals capture all task dependence,
model/seed variability, or domain shift. Closely related tasks can share layouts
or objects. A task bootstrap assumes exchangeable task units and may understate
uncertainty if they are strongly dependent. Do not generalize to full ALFWorld,
real robots, or all language models. Non-significance is not evidence of no effect.
No figures are generated by this script.

## Reproducibility

Write JSON and CSV containing input paths, input hashes, configuration checks,
missing-task lists, denominators, paired counts, seed/resample count, Python
version, analysis-script hash, and this plan's hash. The implementation uses only
the Python standard library and local project helpers. Preserve the plan before
held-out runs; any subsequent change needs a dated explanation.

Method checks used primary software documentation for
[exact McNemar](https://www.statsmodels.org/stable/generated/statsmodels.stats.contingency_tables.mcnemar.html),
[Wilson intervals](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats._result_classes.BinomTestResult.proportion_ci.html),
and [paired bootstrap sampling](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html).
