"""Compact, complete dialogue packets; never automatically approve a review."""
from pathlib import Path
import argparse
import json
from .review import read_trace
from .student_prompt_v5 import project as project_v5
from .student_prompt_v6 import project as project_v6
from .correction_data import target_exclusion


def packet(directory):
    rows=read_trace(directory/'trace.jsonl')
    if rows[-1]['event']!='case_finished':raise ValueError('Conversation still running')
    events=[];current=None
    for r in rows:
        event=r['event']
        if event=='user_event':events.append(dict(user=r['text'],phase=r['phase'],disclosed=r['disclosed_fields'],approval=r['approval']))
        elif event=='user_selection':events.append(dict(click=r['role'],face=r['face_key']))
        elif event=='model_input':
            messages=(project_v6 if r['projection']=='mechanical-student-v6-explicit-proposals' else project_v5)(r['raw_host_prompt'])
            if messages!=r['messages']:raise ValueError('Actual model input differs from projection')
            data=json.loads(messages[1]['content'].split('\n',1)[1]);context=data['context']
            current=dict(call=r['call'],before=dict(analysis=context['analysis'],
                conditions=[{k:c[k] for k in ('handle','faceKey','type','values')} for c in context['boundaryConditions']],
                selected=(context.get('selectedFace') or {}).get('key')),observations=data['toolObservationsThisTurn'])
        elif event in ('teacher_response','student_response'):
            text=r['text'].strip()
            if text.startswith('```json') and text.endswith('```'):text=text[7:-3].strip()
            try:decision=json.loads(text)
            except ValueError:decision={'invalid_json':text}
            if current is None:raise ValueError('Response without input')
            current.update(response=decision,filter_reason=target_exclusion(decision))
            # Full latest state/observations remain in raw trace. Condense
            # repeated state to its revision marker; never omit tool errors.
            current['observations']=[{k:v for k,v in o.items() if k!='result'} for o in current['observations']]
            events.append(current);current=None
        elif event=='tool_result' and not r.get('fixture'):
            events.append(dict(tool=r['tool'],ok=r['ok'],error=r.get('error')))
        elif event=='participant_response':
            events.append(dict(participant=r['response']))
        elif event=='participant_error':events.append(dict(participant_error=r['error']))
    return dict(case=directory.name,trace_sha256=rows[-1]['sha256'],checks=rows[-1]['summary'],events=events)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directories',type=Path,nargs='+');a=p.parse_args()
    for directory in a.directories:print(json.dumps(packet(directory),ensure_ascii=False))
