#!/usr/bin/env python3
"""Real local Qwen tokenizer integration check. No model/GPU is loaded.

Run with the same Python/transformers installation as the experiment:
python tests/check_qwen_framing.py --model models/Qwen2.5-7B-Instruct
"""
import argparse
import importlib.util
import json
from pathlib import Path
import transformers
from transformers import AutoTokenizer

parser=argparse.ArgumentParser()
parser.add_argument('--model',required=True)
args=parser.parse_args()
spec=importlib.util.spec_from_file_location('runner',Path(__file__).resolve().parents[1]/'scripts/run_experiment.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
tokenizer=AutoTokenizer.from_pretrained(args.model,local_files_only=True,trust_remote_code=False)
History,builder,prompts=r.load_reused_code()
base=r.action_base_prompt({'task_id':'pick_and_place_simple/test','gamefile':'pick_and_place_simple/game.tw-pddl'},prompts)
history=History(base,'You are in a room. Your task is to: put an apple on a table.',[],[])
history.reset()
prompt=str(history)+'>'
messages,rendered,backend,prefill=r.render_model_input(tokenizer,prompt,'action')
expected_boundary='<|im_start|>assistant\n>'
assert rendered.endswith(expected_boundary),repr(rendered[-160:])
assistant_tail=rendered.rsplit('<|im_start|>assistant\n',1)[1]
assert assistant_tail=='>',repr(assistant_tail)
assert '<|im_end|>' not in assistant_tail,repr(assistant_tail)
assert rendered==tokenizer.apply_chat_template([{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True)+'>'
assert messages[0]['content']==prompt and messages[-1]=={'role':'assistant','content':'>'}
ids=tokenizer.encode(rendered,add_special_tokens=False)
assert ids[-1]!=tokenizer.eos_token_id,(ids[-5:],tokenizer.eos_token_id)
assert tokenizer.decode(ids,skip_special_tokens=False).endswith(expected_boundary)
reflection=builder(str(history)+'\n\nSTATUS: FAIL',[])
rm,rr,rb,rp=r.render_model_input(tokenizer,reflection,'reflection')
assert rr==tokenizer.apply_chat_template([{'role':'user','content':reflection}],tokenize=False,add_generation_prompt=True)
assert rr.endswith('<|im_start|>assistant\n'),repr(rr[-160:])
assert rp is None and rb=='chat_generation_prompt'
print(json.dumps({'passed':True,'transformers_version':transformers.__version__,
                  'tokenizer':str(Path(args.model).resolve()),'action_backend':backend,
                  'action_tail':rendered[-110:],'action_input_tokens':len(ids),
                  'last_token_id':ids[-1],'eos_token_id':tokenizer.eos_token_id,
                  'reflection_tail':rr[-70:]},ensure_ascii=False,indent=2))
