"""Run the selected, merged training checkpoint through local Ollama.

The deployment manifest pins the Ollama digest, adapter and tokenizer. There is
no model download or provider fallback in the request path. Qwen never directly
executes tools: its JSON decision passes through ChatAgent's existing gates.
"""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock
from urllib import request, error
from urllib.parse import urlsplit

from .qwen_prompt import project

ADAPTER_SHA = 'fc8b47529ad5c81f3b95cf2cfd42e8862413d37e82af61bb6cdd2d4d18079945'
BASE_REVISION = 'cdbee75f17c01a7cc42f958dc650907174af0554'
MAX_INPUT_TOKENS = 12288
MAX_OUTPUT_TOKENS = 3072
INFERENCE_LOCK = Lock()


@lru_cache(maxsize=4)
def _configuration(path, modified_ns):
    try:
        config = json.loads(Path(path).read_text(encoding='utf-8'))
        assert config['adapter_sha256'] == ADAPTER_SHA
        assert config['base_revision'] == BASE_REVISION
        assert config['projection'] == 'mechanical-student-v6-explicit-proposals'
        assert re.fullmatch(r'(sha256:)?[a-f0-9]{64}', config['digest'])
        assert isinstance(config['model'], str) and config['model'].startswith('studio-qwen-mechanical:')
        endpoint = config.get('url', 'http://127.0.0.1:11434').rstrip('/')
        url = urlsplit(endpoint)
        assert url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost', '::1')
        assert not (url.username or url.password or url.path or url.query or url.fragment)
        tokenizer_path = Path(path).parent / config['tokenizer']
        assert hashlib.sha256(tokenizer_path.read_bytes()).hexdigest() == config['tokenizer_sha256']
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(tokenizer_path))
        # No saved padding/truncation settings may change the context silently.
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return dict(config, url=endpoint, tokenizer_object=tokenizer)
    except (OSError, ValueError, KeyError, AssertionError, ImportError) as exc:
        raise ValueError('The trained Qwen configuration is missing or does not match our checkpoint.') from exc


def configuration():
    path = os.environ.get('CAD_QWEN_CONFIG')
    try:
        if not path:
            raise OSError('not configured')
        return _configuration(path, Path(path).stat().st_mtime_ns)
    except OSError as exc:
        raise ValueError('The trained Qwen model is not configured on this computer.') from exc


def chatml(messages):
    # Exact template for the two-message, text-only Qwen Instruct training input.
    if [m['role'] for m in messages] != ['system', 'user']:
        raise ValueError('Expected the frozen Qwen system and CAD request.')
    return ''.join('<|im_start|>' + m['role'] + '\n' + m['content'] + '<|im_end|>\n'
                   for m in messages) + '<|im_start|>assistant\n'


class QwenChatModel:
    def __init__(self):
        self.config = configuration()
        self.opener = request.build_opener(request.ProxyHandler({}))

    def api(self, path, payload=None, timeout=10):
        data = json.dumps(payload).encode() if payload is not None else None
        try:
            req = request.Request(self.config['url'] + path, data=data,
                                  headers={'Content-Type': 'application/json'})
            with self.opener.open(req, timeout=timeout) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError('Qwen returned an oversized response.')
            result = json.loads(raw)
            if not isinstance(result, dict) or result.get('error'):
                raise ValueError('The local Qwen runtime could not complete the request.')
            return result
        except (error.URLError, TimeoutError, OSError) as exc:
            raise ValueError('Cannot reach the trained Qwen runtime on this computer. Start Ollama or select Sol.') from exc

    def complete(self, session, prompt):
        if session.interaction_mode != 'guided' or session.visual_enabled:
            raise ValueError('The trained Qwen requires Guided mode with visual assistance off.')
        messages = project(prompt, dict(session.tool_condition_handles))
        formatted = chatml(messages)
        tokens = len(self.config['tokenizer_object'].encode(formatted, add_special_tokens=False).ids)
        if tokens > MAX_INPUT_TOKENS:
            raise ValueError('This conversation exceeds Qwen’s context limit. Select Sol or start a new conversation; the saved setup remains available.')
        if not INFERENCE_LOCK.acquire(blocking=False):
            raise ValueError('Qwen is responding in another window. Wait for that response, then try again.')
        try:
            models = self.api('/api/tags').get('models', [])
            match = next((m for m in models if m.get('name') == self.config['model']), None)
            if not match or match.get('digest', '').removeprefix('sha256:') != self.config['digest'].removeprefix('sha256:'):
                raise ValueError('The installed Qwen does not match the trained checkpoint. No fallback model was used.')
            result = self.api('/api/generate', {
                'model': self.config['model'], 'prompt': formatted, 'raw': True,
                'stream': False, 'format': 'json', 'keep_alive': '5m',
                'options': {'temperature': 0, 'seed': 24679, 'num_ctx': 16384,
                            'num_predict': MAX_OUTPUT_TOKENS, 'repeat_penalty': 1.0,
                            'stop': ['<|im_end|>', '<|endoftext|>']}}, timeout=600)
            if result.get('done') is not True or result.get('done_reason') != 'stop':
                raise ValueError('Qwen stopped before completing its response. No action from that response was applied.')
            if not isinstance(result.get('response'), str) or not result['response'].strip():
                raise ValueError('Qwen returned an empty response.')
            return result['response']
        finally:
            INFERENCE_LOCK.release()
