"""Mechanical-only schema and current-state ordering experiment.

No geometry, history, tool observation, or current state is removed. This is a
new projection, not a change to the frozen v2 training/evaluation interfaces.
"""
from copy import deepcopy
import json
from . import student_data

VERSION = 'mechanical-student-v3-current-state-last'
SYSTEM = student_data.SYSTEM + '''
The context object at the end of the request is the current saved workspace state.
Conversation entries may describe earlier proposals or revisions. They are history,
not evidence that those proposals are saved. Use current context and actual tool
observations to decide what is still missing and which action or question comes next.
'''


def from_v2_messages(messages):
    """Transform only visible v2 input messages; never access scenario metadata."""
    if len(messages) != 2 or messages[0] != {'role': 'system', 'content': student_data.SYSTEM}:
        raise ValueError('Expected exactly the frozen v2 visible input messages')
    if messages[1]['role'] != 'user' or not messages[1]['content'].startswith('CAD_REQUEST_JSON\n'):
        raise ValueError('Expected a projected CAD request')
    data = json.loads(messages[1]['content'].split('CAD_REQUEST_JSON\n', 1)[1])
    expected = {'tools', 'context', 'conversation', 'latestProgram', 'toolObservationsThisTurn'}
    if set(data) != expected:
        raise ValueError('Unexpected request fields; do not silently discard them')
    tools = deepcopy(data['tools'])
    for tool in tools:
        if tool['name'] == 'set_simulation_intent':
            tool['description'] = (
                "Record the user's stated Mechanical simulation choice. Ask if the user "
                "has not chosen; do not infer the choice from CAD shape or a face click. "
                "This Mechanical-only interface does not set a fluid domain, generate "
                "geometry, or run a solver."
            )
            properties = tool['arguments']['properties']
            properties['simulation_type'] = {'enum': ['mechanical'], 'type': 'string'}
            properties['domain_status'] = {'type': 'null', 'default': None}
    reordered = dict(tools=tools, conversation=data['conversation'],
        latestProgram=data['latestProgram'], toolObservationsThisTurn=data['toolObservationsThisTurn'],
        context=data['context'])
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user',
        'content': 'CAD_REQUEST_JSON\n' + json.dumps(reordered, separators=(',', ':'), ensure_ascii=False)}]


def project(prompt):
    return from_v2_messages(student_data.project(prompt))
