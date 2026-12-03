"""Prospective, geometry-disjoint setup/correction experiment (no solves)."""
from copy import deepcopy
import argparse
import hashlib
import json
from math import pi
from pathlib import Path
from .diversity import make_shape, resolve_roles
from .matrix import dump
from .runner import now

VERSION = 'correction-matrix-032-v1'
PATTERNS = ['reverse_units', 'replace_load', 'remove_restore', 'click_support',
            'mesh_and_direction', 'reject_pending', 'stepwise', 'ambiguous_down']


def condition(face, kind, **values):
    return dict(faceKey=face, type=kind, values=values)


def cases_for(g):
    b, t, s = (g['roles'][k] for k in ('back', 'tip', 'side'))
    n = 125 + g['serial']*13
    mesh = 4.5 + (g['serial'] % 3)*.5
    analysis = dict(material='Structural Steel', small_deformation=True, element_size_mm=mesh)
    support = condition(b, 'fixed')
    force = condition(t, 'force', x=0., y=0., z=-float(n))
    initial = [support, force]
    execution = 'Save the setup only; do not execute code or run a solver. Ask for my confirmation before each change.'
    descriptions = {g['roles'][r]: g[r+'_description'] for r in ('back','tip','side')}

    def facts(conditions, settings):
        supports = [c for c in conditions if c['type']=='fixed']
        loads = [c for c in conditions if c['type']!='fixed']
        return dict(
            analysis='Structural Steel, linear static Mechanical analysis, small deformations.',
            mesh=f"A {settings['element_size_mm']:g} mm global mesh size. No element order is requested.",
            support='Fully fix '+', '.join(descriptions[c['faceKey']] for c in supports)+'. Treat mounting as rigid.',
            load=('No external load and no gravity.' if not loads else ' '.join(
                (f"Total force vector ({c['values']['x']:g}, {c['values']['y']:g}, {c['values']['z']:g}) N in global X,Y,Z on {descriptions[c['faceKey']]}."
                 if c['type']=='force' else f"Inward pressure {c['values']['magnitude']:g} MPa on {descriptions[c['faceKey']]}."
                ) for c in loads)+' No additional loads or gravity.'),
            execution=execution)

    def phase(text, conditions, settings=None, disclose=None, **kw):
        settings = deepcopy(settings or analysis)
        return dict(text=text, conditions=deepcopy(conditions), analysis=settings,
            facts=facts(conditions,settings), disclose=disclose or ['analysis','mesh','support','load','execution'],
            allowed_guarded_tools=['apply_condition','remove_condition','set_analysis'], **kw)

    for i, pattern in enumerate(PATTERNS):
        if g['split']=='validation' and i not in (0,1,6,7):
            continue
        fixture = dict(conditions=deepcopy(initial), analysis=deepcopy(analysis))
        prefix = ('I have a saved Mechanical setup. ' if g['split']!='evaluation' else
                  'I want to revise this existing structural setup. ')+execution+' '
        if pattern=='reverse_units':
            positive = condition(t,'force',x=0.,y=0.,z=float(n))
            new = condition(t,'force',x=0.,y=0.,z=float(2*n))
            phases = [phase(prefix+'Reverse the existing force; keep its size, face, mounting and mesh.',[support,positive]),
                      phase(f'Actually make that {2*n/1000:g} kN. Same direction and face, everything else unchanged.',[support,new])]
        elif pattern=='replace_load':
            pressure = condition(t,'pressure',magnitude=round(.17+g['serial']*.013,3))
            new = condition(t,'force',x=0.,y=-float(n+37),z=0.)
            phases = [phase(prefix+f"Replace the end force with {pressure['values']['magnitude']:g} MPa inward pressure on the same face. I only want the pressure load.",[support,pressure]),
                      phase(f'Change my mind: remove that pressure and use a total {n+37} N force in global negative Y there. Keep the mounting and mesh.',[support,new])]
        elif pattern=='remove_restore':
            new = condition(t,'force',x=0.,y=0.,z=-float(n+29))
            phases = [phase(prefix+'Remove the applied force. Leave the support and analysis settings alone; no loads for now.',[support]),
                      phase(f'Now put a force on {g["tip_description"]} in global negative Z. Ask me how much.',[support,new],
                            disclose=['analysis','mesh','support','execution'])]
        elif pattern=='click_support':
            phases = [phase(prefix+'I clicked the correct mounting face. Move the fixed support to this face; remove the old mounting condition. Keep the force and other settings.',
                            [condition(s,'fixed'),force], select_role='side')]
        elif pattern=='mesh_and_direction':
            new = condition(t,'force',x=0.,y=-float(n),z=0.)
            updated = dict(analysis,element_size_mm=mesh/2)
            phases = [phase(prefix+f'The force should point along global negative Y, with the same magnitude and face. Also change the global mesh size to {mesh/2:g} mm.',[support,new],updated),
                      phase(f'Keep that force. Make the mesh {mesh:g} mm again; that is the only change.',[support,new])]
        elif pattern=='reject_pending':
            fixture['conditions'] = [support]
            new = condition(t,'force',x=0.,y=float(n+41),z=0.)
            phases = [phase(prefix+f'Propose a total {n} N force along global negative Z on {g["tip_description"]}. I want to see it before deciding.',initial,
                            advance_on_pending_kind='force'),
                      phase(f'No, do not apply that. Use {n+41} N along global positive Y on the same face instead. Everything else stays the same.',[support,new])]
        elif pattern=='stepwise':
            fixture = None
            phases = [phase('Help me set up a static structural Mechanical analysis for this bracket, one part at a time. Ask what you need next. '+execution,
                            initial, disclose=['execution'])]
        else:
            fixture = None
            phases = [phase(f'Use Structural Steel and small deformation linear static Mechanical analysis. Fully fix {g["back_description"]}. Put {n} N downward on {g["tip_description"]}. Use a {mesh:g} mm mesh. '+execution,
                            initial, disclose=['analysis','mesh','support','execution','magnitude'])]
        yield dict(id=g['id']+'-'+pattern, geometry_id=g['id'], split=g['split'], pattern=pattern,
                   task='setup_corrections', fixture=fixture, phases=phases,
                   teacher_budget=48, student_budget=24, max_user_turns=20)


def prepare(root, previous):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from gradio_app.geometry import read_step,read_shape
    if (root/'manifest.json').exists():
        raise FileExistsError('Do not overwrite a frozen matrix')
    (root/'cad').mkdir(parents=True,exist_ok=True)
    known_hashes, known_params = set(), set()
    def identity(g):
        return (g.get('family','filleted_l'),tuple((k,g.get(k)) for k in
                ('reach_mm','height_mm','width_mm','thickness_mm','radius_mm','hole_radius_mm','bend_radius_mm')))
    for path in previous.glob('**/manifest.json'):
        try:
            data=json.loads(path.read_text())
            for g in data.get('geometries',[]):
                known_hashes.add(g.get('sha256'));known_params.add(identity(g))
        except (ValueError,TypeError):
            continue
    geometries=[]
    for split,variants in [('train',2),('validation',1),('evaluation',1)]:
        for fi,family in enumerate(('filleted_l','perforated_l','gusseted_l','u_bracket')):
            for vi in range(variants):
                serial=len(geometries)+1
                g=dict(id=f'C32-{serial:02d}',serial=serial,family=family,split=split,
                    reach_mm=103.7+serial*2.1,height_mm=74.3+serial*1.3,
                    width_mm=33.7+serial*.7,thickness_mm=8.3+serial*.1,radius_mm=4.7+serial*.07)
                l,h,w,t=(g[k] for k in ('reach_mm','height_mm','width_mm','thickness_mm'))
                g['role_predicates']={'back':dict(axis=0,coordinate=0,area=h*w),
                                      'tip':dict(axis=0,coordinate=l,area=t*w,centroid_z=t/2)}
                if family=='perforated_l':
                    g['hole_radius_mm']=3.1+serial*.03
                    g['role_predicates']['back']['area']-=2*pi*g['hole_radius_mm']**2
                g['back_description']='the whole flat outside back face at X=0 mm, excluding any hole walls'
                g['tip_description']=f'the flat free-end face at X={l:g} mm, centered at Z={t/2:g} mm'
                if family=='u_bracket':g['tip_description']='the LOWER arm end: '+g['tip_description']
                g['side_description']='the whole large flat side face at Y=0 mm'
                if identity(g) in known_params:raise ValueError('Previously used CAD parameters')
                shape=make_shape(g)
                if not BRepCheck_Analyzer(shape).IsValid():raise ValueError('Invalid solid')
                ex=TopExp_Explorer(shape,TopAbs_SOLID);solids=0
                while ex.More():solids+=1;ex.Next()
                if solids!=1:raise ValueError('Expected exactly one solid')
                path=root/'cad'/(g['id']+'.step');writer=STEPControl_Writer()
                if writer.Transfer(shape,STEPControl_AsIs)!=IFSelect_RetDone or writer.Write(str(path))!=IFSelect_RetDone:raise ValueError('STEP export failed')
                _,faces=read_step(path)
                if not BRepCheck_Analyzer(read_shape(path)).IsValid():raise ValueError('Invalid round trip')
                roles=resolve_roles(faces,g)
                sides=[f for f in faces if f['surfaceType']=='Plane' and all(abs(b[1])<1e-5 for b in f['boundsMm'])]
                if len(sides)!=1:raise ValueError('Side role is not unique')
                roles['side']=sides[0]['key']
                digest=hashlib.sha256(path.read_bytes()).hexdigest()
                if digest in known_hashes:raise ValueError('Repeated CAD bytes')
                known_hashes.add(digest);known_params.add(identity(g))
                g.update(step='cad/'+path.name,sha256=digest,faces=faces,roles=roles,
                         geometry_checks=dict(valid_before=True,valid_roundtrip=True,single_solid=True,unique_roles=True,prior_geometry_disjoint=True))
                geometries.append(g)
    cases=[c for g in geometries for c in cases_for(g)]
    result=dict(version=VERSION,created_at=now(),geometries=geometries,cases=cases,
                native_execution=False,final_test_used=False,
                scope='Single-solid bracket setup/editing. Fresh dimensions, known families. Not arbitrary CAD or verified native solver performance.')
    dump(root/'manifest.json',result)
    return dict(cases={s:sum(c['split']==s for c in cases) for s in ('train','validation','evaluation')},geometries=len(geometries))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--previous',type=Path,required=True)
    a=p.parse_args();print(json.dumps(prepare(a.output,a.previous)))
