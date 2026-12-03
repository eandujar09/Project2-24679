"""Review-gated new targets plus deterministic replay; never read evaluation data."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
from .student_prompt_v6 import project, scoped_target, VERSION
from .review import read_trace
from .matrix import dump


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def target_exclusion(decision):
    action=decision.get('action');reply=decision.get('reply','')
    if action and ('?' in reply or decision.get('awaiting_selection')):
        return 'question_attached_to_internal_action'
    if action and action['tool'] in ('apply_condition','set_analysis','remove_condition'):
        if re.search(r'\b(?:saved|applied|updated|recorded|removed)\b',reply,re.I) and not re.search(r'\b(?:propos|will|would|before|pending|confirm)',reply,re.I):
            return 'possible_premature_saved_claim'
    if not action and re.search(r'^(?:please )?confirm\b',reply,re.I):
        return 'unnecessary_preconfirmation_without_proposal'
    return None


def replay(source):
    result=[];excluded=[]
    for split in ('train','validation'):
        rows=[json.loads(x) for x in (source/(split+'.jsonl')).read_text().splitlines()]
        source_digest=sha(source/(split+'.jsonl'))
        if any(r['split']!=split for r in rows):raise ValueError('Wrong replay split')
        registries=defaultdict(dict)
        for row in sorted(rows,key=lambda r:(r['batch'],r['case_id'],r['call'])):
            registry=registries[(row['batch'],row['case_id'])]
            try:
                messages=project(row['messages'][1]['content'],registry)
                text=scoped_target(row['messages'][2]['content'],registry)
                reason=target_exclusion(json.loads(text))
                if reason:raise ValueError(reason)
            except (ValueError,KeyError) as exc:
                excluded.append(dict(sample_id=row['sample_id'],reason=str(exc),source='replay'));continue
            sample={k:v for k,v in row.items() if k not in ('tokens','prompt_tokens','messages')}
            sample.update(messages=messages+[{'role':'assistant','content':text}],projection=VERSION,
                          parent_sample_id=row['sample_id'],source_type='replay',source_dataset_sha256=source_digest)
            sample['sample_id']=hashlib.sha256((VERSION+':'+row['sample_id']).encode()).hexdigest()
            result.append(sample)
    return result,excluded


def new_rows(matrix,roots):
    from gradio_app.chat_scope import ToolScope
    from .correction_run import guarded_approval
    manifest=json.loads((matrix/'manifest.json').read_text());cases={c['id']:c for c in manifest['cases']}
    geometries={g['id']:g for g in manifest['geometries']};result=[];excluded=[];seen=set()
    for root in roots:
        for directory in sorted((root/'runs').iterdir()):
            review_path=directory/'review.json'
            if not review_path.exists():raise ValueError('Missing individual review: '+str(directory))
            review=json.loads(review_path.read_text());rows=read_trace(directory/'trace.jsonl')
            case=cases[directory.name];g=geometries[case['geometry_id']]
            if case['split'] not in ('train','validation'):raise ValueError('Evaluation case cannot be a teacher target')
            if rows[0]['actor']!='teacher' or rows[-1]['event']!='case_finished':raise ValueError('Incomplete/nonteacher source')
            if review['trace_sha256']!=rows[-1]['sha256'] or not review['all_turns_read']:raise ValueError('Review is not bound to full trace')
            if case['id'] in seen:raise ValueError('Duplicate teacher case')
            seen.add(case['id']);accepted=set(review['accepted_calls'])
            inputs={r['call']:r for r in rows if r['event']=='model_input'}
            user_state={};current_user=None
            for entry in rows:
                if entry['event']=='user_event':current_user=entry
                if entry['event']=='model_input':user_state[entry['call']]=current_user
            requested={r['call']:r['requested_model'] for r in rows if r['event']=='teacher_request'}
            for r in rows:
                if r['event']!='teacher_response':continue
                if r['call'] not in accepted:
                    excluded.append(dict(case_id=case['id'],call=r['call'],reason='individual_turn_review',source='new'));continue
                text=r['text'].strip()
                if text.startswith('```json') and text.endswith('```'):text=text[7:-3].strip()
                decision=json.loads(text);reason=target_exclusion(decision)
                if reason:
                    excluded.append(dict(case_id=case['id'],call=r['call'],reason=reason,source='new'));continue
                request=inputs[r['call']]
                if request['messages']!=project(request['raw_host_prompt']):raise ValueError('Collection and training interfaces differ')
                action=decision.get('action')
                if action:
                    context=json.loads(request['raw_host_prompt'].split('CAD_REQUEST_JSON\n',1)[1])['context']
                    registry={c['id']:c['handle'] for c in context['boundaryConditions']}
                    arguments=ToolScope(context,registry).bind(action['tool'],action['arguments'])
                    if action['tool'] in ('apply_condition','remove_condition','set_analysis'):
                        user=user_state[r['call']]
                        valid,reason=guarded_approval(dict(tool=action['tool'],arguments=arguments),context,
                            case['phases'][user['phase']],set(user['disclosed_fields']))
                        if arguments.get('record_id') and action['tool']=='apply_condition':
                            old=next(c for c in context['boundaryConditions'] if c['id']==arguments['record_id'])
                            if old['faceKey']!=arguments['face_key']:valid,reason=False,'unsupported_cross_face_update'
                        if not valid:raise ValueError('Review accepted physically invalid/undisclosed target: '+str((directory,r['call'],reason)))
                    elif action['tool'] not in ('set_simulation_intent','highlight_faces','add_comment'):
                        raise ValueError('Setup-only teacher target attempted execution')
                sample=dict(messages=request['messages']+[dict(role='assistant',content=text)],case_id=case['id'],batch='correction-round-032',
                    call=r['call'],split=case['split'],family=g['family'],geometry_id=g['id'],geometry_sha256=g['sha256'],
                    pattern=case['pattern'],task=case['task'],teacher=requested[r['call']],projection=VERSION,source_type='new_correction',
                    action=(decision.get('action') or {}).get('tool'),source_trace_sha256=rows[-1]['sha256'],
                    source_review_sha256=sha(review_path),source_prompt_sha256=hashlib.sha256(request['raw_host_prompt'].encode()).hexdigest())
                sample['sample_id']=hashlib.sha256((rows[-1]['sha256']+':'+str(r['call'])).encode()).hexdigest()
                result.append(sample)
    return result,excluded


def export(source,output,matrix=None,roots=()):
    output.mkdir(parents=True,exist_ok=False)
    rows,excluded=replay(source)
    if matrix:
        new,rejected=new_rows(matrix,roots);rows+=new;excluded+=rejected
    for split in ('train','validation'):
        with (output/(split+'.jsonl')).open('x') as f:
            for r in rows:
                if r['split']==split:f.write(json.dumps(r,ensure_ascii=False)+'\n')
    metadata=dict(projection=VERSION,source_replay=str(source.resolve()),new_sources=[str(p.resolve()) for p in roots],
        counts={s:{t:sum(r['split']==s and r['source_type']==t for r in rows) for t in ('replay','new_correction')} for s in ('train','validation')},
        excluded=excluded,final_test_read=False,evaluation_read=False,training_started=False)
    dump(output/'dataset.json',metadata)
    return metadata['counts']


def tokenize(source,output,model):
    from transformers import AutoTokenizer
    tokenizer=AutoTokenizer.from_pretrained(model,local_files_only=True);output.mkdir(parents=True,exist_ok=False)
    excluded=[];counts={}
    for split in ('train','validation'):
        rows=[json.loads(x) for x in (source/(split+'.jsonl')).read_text().splitlines()];kept=[]
        for row in rows:
            tokens=tokenizer.apply_chat_template(row['messages'],enable_thinking=False,add_generation_prompt=False,return_dict=False)
            prompt=tokenizer.apply_chat_template(row['messages'][:-1],enable_thinking=False,add_generation_prompt=True,return_dict=False)
            if not tokens[:len(prompt)]==prompt or len(tokens)<=len(prompt):raise ValueError('Wrong token boundary')
            if len(tokens)>12288:
                excluded.append(dict(sample_id=row['sample_id'],tokens=len(tokens),reason='overlength_whole_target_excluded'));continue
            kept.append(dict(row,tokens=tokens,prompt_tokens=len(prompt)))
        with (output/(split+'.jsonl')).open('x') as f:
            for r in kept:f.write(json.dumps(r,ensure_ascii=False)+'\n')
        counts[split]=dict(samples=len(kept),conversations=len({(r['batch'],r['case_id']) for r in kept}),maximum_tokens=max(len(r['tokens']) for r in kept))
    dump(output/'prepared.json',dict(source_dataset_sha256=sha(source/'dataset.json'),counts=counts,excluded=excluded,truncated_samples=0,final_test_read=False))
    return counts


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['export','tokenize']);p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--matrix',type=Path);p.add_argument('--roots',type=Path,nargs='*',default=[]);p.add_argument('--model',type=Path)
    a=p.parse_args();print(json.dumps(export(a.source,a.output,a.matrix,a.roots) if a.action=='export' else tokenize(a.source,a.output,a.model)))
