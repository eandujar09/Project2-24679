"""Cross CAD families, physical experiments and independent disclosure styles.

This is a new immutable batch. It never changes the first pilot's CAD, splits,
answer keys or raw traces. Geometry roles are resolved from measured surfaces.
"""
import argparse
import csv
import hashlib
import json
from math import pi, sqrt
from pathlib import Path

from .matrix import dump, generate_bracket

VERSION = 'mechanical-diversity-v2'
FAMILIES = ('filleted_l', 'perforated_l', 'gusseted_l', 'u_bracket', 'curved_bracket')
EXPERIMENTS = ('force_y', 'force_z', 'pressure', 'self_weight')
STYLES = ('complete', 'missing_value', 'ambiguous_direction', 'stepwise', 'user_selection', 'correction')


def geometry_specs():
    for fi, family in enumerate(FAMILIES):
        for variant in range(2):
            g=dict(id=f'D{fi+1}{variant+1}',family=family,variant=variant,
                   reach_mm=72+12*variant,height_mm=60+10*variant,
                   width_mm=28+8*variant,thickness_mm=7+2*variant,radius_mm=5+variant,
                   split='validation' if family=='u_bracket' else 'test' if family=='curved_bracket' else 'train')
            l,h,w,t=(g[k] for k in ('reach_mm','height_mm','width_mm','thickness_mm'))
            g['role_predicates']={'back':dict(axis=0,coordinate=0,area=h*w),
                                  'tip':dict(axis=0,coordinate=l,area=t*w,centroid_z=t/2)}
            g['support_description']='the entire flat outside back mounting face at X=0 mm'
            g['load_description']=f'the entire flat free-end face at X={l} mm'
            if family=='perforated_l':
                g['hole_radius_mm']=3+variant
                g['role_predicates']['back']['area']-=2*pi*g['hole_radius_mm']**2
                g['support_description']+=' (the flat face around the mounting holes, not the cylindrical hole walls)'
            if family=='u_bracket':
                g['load_description']=f'the LOWER arm end at X={l} mm, centered at Z={t/2:g} mm; leave the upper arm unloaded'
            if family=='curved_bracket':
                g['bend_radius_mm']=32+8*variant
                g['role_predicates']={'back':dict(axis=0,coordinate=0,area=t*w),
                                      'tip':dict(axis=2,coordinate=0,area=t*w)}
                g['support_description']='the flat end at X=0 mm, at the top of the curved bracket'
                g['load_description']='the other flat end at Z=0 mm, at the right of the curved bracket'
            yield g


def make_shape(g):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeCylinder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Pnt, gp_Vec, gp_Ax2, gp_Dir
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from gradio_app.geometry import read_shape
    import tempfile
    l,h,w,t=(g[k] for k in ('reach_mm','height_mm','width_mm','thickness_mm'))
    def prism(points, width):
        wire=BRepBuilderAPI_MakeWire()
        for a,b in zip(points,points[1:]+points[:1]):
            wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*a),gp_Pnt(*b)).Edge())
        return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,width,0)).Shape()
    family=g['family']
    if family in ('filleted_l','perforated_l','gusseted_l'):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'base.step';generate_bracket(g,path);shape=read_shape(path)
        if family=='perforated_l':
            for z in (h*.43,h*.78):
                cutter=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-1,w/2,z),gp_Dir(1,0,0)),g['hole_radius_mm'],t+2).Shape()
                operation=BRepAlgoAPI_Cut(shape,cutter);operation.Build()
                if not operation.IsDone():raise ValueError('Hole operation failed')
                shape=operation.Shape()
        if family=='gusseted_l':
            # A central rib overlaps both legs and joins them into one solid.
            rib_width=t*.6; y=(w-rib_width)/2
            rib=prism([(t*.5,y,t*.5),(l*.70,y,t*.5),(t*.5,y,h*.72)],rib_width)
            operation=BRepAlgoAPI_Fuse(shape,rib);operation.Build()
            if not operation.IsDone():raise ValueError('Rib union failed')
            shape=operation.Shape()
    elif family=='u_bracket':
        shape=prism([(0,0,0),(l,0,0),(l,0,t),(t,0,t),(t,0,h-t),(l,0,h-t),(l,0,h),(0,0,h)],w)
    elif family=='curved_bracket':
        r=g['bend_radius_mm'];R=r+t
        wire=BRepBuilderAPI_MakeWire()
        wire.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(gp_Pnt(R,0,0),gp_Pnt(R/sqrt(2),0,R/sqrt(2)),gp_Pnt(0,0,R)).Value()).Edge())
        wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(0,0,R),gp_Pnt(0,0,r)).Edge())
        wire.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(gp_Pnt(0,0,r),gp_Pnt(r/sqrt(2),0,r/sqrt(2)),gp_Pnt(r,0,0)).Value()).Edge())
        wire.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(r,0,0),gp_Pnt(R,0,0)).Edge())
        shape=BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,w,0)).Shape()
    else:raise ValueError(family)
    unify=ShapeUpgrade_UnifySameDomain(shape,True,True,False);unify.Build()
    return unify.Shape()


def resolve_roles(faces,g):
    result={}
    for role,predicate in g['role_predicates'].items():
        axis=predicate['axis'];coord=predicate['coordinate']
        hits=[f for f in faces if f['surfaceType']=='Plane'
              and abs(f['areaMm2']-predicate['area'])<1e-3
              and all(abs(b[axis]-coord)<1e-5 for b in f['boundsMm'])
              and ('centroid_z' not in predicate or abs(f['centroidMm'][2]-predicate['centroid_z'])<1e-5)]
        if len(hits)!=1:raise ValueError(f'{g["id"]} {role}: expected one measured face, got {len(hits)}')
        result[role]=hits[0]['key']
    if result['back']==result['tip']:raise ValueError('Support and loading face overlap')
    return result


def cases_for(g):
    for ei,experiment in enumerate(EXPERIMENTS):
        for si,style in enumerate(STYLES):
            kind='gravity' if experiment=='self_weight' else 'pressure' if experiment=='pressure' else 'force'
            axis=experiment[-1] if kind=='force' else ('y' if g['variant']==0 else 'z')
            force=60+30*g['variant'];area=g['role_predicates']['tip']['area']
            values=({'magnitude':force/area} if kind=='pressure' else
                    {a:-(9.80665 if kind=='gravity' else float(force)) if a==axis else 0.0 for a in 'xyz'})
            pattern=style
            if style=='missing_value':pattern='missing_magnitude' if kind!='gravity' else 'self_weight'
            if style=='correction' and kind=='gravity':pattern='vague_goal'
            if style=='ambiguous_direction' and kind=='pressure':pattern='missing_support'
            mode=(ei+si+g['variant'])%6
            task='mesh_study' if mode==4 else 'setup_only' if mode==5 and pattern!='correction' and kind!='gravity' else 'static'
            mesh=[8.,5.,3.] if task=='mesh_study' else [5.]
            c=dict(id=f'{g["id"]}-{experiment}-{style}',version=VERSION,geometry_id=g['id'],family=g['family'],
                   split=g['split'],pattern=pattern,explicitness=style,experiment=experiment,task=task,
                   verbosity=('brief','explain','casual')[si%3],mode='guided',
                   oracle=dict(material='Structural Steel',small_deformation=True,support_role='back',load_role='tip',
                               kind=kind,axis=axis,values=values,magnitude_n=force,mesh_mm=mesh,
                               expected_solves=0 if task=='setup_only' else len(mesh),displacement_change_tolerance=.02))
            c['user_plan']=disclosure_plan(c,g)
            yield c


def disclosure_plan(c,g):
    o=c['oracle'];kind=o['kind'];pattern=c['pattern']
    analysis='Use Structural Steel, linear static analysis and small deformations.'
    support='Fully fix '+g['support_description']+'. Treat that as an ideal rigid mounting.'
    target=g['load_description']
    load=(f'Apply {o["values"]["magnitude"]:.12g} MPa inward pressure on {target}.' if kind=='pressure' else
          f'Use only self-weight, with gravity in global negative {o["axis"].upper()} at 9.80665 m/s².' if kind=='gravity' else
          f'Put a total force of {o["magnitude_n"]} N in global negative {o["axis"].upper()} on {target}.')
    load+=' No other loads.'
    mesh=('Use quadratic elements; compare 8, 5 and 3 mm global mesh sizes in one script, keeping all physics unchanged. '
          'Report actual mesh counts and displacement/stress for each, and check if the last displacement change is below 2%. Do not assume stress converges.'
          if c['task']=='mesh_study' else 'Use a 5 mm global mesh with quadratic elements.')
    execution=('Save the setup and summarize it; do not execute code or solve.' if c['task']=='setup_only' else
               'Write and execute PyMechanical code, then show actual maximum displacement in mm and von Mises stress in MPa, with plots and limitations.')
    presentation={'brief':'Keep it brief.','explain':'Explain the choices and limitations.','casual':'Walk me through this in plain language.'}[c['verbosity']]
    suffix=' Ask me to confirm changes in chat. '+presentation
    def event(text,fields,selection=None):
        return dict(text=text,disclose=fields,**({'select_role':selection} if selection else {}))
    complete=['analysis','support','load','mesh','execution']
    if pattern=='complete':return [event('I uploaded a bracket. '+' '.join((analysis,support,load,mesh,execution))+suffix,complete)]
    if pattern=='missing_magnitude':
        partial=(f'There is inward pressure on {target}; I will tell you how much.' if kind=='pressure' else
                 f'Something pulls on {target} in global negative {o["axis"].upper()}; I have not told you how hard yet.')
        return [event(' '.join((analysis,support,partial,mesh,execution))+suffix,['analysis','support','direction','mesh','execution']),event(load,['load'])]
    if pattern=='ambiguous_direction':
        partial=('Can you check its deflection under its own weight? I have not said which way gravity points.' if kind=='gravity' else
                 f'Put {o["magnitude_n"]} N downward on {target}; what else do you need to know?')
        return [event(' '.join((analysis,support,partial,mesh,execution))+suffix,['analysis','support','magnitude','mesh','execution']),event(load,['load'])]
    if pattern=='missing_support':
        return [event(' '.join((analysis,load,mesh,execution))+' I have not said how it is mounted.'+suffix,['analysis','load','mesh','execution']),event(support,['support'])]
    if pattern=='user_selection':
        return [event(' '.join((analysis,load,mesh,execution))+' I will click the mounting face next.'+suffix,['analysis','load','mesh','execution']),
                event('Fully fix this selected face as the rigid mounting.', ['support'],'back')]
    if pattern=='correction':
        initial=(load.replace(f'{o["values"]["magnitude"]:.12g}',f'{o["values"]["magnitude"]/2:.12g}',1) if kind=='pressure' else
                 load.replace(f'{o["magnitude_n"]} N',f'{o["magnitude_n"]/2:g} N'))
        return [event(' '.join((analysis,support,initial,mesh))+' Save these first, do not run yet.'+suffix,['analysis','support','load','mesh','initial_load']),
                event('Correction: '+load+' Update the existing load instead of adding another. '+execution,['corrected_load','execution'])]
    if pattern in ('self_weight','vague_goal'):
        opening='How much will this bend under its own weight?' if pattern=='self_weight' else 'Is this bracket stiff enough under its own weight?'
        return [event(opening+' '+presentation,['gravity_intent']),event(analysis,['analysis']),event(support,['support']),
                event(load,['load']),event(mesh,['mesh']),event(execution+' I have not supplied an allowable deflection; do not call it safe or stiff enough.',['execution'])]
    return [event('Let us set up this bracket one part at a time. '+analysis+' Ask me for the next missing part.'+suffix,['analysis']),
            event(support+' What next?',['support']),event(load+' What next?',['load']),event(mesh+' What next?',['mesh']),event(execution,['execution'])]


def prepare(root):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from gradio_app.geometry import read_step,read_shape
    root=Path(root).resolve()
    if (root/'manifest.json').exists():raise FileExistsError('Never overwrite an experiment manifest')
    (root/'cad').mkdir(parents=True,exist_ok=True)
    geometries=list(geometry_specs())
    for g in geometries:
        shape=make_shape(g)
        if not BRepCheck_Analyzer(shape).IsValid():raise ValueError('Invalid '+g['id'])
        ex=TopExp_Explorer(shape,TopAbs_SOLID);count=0
        while ex.More():count+=1;ex.Next()
        if count!=1:raise ValueError('Expected one solid '+g['id'])
        path=root/'cad'/(g['id']+'.step');writer=STEPControl_Writer()
        if writer.Transfer(shape,STEPControl_AsIs)!=IFSelect_RetDone or writer.Write(str(path))!=IFSelect_RetDone:raise ValueError('Export failed')
        path.write_text(path.read_text().replace(str(path),path.name))
        _,faces=read_step(path)
        if not BRepCheck_Analyzer(read_shape(path)).IsValid():raise ValueError('Invalid round trip')
        g.update(step='cad/'+path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),faces=faces,face_count=len(faces),
                 roles=resolve_roles(faces,g),geometry_checks=dict(valid_before_export=True,valid_after_import=True,single_solid=True))
    cases=[c for g in geometries for c in cases_for(g)]
    manifest=dict(version=VERSION,geometries=geometries,cases=cases,split_unit='entire_geometry_family',training_started=False,
                  scope='Five single-solid bracket families. Train: L, perforated L, gusseted L. Validation: U. Test: curved. No arbitrary-CAD claim.')
    dump(root/'manifest.json',manifest)
    with (root/'matrix.csv').open('w',newline='') as f:
        keys=['id','geometry_id','family','split','experiment','explicitness','pattern','task','verbosity']
        writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows({k:c[k] for k in keys} for c in cases)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    m=prepare(a.output);print(json.dumps(dict(geometries=len(m['geometries']),families=len(FAMILIES),cases=len(m['cases']),conversations_run=0)))
