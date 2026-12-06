"""Frozen, resumable AI assessments. Never writes to quality_reviews."""
import collections
import hashlib
import json
import math
import re
from pathlib import Path
from psycopg.types.json import Jsonb
from analytics.workspace import TAXONOMY, ROOT

RUBRIC_PATH=ROOT/'docs/ai_review_rubric.json'
FIELDS=('doc_id','kind','title','abstract','source_url','sources','applicants','doi','publication_date','filing_date','project_reference')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def record_input(r):return {k:r.get(k) for k in FIELDS}


def title_words(r):return set(re.findall(r'\w+',r.get('title','').casefold()))


def duplicate_groups(records):
    """Conservative deterministic title grouping; transitive groups never split."""
    parent={r['doc_id']:r['doc_id'] for r in records};posts=collections.defaultdict(set);tokens={}
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    for r in sorted(records,key=lambda r:r['doc_id']):
        i=r['doc_id'];words=title_words(r);tokens[i]=words
        candidates=set().union(*(posts[w] for w in words)) if words else set()
        for j in candidates:
            other=tokens[j]
            if words==other or (len(words)>=5 and len(other)>=5 and len(words&other)/len(words|other)>=.85):
                a,b=root(i),root(j);parent[max(a,b)]=min(a,b)
        for w in words:posts[w].add(i)
    return {i:root(i) for i in parent}


def create_run(repository):
    rubric=json.loads(RUBRIC_PATH.read_text())
    revision,records,_=repository.snapshot();by_id={r['doc_id']:r for r in records}
    with repository.connection() as c:
        batch=c.execute('SELECT * FROM quality_batches ORDER BY created_at DESC LIMIT 1').fetchone()
        if not batch:raise ValueError('Create the human benchmark first')
        existing=c.execute('SELECT id FROM ai_review_runs WHERE human_batch=%s ORDER BY created_at DESC LIMIT 1',(batch['id'],)).fetchone()
        if existing:return existing['id']
        frozen=c.execute('SELECT * FROM quality_tasks WHERE batch_id=%s ORDER BY id',(batch['id'],)).fetchall()
    evaluation=[dict(t['input']) for t in frozen if t['kind']=='classification']
    # Include old frozen text in grouping: later source edits cannot leak near duplicates.
    all_group_records={r['doc_id']:record_input(r) for r in records}
    all_group_records.update({r['doc_id']:r for r in evaluation})
    groups=duplicate_groups(list(all_group_records.values()))
    blocked={groups[r['doc_id']] for r in evaluation}
    selected=[];seen=set()
    # Hash-order round robin across source/kind/baseline label strata.
    buckets=collections.defaultdict(list)
    for r in records:
        group=groups[r['doc_id']]
        if group in blocked:continue
        key=(r['kind'],r['source_id'],tuple(r.get('mineral_ids',[])),tuple(r.get('stage_ids',[])))
        buckets[key].append(r)
    for rows in buckets.values():rows.sort(key=lambda r:digest(r['doc_id']))
    while len(selected)<1500 and any(buckets.values()):
        for key in sorted(buckets):
            if not buckets[key]:continue
            r=buckets[key].pop(0);g=groups[r['doc_id']]
            if g in seen:continue
            selected.append(r);seen.add(g)
            if len(selected)==1500:break
    # Every fifth independently selected group is development, the others training.
    tasks=[]
    for t in frozen:
        inp=dict(t['input']);kind=t['kind']
        if kind=='link':
            inp['from_record']=record_input(by_id[inp['from_id']]) if inp['from_id'] in by_id else {}
            inp['to_record']=record_input(by_id[inp['to_id']]) if inp['to_id'] in by_id else {}
        tasks.append((t['id'],kind,'evaluation' if kind=='classification' else 'challenge',inp,t['weight']))
    for n,r in enumerate(selected):
        inp=record_input(r);inp['duplicate_group']=groups[r['doc_id']]
        tasks.append((f"learn-{n:04d}",'classification','development' if n%5==0 else 'train',inp,1))
    run='ai-'+digest({'batch':batch['id'],'rubric':rubric,'revision':revision})[:16]
    manifest={'human_benchmark':batch['id'],'counts':dict(collections.Counter(x[2] for x in tasks)),
              'record_groups':groups,'frozen_evaluation_ids':[r['doc_id'] for r in evaluation],
              'label_origin':'AI-generated','activation_requirements':{'macro_f1_gain':.03,'maximum_drop':.02,'minimum_coverage':.8,'minimum_label_positives':5}}
    manifest['consistency_sample']=sorted(t[0] for t in sorted(tasks,key=lambda t:hashlib.sha256(t[0].encode()).hexdigest())[:math.ceil(len(tasks)/10)])
    with repository.connection() as c:
        c.execute('INSERT INTO ai_review_runs(id,human_batch,revision,model,effort,rubric,manifest) VALUES(%s,%s,%s,%s,%s,%s,%s)',(run,batch['id'],revision,rubric['model'],rubric['effort'],Jsonb(rubric),Jsonb(manifest)))
        for task_id,kind,split,inp,weight in tasks:
            c.execute('INSERT INTO ai_review_tasks(run_id,id,kind,split,input,input_hash,weight) VALUES(%s,%s,%s,%s,%s,%s,%s)',(run,task_id,kind,split,Jsonb(inp),digest(inp),weight))
    return run


def latest_run(c,run=None):
    return c.execute('SELECT * FROM ai_review_runs '+('WHERE id=%s' if run else 'ORDER BY created_at DESC LIMIT 1'),(run,) if run else ()).fetchone()


def export_tasks(repository,run=None,split=None,kind=None,offset=0,limit=20,pending=True):
    with repository.connection() as c:
        current=latest_run(c,run)
        if not current:return {'run':None,'results':[],'count':0}
        args=[current['id']];where=['t.run_id=%s']
        if split:where.append('t.split=%s');args.append(split)
        if kind:where.append('t.kind=%s');args.append(kind)
        if pending:where.append("NOT EXISTS(SELECT 1 FROM ai_assessments a WHERE a.run_id=t.run_id AND a.task_id=t.id AND a.pass='primary')")
        sql=' FROM ai_review_tasks t WHERE '+' AND '.join(where)
        count=c.execute('SELECT count(*) AS n'+sql,args).fetchone()['n']
        rows=c.execute('SELECT t.*'+sql+' ORDER BY t.id LIMIT %s OFFSET %s',args+[limit,offset]).fetchall()
        return {'run':current['id'],'model':current['model'],'effort':current['effort'],'rubric_version':current['rubric']['version'],'count':count,'results':rows}


def strings(value,path=''):
    if isinstance(value,str):yield path,value
    elif isinstance(value,dict):
        for key,v in value.items():yield from strings(v,f'{path}.{key}'.lstrip('.'))
    elif isinstance(value,list):
        for i,v in enumerate(value):yield from strings(v,f'{path}.{i}')


def validate(task,a):
    if a.get('input_hash')!=task['input_hash']:raise ValueError('Stale or mismatched input hash')
    if a.get('decision') not in ('reviewed','insufficient_evidence'):raise ValueError('Decision required')
    if not isinstance(a.get('rationale'),str) or len(a['rationale'].strip())<15:raise ValueError('Explain the evidence-based decision')
    labels=a.get('labels',{})
    if not isinstance(labels,dict):raise ValueError('Invalid labels')
    if task['kind']=='classification':
        if labels.get('relevant') is not None and not isinstance(labels.get('relevant'),bool):raise ValueError('Invalid relevance')
        if a['decision']=='reviewed' and not isinstance(labels.get('relevant'),bool):raise ValueError('Decisive review needs relevance')
        for key,tax in [('mineral_ids','minerals'),('stage_ids','value_chain_stages')]:
            values=labels.get(key)
            if not isinstance(values,list) or not all(isinstance(v,str) for v in values) or len(values)!=len(set(values)) or not set(values)<={x['id'] for x in TAXONOMY[tax]}:raise ValueError('Invalid labels')
        if a['decision']=='reviewed' and not labels['relevant'] and (labels['mineral_ids'] or labels['stage_ids']):raise ValueError('Out-of-scope records cannot carry positive labels')
    elif a['decision']=='reviewed':
        if task['kind']=='organisation' and (not isinstance(labels.get('canonical'),str) or not labels['canonical'].strip()):raise ValueError('Canonical identity required')
        if task['kind']=='link' and not isinstance(labels.get('supported'),bool):raise ValueError('Supported decision required')
    available=dict(strings(task['input']))
    evidence=a.get('evidence')
    if not isinstance(evidence,list) or not evidence:raise ValueError('Evidence required')
    for item in evidence:
        if not isinstance(item,dict):raise ValueError('Invalid evidence')
        if 'field' in item:
            if not isinstance(item.get('field'),str) or not isinstance(item.get('quote'),str) or not item['quote'] or item['quote'] not in available.get(item['field'],''):raise ValueError('Evidence span does not match input')
        elif not (str(item.get('url','')).startswith('https://') and isinstance(item.get('note'),str) and len(item['note'])>=15):raise ValueError('Source URL and inspection note required')


def import_assessments(repository,run,assessments):
    count=0
    with repository.connection() as c:
        if not latest_run(c,run):raise ValueError('Unknown AI run')
        for a in assessments:
            t=c.execute('SELECT * FROM ai_review_tasks WHERE run_id=%s AND id=%s',(run,a['task_id'])).fetchone()
            if not t:raise ValueError('Unknown task')
            validate(t,a)
            review_pass=a.get('pass','primary')
            if review_pass not in ('primary','consistency'):raise ValueError('Invalid review pass')
            existing=c.execute('SELECT assessment FROM ai_assessments WHERE run_id=%s AND task_id=%s AND pass=%s',(run,t['id'],review_pass)).fetchone()
            if existing:
                if existing['assessment']!=a:raise ValueError('AI assessments are immutable; use another versioned run')
                continue
            c.execute('INSERT INTO ai_assessments(run_id,task_id,pass,assessment) VALUES(%s,%s,%s,%s)',(run,t['id'],review_pass,Jsonb(a)));count+=1
    return count


def reviews_page(repository,run=None,kind=None,split=None,offset=0,limit=20):
    data=export_tasks(repository,run,split,kind,offset,limit,pending=False)
    with repository.connection() as c:
        for t in data['results']:
            rows=c.execute('SELECT pass,assessment,created_at FROM ai_assessments WHERE run_id=%s AND task_id=%s ORDER BY created_at',(t['run_id'],t['id'])).fetchall()
            t['assessments']=[dict(r,created_at=r['created_at'].isoformat()) for r in rows]
            passes={r['pass']:r['assessment'] for r in rows}
            t['consistency_conflict']=conflict(passes.get('primary'),passes.get('consistency'))
    return data


def decision_signature(a):
    """Compare decisions, never rationale wording or array ordering."""
    if not a:return None
    labels={k:v for k,v in a.get('labels',{}).items() if k in ('relevant','mineral_ids','stage_ids','canonical','supported')}
    for key in ('mineral_ids','stage_ids'): 
        if key in labels:labels[key]=sorted(labels[key])
    return digest({'decision':a.get('decision'),'labels':labels})


def conflict(primary,consistency):
    return bool(primary and consistency and decision_signature(primary)!=decision_signature(consistency))


def consistency_readiness(rows,manifest):
    required=set(manifest.get('consistency_sample',[]))
    required.update(r['id'] for r in rows if (r.get('assessment') or {}).get('decision')=='insufficient_evidence')
    completed={r['id'] for r in rows if r.get('consistency')}
    return {'required':len(required),'completed':len(completed),'missing':sorted(required-completed)}


def status(repository):
    with repository.connection() as c:
        run=latest_run(c)
        if not run:return {'run':None,'human_validated':False,'counts':[],'classifier':None}
        rows=c.execute("SELECT t.id,t.kind,t.split,a.assessment,b.assessment AS consistency FROM ai_review_tasks t LEFT JOIN ai_assessments a ON a.run_id=t.run_id AND a.task_id=t.id AND a.pass='primary' LEFT JOIN ai_assessments b ON b.run_id=t.run_id AND b.task_id=t.id AND b.pass='consistency' WHERE t.run_id=%s",(run['id'],)).fetchall()
        counts={};consistency=disagreements=0
        for row in rows:
            item=counts.setdefault((row['kind'],row['split']),{'kind':row['kind'],'split':row['split'],'total':0,'reviewed':0,'uncertain':0})
            item['total']+=1
            if row['assessment']:
                item['reviewed']+=1
                item['uncertain']+=row['assessment']['decision']=='insufficient_evidence' or conflict(row['assessment'],row['consistency'])
            consistency+=bool(row['consistency'])
            disagreements+=conflict(row['assessment'],row['consistency'])
        candidate=c.execute('SELECT id,report FROM classifier_versions WHERE run_id=%s ORDER BY created_at DESC LIMIT 1',(run['id'],)).fetchone()
        active=c.execute('SELECT version FROM active_classifier').fetchone()
        from storage.deployment import deployment_status
        deployment=deployment_status(c)
        return {'run':run['id'],'revision':run['revision'],'model':run['model'],'effort':run['effort'],'rubric_version':run['rubric']['version'],
                'label_origin':'AI-generated; expert validation pending','human_validated':False,'counts':[counts[k] for k in sorted(counts)],'consistency_checks':consistency,'consistency_disagreements':disagreements,
                'consistency_readiness':consistency_readiness(rows,run['manifest']),
                'classifier':candidate,'active_classifier':active['version'] if active else None,'active_deployment':deployment}
