"""Trusted pre-solve native readback, injected only by the collection runner.

The teacher's original source is retained separately. The observer never supplies
missing supports or loads. It blocks incorrect native setup before ctx.solve,
then extracts its own result objects. This is not a security sandbox.
"""
import ast
import json


def reject_known_shadow_assignments(code):
    """Reject API no-ops established by isolated Mechanical 261 probes.

    Native Children enumeration can return a different Python wrapper, hiding
    an attribute previously attached to the teacher's wrapper. Keep native
    readback as well, but do not rely on hasattr alone to catch these mistakes.
    This narrow check is not a general API validator or security boundary.
    """
    constructors = {
        'AddEarthGravity': ({'Magnitude'}, 'EarthGravity'),
        'AddTotalDeformation': ({'Unit', 'DisplayUnit'}, 'Result'),
        'AddEquivalentStress': ({'Unit', 'DisplayUnit'}, 'Result'),
    }

    class Check(ast.NodeVisitor):
        def __init__(self):
            self.bindings = {}

        def kind(self, node):
            if isinstance(node, ast.Name):
                return self.bindings.get(node.id)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                return constructors.get(node.func.attr)
            return None

        def check(self, value, attribute):
            known = self.kind(value)
            if known and attribute in known[0]:
                raise ValueError(known[1] + '.' + attribute + ' is not a native Mechanical 261 property. '
                                 'Do not create a Python shadow attribute. Inspect native '
                                 'properties and returned Quantity units instead.')

        def visit_Assign(self, node):
            self.visit(node.value)
            known = self.kind(node.value)
            for target in node.targets:
                if isinstance(target, ast.Attribute):
                    self.check(target.value, target.attr)
                elif isinstance(target, ast.Name):
                    self.bindings[target.id] = known

        def visit_AnnAssign(self, node):
            if node.value:
                self.visit_Assign(ast.Assign(targets=[node.target], value=node.value))

        def visit_AugAssign(self, node):
            if isinstance(node.target, ast.Attribute):
                self.check(node.target.value, node.target.attr)
            self.visit(node.value)

        def visit_Call(self, node):
            if (isinstance(node.func, ast.Name) and node.func.id == 'setattr'
                    and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)):
                self.check(node.args[0], node.args[1].value)
            self.generic_visit(node)

        def visit_FunctionDef(self, node):
            saved = self.bindings.copy()
            for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                self.bindings.pop(argument.arg, None)
            for statement in node.body:
                self.visit(statement)
            self.bindings = saved

    Check().visit(ast.parse(code))

PREFIX = '''
# Collection observer, not teacher-authored code.
import math
_pilot_expected = json.loads(EXPECTED_JSON_LITERAL)
_pilot_original_solve = ctx.solve
_pilot_audits = []
def _pilot_scalar(values, unit):
    if len(values) != 1 or str(values[0].Unit) != unit:
        raise ValueError('Pilot readback requires constant quantities in ' + unit)
    return float(values[0].Value)
def _pilot_close(a, b):
    return math.isfinite(a) and abs(a-b) <= max(1e-7*abs(b),1e-8)
def _pilot_acceleration(field):
    values=field.Output.DiscreteValues
    if len(values)!=1: raise ValueError('Expected constant gravity components')
    q=values[0]
    unit=str(q.Unit).replace(' ','').replace('*','').replace('^','').replace('²','2').replace('sec','s').replace('s-1s-1','s-2')
    factors={'ms-2':1.0,'m/s2':1.0,'mms-2':0.001,'mm/s2':0.001,'cms-2':0.01,'cm/s2':0.01}
    if unit not in factors: raise ValueError('Unsupported gravity readback unit: '+str(q.Unit))
    # Mechanical stores inertial acceleration, opposite to physical gravity.
    return -float(q.Value)*factors[unit]
def _pilot_checked_solve(analysis):
    if len(_pilot_audits) >= len(_pilot_expected['mesh_mm']):
        raise ValueError('Pilot solve budget reached')
    if len(list(Model.Analyses)) != 1:
        raise ValueError('Pilot requires one static analysis')
    settings = analysis.IAnalysisSettings
    if bool(settings.LargeDeflection) or str(settings.WeakSprings) != 'Off':
        raise ValueError('Native setup is not small deformation with weak springs off')
    if int(settings.NumberOfSteps) != 1:
        raise ValueError('Expected one static load step')
    if any(str(body.Material) != 'Structural Steel' for body in ctx.bodies):
        raise ValueError('Native material differs from the agreed material')
    if str(Model.Mesh.ElementOrder) != 'Quadratic':
        raise ValueError('Expected quadratic elements')
    size = Model.Mesh.ElementSize
    if str(size.Unit) != 'mm': raise ValueError('Unexpected native mesh unit')
    if not _pilot_close(float(size.Value), _pilot_expected['mesh_mm'][len(_pilot_audits)]):
        raise ValueError('Native mesh size differs from the requested sequence')
    global_id = Model.CoordinateSystems.Children[0].ObjectId
    rows = []
    gravity = []
    for obj in analysis.Children:
        kind = str(obj.DataModelObjectCategory)
        # 261 reports ANSYSAnalysisSettings; settings were checked above.
        if kind in ('ANSYSAnalysisSettings','AnalysisSettings','Solution','Comment','Figure','Image'): continue
        if getattr(obj,'Suppressed',False): continue
        if kind == 'FixedSupport':
            rows.append(dict(kind='fixed', ids=sorted(int(x) for x in obj.Location.Ids), values={}))
        elif kind == 'Force':
            if str(obj.DefineBy) != 'Components' or obj.CoordinateSystem.ObjectId != global_id:
                raise ValueError('Expected global component force')
            values = {axis.lower():_pilot_scalar(getattr(obj,axis+'Component').Output.DiscreteValues,'N') for axis in 'XYZ'}
            rows.append(dict(kind='force',ids=sorted(int(x) for x in obj.Location.Ids),values=values))
        elif kind == 'Pressure':
            rows.append(dict(kind='pressure',ids=sorted(int(x) for x in obj.Location.Ids),
                             values={'magnitude':_pilot_scalar(obj.Magnitude.Output.DiscreteValues,'MPa')}))
        elif kind == 'EarthGravity':
            # Live inspection of Mechanical 261 established that EarthGravity
            # has Direction/components but no native Magnitude property. Python
            # accepts a new attribute with that name without changing physics.
            if hasattr(obj,'Magnitude'):
                raise ValueError('EarthGravity.Magnitude is not a native Mechanical 261 property. A Python attribute does not set gravity. Inspect the native Direction and X/Y/ZComponent values.')
            if obj.CoordinateSystem.ObjectId != global_id: raise ValueError('Gravity is not global')
            if str(obj.Direction) != _pilot_expected['gravity_direction']:
                raise ValueError('Native physical gravity direction differs from user intent')
            vector=[_pilot_acceleration(getattr(obj,axis+'Component')) for axis in 'XYZ']
            if not all(_pilot_close(a,b) for a,b in zip(vector,_pilot_expected['gravity_vector'])):
                raise ValueError('Native gravity magnitude differs from user intent')
            gravity.append(dict(direction=str(obj.Direction),physical_vector_m_s2=vector))
        else:
            raise ValueError('Native analysis object needs pilot review: '+kind)
    expected_rows = [dict(kind=r['type'],ids=[int(ctx.face_ids[r['faceKey']])],values=r['values'])
                     for r in _pilot_expected['conditions']]
    if len(rows) != len(expected_rows): raise ValueError('Unexpected or missing native boundary condition')
    for expected in expected_rows:
        matches=[r for r in rows if r['kind']==expected['kind'] and r['ids']==expected['ids']]
        if len(matches)!=1 or set(matches[0]['values'])!=set(expected['values']):
            raise ValueError('Native boundary face/type does not match user intent')
        if not all(_pilot_close(matches[0]['values'][k],v) for k,v in expected['values'].items()):
            raise ValueError('Native load values differ from the requested values')
    if len(gravity) != (1 if _pilot_expected['gravity_direction'] else 0):
        raise ValueError('Unexpected or missing gravity')
    # Separate Mechanical261 probes found no native Unit/DisplayUnit properties on these
    # result types. An arbitrary Python attribute is accepted but leaves the
    # Maximum Quantity unit unchanged. Do not train that silent no-op as API use.
    for obj in analysis.Solution.Children:
        native_type = str(obj.GetType().FullName)
        if native_type in ('Ansys.ACT.Automation.Mechanical.Results.DeformationResults.TotalDeformation',
                           'Ansys.ACT.Automation.Mechanical.Results.StressResults.EquivalentStress'):
            for attribute in ('Unit','DisplayUnit'):
                if hasattr(obj,attribute):
                    raise ValueError('Result.'+attribute+' is not a native Mechanical261 property on '+native_type+'. Read the actual Maximum Quantity unit and use supported quantity conversion or the application unit system; inspect APIs rather than adding Python attributes.')
    deformation = analysis.Solution.AddTotalDeformation()
    stress = analysis.Solution.AddEquivalentStress()
    result = _pilot_original_solve(analysis)
    deformation.EvaluateAllResults()
    stress.EvaluateAllResults()
    if str(deformation.Maximum.Unit) != 'mm' or str(stress.Maximum.Unit) != 'MPa':
        raise ValueError('Unexpected native result units')
    row = dict(setup_verified=True, conditions=rows,gravity=gravity,mesh_mm=float(size.Value),
               mesh=ctx.mesh_counts(),displacement_mm=float(deformation.Maximum.Value),
               stress_mpa=float(stress.Maximum.Value),solution_status=str(analysis.Solution.Status))
    _pilot_audits.append(row)
    ctx.record('pilot_native_audit',list(_pilot_audits))
    ctx.capture(deformation,'pilot_displacement_'+str(len(_pilot_audits)))
    ctx.capture(stress,'pilot_stress_'+str(len(_pilot_audits)))
    return result
ctx.solve = _pilot_checked_solve
'''


def instrument(code, case, geometry):
    from .checks import expected_conditions
    from mechanical.program import validate_program
    reject_known_shadow_assignments(code)
    expected = dict(conditions=expected_conditions(case,geometry,{'support','load','corrected_load'}),
                    mesh_mm=case['oracle']['mesh_mm'],
                    gravity_direction=('Negative'+case['oracle']['axis'].upper()+'Axis'
                                       if case['oracle']['kind']=='gravity' else None),
                    gravity_vector=([case['oracle']['values'][axis] for axis in 'xyz']
                                    if case['oracle']['kind']=='gravity' else None))
    prefix='import json\n'+PREFIX.replace('EXPECTED_JSON_LITERAL',repr(json.dumps(expected)))
    combined=prefix+'\n# Begin unmodified teacher source.\n'+code
    validate_program({'code':combined,'title':'Instrumented pilot','objective':'Native setup and measured result checks'})
    return combined
