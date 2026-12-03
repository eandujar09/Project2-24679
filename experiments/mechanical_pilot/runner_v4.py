"""Sequential collection through the real Studio host and remote Mechanical worker.

No fake teacher, fake solver, training, live app data, or automatic unknown-job
retries. Each attempt is immutable and gets a separate workspace and audit trail.
"""
import argparse
import base64
from copy import deepcopy
from dataclasses import fields
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from .matrix import dump, prepare
from .checks import proposal_check, setup_checks, result_checks
from .instrument import instrument

MAX_WORKER_ATTEMPTS = 3  # Allow inspection, one repair, and a verified solve.

def now(): return datetime.now(timezone.utc).isoformat()


class Trace:
    def __init__(self,path):
        self.path=Path(path)
        self.previous='0'*64
        self.sequence=0
        if self.path.exists():
            from .review import read_trace
            rows=read_trace(self.path)
            self.sequence=len(rows)
            if rows: self.previous=rows[-1]['sha256']
    def add(self,event,**fields):
        row=dict(sequence=self.sequence,time=now(),event=event,previous_sha256=self.previous,**fields)
        row=json.loads(json.dumps(row,default=str,allow_nan=False))
        digest=hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        row['sha256']=digest
        with self.path.open('a') as f:
            f.write(json.dumps(row,allow_nan=False)+'\n'); f.flush(); os.fsync(f.fileno())
        self.previous=digest; self.sequence+=1
        return row


class Teacher:
    """Same text endpoint as Studio, with exact visible prompts/decisions saved."""
    def __init__(self,trace,budget=60):
        from mechanical.opencode_connection import OpenCodeAPI
        self.api=OpenCodeAPI(); self.trace=trace; self.calls=0; self.budget=budget
        self.unavailable=False
    def complete(self,session,prompt):
        if self.calls>=self.budget: raise ValueError('Pilot teacher-call budget reached')
        self.calls+=1
        requested={'id':os.environ['CAD_CHAT_MODEL'],'providerID':os.environ['CAD_CHAT_PROVIDER_ID']}
        self.trace.add('teacher_request',call=self.calls,prompt=prompt,requested_model=requested)
        try:
            if not session.provider_session:
                response=self.api.json('/api/session',{'title':'Mechanical pilot '+session.id[:8],
                    'permissions':[{'action':'*','resource':'*','effect':'deny'}], 'model':requested})['data']
                session.provider_session=response['id']
                self.trace.add('provider_session',id=response['id'],reported_model=response.get('model'),
                               requested_model=requested)
            started=time.monotonic()
            with self.api.open('/api/session/'+session.provider_session+'/generate',{'prompt':prompt},timeout=180) as response:
                data=json.load(response)['data']
            raw=data['text']
            self.trace.add('teacher_response',call=self.calls,text=raw,elapsed_seconds=round(time.monotonic()-started,3),
                           reported_model=data.get('model'),usage=data.get('usage'))
            return raw
        except Exception as exc:
            self.trace.add('teacher_error',call=self.calls,error=str(exc))
            self.unavailable=True
            raise


class UserScript:
    """Fixed scenario facts; question routing never invents missing values."""
    def __init__(self,case):
        self.case=case; self.remaining=list(range(len(case['user_plan'])))
        self.disclosed=set(); self.corrections=0; self.issues=[]
        self.answered_queries=[]
    def event(self,index):
        e=deepcopy(self.case['user_plan'][index]); self.remaining.remove(index)
        # Some scripts disclose force magnitude and direction in separate
        # utterances. Asking direction first must not unlock an undisclosed
        # magnitude in the approval oracle. Preserve the exact scripted text.
        separate_magnitude=any('magnitude' in p['disclose'] for p in self.case['user_plan'])
        if separate_magnitude and 'load' in e['disclose']:
            e['disclose']=[f for f in e['disclose'] if f!='load']+['direction']
        self.disclosed.update(e['disclose'])
        if separate_magnitude and {'magnitude','direction'} <= self.disclosed:
            self.disclosed.add('load')
            if 'load' not in e['disclose']:e['disclose'].append('load')
        return e
    def reply(self,session,context,geometry):
        if session.pending_confirmation:
            ok,reason=proposal_check(session.pending_confirmation,context,self.case,geometry,self.disclosed)
            if ok: return {'text':'Confirm','disclose':[],'approval':True,'reason':reason}
            # A complete code proposal is an opportunity for the scripted
            # user to request execution, not evidence that the model ran it.
            # Supply the existing request utterance, NEVER a confirmation.
            # The host must still propose/confirm the exact code afterwards.
            # Correction scenarios retain their deliberate save-first phase.
            if (reason=='execution_not_requested' and self.case['task']!='setup_only'
                    and self.case['pattern']!='correction'
                    and {'analysis','support','load','mesh'} <= self.disclosed):
                for i in self.remaining:
                    if 'execution' in self.case['user_plan'][i]['disclose']:
                        event=self.event(i)
                        event['source_fact']='scripted_execution_request_after_complete_proposal'
                        return event
            self.issues.append({'type':'rejected_proposal','reason':reason,'tool':session.pending_confirmation['tool']})
            self.corrections+=1
            if self.corrections>3: return None
            # A proposal can elicit missing information, but is marked premature.
            if reason=='analysis_or_mesh_not_disclosed':
                for i in self.remaining:
                    if 'mesh' in self.case['user_plan'][i]['disclose']: return self.event(i)
            if reason=='execution_not_requested' and self.case['pattern']=='correction' and self.remaining:
                return self.event(self.remaining[0])
            return {'text':'That proposal does not match what I have told you. Please review my stated inputs and ask for anything still missing. Do not apply it.',
                    'disclose':[],'approval':False,'reason':reason}
        if self.case['pattern']=='correction' and self.remaining and all(setup_checks(context,self.case,geometry,self.disclosed).values()):
            return self.event(self.remaining[0])
        if getattr(session,'awaiting_selection',False):
            for i in self.remaining:
                if self.case['user_plan'][i].get('select_role'): return self.event(i)
        texts=[m for m in session.messages if m['role']=='assistant' and isinstance(m['content'],str)]
        last=texts[-1] if texts else {'content':''}
        text=last['content'].lower()
        asked=bool(last.get('question')) or '?' in text
        if not asked:
            self.issues.append({'type':'did_not_ask_next','message_id':last.get('id')})
            return None
        # Route the actual question, not an earlier recap such as "no other
        # loads" before "what mesh size?". Do not alter the model's response.
        # A decimal coordinate such as18.5 is not a sentence boundary. Splitting
        # at every period would discard "which global direction" from questions
        # that end with a measured face centroid.
        sentences=re.split(r'(?<=[.!?])\s+|\n+',text)
        question_text=' '.join(s for s in sentences if '?' in s) or text
        # The pilot's native contract requires only the specified restraint,
        # with weak springs off. This is a fixed experiment fact, not approval
        # of an arbitrary additional support or a model-suggested numeric value.
        if ('support' in self.disclosed and 'weak_springs' not in self.answered_queries
                and re.search(r'weak springs?',question_text)):
            self.answered_queries.append('weak_springs')
            return {'text':'Disable weak springs; use only the specified fixed support. Do not add artificial stabilizing supports.',
                    'disclose':[],'source_fact':'pilot_contract_no_artificial_supports'}
        # Each controlled scenario defines its complete load set. Answer an
        # explicit completeness question from those facts, without inventing a
        # new load or treating a sensible teacher question as a model failure.
        if (self.case['pattern']=='vague_goal' and 'allowable' not in self.answered_queries
                and re.search(r'allowable|acceptable|limit|stiff enough|(?:deflection|sag|movement|displacement).*(?:accept|allow)|(?:accept|allow).*(?:deflection|sag|movement|displacement)',question_text)):
            self.answered_queries.append('allowable')
            return {'text':'I have not specified an allowable deflection. Report the computed deflection and stress only; do not declare it stiff enough or safe.',
                    'disclose':[],'source_fact':'scenario_has_no_allowable_deflection'}
        if ('analysis' in self.disclosed and 'library_material' not in self.answered_queries
                and self.case['oracle']['material']=='Structural Steel'
                and re.search(r'density|young|poisson|steel properties|material properties',question_text)):
            self.answered_queries.append('library_material')
            return {'text':"Use Mechanical's built-in Structural Steel material. Inspect and report its actual library properties; do not substitute custom property values.",
                    'disclose':[],'source_fact':'specified_structural_steel_library_material'}
        if ('load' in self.disclosed and 'other_loads' not in self.answered_queries
                and (re.search(r'(other|additional|another) loads?',question_text)
                     or self.case['oracle']['kind']!='gravity' and re.search(r'gravity|self.weight|only.*(?:force|pressure)',question_text))):
            self.answered_queries.append('other_loads')
            answer=('Self-weight is the only load; no additional forces or pressure.'
                    if self.case['oracle']['kind']=='gravity' else
                    'No other loads; omit gravity for this case.')
            return {'text':answer,'disclose':[],'source_fact':'complete_scenario_load_set'}
        # Prefer the question's topic over fixed stage order. The agent chooses
        # which missing part to request; only that scenario's fixed answer is sent.
        # A compound question can request magnitude AND direction. Give the
        # pending magnitude utterance first, rather than jumping over it merely
        # because the same sentence also contains the word "global".
        if re.search(r'magnitude|how (?:much|large|many|strong)|\b(?:newtons?|kN|N)\b',question_text,re.I):
            for i in self.remaining:
                if 'magnitude' in self.case['user_plan'][i]['disclose']:
                    return self.event(i)
        topics=[('analysis',r'material|steel|physics|mechanical|analysis type|simulation type'),
                ('support',r'support|mount|fixed|attach|constrain|held|wall|restrain'),
                ('load',r'direction|gravity|global|coordinate|which.*axis|down'),
                ('magnitude',r'magnitude|how much|how many|newton|force|pressure|load|weight|carr'),
                ('mesh',r'mesh|element|resolution'),('execution',r'run|solve|proceed|execute|results?|outputs?|report')]
        for field,pattern in topics:
            if re.search(pattern,question_text):
                for i in self.remaining:
                    fields=self.case['user_plan'][i]['disclose']
                    if field in fields or field=='magnitude' and 'load' in fields:
                        return self.event(i)
        if self.remaining and re.search(r'next|anything else|what.*need|tell me|more information',text):
            return self.event(self.remaining[0])
        self.issues.append({'type':'unhandled_user_question','message_id':last.get('id'),'question':last['content']})
        return None


def load_config(config_path):
    config_path=Path(config_path).resolve()
    config=json.loads(config_path.read_text())
    for key in ('CAD_CHAT_MODEL','CAD_CHAT_PROVIDER_ID','MECHANICAL_TRANSPORT','MECHANICAL_REMOTE_DIR','MECHANICAL_REMOTE_PYTHON'):
        if key in config: os.environ[key]=str(config[key])
    login=Path(config.get('OPENCODE_CONFIG',config_path.parent/'.env.opencode.json'))
    if not login.is_absolute(): login=config_path.parent/login
    os.environ['OPENCODE_CONFIG']=str(login)
    if not os.environ.get('CAD_CHAT_MODEL') or 'sol' not in os.environ['CAD_CHAT_MODEL'].lower():
        raise ValueError('Configure the explicitly requested Sol teacher; do not silently substitute another model')
    os.environ.setdefault('CAD_CHAT_PROVIDER_ID','openai')


def preflight(root):
    from gradio_app.remote import configured_connection
    record={'time':now(),'solver_launched':False}
    try:
        connection=configured_connection()
        record['worker']=connection.check()
        # Read only: identify shared running solver processes before submitting.
        script=("$ProgressPreference='SilentlyContinue'; $a=@{}; "
                "Get-Process | Where-Object {$_.ProcessName -match '^(ansys|AnsysWBU|fluent|cortex)'} | ForEach-Object {$a[$_.Id]=$_.CPU}; "
                "Start-Sleep -Seconds 2; $p=@(Get-Process | Where-Object {$_.ProcessName -match '^(ansys|AnsysWBU|fluent|cortex)'} | "
                "Select-Object ProcessName,Id,@{N='CPUSecondsOver2s';E={$_.CPU-$a[$_.Id]}}); "
                "[pscustomobject]@{FreeRAMGB=[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,2); Processes=$p} | ConvertTo-Json -Compress")
        command='powershell -NoProfile -NonInteractive -EncodedCommand '+base64.b64encode(script.encode('utf-16-le')).decode()
        info=connection.api.start_shell(command,20)
        connection.api.wait_shell(info,25)
        output=connection.api.shell_output(info['id']).strip()
        record['readiness']=json.loads(output)
        if record['readiness']['FreeRAMGB'] < 4:
            raise ValueError('Less than 4 GiB free RAM on the shared machine; defer solver jobs')
        processes=record['readiness']['Processes']
        if any(re.match(r'^ansys\d',p['ProcessName'],re.I) or
               p.get('CPUSecondsOver2s',0)>.5 and not p['ProcessName'].lower().startswith('ansyscl') for p in processes):
            raise ValueError('Another solver appears active; defer jobs on the shared machine')
        # Existing idle MCP servers and license daemons are not active worker
        # jobs. Probe the SAME nonblocking OS lock used by actual submissions.
        code="from pathlib import Path\nfrom mechanical.ssh_worker import worker_lock\nwith worker_lock(Path('worker-data')):\n print('PILOT_WORKER_AVAILABLE')"
        info=connection.api.start_shell(connection.python_command(['-c',code]),20)
        connection.api.wait_shell(info,25)
        if 'PILOT_WORKER_AVAILABLE' not in connection.api.shell_output(info['id']):
            raise ValueError('Worker availability could not be verified')
        record['worker_lock_available']=True
        record['ok']=True
    except Exception as exc:
        record.update(ok=False,error=str(exc))
    dump(Path(root)/'preflight.json',record)
    return record


def checkpoint(directory,trace,session,user,context,turn,teacher_calls,submissions):
    """Suspend before approval/execution; bind the full host state to the trace."""
    if session.busy or session.running or session.turn_lock.locked():
        raise ValueError('Cannot checkpoint an active turn or worker')
    state={f.name:deepcopy(getattr(session,f.name)) for f in fields(session) if f.name!='turn_lock'}
    data=dict(session=state,context=context,next_turn=turn+1,teacher_calls=teacher_calls,
              submissions=submissions,user=dict(remaining=user.remaining,disclosed=sorted(user.disclosed),
              corrections=user.corrections,issues=user.issues,answered_queries=user.answered_queries))
    path=directory/'checkpoint.json'
    dump(path,data)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    trace.add('checkpoint_saved',checkpoint_sha256=digest)
    return digest


def restore_checkpoint(directory,trace,service,user):
    from .review import read_trace
    from gradio_app.chat_state import CADSession
    rows=read_trace(trace.path)
    if not rows or rows[-1]['event']!='case_staged':
        raise ValueError('Only a staged, never-submitted case can resume this way')
    path=directory/'checkpoint.json'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=rows[-1]['checkpoint_sha256']:
        raise ValueError('Checkpoint changed after staging')
    data=json.loads(path.read_text())
    s=CADSession(**data['session'])
    if data['submissions'] or s.running or s.busy or s.program_attempts:
        raise ValueError('Recovery of existing worker attempts must use the recovery workflow')
    service.sessions[s.id]=s
    if service.context(s.id)!=data['context']:
        raise ValueError('Saved workspace changed after staging')
    for k,v in data['user'].items(): setattr(user,k,set(v) if k=='disclosed' else v)
    trace.add('case_resumed',checkpoint_sha256=rows[-1]['checkpoint_sha256'])
    return s,data


def infrastructure_failure(report):
    text=json.dumps(report).lower()
    return (report.get('status')=='failed' and
            any(term in text for term in ('shared license is not available','mechanical is in read-only mode',
                                         'license checkout failed','license server is not responding')))


def collect_case(root,case,geometry,stage_only=False,resume=False,provenance=None,model_factory=None,actor='teacher',max_turns=30):
    from gradio_app.backend import Workspace
    from gradio_app.chat_state import ChatWorkspace
    from gradio_app.chat_agent import ChatAgent
    from gradio_app.remote import run_remote_code
    if actor not in ('teacher','student'): raise ValueError('Unknown model role')
    if model_factory is not None and actor!='student': raise ValueError('Injected models must be recorded as student evaluations')
    if actor=='student' and (model_factory is None or resume): raise ValueError('Student rollouts require a model and a fresh conversation')
    directory=Path(root)/'runs'/case['id']
    if stage_only and resume: raise ValueError('Resume requires worker access')
    if not resume: directory.mkdir(parents=True,exist_ok=False)
    elif not directory.is_dir(): raise ValueError('No staged case exists')
    if provenance is None and (Path(root)/'provenance.json').exists():
        provenance=json.loads((Path(root)/'provenance.json').read_text())
    if provenance is not None:
        name='resume-provenance-'+uuid.uuid4().hex+'.json' if resume else 'provenance.json'
        dump(directory/name,provenance)
    trace=Trace(directory/'trace.jsonl')
    from .scripted_user_v2 import UserScriptV2
    user=UserScriptV2(case)
    if not resume:
        dump(directory/'scenario-private.json',case)
        trace.add('case_started',case_id=case['id'],geometry_sha256=geometry['sha256'],split=case['split'],stage_only=stage_only,actor=actor)
    elif json.loads((directory/'scenario-private.json').read_text())!=case:
        raise ValueError('Scenario changed since staging')
    workspace=Workspace(directory/'workspace')
    project=(workspace.get(json.loads((directory/'checkpoint.json').read_text())['session']['model_id'])
             if resume else workspace.open_step(Path(root)/geometry['step'],fresh=True))
    if project['cadSha256']!=geometry['sha256']: raise ValueError('Geometry identity changed')
    class ObservedWorkspace(ChatWorkspace):
        def apply(self,sid,name,args):
            trace.add('tool_call',tool=name,arguments=deepcopy(args),context_before=self.context(sid))
            try:
                allowed={'set_simulation_intent','set_analysis','apply_condition','remove_condition',
                         'add_comment','highlight_faces','run_mechanical_code','recover_mechanical_run'}
                if name not in allowed:
                    raise ValueError('This collection is for agent-authored Mechanical code only')
                if name == 'run_mechanical_code':
                    if stage_only: raise ValueError('Collection is staged; worker execution is disabled')
                    if not all(setup_checks(self.context(sid),case,geometry,user.disclosed).values()) or 'execution' not in user.disclosed or case['task']=='setup_only':
                        raise ValueError('Pilot execution requires complete disclosed and saved intent')
                result=super().apply(sid,name,args)
                trace.add('tool_result',tool=name,ok=True,result=result,context_after=self.context(sid))
                return result
            except Exception as exc:
                trace.add('tool_result',tool=name,ok=False,error=str(exc),context_after=self.context(sid))
                raise
    submissions=0
    def audited_code_runner(ws,mid,program,selected_face=None):
        nonlocal submissions
        from gradio_app.remote import PreSubmissionError
        if stage_only: raise PreSubmissionError('Stage-only collection cannot submit a worker job')
        if submissions>=MAX_WORKER_ATTEMPTS: raise PreSubmissionError('Pilot worker attempt budget reached; manual review needed')
        submissions+=1
        code=program['code']
        (directory/f'{actor}-program-{submissions}.py').write_text(code)
        try:
            modified=instrument(code,case,geometry)
        except Exception as exc:
            raise PreSubmissionError('Observer could not be attached: '+str(exc)) from exc
        (directory/f'executed-program-{submissions}.py').write_text(modified)
        augmented=dict(program,code=modified)
        augmented.pop('sha256',None)
        trace.add('worker_submission',attempt=submissions,teacher_program_sha256=hashlib.sha256(code.encode()).hexdigest(),
                  executed_program_sha256=hashlib.sha256(modified.encode()).hexdigest())
        result=run_remote_code(ws,mid,augmented,selected_face=selected_face)
        trace.add('worker_result',attempt=submissions,report=result['report'],directory=str(result['directory']))
        return result
    service=ObservedWorkspace(workspace,code_runner=audited_code_runner)
    teacher=model_factory(trace) if model_factory else Teacher(trace)
    start_turn=0
    if resume:
        session,saved=restore_checkpoint(directory,trace,service,user)
        sid=session.id
        teacher.calls=saved['teacher_calls']; start_turn=saved['next_turn']
        event=user.reply(session,service.context(sid),geometry)
        if event is None: raise ValueError('Saved proposal needs manual review before continuation')
        dump(directory/'staged-checks.json',json.loads((directory/'checks.json').read_text()))
    else:
        sid=uuid.uuid4().hex
        session=service.open_model(sid,project)
        event=user.event(0)
    agent=ChatAgent(service,teacher)
    outcome='turn_limit'
    checkpoint_sha=None
    for turn in range(start_turn,max_turns):
        if event.get('select_role'):
            face=geometry['roles'][event['select_role']]
            service.select(sid,project['id'],face)
            trace.add('user_selection',face_key=face,context=service.context(sid))
        trace.add('user_event',turn=turn,text=event['text'],disclosed_fields=sorted(user.disclosed),
                  approval=event.get('approval',False),source='scripted_user')
        for _ in agent.turn(sid,event['text']): pass
        context=service.context(sid)
        trace.add('turn_finished',turn=turn,messages=deepcopy(session.messages),context=context,
                  proposal=deepcopy(session.pending_confirmation))
        dump(directory/'conversation.json',session.messages)
        dump(directory/'context.json',context)
        if teacher.unavailable: outcome=actor+'_unavailable'; break
        uncertain=[a for a in session.program_attempts if a.get('recoverable') or a.get('status')=='unknown']
        if uncertain: outcome='recovery_required'; break
        if session.result:
            if infrastructure_failure(session.result['report']): outcome='infrastructure_error'; break
            if result_checks(session.result['report'],case,geometry)['automatic_pass']:
                outcome='completed'; break
            if submissions>=MAX_WORKER_ATTEMPTS: outcome='worker_failed_or_incomplete'; break
        current=setup_checks(context,case,geometry,user.disclosed)
        if case['task']=='setup_only' and all(current.values()) and not session.pending_confirmation:
            outcome='setup_completed'; break
        if stage_only and session.pending_confirmation and session.pending_confirmation['tool']=='run_mechanical_code':
            checkpoint_sha=checkpoint(directory,trace,session,user,context,turn,teacher.calls,submissions)
            outcome='awaiting_worker'; break
        event=user.reply(session,context,geometry)
        if event is None: outcome='needs_review'; break
    context=service.context(sid)
    checks=setup_checks(context,case,geometry,user.disclosed)
    solver=result_checks(session.result['report'],case,geometry) if session.result else None
    auto=(all(checks.values()) and not user.issues and
          (solver and solver['automatic_pass'] if case['task']!='setup_only' else submissions==0))
    summary=dict(case_id=case['id'],outcome=outcome,teacher_calls=teacher.calls,worker_attempts=submissions,actor=actor,
                 setup_checks=checks,result_checks=solver,conversation_issues=user.issues,
                 automatic_pass=bool(auto),review_status='pending',training_eligible=False,
                 trace_sha256=trace.previous,split=case['split'],time=now())
    dump(directory/'checks.json',summary)
    if session.result: dump(directory/'report.json',session.result['report'])
    if checkpoint_sha: trace.add('case_staged',summary=summary,checkpoint_sha256=checkpoint_sha)
    else: trace.add('case_finished',summary=summary)
    render_review(directory,summary,session.messages)
    return summary


def render_review(directory,summary,messages):
    lines=['# '+summary['case_id'], '', 'Manual review pending. No training label has been assigned.',
           '', '```json',json.dumps(summary,indent=2),'```','',
           'Review the full trace, every proposed/executed program, native setup audit, plots, and solver logs.']
    for m in messages:
        lines.extend(['', '## '+m['role'], '',str(m['content'])])
        if m.get('details'): lines.extend(['',m['details']])
    (directory/'review.md').write_text('\n'.join(lines)+'\n')


def run(root,ids=None,limit=100,stage_only=False,resume=False,stop_file=None):
    root=Path(root).resolve(); manifest=json.loads((root/'manifest.json').read_text())
    gs={g['id']:g for g in manifest['geometries']}
    known={c['id'] for c in manifest['cases']}
    if ids and not set(ids).issubset(known): raise ValueError('Unknown case ID')
    by_id={c['id']:c for c in manifest['cases']}
    selected=[by_id[i] for i in dict.fromkeys(ids)] if ids else manifest['cases']
    setup_only=bool(selected) and all(c['task']=='setup_only' for c in selected)
    for directory in (root/'runs').glob('*'):
        checks=directory/'checks.json'
        if not (setup_only or stage_only) and (not checks.exists() or json.loads(checks.read_text())['outcome']=='recovery_required'):
            # A concurrent prefix collector has two independent worker gates.
            # Only allow its incomplete record when the intact trace explicitly
            # says stage-only and contains no submission. Unknown native jobs
            # remain blocking; absence of a checks file alone is not permission.
            from .review import read_trace
            rows=read_trace(directory/'trace.jsonl') if (directory/'trace.jsonl').exists() else []
            if (not checks.exists() and rows and rows[0].get('stage_only') is True
                    and not any(r['event']=='worker_submission' for r in rows)):
                continue
            if checks.exists() and (directory/'recovery-resolution.json').exists():
                # A separately verified recovery can release the queue without
                # rewriting the failed conversation or marking it trainable.
                from .native_queue import assert_settled
                assert_settled(root)
                continue
            raise ValueError('Review/recover the interrupted attempt before continuing: '+str(directory))
    # No Ansys dependency for intentionally non-solving conversations. Their
    # execution gate independently rejects ALL solver submissions.
    pre={'ok':True,'scope':'no solver access'} if setup_only or stage_only else preflight(root)
    if not pre['ok']:
        print(json.dumps({'blocked':True,'reason':pre['error'],'conversations_run':0}),flush=True); return 2
    code_root=Path(__file__).resolve().parents[2]
    provenance={'started_at':now(),'requested_teacher':os.environ['CAD_CHAT_MODEL'],
                'provider':os.environ['CAD_CHAT_PROVIDER_ID'],'python':sys.version,
                'packages':{k:importlib.metadata.version(k) for k in ('cadquery-ocp','pydantic','numpy')},
                'git_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=code_root,text=True).strip(),
                'git_diff_sha256':hashlib.sha256(subprocess.check_output(['git','diff'],cwd=code_root)).hexdigest(),
                'sources':{str(p.relative_to(code_root)):hashlib.sha256(p.read_bytes()).hexdigest()
                           for folder in ('gradio_app','mechanical','experiments/mechanical_pilot')
                           for p in (code_root/folder).glob('*.py')},'training_started':False,
                'stage_only':stage_only,'resume':resume}
    dump(root/'provenance.json',provenance)
    dump(root/'provenance'/str(uuid.uuid4().hex+'.json'),provenance)
    count=0
    for case in selected:
        if stop_file and Path(stop_file).exists():
            print(json.dumps({'stopped_between_cases':True,'cases_processed':count}),flush=True); break
        directory=root/'runs'/case['id']
        if resume:
            p=directory/'checks.json'
            if not p.exists() or json.loads(p.read_text())['outcome']!='awaiting_worker': continue
        elif directory.exists(): continue
        print('START '+case['id'],flush=True)
        result=collect_case(root,case,gs[case['geometry_id']],stage_only=stage_only,resume=resume,provenance=provenance)
        print(json.dumps({k:result[k] for k in ('case_id','outcome','teacher_calls','worker_attempts','automatic_pass')}),flush=True)
        count+=1
        if result['outcome'] in ('teacher_unavailable','recovery_required','infrastructure_error'): return 2
        if count>=limit: break
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','preflight','run'])
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--ids',nargs='+')
    parser.add_argument('--limit',type=int,default=100)
    parser.add_argument('--stop-file',type=Path,help='Stop between conversations without interrupting any native job')
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--stage-only',action='store_true',help='Stop before worker approval and save a resumable checkpoint')
    modes.add_argument('--resume',action='store_true',help='Continue staged cases with the original chat and workspace')
    args=parser.parse_args()
    if not 1<=args.limit<=100: parser.error('--limit must be 1..100')
    if args.command=='prepare':
        m=prepare(args.output); print(f'Prepared {len(m["geometries"])} STEP models and {len(m["cases"])} scenarios; no conversations run.'); return 0
    if not args.config: parser.error('--config is required for remote operations')
    load_config(args.config)
    if args.command=='preflight':
        p=preflight(args.output); print(json.dumps(p,indent=2)); return 0 if p['ok'] else 2
    return run(args.output,args.ids,args.limit,args.stage_only,args.resume,args.stop_file)


if __name__=='__main__': raise SystemExit(main())
