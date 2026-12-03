import { useEffect, useState } from 'react';
import { request } from './api';
import { copyText } from './browser';
import { CustomIcon as Icon } from './vendor/zoo/CustomIcon';

export function CodexSignIn({ sessionId }) {
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState({ state: 'checking' });
  const [copyLabel, setCopyLabel] = useState('Copy code');
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    const path = `/sessions/${sessionId}/codex-login`;
    async function update(start) {
      try {
        const next = await request(path, start ? {} : undefined, { signal: controller.signal, cache: 'no-store' });
        if (controller.signal.aborted) return;
        setStatus(next);
        if (next.state === 'starting' || next.state === 'waiting') {
          timer = setTimeout(() => update(false), 1000);
        }
      } catch (error) {
        if (!controller.signal.aborted) setStatus({ state: 'error', message: error.message });
      }
    }
    update(attempt > 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [sessionId, attempt]);

  function start() {
    setStatus({ state: 'starting' });
    setCopyLabel('Copy code');
    setAttempt(n => n + 1);
  }
  const waiting = status.state === 'waiting';
  const starting = status.state === 'checking' || status.state === 'starting' || status.state === 'connected';
  return <div className="codex-gate">
    <section className="codex-card" role="dialog" aria-labelledby="codex-login-title" aria-describedby="codex-login-help">
      <span className="codex-mark" aria-hidden="true"><Icon name="sparkles" width={26} height={26}/></span>
      <h2 id="codex-login-title">{waiting ? 'Enter your one-time code' : 'Sign in to Codex'}</h2>
      <p id="codex-login-help">{waiting
        ? 'Open the OpenAI sign-in page and enter this code. Chat opens here once you approve.'
        : 'Connect your own account to chat about your model. You’ll use a one-time code to sign in with OpenAI.'}</p>
      {waiting ? <>
        <div className="codex-code"><strong aria-label="One-time code">{status.code}</strong><button type="button" onClick={async () => {
          try { await copyText(status.code); setCopyLabel('Copied'); }
          catch { setCopyLabel('Select code to copy'); }
        }}>{copyLabel}</button></div>
        <a className="codex-action" href={status.url} target="_blank" rel="noopener noreferrer">Open OpenAI sign-in <span aria-hidden="true">↗</span></a>
        <small role="status">Waiting for approval</small>
      </> : <>
        {status.state === 'error' && <p className="codex-error" role="alert">{status.message}</p>}
        <button type="button" className="codex-action" disabled={starting} onClick={start}>
          {status.state === 'starting' ? 'Requesting a code…' : status.state === 'connected' ? 'Opening chat…' : status.state === 'error' ? 'Try again' : 'Sign in with Codex'}
        </button>
      </>}
    </section>
  </div>;
}
