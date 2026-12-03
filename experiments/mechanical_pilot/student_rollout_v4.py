"""Evaluate Qwen in the actual Studio action/confirmation/state loop.

Fresh held-out workspaces, same scripted users and native observer as the teacher.
These records are student evaluations and can never enter the teacher exporter.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import Request,urlopen
from .matrix import dump
from .runner_v4 import collect_case,load_config,now,preflight
from .student_prompt_v4 import project,VERSION


def http_json(url,data=None):
    request=Request(url,data=json.dumps(data).encode() if data is not None else None,
                    headers={'Content-Type':'application/json'})
    with urlopen(request,timeout=300) as response:return json.load(response)


class Student:
    def __init__(self,trace,url,metadata,budget=20):
        self.trace=trace;self.url=url;self.metadata=metadata;self.calls=0;self.budget=budget;self.unavailable=False
    def complete(self,session,prompt):
        if self.calls>=self.budget:
            self.trace.add('student_budget_exhausted',budget=self.budget)
            raise ValueError('Student evaluation call budget reached; no successful completion inferred')
        self.calls+=1
        messages=project(prompt)
        self.trace.add('student_request',call=self.calls,prompt=prompt,messages=messages,projection=VERSION,model=self.metadata)
        try:
            result=http_json(self.url+'/complete',{'messages':messages})
            if result['model']!=self.metadata:raise ValueError('Student model changed during evaluation')
            self.trace.add('student_response',call=self.calls,text=result['output'],seconds=result['seconds'],
                           prompt_tokens=result['prompt_tokens'],peak_gb=result['peak_gb'])
            return result['output']
        except Exception as exc:
            self.unavailable=True;self.trace.add('student_error',call=self.calls,error=str(exc));raise


def prepare(source,output,ids):
    manifest=json.loads((source/'manifest.json').read_text());by_id={c['id']:c for c in manifest['cases']}
    cases=[by_id[i] for i in ids]
    if len(set(ids))!=len(ids):raise ValueError('Duplicate benchmark case')
    if any(c['split']=='train' for c in cases):raise ValueError('Student benchmarks must be held out')
    used={c['geometry_id'] for c in cases};geometries=[g for g in manifest['geometries'] if g['id'] in used]
    output.mkdir(parents=True,exist_ok=False)
    for g in geometries:
        target=output/g['step'];target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source/g['step'],target)
        if hashlib.sha256(target.read_bytes()).hexdigest()!=g['sha256']:raise ValueError('CAD digest mismatch')
    frozen=dict(version='student-rollout-v4-imperative-user',source=str(source.resolve()),projection=VERSION,
                cases=deepcopy(cases),geometries=deepcopy(geometries))
    dump(output/'manifest.json',frozen)
    return frozen


def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--ids',nargs='+',required=True)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--port',type=int,default=8792)
    p.add_argument('--native',action='store_true',help='Allow real solver execution after scripted user approval')
    a=p.parse_args();load_config(a.config)
    url='http://127.0.0.1:'+str(a.port);metadata=http_json(url+'/health')
    manifest=prepare(a.source.resolve(),a.output.resolve(),a.ids)
    if not a.native and any(c['task']!='setup_only' for c in manifest['cases']):
        raise ValueError('Solving scenarios require explicit --native; use setup-only cases for state-only evaluation')
    if a.native:
        ready=preflight(a.output)
        if not ready['ok']:raise ValueError('Native worker preflight failed: '+str(ready))
    provenance=dict(actor='student',time=now(),model=metadata,projection=VERSION,teacher_training_eligible=False,
        manifest_sha256=hashlib.sha256((a.output/'manifest.json').read_bytes()).hexdigest(),
        sources={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in Path('experiments/mechanical_pilot').glob('*.py')})
    dump(a.output/'provenance.json',provenance)
    geometries={g['id']:g for g in manifest['geometries']};results=[]
    for case in manifest['cases']:
        print('STUDENT '+case['id'],flush=True)
        result=collect_case(a.output,case,geometries[case['geometry_id']],provenance=provenance,actor='student',
            model_factory=lambda trace:Student(trace,url,metadata),max_turns=16)
        results.append(result);dump(a.output/'rollout-results.json',results)
        print(json.dumps(result),flush=True)
        if result['outcome'] in ('student_unavailable','recovery_required','infrastructure_error'):break
    dump(a.output/'rollout-summary.json',dict(cases=len(results),planned=len(manifest['cases']),
        automatic_pass=sum(r['automatic_pass'] for r in results),manual_review_required=True,teacher_training_eligible=False))


if __name__=='__main__':main()
