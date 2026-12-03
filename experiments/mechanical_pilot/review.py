"""Inspect collection status and export only explicitly reviewed teacher turns.

This is dataset curation, not training. A review cannot make failed checks pass.
The exporter preserves the EXACT prompt seen by the teacher rather than trying
to reconstruct hidden context from a human-readable conversation transcript.
"""
import argparse
import hashlib
import json
from pathlib import Path
from .matrix import dump


def read_trace(path):
    previous='0'*64
    rows=[]
    for sequence,line in enumerate(Path(path).read_text().splitlines()):
        row=json.loads(line); digest=row.pop('sha256')
        actual=hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        if actual!=digest or row['previous_sha256']!=previous or row['sequence']!=sequence:
            raise ValueError('Trace integrity failure: '+str(path))
        row['sha256']=digest; rows.append(row); previous=digest
    return rows


def eligible(directory):
    directory=Path(directory)
    if not (directory/'checks.json').exists() or not (directory/'review.json').exists(): return False
    checks=json.loads((directory/'checks.json').read_text())
    review=json.loads((directory/'review.json').read_text())
    rows=read_trace(directory/'trace.jsonl')
    # Bind the review to a complete, immutable trace; editing/re-running invalidates it.
    return bool(rows and rows[0].get('actor','teacher')=='teacher' and rows[-1]['event']=='case_finished' and checks==rows[-1].get('summary') and checks['automatic_pass']
                and review.get('trace_sha256')==rows[-1]['sha256']
                and review.get('decision')=='accept' and review.get('reviewer')
                and review.get('reviewed_at') and review.get('notes')
                and all(review.get(k) is True for k in (
                    'all_turns_read','tool_calls_checked','claims_grounded',
                    'clarification_behavior_correct','native_evidence_checked')))


def summarize(root):
    root=Path(root)
    manifest=json.loads((root/'manifest.json').read_text())
    rows=[]
    for case in manifest['cases']:
        directory=root/'runs'/case['id']
        checks_path=directory/'checks.json'
        checks=json.loads(checks_path.read_text()) if checks_path.exists() else {}
        rows.append(dict(case_id=case['id'],split=case['split'],pattern=case['pattern'],
                         outcome=checks.get('outcome','interrupted' if directory.exists() else 'not_run'),
                         automatic_pass=checks.get('automatic_pass',False),reviewed_accepted=eligible(directory)))
    result=dict(planned=len(rows),completed=sum(r['outcome'] in ('completed','setup_completed') for r in rows),
                staged_awaiting_worker=sum(r['outcome']=='awaiting_worker' for r in rows),
                attempted=sum(r['outcome']!='not_run' for r in rows),
                reviewed_accepted=sum(r['reviewed_accepted'] for r in rows),cases=rows,training_managed_separately=True)
    dump(root/'collection-status.json',result)
    return result


def export(root,destination):
    from gradio_app.chat_agent import Decision
    root,destination=Path(root),Path(destination)
    status=summarize(root)
    destination.mkdir(parents=True,exist_ok=False)
    counts={split:0 for split in ('train','validation','test')}
    for case in status['cases']:
        if not case['reviewed_accepted']: continue
        rows=read_trace(root/'runs'/case['case_id']/'trace.jsonl')
        requests={r['call']:r for r in rows if r['event']=='teacher_request'}
        for row in rows:
            if row['event']!='teacher_response': continue
            raw=row['text'].strip()
            if raw.startswith('```json') and raw.endswith('```'): raw=raw[7:-3].strip()
            try: Decision.model_validate_json(raw)
            except ValueError: continue
            request=requests[row['call']]
            sample={'case_id':case['case_id'],'call':row['call'],'split':case['split'],
                    'teacher':request['requested_model'],'source_trace_sha256':rows[-1]['sha256'],
                    'messages':[{'role':'user','content':request['prompt']},{'role':'assistant','content':raw}]}
            with (destination/(case['split']+'.jsonl')).open('a') as f: f.write(json.dumps(sample)+'\n')
            counts[case['split']]+=1
    dump(destination/'export.json',dict(samples=counts,training_started=False,
        format='Exact Studio prompt / structured teacher decision pairs. Not yet converted to any Qwen chat template.',
        provenance_review='Confirm teacher-provider data-use terms before any downstream training.'))
    return counts


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['status','export']); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--destination',type=Path); a=p.parse_args()
    if a.command=='export':
        if not a.destination: p.error('--destination required')
        print(json.dumps(export(a.output,a.destination),indent=2))
    else:
        result=summarize(a.output); print(json.dumps({k:v for k,v in result.items() if k!='cases'},indent=2))


if __name__=='__main__': main()
