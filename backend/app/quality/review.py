"""Frozen real-data review inputs, blinded annotation and honest quality gates."""
import collections
import hashlib
import json
import math
import os
import uuid
from psycopg.types.json import Jsonb
from analytics.workspace import TAXONOMY
from classify.lexicon import LexiconClassifier
from classify.resolve import OrgResolver, normalize
from search.store import ROOT


def classifier_signature():
    return hashlib.sha256((ROOT/'backend/app/classify/lexicon.py').read_bytes()+(ROOT/'taxonomy/taxonomy_v1.json').read_bytes()).hexdigest()


def hashed(seed,value):return hashlib.sha256((seed+value).encode()).hexdigest()


def make_tasks(records, seed='real-review-v1', target=200):
    """Stratified real records; N/n weights preserve corpus-level estimates."""
    buckets=collections.defaultdict(list)
    for r in records:
        # Deterministic mutually-exclusive strata; include unclassified negatives.
        key='|'.join([r['kind'],','.join(sorted(r.get('mineral_ids',[]))) or 'unclassified',
                      (sorted(r.get('stage_ids',[])) or ['unclassified'])[0],r['source_id']])
        buckets[key].append(r)
    if not buckets:return [],{'population':0}
    # Ensure every populated stratum is represented; raise target if necessary.
    target=min(len(records),max(target,len(buckets)))
    chosen={key:[] for key in buckets}
    for key,rows in buckets.items():rows.sort(key=lambda r:hashed(seed,r['doc_id']))
    for key in sorted(buckets):
        chosen[key].append(buckets[key][0])
    while sum(map(len,chosen.values()))<target:
        eligible=[key for key in sorted(buckets) if len(chosen[key])<len(buckets[key])]
        key=max(eligible,key=lambda key:len(buckets[key])/(len(chosen[key])+1))
        chosen[key].append(buckets[key][len(chosen[key])])
    clf=LexiconClassifier(ROOT/'taxonomy/taxonomy_v1.json')
    tasks=[]
    for key,rows in chosen.items():
        for r in rows:
            tasks.append({'kind':'classification','stratum':key,'weight':len(buckets[key])/len(rows),
                'input':{k:r.get(k) for k in ('doc_id','kind','title','abstract','source_url','sources','fetched_at','applicants')},
                'prediction':clf.predict(r.get('title',''),r.get('abstract',''))})
    tasks.sort(key=lambda t:hashed(seed,t['input']['doc_id']))
    for i,t in enumerate(tasks):t['double_review']=i<50
    return tasks,{'population':len(records),'sample':len(tasks),'strata':{k:{'population':len(buckets[k]),'sample':len(v)} for k,v in chosen.items()},
                  'sampling':'Mutually exclusive kind/mineral-set/primary-stage/source strata; hash selection within strata; population weights N/n',
                  'classifier_signature':classifier_signature(),'taxonomy_version':TAXONOMY['version'],'minimum_reviewed':200,'independent_overlap':50}


def create_batch(repository,seed='real-review-v2'):
    revision,records,_=repository.snapshot()
    tasks,manifest=make_tasks(records,seed,target=max(200,min(2000,int(os.getenv('QUALITY_SAMPLE_SIZE','600')))))
    resolver=OrgResolver(ROOT/'fixtures/org_aliases.json')
    # Entity challenge set drawn from observed variants, including likely false merges.
    variants=collections.defaultdict(set)
    for r in records:
        for name in r.get('applicants',[]):variants[resolver.resolve(name)].add(name)
    counts=collections.Counter(o for r in records for o in set(r.get('orgs',[])))
    entities=sorted(variants,key=lambda o:(-counts[o],o))[:50]
    for canonical in entities:
        for name in sorted(variants[canonical],key=lambda v:hashed(seed,v))[:2]:
            tasks.append({'kind':'organisation','stratum':'top20' if canonical in entities[:20] else 'other', 'weight':1,
                'input':{'name':name,'evidence_urls':[r['source_url'] for r in records if name in r.get('applicants',[])][:3]},
                'prediction':{'canonical':canonical},'double_review':False})
    from analytics.research_links import list_links
    # Freeze an explicit random sample, rather than simply reviewing highest scores.
    with repository.connection() as c:
        links=c.execute('SELECT l.*,a.public_id AS from_id,b.public_id AS to_id,a.title AS from_title,b.title AS to_title FROM record_relationships l JOIN records a ON a.id=l.from_id JOIN records b ON b.id=l.to_id').fetchall()
    for row in sorted(links,key=lambda l:hashed(seed,l['from_id']+l['to_id']))[:50]:
        tasks.append({'kind':'link','stratum':row['relation'],'weight':len(links)/min(50,len(links)),
            'input':{'from_id':row['from_id'],'to_id':row['to_id'],'from_title':row['from_title'],'to_title':row['to_title'],'evidence':row['evidence']},
            'prediction':{'relation':row['relation']},'double_review':False})
    linker_signature=hashlib.sha256((ROOT/'backend/app/analytics/research_links.py').read_bytes()).hexdigest()
    manifest['linker_signature']=linker_signature
    batch='review-'+hashed(seed,str(revision)+classifier_signature()+linker_signature)[:16]
    manifest['entity_sampling']='Frequency-stratified observed-name challenge set, not an unbiased entity-resolution recall estimate.'
    manifest['link_population']=len(links)
    with repository.connection() as c:
        if c.execute('SELECT 1 FROM quality_batches WHERE id=%s',(batch,)).fetchone():return batch
        c.execute('INSERT INTO quality_batches(id,revision,seed,manifest) VALUES(%s,%s,%s,%s)',(batch,revision,seed,Jsonb(manifest)))
        for i,t in enumerate(tasks):
            c.execute('INSERT INTO quality_tasks(id,batch_id,kind,input,prediction,stratum,weight,double_review) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
                (f'{batch}-{i:04d}',batch,t['kind'],Jsonb(t['input']),Jsonb(t['prediction']),t['stratum'],t['weight'],t['double_review']))
    return batch


def tasks_page(repository,batch=None,kind='classification',reviewer='',offset=0,limit=10):
    reviewer=reviewer.strip().casefold()
    with repository.connection() as c:
        if not batch:
            row=c.execute('SELECT id FROM quality_batches ORDER BY created_at DESC LIMIT 1').fetchone()
            if not row:return {'batch':None,'count':0,'results':[]}
            batch=row['id']
        rows=c.execute('SELECT t.id,t.kind,t.input,t.double_review,(SELECT count(*) FROM quality_reviews r WHERE r.task_id=t.id) AS reviews FROM quality_tasks t '
            'WHERE batch_id=%s AND kind=%s AND NOT EXISTS(SELECT 1 FROM quality_reviews r WHERE r.task_id=t.id AND r.reviewer=%s) ORDER BY t.id',(batch,kind,reviewer)).fetchall()
        # Prediction, stratum and weights deliberately omitted from blinded review UI.
        return {'batch':batch,'count':len(rows),'results':rows[offset:offset+limit]}


def submit(repository,task,reviewer,labels):
    reviewer=reviewer.strip().casefold()
    if len(reviewer)<2:raise ValueError('Reviewer name is required')
    with repository.connection() as c:
        row=c.execute('SELECT kind FROM quality_tasks WHERE id=%s',(task,)).fetchone()
        if not row:raise ValueError('Unknown review task')
        if row['kind']=='classification':
            if not isinstance(labels.get('relevant'),bool):raise ValueError('Relevance must be explicitly reviewed')
            for key,tax in [('mineral_ids','minerals'),('stage_ids','value_chain_stages')]:
                value=labels.get(key)
                if not isinstance(value,list) or any(not isinstance(v,str) or v not in {x['id'] for x in TAXONOMY[tax]} for v in value):raise ValueError('Invalid reviewed taxonomy labels')
        elif row['kind']=='organisation':
            if not isinstance(labels.get('canonical'),str) or not labels['canonical'].strip():raise ValueError('Enter the independently identified canonical organisation')
        elif not isinstance(labels.get('supported'),bool):raise ValueError('Explicit supported/not-supported decision required')
        if labels.get('adjudication'):
            prior=c.execute('SELECT reviewer FROM quality_reviews WHERE task_id=%s',(task,)).fetchall()
            if row['kind']!='classification' or len(prior)<2 or reviewer in {p['reviewer'] for p in prior} or len(labels.get('notes',''))<20:
                raise ValueError('Adjudication requires a third independent reviewer and an explanation of at least 20 characters')
        if c.execute('SELECT 1 FROM quality_reviews WHERE task_id=%s AND reviewer=%s',(task,reviewer)).fetchone():raise ValueError('This reviewer already submitted this immutable task')
        c.execute('INSERT INTO quality_reviews(task_id,reviewer,labels) VALUES(%s,%s,%s)',(task,reviewer,Jsonb(labels)))


def weighted_score(rows,key,labels):
    total=sum(r['weight'] for r in rows)
    accuracy=sum(r['weight']*(set(r['gold'][key])==set(r['prediction'][key])) for r in rows)/total if total else 0
    per_label={}
    for label in labels:
        tp=sum(r['weight'] for r in rows if label in r['gold'][key] and label in r['prediction'][key])
        fp=sum(r['weight'] for r in rows if label not in r['gold'][key] and label in r['prediction'][key])
        fn=sum(r['weight'] for r in rows if label in r['gold'][key] and label not in r['prediction'][key])
        per_label[label]={'f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
                          'reviewed_positives':sum(label in r['gold'][key] for r in rows)}
    exercised=[v['f1'] for v in per_label.values() if v['f1'] is not None]
    # Effective sample size documents unequal sampling weights; interval is approximate.
    neff=total**2/sum(r['weight']**2 for r in rows) if rows else 0
    if neff:
        z=1.96;denominator=1+z*z/neff
        center=(accuracy+z*z/(2*neff))/denominator
        half=z*math.sqrt(accuracy*(1-accuracy)/neff+z*z/(4*neff*neff))/denominator
        interval=[max(0,center-half),min(1,center+half)]
    else:interval=None
    return {'weighted_subset_accuracy':round(accuracy,4),'weighted_macro_f1':round(sum(exercised)/len(exercised),4) if exercised else 0,
            'effective_sample_size':round(neff,1),'approximate_weighted_wilson_95_interval':interval,'per_label':per_label}


def quality_status(repository,batch=None):
    with repository.connection() as c:
        row=c.execute('SELECT * FROM quality_batches '+('WHERE id=%s' if batch else 'ORDER BY created_at DESC LIMIT 1'),(batch,) if batch else ()).fetchone()
        if not row:return {'state':'not_sampled','validated':False,'message':'Create a frozen real-data review batch.'}
        tasks=c.execute('SELECT * FROM quality_tasks WHERE batch_id=%s ORDER BY id',(row['id'],)).fetchall()
        reviews=collections.defaultdict(list)
        for r in c.execute('SELECT r.* FROM quality_reviews r JOIN quality_tasks t ON t.id=r.task_id WHERE t.batch_id=%s ORDER BY created_at,reviewer',(row['id'],)):reviews[r['task_id']].append(r)
    usable=[];overlap=agree=disagreements=unresolved=0
    entity=[];links=[]
    for task in tasks:
        rs=reviews[task['id']]
        if not rs:continue
        if task['kind']=='classification':
            if task['double_review']:
                if len(rs)<2:continue
                overlap+=1
                a,b=rs[0]['labels'],rs[1]['labels']
                if a['relevant']!=b['relevant'] or set(a['mineral_ids'])!=set(b['mineral_ids']) or set(a['stage_ids'])!=set(b['stage_ids']):
                    disagreements+=1
                    adjudicated=next((v for v in rs[2:] if v['labels'].get('adjudication')),None)
                    if not adjudicated:unresolved+=1;continue
                    usable.append({**task,'gold':adjudicated['labels']});continue
                agree+=1
            usable.append({**task,'gold':rs[0]['labels']})
        elif task['kind']=='organisation':entity.append({**task,'gold':rs[0]['labels']})
        else:links.append({**task,'gold':rs[0]['labels']})
    mineral=weighted_score(usable,'mineral_ids',[x['id'] for x in TAXONOMY['minerals']])
    stage=weighted_score(usable,'stage_ids',[x['id'] for x in TAXONOMY['value_chain_stages']])
    full=all(reviews[t['id']] and (not t['double_review'] or len(reviews[t['id']])>=2) for t in tasks if t['kind']=='classification')
    label_coverage=all(v['reviewed_positives']>=5 for scores in (mineral,stage) for v in scores['per_label'].values())
    classification_pass=bool(row['manifest'].get('classifier_signature')==classifier_signature() and full and mineral['effective_sample_size']>=100 and stage['effective_sample_size']>=100 and len(usable)>=200 and overlap>=50 and agree/overlap>=.8 and not unresolved and label_coverage and mineral['weighted_subset_accuracy']>=.85 and stage['weighted_subset_accuracy']>=.85 and mineral['weighted_macro_f1']>=.75 and stage['weighted_macro_f1']>=.75)
    entity_hits=sum(normalize(t['gold']['canonical'])==normalize(t['prediction']['canonical']) for t in entity)
    entity_pass=all(reviews[t['id']] for t in tasks if t['kind']=='organisation') and len({t['prediction']['canonical'] for t in entity if t['stratum']=='top20'})>=20 and len(entity)>=50 and entity_hits/len(entity)>=.9 and all(normalize(t['gold']['canonical'])==normalize(t['prediction']['canonical']) for t in entity if t['stratum']=='top20')
    link_precision=sum(t['gold']['supported'] for t in links)/len(links) if links else None
    linker_current=row['manifest'].get('linker_signature')==hashlib.sha256((ROOT/'backend/app/analytics/research_links.py').read_bytes()).hexdigest()
    all_validated=bool(linker_current and classification_pass and entity_pass and len(links)>=50 and link_precision>=.9)
    return {'batch':row['id'],'revision':row['revision'],'manifest':row['manifest'],'state':'validated' if all_validated else 'review_pending_or_gate_unmet','validated':all_validated,'linker_signature_current':linker_current,
            'classification':{'reviewed':len(usable),'total':sum(t['kind']=='classification' for t in tasks),'independent_pairs':overlap,'agreement':agree/overlap if overlap else None,'disagreements':disagreements,'unresolved_disagreements':unresolved,'weighted_relevance':sum(r['weight']*r['gold']['relevant'] for r in usable)/sum(r['weight'] for r in usable) if usable else None,'passed':classification_pass,'mineral':mineral,'stage':stage},
            'organisation':{'reviewed':len(entity),'matched':entity_hits,'passed':bool(entity_pass),'note':'Observed-name challenge set; not population recall.'},
            'links':{'reviewed':len(links),'candidate_support_precision':link_precision,'note':'Reviewed evidence support; no claim of linkage recall or causal technology transfer.'}}
