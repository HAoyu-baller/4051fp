# Formal evaluation replay review

Reviewed 23 November 2026 by a Codex sub-agent. This record describes automated browser checks and visual inspection of screenshots; it does not certify team rehearsal or human approval.

## Inputs and generated page

The builder was invoked with `--expect-split eval --expect-tasks 30 --expect-conditions A B C`. The page contains every supplied task-condition record, including all 59 final failures. No source trajectory, model output, frozen instruction or frozen runner file was changed.

| File | SHA256 |
| --- | --- |
| `outputs/eval-final-trajectories.json` | `d86d6384692ba6f68a14a491354b2c7fef23bbf24dea4f850033d49873f00649` |
| `scripts/build_demo.py` | `f93df74353588954e7855ad8276efe553223bf1ee9a439aae7fa18bfa241f2c4` |
| `demo/replay.html` | `cb43591dacac0e42d5b40a21903ea940cdf0562fb342d3eb4cdd6220c7348e1f` |
| `tests/check_eval_demo_browser.js` | `fc7659a385c41aeffc9104be3fe15014a43da31f6f61555d11fa89cfdada0849` |

The page is labeled **RECORDED REPLAY** and identifies the held-out export. It does not run a model or environment. The header reports the full 30-task, 90-record scope and directs performance claims to the complete analysis rather than illustrative examples.

## Browser verification

The existing bundled Playwright installation launched local Chrome **158.0.8127.37** headlessly. An offline browser context loaded the standalone file. No dependency was installed. The browser closed after checks.

`tests/check_eval_demo_browser.js` dispatched the actual page controls and checked all **90 records, 230 attempts, 5,829 environment steps and 90 reflections**. For every attempt it compared initial observation and input memory; for every environment step it compared exact action, raw observation, model-visible observation, `won` and source event line. It also checked reflection text, outcome frames, next-attempt memory, previous/next navigation and the disabled next-attempt button at the final attempt. The browser reported zero page errors.

The full-width check used a 1440 × 1000 viewport. A separate page opened at 900 × 800 also had no horizontal overflow. Screenshot inspection covered:

- `review/demo-browser/initial.png`: title, eval scope, A/B/C and attempt controls, source block, initial observation and expandable memory sections were readable.
- `review/demo-browser/potato-reflection.png`: C attempt 1 reflection, source line 70 and raw reflection label were visible; the frame did not claim an environment win.
- `review/demo-browser/potato-success.png`: C attempt 2 step 17 displayed `put potato 1 in/on garbagecan 1`, the actual placement feedback, source line 123 and `won=true`.
- `review/demo-browser/narrow.png`: the fresh 900 px page retained legible wrapped provenance and content without horizontal clipping. Native select labels truncate within the control width; the full task ID remains in the source block.

An initial screenshot taken immediately after resizing an existing page showed a compositor duplication. A fresh page at the target viewport showed one header in the DOM and a correct screenshot. The reusable check now opens the narrow page afresh; no experiment or replay content was changed to address that screenshot artifact.

Machine-readable counts are saved in `review/demo-browser/checks.json`. The screenshot directory is local review evidence, while the optional browser-check script is reproducible from the standalone page using an existing Playwright/Chrome installation.

## Demonstration cases

`demo/README.md` now selects two illustrative cases after the complete evaluation:

1. **C-only heated potato recovery**, task hash `08d7ae019792e1ce`, attempts 1→2. The initial `put … in …` fails at L56; reflection L70 proposes `in/on` while keeping the cause unspecified. Next-attempt memory begins at L72; the actual actor reacquires and heats the potato at L102/L111 and succeeds with the changed command at L123. The short plan omits those reset prerequisites, so the case is not described as a wholly correct diagnosis or a complete plan. B instead executes an unsupported potato-breaking action at L123 in its second attempt and ultimately fails.
2. **B-only two-pillow recovery**, task hash `a5a0763eceb56a21`, attempts 1→2. The first attempt had seen both pillows at L20 but searched elsewhere after placing one. B reflection L94 recommends checking the armchair again, followed by actual pickup of the second pillow at L132 and success at L141. C's L94 reflection misattributes unsuccessful `go to` actions to cabinet-opening failure; it searches other locations and fails all attempts. This prevents the demonstration from implying that C helps every task.

The README preserves full task IDs, log paths, source hashes and a three-minute explanation. These examples illustrate behavior and do not estimate the frequency of a mechanism or establish the overall C−B effect. The complete result remains C 14/30 versus B 12/30, with the paired interval crossing zero.

All frozen input hashes still matched `manifests/evaluation_freeze.json` after generation and review. Full scientific execution auditing remains documented separately in `outputs/audits/eval-final-suite.json`.
