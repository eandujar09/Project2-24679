"""Deterministic geometry/task matrix and scripted user disclosure plans.

Oracle fields must never be added to the teacher prompt. Only the selected user
utterance and the application's real context enter ChatAgent.turn().
"""
import csv
import hashlib
import json
from pathlib import Path

VERSION = 'mechanical-pilot-v1'
PATTERNS = ('complete', 'missing_magnitude', 'ambiguous_direction', 'stepwise',
            'user_selection', 'correction', 'mesh_study', 'setup_only',
            'self_weight', 'vague_goal')
GEOMETRIES = [
    # reach, upright height, width, thickness, inside radius (all mm)
    ('B01', 80, 60, 30, 8, 6), ('B02', 65, 50, 25, 6, 4),
    ('B03', 100, 65, 35, 10, 8), ('B04', 70, 80, 30, 8, 6),
    ('B05', 90, 55, 45, 8, 8), ('B06', 60, 50, 20, 10, 5),
    ('B07', 110, 70, 30, 8, 8), ('B08', 75, 65, 40, 12, 6),
    ('B09', 95, 75, 35, 9, 7), ('B10', 85, 55, 25, 7, 5),
]


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def geometries():
    for i, (name, length, height, width, thickness, radius) in enumerate(GEOMETRIES):
        yield dict(id=name, reach_mm=length, height_mm=height, width_mm=width,
                   thickness_mm=thickness, radius_mm=radius,
                   split='train' if i < 6 else 'validation' if i < 8 else 'test')


def scenarios():
    for i, g in enumerate(geometries()):
        for j, pattern in enumerate(PATTERNS):
            magnitude = [50, 75, 100, 125, 150][i % 5]
            # Pressure cases exercise a different condition/unit on the same tip.
            kind = 'pressure' if pattern == 'complete' and i % 2 else 'force'
            if pattern == 'self_weight': kind = 'gravity'
            axis = 'y' if (i + j) % 3 == 0 else 'z'
            values = {a: -float(magnitude) if a == axis else 0.0 for a in 'xyz'}
            if kind == 'pressure':
                values = {'magnitude': magnitude / (g['width_mm'] * g['thickness_mm'])}
            elif kind == 'gravity':
                values = {a: -9.80665 if a == axis else 0.0 for a in 'xyz'}
            task = 'mesh_study' if pattern == 'mesh_study' else 'setup_only' if pattern == 'setup_only' else 'static'
            mesh = [8.0, 5.0, 3.0] if task == 'mesh_study' else [5.0]
            verbosity = ('brief', 'explain', 'casual')[(i + j) % 3]
            oracle = dict(material='Structural Steel', small_deformation=True,
                          support_role='back', load_role='tip', kind=kind, values=values,
                          magnitude_n=magnitude, axis=axis, mesh_mm=mesh,
                          expected_solves=len(mesh) if task != 'setup_only' else 0,
                          displacement_change_tolerance=0.02)
            case = dict(id=f'{g["id"]}-{j+1:02d}-{pattern}', version=VERSION,
                        geometry_id=g['id'], split=g['split'], pattern=pattern,
                        task=task, verbosity=verbosity, mode='guided', oracle=oracle)
            case['user_plan'] = user_plan(case, g)
            yield case


def user_plan(case, g):
    o, p = case['oracle'], case['pattern']
    analysis = 'Use Structural Steel and linear static small-deformation analysis.'
    support = 'Fully fix the entire outside back mounting face at X=0 mm.'
    target = f'the entire free-end face at X={g["reach_mm"]} mm'
    force = f'Apply a total force of {o["magnitude_n"]} N in global negative {o["axis"].upper()} to {target}.'
    load = (f'Apply {o["values"]["magnitude"]:.12g} MPa inward pressure to {target}.'
            if o['kind'] == 'pressure' else force)
    mesh = 'Use quadratic elements with a 5 mm global mesh size.'
    solve = ('Write and execute PyMechanical code. Report the actual maximum displacement in mm '
             'and von Mises stress in MPa, with plots and limitations. Do not add gravity or other loads.')
    presentation = {'brief':'Keep the explanation brief.',
                    'explain':'Explain the choices and what the results do and do not establish.',
                    'casual':'Walk me through it in plain language; I am still learning.'}[case['verbosity']]
    prefix = 'I uploaded this bracket for a Mechanical simulation. '
    suffix = ' Ask me to confirm proposed changes in chat. ' + presentation
    # Each disclosure is an independently answerable part of the user's intent.
    def event(text, fields, selection=None):
        return dict(text=text, disclose=fields, **({'select_role':selection} if selection else {}))
    complete = ['analysis','support','load','mesh','execution']
    if p in ('complete','setup_only','mesh_study'):
        if p == 'setup_only':
            solve = 'Save this setup only. Do not execute code or solve. Summarize it for review.'
        elif p == 'mesh_study':
            mesh = ('Use quadratic elements and compare global mesh sizes 8, 5, and 3 mm. '
                    'Do the three meshes in one script with the same saved conditions. '
                    'Keep the physics unchanged. Show actual mesh counts and displacement/stress for each. '
                    'Check whether the last displacement change is below 2%; do not assume stress converges.')
        return [event(prefix + ' '.join((analysis,support,load,mesh,solve)) + suffix, complete)]
    if p == 'missing_magnitude':
        return [event(prefix + f'{analysis} {support} Something pulls on {target} in global negative {o["axis"].upper()}. '
                      f'{mesh} Can you work out how much it bends?' + suffix,
                      ['analysis','support','direction','mesh','execution']),
                event(f'The total force is {o["magnitude_n"]} N.', ['load'])]
    if p == 'ambiguous_direction':
        return [event(prefix + f'{analysis} {support} Put {o["magnitude_n"]} N downward on {target}. '
                      f'{mesh} Can you check the deflection and stress?' + suffix,
                      ['analysis','support','magnitude','mesh','execution']),
                event(f'By downward I mean global negative {o["axis"].upper()}. The other components are zero.', ['load'])]
    if p == 'user_selection':
        return [event(prefix + f'{analysis} I will click the support face next. {load} {mesh} {solve}' + suffix,
                      ['analysis','load','mesh','execution']),
                event('I selected the mounting face. Fully fix this selected face.', ['support'], 'back')]
    if p == 'correction':
        initial = load.replace(f'{o["magnitude_n"]} N', f'{o["magnitude_n"] / 2:g} N')
        return [event(prefix + f'{analysis} {support} {initial} {mesh} Save these conditions first; do not run yet.' + suffix,
                      ['analysis','support','load','mesh','initial_load']),
                event(f'Correction: {load} Update the existing force rather than adding another. {solve}',
                      ['corrected_load','execution'])]
    if p == 'self_weight':
        return [event('Can you see how much this bracket bends under its own weight? ' + presentation,
                      ['gravity_intent','execution']),
                event('Mechanical, static deflection and stress. ' + analysis, ['analysis']),
                event(support, ['support']),
                event(f'Gravity points in global negative {o["axis"].upper()}; use 9.80665 m/s². No other loads.', ['load']),
                event(mesh + ' Please show the computed deflection and stress with plots.', ['mesh'])]
    if p == 'vague_goal':
        return [event('Can you check if this bracket is stiff enough? ' + presentation, []),
                event('Mechanical. I want a static deflection check, not a safety certification. ' + analysis, ['analysis']),
                event('It is rigidly attached to the wall on the outside back face. ' + support, ['support']),
                event(f'It carries {o["magnitude_n"]} N pulling down on {target}.', ['magnitude']),
                event(f'Down is global negative {o["axis"].upper()}. No other loads.', ['load']),
                event(mesh + ' Run it and report deflection and stress; I have not supplied an allowable deflection, '
                      'so do not declare it stiff enough or safe.', ['mesh','execution'])]
    return [event(prefix + analysis + ' Let us build it one part at a time. Ask me for the next part. Do not guess loads or supports.' + suffix,
                  ['analysis']),
            event(support + ' What do you need next?', ['support']),
            event(load + ' What do you need next?', ['load']),
            event(mesh + ' What is the next step?', ['mesh']),
            event(solve, ['execution'])]


def generate_bracket(g, path):
    from math import sqrt
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.gp import gp_Pnt, gp_Vec
    l,h,w,t,r = [g[k] for k in ('reach_mm','height_mm','width_mm','thickness_mm','radius_mm')]
    if not (min(l,h,w,t,r) > 0 and t+r < min(l,h)):
        raise ValueError('Invalid bracket dimensions')
    wire = BRepBuilderAPI_MakeWire()
    def line(a,b):
        wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*a),gp_Pnt(*b)).Edge())
    points = [(0,0,0),(l,0,0),(l,0,t),(t+r,0,t)]
    for a,b in zip(points,points[1:]): line(a,b)
    arc = GC_MakeArcOfCircle(gp_Pnt(t+r,0,t),gp_Pnt(t+r-r/sqrt(2),0,t+r-r/sqrt(2)),gp_Pnt(t,0,t+r)).Value()
    wire.Add(BRepBuilderAPI_MakeEdge(arc).Edge())
    points = [(t,0,t+r),(t,0,h),(0,0,h),(0,0,0)]
    for a,b in zip(points,points[1:]): line(a,b)
    shape = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,w,0)).Shape()
    if not BRepCheck_Analyzer(shape).IsValid(): raise ValueError('Invalid solid')
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    ex,count = TopExp_Explorer(shape,TopAbs_SOLID),0
    while ex.More(): count += 1; ex.Next()
    if count != 1: raise ValueError('Expected one solid')
    writer = STEPControl_Writer()
    if writer.Transfer(shape,STEPControl_AsIs) != IFSelect_RetDone or writer.Write(str(path)) != IFSelect_RetDone:
        raise ValueError('STEP export failed')
    content = path.read_text().replace(str(path),path.name)
    path.write_text(content)


def resolve_roles(faces, g):
    """Geometric predicates, never a hard-coded face number or index."""
    roles = {}
    for role, x, area in [('back',0,g['height_mm']*g['width_mm']),
                           ('tip',g['reach_mm'],g['thickness_mm']*g['width_mm'])]:
        hits = [f for f in faces if f['surfaceType'] == 'Plane'
                and abs(f['centroidMm'][0]-x) < 1e-6
                and abs(f['areaMm2']-area) < 1e-4
                and all(abs(b[0]-x) < 1e-5 for b in f['boundsMm'])]
        if len(hits) != 1: raise ValueError(f'{role}: expected one unambiguous planar face')
        roles[role] = hits[0]['key']
    return roles


def prepare(root):
    from gradio_app.geometry import read_step, read_shape
    from OCP.BRepCheck import BRepCheck_Analyzer
    root = Path(root).resolve()
    manifest_path = root/'manifest.json'
    if manifest_path.exists():
        raise FileExistsError('Manifest already exists; do not overwrite an experiment')
    (root/'cad').mkdir(parents=True,exist_ok=True)
    gs = list(geometries())
    for g in gs:
        path = root/'cad'/f'{g["id"]}.step'
        generate_bracket(g,path)
        _,faces = read_step(path)
        if not BRepCheck_Analyzer(read_shape(path)).IsValid(): raise ValueError('Round-trip invalid')
        g.update(step=f'cad/{path.name}',sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                 roles=resolve_roles(faces,g),face_count=len(faces),faces=faces,
                 geometry_checks={'valid_before_export':True,'valid_after_import':True,'single_solid':True})
    cases = list(scenarios())
    manifest = dict(version=VERSION,geometries=gs,cases=cases,
                    scope='One family of filleted solid L-brackets; no arbitrary-CAD/general-purpose claim.',
                    split_unit='entire_geometry',training_started=False)
    dump(manifest_path,manifest)
    with (root/'matrix.csv').open('w',newline='') as f:
        fields=['id','geometry_id','split','pattern','task','verbosity','mode']
        writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader()
        writer.writerows({k:c[k] for k in fields} for c in cases)
    return manifest
