"""Prepare blinded repeat assessments from deterministic sample and uncertain cases."""
import hashlib
import json
import math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/'data/ai_review'

def prepare(split):
    inputs=json.loads((ROOT/'semantic-review-v2b-inputs.json').read_text())[split]
    path=ROOT/f'v2b-{split}-assessments.json'
    reviews=json.loads(path.read_text()) if path.exists() else []
    sample={t['task_id'] for t in sorted(inputs,key=lambda t:hashlib.sha256(t['task_id'].encode()).hexdigest())[:math.ceil(len(inputs)*.1)]}
    uncertain={a['task_id'] for a in reviews if a['decision']=='insufficient_evidence'}
    selected=[t for t in inputs if t['task_id'] in sample|uncertain]
    output=ROOT/f'v2b-{split}-consistency-inputs.json'
    output.write_text(json.dumps(selected,ensure_ascii=False,indent=2))
    print(f'{split}: {len(selected)} blinded tasks, {len(sample)} random and {len(uncertain)} currently uncertain')

if __name__=='__main__':
    import sys
    for split in sys.argv[1:]:prepare(split)
