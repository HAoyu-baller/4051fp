# Condition C design decision

Date: 23 November 2026 (Asia/Shanghai). This decision follows the complete corrected development A/B runs and precedes any C run or held-out model execution.

## Evidence used

The only performance evidence used is `dev-ab-v2-shard0` and `dev-ab-v2-shard1`, the two disjoint halves of the original ten development tasks under the official compatible prepared games. A succeeds on 2/10 at both the first and final attempts. B succeeds on 2/10 at the first attempt and 4/10 by the third, recovering 2/8 initial failures. The actual first-attempt input, seeds, state fingerprints, actions and outcomes agree across A/B. The earlier incompatible-environment runs are diagnostic and do not support method selection.

The event-only export is `outputs/dev-ab-v2-trajectories.json`. The full manual review and supporting event lines are recorded in `notes/dev_failure_analysis.md` and `notes/dev_case_table.csv`.

Observed problems include:

- CD/Pencil examination tasks: the agent sees a target but does not pick it up, then treats a plausible spatial explanation as an established requirement. Later attempts repeat or elaborate unsupported placement instructions.
- Book/Bowl tasks: reflections invent ordering requirements or lose already established location information instead of diagnosing the actual unsuccessful action sequence.
- A soapbar cleaning task: a container listing with no objects is misread as proof of missing water; reflection invents extra water/cleaning requirements.
- Another soapbar task: incomplete search is turned into a claim that the object is absent, and the reflection reinforces early abandonment.
- The successful pan recovery changes the command form from `put ... on ...` to `put ... in/on ...`, while its reflection fails to identify that specific issue. Recovery alone therefore does not establish accurate reflection.

Many original reflections reach the fixed 256-token generation cap, but a shorter erroneous reflection also occurs. Length alone is an insufficient explanation.

## Selected intervention

C replaces only the reflection instruction with an evidence-constrained, compact repair format: **Evidence / Failure / Plan**. It distinguishes observed state from assumptions, asks for the earliest supported actionable failure while allowing uncertainty, and requires a feasible correction after reset. The instruction requests at most 100 words; this is a natural-language request, not a new truncation rule or a response validator. The same 256-token hard cap remains.

The exact text is in `prompts/reflection_c_v1.txt`. Original reflection examples, past-memory insertion and query suffix remain unchanged. All action-generation text, local backend, model, decoding, output caps, task IDs, environment steps, retry budget and memory mechanism remain fixed. No oracle, new task fact, action list, planner, command rewrite or extra generation is supplied.

We considered a brevity-only prompt, which does not address the short-but-wrong reflection, and task-specific command hints, which would narrow the contribution and risk supplying additional task knowledge. The selected instruction instead constrains how a repair is justified using information already provided.

## Development and freeze rule

Run this one candidate on all ten fixed development tasks, split using the same two-shard rule as A/B. Check actual first-attempt matching and the reflection-to-retry memory path across runs. Report every task, including regressions and failures to follow the format. Do not filter, reformat or regenerate responses that violate the word request.

No prompt grid search is planned. If the implementation is valid, the candidate will be retained for held-out testing whether its development success rate improves or declines. An implementation failure must be diagnosed and documented before proceeding. The final instruction, data identities, runner, settings and analysis plan will be frozen together before either held-out shard starts. No held-out outcome will be used to revise the method.

## Interpretation limits

This is one prompt-level intervention with several textual ingredients; the experiment estimates their joint effect. It cannot isolate the benefits of evidence fields, uncertainty language, reset reminders, exact-command guidance or brevity. A useful future ablation is a length-matched concise version of the original reflection instruction. Development scores are exploratory and are not held-out evidence.
