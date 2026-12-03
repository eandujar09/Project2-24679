"""Versioned schema repair; preserve argument names while removing annotations.

V2 removed every dictionary key named ``title``, including the required code
action argument. This projection reads the original visible request and fixes
that loss without changing the tool implementation or any physical inputs.
"""
from copy import deepcopy
import json

from . import student_data
from .student_prompt_v3 import from_v2_messages

VERSION = 'mechanical-student-v4-preserve-schema-properties'
_MAPS = {'properties', 'patternProperties', '$defs', 'definitions', 'dependentSchemas'}
_SINGLE = {'additionalProperties', 'unevaluatedProperties', 'propertyNames',
           'contains', 'additionalItems', 'unevaluatedItems', 'not', 'if', 'then',
           'else', 'contentSchema'}
_ARRAYS = {'allOf', 'anyOf', 'oneOf', 'prefixItems'}


def compact_schema(schema):
    """Remove only JSON Schema title annotations, never property/data keys."""
    if not isinstance(schema, dict):
        return deepcopy(schema)
    result = {}
    for key, value in schema.items():
        if key == 'title':
            continue
        if key in _MAPS:
            result[key] = {name: compact_schema(child) for name, child in value.items()}
        elif key in _SINGLE:
            result[key] = compact_schema(value)
        elif key in _ARRAYS or (key == 'items' and isinstance(value, list)):
            result[key] = [compact_schema(child) for child in value]
        elif key == 'items':
            result[key] = compact_schema(value)
        else:
            # const/default/enum/examples are instance data, not schemas.
            result[key] = deepcopy(value)
    return result


def project(prompt):
    request = json.loads(prompt.split('CAD_REQUEST_JSON\n', 1)[1])
    messages = student_data.project(prompt)
    data = json.loads(messages[1]['content'].split('CAD_REQUEST_JSON\n', 1)[1])
    data['tools'] = [dict(name=t['name'], description=t['description'],
                          arguments=compact_schema(t['arguments']))
                     for t in request['tools'] if t['name'] in student_data.ALLOWED]
    messages[1]['content'] = 'CAD_REQUEST_JSON\n' + json.dumps(
        data, separators=(',', ':'), ensure_ascii=False)
    return from_v2_messages(messages)
