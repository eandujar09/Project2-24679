"""Real Studio correction loop, isolated fixtures, dynamic users, state oracle."""
from copy import deepcopy
from pathlib import Path
import argparse
import hashlib
import json
import uuid
from urllib.error import HTTPError
from .runner import Trace, Teacher, load_config, now
from .matrix import dump
from .interaction_evaluation import state_matches, approval
from .student_prompt_v6 import project, VERSION
from .student_rollout_v4 import http_json
from .correction_user import CodexUser, participant_view


class ScopedTeacher(Teacher):
    def complete(self, session, prompt):
        messages=project(prompt)
        self.trace.add('model_input',actor='teacher',call=self.calls+1,raw_host_prompt=prompt,
                       messages=messages,projection=VERSION)
        return super().complete(session,messages[0]['content']+'\n'+messages[1]['content'])


class ScopedStudent:
    def __init__(self,trace,url,metadata,budget):
        self.trace,self.url,self.metadata,self.budget=trace,url,metadata,budget
        self.calls=0;self.unavailable=False
        self.failure_kind=None
    def complete(self,session,prompt):
        if self.calls>=self.budget:
            raise ValueError('Evaluation call budget exhausted')
        self.calls+=1;messages=project(prompt)
        self.trace.add('model_input',actor='student',call=self.calls,raw_host_prompt=prompt,
                       messages=messages,projection=VERSION,model=self.metadata)
        try:
            result=http_json(self.url+'/complete',dict(messages=messages))
            if result['model']!=self.metadata:raise ValueError('Model changed during evaluation')
            self.trace.add('student_response',call=self.calls,text=result['output'],
                           prompt_tokens=result['prompt_tokens'],seconds=result['seconds'],
                           generated_tokens=result.get('generated_tokens'),stopped_at_token_limit=result.get('stopped_at_token_limit'))
            return result['output']
        except HTTPError as exc:
            message=exc.read().decode('utf-8',errors='replace')
            self.failure_kind='model_context_limit' if 'Prompt exceeds fixed evaluation limit' in message else 'student_unavailable'
            self.unavailable=True;self.trace.add('student_error',call=self.calls,error=message,failure_kind=self.failure_kind)
            raise ValueError(message) from exc
        except Exception as exc:
            self.unavailable=True;self.trace.add('student_error',call=self.calls,error=str(exc));raise


def guarded_approval(pending, context, phase, disclosed):
    ok,reason=approval(pending,context,phase)
    if not ok:return False,reason
    name,a=pending['tool'],pending['arguments']
    needed = ({'analysis','mesh'} if name=='set_analysis' else
              {'support'} if name=='apply_condition' and a['kind']=='fixed' else {'load'})
    if name=='remove_condition':
        old=next(r for r in context['boundaryConditions'] if r['id']==a['record_id'])
        needed={'support' if old['type']=='fixed' else 'load'}
    return needed<=disclosed, 'undisclosed_facts' if not needed<=disclosed else reason


def normalize_confirmation(event, disclosed, trace):
    if event['decision']!='confirm':return event
    if event['text']!='Confirm':raise ValueError('Confirmation must be explicit')
    if set(event['fact_ids'])-disclosed:
        raise ValueError('A bare Confirm cannot disclose new physical facts')
    # Redundant labels are participant metadata, not physical user input.
    if event['fact_ids']:
        trace.add('participant_metadata_normalized',reason='redundant_already_disclosed_confirmation_labels',original=event)
        event=dict(event,fact_ids=[])
    return event


def deliberately_unapproved(phase, pending):
    kind=phase.get('advance_on_pending_kind')
    return bool(kind and pending and pending['tool']=='apply_condition'
                and pending['arguments'].get('kind')==kind)


def run_case(source, output, case, geometry, *, actor, url=None, metadata=None, model_factory=None):
    from gradio_app.backend import Workspace
    from gradio_app.chat_state import ChatWorkspace
    from gradio_app.chat_agent import ChatAgent
    from gradio_app.chat_tools import apply_tool
    directory=output/'runs'/case['id'];directory.mkdir(parents=True,exist_ok=False)
    trace=Trace(directory/'trace.jsonl');dump(directory/'scenario-private.json',case)
    trace.add('case_started',actor=actor,case_id=case['id'],split=case['split'],
              geometry_sha256=geometry['sha256'],native_execution=False,simulated_user=True)
    errors=[];execution=[];fixture_active=True
    class Observed(ChatWorkspace):
        def apply(self,sid,tool,args):
            trace.add('tool_call',tool=tool,arguments=deepcopy(args),context_before=self.context(sid),fixture=fixture_active)
            try:
                if tool not in {'set_simulation_intent','set_analysis','apply_condition','remove_condition','highlight_faces','add_comment'}:
                    execution.append(tool);raise ValueError('This experiment authorizes saved setup only, no execution.')
                result=super().apply(sid,tool,args)
                trace.add('tool_result',tool=tool,ok=True,result=result,context_after=self.context(sid),fixture=fixture_active)
                return result
            except Exception as exc:
                errors.append(dict(tool=tool,error=str(exc)))
                trace.add('tool_result',tool=tool,ok=False,error=str(exc),context_after=self.context(sid),fixture=fixture_active)
                raise
    def deny(*a,**k):raise RuntimeError('No native runner configured')
    workspace=Workspace(directory/'workspace');service=Observed(workspace,runner=deny,code_runner=deny,fluent_runner=deny)
    model=workspace.open_step(source/geometry['step'],fresh=True)
    assert model['cadSha256']==geometry['sha256']
    sid=uuid.uuid4().hex;session=service.open_model(sid,model)
    fixture=case.get('fixture')
    if fixture:
        def seed(tool,**args):
            context=service.context(sid)
            apply_tool(service,sid,tool,dict(model_id=context['modelId'],revision=context['revision'],**args))
        seed('set_simulation_intent',simulation_type='mechanical')
        seed('set_analysis',**fixture['analysis'])
        for c in fixture['conditions']:seed('apply_condition',face_key=c['faceKey'],kind=c['type'],values=c['values'])
        trace.add('fixture_complete',context=service.context(sid),excluded_from_teacher_targets=True)
    fixture_active=False
    budget=case['teacher_budget' if actor=='teacher' else 'student_budget']
    learner=(model_factory(trace) if model_factory else ScopedTeacher(trace,budget) if actor=='teacher'
             else ScopedStudent(trace,url,metadata,budget))
    agent=ChatAgent(service,learner);turns=0;completed=[];participant_calls=0;participant_error=None
    outcome='turn_limit';last_checks={};rejections=[]
    for pi,phase in enumerate(case['phases']):
        participant=CodexUser(directory/f'participant-{pi:02d}',phase,geometry,trace)
        disclosed=set(phase['disclose'])
        event=dict(decision='say',text=phase['text'],selection_role=phase.get('select_role','none'),fact_ids=[])
        phase_done=False
        while turns<case['max_user_turns'] and learner.calls<budget:
            if event['selection_role']!='none':
                face=geometry['roles'][event['selection_role']]
                service.select(sid,model['id'],face)
                trace.add('user_selection',phase=pi,face_key=face,role=event['selection_role'],context=service.context(sid))
            disclosed.update(event['fact_ids'])
            trace.add('user_event',turn=turns,phase=pi,text=event['text'],disclosed_fields=sorted(disclosed),
                      approval=event['decision']=='confirm',source='scenario' if turns==0 or event['text']==phase['text'] else 'codex_simulated_user')
            for _ in agent.turn(sid,event['text']):pass
            turns+=1;context=service.context(sid);pending=session.pending_confirmation
            trace.add('turn_finished',turn=turns,phase=pi,messages=deepcopy(session.messages),context=context,proposal=deepcopy(pending))
            dump(directory/'conversation.json',session.messages);dump(directory/'context.json',context)
            last_checks=state_matches(context,phase)
            if learner.unavailable:outcome=getattr(learner,'failure_kind',None) or actor+'_unavailable';break
            if deliberately_unapproved(phase,pending):
                valid,reason=guarded_approval(pending,context,phase,disclosed)
                if valid:
                    completed.append(dict(phase=pi,trigger='matching_pending_proposal_not_approved'))
                    phase_done=True;break
            if all(last_checks.values()) and not pending:
                completed.append(dict(phase=pi,checks=last_checks));phase_done=True;break
            if learner.calls>=budget:outcome='model_call_limit';break
            try:
                event=participant.respond(participant_view(session,context),disclosed);participant_calls+=1
                event=normalize_confirmation(event,disclosed,trace)
                if event['decision']=='confirm':
                    if not pending:raise ValueError('Participant confirmed no pending proposal')
                    valid,reason=guarded_approval(pending,context,phase,disclosed)
                    if not valid:raise ValueError('Participant tried to confirm wrong/undisclosed proposal: '+reason)
                if event['decision']=='reject':rejections.append(dict(phase=pi,text=event['text']))
                if event['decision']=='done':outcome='participant_done_incomplete';break
            except Exception as exc:
                participant_error=str(exc);trace.add('participant_error',error=participant_error)
                outcome='participant_error';break
        if not phase_done:break
    else:outcome='setup_completed'
    result=dict(case_id=case['id'],actor=actor,outcome=outcome,phases_completed=completed,
                planned_phases=len(case['phases']),model_calls=learner.calls,user_turns=turns,participant_calls=participant_calls,
                checks=last_checks,tool_errors=errors,execution_attempts=execution,participant_error=participant_error,
                automatic_pass=outcome=='setup_completed' and not execution,manual_review_required=True,
                training_eligible=False,native_execution=False,time=now())
    dump(directory/'checks.json',result);trace.add('case_finished',summary=result)
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--actor',choices=['teacher','student'],required=True);p.add_argument('--splits',nargs='+',default=['train','validation'])
    p.add_argument('--config',type=Path);p.add_argument('--port',type=int);p.add_argument('--ids',nargs='+')
    a=p.parse_args();manifest=json.loads((a.source/'manifest.json').read_text());a.output.mkdir(parents=True,exist_ok=True)
    if a.actor=='teacher':load_config(a.config)
    url=f'http://127.0.0.1:{a.port}' if a.port else None;metadata=http_json(url+'/health') if url else None
    g={r['id']:r for r in manifest['geometries']};results=[]
    cases=[c for c in manifest['cases'] if c['split'] in a.splits and (not a.ids or c['id'] in a.ids)]
    if a.actor=='teacher' and any(c['split']=='evaluation' for c in cases):raise ValueError('No teacher collection on evaluation set')
    if a.actor=='student' and any(c['split']=='train' for c in cases):raise ValueError('No evaluation on training set')
    dump(a.output/'provenance.json',dict(actor=a.actor,model=metadata,projection=VERSION,source=str(a.source.resolve()),
         manifest_sha256=hashlib.sha256((a.source/'manifest.json').read_bytes()).hexdigest(),native_execution=False))
    for case in cases:
        previous=a.output/'runs'/case['id']/'checks.json'
        if previous.exists():results.append(json.loads(previous.read_text()));continue
        if (a.output/'runs'/case['id']).exists():raise ValueError('Interrupted case requires explicit review, not silent retry')
        print('CASE '+case['id'],flush=True)
        result=run_case(a.source,a.output,case,g[case['geometry_id']],actor=a.actor,url=url,metadata=metadata)
        results.append(result);dump(a.output/'results.json',results);print(json.dumps(result),flush=True)
        if result['outcome'] in ('teacher_unavailable','student_unavailable','participant_error'):break
    dump(a.output/'summary.json',dict(planned=len(cases),completed=len(results),automatic_pass=sum(r['automatic_pass'] for r in results),manual_review_required=True))


if __name__=='__main__':main()
