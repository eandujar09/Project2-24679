"""Isolated, short-lived Codex device sign-ins for the loopback reviewer."""
from dataclasses import dataclass
import os
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from threading import RLock, Thread, Timer

DEVICE_URL = 'https://auth.openai.com/codex/device'
FILE_STORE = 'cli_auth_credentials_store="file"'
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
USER_CODE = re.compile(r'[A-Z0-9]{4,5}-[A-Z0-9]{4,5}')


@dataclass
class SignIn:
    profile: str
    state: str = 'starting'
    code: str = ''
    error: str = ''
    process: subprocess.Popen | None = None
    thread: Thread | None = None

    def environment(self):
        # Both login and inference must use this profile, even when the desktop
        # launching Studio already has its own account or provider credentials.
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(('CODEX_', 'CHATGPT_', 'OPENAI_'))}
        return {**env, 'CODEX_HOME': self.profile}


class ReviewerSignIn:
    def __init__(self):
        self.root = TemporaryDirectory(prefix='simulation-studio-signin-')
        self.lock = RLock()
        self.attempts = {}
        self.closed = False

    def status(self, sid):
        with self.lock:
            entry = self.attempts.get(sid)
            if entry is None:
                return {'state': 'signed_out'}
            result = {'state': entry.state}
            if entry.state == 'waiting':
                result.update(code=entry.code, url=DEVICE_URL)
            if entry.state == 'error':
                result['message'] = entry.error
            return result

    def connected(self, sid):
        with self.lock:
            entry = self.attempts.get(sid)
            return bool(entry and entry.state == 'connected')

    def chat_environment(self, sid):
        with self.lock:
            if not self.connected(sid):
                raise ValueError('Sign in to Codex in the chat panel first.')
            return self.attempts[sid].environment()

    def start(self, sid):
        with self.lock:
            entry = self.attempts.get(sid)
            if self.closed:
                raise RuntimeError('Studio is shutting down.')
            if entry and entry.state != 'error':
                return self.status(sid)
            if entry:
                shutil.rmtree(entry.profile, ignore_errors=True)
            entry = SignIn(mkdtemp(dir=self.root.name))
            self.attempts[sid] = entry
            codex = shutil.which('codex')
            if codex is None:
                entry.state = 'error'
                entry.error = 'Install the OpenAI Codex CLI, then try again.'
            else:
                entry.thread = Thread(target=self._login, args=(entry, codex), daemon=True)
                entry.thread.start()
            return self.status(sid)

    def _login(self, entry, executable):
        command = [executable, '-c', FILE_STORE, 'login']
        env = entry.environment()
        message = 'Sign-in did not finish. Request a new code and try again.'
        approved = False
        try:
            with self.lock:
                if self.closed:
                    return
                process = subprocess.Popen([*command, '--device-auth'], cwd=entry.profile, env=env,
                                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
                entry.process = process
            timer = Timer(15 * 60, process.kill)
            timer.daemon = True
            timer.start()
            try:
                official_page = False
                with process.stdout as stream:
                    for raw in stream:
                        line = ANSI.sub('', raw).strip()
                        if line == DEVICE_URL:
                            official_page = True
                        elif official_page and USER_CODE.fullmatch(line):
                            with self.lock:
                                entry.code, entry.state = line, 'waiting'
                if process.wait() == 0:
                    check = subprocess.run([*command, 'status'], cwd=entry.profile, env=env,
                                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, timeout=8)
                    approved = official_page and bool(entry.code) and check.returncode == 0
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
                    process.wait()
        except (OSError, subprocess.SubprocessError):
            message = 'Could not reach Codex. Check your connection and try again.'
        finally:
            with self.lock:
                entry.code = ''
                entry.state = 'connected' if approved else 'error'
                entry.error = '' if approved else message

    def close(self):
        with self.lock:
            self.closed = True
            entries = list(self.attempts.values())
            for entry in entries:
                if entry.process and entry.process.poll() is None:
                    entry.process.kill()
        for entry in entries:
            if entry.thread:
                entry.thread.join()
        self.root.cleanup()
