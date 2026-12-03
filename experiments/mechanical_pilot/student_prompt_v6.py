"""Scoped interface with an explicit proposal-versus-question contract."""
from gradio_app.chat_scope import INSTRUCTIONS
from .student_prompt_v5 import project as project_v5, scoped_target
from .student_prompt_v3 import SYSTEM as PREVIOUS_SYSTEM

VERSION='mechanical-student-v6-explicit-proposals'
SYSTEM=PREVIOUS_SYSTEM.replace(
    'Use current modelId and revision in every action. Copy exact CAD face keys; never invent them.',
    'Copy exact CAD face keys; never invent them.')+'\n'+INSTRUCTIONS


def project(prompt,registry=None):
    messages=project_v5(prompt,registry)
    messages[0]['content']=SYSTEM
    return messages
