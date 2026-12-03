"""Collect independent chat prefixes concurrently, without any solver access.

Every child uses stage_only's two independent execution gates. Native CAD imports
use separate processes. This does not run native simulations or approve reviews.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import hashlib
import importlib.metadata
import json
import multiprocessing
from pathlib import Path
import os
import subprocess
import sys
import uuid
from collections import Counter

from .matrix import dump
from .runner import collect_case, load_config, now


def diversity_order(cases, existing):
    """Cover distinct family/loading/disclosure cells before their repeats."""
    def cell(c):return (c['family'],c['experiment'],c['explicitness'])
    counts=Counter(cell(c) for c in existing)
    style_order=['stepwise','user_selection','correction','missing_value','ambiguous_direction','complete']
    result=[];remaining=list(cases)
    while remaining:
        chosen=min(remaining,key=lambda c:(counts[cell(c)],style_order.index(c['explicitness']),c['experiment'],c['geometry_id']))
        result.append(chosen);remaining.remove(chosen);counts[cell(chosen)]+=1
    return result


def stage_one(root, config, case, geometry, provenance):
    load_config(config)
    return collect_case(root,case,geometry,stage_only=True,provenance=provenance)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--exclude',nargs='*',default=[])
    p.add_argument('--workers',type=int,choices=(1,2,3),default=3)
    p.add_argument('--stop-file',type=Path,help='Finish active prefixes and stop scheduling when this file exists')
    p.add_argument('--limit',type=int,default=100)
    args=p.parse_args()
    root=args.output.resolve(); config=args.config.resolve()
    load_config(config)
    manifest=json.loads((root/'manifest.json').read_text())
    known={c['id'] for c in manifest['cases']}
    if not set(args.exclude)<=known: p.error('Unknown excluded case')
    if not 1<=args.limit<=300:p.error('Limit must be 1..300')
    available=[c for c in manifest['cases'] if c['id'] not in args.exclude and not (root/'runs'/c['id']).exists()]
    if manifest.get('version')=='mechanical-diversity-v2':
        available=diversity_order(available,[c for c in manifest['cases'] if (root/'runs'/c['id']).exists()])
    cases=iter(available[:args.limit])
    geometries={g['id']:g for g in manifest['geometries']}
    code_root=Path(__file__).resolve().parents[2]
    provenance=dict(started_at=now(),requested_teacher=os.environ['CAD_CHAT_MODEL'],
        provider=os.environ['CAD_CHAT_PROVIDER_ID'],python=sys.version,stage_only=True,resume=False,
        packages={k:importlib.metadata.version(k) for k in ('cadquery-ocp','pydantic','numpy')},
        git_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=code_root,text=True).strip(),
        git_diff_sha256=hashlib.sha256(subprocess.check_output(['git','diff'],cwd=code_root)).hexdigest(),
        sources={str(path.relative_to(code_root)):hashlib.sha256(path.read_bytes()).hexdigest()
                 for folder in ('gradio_app','mechanical','experiments/mechanical_pilot')
                 for path in (code_root/folder).glob('*.py')},training_started=False)
    dump(root/'provenance'/('staging-'+uuid.uuid4().hex+'.json'),provenance)
    # Do not replace the sequential collector's root provenance while it runs.
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('spawn')) as pool:
        active={}; stopped=False; completed=0
        def enqueue():
            nonlocal stopped
            if args.stop_file and args.stop_file.exists(): stopped=True; return
            case=next(cases,None)
            if case is None: return
            print('STAGE '+case['id'],flush=True)
            future=pool.submit(stage_one,root,config,case,geometries[case['geometry_id']],provenance)
            active[future]=case['id']
        for _ in range(args.workers): enqueue()
        while active:
            done,_=wait(active,return_when=FIRST_COMPLETED)
            for future in done:
                cid=active.pop(future)
                try:
                    result=future.result()
                    print(json.dumps({k:result[k] for k in ('case_id','outcome','teacher_calls','worker_attempts')}),flush=True)
                    if result['outcome'] in ('teacher_unavailable','recovery_required'): stopped=True
                except Exception as exc:
                    print(json.dumps({'case_id':cid,'collector_error':str(exc)}),flush=True); stopped=True
                completed+=1
                if not stopped: enqueue()
    print(json.dumps({'stage_batch_finished':True,'cases_processed':completed,'stopped':stopped,'training_started':False}),flush=True)
    return 2 if stopped else 0


if __name__=='__main__': raise SystemExit(main())
