"""Hold out face enumeration as well as dimensions, without relabelling host IDs.

Rebuild the real single shell with reordered faces, export actual STEP, and read
it back through the normal importer. Geometry, orientation and volume are checked;
the application's face mapping remains authoritative.
"""
from copy import deepcopy
import argparse
import hashlib
import json
from pathlib import Path
import random
from .diversity import resolve_roles
from .matrix import dump


def prepare(source,output):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Shell,TopoDS_Solid
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE,TopAbs_SHELL,TopAbs_SOLID
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from gradio_app.geometry import read_shape,read_step
    manifest=json.loads((source/'manifest.json').read_text());result=deepcopy(manifest)
    if any(g['split']!='evaluation' for g in result['geometries']):raise ValueError('Evaluation only')
    output.mkdir(parents=True,exist_ok=False);(output/'cad').mkdir()
    def volume(shape):
        props=GProp_GProps();BRepGProp.VolumeProperties_s(shape,props);return props.Mass()
    def count(shape,kind):
        ex=TopExp_Explorer(shape,kind);n=0
        while ex.More():n+=1;ex.Next()
        return n
    def signature(face):
        return (face['surfaceType'],round(face['areaMm2'],5),
                tuple(round(x,5) for x in face['centroidMm']),
                tuple(round(x,5) for b in face['boundsMm'] for x in b))
    for g in result['geometries']:
        original=read_shape(source/g['step']);before=g['roles'].copy()
        if count(original,TopAbs_SHELL)!=1 or count(original,TopAbs_SOLID)!=1:raise ValueError('Expected one shell and solid')
        faces=[];ex=TopExp_Explorer(original,TopAbs_FACE)
        while ex.More():faces.append(ex.Current());ex.Next()
        found=False
        for attempt in range(20):
            order=list(range(len(faces)));random.Random(24679+100*g['serial']+attempt).shuffle(order)
            builder=BRep_Builder();shell=TopoDS_Shell();builder.MakeShell(shell)
            for index in order:builder.Add(shell,faces[index])
            solid=TopoDS_Solid();builder.MakeSolid(solid);builder.Add(solid,shell)
            if not BRepCheck_Analyzer(solid).IsValid():raise ValueError('Invalid reordered solid')
            if abs(volume(original)-volume(solid))>1e-7*volume(original):raise ValueError('Reordering changed volume/orientation')
            path=output/g['step'];writer=STEPControl_Writer()
            if writer.Transfer(solid,STEPControl_AsIs)!=IFSelect_RetDone or writer.Write(str(path))!=IFSelect_RetDone:raise ValueError('Export failed')
            actual=read_shape(path);_,metadata=read_step(path)
            if not BRepCheck_Analyzer(actual).IsValid() or count(actual,TopAbs_SOLID)!=1:raise ValueError('Invalid roundtrip')
            if abs(volume(original)-volume(actual))>1e-7*volume(original):raise ValueError('Roundtrip volume changed')
            if sorted(map(signature,metadata))!=sorted(map(signature,g['faces'])):raise ValueError('Face geometry changed')
            roles=resolve_roles(metadata,g)
            sides=[f for f in metadata if f['surfaceType']=='Plane' and all(abs(b[1])<1e-5 for b in f['boundsMm'])]
            if len(sides)!=1:raise ValueError('Side role not unique')
            roles['side']=sides[0]['key']
            if all(roles[k]!=before[k] for k in before):found=True;break
        if not found:raise ValueError('Could not change all physical-role face numbers')
        g.update(original_step_sha256=g['sha256'],original_roles=before,roles=roles,faces=metadata,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            face_order_check=dict(permutation=order,attempt=attempt,volume_mm3=volume(actual),geometry_unchanged=True,
                                  valid_roundtrip=True,all_role_face_numbers_changed=True,host_face_mapping_unchanged=True))
        mapping={old:roles[k] for k,old in before.items()}
        for case in result['cases']:
            if case['geometry_id']!=g['id']:continue
            if case.get('fixture'):
                for c in case['fixture']['conditions']:c['faceKey']=mapping[c['faceKey']]
            for phase in case['phases']:
                for c in phase['conditions']:c['faceKey']=mapping[c['faceKey']]
    result['version']='correction-evaluation-032-fresh-phrasing-face-order-v1'
    result['face_order_changed_before_candidate_outputs']=True
    result['parent_manifest_sha256']=hashlib.sha256((source/'manifest.json').read_bytes()).hexdigest()
    dump(output/'manifest.json',result)
    return [dict(id=g['id'],old=g['original_roles'],new=g['roles'],verified=g['face_order_check']) for g in result['geometries']]


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(prepare(a.source,a.output)))
