"""Hand-checked period coverage, share comparisons and exact evidence filters."""
import datetime as dt
import hashlib
import pytest
from analytics.periods import PeriodAnalytics,MINERALS,terms
from search.index import SearchIndex

TODAY=dt.date(2026,10,23)


def checkpoints(start='2026-09-01',end='2026-09-30',minerals=MINERALS):
 return [{'partition_key':f'history-monthly-v1:2026-10-19:{m}:{hashlib.sha256(q.encode()).hexdigest()[:10]}:{start}:{end}','metadata':{}} for m,ts in terms().items() if m in minerals for q in [' OR '.join('"'+t+'"' for t in ts)]]


def rec(i,kind='publication',month='2026-09',mineral='LI',stage='materials',relevance='in_scope'):
 return {'doc_id':str(i),'title':f'Evidence {i}','kind':kind,'publication_date':month+'-10','mineral_ids':[mineral],'stage_ids':[stage],'relevance':relevance,'orgs':['Research institute'],'applicants':[]}


def test_completed_current_vocab_windows_not_observations_establish_coverage():
 records=[rec('p','patent'),rec('r')]
 p=PeriodAnalytics(records,1,checkpoints(minerals=['LI']))
 d=p.get('trends',today=TODAY)
 september=next(r for r in d['series'] if r['month']=='2026-09')
 assert september['research']==1 and september['research_coverage']['status']=='partial' and not september['comparable']
 wrong=checkpoints();wrong[0]['partition_key']=wrong[0]['partition_key'].replace(':LI:',':OBSOLETE:')
 assert not PeriodAnalytics(records,1,wrong).get('gaps',today=TODAY)['effective_months']
 assert PeriodAnalytics(records,1,checkpoints()).get('gaps',today=TODAY)['effective_months']==['2026-09']


def test_split_intervals_must_cover_every_day_and_current_month_stays_partial():
 full=checkpoints(end='2026-09-15')+checkpoints(start='2026-09-16')+checkpoints('2026-10-01','2026-10-23')
 p=PeriodAnalytics([rec('p','patent'),rec('oct','patent','2026-10')],checkpoints=full)
 assert p.research_period(dt.date(2026,9,1),dt.date(2026,9,30))['status']=='complete'
 d=p.get('trends',today=TODAY)
 assert d['series'][-1]['research_coverage']['status']=='partial' and not d['series'][-1]['comparable']
 assert not p.get('gaps',dt.date(2026,9,2),dt.date(2026,9,30),today=TODAY)['effective_months']
 missing=checkpoints(end='2026-09-14')+checkpoints(start='2026-09-16')
 assert PeriodAnalytics([],checkpoints=missing).research_period(dt.date(2026,9,1),dt.date(2026,9,30))['status']=='partial'


def test_share_ranking_hand_calculation_and_exact_evidence_pagination():
 records=[rec('p'+str(i),'patent',mineral='LI' if i<5 else 'NI') for i in range(20)]+[rec('r'+str(i),mineral='LI' if i<10 else 'NI') for i in range(20)]
 records+=[rec('partial',month='2026-08'),rec('unknown',relevance=None),rec('uncertain',relevance='uncertain'),rec('outside',relevance='out_of_scope')]
 no_date=rec('undated');no_date['publication_date']=None;records.append(no_date)
 records.append({'doc_id':'project','kind':'rd','publication_date':None})
 p=PeriodAnalytics(records,4,checkpoints())
 d=p.get('gaps',today=TODAY)
 assert d['totals']=={'patents':20,'research':20} and len(d['cells'])==30
 assert len(d['candidates'])==1
 c=d['candidates'][0]
 assert c['mineral']=='LI' and c['patent_share']==.25 and c['research_share']==.5 and c['difference_pp']==25
 assert len(c['evidence']['research'])==5 and len(c['evidence']['patents'])==5
 filters={**c['search_filters'],'publication_months':set(c['search_filters']['publication_months'].split(','))}
 index=SearchIndex(records)
 first=index.search('',kind='publication',limit=5,**filters);second=index.search('',kind='publication',offset=5,limit=5,**filters)
 assert first['count']==10 and {r['id'] for r in first['results']}.isdisjoint({r['id'] for r in second['results']})
 assert len({r['id'] for r in first['results']+second['results']})==10
 u=p.get('gaps',relevance='include_uncertain',today=TODAY)
 assert u['totals']['research']==21
 assert d['excluded_records']['missing_publication_date']==1 and d['excluded_records']['projects_outside_comparison']==1
 assert d['excluded_records']['uncertain']==1
 assert p.get('gaps',today=TODAY) is d


def test_multilabel_records_count_once_in_denominator_and_each_cell_once():
 records=[rec('p'+str(i),'patent') for i in range(20)]+[rec('r'+str(i)) for i in range(20)]
 for r in records[20:]:r['mineral_ids']=['LI','NI'];r['stage_ids']=['materials','recycling']
 d=PeriodAnalytics(records,checkpoints=checkpoints()).get('gaps',today=TODAY)
 assert d['totals']['research']==20
 assert next(c for c in d['cells'] if c['mineral']=='NI' and c['stage']=='recycling')['research']==20
 assert not any(c['empty'] for c in d['candidates'])


def test_zero_observations_are_distinct_from_unknown_and_growth_needs_six_months():
 records=[rec('p','patent')]
 p=PeriodAnalytics(records,checkpoints=checkpoints())
 d=p.get('trends',today=TODAY)
 sept=next(r for r in d['series'] if r['month']=='2026-09')
 assert sept['research']==0 and sept['research_coverage']['status']=='complete'
 assert d['series'][0]['research_coverage']['status']=='unknown' and not d['growth']['available']
 assert p.get('gaps',today=TODAY)['candidates']==[]
 all_checks=checkpoints('2026-04-01','2026-09-30')
 six=[rec('p'+str(i),'patent',f'2026-{i:02}') for i in range(4,10)]+[rec('r'+str(i),month=f'2026-{i:02}') for i in range(7,10)]
 growth=PeriodAnalytics(six,checkpoints=all_checks).get('trends',today=TODAY)['growth']
 assert growth['available'] and growth['research']=={'previous':0,'recent':3,'change':3,'percent_change':None}
 assert growth['patents']['percent_change']==0


def test_bad_dates_filters_and_limits_return_validation_errors(monkeypatch):
 import main
 from fastapi.testclient import TestClient
 monkeypatch.setattr(main,'CACHE',None)
 client=TestClient(main.app)
 for url in ['/analytics/trends?start=2026-10-23&end=2025-01-01','/analytics/trends?mineral=FAKE','/gaps/candidates?limit=31','/gaps/candidates?relevance=all','/search?publication_months=2026-99','/search?publication_from=2026-10-23&publication_to=2025-01-01']:
  assert client.get(url).status_code==422,url
 assert client.get('/analytics/trends').status_code==200
 assert client.get('/gaps/candidates').status_code==200
