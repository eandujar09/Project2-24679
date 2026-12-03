"""Prospective scripted-user language amendment, separate from frozen runs.

A human can answer 'Please specify the material' without a question mark. The
existing scenario facts, proposal checks, approvals and disclosure routing stay
unchanged. This remains a scripted participant, not a human usability study.
"""
from copy import copy, deepcopy
import re

from .runner import UserScript

VERSION = 'scripted-user-v2-imperative-requests'
_REQUEST = re.compile(
    r'(?:^|\n)\s*(?:please\s+)?(?:specify|provide|tell me|choose|select|let me know)\b',
    re.IGNORECASE,
)


class UserScriptV2(UserScript):
    def reply(self, session, context, geometry):
        if session.pending_confirmation:
            return super().reply(session, context, geometry)
        indexed = [(i, m) for i, m in enumerate(session.messages)
                   if m['role'] == 'assistant' and isinstance(m['content'], str)]
        if not indexed:
            return super().reply(session, context, geometry)
        index, last = indexed[-1]
        if last.get('question') or '?' in last['content'] or not _REQUEST.search(last['content']):
            return super().reply(session, context, geometry)
        # Only the evaluator's request interpretation is changed. Never mutate
        # the assistant's message, the workspace, or the next model prompt.
        interpreted = copy(session)
        interpreted.messages = deepcopy(session.messages)
        interpreted.messages[index]['question'] = True
        result = super().reply(interpreted, context, geometry)
        if result:
            result['request_recognition'] = VERSION
        return result
