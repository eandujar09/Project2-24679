"""Check the reviewer gate without touching an account or sending a model request."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from gradio_app.reviewer import build_reviewer


def wait_for(read, matches):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        value = read()
        if matches(value):
            return value
        time.sleep(.03)
    raise AssertionError('Expected reviewer state did not arrive')


class ReviewerSignInTests(unittest.TestCase):
    def test_chat_requires_approval_for_its_own_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cli = root / 'codex'
            cli.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys, time
home = pathlib.Path(os.environ['CODEX_HOME'])
testdir = pathlib.Path(__file__).parent
assert home != testdir
assert 'OPENAI_API_KEY' not in os.environ
if '--device-auth' in sys.argv:
    with (testdir/'logins').open('a') as f: print(home, file=f)
    print('https://auth.openai.com/codex/device', flush=True)
    print('TEST-CODE', flush=True)
    while not (testdir/'approve').exists(): time.sleep(.02)
    (home/'approved').touch()
elif 'status' in sys.argv:
    sys.exit(0 if (home/'approved').exists() else 1)
else:
    assert 'exec' in sys.argv and (home/'approved').exists()
    pathlib.Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(json.dumps({'reply':'Signed in for this session.'}))
""")
            cli.chmod(0o700)
            with patch.dict(os.environ, {'PATH': str(root) + os.pathsep + os.environ['PATH'],
                                         'CODEX_HOME': str(root), 'OPENAI_API_KEY': 'unused-test-value'}), \
                    TestClient(build_reviewer(root / 'data'), base_url='http://localhost') as client:
                def session():
                    snap = client.post('/api/studio/sessions').json()
                    self.assertTrue(snap['codexSignInRequired'])
                    return '/api/studio/sessions/' + snap['context']['sessionId']
                first, other = session(), session()
                login = first + '/codex-login'
                msg = {'text': 'Hello', 'request_id': 'one'}
                self.assertEqual(client.post(first + '/messages', json=msg).status_code, 401)
                self.assertEqual(client.get(login).json(), {'state': 'signed_out'})
                self.assertEqual(client.post(login, headers={'Origin': 'https://other.example'}).status_code, 403)
                self.assertEqual(client.get('/api/studio/sessions/missing/codex-login').status_code, 404)
                client.post(login)
                pending = wait_for(lambda: client.get(login).json(), lambda r: r['state'] == 'waiting')
                self.assertEqual(pending['code'], 'TEST-CODE')
                self.assertEqual(client.get(login).headers['cache-control'], 'no-store')
                self.assertEqual(client.post(login).json(), pending)
                self.assertEqual(client.post(first + '/messages', json=msg).status_code, 401)
                self.assertEqual(client.get(other + '/codex-login').json(), {'state': 'signed_out'})
                (root / 'approve').touch()
                wait_for(lambda: client.get(login).json(), lambda r: r == {'state': 'connected'})
                self.assertFalse(client.get(first).json()['codexSignInRequired'])
                self.assertEqual(client.post(first + '/messages', json=msg).status_code, 202)
                snap = wait_for(lambda: client.get(first).json(), lambda s: not s['busy'])
                self.assertEqual(snap['messages'][-1]['content'], 'Signed in for this session.')
                self.assertEqual(client.post(other + '/messages', json=msg).status_code, 401)
                profile, = (root / 'logins').read_text().splitlines()
            self.assertFalse(Path(profile).exists())

    def test_failed_signin_can_request_a_new_code(self):
        with tempfile.TemporaryDirectory() as root, \
                TestClient(build_reviewer(root), base_url='http://localhost') as client:
            sid = client.post('/api/studio/sessions').json()['context']['sessionId']
            endpoint = f'/api/studio/sessions/{sid}/codex-login'
            with patch('gradio_app.reviewer_auth.shutil.which', return_value=None):
                self.assertIn('Install', client.post(endpoint).json()['message'])
            with patch('gradio_app.reviewer_auth.shutil.which', return_value='/missing/codex'):
                self.assertEqual(client.post(endpoint).json()['state'], 'starting')
                state = wait_for(lambda: client.get(endpoint).json(), lambda r: r['state'] == 'error')
                self.assertNotIn('code', state)
