#!/usr/bin/env python3
"""Read-only P3 log audit. Missing evidence is partial/skipped, never a pass.

Usage: python scripts/audit_run.py --run-dir runs/dev-pilot-v2
       ... --output outputs/audits/dev-pilot-v2.json
Exit codes: 0 pass/skipped, 1 an observed failure, 2 incomplete evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def overall(checks):
    states = {c["status"] for c in checks}
    return next((s for s in ("fail", "partial", "pass", "skipped") if s in states), "skipped")


class Audit:
    def __init__(self, run_dir):
        self.root = run_dir
        self.checks = []
        self.sources = []

    def check(self, name, status, detail, **identity):
        self.checks.append(dict(check=name, status=status, detail=detail, **identity))

    def read(self, path, jsonl=False, optional=False):
        if not path.is_file():
            if not optional:
                self.check("input_available", "partial", "Missing input", path=str(path))
            return [] if jsonl else None
        raw = path.read_bytes()
        self.sources.append({"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()})
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self.check("input_parse", "fail", "Invalid UTF-8", path=str(path))
            return [] if jsonl else None
        if not jsonl:
            try:
                value = json.loads(text)
                if not isinstance(value, dict):
                    raise ValueError("Expected JSON object")
                return value
            except ValueError as exc:
                self.check("input_parse", "fail", str(exc), path=str(path))
                return None
        events, seen = [], {}
        lines = text.splitlines()
        for line_no, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError("Expected event object")
            except ValueError:
                state = "partial" if line_no == len(lines) else "fail"
                self.check("event_parse", state, "Invalid or unfinished JSON event",
                           path=str(path), line=line_no)
                continue
            event_id = event.get("event_id")
            if event_id and event_id in seen:
                if seen[event_id] != event:
                    self.check("event_identity", "fail", "Conflicting duplicate event_id",
                               path=str(path), event_id=event_id)
                continue
            if event_id:
                seen[event_id] = event
            events.append(event)
        return events

    def task(self, task_id, condition):
        identity = dict(task_id=task_id, condition=condition)
        folder = self.root / "tasks" / (hashlib.sha256(task_id.encode()).hexdigest()[:16] + "_" + condition)
        events = self.read(folder / "events.jsonl", jsonl=True)
        result = self.read(folder / "result.json", optional=True)
        self.check("task_result_available", "pass" if result and result.get("status") == "complete" else "partial",
                   "Completed result available" if result else "No completed result; audit observed log prefix only", **identity)
        if result:
            self.check("result_identity", "pass" if all(result.get(k) == v for k, v in identity.items()) else "fail",
                       "Result task/condition agrees with the expected roster", **identity)
        if not events:
            return None
        valid_identity = all(all(event.get(k) == v for k, v in identity.items()) for event in events)
        self.check("event_task_isolation", "pass" if valid_identity else "fail",
                   "Every event belongs to this task and condition", **identity)
        segments, active = [], None
        for event in events:
            kind = event.get("type")
            if kind == "attempt_start":
                active = {"start": event, "events": [], "end": None}
                segments.append(active)
            elif kind in ("model_request", "model_call", "env_step", "context_limit", "attempt_end"):
                if active is None:
                    self.check("attempt_boundary", "fail", f"{kind} outside an attempt", **identity)
                    continue
                if event.get("attempt_index") != active["start"].get("attempt_index"):
                    self.check("attempt_boundary", "fail", "Event has a different attempt_index", **identity)
                active["events"].append(event)
                if kind == "attempt_end":
                    active["end"] = event
                    active = None
        if not segments:
            self.check("attempt_evidence", "partial", "No attempt_start observed", **identity)
            return None
        completed = {}
        initial = None
        observed_win = False
        for execution, segment in enumerate(segments, 1):
            start, end = segment["start"], segment["end"]
            attempt = start.get("attempt_index")
            who = dict(identity, attempt_index=attempt, execution=execution)
            if not isinstance(attempt, int) or isinstance(attempt, bool) or not 1 <= attempt <= 3:
                self.check("attempt_limit", "fail", "Attempt index must be 1, 2, or 3", **who)
                continue
            if observed_win:
                self.check("stop_after_win", "fail", "Another attempt started after an observed won=True", **who)
            if attempt > 1 and any(i not in completed for i in range(1, attempt)):
                self.check("retry_history", "partial", "Earlier completed attempt evidence is missing", **who)
            state = start.get("initial_state")
            required_state = {"task_id", "game_sha256", "initial_observation_sha256"}
            if not isinstance(state, dict) or not required_state.issubset(state):
                self.check("initial_state", "partial", "Incomplete initial-state fingerprint", **who)
            else:
                raw_initial = start.get("raw_initial_observation")
                valid = (state["task_id"] == task_id and isinstance(raw_initial, str)
                         and hashlib.sha256(raw_initial.encode()).hexdigest() == state["initial_observation_sha256"])
                self.check("initial_state_fingerprint", "pass" if valid else "fail",
                           "Fingerprint agrees with actual initial observation and task ID", **who)
                if initial is None:
                    initial = state
                else:
                    self.check("reset_same_initial_state", "pass" if state == initial else "fail",
                               "Retry/restart initial state equals the first observed state", **who)
            expected_memory = [] if condition == "A" else [
                completed[i]["reflection"] for i in sorted(completed)
                if i < attempt and "reflection" in completed[i]
            ][-3:]
            history_known = attempt == 1 or all(i in completed for i in range(1, attempt))
            memory = start.get("memory")
            if not isinstance(memory, list):
                self.check("memory_scope_and_transfer", "partial", "Attempt memory missing", **who)
            elif not history_known and condition != "A":
                self.check("memory_scope_and_transfer", "partial", "Cannot reconstruct memory without earlier attempt_end records", **who)
            else:
                self.check("memory_scope_and_transfer", "pass" if memory == expected_memory else "fail",
                           "Memory must be empty for A/first attempt, otherwise exactly this task's latest three committed reflections",
                           expected_memory_sha256=digest(expected_memory), actual_memory_sha256=digest(memory), **who)
            steps = [e for e in segment["events"] if e.get("type") == "env_step"]
            requests = [e for e in segment["events"] if e.get("type") == "model_request" and e.get("purpose") == "action"]
            if requests:
                complete_requests = all(isinstance(e.get("rendered_prompt"), str)
                                        and isinstance(e.get("seed"), int)
                                        and not isinstance(e.get("seed"), bool) for e in requests)
                self.check("actual_action_request_evidence", "pass" if complete_requests else "partial",
                           "Actual action requests include rendered prompts and numeric seeds", **who)
            else:
                self.check("actual_action_request_evidence", "partial" if steps or not end else "skipped",
                           "No actual action model_request observed", **who)
            request_indexes = {e.get("action_index") for e in requests}
            if steps:
                self.check("action_request_coverage", "pass" if all(e.get("action_index") in request_indexes for e in steps) else "partial",
                           "Each observed environment action has a matching actual action request index", **who)
            self.check("environment_action_limit", "fail" if len(steps) > 30 else ("pass" if end else "partial"),
                       f"Observed {len(steps)} actual env_step calls in this execution; cap 30", **who)
            if steps:
                indexes = [e.get("action_index") for e in steps]
                self.check("environment_action_indexes", "pass" if indexes == list(range(1, len(steps)+1)) else "fail",
                           "Actual env_step indexes are consecutive", **who)
            if expected_memory:
                if requests and isinstance(requests[0].get("rendered_prompt"), str):
                    self.check("memory_visible_to_model", "pass" if all(m.strip() in requests[0]["rendered_prompt"] for m in expected_memory) else "fail",
                               "Actual first action request includes each retained reflection after boundary-only str.strip(), "
                               "matching the pinned EnvironmentHistory formatter; internal whitespace is unchanged", **who)
                else:
                    self.check("memory_visible_to_model", "skipped" if end else "partial",
                               "No actual action model_request to inspect (e.g. context-limit termination)", **who)
            win_index = next((i for i, e in enumerate(segment["events"])
                              if e.get("type") == "env_step" and e.get("won") is True), None)
            if any(not isinstance(e.get("won"), bool) for e in steps):
                self.check("won_signal", "partial", "Some environment won signals are missing", **who)
            if win_index is not None:
                observed_win = True
                later_work = [e for e in segment["events"][win_index+1:]
                              if e.get("type") in ("env_step", "model_request", "model_call")]
                self.check("stop_after_win", "fail" if later_work else ("pass" if end else "partial"),
                           "No further environment actions or model generations after won=True", **who)
            else:
                self.check("stop_after_win", "skipped" if end else "partial", "No won=True observed in this execution", **who)
            if end:
                success_known = isinstance(end.get("success"), bool) and all(isinstance(e.get("won"), bool) for e in steps)
                self.check("attempt_outcome_from_environment", ("pass" if end["success"] == (win_index is not None) else "fail") if success_known else "partial",
                           "attempt_end.success agrees with actual won signals", **who)
                self.check("attempt_action_accounting", "pass" if end.get("env_actions") == len(steps) else "fail",
                           "attempt_end.env_actions equals actual env_step count", **who)
                if "reflection" in end:
                    reflections = [e for e in segment["events"] if e.get("type") == "model_call"
                                   and e.get("purpose") == "reflection" and e.get("status") == "ok"]
                    if not reflections:
                        self.check("reflection_provenance", "partial", "Committed reflection has no successful model_call evidence", **who)
                    else:
                        valid = end["reflection"] == reflections[-1].get("raw_output")
                        valid = valid and condition != "A" and end.get("success") is False and attempt < 3
                        self.check("reflection_provenance", "pass" if valid else "fail",
                                   "Committed reflection is this failed attempt's actual model output", **who)
                completed[attempt] = end
            else:
                self.check("attempt_complete", "partial", "Attempt execution interrupted or still running", **who)
        if result:
            expected_attempts = result.get("attempts")
            if not isinstance(expected_attempts, list) or not expected_attempts:
                self.check("result_attempt_evidence", "partial", "Result has no attempt records", **identity)
            else:
                for item in expected_attempts:
                    index = item.get("attempt_index")
                    end = completed.get(index)
                    keys = ("success", "env_actions", "initial_state", "reflection")
                    self.check("result_attempt_evidence", "partial" if end is None else
                               ("pass" if all(item.get(k) == end.get(k) for k in keys) else "fail"),
                               "Result attempt agrees with the latest completed logged execution", attempt_index=index, **identity)
                observed_final = any(end.get("success") is True for end in completed.values())
                self.check("result_final_outcome", "pass" if result.get("success") is observed_final else "fail",
                           "Final success agrees with logged completed attempts", **identity)
                first_end = completed.get(1)
                self.check("result_first_attempt_outcome", "partial" if first_end is None else
                           ("pass" if result.get("first_attempt_success") is first_end.get("success") else "fail"),
                           "First-attempt result agrees with logged completed attempt", **identity)
        first = [s for s in segments if s["start"].get("attempt_index") == 1]
        if not first:
            self.check("first_attempt_evidence", "partial", "No first-attempt execution", **identity)
            return None
        # A resumed first attempt can have an earlier incomplete execution. Audit
        # every execution above; pair the latest completed execution when present.
        completed_first = [s for s in first if s["end"]]
        chosen = completed_first[-1] if completed_first else first[-1]
        return chosen

    def pair(self, task_id, left, right, a, b):
        who = dict(task_id=task_id, conditions=[left, right])
        if not a or not b:
            self.check("paired_first_attempt", "partial", "One or both first-attempt logs unavailable", **who)
            return
        finished = bool(a["end"] and b["end"])
        for field in ("initial_state", "seed"):
            x, y = a["start"].get(field), b["start"].get(field)
            state = "partial" if x is None or y is None else "pass" if x == y else "fail"
            self.check("paired_first_" + field, state, "Actual attempt-start values match", **who)
        actions_a = [e for e in a["events"] if e.get("type") == "env_step"]
        actions_b = [e for e in b["events"] if e.get("type") == "env_step"]
        for field in ("action", "won"):
            x, y = [e.get(field) for e in actions_a], [e.get(field) for e in actions_b]
            shared = min(len(x), len(y))
            missing = any(v is None for v in x+y)
            mismatch = any(x[i] is not None and y[i] is not None and x[i] != y[i]
                           for i in range(shared)) or (finished and len(x) != len(y))
            state = "fail" if mismatch else "partial" if missing or not finished else "pass" if x and y else "skipped"
            self.check("paired_first_" + field + "_sequence", state,
                       "Compare actual environment-step sequences; partial runs compare observed prefixes only",
                       left_count=len(x), right_count=len(y), left_sha256=digest(x), right_sha256=digest(y), **who)
        reqs = [[e for e in s["events"] if e.get("type") == "model_request" and e.get("purpose") == "action"] for s in (a, b)]
        for field in ("rendered_prompt", "seed"):
            x, y = [e.get(field) for e in reqs[0]], [e.get(field) for e in reqs[1]]
            shared = min(len(x), len(y))
            mismatch_index = next((i for i in range(shared)
                                   if x[i] is not None and y[i] is not None and x[i] != y[i]), None)
            mismatch = mismatch_index is not None or (finished and len(x) != len(y))
            missing = any(v is None for v in x+y)
            state = "fail" if mismatch else "partial" if missing or not finished else "pass" if x and y else "skipped"
            self.check("paired_first_model_request_" + field, state,
                       "Compare actual action model_request values, not just declared configuration",
                       left_count=len(x), right_count=len(y), first_mismatch_request_index=mismatch_index,
                       left_sha256=digest(x), right_sha256=digest(y), **who)

    def run(self):
        metadata = self.read(self.root / "metadata.json") or {}
        ids, conditions = metadata.get("task_ids"), metadata.get("conditions")
        if (not isinstance(ids, list) or not ids or any(not isinstance(t, str) for t in ids)
                or not isinstance(conditions, list) or not conditions
                or any(c not in ("A", "B", "C") for c in conditions)):
            self.check("expected_roster", "partial", "Valid expected task IDs and conditions unavailable")
        else:
            if len(set(ids)) != len(ids) or len(set(conditions)) != len(conditions):
                self.check("expected_roster", "fail", "Duplicate task IDs or conditions")
            for task_id in dict.fromkeys(ids):
                first = {c: self.task(task_id, c) for c in dict.fromkeys(conditions)}
                for left, right in combinations(dict.fromkeys(conditions), 2):
                    self.pair(task_id, left, right, first[left], first[right])
            if len(set(conditions)) < 2:
                self.check("paired_first_attempt", "skipped", "Only one condition declared; no cross-condition pair")
        return {
            "schema_version": 1, "run": str(self.root), "run_id": metadata.get("run_id"),
            "audited_at_utc": datetime.now(timezone.utc).isoformat(),
            "status": overall(self.checks), "counts": dict(Counter(c["status"] for c in self.checks)),
            "scope": "Audit logged observations only. Cannot prove unlogged events or hidden simulator state. "
                     "Executed prefixes can reveal failures but cannot establish a complete-run pass. "
                     "Historical interrupted executions remain partial even after a successful resume.",
            "sources": self.sources, "checks": self.checks,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--output", type=Path, help="Optional new audit JSON; never alters run results")
    args = parser.parse_args()
    root = args.run_dir.resolve(strict=True)
    if args.output and args.output.resolve().is_relative_to(root):
        parser.error("Write audit artifacts outside the run directory to preserve the source logs")
    report = Audit(root).run()
    serialized = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
        print(json.dumps({"status": report["status"], "counts": report["counts"],
                          "output": str(args.output)}, ensure_ascii=False))
    else:
        print(serialized, end="")
    raise SystemExit({"fail": 1, "partial": 2}.get(report["status"], 0))


if __name__ == "__main__":
    main()
