"""Protocol checks with fake model/environment; do not require GPU packages."""
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('runner',Path(__file__).resolve().parents[1]/'scripts/run_experiment.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)


class FakeEnv:
    def __init__(self,path,won=False): self.path=path;self.won=won
    def seed(self,n): pass
    def reset(self): return ['Banner\n\nRoom. Your task is to put apple on table.'],{'extra.gamefile':[self.path]}
    def step(self,actions): return ['Nothing happens.'],[0],[True],{'won':[self.won]}
    def close(self): pass


class FakeFactory:
    def __init__(self,won=False): self.won=won
    def init_env(self,batch_size): return FakeEnv(self.game_files[0],self.won)


class FakeModel:
    def __init__(self): self.prompts=[]
    def budget_check(self): pass
    def generate(self,prompt,max_tokens,purpose,log,task_id,attempt,index):
        self.prompts.append((purpose,attempt,index,prompt))
        raw='look' if purpose=='action' else 'Find the apple again after restart.'
        log.add('model_call',call_id=r.uuid.uuid4().hex,purpose=purpose,attempt_index=attempt,
                input_tokens=100,output_tokens=4,wall_seconds=.2,status='ok')
        return raw


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.game=self.root/'pick_and_place_simple'/'game.tw-pddl';self.game.parent.mkdir();self.game.write_text('{}')
        self.task={'task_id':'pick_and_place_simple/game.tw-pddl','gamefile':str(self.game),'category':'pick_and_place_simple','gamefile_sha256':r.digest_file(self.game)}
        self.args=SimpleNamespace(output=str(self.root/'out'),resume=False,data_root=str(self.root),
                 eligible_games=[str(self.game)],max_attempts=3,max_actions=30,seed=4051,
                 action_max_tokens=128,reflection_max_tokens=256,c_instruction='Ground your next plan in observed evidence.')
        Path(self.args.output).mkdir();self.reused=r.load_reused_code()
    def tearDown(self): self.temp.cleanup()
    def run_case(self,cond,model=None,won=False):
        return r.run_task(self.args,self.task,cond,model or FakeModel(),FakeFactory(won),self.reused,'test-session')
    def test_done_is_not_success_and_same_first_prompt(self):
        a,b=FakeModel(),FakeModel();ra=self.run_case('A',a);rb=self.run_case('B',b)
        self.assertFalse(ra['success']);self.assertFalse(rb['success'])
        self.assertEqual(len(ra['attempts']),3);self.assertEqual(ra['cost']['model_calls'],3)
        self.assertEqual(rb['cost']['model_calls'],5)
        self.assertEqual(a.prompts[0][3],b.prompts[0][3])
        self.assertTrue(all(x['termination_reason']=='environment_done_without_win' for x in rb['attempts']))
        self.assertNotIn('Your memory',a.prompts[-1][3]);self.assertIn('Your memory',b.prompts[-1][3])
    def test_success_stops_retry_and_no_reflection(self):
        model=FakeModel();result=self.run_case('B',model,won=True)
        self.assertTrue(result['first_attempt_success']);self.assertEqual(len(result['attempts']),1)
        self.assertEqual([p[0] for p in model.prompts],['action'])
    def test_completed_results_immutable(self):
        self.run_case('A');self.args.resume=True;model=FakeModel();self.run_case('A',model)
        self.assertEqual(model.prompts,[])
    def test_interruption_does_not_inject_uncommitted_reflection(self):
        original=r.EventLog.add
        def injected(log,typ,**fields):
            if typ=='attempt_end': raise KeyboardInterrupt('fake crash after reflection')
            return original(log,typ,**fields)
        with patch.object(r.EventLog,'add',injected):
            with self.assertRaises(KeyboardInterrupt): self.run_case('B')
        folder=r.task_result_dir(self.args.output,self.task['task_id'],'B')
        cp=json.loads((folder/'checkpoint.json').read_text());self.assertEqual(cp['memory'],[]);self.assertEqual(cp['attempts'],[])
        self.args.resume=True;model=FakeModel();result=self.run_case('B',model)
        self.assertNotIn('Your memory',model.prompts[0][3]);self.assertEqual(result['cost']['model_calls'],7)
    def test_manifest_hash_enforced(self):
        self.game.write_text('{"changed":true}')
        with self.assertRaises(RuntimeError):self.run_case('A')
    def test_vendor_files_match(self): self.assertGreater(len(r.verify_vendor()),5)
    def test_c_retains_examples_history_and_previous_memory(self):
        _,builder,_=self.reused;hist='Here is the task:\nA failed attempt.';memory=['Find the apple.']
        b=r.reflection_prompt(hist,memory,'B',builder,None)
        c=r.reflection_prompt(hist,memory,'C',builder,self.args.c_instruction)
        self.assertEqual(b.split('Here are two examples:',1)[1],c.split('Here are two examples:',1)[1])
    def test_v2_action_prefill_and_unchanged_reflection_framing(self):
        class Tokenizer:
            def apply_chat_template(self,messages,**kwargs):
                self.messages=messages;self.kwargs=kwargs;return 'rendered-exactly'
        tokenizer=Tokenizer();prompt='Original examples and history\n>'
        messages,rendered,backend,prefill=r.render_model_input(tokenizer,prompt,'action')
        self.assertEqual(messages,[{'role':'user','content':prompt},{'role':'assistant','content':'>'}])
        self.assertEqual(rendered,'rendered-exactly>');self.assertEqual(backend,'chat_assistant_prefill_v2_boundary_fix');self.assertEqual(prefill,'>')
        self.assertEqual(tokenizer.messages,[{'role':'user','content':prompt}])
        self.assertEqual(tokenizer.kwargs,{'tokenize':False,'add_generation_prompt':True})
        reflection='Original reflection query\nNew plan:'
        messages,rendered,backend,prefill=r.render_model_input(tokenizer,reflection,'reflection')
        self.assertEqual(messages,[{'role':'user','content':reflection}]);self.assertIsNone(prefill)
        self.assertEqual(backend,'chat_generation_prompt')
        self.assertEqual(tokenizer.kwargs,{'tokenize':False,'add_generation_prompt':True})


class ShardingTests(unittest.TestCase):
    def test_disjoint_union_manifest_order_and_default(self):
        tasks=[{'task_id':f't{i}','gamefile':f'g{i}'} for i in range(30)]
        left=r.select_tasks(tasks,2,0);right=r.select_tasks(tasks,2,1)
        self.assertEqual(left,tasks[::2]);self.assertEqual(right,tasks[1::2])
        self.assertEqual({t['task_id'] for t in left}&{t['task_id'] for t in right},set())
        self.assertEqual({t['task_id'] for t in left+right},{t['task_id'] for t in tasks})
        self.assertEqual(r.select_tasks(tasks),tasks)
    def test_limit_after_sharding_and_maximum_valid_shard(self):
        tasks=['a','b','c','d','e']
        self.assertEqual([t['task_id'] for t in r.select_tasks(tasks,2,1,1)],['b'])
        self.assertEqual([t['task_id'] for t in r.select_tasks(tasks,5,4)],['e'])
    def test_invalid_bounds(self):
        for shards,index in [(0,0),(-1,0),(2,-1),(2,2),(4,0)]:
            with self.subTest(shards=shards,index=index):
                with self.assertRaises(ValueError):r.select_tasks(['a','b','c'],shards,index)
        with self.assertRaises(ValueError):r.select_tasks(['a'],1,0,0)


if __name__=='__main__':unittest.main()
