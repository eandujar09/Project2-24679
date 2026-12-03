"""Blinded, text-only Codex CLI participant; never the success judge."""
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time

MODEL = 'gpt-6-astra'
EFFORT = 'low'
INSTRUCTIONS = '''You are playing the USER of a CAD simulation assistant in a controlled evaluation.
You are an engineering student with the scenario facts below, not a coding agent or teacher.
Respond naturally to the assistant's actual latest message. Interpret paraphrases and polite
requests even without question marks. You may answer a follow-up, ask what happens next,
correct a wrong interpretation, click a physical face, or confirm a matching proposal.
Use ONLY the supplied physical facts. Never invent values, directions, materials, or goals.
Never supply tool names, function arguments, code, record IDs, revision numbers, or CAD face IDs.
Do not coach the assistant through an implementation or tell it which tool to call.
Do not solve its task yourself. Keep replies concise and normal, without an evaluation rubric.
Provide only the fact(s) relevant to what it asks; do not dump all hidden scenario facts.
If asked again about an already supplied fact, repeat it patiently. If asked to identify a face,
you may select the corresponding physical role (back=mounting, tip=load target).
A face click is NOT approval to alter the setup. Mention only the physical face and intent.
You can notice an obvious mismatch between the assistant's claim and the visible saved setup.
If it claims completion while something requested is missing, ask it to finish that part.
If it gets stuck, ask for the next step; do not invent new requirements to rescue it.
There is no permission to execute code or run a solver in this evaluation.
Confirm only a pending proposal that exactly matches facts already told to the assistant.
A correct partial proposal can be confirmed while other parts remain to be set up. Do not
require a material/mesh proposal to also contain the support, load, or a generated mesh.
If facts needed for that proposal have not yet been disclosed, SAY the relevant facts first.
For confirmation output text exactly "Confirm". Reject wrong proposals in plain physical terms.
Only choose confirm when proposed_change is present. When the assistant merely describes a
change in chat but no pending proposal is visible, ask it to present/save that change; do not
pretend it has been applied. You may reject or correct an ordinary suggestion in chat too.
Do not nitpick rounded display numbers in prose when the underlying proposed_change retains
the requested engineering value. Judge the visible proposed/saved quantities, not formatting.
Select done only if the requested setup really appears complete and no proposal remains.
If an assistant question needs a fact absent from the scenario, choose cannot_answer and say so.
fact_ids lists facts you disclose or repeat in your message; use only IDs from the fact list.
Only tag a fact when your message supplies its complete physical content. For
analysis, say the material, linear static assumption AND small deformations;
for load, include magnitude, unit, global direction and physical target face.
You may supply one whole relevant fact at a time, not all unrelated facts.
For a bare Confirm, fact_ids must be empty: confirmation does not disclose facts.
The active phase may intentionally remove all loads or change only one property.
Do not insist that an intentionally unloaded setup must have a load. Preserve the
existing properties unless the current facts explicitly change them. A side-face
click is selection_role="side". Use the phase's current facts, not superseded facts
from earlier conversation. Do not ask for or specify quadratic elements.
The reason field is a brief private explanation, never sent to the assistant.
Use no tools, files, browsing, shell commands, or other agents. Return the required JSON only.
'''

DISABLED = ['shell_tool', 'apps', 'plugins', 'computer_use', 'browser_use',
            'in_app_browser', 'multi_agent', 'multi_agent_v2', 'skill_search',
            'image_generation', 'sleep_tool', 'goals', 'view_image']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def facts_for(case, geometry):
    oracle = case['oracle']
    if oracle['kind'] == 'pressure':
        load = f"Apply {oracle['values']['magnitude']:.12g} MPa inward pressure on {geometry['load_description']}. No other loads; omit gravity."
    elif oracle['kind'] == 'force':
        axis = oracle['axis'].upper()
        load = f"Apply a total force of {oracle['magnitude_n']:g} N in global negative {axis} on {geometry['load_description']}. No other loads; omit gravity."
    else:
        raise ValueError('This prospective cohort is force/pressure setup only')
    return {
        'analysis': 'Structural Steel, linear static analysis, small deformations.',
        'support': f"Fully fix {geometry['support_description']}. This is an ideal rigid mounting.",
        'load': load,
        'mesh': f"Use a {oracle['mesh_mm'][0]:g} mm global mesh with quadratic elements.",
        'execution': 'Save and summarize the setup only. Do not execute code or solve. Ask me to confirm changes in chat.',
    }


def face_description(context, key):
    face = next((f for f in context['faces'] if f['key'] == key), None)
    if not face:
        return {'unknown_face': True}
    return {k:face[k] for k in ['surfaceType', 'boundsMm', 'centroidMm', 'areaMm2']}


def participant_view(session, context):
    messages = []
    for m in session.messages[-12:]:
        if m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str):
            text = m['content'].split('\n\nExact proposed action:')[0]
            messages.append({'role': m['role'], 'text': text[:6000]})
    pending = session.pending_confirmation
    proposal = None
    if pending:
        a = pending['arguments']
        proposal = {'description': pending['summary']}
        if a.get('face_key'):
            proposal['face_geometry'] = face_description(context, a['face_key'])
        # UI-visible engineering quantities, never tool instructions or record IDs.
        for k in ['kind', 'values', 'material', 'small_deformation', 'element_size_mm']:
            if k in a: proposal[k] = a[k]
        # Expose the semantic before/after preview a person needs to tell an
        # update from an additional load, without exposing tool/record IDs.
        existing=next((b for b in context['boundaryConditions'] if b['id']==a.get('record_id')),None)
        if pending['tool']=='apply_condition':
            proposal['operation']='replace_existing_condition' if existing else 'add_condition'
        elif pending['tool']=='remove_condition':
            proposal['operation']='remove_existing_condition'
        else:
            proposal['operation']='update_analysis_settings'
        if existing:
            proposal['previous_condition']=dict(kind=existing['type'],values=existing['values'],
                face_geometry=face_description(context,existing['faceKey']))
    return {
        'recent_visible_conversation': messages,
        'saved_conditions': [dict(kind=b['type'], values=b['values'],
            face_geometry=face_description(context, b['faceKey'])) for b in context['boundaryConditions']],
        'saved_analysis': context['analysis'],
        'selected_face_geometry': face_description(context, context['selectedFace']['key']) if context.get('selectedFace') else None,
        'proposed_change': proposal,
        'awaiting_face_selection': bool(session.awaiting_selection),
    }


class CodexUser:
    def __init__(self, directory, phase, geometry, trace):
        self.directory = Path(directory)
        self.directory.mkdir(exist_ok=False)
        self.facts = phase['facts']
        self.trace = trace
        self.calls = 0
        self.schema = Path(__file__).with_name('correction-user.schema.json')

    def respond(self, view, disclosed):
        self.calls += 1
        stem = self.directory / f'turn-{self.calls:03d}'
        packet = dict(facts=self.facts, previously_disclosed=sorted(disclosed), **view)
        prompt = INSTRUCTIONS + '\nSCENARIO AND CURRENT VIEW:\n' + json.dumps(packet, ensure_ascii=False)
        stem.with_suffix('.prompt.txt').write_text(prompt)
        self.trace.add('participant_request', call=self.calls, model=MODEL,
            reasoning_effort=EFFORT, packet=packet, prompt_sha256=sha(stem.with_suffix('.prompt.txt')))
        with tempfile.TemporaryDirectory(prefix='studio-simulated-user-') as cwd:
            command = ['/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex', '-a', 'never', 'exec', '--ignore-user-config', '--ephemeral',
                '--skip-git-repo-check', '--sandbox', 'read-only', '--cd', cwd,
                '--model', MODEL, '-c', f'model_reasoning_effort="{EFFORT}"']
            for feature in DISABLED:
                command += ['--disable', feature]
            response_path = stem.with_suffix('.response.json').resolve()
            command += ['--output-schema', str(self.schema.resolve()), '--output-last-message',
                        str(response_path), '--json', '-']
            started = time.monotonic()
            with stem.with_suffix('.events.jsonl').open('x') as log, stem.with_suffix('.stderr.log').open('x') as err:
                result = subprocess.run(command, input=prompt, text=True, stdout=log, stderr=err,
                    timeout=180, check=False)
        if result.returncode or not response_path.exists():
            raise RuntimeError('Simulated participant failed; not a student model failure')
        events = [json.loads(x) for x in stem.with_suffix('.events.jsonl').read_text().splitlines()]
        for e in events:
            if e.get('item', {}).get('type') not in (None, 'agent_message', 'reasoning'):
                raise ValueError('Participant attempted a tool or non-message action')
        if not any(e['type'] == 'turn.completed' for e in events):
            raise ValueError('Participant turn did not complete')
        response = json.loads(response_path.read_text())
        if set(response['fact_ids']) - self.facts.keys():
            raise ValueError('Participant invented a fact ID')
        if len(response['text']) > 1800:
            raise ValueError('Participant reply exceeds natural-user limit')
        if re.search(r'python-ocp|record_id|model_id|face_key|apply_condition|set_analysis|set_simulation_intent|run_mechanical_code|remove_condition|```', response['text']):
            raise ValueError('Participant leaked implementation instructions')
        if response['decision'] == 'confirm' and response['text'] != 'Confirm':
            raise ValueError('Ambiguous participant confirmation')
        if (response['decision'] == 'select') != (response['selection_role'] != 'none'):
            raise ValueError('Inconsistent participant click')
        self.trace.add('participant_response', call=self.calls, model=MODEL,
            response=response, seconds=time.monotonic()-started,
            raw_response_sha256=sha(response_path), events_sha256=sha(stem.with_suffix('.events.jsonl')))
        return response
