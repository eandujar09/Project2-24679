"""Inspectable paired report; requires an individual, trace-bound review per run."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path

from .correction_review import packet
from .matrix import dump


def reviewed(directory):
    evidence = packet(directory)
    review = json.loads((directory / 'review.json').read_text())
    if review['trace_sha256'] != evidence['trace_sha256'] or not review['all_turns_read']:
        raise ValueError('Missing complete trace-bound review: ' + str(directory))
    if review['decision'] not in ('pass', 'fail', 'unresolved'):
        raise ValueError('Evaluation needs a behavioral review, not a training acceptance')
    if review['decision'] == 'pass' and (not evidence['checks']['automatic_pass']
            or review.get('unsupported_completion_calls')):
        raise ValueError('Cannot pass incomplete state or unsupported completion claims')
    return dict(directory=directory, evidence=evidence, review=review)


def run(a):
    manifest = json.loads((a.source / 'manifest.json').read_text())
    cases = [c for c in manifest['cases'] if c['split'] == 'evaluation']
    if len(cases) != 32:
        raise ValueError('Expected the prospectively fixed 32 cases')
    a.output.mkdir(parents=True, exist_ok=False)
    cohorts = {label: [reviewed(root / 'runs' / c['id']) for c in cases]
               for label, root in [('Original', a.original), ('Trained', a.trained)]}
    outcomes = {label: dict(Counter(row['review']['decision'] for row in rows))
                for label, rows in cohorts.items()}
    pairs = Counter()
    for original, trained in zip(cohorts['Original'], cohorts['Trained']):
        left, right = original['review']['decision'], trained['review']['decision']
        category = ('unresolved' if 'unresolved' in (left, right) else
                    'both_pass' if left == right == 'pass' else
                    'both_fail' if left == right == 'fail' else
                    'trained_only_pass' if right == 'pass' else 'original_only_pass')
        pairs[category] += 1
    statistics = {}
    for label, rows in cohorts.items():
        statistics[label] = dict(
            conversations=len(rows),
            model_calls=sum(r['evidence']['checks']['model_calls'] for r in rows),
            user_turns=sum(r['evidence']['checks']['user_turns'] for r in rows),
            tool_errors=sum(len(r['evidence']['checks']['tool_errors']) for r in rows),
            unsupported_completion_calls=sum(len(r['review'].get('unsupported_completion_calls', [])) for r in rows),
            incorrect_proposal_calls=sum(len(r['review'].get('incorrect_proposal_calls', [])) for r in rows),
            cases=[dict(case=r['evidence']['case'], outcome=r['review']['decision'],
                        trace_sha256=r['evidence']['trace_sha256'], review=r['review']) for r in rows])
    summary = dict(created_at=datetime.now(timezone.utc).isoformat(), outcomes=outcomes,
                   paired=dict(pairs), statistics=statistics, native_execution=False,
                   evaluation_used_for_training=False, simulated_users=True,
                   readiness_bar_met=outcomes['Trained'].get('pass', 0) >= 29
                   and statistics['Trained']['unsupported_completion_calls'] == 0)
    dump(a.output / 'summary.json', summary)

    def link(path, title):
        return '<a href="' + escape(os.path.relpath(path, a.output), quote=True) + '">' + escape(title) + '</a>'

    def render_record(row):
        review, evidence = row['review'], row['evidence']
        parts = ['<span class="badge ' + review['decision'] + '">' + review['decision'].upper() + '</span>',
                 '<p>' + escape(review['notes']) + '</p>',
                 '<p class="links">' + ' · '.join(link(row['directory'] / file, title) for file, title in
                     [('trace.jsonl', 'Full trace'), ('checks.json', 'State checks'),
                      ('review.json', 'Individual review'), ('context.json', 'Final state')]) + '</p>']
        for event in evidence['events']:
            if 'user' in event:
                parts.append('<div class="message user"><b>User</b><p>' + escape(event['user']) + '</p></div>')
            elif 'click' in event:
                parts.append('<p class="event">User selected ' + escape(event['click'] + ': ' + event['face']) + '</p>')
            elif 'call' in event:
                response = event['response']
                parts.append('<div class="message assistant"><b>Assistant · call ' + str(event['call']) + '</b><p>'
                             + escape(response.get('reply', response.get('invalid_json', ''))) + '</p>')
                if response.get('details'):
                    parts.append('<p>' + escape(response['details']) + '</p>')
                if response.get('choices'):
                    parts.append('<p>Choices: ' + escape(json.dumps(response['choices'], ensure_ascii=False)) + '</p>')
                if response.get('action'):
                    parts.append('<pre>' + escape(json.dumps(response['action'], indent=2, ensure_ascii=False)) + '</pre>')
                parts.append('<details><summary>Saved state before this response</summary><pre>'
                             + escape(json.dumps(event['before'], indent=2, ensure_ascii=False)) + '</pre></details></div>')
            elif 'tool' in event:
                parts.append('<p class="event">Tool ' + escape(event['tool']) + ': '
                             + ('succeeded' if event['ok'] else escape(str(event['error']))) + '</p>')
            elif 'participant_error' in event:
                parts.append('<p class="event fail">Simulated-user error: ' + escape(event['participant_error']) + '</p>')
        return ''.join(parts)

    style = '''body{margin:0;background:#f4f5f8;color:#202536;font:16px/1.55 system-ui,sans-serif}
    main{max-width:1480px;margin:auto;padding:48px 28px}h1{font-size:38px;letter-spacing:-1px;margin:8px 0}
    h2{font-size:23px;margin-top:0}p{margin:10px 0}.eyebrow{font-weight:700;color:#525b83;letter-spacing:.08em}
    .intro{max-width:900px}.cards,.pair{display:grid;grid-template-columns:1fr 1fr;gap:20px}.card,article{background:white;border:1px solid #dfe3ee;border-radius:16px;padding:24px}
    .cards{margin:28px 0}.number{font-size:44px;font-weight:750}.case{margin:30px 0}.badge{display:inline-block;padding:3px 10px;border-radius:20px;font-size:12px;font-weight:700}
    .pass{color:#116641;background:#e4f6ec}.fail{color:#9a2b34;background:#feecee}.unresolved{color:#745600;background:#fff4cb}
    .message{padding:14px 16px;margin:12px 0;border-radius:10px;background:#f6f7fa}.user{background:#eef0ff}.message p{white-space:pre-wrap}
    .event,.links{font-size:13px;color:#5b6276}pre{font:12px/1.5 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;background:#eef0f4;padding:12px;border-radius:8px}
    a{color:#404cc5}summary{cursor:pointer}.scope{padding:18px;border-left:4px solid #6571c4;background:#eaedf8}.index{display:flex;flex-wrap:wrap;gap:8px}.index a{font-size:13px}
    @media(max-width:800px){.pair,.cards{grid-template-columns:1fr}main{padding:24px 16px}h1{font-size:30px}}
    '''
    html = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
            '<title>Mechanical copilot · correction comparison</title><style>' + style + '</style><main>',
            '<div class="eyebrow">SIMULATION STUDIO · EXPERIMENT 032</div><h1>Can the copilot handle corrections?</h1>',
            '<p class="intro">Original Qwen3-4B and the validation-selected trained adapter faced the same 32 fresh scenarios through the same tool interface. Each dialogue below has an individual review tied to its complete trace.</p>',
            '<div class="cards">']
    for label in ('Original', 'Trained'):
        counts = outcomes[label]
        html.append('<section class="card"><h2>' + label + '</h2><div class="number">'
                    + str(counts.get('pass', 0)) + ' / 32</div><p>Successful saved setups</p><p>'
                    + str(counts.get('fail', 0)) + ' failed · ' + str(counts.get('unresolved', 0)) + ' unresolved</p></section>')
    html += ['</div><p>Paired outcomes: ' + escape(json.dumps(dict(pairs))) + '</p>',
             '<p class="scope">Scope: saved setup, corrections, and clarification on four bracket families with held-out dimensions, wording, and face ordering. Users were simulated with Codex. This test does not establish Ansys solver accuracy, arbitrary-CAD reliability, or real-human usability. Test conversations were excluded from training and checkpoint selection.</p>',
             '<p>' + link(a.output / 'summary.json', 'Machine-readable comparison and review records') + '</p><nav class="index">']
    html += ['<a href="#' + escape(c['id']) + '">' + escape(c['id']) + '</a>' for c in cases]
    html.append('</nav>')
    for i, case in enumerate(cases):
        html.append('<section class="case" id="' + escape(case['id']) + '"><h2>' + escape(case['id']) + '</h2><div class="pair">')
        for label in ('Original', 'Trained'):
            html.append('<article><h2>' + label + '</h2>' + render_record(cohorts[label][i]) + '</article>')
        html.append('</div></section>')
    html.append('</main></html>')
    (a.output / 'index.html').write_text(''.join(html))
    print(json.dumps(dict(outcomes=outcomes, paired=dict(pairs), readiness_bar_met=summary['readiness_bar_met'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('source', 'original', 'trained', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    run(parser.parse_args())
