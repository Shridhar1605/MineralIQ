"""Exploratory training/development benchmark. Never reads either evaluation set."""
import argparse
import json
import os
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend/app'))
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score,balanced_accuracy_score,precision_score,recall_score
from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfTransformer
from quality.ai_review import conflict,digest,validate
from classify.learned import features,text_of,from_json
from inference.provider import HTTPProvider
from storage.postgres import PostgresRepository
from analytics.workspace import TAXONOMY


def load_reviewed(repo):
    with repo.connection() as c:
        active=c.execute('SELECT v.run_id,v.artifact FROM active_classifier a JOIN classifier_versions v ON v.id=a.version').fetchone()
        if not active:raise ValueError('An active baseline is required')
        rows=c.execute("""SELECT t.*,a.assessment,b.assessment AS consistency FROM ai_review_tasks t
          JOIN ai_assessments a ON a.run_id=t.run_id AND a.task_id=t.id AND a.pass='primary'
          LEFT JOIN ai_assessments b ON b.run_id=t.run_id AND b.task_id=t.id AND b.pass='consistency'
          WHERE t.run_id=%s AND t.kind='classification' AND t.split IN ('train','development') ORDER BY t.id""",(active['run_id'],)).fetchall()
    rows=[r for r in rows if r['assessment']['decision']=='reviewed' and not conflict(r['assessment'],r['consistency'])]
    return active,rows


def new_training_rows():
    base=ROOT/'data/ai_review'
    inputs=json.loads((base/'v2b-training-inputs.json').read_text())
    assessments=json.loads((base/'v2b-training-assessments.json').read_text())
    repeats=json.loads((base/'v2b-training-consistency.json').read_text())
    tasks={t['task_id']:t for t in inputs};primary={a['task_id']:a for a in assessments};repeat={a['task_id']:a for a in repeats}
    if len(tasks)!=400 or len(primary)!=400 or len(assessments)!=400 or set(tasks)!=set(primary):raise ValueError('Complete, unique 400-record training review is required')
    import hashlib,math
    sample={t['task_id'] for t in sorted(inputs,key=lambda t:hashlib.sha256(t['task_id'].encode()).hexdigest())[:math.ceil(len(inputs)*.1)]}
    required=sample|{a['task_id'] for a in assessments if a['decision']=='insufficient_evidence'}
    if not required<=set(repeat) or len(repeat)!=len(repeats):raise ValueError('Missing or duplicate consistency reviews')
    output=[]
    for key,t in tasks.items():
        task={'kind':'classification','input_hash':t['input_hash'],'input':t['input']}
        validate(task,primary[key])
        if key in repeat:validate(task,repeat[key])
        if primary[key]['decision']=='reviewed' and not conflict(primary[key],repeat.get(key)):
            output.append({'id':key,'split':'train','input':t['input'],'input_hash':t['input_hash'],'assessment':primary[key],'weight':1})
    return output


def encode(rows,encoder):
    model_revs={'minilm':'1110a243fdf4706b3f48f1d95db1a4f5529b4d41','mpnet':'e8c3b32edf5434bc2275fc9bab85f82640a19130'}
    endpoint=os.getenv('MINERALIQ_BENCHMARK_ENDPOINT','http://127.0.0.1:8010')
    provider=HTTPProvider(endpoint,os.getenv('MINERALIQ_INFERENCE_TOKEN',''),timeout=180)
    key=digest({'encoder':encoder,'revision':model_revs[encoder], 'inputs':[r['input_hash'] for r in rows], 'windows':'half-overlap-v1'})
    path=ROOT/'data/ai_review'/f'development-embeddings-{key[:20]}.npz'
    if path.exists():
        saved=np.load(path);return saved['vectors'],(int(saved['truncated']) if int(saved['truncated'])>=0 else None) if 'truncated' in saved else None
    # Reuse only embeddings with the same encoder, window policy and input hash.
    existing={};old_rows=[r for r in rows if not str(r['id']).startswith('training-')]
    old_key=digest({'encoder':encoder,'revision':model_revs[encoder], 'inputs':[r['input_hash'] for r in old_rows], 'windows':'half-overlap-v1'})
    old_path=ROOT/'data/ai_review'/f'development-embeddings-{old_key[:20]}.npz'
    truncated=0
    if len(old_rows)!=len(rows) and old_path.exists():
        previous=np.load(old_path)
        existing={r['input_hash']:v for r,v in zip(old_rows,previous['vectors'])}
        truncated=int(previous['truncated']) if 'truncated' in previous else -1
    # Persist each completed batch so interruption or an inference outage does not
    # discard expensive server-side work. The key includes model and input hashes.
    partial=path.with_name(path.stem+'-partial.npz')
    if partial.exists():
        with np.load(partial, allow_pickle=False) as saved:
            existing.update(zip(saved['hashes'].tolist(), saved['vectors']))
            truncated=int(saved['truncated'])
    missing=[r for r in rows if r['input_hash'] not in existing]
    for i in range(0,len(missing),16):
        batch=missing[i:i+16]
        response=provider.call('encode',{'encoder':encoder,'texts':[text_of(r['input']) for r in batch]})
        if response['revision']!=model_revs[encoder] or len(response['vectors'])!=len(batch):raise ValueError('Encoder response mismatch')
        if truncated >= 0:truncated+=sum(response['truncated'])
        existing.update((r['input_hash'],v) for r,v in zip(batch,response['vectors']))
        temporary=partial.with_name(partial.name+'.tmp')
        with temporary.open('wb') as checkpoint:
            np.savez_compressed(checkpoint,hashes=np.array(list(existing)),vectors=np.array(list(existing.values()),dtype=np.float32),truncated=truncated)
        os.replace(temporary,partial)
        print(f'{encoder}: encoded {min(i+16,len(missing))}/{len(missing)} new records',flush=True)
    matrix=np.array([existing[r['input_hash']] for r in rows],dtype=np.float32);np.savez_compressed(path,vectors=matrix,truncated=truncated)
    return matrix,truncated if truncated>=0 else None


def run(encoder, include_new_training=False):
    repo=PostgresRepository();active,rows=load_reviewed(repo)
    training=[r for r in rows if r['split']=='train']
    if include_new_training:training.extend(new_training_rows())
    development=sorted([r for r in rows if r['split']=='development'],key=lambda r:digest(r['input_hash']))
    if len(training)<100 or len(development)<40:raise ValueError('Insufficient decisive training/development examples')
    tune=development[:len(development)//2];validation=development[len(development)//2:]
    ordered=training+tune+validation;texts=[text_of(r['input']) for r in ordered]
    start=time.monotonic();truncated=0
    if encoder == 'deberta':
        dev=tune+validation
        provider=HTTPProvider(os.getenv('MINERALIQ_BENCHMARK_ENDPOINT','http://127.0.0.1:8010'),os.getenv('MINERALIQ_INFERENCE_TOKEN',''),timeout=180)
        scores=[];truncated=0
        for i in range(0,len(dev),8):
            response=provider.call('zero-shot',{'texts':[text_of(r['input']) for r in dev[i:i+8]]})
            if response['revision']!='bddf8c5411c34ac3565e16e04384fd68b2618dda':raise ValueError('Model revision mismatch')
            scores.extend(response['scores']);truncated+=sum(response['truncated'])
            print(f'deberta: scored {len(scores)}/{len(dev)}',flush=True)
        labels=list(scores[0]);metrics={};thresholds={};m=len(tune)
        for label in labels:
            def target(row):
                a=row['assessment']['labels'];return int(a['relevant'] if label=='relevant' else label[2:] in a['mineral_ids' if label.startswith('m:') else 'stage_ids'])
            y=np.array([target(r) for r in tune]);values=np.array([r[label] for r in scores[:m]])
            threshold=max((.35,.5,.65),key=lambda t:(f1_score(y,values>=t,zero_division=0),-abs(t-.5)))
            actual=np.array([target(r) for r in validation]);pred=np.array([r[label] for r in scores[m:]])>=threshold
            metrics[label]={'f1':round(float(f1_score(actual,pred,zero_division=0)),4),'precision':round(float(precision_score(actual,pred,zero_division=0)),4),'recall':round(float(recall_score(actual,pred,zero_division=0)),4),'positives':int(actual.sum())}
            if label=='relevant' and len(set(actual))==2:metrics[label]['balanced_accuracy']=round(float(balanced_accuracy_score(actual,pred)),4)
            thresholds[label]=threshold
        report={'purpose':'exploratory development-only; not promotion or independent accuracy','encoder':encoder,'train_count':0,'tune_count':m,'development_holdout_count':len(validation),'labels':metrics,'thresholds':thresholds,'truncated':truncated,'seconds':round(time.monotonic()-start,2),'previous_evaluation_read':False,'fresh_evaluation_read':False}
        path=ROOT/'data/ai_review/development-benchmark-deberta.json';path.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));return
    if encoder=='tfidf':
        counts=[features(text) for text in texts];vec=DictVectorizer();matrix=vec.fit_transform(counts[:len(training)])
        tfidf=TfidfTransformer(sublinear_tf=True);xtrain=tfidf.fit_transform(matrix)
        xdev=tfidf.transform(vec.transform(counts[len(training):]));from scipy.sparse import vstack;x=vstack([xtrain,xdev]).tocsr()
    else:x,truncated=encode(ordered,encoder)
    n=len(training);m=len(tune);xt=x[:n];xv=x[n:n+m];xhold=x[n+m:]
    labels=['relevant']+['m:'+r['id'] for r in TAXONOMY['minerals']]+['s:'+r['id'] for r in TAXONOMY['value_chain_stages']]
    def target(row,label):
        a=row['assessment']['labels'];return int(a['relevant'] if label=='relevant' else label[2:] in a['mineral_ids' if label.startswith('m:') else 'stage_ids'])
    heads={};thresholds={};metrics={}
    for label in labels:
        y=np.array([target(r,label) for r in training]);truth=np.array([target(r,label) for r in tune])
        if len(set(y))<2:continue
        options=[]
        for c in (.5,1.,2.):
            model=LogisticRegression(C=c,class_weight='balanced',solver='liblinear',max_iter=500,random_state=42).fit(xt,y)
            scores=model.predict_proba(xv)[:,1]
            for threshold in (.35,.5,.65):
                options.append((f1_score(truth,scores>=threshold,zero_division=0),-abs(threshold-.5),-c,model,threshold))
        chosen=max(options,key=lambda x:x[:3]);heads[label]=chosen[3];thresholds[label]=chosen[4]
        actual=np.array([target(r,label) for r in validation]);prediction=heads[label].predict_proba(xhold)[:,1]>=thresholds[label]
        metrics[label]={'f1':round(float(f1_score(actual,prediction,zero_division=0)),4),'precision':round(float(precision_score(actual,prediction,zero_division=0)),4),'recall':round(float(recall_score(actual,prediction,zero_division=0)),4),'positives':int(actual.sum())}
        if label=='relevant' and len(set(actual))==2:metrics[label]['balanced_accuracy']=round(float(balanced_accuracy_score(actual,prediction)),4)
    report={'purpose':'exploratory development-only; not promotion or independent accuracy','encoder':encoder,'train_count':n,'tune_count':m,'development_holdout_count':len(validation),'labels':metrics,'thresholds':thresholds,'truncated':truncated,'seconds':round(time.monotonic()-start,2),'previous_evaluation_read':False,'fresh_evaluation_read':False}
    path=ROOT/'data/ai_review'/f'development-benchmark-{encoder}{"-v2-training" if include_new_training else ""}.json';path.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--encoder',choices=['tfidf','minilm','mpnet','deberta'],required=True);p.add_argument('--include-new-training',action='store_true');args=p.parse_args();run(args.encoder,args.include_new_training)
