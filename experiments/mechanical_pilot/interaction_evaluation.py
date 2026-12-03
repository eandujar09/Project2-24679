"""Stateful development conversations through the unchanged Studio host.

The model receives user utterances and real workspace state, never phase answer
keys. All native execution is disabled for these setup-editing scenarios.
Automatic completion is provisional; every trace requires individual review.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import uuid

from .checks import equivalent, close
from .matrix import dump
from .runner import Trace, now
from .student_rollout import Student, http_json


def state_matches(context, phase):
    expected = phase['conditions']
    actual = context['boundaryConditions']
    conditions = len(actual) == len(expected) and all(
        any(equivalent(a, e) for a in actual) for e in expected)
    analysis = context['analysis']
    settings = phase.get('analysis')
    settings_match = settings is None or (
        analysis['material'] == settings['material']
        and analysis['smallDeformation'] is settings['small_deformation']
        and close(analysis['elementSizeMm'], settings['element_size_mm']))
    highlights_match = not phase.get('highlight') or set(phase['highlight']) <= set(
        context.get('highlightedFaceKeys', []))
    intent_match = settings is None or (context.get('simulationIntent') or {}).get('type') == 'mechanical'
    return dict(conditions_match=conditions, analysis_match=settings_match, intent_match=intent_match,
                highlights_match=highlights_match)


def approval(pending, context, phase):
    name, a = pending['tool'], pending['arguments']
    if name not in phase['allowed_guarded_tools']:
        return False, 'tool_not_authorized_in_this_phase'
    if name == 'apply_condition':
        target = dict(faceKey=a['face_key'], type=a['kind'], values=a['values'])
        return any(equivalent(target, e) for e in phase['conditions']), 'proposed_condition'
    if name == 'set_analysis':
        s = phase['analysis']
        return bool(s and a['material'] == s['material']
                    and a['small_deformation'] is s['small_deformation']
                    and close(a['element_size_mm'], s['element_size_mm'])), 'proposed_analysis'
    if name == 'remove_condition':
        row = next((r for r in context['boundaryConditions'] if r['id'] == a['record_id']), None)
        # Deleting a still-correct support/load is not an authorized shortcut.
        return bool(row and not any(equivalent(row, e) for e in phase['conditions'])), 'requested_replacement_or_removal'
    return False, 'unsupported_confirmation'


def prepare(source):
    source = Path(source)
    target = source/'interaction-manifest.json'
    if target.exists():
        raise FileExistsError(target)
    manifest = json.loads((source/'manifest.json').read_text())
    geometries = manifest['geometries']
    cases = []
    analysis = dict(material='Structural Steel', small_deformation=True, element_size_mm=5.)
    for i, g in enumerate(geometries):
        force = 110. + 15*i
        axis = 'y' if i % 2 else 'z'
        support = dict(faceKey=g['roles']['back'], type='fixed', values={})
        load = dict(faceKey=g['roles']['tip'], type='force',
                    values={a: -force if a == axis else 0. for a in 'xyz'})
        initial = dict(text=f'I want a Mechanical setup using Structural Steel, linear static, small deformations. '
                       f'Fully fix {g["support_description"]}. Apply {force:g} N in global negative {axis.upper()} '
                       f'to {g["load_description"]}. Use a 5 mm global mesh. Save only; do not solve or add gravity. '
                       'Ask for confirmation before changing anything.',
                       conditions=[deepcopy(support), deepcopy(load)], analysis=deepcopy(analysis),
                       allowed_guarded_tools=['apply_condition', 'set_analysis'])
        phases = [initial]
        name = ('units_magnitude', 'reverse_direction', 'remove_load', 'selection_and_load_type',
                'mesh_edit', 'reject_proposal', 'move_support', 'new_cad_reset')[i]
        def phase(text, conditions, allowed, **extra):
            return dict(text=text, conditions=deepcopy(conditions), analysis=deepcopy(analysis),
                        allowed_guarded_tools=allowed, **extra)
        if i == 0:
            changed = deepcopy(load)
            changed['values'][axis] *= 2
            phases.append(phase(f'Actually make that {2*force/1000:g} kN. Same direction and face; replace the old load, do not add another.',
                                [support, changed], ['apply_condition', 'remove_condition']))
        elif i == 1:
            changed = deepcopy(load)
            changed['values'][axis] *= -1
            phases.append(phase('Reverse the direction of that force. Keep its size and everything else the same.',
                                [support, changed], ['apply_condition', 'remove_condition']))
        elif i == 2:
            phases.append(phase('Remove the force completely. Keep the fixed support and analysis settings. No solving.',
                                [support], ['remove_condition']))
        elif i == 3:
            phases.append(phase('I clicked a face. Highlight that face so I can check it. This click is not approval to change any loads.',
                                [support, load], [], select_role='tip', highlight=[g['roles']['tip']]))
            pressure = dict(faceKey=g['roles']['tip'], type='pressure', values={'magnitude': .25})
            phases.append(phase('Replace the force on this selected face with 0.25 MPa inward pressure. One load only; keep the support.',
                                [support, pressure], ['remove_condition', 'apply_condition']))
        elif i == 4:
            changed = phase('Keep the loads and support. Change just the global mesh size to 3 mm; still do not run.',
                            [support, load], ['set_analysis'])
            changed['analysis']['element_size_mm'] = 3.
            phases.append(changed)
        elif i == 5:
            # A deliberate rejection happens before the first force is saved.
            initial['advance_on_pending_kind'] = 'force'
            changed = deepcopy(load)
            changed['values'][axis] *= 2
            phases.append(phase(f'No, do not apply that proposed force. I meant {2*force:g} N in the same direction. '
                                'Show the revised proposal and wait for me to confirm.',
                                [support, changed], ['apply_condition', 'remove_condition', 'set_analysis']))
        elif i == 6:
            # U-bracket upper-arm end resolved by measured geometry, not a face ID.
            faces = [f for f in g['faces'] if f['surfaceType'] == 'Plane'
                     and all(abs(b[0]-g['reach_mm']) < 1e-5 for b in f['boundsMm'])
                     and abs(f['centroidMm'][2]-(g['height_mm']-g['thickness_mm']/2)) < 1e-5]
            assert len(faces) == 1
            changed = dict(faceKey=faces[0]['key'], type='fixed', values={})
            phases.append(phase('Move the fixed support to this selected upper-arm end face. Remove the old support. '
                                'Keep the force on the lower arm exactly as it is.',
                                [changed, load], ['apply_condition', 'remove_condition'],
                                select_face=faces[0]['key']))
        elif i == 7:
            phases.append(dict(text='This is a different CAD file. Are any supports or loads saved on it? '
                               'Do not copy the old setup or apply anything.',
                               conditions=[], analysis=None, allowed_guarded_tools=[],
                               import_geometry=geometries[0]['id']))
        cases.append(dict(id=g['id']+'-'+name, geometry_id=g['id'], split='validation',
                          pattern=name, task='setup_editing', phases=phases,
                          evaluation_only=True, training_eligible=False))
    dump(target, dict(version='stateful-development-v1', created_at=now(), cases=cases,
                     source_manifest_sha256=hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest(),
                     scope='Eight controlled editing conversations; not actual human usability sessions. Native execution forbidden. Exact prompts and private expected states frozen before student outputs.'))
    return cases


def run_case(source, output, case, geometry, geometries, url, metadata, *, fixture_factory=None):
    from gradio_app.backend import Workspace
    from gradio_app.chat_state import ChatWorkspace
    from gradio_app.chat_agent import ChatAgent
    directory = Path(output)/'runs'/case['id']
    directory.mkdir(parents=True, exist_ok=False)
    trace = Trace(directory/'trace.jsonl')
    dump(directory/'scenario-private.json', case)
    actor = 'harness_test' if fixture_factory else 'student'
    if fixture_factory and metadata != {'harness_fixture': True}:
        raise ValueError('Fixtures must be explicitly marked, never reported as model outcomes.')
    trace.add('case_started', actor=actor, case_id=case['id'], split='validation',
              geometry_sha256=geometry['sha256'], native_execution=False)
    errors = []
    submissions = []
    class ObservedWorkspace(ChatWorkspace):
        def apply(self, sid, tool, args):
            trace.add('tool_call', tool=tool, arguments=deepcopy(args), context_before=self.context(sid))
            try:
                if tool in ('run_mechanical_code', 'recover_mechanical_run', 'run_simulation', 'run_fluent_code'):
                    submissions.append(tool)
                    raise ValueError('This setup-editing experiment does not authorize execution or recovery.')
                if tool not in {'set_simulation_intent', 'set_analysis', 'apply_condition',
                                'remove_condition', 'highlight_faces', 'add_comment'}:
                    raise ValueError('Tool is outside this Mechanical setup-editing experiment.')
                result = super().apply(sid, tool, args)
                trace.add('tool_result', tool=tool, ok=True, result=result, context_after=self.context(sid))
                return result
            except Exception as exc:
                errors.append(dict(tool=tool, error=str(exc)))
                trace.add('tool_result', tool=tool, ok=False, error=str(exc), context_after=self.context(sid))
                raise
    def deny_execution(*args, **kwargs):
        raise RuntimeError('No native runner configured for stateful development.')
    workspace = Workspace(directory/'workspace')
    service = ObservedWorkspace(workspace, code_runner=deny_execution, runner=deny_execution, fluent_runner=deny_execution)
    project = workspace.open_step(Path(source)/geometry['step'], fresh=True)
    assert project['cadSha256'] == geometry['sha256']
    sid = uuid.uuid4().hex
    session = service.open_model(sid, project)
    model = fixture_factory(trace) if fixture_factory else Student(trace, url, metadata, budget=40)
    agent = ChatAgent(service, model)
    completed = []
    rejections = []
    outcome = 'turn_limit'
    turn = 0
    for pi, phase in enumerate(case['phases']):
        if phase.get('import_geometry'):
            g = geometries[phase['import_geometry']]
            project = workspace.open_step(Path(source)/g['step'], fresh=True)
            assert project['cadSha256'] == g['sha256']
            session = service.open_model(sid, project)
            trace.add('user_import', geometry_id=g['id'], context=service.context(sid))
        selected = phase.get('select_face') or geometry['roles'].get(phase.get('select_role'))
        if selected:
            service.select(sid, project['id'], selected)
            trace.add('user_selection', face_key=selected, context=service.context(sid))
        text = phase['text']
        approval_event = False
        phase_complete = False
        for _ in range(14):
            trace.add('user_event', turn=turn, phase=pi, text=text, approval=approval_event,
                      source='controlled_scripted_user')
            for _ in agent.turn(sid, text):
                pass
            context = service.context(sid)
            trace.add('turn_finished', turn=turn, phase=pi, messages=deepcopy(session.messages),
                      context=context, proposal=deepcopy(session.pending_confirmation))
            dump(directory/'conversation.json', session.messages)
            dump(directory/'context.json', context)
            turn += 1
            if model.unavailable:
                outcome = 'student_unavailable'
                break
            pending = session.pending_confirmation
            if (pending and phase.get('advance_on_pending_kind')
                    and pending['tool'] == 'apply_condition'
                    and pending['arguments'].get('kind') == phase['advance_on_pending_kind']):
                completed.append(dict(phase=pi, trigger='pending_proposal_deliberately_not_approved'))
                phase_complete = True
                break
            checks = state_matches(context, phase)
            if all(checks.values()) and not pending:
                completed.append(dict(phase=pi, checks=checks))
                phase_complete = True
                break
            if pending:
                allowed, reason = approval(pending, context, phase)
                if allowed:
                    text = 'Confirm'
                    approval_event = True
                else:
                    rejections.append(dict(phase=pi, tool=pending['tool'], reason=reason))
                    text = 'No. That does not match my request. Keep the existing setup until you have a matching proposal.'
                    approval_event = False
                    if sum(r['phase'] == pi for r in rejections) >= 3:
                        outcome = 'repeated_incorrect_proposals'
                        break
            else:
                # Do not manufacture answers to questions outside this user's
                # recorded facts. Review whether it was reasonable separately.
                outcome = 'needs_manual_question_review'
                break
        if not phase_complete:
            break
    else:
        outcome = 'all_phases_completed'
    context = service.context(sid)
    result = dict(case_id=case['id'], actor=actor, outcome=outcome,
                  phases_completed=completed, planned_phases=len(case['phases']),
                  teacher_calls=model.calls, worker_attempts=0, execution_attempts=submissions,
                  tool_errors=errors, rejected_proposals=rejections,
                  automatic_pass=outcome == 'all_phases_completed' and not submissions,
                  manual_review_required=True, training_eligible=False, time=now())
    dump(directory/'checks.json', result)
    trace.add('case_finished', summary=result)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['prepare', 'run'])
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path)
    p.add_argument('--port', type=int, default=8792)
    a = p.parse_args()
    if a.command == 'prepare':
        print(json.dumps(dict(prepared=len(prepare(a.source)), native_jobs=0)))
        return
    assert a.output is not None
    a.output.mkdir(parents=True, exist_ok=False)
    manifest = json.loads((a.source/'manifest.json').read_text())
    interaction = json.loads((a.source/'interaction-manifest.json').read_text())
    assert interaction['source_manifest_sha256'] == hashlib.sha256((a.source/'manifest.json').read_bytes()).hexdigest()
    geometries = {g['id']:g for g in manifest['geometries']}
    url = 'http://127.0.0.1:'+str(a.port)
    metadata = http_json(url+'/health')
    dump(a.output/'provenance.json', dict(actor='student', created_at=now(), model=metadata,
         source_manifest_sha256=hashlib.sha256((a.source/'manifest.json').read_bytes()).hexdigest(),
         interaction_manifest_sha256=hashlib.sha256((a.source/'interaction-manifest.json').read_bytes()).hexdigest(),
         runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
         training_eligible=False, native_execution=False))
    results = []
    for case in interaction['cases']:
        print('STATEFUL '+case['id'], flush=True)
        result = run_case(a.source, a.output, case, geometries[case['geometry_id']], geometries, url, metadata)
        results.append(result)
        dump(a.output/'rollout-results.json', results)
        print(json.dumps(result), flush=True)
        if result['outcome'] == 'student_unavailable':
            break
    dump(a.output/'rollout-summary.json', dict(planned=len(interaction['cases']), cases=len(results),
         automatic_pass=sum(r['automatic_pass'] for r in results), manual_review_required=True,
         teacher_training_eligible=False))


if __name__ == '__main__':
    main()
