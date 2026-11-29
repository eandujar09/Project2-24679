"""Bind model decisions to the exact workspace snapshot they were generated from.

The public MCP/action API still requires full identity and revision arguments.
Only the built-in chat adapter supplies those fields on the model's behalf.
It never fetches a newer revision to make a stale decision succeed.
"""
from copy import deepcopy

VERSION = 'snapshot-scoped-tools-v1'
INSTRUCTIONS = '''
TOOL SCOPE: The host binds every action to the exact model and revision shown in
this request. Omit model_id and revision from action arguments. Do not guess or
copy them. A state change while you respond still rejects the action.
For an existing condition, use its short handle (for example condition_1) as
record_id. Omit record_id only when adding a new condition. Handles are stable
within this chat and never reused for a different condition. Faces still use
their exact supplied face keys. A selection is not an approval.
Use actual current state and successful tool observations, not earlier prose,
to decide what is saved. After a correction, change the requested property and
preserve the others. After a failed action, address its error before retrying.
For a question seeking missing information, return action=null so it reaches the user.
For an agreed change, emit its action with a declarative proposal. The host then
shows the preview and asks for confirmation. Do not ask the user to confirm a
plain-text description without creating the proposed action. A proposal does not
exist until that action is emitted. Do not claim a plain-text proposal is pending.
set_analysis requires an agreed mesh size as well as material and small deformation;
ask for the missing mesh size rather than adopting its schema default silently.
An existing condition cannot move to a different face through record_id. To move
it, propose removal of the old condition and addition on the new face, each with
its own confirmation. On the same face, record_id can update values or replace
the condition type, such as replacing a force with pressure without adding a load.
Only say a change is saved after it appears in current state. A proposal is pending.
'''


class ToolScope:
    def __init__(self, context, registry):
        self.model_id = context['modelId']
        self.revision = context['revision']
        self.face_keys = (None if context.get('facesTruncated') else
                          frozenset(f['key'] for f in context.get('faces', [])))
        for condition in context.get('boundaryConditions', []):
            identifier = condition['id']
            if identifier not in registry:
                registry[identifier] = 'condition_' + str(len(registry) + 1)
        self.records = {registry[c['id']]: c['id']
                        for c in context.get('boundaryConditions', [])}
        self.by_id = {value: key for key, value in self.records.items()}

    def context(self, context):
        visible = deepcopy(context)
        for condition in visible.get('boundaryConditions', []):
            condition['handle'] = self.by_id[condition['id']]
        visible['toolInterface'] = VERSION
        return visible

    def schemas(self, tools):
        result = deepcopy(tools)
        for tool in result:
            schema = tool['arguments']
            for name in ('model_id', 'revision'):
                schema['properties'].pop(name, None)
            schema['required'] = [n for n in schema.get('required', [])
                                  if n not in ('model_id', 'revision')]
            if 'record_id' in schema['properties']:
                handles = {'type': 'string', 'enum': list(self.records)}
                schema['properties']['record_id'] = (
                    handles if tool['name'] == 'remove_condition' else
                    {'anyOf': [handles, {'type': 'null'}], 'default': None})
                tool['description'] += ' record_id is the existing condition handle from current context.'
        return result

    def bind(self, name, arguments):
        args = deepcopy(arguments)
        # Compatibility with older chat clients is exact-match only. Never
        # overwrite a conflicting model identity or stale revision.
        for key, expected in (('model_id', self.model_id), ('revision', self.revision)):
            if key in args and args[key] != expected:
                raise ValueError('The action conflicts with its workspace snapshot. Read the current state again.')
            args[key] = expected
        record = args.get('record_id')
        if record is not None:
            if record in self.records:
                args['record_id'] = self.records[record]
            elif record not in self.by_id:
                raise ValueError('Unknown condition handle. Choose an existing condition from current state.')
        keys = args.get('face_keys', [])
        if args.get('face_key') is not None:
            keys = [*keys, args['face_key']]
        if self.face_keys is not None and any(key not in self.face_keys for key in keys):
            raise ValueError('That face is not in the request snapshot. Use a current supplied face key.')
        return args
