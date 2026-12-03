"""Run Simulation Studio on loopback with the reviewer's Codex login."""
import argparse
import base64
from contextlib import asynccontextmanager
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from .backend import Workspace
from .chat_state import ChatWorkspace
from .reviewer_auth import FILE_STORE, ReviewerSignIn
from .studio import STATIC, install_studio


def reviewer_ui():
    bundled = Path(__file__).resolve().parents[1] / 'grader' / 'ui'
    return bundled if (bundled / 'index.html').is_file() else STATIC


class CodexCLIModel:
    def __init__(self, sign_in):
        self.sign_in = sign_in

    def complete(self, session, prompt):
        return self._reply(session, prompt)

    def complete_visual(self, session, prompt, frame):
        return self._reply(session, prompt, frame['image'])

    def _reply(self, session, prompt, image=None):
        env = self.sign_in.chat_environment(session.id)
        codex = shutil.which('codex')
        if not codex:
            raise ValueError('Install the OpenAI Codex CLI, then try again.')
        with TemporaryDirectory(prefix='studio-codex-') as directory:
            output = Path(directory) / 'reply.txt'
            command = [codex, '-c', FILE_STORE, 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
                       '--sandbox', 'read-only', '--disable', 'shell_tool', '--disable', 'unified_exec',
                       '--disable', 'hooks', '--disable', 'plugins', '-c', 'web_search="disabled"',
                       '-c', 'model_reasoning_effort="low"', '--output-last-message', str(output)]
            if image:
                screenshot = Path(directory) / 'viewport.png'
                screenshot.write_bytes(base64.b64decode(image.split(',', 1)[1], validate=True))
                command.extend(['--image', str(screenshot)])
            try:
                proc = subprocess.run([*command, '-'], input=prompt, env=env, cwd=directory, capture_output=True,
                                      text=True, encoding='utf-8', errors='replace', timeout=150)
            except subprocess.TimeoutExpired as exc:
                raise ValueError('Codex timed out. Your confirmed CAD setup is saved. Try your message again.') from exc
            if proc.returncode or not output.is_file():
                diagnostics = proc.stderr.lower()
                if 'unexpected argument' in diagnostics or 'unknown feature' in diagnostics:
                    raise ValueError('Update the Codex CLI, then retry your message.')
                raise ValueError('Codex could not return a reply. Check your internet connection and Codex usage limit. Your confirmed setup is saved.')
            return output.read_text(encoding='utf-8')


def build_reviewer(data_dir, model=None):
    sign_in = ReviewerSignIn()

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            sign_in.close()

    server = FastAPI(lifespan=lifespan)
    server.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]'])
    service = ChatWorkspace(Workspace(data_dir), reviewer_mode=True)
    install_studio(server, service, model or CodexCLIModel(sign_in), chat_connected=sign_in.connected, static_dir=reviewer_ui())

    @server.api_route('/api/studio/sessions/{sid}/codex-login', methods=['GET', 'POST'])
    def codex_login(sid: str, request: Request):
        try:
            service.existing(sid)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        result = sign_in.start(sid) if request.method == 'POST' else sign_in.status(sid)
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    root = Path(__file__).resolve().parents[1]
    evidence = {'mechanical': root / 'examples/simple-bracket/verified-demo.json',
                'fluent': root / 'docs/evidence/fluent-verified-run.json',
                'pressure': root / 'docs/evidence/native-pressure.png',
                'bracket': root / 'grader/walkthrough/sharp-asymmetric-corner-bracket.step'}

    @server.get('/review/examples/{name}', include_in_schema=False)
    def example(name: str):
        if name not in evidence:
            raise HTTPException(404)
        return FileResponse(evidence[name], filename=evidence[name].name if name == 'bracket' else None)
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=7861)
    parser.add_argument('--data-dir', type=Path,
                        default=Path.home() / 'Simulation Studio Reviewer' / 'workspace')
    args = parser.parse_args()
    if not (reviewer_ui() / 'index.html').is_file():
        parser.exit(1, 'Build the interface with npm ci and npm run build:studio, or use the included grader/ui build.\n')
    uvicorn.run(build_reviewer(args.data_dir), host='127.0.0.1', port=args.port)


if __name__ == '__main__':
    main()
