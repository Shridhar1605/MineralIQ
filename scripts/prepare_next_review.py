"""Freeze new candidate-review inputs without opening the consumed evaluation labels."""
import collections
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend/app'))
from quality.ai_review import title_words,record_input,digest
from storage.postgres import PostgresRepository


def duplicate_groups_fast(records):
    """Exact equivalent of duplicate_groups, pruning with the Jaccard prefix bound."""
    parent={r['doc_id']:r['doc_id'] for r in records}
    tokens={r['doc_id']:title_words(r) for r in records}
    frequencies=collections.Counter(w for words in tokens.values() for w in words)
    postings=collections.defaultdict(set)
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    for r in sorted(records,key=lambda r:r['doc_id']):
        i=r['doc_id'];words=tokens[i]
        prefix=sorted(words,key=lambda w:(frequencies[w],w))[:len(words)-math.ceil(.85*len(words))+1] if words else []
        candidates=set().union(*(postings[w] for w in prefix)) if prefix else set()
        for j in candidates:
            other=tokens[j]
            if words==other or (len(words)>=5 and len(other)>=5 and len(words&other)/len(words|other)>=.85):
                a,b=root(i),root(j);parent[max(a,b)]=min(a,b)
        for w in words:postings[w].add(i)
    return {i:root(i) for i in parent}


def prepare(repository):
    revision,records,_=repository.snapshot()
    with repository.connection() as c:
        old=c.execute("SELECT run_id,id,split,input FROM ai_review_tasks WHERE kind='classification'").fetchall()
    # Give every historical text an independent key; changed record text is also grouped.
    combined=[{'doc_id':'current:'+r['doc_id'],'title':r.get('title') or ''} for r in records]
    combined += [{'doc_id':'old:'+r['run_id']+':'+r['id'],'title':r['input'].get('title') or ''} for r in old]
    groups=duplicate_groups_fast(combined)
    blocked={groups['old:'+r['run_id']+':'+r['id']] for r in old}
    eligible=[r for r in records if groups['current:'+r['doc_id']] not in blocked]
    # One representative per near-duplicate group. Stable hash makes order reproducible.
    group_sizes=collections.Counter(groups['current:'+r['doc_id']] for r in eligible)
    representatives={}
    for r in sorted(eligible,key=lambda x:digest(x['doc_id'])):
        representatives.setdefault(groups['current:'+r['doc_id']],r)
    pool=sorted(representatives.values(),key=lambda x:digest('next-review:'+x['doc_id']))
    if len(pool)<1000: raise ValueError('Fewer than 1,000 independent candidate groups remain')
    evaluation=pool[:600];remaining=pool[600:]
    rare={'exploration':('exploration','geochem','geophys','prospect','mapping','survey'),
          'mining':('mining','mine','ore deposit','open pit','underground'),
          'beneficiation':('beneficiation','flotation','comminution','crushing','gravity separation')}
    def tags(r):
        text=((r.get('title') or '')+' '+(r.get('abstract') or '')).lower()
        return [k for k,words in rare.items() if any(re.search(r'(?<![a-z])' + re.escape(w) + r'(?![a-z])', text) for w in words)]
    challenge=[];challenge_ids=set();available={}
    for label in rare:
        candidates=[r for r in remaining if label in tags(r) and r['doc_id'] not in challenge_ids]
        candidates.sort(key=lambda r:digest('challenge:'+label+':'+r['doc_id']))
        available[label]=len(candidates)
        for r in candidates[:60]:challenge.append((label,r));challenge_ids.add(r['doc_id'])
    remainder=[r for r in remaining if r['doc_id'] not in challenge_ids]
    if len(remainder)<400: raise ValueError('Insufficient independent groups after challenge reservation')
    targeted=sorted(remainder,key=lambda r:(not bool(tags(r)),digest('target:'+r['doc_id'])))[:400]
    def tasks(rows,split):
        return [{'task_id':f'{split}-{i:04}', 'input':record_input(r), 'input_hash':digest(record_input(r)), 'weight': group_sizes[groups['current:'+r['doc_id']]] * len(pool) / 600 if split == 'evaluation' else 1} for i,r in enumerate(rows)]
    return {'version':'semantic-review-v2','revision':revision,'label_origin':'AI-generated; expert validation pending',
      'method':'Uniform hash sample of eligible unique title groups; evaluation weights account for group sizes and selection probability. Targeted and challenge selections are not representative.',
      'previous_classification_tasks_excluded':len(old),'eligible_groups':len(pool),'rare_candidates_available':available,
      'evaluation':tasks(evaluation,'evaluation'),'training':tasks(targeted,'training'),
      'challenge':[{'target_stage':label,**task} for (label,_),task in zip(challenge,tasks([r for _,r in challenge],'challenge'))]}

if __name__=='__main__':
    path=ROOT/'data/ai_review/semantic-review-v2b-inputs.json'
    if path.exists():raise SystemExit('Frozen input already exists; preserve it')
    result=prepare(PostgresRepository())
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
    print(json.dumps({'file':str(path),'revision':result['revision'],'counts':{k:len(result[k]) for k in ('training','evaluation','challenge')},'rare_candidates_available':result['rare_candidates_available']}))
