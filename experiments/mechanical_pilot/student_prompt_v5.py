"""Same snapshot-scoped Mechanical interface for teacher, student and replay.

Only visible state is projected. The host retains model/revision identity and
approvals; the model names faces and stable condition handles. No answer keys
or scenario goals enter this function.
"""
from copy import deepcopy
import json
from gradio_app.chat_scope import ToolScope
INSTRUCTIONS = '\nTOOL SCOPE: The host binds every action to the exact model and revision shown in\nthis request. Omit model_id and revision from action arguments. Do not guess or\ncopy them. A state change while you respond still rejects the action.\nFor an existing condition, use its short handle (for example condition_1) as\nrecord_id. Omit record_id only when adding a new condition. Handles are stable\nwithin this chat and never reused for a different condition. Faces still use\ntheir exact supplied face keys. A selection is not an approval.\nUse actual current state and successful tool observations, not earlier prose,\nto decide what is saved. After a correction, change the requested property and\npreserve the others. After a failed action, address its error before retrying.\nIf you ask the user a question, return action=null so the question reaches them.\nOnly say a change is saved after it appears in current state. A proposal is pending.\n'
from .student_prompt_v4 import project as previous_project
from .student_prompt_v3 import SYSTEM as PREVIOUS_SYSTEM

VERSION = 'mechanical-student-v5-snapshot-scoped'
SYSTEM = PREVIOUS_SYSTEM.replace(
    'Use current modelId and revision in every action. Copy exact CAD face keys; never invent them.',
    'Copy exact CAD face keys; never invent them.') + '\n' + INSTRUCTIONS


def project(prompt, registry=None):
    request = json.loads(prompt.split('CAD_REQUEST_JSON\n', 1)[1])
    context = request['context']
    registry = {} if registry is None else registry
    # Live requests already carry the session's stable handles. Historical
    # replay builds the same monotonic mapping chronologically per case.
    for c in context.get('boundaryConditions', []):
        if 'handle' in c:
            registry[c['id']] = c['handle']
    scope = ToolScope(context, registry)
    messages = previous_project(prompt)
    packet = json.loads(messages[1]['content'].split('CAD_REQUEST_JSON\n', 1)[1])
    packet['tools'] = scope.schemas(packet['tools'])
    packet['context'] = scope.context(packet['context'])

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()
                    if k not in ('modelId', 'model_id', 'revision', 'sessionId')}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str) and value in registry:
            return registry[value]
        return value

    packet = clean(packet)
    for c in packet['context'].get('boundaryConditions', []):
        c.pop('id', None)
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user',
        'content': 'CAD_REQUEST_JSON\n'+json.dumps(packet, separators=(',', ':'), ensure_ascii=False)}]


def scoped_target(text, registry):
    """Deterministically translate a recorded target, without repairing behavior."""
    raw = text.strip()
    if raw.startswith('```json') and raw.endswith('```'):
        raw = raw[7:-3].strip()
    decision = json.loads(raw)
    action = decision.get('action')
    if action:
        args = action['arguments']
        args.pop('model_id', None)
        args.pop('revision', None)
        if args.get('record_id'):
            record = args['record_id']
            if record in registry:
                args['record_id'] = registry[record]
            elif record not in registry.values():
                raise ValueError('Target refers to a condition absent from visible history')
    return json.dumps(decision, separators=(',', ':'), ensure_ascii=False)
