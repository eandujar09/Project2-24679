"""Check the public grading artifacts locally with the Python standard library."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYNTHESIS = ROOT / 'model-synthesis'
DATA = SYNTHESIS / 'data'
MODEL = SYNTHESIS / 'model'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, description):
    if not condition:
        raise ValueError(description)


def main():
    demo = read(ROOT / 'grader/walkthrough/session.json')
    check(digest(ROOT / 'grader/walkthrough' / demo['cad']) == demo['step_sha256'], 'Walkthrough STEP')
    support, force = demo['confirmed_conditions']
    check((support['type'], support['face'], force['type'], force['face'], force['values']) ==
          ('fixed', 1, 'force', 5, {'x': -50, 'y': 0, 'z': 0}), 'Walkthrough setup')
    check(len(demo['conversation']) == 15 and not demo['execution_attempts'] and demo['solver_result'] is None,
          'Walkthrough record')

    manifest = read(DATA / 'public-files.json')
    inventory = read(DATA / 'geometry-inventory.json')
    check(len(inventory) == 57, 'CAD inventory count')
    groups = {split: set() for split in ('train', 'validation', 'evaluation')}
    for part in inventory:
        check(digest(DATA / part['path']) == part['sha256'], part['path'])
        groups[part['split']].add(part['sha256'])
    check(sum(map(len, groups.values())) == len(set.union(*groups.values())) == 57, 'CAD split overlap')
    conversation_ids = []
    for split, expected_rows, expected_conversations in [('train', 1683, 341), ('validation', 306, 54)]:
        path = DATA / (split + '.jsonl')
        check(digest(path) == manifest[path.name]['sha256'], path.name)
        cases = set()
        count = 0
        with path.open(encoding='utf-8') as file:
            for line in file:
                row = json.loads(line)
                check(row['split'] == split and row['geometry_sha256'] in groups[split], 'Turn split')
                check([m['role'] for m in row['messages']] == ['system', 'user', 'assistant'], 'Turn roles')
                check(isinstance(json.loads(row['messages'][-1]['content']), dict), 'Assistant target')
                cases.add((row['batch'], row['case_id']))
                count += 1
        check((count, len(cases)) == (expected_rows, expected_conversations), split + ' dimensions')
        conversation_ids.append(cases)
    check(conversation_ids[0].isdisjoint(conversation_ids[1]), 'Conversation split overlap')

    evaluation = DATA / 'evaluation'
    tasks = {c['id'] for c in read(evaluation / 'manifest.json')['cases']}
    check(len(tasks) == 32, 'Evaluation task count')
    for key, expected in [('original', 5), ('trained', 17)]:
        passes = 0
        for case in tasks:
            folder = evaluation / key / case
            passes += read(folder / 'review.json')['decision'] == 'pass'
            check(read(folder / 'checks.json')['case_id'] == case and bool(read(folder / 'conversation.json')), case)
        check(passes == expected, key + ' score')
    adapter = MODEL / 'adapter/adapter_model.safetensors'
    training = read(MODEL / 'training-record.json')
    check(digest(adapter) == read(MODEL / 'deployment.json')['adapter_sha256'] ==
          training['selected_checkpoint']['adapter_sha256'], 'Trained weight identity')
    for file, sha in training['sources'].items():
        check(digest(ROOT / 'experiments/mechanical_pilot' / file) == sha, 'Trainer hash ' + file)
    print('Verified recorded demo, 57 CAD files, 1,683 training turns, 306 validation turns, '
          '32 paired tests (5 vs 17), frozen trainer source, and deployed adapter identity.')


if __name__ == '__main__':
    main()
