"""Replay integrity/security and full-navigation checks; no model or environment."""
import copy
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_demo", ROOT / "scripts/build_demo.py")
demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(demo)


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.active = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = {"attributes": dict(attrs), "text": ""}
            self.scripts.append(self.active)

    def handle_data(self, data):
        if self.active is not None:
            self.active["text"] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = None


# Executes the page's pure rendering/navigation code against a minimal DOM stub.
# This is a unit harness, not a substitute for the separate real-browser check.
NODE_HARNESS = r"""
const vm = require('node:vm'), assert = require('node:assert/strict');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
class Element {
  constructor() { this.children=[]; this.textContent=''; this.handlers={}; this.disabled=false; this.hidden=false; this._value=undefined; }
  append(node) { this.children.push(node); }
  replaceChildren() { this.children=[]; this._value=undefined; }
  addEventListener(name, handler) { this.handlers[name]=handler; }
  get value() { return this._value === undefined ? (this.children.find(c=>!c.disabled)?.value || '') : this._value; }
  set value(v) { this._value=v; }
}
const elements = new Map();
const doc = {getElementById(id) { if (!elements.has(id)) elements.set(id,new Element()); return elements.get(id); }, createElement() { return new Element(); }};
doc.getElementById('replay-data').textContent=JSON.stringify(input.payload);
const context = vm.createContext({document:doc});
vm.runInContext(input.script,context);
const get = id => doc.getElementById(id);
const fire = (id,value) => { get(id).value=value;get(id).handlers.change(); };
let nFrames=0,nAttempts=0;
for (const r of input.payload.export.records) {
  fire('task',r.task_id);fire('condition',r.condition);
  for (const a of r.attempts) {
    fire('attempt',String(a.attempt_index));nAttempts++;
    assert.equal(get('observation').textContent,a.initial_observation);
    assert.equal(get('input-memory').textContent,a.memory.length ? a.memory.join('\n\n--- memory boundary ---\n\n') : '(empty memory)');
    for (const s of a.steps) {
      get('next').handlers.click();
      assert.equal(get('action').textContent,s.action);assert.equal(get('observation').textContent,s.raw_observation);
      assert.equal(get('model-visible').textContent,s.model_observation);
      assert.ok(get('signal').textContent.includes('won='+s.won));
      assert.ok(get('source').textContent.includes(r.event_path+':'+s.event_line));nFrames++;
    }
    for (const reflection of a.reflections) {
      get('next').handlers.click();assert.equal(get('observation').textContent,reflection.text);
      assert.ok(get('source').textContent.includes(r.event_path+':'+reflection.event_line));nFrames++;
    }
    get('next').handlers.click();assert.ok(get('observation').textContent.includes(String(a.success)));
    const next = r.attempts.find(x=>x.attempt_index===a.attempt_index+1);
    if (next) {
      get('next').handlers.click();
      assert.equal(get('observation').textContent,get('next-memory').textContent);
      assert.ok(get('source').textContent.includes(r.event_path+':'+next.start_event_line));
      assert.equal(get('next').disabled,true);
      get('prev').handlers.click();assert.ok(get('observation').textContent.includes(String(a.success)));
      get('next-attempt').handlers.click();assert.equal(get('observation').textContent,next.initial_observation);
    } else {assert.equal(get('next-attempt').disabled,true);assert.equal(get('next').disabled,true);}
  }
}
assert.equal(get('task').children.length,new Set(input.payload.export.records.map(r=>r.task_id)).size);
console.log(JSON.stringify({records:input.payload.export.records.length,attempts:nAttempts,step_and_reflection_frames:nFrames}));
"""


@unittest.skipUnless((ROOT / "outputs/dev-ab-v2-trajectories.json").is_file(),
                     "Bundled development trajectory export required")
class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "outputs/dev-ab-v2-trajectories.json").read_bytes()
        cls.data = json.loads(cls.source)

    def test_roundtrip_retains_every_record_and_failure(self):
        page = demo.build_html(self.data, "outputs/dev-ab-v2-trajectories.json", self.source)
        parser = Scripts(); parser.feed(page)
        self.assertEqual(len(parser.scripts), 2)
        payload = json.loads(parser.scripts[0]["text"])
        self.assertEqual(payload["export"], self.data)
        self.assertEqual(len(payload["export"]["records"]), 20)
        self.assertTrue(any(not r["success"] for r in payload["export"]["records"]))
        self.assertEqual(parser.scripts[1]["text"], demo.SCRIPT)
        self.assertNotIn("innerHTML", demo.SCRIPT)
        self.assertNotIn("fetch(", demo.SCRIPT)

    def test_hostile_model_text_remains_inert_and_unchanged(self):
        data = copy.deepcopy(self.data)
        hostile = '</script><script>globalThis.PWNED=1</script><img src=x onerror="alert(1)">& __DATA__ __SCRIPT__\u2028'
        data["records"][0]["attempts"][0]["steps"][0]["action"] = hostile
        parser = Scripts(); parser.feed(demo.build_html(data, "input.json", self.source))
        self.assertEqual(len(parser.scripts), 2)
        self.assertNotIn("<", parser.scripts[0]["text"])
        payload = json.loads(parser.scripts[0]["text"])
        self.assertEqual(payload["export"]["records"][0]["attempts"][0]["steps"][0]["action"], hostile)

    def test_duplicate_and_mixed_split_rejected(self):
        data = copy.deepcopy(self.data);data["records"].append(data["records"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            demo.validate_export(data)
        data = copy.deepcopy(self.data);data["records"][0]["split"] = "eval"
        with self.assertRaisesRegex(ValueError, "mix"):
            demo.validate_export(data)

    def test_cli_rejects_missing_condition_without_writing_page(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "replay.html"
            result = subprocess.run([sys.executable, str(ROOT / "scripts/build_demo.py"),
                "--input", str(ROOT / "outputs/dev-ab-v2-trajectories.json"),
                "--output", str(output), "--expect-tasks", "10",
                "--expect-conditions", "A", "B", "C"], text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Incomplete or unexpected task-condition grid", result.stderr)
            self.assertFalse(output.exists())

    @unittest.skipUnless(shutil.which("node"), "Node required only for DOM unit harness")
    def test_all_real_records_and_frames_navigate_without_rewriting(self):
        parser=Scripts();parser.feed(demo.build_html(self.data, "input.json", self.source))
        result=subprocess.run(["node", "-e", NODE_HARNESS], input=json.dumps({"payload":json.loads(parser.scripts[0]["text"]),"script":demo.SCRIPT}), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary=json.loads(result.stdout)
        self.assertEqual(summary["records"],20)
        self.assertGreater(summary["step_and_reflection_frames"],100)


if __name__ == "__main__":
    unittest.main()
