# Evaluation freeze review

Reviewed on 23 November 2026; review record prepared at 01:57:51 UTC. This is an AI assistant sub-agent's separate verification of the available files, not human peer review or an external preregistration. No held-out outcome or intermediate trajectory was read for this review.

## Evidence and result

The recorded evaluation freeze precedes both recorded evaluation launches. The two launch metadata records match the frozen scientific inputs and specify disjoint, complete coverage of the 30-task roster. No frozen file was changed during this review.

Evidence inspected:

- `scripts/freeze_evaluation.py` and `scripts/run_eval_shard.sh`.
- `manifests/evaluation_freeze.json`, SHA256 `ca1c959cba84800cac1f6db952f98416df6823111e666058e752925c8bcf00fa`.
- `review/launches.jsonl`, SHA256 `aedf5deb5ae4d64d263d7357ac54d59aab9a0a12fd0abded8b7fee158f60fd7e`.
- `review/eval-launch-metadata.json`, SHA256 `55c3e15dc825f77456c32d71c00b3b6c2afba4a47290c1e0a10f32998a76a965`.
- Current frozen files, vendored sources, development analysis, tested/final C instruction, and legacy/final task manifests.

The freeze timestamp is `2026-11-23T01:49:13.279879+00:00`. Differences below were calculated by parsing the recorded timezone-aware timestamps.

| Record | Timestamp (UTC) | Seconds after freeze |
| --- | --- | ---: |
| Shard 0 launcher | 2026-11-23 01:49:38.110961 | 24.831082 |
| Shard 1 launcher | 2026-11-23 01:49:38.111770 | 24.831891 |
| Shard 0 metadata creation | 2026-11-23 01:49:38.233108 | 24.953229 |
| Shard 1 metadata creation | 2026-11-23 01:49:38.231411 | 24.951532 |

`python3 scripts/freeze_evaluation.py --check` passed before and after the PDF-generator changes described below. It verified all 15 recorded file hashes and the nine vendored file hashes. The launch wrapper requires this check before starting the runner and rejects an already initialized output directory.

Both launch metadata records match every field in the freeze's `settings` object, including model source/revision, packages, seed and seed rule, context and generation limits, retry/action budgets, decoding, dtype, attention, action/reflection backends, and shard rule. Runner, final C instruction, model manifest, task manifest, vendor manifest, and individual vendor hashes also match. Each shard declares A/B/C, no task limit, and 15 task IDs in the exact prescribed stride order. Their intersection is empty and their union is exactly the frozen 30-task roster.

The development analysis hash matches the freeze evidence record. Its first-attempt counts are A/B/C = 2/2/2 out of 10, and final counts are 2/4/3 out of 10, matching the recorded development observation. The final C instruction is a byte-for-byte copy of the tested v1. The legacy and final manifests contain identical dev and eval task entries, including order; the freeze's eval task order matches the final manifest.

## Scope and limits

These checks establish consistency among the available local copies, their recorded hashes, and their timestamps. They support the ordering of these two recorded evaluation runs. They are not an external clock attestation, a cryptographic publication timestamp, or evidence about possible unrecorded runs in other locations.

The separate development audit's raw JSON was not available in this local snapshot; its contents were not independently re-audited here. The creation script requires a passing development audit and records its hash, but that check is distinct from directly inspecting the audit artifact.

This review does not certify evaluation completion, outcomes, within-run behavior, first-attempt fairness, inference validity, or final figure accuracy. Those require the completed evaluation logs and their prescribed audits. Later frozen-input changes must continue to be checked against this unchanged freeze.

## PDF-generator verification

Only the unfrozen `scripts/build_paper.py` was modified. Its reviewed SHA256 is `20a228dfefae110b8e42cb2877ab164e7493a0f58cd56f87ab4737a3544d6cd4`.

The report preserves the supplied manuscript's supported headings, paragraphs, flat lists, code blocks, and links, and appends its deduplicated linked references. Report results are inserted from the validated analysis. The poster deliberately uses sentence-limited introduction/model/limitations excerpts and labels its bibliography as selected references; it is not a verbatim copy of the report. Poster frame overflow raises an error instead of silently dropping remaining content. Both outputs remain explicitly marked `Draft for team review`; the generator invents neither author names nor an improvement claim.

Two concrete input-validation gaps were addressed: verification now includes all eight archived figure-source files and their source-table mappings, plus the five current analysis input hashes; current manuscript phrases indicating pending held-out results are also rejected. Existing checks require complete real eval A/B/C data, matching figure PNG hashes, matching analysis/manifest hashes and task order, and consistent captions.

Validation used the actual complete development analysis only to confirm that it is rejected for evaluation PDFs. The actual development figure source archive passed all eight source-hash checks. Temporary copies with an altered derived CSV or a missing source-file record were rejected. The current pending-manuscript markers were rejected. Temporary test files were removed, and these tests produced no PDF or invented evaluation figure.

Earlier layout-component tests used conspicuously labeled synthetic placeholders only in a temporary directory: five A4 report pages and one A3 landscape poster page were rendered and individually inspected, then deleted. This does not certify the layout of the eventual real manuscript. The exact final draft PDFs still require page-by-page rendering and visual inspection after complete evaluation results and final prose are available.
