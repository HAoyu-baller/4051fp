#!/usr/bin/env python3
"""Build a standalone recorded replay from export_trajectories.py JSON only.

No model, environment, prompt parsing, network calls or case selection occurs.
Every exported task-condition record is retained, including failed outcomes.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#fff;color:#111;font:16px/1.5 system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:24px}h1{font-size:26px;margin:0 0 8px}h2{font-size:18px;margin:0 0 8px}
p{margin:8px 0}header{border-bottom:2px solid #111;padding-bottom:16px}.notice{font-weight:700}
.controls{display:flex;gap:16px;flex-wrap:wrap;margin:20px 0}.controls label{display:flex;flex-direction:column;gap:5px}
.task-control{flex:1;min-width:260px}select,button{font:inherit;padding:8px;border:1px solid #777;border-radius:3px}
select{background:#fff;color:#111;max-width:100%}button{color:white;background:#1456ba;border-color:#1456ba;cursor:pointer}
button:disabled{background:#eee;color:#666;border-color:#aaa;cursor:default}button:focus-visible,select:focus-visible{outline:3px solid #111;outline-offset:3px}
.nav{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:16px 0}.nav span{flex:1;min-width:220px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}.panel{border:1px solid #aaa;padding:16px;margin:14px 0}
pre{font:14px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0}
.source{font-size:12px;line-height:1.45}.status{font-weight:700}.muted{color:#444;font-size:14px}summary{cursor:pointer;font-weight:600}
@media(max-width:700px){main{padding:16px}.grid{grid-template-columns:1fr}.controls{gap:10px}.grid .panel{margin:0}}
""".strip()

SCRIPT = r"""
'use strict';
const payload = JSON.parse(document.getElementById('replay-data').textContent);
const records = payload.export.records;
const byId = id => document.getElementById(id);
const put = (id, value) => { byId(id).textContent = String(value); };
const taskSelect = byId('task'), conditionSelect = byId('condition'), attemptSelect = byId('attempt');
const tasks = [...new Set(records.map(r => r.task_id))];
let record, attempt, frameIndex = 0, frames = [];
function option(select, value, label, disabled = false) {
  const node = document.createElement('option');
  node.value = value; node.textContent = label; node.disabled = disabled; select.append(node);
}
function memoryText(memory) { return memory.length ? memory.join('\n\n--- memory boundary ---\n\n') : '(empty memory)'; }
function frame(kind, line, title, action, observation, won, done) { return {kind, line, title, action, observation, won, done}; }
function buildFrames() {
  const next = record.attempts.find(a => a.attempt_index === attempt.attempt_index + 1);
  frames = [frame('reset', attempt.start_event_line, 'Reset / initial observation', '(no action; attempt_start)', attempt.initial_observation, null, null)];
  for (const step of attempt.steps) frames.push(frame('step', step.event_line, 'Environment step ' + step.action_index, step.action, step.raw_observation, step.won, step.done));
  for (const reflection of attempt.reflections) frames.push(frame('reflection', reflection.event_line, 'Reflection generated after failure', '(reflection model_call; not an environment action)', reflection.text, null, null));
  frames.push(frame('end', attempt.end_event_line, 'Attempt ended: ' + attempt.termination_reason, '(attempt_end)', 'Recorded attempt success: ' + attempt.success, null, null));
  if (next) frames.push(frame('memory', next.start_event_line, 'Next attempt ' + next.attempt_index + ' / recorded input memory', '(next attempt_start; copied from its memory field)', memoryText(next.memory), null, null));
  put('input-memory', memoryText(attempt.memory));
  put('memory-source', 'Source: ' + record.event_path + ':' + attempt.start_event_line + ' (attempt_start.memory)');
  put('reflections', attempt.reflections.length ? attempt.reflections.map(r => 'Event line ' + r.event_line + ' | output_tokens=' + r.output_tokens + '\n' + r.text).join('\n\n') : '(No reflection event recorded for this attempt.)');
  put('next-memory', next ? memoryText(next.memory) : '(No next attempt is recorded; no memory is inferred.)');
  put('next-memory-source', next ? 'Source: ' + record.event_path + ':' + next.start_event_line + ' (attempt_start.memory)' : 'Source: none');
  put('state-source', JSON.stringify(attempt.initial_state, null, 2));
  byId('next-attempt').disabled = !next;
  frameIndex = 0; renderFrame();
}
function renderFrame() {
  const f = frames[frameIndex];
  put('frame-position', (frameIndex + 1) + ' / ' + frames.length + ' · ' + f.title);
  put('action', f.action); put('observation', f.observation);
  put('feedback-title', f.kind === 'reflection' ? 'Raw reflection output' : f.kind === 'memory' ? 'Next attempt input memory' : 'Raw environment feedback / recorded event');
  put('signal', f.won === null ? 'won / done: not an env_step signal at this frame' : 'won=' + f.won + ' · done=' + f.done);
  put('source', 'Run: ' + record.run + '\nRun ID: ' + record.run_id + '\nSplit: ' + record.split + '\nTask: ' + record.task_id + '\nCondition: ' + record.condition + ' | selected attempt: ' + attempt.attempt_index + '\nFrame: ' + f.title + '\nSource: ' + record.event_path + ':' + f.line + '\nSelected attempt event lines: ' + attempt.start_event_line + '–' + attempt.end_event_line + '\nEvent-file SHA256: ' + record.event_sha256);
  const step = f.kind === 'step' ? attempt.steps.find(s => s.event_line === f.line) : null;
  byId('model-visible-panel').hidden = !step;
  put('model-visible', step ? step.model_observation : '');
  byId('prev').disabled = frameIndex === 0; byId('next').disabled = frameIndex === frames.length - 1;
}
function chooseAttempt() {
  attempt = record.attempts.find(a => String(a.attempt_index) === attemptSelect.value);
  buildFrames();
}
function chooseCondition() {
  record = records.find(r => r.task_id === taskSelect.value && r.condition === conditionSelect.value);
  attemptSelect.replaceChildren();
  for (const a of record.attempts) option(attemptSelect, String(a.attempt_index), 'Attempt ' + a.attempt_index + ' · success=' + a.success + ' · ' + a.steps.length + ' steps');
  put('record-status', 'Recorded task result: success=' + record.success + ' · first_attempt_success=' + record.first_attempt_success + ' · ' + record.attempts.length + ' attempt(s)');
  chooseAttempt();
}
function chooseTask() {
  const previous = conditionSelect.value;
  conditionSelect.replaceChildren();
  const available = records.filter(r => r.task_id === taskSelect.value).map(r => r.condition);
  for (const condition of ['A', 'B', 'C']) option(conditionSelect, condition, condition + (available.includes(condition) ? '' : ' (not in this export)'), !available.includes(condition));
  conditionSelect.value = available.includes(previous) ? previous : available[0];
  chooseCondition();
}
for (let i = 0; i < tasks.length; i++) option(taskSelect, tasks[i], (i + 1) + '. ' + tasks[i].replace(/^json_2\.1\.1\/valid_unseen\//, '').replace(/\/game\.tw-pddl$/, ''));
put('dataset', 'Split: ' + payload.meta.split + ' · ' + tasks.length + ' tasks · ' + records.length + ' task-condition records · conditions: ' + payload.meta.conditions.join(', ') + '. All records are available; no success filter is applied.');
put('scope', payload.meta.split === 'eval' ? 'Held-out export. Use the complete analysis for performance claims; replay cases are illustrative.' : 'DEVELOPMENT PREVIEW — not held-out evaluation evidence. Final demonstration cases remain undecided.');
put('export-source', 'Export: ' + payload.meta.input_path + '\nExport SHA256: ' + payload.meta.export_sha256 + '\nBuilder SHA256: ' + payload.meta.builder_sha256 + '\nExport purpose: ' + payload.export.purpose);
taskSelect.addEventListener('change', chooseTask); conditionSelect.addEventListener('change', chooseCondition); attemptSelect.addEventListener('change', chooseAttempt);
byId('prev').addEventListener('click', () => { if (frameIndex > 0) { frameIndex--; renderFrame(); } });
byId('next').addEventListener('click', () => { if (frameIndex + 1 < frames.length) { frameIndex++; renderFrame(); } });
byId('next-attempt').addEventListener('click', () => { const next = record.attempts.find(a => a.attempt_index === attempt.attempt_index + 1); if (next) { attemptSelect.value = String(next.attempt_index); chooseAttempt(); } });
chooseTask();
""".strip()

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="__CSP__"><title>P3 · Recorded replay</title><style>__STYLE__</style></head>
<body><main><header><h1>RECORDED REPLAY · P3 ALFWorld</h1>
<p class="notice">记录回放，不是实时 agent。离线展示已保存事件；不会运行模型或环境。</p><p id="dataset"></p><p id="scope" class="notice"></p></header>
<section class="controls" aria-label="Replay selection"><label class="task-control">Task<select id="task"></select></label><label>Condition<select id="condition"></select></label><label>Attempt<select id="attempt"></select></label></section>
<p id="record-status" class="status"></p><p class="muted">A：无跨次反思　B：原始反思　C：修改反思指令。仅可选择当前导出中存在的记录；缺项不计作失败。</p>
<section class="panel"><h2>Source provenance / 当前帧证据</h2><pre id="source" class="source"></pre></section>
<nav class="nav" aria-label="Replay frames"><button id="prev" type="button">Prev</button><span id="frame-position" aria-live="polite"></span><button id="next" type="button">Next</button><button id="next-attempt" type="button">Next attempt</button></nav>
<p id="signal" class="status"></p><div class="grid"><section class="panel"><h2>Action / event</h2><pre id="action"></pre></section><section class="panel"><h2 id="feedback-title"></h2><pre id="observation"></pre></section></div>
<details id="model-visible-panel" class="panel"><summary>模型收到的 observation（与 raw feedback 分开保留）</summary><pre id="model-visible"></pre></details>
<details class="panel"><summary>本轮输入 memory / initial-state fingerprint</summary><pre id="memory-source" class="source"></pre><pre id="input-memory"></pre><pre id="state-source" class="source"></pre></details>
<details class="panel"><summary>本轮反思原文与下一轮实际输入 memory</summary><pre id="reflections"></pre><h2>Next attempt memory</h2><pre id="next-memory-source" class="source"></pre><pre id="next-memory"></pre></details>
<section class="panel"><h2>Export integrity</h2><pre id="export-source" class="source"></pre><p class="muted">SHA256 标识导出时的源文件；离线页面不会自动重新读取 events.jsonl。逐行核对请使用保留的源日志。本页只呈现导出字段，不解析 few-shot prompt，不执行模型内容。</p></section>
<noscript>此离线回放需要浏览器启用 JavaScript；无需网络。</noscript></main>
<script type="application/json" id="replay-data">__DATA__</script><script>__SCRIPT__</script></body></html>
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_export(data):
    require(isinstance(data, dict) and isinstance(data.get("purpose"), str), "Not an event-only export object")
    records = data.get("records")
    require(isinstance(records, list) and bool(records), "Export has no records")
    keys = set()
    for row in records:
        for field in ("run", "run_id", "split", "task_id", "condition", "event_path", "event_sha256"):
            require(isinstance(row.get(field), str), f"Invalid record {field}")
        require(row["condition"] in ("A", "B", "C"), "Unknown condition")
        require(row["split"] in ("dev", "eval"), "Expected dev or eval split")
        require(len(row["event_sha256"]) == 64 and all(c in "0123456789abcdef" for c in row["event_sha256"]), "Invalid event SHA256")
        key = (row["task_id"], row["condition"])
        require(key not in keys, "Duplicate task-condition record")
        keys.add(key)
        require(type(row.get("success")) is bool and type(row.get("first_attempt_success")) is bool, "Missing result flags")
        attempts = row.get("attempts")
        require(isinstance(attempts, list) and bool(attempts), "Record has no attempts")
        require([a["attempt_index"] for a in attempts] == list(range(1, len(attempts) + 1)), "Attempts must be contiguous from 1")
        for attempt in attempts:
            require(isinstance(attempt["initial_observation"], str), "Invalid initial observation")
            require(isinstance(attempt["initial_state"], dict), "Missing initial-state fingerprint")
            require(isinstance(attempt["memory"], list) and all(isinstance(m, str) for m in attempt["memory"]), "Invalid memory")
            start, end = attempt["start_event_line"], attempt["end_event_line"]
            require(type(start) is int and type(end) is int and 0 < start < end, "Invalid event range")
            require(type(attempt["success"]) is bool and isinstance(attempt["termination_reason"], str), "Invalid attempt outcome")
            steps, reflections = attempt["steps"], attempt["reflections"]
            require(isinstance(steps, list) and isinstance(reflections, list), "Invalid event lists")
            lines = []
            for step in steps:
                require(type(step["action_index"]) is int and step["action_index"] > 0, "Invalid action index")
                require(all(isinstance(step[k], str) for k in ("action", "raw_observation", "model_observation")), "Invalid step text")
                require(type(step["won"]) is bool and type(step["done"]) is bool, "Invalid environment flags")
                lines.append(step["event_line"])
            for reflection in reflections:
                require(isinstance(reflection["text"], str), "Invalid reflection text")
                require(type(reflection["output_tokens"]) is int and reflection["output_tokens"] >= 0, "Invalid token count")
                lines.append(reflection["event_line"])
            require(all(type(line) is int and start < line < end for line in lines), "Event outside attempt segment")
            require(lines == sorted(set(lines)), "Events must be unique and ordered")
    splits = {row["split"] for row in records}
    require(len(splits) == 1, "Do not mix development and held-out records")
    return next(iter(splits))


def script_hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def build_html(data, input_path, source_bytes):
    split = validate_export(data)
    payload = {"meta": {"input_path": str(input_path), "export_sha256": hashlib.sha256(source_bytes).hexdigest(),
                        "builder_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                        "split": split, "conditions": sorted({r["condition"] for r in data["records"]})}, "export": data}
    # The inert JSON script cannot be closed by content such as </script>.
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    for character, escaped in [("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")]:
        serialized = serialized.replace(character, escaped)
    csp = f"default-src 'none'; script-src 'sha256-{script_hash(SCRIPT)}'; style-src 'sha256-{script_hash(STYLE)}'; connect-src 'none'; base-uri 'none'; form-action 'none'"
    # Replace data last, so model text cannot substitute template markers.
    return PAGE.replace("__CSP__", csp).replace("__STYLE__", STYLE).replace("__SCRIPT__", SCRIPT).replace("__DATA__", serialized)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("demo/replay.html"))
    parser.add_argument("--expect-split", choices=("dev", "eval"))
    parser.add_argument("--expect-tasks", type=int)
    parser.add_argument("--expect-conditions", nargs="+", choices=("A", "B", "C"))
    parser.add_argument("--overwrite", action="store_true", help="Explicitly replace an earlier generated page")
    args = parser.parse_args()
    if args.output.exists() and not args.overwrite:
        raise FileExistsError(f"Existing replay is preserved: {args.output}; choose a new name or --overwrite")
    source = args.input.read_bytes()
    data = json.loads(source)
    split = validate_export(data)
    tasks = {r["task_id"] for r in data["records"]}
    if args.expect_split:
        require(split == args.expect_split, "Unexpected split")
    if args.expect_tasks is not None:
        require(len(tasks) == args.expect_tasks, "Unexpected task count")
    if args.expect_conditions:
        expected = {(task, condition) for task in tasks for condition in args.expect_conditions}
        require(expected == {(r["task_id"], r["condition"]) for r in data["records"]}, "Incomplete or unexpected task-condition grid")
    html = build_html(data, args.input, source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w" if args.overwrite else "x", encoding="utf-8") as output:
        output.write(html)
    print(json.dumps({"output": str(args.output), "split": split, "tasks": len(tasks), "records": len(data["records"]),
                      "export_sha256": hashlib.sha256(source).hexdigest()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
