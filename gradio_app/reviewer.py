"""Run Simulation Studio on loopback with the reviewer's Codex login."""
import argparse
import base64
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from .backend import Workspace
from .chat_state import ChatWorkspace
from .studio import STATIC, install_studio


class CodexCLIModel:
    def complete(self, session, prompt):
        return self._reply(prompt)

    def complete_visual(self, session, prompt, frame):
        return self._reply(prompt, frame['image'])

    def _reply(self, prompt, image=None):
        codex = shutil.which('codex')
        if not codex:
            raise ValueError('Install the OpenAI Codex CLI, run `codex login` in a terminal, then try again.')
        with TemporaryDirectory(prefix='studio-codex-') as directory:
            output = Path(directory) / 'reply.txt'
            # Use the CLI's existing authentication. Do not load project/user
            # configuration or forward a provider credential to the browser.
            command = [codex, 'exec', '--ignore-user-config', '--ephemeral', '--skip-git-repo-check',
                       '--sandbox', 'read-only', '--disable', 'shell_tool', '--disable', 'unified_exec',
                       '--disable', 'hooks', '--disable', 'plugins', '-c', 'web_search="disabled"',
                       '-c', 'model_reasoning_effort="low"', '--output-last-message', str(output)]
            if image:
                screenshot = Path(directory) / 'viewport.png'
                screenshot.write_bytes(base64.b64decode(image.split(',', 1)[1], validate=True))
                command.extend(['--image', str(screenshot)])
            try:
                proc = subprocess.run([*command, '-'], input=prompt, cwd=directory, capture_output=True,
                                      text=True, encoding='utf-8', errors='replace', timeout=150)
            except subprocess.TimeoutExpired as exc:
                raise ValueError('Codex timed out. Your confirmed CAD setup is saved. Try your message again.') from exc
            if proc.returncode or not output.is_file():
                diagnostics = proc.stderr.lower()
                if 'unexpected argument' in diagnostics or 'unknown feature' in diagnostics:
                    raise ValueError('Update the Codex CLI, then retry your message.')
                raise ValueError('Codex could not return a reply. Check `codex login status`, your internet connection, and your account usage limit. Your confirmed setup is saved.')
            return output.read_text(encoding='utf-8')


def build_reviewer(data_dir, model=None):
    server = FastAPI()
    server.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', '[::1]'])
    service = ChatWorkspace(Workspace(data_dir), reviewer_mode=True)
    install_studio(server, service, model or CodexCLIModel())

    root = Path(__file__).resolve().parents[1]
    evidence = {'mechanical': root / 'examples/simple-bracket/verified-demo.json',
                'fluent': root / 'docs/evidence/fluent-verified-run.json',
                'pressure': root / 'docs/evidence/native-pressure.png',
                'bracket': root / 'examples/simple-bracket/simple-bracket.step'}

    @server.get('/review/examples/{name}', include_in_schema=False)
    def example(name: str):
        from fastapi import HTTPException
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
    if not (STATIC / 'index.html').is_file():
        parser.exit(1, 'Build the interface with npm ci and npm run build:studio, or use the prebuilt reviewer ZIP.\n')
    uvicorn.run(build_reviewer(args.data_dir), host='127.0.0.1', port=args.port)


if __name__ == '__main__':
    main()
