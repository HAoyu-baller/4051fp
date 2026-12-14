#!/usr/bin/env python3
"""Course P3: fixed local model, pinned Reflexion prompts, text ALFWorld A/B/C.

Infrastructure adaptations (common to conditions): local HF backend, explicit game
identity, won-based success, 3 x 30 budget, fixed greedy decoding, durable metering.
An interrupted *incomplete* attempt restarts from its original state on --resume.
Completed attempts/results are reused; all interrupted computation stays in logs.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import datetime as dt
import fcntl
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import time
import traceback
import uuid

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor/reflexion/alfworld_runs"
PREFIXES = {
    "pick_and_place": "put", "pick_clean_then_place": "clean",
    "pick_heat_then_place": "heat", "pick_cool_then_place": "cool",
    "look_at_obj": "examine", "pick_two_obj": "puttwo",
}


class BudgetExceeded(RuntimeError):
    pass


class ContextLimit(RuntimeError):
    pass


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def json_write(path, data, exclusive=False):
    path = Path(path)
    if exclusive:
        with path.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
    else:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)


def read_events(path):
    if not Path(path).exists():
        return []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    events = []
    for i, line in enumerate(lines):
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Corrupt event line {i+1} in {path}; preserve and inspect before resuming") from e
    return events


class EventLog:
    def __init__(self, path, common):
        self.path, self.common = Path(path), common

    def add(self, event_type, **fields):
        event = dict(self.common, type=event_type, event_id=uuid.uuid4().hex,
                     timestamp_utc=utc_now(), **fields)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return event


def cost_from(events):
    calls = {e["call_id"]: e for e in events if e["type"] == "model_call"}
    return {
        "model_calls": len(calls),
        "input_tokens": sum(e.get("input_tokens", 0) for e in calls.values()),
        "output_tokens": sum(e.get("output_tokens", 0) for e in calls.values()),
        "model_wall_seconds": sum(e.get("wall_seconds", 0) for e in calls.values()),
        "task_wall_seconds": sum(e["wall_seconds"] for e in events if e["type"] == "task_session_end"),
        "failed_generation_calls": sum(e.get("status") == "error" for e in calls.values()),
        "output_tokens_complete": all(e.get("output_tokens_known", True) for e in calls.values()),
        "unknown_output_token_calls": sum(not e.get("output_tokens_known", True) for e in calls.values()),
        "note": "Includes interrupted attempts; unavailable output-token counts on generation errors are zero with status=error, not measured zero.",
    }


def stable_seed(base, task_id, attempt, purpose, index):
    # Condition intentionally absent: A/B/C first attempts receive identical RNG.
    raw = f"{base}|{task_id}|{attempt}|{purpose}|{index}".encode()
    return int.from_bytes(hashlib.sha256(raw).digest()[:4], "big") % (2**31 - 1)


def load_reused_code():
    """Load exact vendored pure functions without the upstream legacy API imports."""
    spec = importlib.util.spec_from_file_location("reflexion_env_history", VENDOR / "env_history.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    funcs = ast.parse((VENDOR / "generate_reflections.py").read_text())
    names = {"_get_scenario", "_generate_reflection_query"}
    selected = ast.Module(body=[n for n in funcs.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    from typing import List
    namespace = {"List": List, "FEW_SHOT_EXAMPLES": (VENDOR / "reflexion_few_shot_examples.txt").read_text()}
    exec(compile(selected, str(VENDOR / "generate_reflections.py"), "exec"), namespace)
    prompts = json.loads((VENDOR / "prompts/alfworld_3prompts.json").read_text())
    return module.EnvironmentHistory, namespace["_generate_reflection_query"], prompts


def verify_vendor():
    source = json.loads((ROOT / "vendor/reflexion/SOURCE.json").read_text())
    hashes = {}
    for record in source["files"]:
        actual = digest_file(ROOT / "vendor/reflexion" / record["path"])
        if actual != record["sha256"]:
            raise RuntimeError(f"Vendored upstream file changed: {record['path']}")
        hashes[record["path"]] = actual
    return hashes


def action_base_prompt(task, prompts):
    candidates = [str(task.get("category", "")), str(task["task_id"]), str(task["gamefile"])]
    for prefix, key in PREFIXES.items():
        if any(prefix in c for c in candidates):
            return "Interact with a household to solve a task. Here are two examples.\n" + prompts[f"react_{key}_1"] + prompts[f"react_{key}_0"]
    raise ValueError(f"Unknown ALFWorld task category: {task}")


def reflection_prompt(history_text, memory, condition, original_builder, c_instruction):
    # Original update_memory extracts the scenario from the same logged history.
    query = original_builder(history_text + "\n\nSTATUS: FAIL", memory[-3:])
    if condition in ("C", "E"):
        marker = "Here are two examples:\n\n"
        if marker not in query:
            raise RuntimeError("Pinned reflection prompt boundary changed")
        query = c_instruction.strip() + "\n\n" + marker + query.split(marker, 1)[1]
    if condition == "D":
        marker = "Here are two examples:\n\n"
        if marker not in query:
            raise RuntimeError("Pinned reflection prompt boundary changed")
        query = query.replace(marker, "Keep your entire response to at most 100 words. " + marker, 1)
    return query


def render_model_input(tokenizer, prompt, purpose):
    """Common pilot v2 framing. Preserve the action prompt and examples verbatim.

    The prefilled marker is part of the input, not part of the generated action.
    No command rewriting, legal-action screening or extra sampling is performed.
    """
    messages = [{"role": "user", "content": prompt}]
    if purpose == "action":
        # transformers 4.51.3 continue_final_message locates the last occurrence
        # of final message text. A one-character '>' can match <|im_end|>'s
        # final character, leaving the assistant's end token in the prefill.
        # Render the open assistant boundary first, then append the exact cue.
        rendered = tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True,
        ) + ">"
        messages = messages + [{"role": "assistant", "content": ">"}]
        return messages, rendered, "chat_assistant_prefill_v2_boundary_fix", ">"
    rendered = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return messages, rendered, "chat_generation_prompt", None


class LocalModel:
    def __init__(self, args, resident_start):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch, self.args = torch, args
        self.resident_start = resident_start
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU required; refusing a silent CPU model fallback")
        torch.cuda.set_device(0)
        torch.cuda.reset_peak_memory_stats(0)
        self.tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForCausalLM.from_pretrained(
            args.model, torch_dtype=torch.bfloat16, device_map={"": 0},
            attn_implementation="sdpa", local_files_only=True, trust_remote_code=False,
        ).eval()
        if not self.tokenizer.chat_template:
            raise RuntimeError("Instruct model has no explicit chat template")
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token_id = self.tokenizer.eos_token_id
        model_limit = getattr(self.model.config, "max_position_embeddings", args.context_limit)
        if args.context_limit > model_limit:
            raise ValueError(f"context_limit {args.context_limit} exceeds model limit {model_limit}")

    def remaining(self):
        return self.args.gpu_budget_hours * 3600 - (time.monotonic() - self.resident_start)

    def budget_check(self):
        # Leave margin for an in-flight prefill/decode kernel and checkpoint I/O.
        if self.remaining() <= 60:
            raise BudgetExceeded("GPU session budget reached (60-second shutdown margin)")

    def generate(self, prompt, max_tokens, purpose, log, task_id, attempt, index):
        from transformers import StoppingCriteria, StoppingCriteriaList, set_seed
        self.budget_check()
        seed = stable_seed(self.args.seed, task_id, attempt, purpose, index)
        set_seed(seed)
        messages, rendered, backend, prefill = render_model_input(self.tokenizer, prompt, purpose)
        batch = self.tokenizer(rendered, add_special_tokens=False, return_tensors="pt", truncation=False)
        n_input = int(batch["input_ids"].shape[-1])
        call_id = uuid.uuid4().hex
        request = dict(call_id=call_id, attempt_index=attempt, action_index=index,
                       purpose=purpose, seed=seed, input_tokens=n_input,
                       messages=messages, rendered_prompt=rendered,
                       backend=backend, assistant_prefill=prefill,
                       generation_boundary=("user-only chat template with add_generation_prompt=True, then literal >; generation starts after >; no assistant end token; prefill is input only" if purpose == "action" else "new tokens after the original chat generation prompt"),
                       max_new_tokens=max_tokens, do_sample=False,
                       context_limit=self.args.context_limit)
        if n_input + max_tokens > self.args.context_limit:
            log.add("context_limit", **request, reason="input plus reserved output exceeds context limit; no truncation")
            raise ContextLimit(f"{n_input}+{max_tokens}>{self.args.context_limit}")
        log.add("model_request", **request)
        batch = {k: v.to("cuda:0") for k, v in batch.items()}
        deadline = time.monotonic() + self.remaining() - 30
        tokenizer = self.tokenizer

        class StopLineOrTime(StoppingCriteria):
            def __init__(self):
                self.budget_stopped = False
            def __call__(self, input_ids, scores, **kwargs):
                self.budget_stopped = time.monotonic() >= deadline
                if self.budget_stopped:
                    return True
                return purpose == "action" and "\n" in tokenizer.decode(input_ids[0, n_input:], skip_special_tokens=True)

        stopper = StopLineOrTime()
        self.torch.cuda.synchronize()
        start = time.monotonic()
        try:
            with self.torch.inference_mode():
                generated = self.model.generate(
                    **batch, max_new_tokens=max_tokens, do_sample=False,
                    temperature=None, top_p=None, top_k=None,
                    pad_token_id=self.tokenizer.pad_token_id,
                    stopping_criteria=StoppingCriteriaList([stopper]),
                    use_cache=True,
                )
            self.torch.cuda.synchronize()
            tokens = generated[0, n_input:].tolist()
            raw = self.tokenizer.decode(tokens, skip_special_tokens=True)
            log.add("model_call", **request, output_tokens=len(tokens), output_token_ids=tokens,
                    raw_output=raw, wall_seconds=time.monotonic()-start,
                    status="budget_stop" if stopper.budget_stopped else "ok")
            if stopper.budget_stopped:
                raise BudgetExceeded("Generation stopped by GPU session budget")
            return raw.split("\n", 1)[0].strip() if purpose == "action" else raw
        except BudgetExceeded:
            raise
        except Exception as exc:
            with contextlib.suppress(Exception):
                self.torch.cuda.synchronize()
            log.add("model_call", **request, status="error", output_tokens=0,
                    output_tokens_known=False, wall_seconds=time.monotonic()-start,
                    error_type=type(exc).__name__, error=str(exc))
            raise


def environment_factory(args):
    import yaml
    from alfworld.agents.environment.alfred_tw_env import AlfredTWEnv
    config = yaml.safe_load((VENDOR / "base_config.yaml").read_text())
    os.environ["ALFWORLD_DATA"] = str(Path(args.data_root).resolve())
    config["env"]["domain_randomization"] = False
    config["general"]["random_seed"] = args.seed
    config["dagger"]["training"]["max_nb_steps_per_episode"] = args.max_actions
    config["rl"]["training"]["max_nb_steps_per_episode"] = args.max_actions
    return AlfredTWEnv(config, train_eval="eval_out_of_distribution"), config


def task_result_dir(output, task_id, condition):
    return Path(output) / "tasks" / (hashlib.sha256(task_id.encode()).hexdigest()[:16] + "_" + condition)


def run_task(args, task, condition, model, factory, reused, session_id):
    History, original_reflection, prompts = reused
    folder = task_result_dir(args.output, task["task_id"], condition)
    folder.mkdir(parents=True, exist_ok=True)
    result_path, checkpoint_path = folder / "result.json", folder / "checkpoint.json"
    if result_path.exists():
        if not args.resume:
            raise RuntimeError(f"Completed result exists: {result_path}. Use --resume to skip it.")
        result = json.loads(result_path.read_text())
        if result["task_id"] != task["task_id"] or result["condition"] != condition or result["status"] != "complete":
            raise RuntimeError(f"Invalid existing result: {result_path}")
        return result
    if checkpoint_path.exists() and not args.resume:
        raise RuntimeError(f"Incomplete task checkpoint exists: {checkpoint_path}; use --resume")
    progress = json.loads(checkpoint_path.read_text()) if checkpoint_path.exists() else {"task_id":task["task_id"],"condition":condition,"attempts":[],"memory":[]}
    if not checkpoint_path.exists():
        json_write(checkpoint_path, progress)
    log = EventLog(folder / "events.jsonl", dict(session_id=session_id, task_id=task["task_id"], condition=condition))
    previous_events = read_events(log.path)
    if previous_events:
        log.add("resume", completed_attempts=len(progress["attempts"]), policy="Restart the incomplete attempt from original state with original seeds; retain and count every prior call")
    task_start = time.monotonic()
    log.add("task_session_start")
    gamefile = Path(task["gamefile"])
    if not gamefile.is_absolute():
        gamefile = Path(args.data_root) / gamefile
    gamefile = gamefile.resolve()
    if not gamefile.is_file():
        raise FileNotFoundError(gamefile)
    if task.get("gamefile_sha256") and digest_file(gamefile) != task["gamefile_sha256"]:
        raise RuntimeError(f"Game file differs from frozen manifest: {gamefile}")
    if str(gamefile) not in {str(Path(p).resolve()) for p in args.eligible_games}:
        raise ValueError(f"Task not in official eligible ALFWorld collection: {gamefile}")
    factory.game_files = [str(gamefile)]
    factory.num_games = 1
    env = factory.init_env(batch_size=1)
    base = action_base_prompt(task, prompts)
    try:
        for attempt in range(len(progress["attempts"])+1, args.max_attempts+1):
            model.budget_check()
            if progress["attempts"] and progress["attempts"][-1]["success"]:
                break
            start_event = len(read_events(log.path))
            attempt_start = time.monotonic()
            reset_seed = stable_seed(args.seed, task["task_id"], 0, "reset", 0)
            random.seed(reset_seed)
            with contextlib.suppress(AttributeError):
                env.seed(reset_seed)
            observations, info = env.reset()
            raw_initial = observations[0]
            observed_file = Path(info["extra.gamefile"][0]).resolve()
            if observed_file != gamefile:
                raise RuntimeError(f"Reset task mismatch: {observed_file} != {gamefile}")
            identity = {"task_id":task["task_id"], "game_sha256":digest_file(gamefile),
                        "initial_observation_sha256":hashlib.sha256(raw_initial.encode()).hexdigest()}
            state_path = Path(args.output) / "initial_states" / (hashlib.sha256(task["task_id"].encode()).hexdigest()+".json")
            state_path.parent.mkdir(exist_ok=True)
            if state_path.exists():
                if json.loads(state_path.read_text()) != identity:
                    raise RuntimeError(f"Reset initial state fingerprint changed for {task['task_id']}")
            else:
                json_write(state_path, identity, exclusive=True)
            initial = "\n".join(raw_initial.split("\n\n")[1:])
            if not initial.strip():
                raise RuntimeError("Pinned initial-observation processing produced empty text")
            memory = progress["memory"][-3:] if condition != "A" else []
            history = History(base, initial, memory, [])
            history.reset()
            log.add("attempt_start", attempt_index=attempt, seed=reset_seed, initial_state=identity,
                    raw_initial_observation=raw_initial, model_initial_observation=initial,
                    memory=list(memory), gamefile=str(gamefile))
            success, termination, actions = False, "action_limit", 0
            for index in range(1, args.max_actions+1):
                try:
                    action = model.generate(str(history)+">", args.action_max_tokens, "action", log,
                                            task["task_id"], attempt, index)
                except ContextLimit:
                    termination = "context_limit"
                    break
                history.add("action", action)
                observations, rewards, dones, info = env.step([action])
                actions += 1
                raw_obs = observations[0]
                obs = raw_obs[raw_obs.find(". ")+2:] if raw_obs.startswith("You arrive at loc ") else raw_obs
                if action.startswith("think:"):
                    obs = "OK."
                history.add("observation", obs)
                won, done = bool(info["won"][0]), bool(dones[0])
                log.add("env_step", attempt_index=attempt, action_index=actions, action=action,
                        raw_observation=raw_obs, model_observation=obs,
                        reward=float(rewards[0]), won=won, done=done)
                if won:
                    success, termination = True, "won"
                    break
                if done:
                    termination = "environment_done_without_win"
                    break
                if history.check_is_exhausted():
                    termination = "repeated_action"
                    break
            item = dict(attempt_index=attempt, success=success, termination_reason=termination,
                        env_actions=actions, history_text=str(history), initial_state=identity)
            if not success and attempt < args.max_attempts and condition != "A":
                query = reflection_prompt(str(history), progress["memory"], condition,
                                          original_reflection, args.c_instruction)
                try:
                    reflection = model.generate(query, args.reflection_max_tokens, "reflection", log,
                                                task["task_id"], attempt, 0)
                    item["reflection"] = reflection
                except ContextLimit:
                    item["reflection_termination_reason"] = "context_limit"
                    # No text was generated; do not invent or truncate a memory.
            attempt_cost = cost_from(read_events(log.path)[start_event:])
            item.update({k:attempt_cost[k] for k in ["model_calls","input_tokens","output_tokens","model_wall_seconds"]})
            item["wall_seconds"] = time.monotonic()-attempt_start
            log.add("attempt_end", **{k:v for k,v in item.items() if k != "history_text"})
            next_progress = dict(progress, attempts=progress["attempts"] + [item],
                                 memory=progress["memory"] + ([item["reflection"]] if "reflection" in item else []))
            json_write(checkpoint_path, next_progress)
            progress = next_progress
            print(f"{condition} {task['task_id']} attempt={attempt} success={success} actions={actions} reason={termination}", flush=True)
            if success:
                break
    except BaseException as exc:
        log.add("exception", error_type=type(exc).__name__, error=str(exc), traceback=traceback.format_exc(),
                completed_attempts=len(progress["attempts"]))
        raise
    finally:
        try:
            env.close()
        finally:
            log.add("task_session_end", wall_seconds=time.monotonic()-task_start)
    result = dict(schema_version=1, task_id=task["task_id"], gamefile=task["gamefile"],
                  category=task.get("category", ""), condition=condition, status="complete",
                  success=any(a["success"] for a in progress["attempts"]),
                  first_attempt_success=progress["attempts"][0]["success"],
                  attempts=progress["attempts"], cost=cost_from(read_events(log.path)),
                  retry_budget=args.max_attempts, action_budget=args.max_actions,
                  finished_at_utc=utc_now())
    json_write(result_path, result, exclusive=True)
    return result


def select_tasks(manifest_tasks, task_shards=1, task_shard_index=0, task_limit=None):
    """Keep manifest order, stride-shard first, then apply an optional pilot limit."""
    tasks = [{"task_id":v,"gamefile":v} if isinstance(v,str) else v for v in manifest_tasks]
    if not tasks or len({t["task_id"] for t in tasks}) != len(tasks):
        raise ValueError("Empty or duplicate manifest task roster")
    if not 1 <= task_shards <= len(tasks):
        raise ValueError(f"task_shards must be between 1 and manifest task count ({len(tasks)})")
    if not 0 <= task_shard_index < task_shards:
        raise ValueError("task_shard_index must satisfy 0 <= index < task_shards")
    if task_limit is not None and task_limit <= 0:
        raise ValueError("task_limit must be positive")
    selected = tasks[task_shard_index::task_shards]
    return selected[:task_limit] if task_limit is not None else selected


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True)
    p.add_argument("--data-root", default=str(ROOT / "data"))
    p.add_argument("--splits", required=True)
    p.add_argument("--split", choices=["dev", "eval"], default="dev")
    p.add_argument("--conditions", nargs="+", choices=["A", "B", "C", "D", "E"], default=["A", "B"])
    p.add_argument("--task-limit", type=int, default=None)
    p.add_argument("--task-shards", type=int, default=1,
                   help="Stride-shard the frozen task roster before --task-limit")
    p.add_argument("--task-shard-index", type=int, default=0,
                   help="Zero-based shard index; does not change task seeds")
    p.add_argument("--output", required=True)
    p.add_argument("--seed", type=int, default=4051)
    p.add_argument("--context-limit", type=int, default=8192)
    p.add_argument("--action-max-tokens", type=int, default=128)
    p.add_argument("--reflection-max-tokens", type=int, default=256)
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--max-actions", type=int, default=30)
    p.add_argument("--gpu-budget-hours", type=float, default=1.0,
                   help="Per invocation/session budget, including model load; cumulative use is logged")
    p.add_argument("--reflection-instruction", type=Path,
                   help="Condition C/E: replace original reflection instructions, retain examples and history")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args(argv)
    if len(args.conditions) != len(set(args.conditions)):
        p.error("Duplicate conditions")
    if not 1 <= args.max_attempts <= 3 or not 1 <= args.max_actions <= 30:
        p.error("Course scope: 1–3 attempts and 1–30 environment steps")
    if args.action_max_tokens > 128 or args.reflection_max_tokens > 256 or min(args.action_max_tokens,args.reflection_max_tokens)<=0:
        p.error("Action output must be 1–128 tokens and reflection 1–256")
    if args.gpu_budget_hours <= 0 or (args.task_limit is not None and args.task_limit <= 0):
        p.error("Budget and task limit must be positive")
    if args.task_shards < 1 or not 0 <= args.task_shard_index < args.task_shards:
        p.error("Require task_shards >= 1 and 0 <= task_shard_index < task_shards")
    if any(condition in args.conditions for condition in ("C", "E")) and not args.reflection_instruction:
        p.error("C/E requires --reflection-instruction")
    args.c_instruction = args.reflection_instruction.read_text() if args.reflection_instruction else None
    return args


def main(argv=None):
    args = arguments(argv)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    lock = (output/".run.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    manifest = json.loads(Path(args.splits).read_text())
    tasks = select_tasks(manifest[args.split], args.task_shards, args.task_shard_index, args.task_limit)
    vendor_hashes = verify_vendor()
    model_manifest = ROOT / "manifests/model.json"
    if not model_manifest.is_file():
        raise FileNotFoundError(f"Missing frozen model provenance: {model_manifest}")
    model_source = json.loads(model_manifest.read_text())
    packages = {k:importlib.metadata.version(k) for k in ["torch","transformers","alfworld","textworld"]}
    protocol = {
        "split":args.split,"task_ids":[t["task_id"] for t in tasks], "conditions":args.conditions,
        "task_shards":args.task_shards,"task_shard_index":args.task_shard_index,
        "task_shard_rule":"manifest[split][task_shard_index::task_shards], then task_limit",
        "task_limit":args.task_limit,"manifest_split_task_count":len(manifest[args.split]),
        "manifest_path":str(Path(args.splits).resolve()),"manifest_sha256":digest_file(args.splits),
        "model_path":str(Path(args.model).resolve()),"data_root":str(Path(args.data_root).resolve()),
        "seed":args.seed,"context_limit":args.context_limit,"action_max_tokens":args.action_max_tokens,
        "reflection_max_tokens":args.reflection_max_tokens,"max_attempts":args.max_attempts,
        "max_actions":args.max_actions,"do_sample":False,"dtype":"bfloat16","device":"cuda:0",
        "attention":"sdpa","seed_rule":"sha256(base,task,attempt,purpose,index); excludes condition",
        "action_backend":"chat_assistant_prefill_v2_boundary_fix","action_assistant_prefill":">",
        "reflection_backend":"chat_generation_prompt",
        "vendor_sha256":digest_file(ROOT/"vendor/reflexion/SOURCE.json"),
        "vendor_file_hashes":vendor_hashes,"packages":packages,
        "model_manifest_sha256":digest_file(model_manifest),"model_source":model_source,
        "runner_sha256":digest_file(__file__),
        "c_instruction_sha256":hashlib.sha256(args.c_instruction.encode()).hexdigest() if args.c_instruction else None,
    }
    meta_path = output/"metadata.json"
    if meta_path.exists():
        metadata = json.loads(meta_path.read_text())
        if not args.resume:
            raise RuntimeError("Output already initialized; use a new directory or --resume")
        changed = [k for k,v in protocol.items() if metadata.get(k) != v]
        if changed:
            raise RuntimeError(f"Resume would change frozen run metadata: {changed}")
    else:
        metadata = dict(protocol, schema_version=1, run_id=uuid.uuid4().hex, created_at_utc=utc_now(),
                        adaptations=["One local instruct model; action uses assistant prefill > and reflection retains standard chat generation framing", "Original action prompt/examples unchanged; no command rewriting or valid-action screening", "No temperature-escalating short-output retries", "won is success; done alone is not success", "Every env.step including think consumes one action", "Reflection after failed attempts only when another attempt is available"])
        json_write(meta_path, metadata, exclusive=True)
    session_id = uuid.uuid4().hex
    summary_path = output/"run_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {"schema_version":1,"run_id":metadata["run_id"],"sessions":[]}
    session = dict(session_id=session_id, started_at_utc=utc_now(), status="running",
                   gpu_resident_seconds=0, peak_gpu_memory_bytes=0, gpu_budget_hours=args.gpu_budget_hours)
    summary["sessions"].append(session)
    json_write(summary_path, summary)
    model, resident_start = None, None
    exit_code = 0
    try:
        reused = load_reused_code()
        factory, env_config = environment_factory(args)
        args.eligible_games = tuple(factory.game_files)
        json_write(output/"environment_config.json",env_config)
        resident_start = time.monotonic()
        model = LocalModel(args, resident_start)
        session["gpu_name"] = model.torch.cuda.get_device_name(0)
        session["model_load_seconds"] = time.monotonic()-resident_start
        print(f"Loaded model once; session={session_id}; GPU={session['gpu_name']}",flush=True)
        for task in tasks:
            for condition in args.conditions:
                model.budget_check()
                run_task(args,task,condition,model,factory,reused,session_id)
                session["gpu_resident_seconds"] = time.monotonic()-resident_start
                session["peak_gpu_memory_bytes"] = int(model.torch.cuda.max_memory_allocated(0))
                summary["gpu_resident_seconds"] = sum(s["gpu_resident_seconds"] for s in summary["sessions"])
                summary["peak_gpu_memory_bytes"] = max(s["peak_gpu_memory_bytes"] for s in summary["sessions"])
                json_write(summary_path,summary)
        session["status"] = "complete"
    except BudgetExceeded as exc:
        session.update(status="budget_stopped",error=str(exc));exit_code=3
        print(str(exc),file=sys.stderr,flush=True)
    except BaseException as exc:
        session.update(status="error",error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc());exit_code=1
        traceback.print_exc()
    finally:
        if resident_start is not None:
            session["gpu_resident_seconds"] = time.monotonic()-resident_start
        if model is not None:
            session["peak_gpu_memory_bytes"] = int(model.torch.cuda.max_memory_allocated(0))
        session["finished_at_utc"] = utc_now()
        summary["gpu_resident_seconds"] = sum(s["gpu_resident_seconds"] for s in summary["sessions"])
        summary["peak_gpu_memory_bytes"] = max(s["peak_gpu_memory_bytes"] for s in summary["sessions"])
        summary["status"] = session["status"]
        json_write(summary_path,summary)
        fcntl.flock(lock,fcntl.LOCK_UN)
        lock.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
