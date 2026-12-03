"""The review package must never submit work or manufacture solver results."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from gradio_app.backend import Workspace
from gradio_app.chat_state import ChatWorkspace
from gradio_app.review_mode import SETUP_TOOLS, SOLVER_NOTICE
from gradio_app.reviewer import build_reviewer
from gradio_app.chat_tools import tool_schemas


class ReviewerTests(unittest.TestCase):
    def test_solver_boundary_even_with_host_configuration(self):
        with tempfile.TemporaryDirectory() as root:
            service = ChatWorkspace(Workspace(root), reviewer_mode=True)
            for tool in tool_schemas(True):
                if tool['name'] not in SETUP_TOOLS:
                    with self.subTest(tool=tool['name']), self.assertRaisesRegex(ValueError, 'Ansys is not connected'):
                        service.apply('x' * 32, tool['name'], {})
            with TestClient(build_reviewer(root), base_url='http://localhost') as client:
                api = '/api/studio'
                with patch('gradio_app.remote.check_connection', side_effect=AssertionError('unexpected dispatch')):
                    r = client.post(api + '/connection')
                    self.assertEqual((r.status_code, r.json()['detail']), (503, SOLVER_NOTICE))
                initial = client.post(api + '/sessions').json()
                session = api + '/sessions/' + initial['context']['sessionId']
                cad = Path(__file__).resolve().parents[2] / 'grader/walkthrough/sharp-asymmetric-corner-bracket.step'
                sample = client.get('/review/examples/bracket')
                self.assertEqual(sample.content, cad.read_bytes())
                self.assertIn(cad.name, sample.headers['content-disposition'])
                snap = client.post(session + '/upload', files={'file': (cad.name, sample.content)}).json()
                self.assertEqual(snap['context']['faceCount'], 8)
                self.assertEqual(snap['context']['boundaryConditions'], [])
                self.assertEqual(snap['chatModel'], 'codex')
                self.assertEqual(snap['context']['availableSolvers'], [])
                self.assertFalse(snap['context']['programAttempts'])
                for kind in ('setup', 'solved'):
                    self.assertFalse(snap['exportOptions'][kind]['enabled'])
                    payload = {'model_id': snap['context']['modelId'], 'revision': snap['context']['revision'], 'kind': kind}
                    self.assertEqual(client.post(session + '/export-mechanical', json=payload).json()['detail'], SOLVER_NOTICE)
                for name in ('mechanical', 'fluent', 'pressure', 'bracket'):
                    self.assertEqual(client.get('/review/examples/' + name).status_code, 200)
                self.assertEqual(client.get('/review/examples/unknown').status_code, 404)
                self.assertEqual(client.get('/', headers={'host': 'outside.example'}).status_code, 400)
