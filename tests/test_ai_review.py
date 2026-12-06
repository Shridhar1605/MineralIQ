"""AI labels cannot satisfy independent human gates or leak into training."""
import copy
import json
import pytest
from quality.ai_review import digest,validate,duplicate_groups,import_assessments,status,create_run
from quality.training import promotion_checks
from classify.learned import LinearClassifier
from quality.review import create_batch,quality_status
from test_live_feed import pg,ipo_record

pytestmark=pytest.mark.live_feed


def assessment(task):
 return {'task_id':task['id'],'input_hash':task['input_hash'],'decision':'reviewed','labels':{'relevant':True,'mineral_ids':['LI'],'stage_ids':['extraction_refining']},'rationale':'The title explicitly describes lithium extraction.','evidence':[{'field':'title','quote':'lithium extraction'}]}


def test_ai_import_is_immutable_idempotent_and_not_human(pg):
 pg.ingest([ipo_record()],'ipo_journal','one',bootstrap=True);create_batch(pg)
 run=create_run(pg)
 with pg.connection() as c:task=c.execute("SELECT * FROM ai_review_tasks WHERE run_id=%s AND kind='classification' LIMIT 1",(run,)).fetchone()
 a=assessment(task)
 assert import_assessments(pg,run,[a])==1
 assert import_assessments(pg,run,[a])==0
 assert quality_status(pg)['classification']['reviewed']==0
 assert quality_status(pg)['validated'] is False
 assert sum(x['reviewed'] for x in status(pg)['counts'])==1
 changed=copy.deepcopy(a);changed['rationale']='A different explanation must never replace the original review.'
 with pytest.raises(ValueError,match='immutable'):import_assessments(pg,run,[changed])
 changed=copy.deepcopy(a);changed['input_hash']='stale'
 with pytest.raises(ValueError,match='hash'):import_assessments(pg,run,[changed])


def test_invalid_evidence_or_labels_are_rejected():
 task={'id':'t','kind':'classification','input':{'title':'lithium extraction'},'input_hash':'hash'};a=assessment(task)
 validate(task,a)
 a['evidence'][0]['quote']='invented evidence'
 with pytest.raises(ValueError,match='span'):validate(task,a)
 a=assessment(task);a['labels']['mineral_ids']=['FAKE']
 with pytest.raises(ValueError,match='labels'):validate(task,a)


def test_near_duplicate_groups_are_not_order_dependent():
 rows=[{'doc_id':'a','title':'Selective lithium brine membrane extraction recovery process'}, {'doc_id':'b','title':'Selective lithium brine membrane extraction recovery process improved'}, {'doc_id':'c','title':'Unrelated cobalt magnet material'}]
 groups=duplicate_groups(rows)
 assert groups==duplicate_groups(list(reversed(rows)))
 assert groups['a']==groups['b'] and groups['a']!=groups['c']


def test_promotion_cannot_hide_rare_labels_or_large_regressions():
 baseline={'coverage':1,'relevance_balanced_accuracy':.8,**{k:{'weighted_macro_f1':.5,'weighted_subset_accuracy':.6,'per_label':{'a':{'reviewed_positives':5}}} for k in ('mineral','stage')}}
 candidate=copy.deepcopy(baseline)
 for k in ('mineral','stage'):candidate[k]['weighted_macro_f1']=.6
 assert all(promotion_checks(baseline,candidate).values())
 candidate['stage']['per_label']['a']['reviewed_positives']=0
 assert not promotion_checks(baseline,candidate)['minimum_examples']
 candidate['mineral']['weighted_subset_accuracy']=.5
 assert not promotion_checks(baseline,candidate)['no_material_drop']


def test_linear_artifact_predicts_without_loading_training_libraries():
 a={'vocabulary':{'w:lithium':0},'idf':[1.0],'weights':[[5],[5],[5]],'bias':[0,0,0],'labels':['relevant','m:LI','s:materials'],'thresholds':{'relevant':.65,'m:LI':.65,'s:materials':.65}}
 p=LinearClassifier(a).predict('lithium')
 assert p['mineral_ids']==['LI'] and p['stage_ids']==['materials'] and p['relevance']=='in_scope'


def test_consistency_compares_semantics_and_requires_uncertain_rechecks():
 from quality.ai_review import conflict,consistency_readiness
 a={'decision':'reviewed','labels':{'mineral_ids':['NI','LI'],'stage_ids':['materials'],'relevant':True}}
 b=copy.deepcopy(a);b['labels']['mineral_ids'].reverse();b['labels']['relationship_type']='ancillary description'
 assert not conflict(a,b)
 b['labels']['stage_ids']=[]
 assert conflict(a,b)
 rows=[{'id':'a','assessment':{'decision':'insufficient_evidence'},'consistency':None}, {'id':'b','assessment':a,'consistency':b}]
 assert consistency_readiness(rows,{'consistency_sample':['b']})['missing']==['a']
 rows[0]['consistency']={'decision':'insufficient_evidence'}
 assert not consistency_readiness(rows,{'consistency_sample':['b']})['missing']


def test_import_rejects_invalid_types_without_internal_errors():
 task={'id':'t','kind':'classification','input':{'title':'lithium extraction'},'input_hash':'hash'}
 for value in ([{}],None,[['LI']]):
  a=assessment(task);a['labels']['mineral_ids']=value
  with pytest.raises(ValueError,match='labels'):validate(task,a)
 a=assessment(task);a['rationale']=None
 with pytest.raises(ValueError,match='decision'):validate(task,a)


def test_training_uses_separate_splits_excludes_conflicts_and_consumes_test_once(pg):
 from quality.training import train,activate
 from psycopg.types.json import Jsonb
 pg.ingest([ipo_record()],'ipo_journal','one',bootstrap=True);create_batch(pg);run=create_run(pg)
 with pg.connection() as c:
  frozen=c.execute('SELECT * FROM ai_review_tasks WHERE run_id=%s',(run,)).fetchall()
 for t in frozen:
  if t['kind']=='classification':a=assessment(t)
  else:a={'task_id':t['id'],'input_hash':t['input_hash'],'decision':'insufficient_evidence','labels':{},'rationale':'Frozen identity has no independent supporting details.','evidence':[{'field':'name','quote':t['input']['name']}]}
  import_assessments(pg,run,[a,{**a,'pass':'consistency'}])
 for split,n in [('train',101),('development',30)]:
  for index in range(n):
   inp={'doc_id':f'{split}-{index}','kind':'patent','title':f'{split} sample {index} lithium extraction','abstract':''}
   t={'id':f'{split}-{index}','input_hash':digest(inp),'kind':'classification','input':inp}
   with pg.connection() as c:c.execute('INSERT INTO ai_review_tasks(run_id,id,kind,split,input,input_hash) VALUES(%s,%s,%s,%s,%s,%s)',(run,t['id'],'classification',split,Jsonb(inp),t['input_hash']))
   a=assessment(t);import_assessments(pg,run,[a])
   if split=='train' and index==0:
    b=copy.deepcopy(a);b['pass']='consistency';b['labels']['stage_ids']=[];import_assessments(pg,run,[b])
 result=train(pg,run)
 assert result['training_records']==100 and result['development_records']==30 and result['evaluation_records']==1
 assert result['consistency_conflicts_excluded']==1
 assert not result['eligible'] and not result['checks']['minimum_examples']
 with pytest.raises(ValueError,match='already consumed'):train(pg,run)
 with pytest.raises(ValueError,match='promotion'):activate(pg,result['version'])
 assert quality_status(pg)['classification']['reviewed']==0


def test_activation_and_rollback_preserve_observations_and_alerts(pg):
 from quality.training import activate
 from quality.ai_review import ROOT
 from psycopg.types.json import Jsonb
 pg.ingest([ipo_record()],'ipo_journal','one',bootstrap=True);create_batch(pg);run=create_run(pg)
 original=pg.snapshot()[1][0];revision=pg.revision()
 artifact={'vocabulary':{'w:lithium':0},'idf':[1.0],'weights':[[0],[0]],'bias':[-20,20],'labels':['relevant','m:LI'],'thresholds':{'relevant':.65,'m:LI':.5},'feature_code_hash':digest((ROOT/'backend/app/classify/learned.py').read_text())}
 with pg.connection() as c:
  observations=c.execute('SELECT payload FROM source_observations').fetchall()
  alerts=c.execute('SELECT count(*) AS n FROM alert_events').fetchone()['n']
  # Controlled eligible fixture isolates deployment behavior from quality scoring.
  c.execute('INSERT INTO classifier_versions(id,run_id,artifact_hash,artifact,report) VALUES(%s,%s,%s,%s,%s)',('test-linear',run,digest(artifact),Jsonb(artifact),Jsonb({'eligible':True})))
 result=activate(pg,'test-linear')
 assert result['revision']>revision
 changed=pg.snapshot()[1][0]
 assert changed['doc_id']==original['doc_id'] and changed['mineral_ids']==[] and changed['relevance']=='out_of_scope'
 with pg.connection() as c:
  assert c.execute('SELECT payload FROM source_observations').fetchall()==observations
  assert c.execute('SELECT count(*) AS n FROM alert_events').fetchone()['n']==alerts
 activate(pg,rollback=True)
 restored=pg.snapshot()[1][0]
 assert restored['mineral_ids']==original['mineral_ids'] and 'classifier_version' not in restored
 assert pg.revision()>result['revision']


def provisional_fixture(pg):
 from psycopg.types.json import Jsonb
 from quality.ai_review import ROOT
 pg.ingest([ipo_record()],'ipo_journal','one',bootstrap=True);create_batch(pg);run=create_run(pg)
 artifact={'vocabulary':{'w:lithium':0},'idf':[1.0],'weights':[[0],[0],[0]],'bias':[20,20,20],'labels':['relevant','m:LI','s:materials'],'thresholds':{'relevant':.65,'m:LI':.5,'s:materials':.5},'feature_code_hash':digest((ROOT/'backend/app/classify/learned.py').read_text())}
 report={'eligible':False,'checks':{'macro_f1_gain':False,'relevance_not_worse':False,'processing_speed':True}}
 with pg.connection() as c:c.execute('INSERT INTO classifier_versions(id,run_id,artifact_hash,artifact,report) VALUES(%s,%s,%s,%s,%s)',('provisional',run,digest(artifact),Jsonb(artifact),Jsonb(report)))
 verification={'artifact_hash':digest(artifact),'checks':{'backend':True,'browser':True,'rollback':True}}
 return artifact,report,verification


def test_provisional_exception_preserves_report_refreshes_cache_and_future_ingest(pg):
 from quality.training import activate
 from storage.snapshot import SnapshotCache
 artifact,report,verification=provisional_fixture(pg)
 cache=SnapshotCache(pg);old=cache.get()
 with pytest.raises(ValueError,match='promotion'):activate(pg,'provisional')
 with pytest.raises(ValueError,match='reason'):activate(pg,'provisional',provisional=True)
 with pytest.raises(ValueError,match='verification'):activate(pg,'provisional',provisional=True,reason='User accepts a provisional local model')
 result=activate(pg,'provisional',provisional=True,reason='User accepts a provisional local model',verification=verification)
 new=cache.get()
 assert new.revision==result['revision'] and old.revision<new.revision
 assert new.workspace.coverage['classifier']['status']=='provisional'
 assert new.analytics.classifier['deployment']['failed_checks']==['macro_f1_gain','relevance_not_worse']
 with pg.connection() as c:assert c.execute("SELECT report FROM classifier_versions WHERE id='provisional'").fetchone()['report']==report
 pg.ingest([ipo_record('202511000002')],'ipo_journal','future',bootstrap=True)
 assert all(r['classifier_version']=='provisional' for r in pg.snapshot()[1])
 activate(pg,rollback=True)
 assert cache.get().workspace.coverage['classifier']['status']=='baseline'
 # An earlier user-authorised provisional deployment is a valid rollback target.
 activate(pg,'provisional',rollback=True)
 assert cache.get().workspace.coverage['classifier']['status']=='provisional'


def test_failed_link_commit_rolls_back_model_records_revision_and_deployment(pg,monkeypatch):
 from quality.training import activate
 import analytics.research_links as links
 _,_,verification=provisional_fixture(pg)
 revision,records,aliases=pg.snapshot()
 with pg.connection() as c:observations=c.execute('SELECT payload FROM source_observations').fetchall()
 def fail(*args):raise RuntimeError('Injected relationship persistence failure')
 monkeypatch.setattr(links,'write_links',fail)
 with pytest.raises(RuntimeError,match='Injected'):activate(pg,'provisional',provisional=True,reason='User accepts a provisional local model',verification=verification)
 assert pg.snapshot()==(revision,records,aliases)
 with pg.connection() as c:
  assert c.execute('SELECT version FROM active_classifier').fetchone()['version'] is None
  assert c.execute('SELECT count(*) AS n FROM classifier_deployments').fetchone()['n']==0
  assert c.execute('SELECT payload FROM source_observations').fetchall()==observations
  assert c.execute('SELECT count(*) AS n FROM alert_events').fetchone()['n']==0


def test_provisional_cannot_waive_integrity_or_speed(pg):
 from quality.training import activate
 from psycopg.types.json import Jsonb
 artifact,report,verification=provisional_fixture(pg)
 def attempt():return activate(pg,'provisional',provisional=True,reason='User accepts a provisional local model',verification=verification)
 with pg.connection() as c:c.execute("UPDATE classifier_versions SET artifact_hash='tampered' WHERE id='provisional'")
 with pytest.raises(ValueError,match='integrity'):attempt()
 with pg.connection() as c:c.execute("UPDATE classifier_versions SET artifact_hash=%s,report=%s WHERE id='provisional'",(digest(artifact),Jsonb({**report,'checks':{**report['checks'],'processing_speed':False}})))
 with pytest.raises(ValueError,match='speed'):attempt()
 artifact['feature_code_hash']='incompatible'
 with pg.connection() as c:c.execute("UPDATE classifier_versions SET artifact=%s,artifact_hash=%s WHERE id='provisional'",(Jsonb(artifact),digest(artifact)))
 with pytest.raises(ValueError,match='Inference code'):attempt()


def test_completed_research_windows_refresh_cached_coverage_without_records(pg):
 from storage.snapshot import SnapshotCache
 from ingest.live import checkpoint
 cache=SnapshotCache(pg);old=cache.get()
 checkpoint(pg,'openalex','completed-query-window')
 assert cache.get().revision>old.revision
