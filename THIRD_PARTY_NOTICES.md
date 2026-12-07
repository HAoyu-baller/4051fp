# Source attribution and licensing scope

## Reused upstream implementation

The code under `vendor/reflexion/` is a pinned subset of [noahshinn/reflexion](https://github.com/noahshinn/reflexion), commit `218cf0ef1df84b05ce379dd4a8e47f17766733a0`. It retains the upstream MIT license and copyright notice in `vendor/reflexion/LICENSE`. `vendor/reflexion/SOURCE.json` records the reused files and their hashes.

The study reuses action prompts and task examples, history formatting, reflection examples and original B query construction, and the reflection-memory mechanism. These are not claimed as this project's original algorithm.

## Project-specific experiment support

`scripts/run_experiment.py` provides the local Qwen backend, shared execution limits, task/reset checks, retry management, resumable records and resource accounting. Other project scripts audit and analyze logs, export figures, and build the recorded replay. Condition C changes the reflection instruction only. These scripts were developed with Codex assistance for this study.

This prepared export does not declare an additional repository-wide license for project-specific material. The upstream MIT license continues to apply to its original files; it is not silently replaced or extended to unrelated material.

## External models and environments

The model is [Qwen/Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct), at the exact revision in `manifests/model.json`. The environment uses [ALFWorld](https://github.com/alfworld/alfworld), its official prepared games, and TextWorld. We distribute experiment code, configuration, and recorded results; model weights, source game datasets, and their separate licenses are not bundled or relicensed here.

Related methods: ALFWorld (Shridhar et al., ICLR 2021), ReAct (Yao et al., ICLR 2023), and Reflexion (Shinn et al., NeurIPS 2023). This is a course reproduction and controlled instruction study, not a replacement implementation claiming those methods as new contributions.
