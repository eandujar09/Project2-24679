"""Bounded sequential native queue; never labels reviews or launches training.

Independent prefix collection may keep adding staged cases. Only complete,
never-submitted checkpoints qualify. Stop files are honored between native jobs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from .matrix import dump
from .review import read_trace
from .runner import load_config,now
from .stage_batch import diversity_order


def assert_settled(root):
    for path in Path(root).glob('runs/*/trace.jsonl'):
        rows=read_trace(path)
        sent={r['attempt'] for r in rows if r['event']=='worker_submission'}
        received={r['attempt'] for r in rows if r['event']=='worker_result'}
        resolved=set()
        resolution_file=path.parent/'recovery-resolution.json'
        if resolution_file.exists():
            resolution=json.loads(resolution_file.read_text())
            if resolution.get('source_trace_sha256')!=rows[-1]['sha256']:
                raise ValueError('Stale recovery resolution: '+str(path))
            report_path=(path.parent/resolution['report']).resolve()
            if not report_path.is_relative_to(path.parent.resolve()):raise ValueError('Invalid recovery report path')
            data=report_path.read_bytes();report=json.loads(data)
            attempt=resolution['attempt']
            submission=next(r for r in rows if r['event']=='worker_submission' and r['attempt']==attempt)
            if (hashlib.sha256(data).hexdigest()!=resolution['report_sha256']
                    or report.get('status') not in ('succeeded','failed')
                    or report.get('programSHA256')!=submission['executed_program_sha256']
                    or report.get('jobId')!=resolution['job_id']
                    or report.get('submissionSHA256')!=resolution['submission_sha256']
                    or report.get('recovery',{}).get('worker_lock_acquired') is not True
                    or report.get('recovery',{}).get('resubmitted') is not False):
                raise ValueError('Incomplete recovery evidence: '+str(path))
            resolved.add(attempt)
        if sent!=received|resolved:raise ValueError('Unsettled native submission: '+str(path))
        p=path.parent/'checks.json'
        if p.exists() and json.loads(p.read_text())['outcome']=='recovery_required' and not resolved:
            raise ValueError('Explicit recovery required: '+str(path))


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--wait-pid',type=int)
    p.add_argument('--previous-root',type=Path);p.add_argument('--stop-file',type=Path,required=True)
    p.add_argument('--limit',type=int,default=100);p.add_argument('--hours',type=float,default=9)
    a=p.parse_args();load_config(a.config)
    if not 1<=a.limit<=100 or not 0<a.hours<=12:raise ValueError('Bounded queue requires 1..100 cases and <=12 hours')
    start=time.monotonic();deadline=start+a.hours*3600
    if a.wait_pid:
        print('Waiting for existing native collector '+str(a.wait_pid),flush=True)
        while time.monotonic()<deadline:
            if a.stop_file.exists():return
            try:os.kill(a.wait_pid,0)
            except ProcessLookupError:break
            time.sleep(10)
        else:return
    if a.previous_root:assert_settled(a.previous_root)
    root=a.output.resolve();manifest=json.loads((root/'manifest.json').read_text())
    count=0;events=[]
    while count<a.limit and time.monotonic()<deadline and not a.stop_file.exists():
        if shutil.disk_usage(root).free<8*1024**3:raise ValueError('Less than 8 GiB free; stop before another native job')
        cases=[];attempted=[]
        for case in manifest['cases']:
            d=root/'runs'/case['id'];check=d/'checks.json'
            if not check.exists():continue
            outcome=json.loads(check.read_text())['outcome']
            if outcome=='awaiting_worker':cases.append(case)
            elif outcome in ('completed','worker_failed_or_incomplete','infrastructure_error','recovery_required'):attempted.append(case)
        if not cases:
            time.sleep(10);continue
        # New families first; then balanced loading and disclosure cells.
        tested_families={c['family'] for c in attempted}
        calibration=[c for c in cases if c['family'] not in tested_families and c['experiment']=='force_z' and c['explicitness']=='complete']
        case=sorted(calibration,key=lambda c:c['geometry_id'])[0] if calibration else diversity_order(cases,attempted)[0]
        print('NATIVE QUEUE '+case['id'],flush=True)
        # A fresh process loads one consistent harness version per case. The
        # runner records the hashes of that version before collecting evidence.
        code=subprocess.run([sys.executable,'-u','-m','experiments.mechanical_pilot.runner','run',
            '--output',str(root),'--config',str(a.config.resolve()),'--ids',case['id'],
            '--limit','1','--resume','--stop-file',str(a.stop_file.resolve())],check=False).returncode
        events.append(dict(case_id=case['id'],return_code=code,time=now()));count+=1
        dump(root/'native-queue-status.json',dict(events=events,cases_processed=count,limit=a.limit,manual_review_required=True))
        if code:raise ValueError('Collector stopped for recovery/infrastructure review')
    print(json.dumps({'queue_finished':True,'cases_processed':count,'stopped':a.stop_file.exists()}),flush=True)


if __name__=='__main__':main()
