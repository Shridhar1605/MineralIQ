"""Development-only tuning and one-time frozen AI-reference evaluation."""
import collections
import json
import math
from psycopg.types.json import Jsonb
from quality.ai_review import digest,latest_run,conflict,consistency_readiness
from quality.review import weighted_score
from classify.learned import features,text_of,LinearClassifier,enrich_with
from analytics.workspace import TAXONOMY,ROOT
from classify.lexicon import LexiconClassifier


def assessment_rows(repository,run):
    with repository.connection() as c:
        rows=c.execute("SELECT t.*,a.assessment,b.assessment AS consistency FROM ai_review_tasks t LEFT JOIN ai_assessments a ON a.run_id=t.run_id AND a.task_id=t.id AND a.pass='primary' LEFT JOIN ai_assessments b ON b.run_id=t.run_id AND b.task_id=t.id AND b.pass='consistency' WHERE t.run_id=%s AND t.kind='classification' ORDER BY t.id",(run,)).fetchall()
    for row in rows:
        if conflict(row['assessment'],row['consistency']):
            row['assessment']={**row['assessment'],'decision':'insufficient_evidence','consistency_conflict':True}
    return rows


def score(rows,predict):
    usable=[];relevance=[]
    for r in rows:
        a=r['assessment']
        if not a or a['decision']!='reviewed':continue
        gold=a['labels'];p=predict(r['input'])
        usable.append({**r,'gold':gold,'prediction':p})
        relevance.append((gold['relevant'],None if p.get('relevance')=='uncertain' else p.get('relevance')=='in_scope' if 'relevance' in p else bool(p['mineral_ids']),r['weight']))
    rates=[]
    for cls in (False,True):
        group=[(p,w) for g,p,w in relevance if g==cls]
        rates.append(sum((p==cls)*w for p,w in group)/sum(w for _,w in group) if group else 0)
    return {'reviewed':len(usable),'coverage':len(usable)/len(rows) if rows else 0,
            'mineral':weighted_score(usable,'mineral_ids',[x['id'] for x in TAXONOMY['minerals']]),
            'stage':weighted_score(usable,'stage_ids',[x['id'] for x in TAXONOMY['value_chain_stages']]),
            'relevance_balanced_accuracy':sum(rates)/2,
            'prediction_coverage':sum(p is not None for _,p,_ in relevance)/len(relevance) if relevance else 0,
            'abstentions':sum(p is None for _,p,_ in relevance)}


def promotion_checks(baseline,candidate):
    checks={'decisive_coverage':candidate['coverage']>=.8,'minimum_examples':all(x['reviewed_positives']>=5 for k in ('mineral','stage') for x in candidate[k]['per_label'].values()),
            'macro_f1_gain':sum(candidate[k]['weighted_macro_f1']-baseline[k]['weighted_macro_f1'] for k in ('mineral','stage'))/2>=.03-1e-8,
            'no_material_drop':all(candidate[k][metric]>=baseline[k][metric]-.02-1e-8 for k in ('mineral','stage') for metric in ('weighted_macro_f1','weighted_subset_accuracy')),
            'relevance_not_worse':candidate['relevance_balanced_accuracy']>=baseline['relevance_balanced_accuracy']}
    return checks


def train(repository,run=None):
    import numpy as np
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.feature_extraction.text import TfidfTransformer
    from sklearn.linear_model import LogisticRegression
    with repository.connection() as c:
        current=latest_run(c,run)
        if not current:raise ValueError('No AI run')
        run=current['id']
        if c.execute('SELECT 1 FROM classifier_versions WHERE run_id=%s',(run,)).fetchone():raise ValueError('Final evaluation already consumed; create a new reserved test set before tuning again')
        reviews=c.execute("SELECT t.id,a.assessment,b.assessment AS consistency FROM ai_review_tasks t LEFT JOIN ai_assessments a ON a.run_id=t.run_id AND a.task_id=t.id AND a.pass='primary' LEFT JOIN ai_assessments b ON b.run_id=t.run_id AND b.task_id=t.id AND b.pass='consistency' WHERE t.run_id=%s ORDER BY t.id",(run,)).fetchall()
    if any(not r['assessment'] for r in reviews):raise ValueError('Review all tasks before training')
    readiness=consistency_readiness(reviews,current['manifest'])
    if readiness['missing']:raise ValueError('Finish the deterministic sample and all uncertain consistency checks before training')
    rows=assessment_rows(repository,run)
    if any(not r['assessment'] for r in rows):raise ValueError('Review all classification tasks, including uncertain cases, before training')
    decisive=lambda r:r['assessment']['decision']=='reviewed'
    training=[r for r in rows if r['split']=='train' and decisive(r)]
    development=[r for r in rows if r['split']=='development' and decisive(r)]
    evaluation=[r for r in rows if r['split']=='evaluation']
    if len(training)<100 or len(development)<30:raise ValueError('Need at least 100 decisive training and 30 decisive development records')
    groups=current['manifest'].get('record_groups',{})
    sets={s:{groups.get(r['input']['doc_id'],r['input']['doc_id']) for r in rows if r['split']==s} for s in ('train','development','evaluation')}
    if any(sets[a]&sets[b] for a,b in [('train','development'),('train','evaluation'),('development','evaluation')]):raise ValueError('Split overlap')
    labels=['relevant']+['m:'+x['id'] for x in TAXONOMY['minerals']]+['s:'+x['id'] for x in TAXONOMY['value_chain_stages']]
    def target(r,label):
        gold=r['assessment']['labels']
        return int(gold['relevant'] if label=='relevant' else label[2:] in gold['mineral_ids' if label.startswith('m:') else 'stage_ids'])
    raw=[features(text_of(r['input'])) for r in training]
    freq=collections.Counter(k for counts in raw for k in counts)
    vocabulary={k:i for i,k in enumerate(sorted(freq,key=lambda k:(-freq[k],k))[:40000])}
    vector=DictVectorizer();vector.vocabulary_=vocabulary;vector.feature_names_=list(vocabulary)
    matrix=vector.transform(raw)
    tfidf=TfidfTransformer(sublinear_tf=True);matrix=tfidf.fit_transform(matrix)
    dev=tfidf.transform(vector.transform([features(text_of(r['input'])) for r in development]))
    weights=[];bias=[];thresholds={};selected={}
    for label in labels:
        y=np.array([target(r,label) for r in training]);truth=np.array([target(r,label) for r in development])
        best=None
        for reg in (.5,1.,2.):
            if len(set(y))<2:
                coeff=np.zeros(matrix.shape[1]);intercept=20. if y[0] else -20.;prob=np.full(len(development),float(y[0]))
            else:
                fitted=LogisticRegression(C=reg,class_weight='balanced',solver='liblinear',random_state=42,max_iter=500).fit(matrix,y)
                coeff=fitted.coef_[0];intercept=float(fitted.intercept_[0]);prob=fitted.predict_proba(dev)[:,1]
            for threshold in ([.65] if label=='relevant' else [.35,.5,.65]):
                predicted=prob>=threshold;tp=sum(predicted & (truth==1));fp=sum(predicted & (truth==0));fn=sum(~predicted & (truth==1))
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else float(np.mean(predicted==truth))
                key=(float(f1),-abs(threshold-.5),-reg)
                if best is None or key>best[0]:best=(key,coeff.tolist(),intercept,threshold,reg)
        _,coef,intercept,threshold,reg=best;weights.append(coef);bias.append(intercept);thresholds[label]=threshold;selected[label]={'C':reg,'threshold':threshold}
    artifact={'format':'linear-tfidf-v1','vocabulary':vocabulary,'idf':tfidf.idf_.tolist(),'weights':weights,'bias':bias,'labels':labels,'thresholds':thresholds,'feature_code_hash':digest((ROOT/'backend/app/classify/learned.py').read_text())}
    model=LinearClassifier(artifact);lexicon=LexiconClassifier(ROOT/'taxonomy/taxonomy_v1.json')
    baseline=score(evaluation,lambda r:lexicon.predict(r.get('title'),r.get('abstract')))
    candidate=score(evaluation,lambda r:model.predict(r.get('title'),r.get('abstract')))
    checks=promotion_checks(baseline,candidate)
    import time
    sample=[r['input'] for r in evaluation[:50]]
    before=time.monotonic()
    for r in sample:model.predict(r.get('title'),r.get('abstract'))
    elapsed=(time.monotonic()-before)/max(1,len(sample))
    checks['processing_speed']=elapsed<.05
    report={'origin':'AI-reference agreement; not expert-validated accuracy','run':run,'model':current['model'],'effort':current['effort'],
            'training_records':len(training),'development_records':len(development),'evaluation_records':len(evaluation),
            'baseline':baseline,'candidate':candidate,'checks':checks,'eligible':all(checks.values()),'seconds_per_record':elapsed,
            'selected_parameters':selected,'input_hashes':{r['id']:r['input_hash'] for r in rows},'training_assessment_hash':digest([{'primary':r['assessment'],'consistency':r['consistency']} for r in training]),
            'consistency_conflicts_excluded':sum(bool(r['assessment'].get('consistency_conflict')) for r in rows),
            'consistency_checks':readiness,'assessment_history_hash':digest(reviews),
            'error_examples':[{'id':r['input']['doc_id'],'title':r['input'].get('title'),'reference':r['assessment']['labels'],'candidate':model.predict(r['input'].get('title'),r['input'].get('abstract'))} for r in evaluation if decisive(r) and any(set(model.predict(r['input'].get('title'),r['input'].get('abstract'))[k])!=set(r['assessment']['labels'][k]) for k in ('mineral_ids','stage_ids'))][:20],
            'uncertain_records':sum(not decisive(r) for r in rows),'taxonomy_version':TAXONOMY['version']}
    version='linear-'+digest({'artifact':artifact,'report':report})[:16]
    with repository.connection() as c:
        c.execute('INSERT INTO classifier_versions(id,run_id,artifact_hash,artifact,report) VALUES(%s,%s,%s,%s,%s)',(version,run,digest(artifact),Jsonb(artifact),Jsonb(report)))
    return {'version':version,**report}


def activate(repository,version=None,rollback=False,*,provisional=False,reason=None,verification=None):
    from classify.learned import from_json
    from storage.postgres import LOCK,merge_observations
    from analytics.research_links import derive_links,write_links
    if provisional and (rollback or not isinstance(reason,str) or len(reason.strip())<15):raise ValueError('Provisional activation needs an explained exception reason')
    # Feed lock keeps ingestion from changing staged source inputs.
    with repository.feed_lock():
        with repository.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,))
            prior=c.execute('SELECT version FROM active_classifier FOR UPDATE').fetchone()['version']
            selected=None
            mode='standard' if version else 'baseline'
            failed=[]
            if version:
                selected=c.execute('SELECT * FROM classifier_versions WHERE id=%s',(version,)).fetchone()
                if not selected or (not rollback and not provisional and not selected['report']['eligible']):raise ValueError('Classifier has not passed promotion checks')
                history=c.execute('SELECT * FROM classifier_deployments WHERE version=%s ORDER BY id DESC LIMIT 1',(version,)).fetchone()
                if rollback and not history:raise ValueError('Rollback requires a previously deployed classifier')
                if digest(selected['artifact'])!=selected['artifact_hash']:raise ValueError('Artifact integrity check failed')
                if selected['artifact'].get('feature_code_hash')!=digest((ROOT/'backend/app/classify/learned.py').read_text()):raise ValueError('Inference code changed; evaluate a compatible candidate first')
                failed=[k for k,v in selected['report'].get('checks',{}).items() if not v]
                if provisional:
                    if selected['report'].get('checks',{}).get('processing_speed') is not True:raise ValueError('Processing speed cannot be waived')
                    if not verification or verification.get('artifact_hash')!=selected['artifact_hash'] or not all(verification.get('checks',{}).get(k) is True for k in ('backend','browser','rollback')):raise ValueError('Passing engineering verification tied to this artifact is required')
                    mode='provisional'
                elif rollback:
                    mode=history['activation_mode'];reason=history['reason'];verification=history['verification']
            elif not rollback:raise ValueError('Specify a classifier version')
            if prior==version:return {'version':version,'changed':0}
            model=from_json(json.dumps(selected['artifact'],sort_keys=True)) if selected else None
            rows=c.execute('SELECT id,public_id FROM records ORDER BY public_id').fetchall()
            observations=collections.defaultdict(list)
            for o in c.execute('SELECT record_id,payload FROM source_observations ORDER BY record_id,source_id,source_url'):
                observations[o['record_id']].append(o['payload'])
            staged=[];updates=[]
            for row in rows:
                if not observations[row['id']]:raise ValueError('Record has no retained source observations')
                record=merge_observations(observations[row['id']],row['public_id'])
                if model:record=enrich_with(model,record,version)
                staged.append(record)
                updates.append((Jsonb(record),record.get('mineral_ids',[]),record.get('stage_ids',[]),record.get('process_family_ids',[]),row['id']))
            links=derive_links(staged)
            with c.cursor() as cursor:cursor.executemany('UPDATE records SET payload=%s,mineral_ids=%s,stage_ids=%s,process_family_ids=%s WHERE id=%s',updates)
            c.execute('UPDATE active_classifier SET version=%s',(version,))
            revision=c.execute('UPDATE feed_revision SET revision=revision+1 RETURNING revision').fetchone()['revision']
            write_links(c,links,revision)
            c.execute('INSERT INTO classifier_deployments(version,revision,previous_version,action,activation_mode,reason,failed_checks,verification) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',(version,revision,prior,'rollback' if rollback else 'activate',mode,reason,Jsonb(failed),Jsonb(verification or {})))
    return {'version':version,'changed':len(rows),'revision':revision,'links':len(links),'activation_mode':mode}
