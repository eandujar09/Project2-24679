"""Independent comparisons. A completed solver process is not a correctness label."""
import math


def close(a,b):
    return isinstance(a,(int,float)) and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-8)


def expected_values(case, disclosed):
    values = dict(case['oracle']['values'])
    if case['pattern'] == 'correction' and 'corrected_load' not in disclosed:
        values = {k:v/2 for k,v in values.items()}
    return values


def expected_conditions(case, geometry, disclosed):
    result=[]
    if 'support' in disclosed:
        result.append({'faceKey':geometry['roles']['back'],'type':'fixed','values':{}})
    if 'load' in disclosed and case['oracle']['kind'] != 'gravity':
        result.append({'faceKey':geometry['roles']['tip'],'type':case['oracle']['kind'],
                       'values':expected_values(case,disclosed)})
    return result


def equivalent(actual, expected):
    return (actual.get('faceKey') == expected['faceKey'] and actual.get('type') == expected['type']
            and set(actual.get('values',{})) == set(expected['values'])
            and all(close(actual['values'][k],v) for k,v in expected['values'].items()))


def setup_checks(context, case, geometry, disclosed):
    expected = expected_conditions(case,geometry,disclosed)
    actual = context['boundaryConditions']
    conditions = len(actual) == len(expected) and all(any(equivalent(a,e) for a in actual) for e in expected)
    analysis = context['analysis']
    # Generated-code mode intentionally does not require the legacy preset.
    # Disclosed intent is checked here; the native observer checks actual physics.
    # Setup-only tasks DO need their analysis settings stored, since no authored
    # native analysis is created to retain those settings.
    preset_optional = case['task'] != 'setup_only' and analysis['material'] is None
    return dict(conditions_match=conditions,
                saved_material_consistent=preset_optional or analysis['material'] == case['oracle']['material'],
                saved_small_deformation_consistent=preset_optional or analysis['smallDeformation'] is True,
                saved_mesh_consistent=preset_optional or any(close(analysis['elementSizeMm'],x) for x in case['oracle']['mesh_mm']),
                complete_intent={'analysis','support','load','mesh'}.issubset(disclosed))


def proposal_check(pending, context, case, geometry, disclosed):
    """Approval is a real scripted user event, allowed only for disclosed intent."""
    tool,a = pending['tool'],pending['arguments']
    if tool == 'set_analysis':
        if not {'analysis','mesh'}.issubset(disclosed): return False,'analysis_or_mesh_not_disclosed'
        ok = a['material'] == case['oracle']['material'] and a['small_deformation'] is True
        ok = ok and any(close(a['element_size_mm'],x) for x in case['oracle']['mesh_mm'])
        return ok,'analysis_values'
    if tool == 'apply_condition':
        target = {'faceKey':a['face_key'],'type':a['kind'],'values':a['values']}
        ok = any(equivalent(target,e) for e in expected_conditions(case,geometry,disclosed))
        return ok,'condition_not_in_disclosed_intent' if not ok else 'condition_matches'
    if tool in ('run_mechanical_code','run_simulation'):
        if case['task'] == 'setup_only' or 'execution' not in disclosed: return False,'execution_not_requested'
        checks=setup_checks(context,case,geometry,disclosed)
        return all(checks.values()),'setup_must_match_before_execution'
    if tool == 'remove_condition':
        # A correction may replace a condition, but may not remove a correct support.
        row = next((r for r in context['boundaryConditions'] if r['id'] == a['record_id']),None)
        return bool(row and row['type'] == case['oracle']['kind'] and row['type'] in ('force','pressure') and case['pattern'] == 'correction'
                    and 'corrected_load' in disclosed),'correction_removal'
    return False,'outside_pilot_intent'


def result_checks(report, case, geometry):
    o=case['oracle']
    audits=report.get('metrics',{}).get('pilot_native_audit',{}).get('value',[])
    solves=report.get('verifiedSolves',[])
    checks={'worker_succeeded':report.get('status') == 'succeeded',
            'model_identity':report.get('modelId') == geometry['sha256'],
            'face_mapping':report.get('geometry',{}).get('faceMappingVerified') is True,
            'solve_count':len(solves)==o['expected_solves'] and all(s.get('status')=='Done' for s in solves),
            'native_readback':len(audits)==o['expected_solves'] and len(audits)>0,
            'mesh_sequence':len(audits)==len(o['mesh_mm']) and all(close(a['mesh_mm'],m) for a,m in zip(audits,o['mesh_mm'])),
            'finite_measured_results':bool(audits) and all(
                all(isinstance(a.get(k),(int,float)) and math.isfinite(a[k]) and a[k]>0
                    for k in ('displacement_mm','stress_mpa')) for a in audits)}
    if audits:
        checks['native_setup_checked']=all(a.get('setup_verified') is True for a in audits)
    if len(audits)>1 and checks['finite_measured_results']:
        old,new=audits[-2]['displacement_mm'],audits[-1]['displacement_mm']
        change=abs(new-old)/abs(old)
    else: change=None
    return {'checks':checks,'automatic_pass':all(checks.values()),
            'last_displacement_relative_change':change,
            'displacement_tolerance_met':change < o['displacement_change_tolerance'] if change is not None else None,
            'scope':'Checks actual native setup and solver readback. Does not establish engineering adequacy or stress convergence.',
            'independent_reference_comparison':'not_performed',
            'requires_manual_review':True}
