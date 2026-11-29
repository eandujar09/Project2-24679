"""Explicit per-window provider selection; no fallback between models."""
import os

OPENCODE = 'opencode'
QWEN = 'qwen-mechanical'


def choices():
    from .qwen_model import configuration
    try:
        config = configuration()
        ready, reason = True, 'Our trained Qwen3 4B · Mechanical · Guided · geometry input'
    except ValueError:
        config = None
        ready, reason = False, 'The trained Qwen model has not been configured on this computer.'
    return [
        {'id': OPENCODE, 'label': 'Sol', 'available': True,
         'description': 'OpenCode assistant · Mechanical and Fluent · optional vision',
         'model': os.environ.get('CAD_CHAT_MODEL', 'gpt-6.1-sol')},
        {'id': QWEN, 'label': 'Qwen — trained for Mechanical', 'available': ready,
         'description': reason, 'experimental': True,
         'model': config['model'] if config else None},
    ]


def validate_selection(identifier, context, mode, visual):
    if identifier not in (OPENCODE, QWEN):
        raise ValueError('Choose Sol or the trained Qwen model.')
    if identifier == QWEN:
        from .qwen_model import configuration
        from .qwen_prompt import context_projection
        configuration()
        context_projection(context)  # Never hide an existing fluid or thermal setup.
        if mode != 'guided' or visual:
            raise ValueError('This trained Qwen uses Guided mode and CAD geometry data. Turn visual assistance off.')


def model_for(session):
    if session.chat_model == QWEN:
        from .qwen_model import QwenChatModel
        return QwenChatModel()
    if session.chat_model == OPENCODE:
        from .chat_agent import OpenCodeChatModel
        return OpenCodeChatModel()
    raise ValueError('Unknown assistant model. Select a model in the chat toolbar.')


def validate_action(session, name, arguments):
    if session.chat_model != QWEN:
        return
    from .qwen_prompt import ALLOWED
    if name not in ALLOWED:
        raise ValueError('The trained Qwen only supports Mechanical tools. Select Sol for this task.')
    if name == 'set_simulation_intent' and (
            arguments.get('simulation_type') != 'mechanical' or arguments.get('domain_status') is not None):
        raise ValueError('Select Sol for Fluent or heat-transfer work.')
    if name == 'apply_condition' and arguments.get('kind') not in ('fixed', 'force', 'pressure', 'displacement'):
        raise ValueError('The trained Qwen supports structural conditions only. Select Sol for this condition.')
