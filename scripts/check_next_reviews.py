"""Validate new AI-authored reviews against the frozen source spans."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend/app'))
from quality.ai_review import conflict, validate


def check(inputs, split, reviews):
    tasks={t['task_id']:t for t in inputs[split]}
    seen=set();errors=[]
    for i,a in enumerate(reviews):
        task=tasks.get(a.get('task_id')) if isinstance(a,dict) else None
        if not task:errors.append(f'{i}: unknown task');continue
        if a['task_id'] in seen:errors.append(f'{i}: duplicate task');continue
        seen.add(a['task_id'])
        try:validate({'kind':'classification','input_hash':task['input_hash'],'input':task['input']},a)
        except (ValueError,TypeError) as exc:errors.append(f'{a["task_id"]}: {exc}')
    return {'split':split,'total':len(tasks),'submitted':len(reviews),'valid_unique':len(seen)-len(errors),'errors':errors}


def check_consistency(split):
    base = ROOT / 'data/ai_review'
    tasks = json.loads((base / f'v2b-{split}-consistency-inputs.json').read_text())
    reviews = json.loads((base / f'v2b-{split}-consistency.json').read_text())
    primary = json.loads((base / f'v2b-{split}-assessments.json').read_text())
    result = check({split: tasks}, split, reviews)
    expected = {task['task_id'] for task in tasks}
    actual = {review.get('task_id') for review in reviews}
    if actual != expected:
        result['errors'].append(f'Expected {len(expected)} distinct tasks; received {len(actual)}')
    if any(review.get('pass') != 'consistency' for review in reviews):
        result['errors'].append('A review is not marked as a consistency assessment')
    original = {review['task_id']: review for review in primary}
    result['conflicts'] = sum(bool(conflict(original[review['task_id']], review)) for review in reviews if review.get('task_id') in original)
    return result

if __name__=='__main__':
    inputs=json.loads((ROOT/'data/ai_review/semantic-review-v2b-inputs.json').read_text())
    for split in ('training','evaluation','challenge'):
        path=ROOT/f'data/ai_review/v2b-{split}-assessments.json'
        if path.exists():
            report=check(inputs,split,json.loads(path.read_text()));print(json.dumps(report))
        else:print(json.dumps({'split':split,'total':len(inputs[split]),'submitted':0}))
        repeat_path = ROOT / f'data/ai_review/v2b-{split}-consistency.json'
        if repeat_path.exists():
            print(json.dumps({'consistency': check_consistency(split)}))
