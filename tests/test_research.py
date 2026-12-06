"""Live research parsing, restart-safe ingestion, links and blinded quality reviews."""
import datetime as dt
import json
import pytest
from ingest.research import parse_openalex, parse_nml, parse_mines, OpenAlexHarvester, normalize_doi
from analytics.research_links import derive_links,rebuild_links,list_links
from quality.review import make_tasks,create_batch,tasks_page,submit,quality_status
from storage.postgres import application_identity
from test_live_feed import pg,ipo_record

pytestmark=pytest.mark.live_feed


def work(i=1, **extra):
    return {'id':f'https://openalex.org/W{i}','title':'Lithium brine selective membrane recovery',
        'doi':f'https://doi.org/10.1234/PAPER{i}','type':'article','publication_date':'2025-04-01',
        'language':'en','authorships':[{'author':{'display_name':'A Researcher'},'institutions':[{'display_name':'CSIR-NML','country_code':'IN'}]}],
        'abstract_inverted_index':{'Lithium':[0],'brine':[1],'extraction.':[2]},**extra}


def test_live_publication_schema_and_geographic_evidence():
    r=parse_openalex(work(),'2026-10-21')
    assert r['abstract']=='Lithium brine extraction.'
    assert r['doi']=='10.1234/paper1' and r['kind']=='publication'
    assert 'filing_date' not in r
    assert not parse_openalex(work(authorships=[]),'2026-10-21')
    assert not parse_openalex(work(is_retracted=True),'2026-10-21')
    assert not parse_openalex(work(publication_date='2024-01-01'),'2026-10-21')
    assert application_identity(r)=='doi:10.1234/paper1'
    assert normalize_doi('DOI:10.1234/ABC')=='10.1234/abc'


def test_institutional_portfolios_do_not_invent_dates_or_performers():
    html='<div class="field-name-body"><div class="field-item"><h3 id="project-a">Rare earth recycling</h3><p>Sponsor: CSIR. Extract rare earth from magnets.</p></div></div>'
    r=parse_nml(html,'2026-10-21')[0]
    assert r['source_url'].endswith('#project-a')
    assert r['publication_date'] is None and not r['matrix_eligible']
    html='''<input type="hidden" name="__VIEWSTATE" value="observed"/><table id="gvOnGoingProjectDetailsWithoutSearch"><tr><th>Project No</th></tr><tr><td>1</td><td>SNTMOM/1791/2026</td><td>Nickel recovery from laterites</td><td><span id="lblStatus_1">Recommended</span></td></tr></table><a href="javascript:__doPostBack('grid','Page$2')">2</a>'''
    rows,pages,hidden=parse_mines(html,'2026-10-21')
    assert rows[0]['applicants']==[] and rows[0]['funder'].startswith('Ministry')
    assert pages==[2] and hidden['__VIEWSTATE']=='observed'
    with pytest.raises(Exception):parse_mines(html,'2026-10-21',expected_page=2)
    with pytest.raises(Exception):parse_mines('<p>Site changed</p>','2026-10-21')


def test_page_cursor_commits_with_records_and_restarts(pg):
    class Client:
        def __init__(self):self.pages=[]
        def fetch(self,url):
            from urllib.parse import parse_qs,urlsplit
            page=int(parse_qs(urlsplit(url).query)['page'][0]);self.pages.append(page)
            return json.dumps({'meta':{'count':101},'results':[work(i) for i in range((page-1)*100+1,min(page*100,101)+1)]})
    c=Client();h=OpenAlexHarvester(pg,c,max_pages=1)
    from ingest.epo_ops import Deferred
    with pytest.raises(Deferred):h.window('LI','lithium',dt.date(2025,1,1),dt.date(2025,12,31),'test',True)
    assert len(pg.snapshot()[1])==100
    OpenAlexHarvester(pg,c,max_pages=2).window('LI','lithium',dt.date(2025,1,1),dt.date(2025,12,31),'test',True)
    assert c.pages==[1,2] and len(pg.snapshot()[1])==101
    OpenAlexHarvester(pg,c,max_pages=2).window('LI','lithium',dt.date(2025,1,1),dt.date(2025,12,31),'test',True)
    assert c.pages==[1,2]


def test_publication_doi_merge_and_no_historical_alert_flood(pg):
    a=parse_openalex(work(),'2026-10-21');b=parse_openalex(work(2,doi='https://doi.org/10.1234/PAPER1'),'2026-10-21')
    pg.subscribe(kind='publication')
    pg.ingest([a,b],'openalex','one',bootstrap=True)
    assert len(pg.snapshot()[1])==1 and len(pg.snapshot()[1][0]['sources'])==2
    assert pg.events()==[]
    pg.ingest([parse_openalex(work(3),'2026-10-21')],'openalex','two')
    assert len(pg.events())==1
    pg.ingest([parse_openalex(work(3),'2026-10-21')],'openalex','again')
    assert len(pg.events())==1


def test_explicit_references_and_candidates_are_distinct_and_bounded():
    patent={'doc_id':'P','kind':'patent','title':'Selective lithium brine membrane recovery', 'abstract':'Prior art doi:10.1234/paper1','mineral_ids':['LI'],'stage_ids':['extraction_refining'],'orgs':['NML'],'appl_no':'202511000001'}
    paper={'doc_id':'W','kind':'publication','title':'Lithium brine selective membrane recovery','doi':'10.1234/paper1','mineral_ids':['LI'],'stage_ids':['extraction_refining'],'orgs':['NML']}
    links=derive_links([patent,paper])
    assert {l['relation'] for l in links}=={'explicit_reference'}
    candidates=derive_links([{**patent,'abstract':''},paper])
    assert candidates[0]['relation']=='candidate'
    assert any(l['evidence'].get('doi')=='10.1234/paper1' for l in links)
    assert not derive_links([patent,{**paper,'doi':None,'mineral_ids':['NI']}])


def test_research_links_and_review_snapshot_persist(pg):
    patent=ipo_record();patent['title']='Lithium brine selective membrane recovery';patent['abstract']='Patent cites 10.1234/paper1'
    pg.ingest([patent],'ipo_journal','patent',bootstrap=True)
    pg.ingest([parse_openalex(work(),'2026-10-21')],'openalex','paper',bootstrap=True)
    rebuild_links(pg)
    assert list_links(pg)['count']>=1
    batch=create_batch(pg)
    assert create_batch(pg)==batch
    result=tasks_page(pg,reviewer='Independent A')
    assert result['count']==2 and all('prediction' not in r for r in result['results'])
    task=result['results'][0]
    labels={'relevant':True,'mineral_ids':['LI'],'stage_ids':['extraction_refining']}
    submit(pg,task['id'],'Independent A',labels)
    assert quality_status(pg)['validated'] is False
    assert quality_status(pg)['classification']['reviewed']==0 # requires independent second review
    with pytest.raises(ValueError):submit(pg,task['id'],'Independent A',labels)
    submit(pg,task['id'],'Independent B',labels)
    assert quality_status(pg)['classification']['reviewed']==1
    with pytest.raises(ValueError):submit(pg,result['results'][1]['id'],'Independent C',{'relevant':True,'mineral_ids':['fake'],'stage_ids':[]})


def test_frozen_stratified_sample_includes_unclassified_and_weights():
    records=[{'doc_id':str(i),'kind':'patent','source_id':'ipo_journal','title':'Test', 'mineral_ids':['LI'] if i<300 else [],'stage_ids':[]} for i in range(400)]
    a,manifest=make_tasks(records)
    b,_=make_tasks(list(reversed(records)))
    assert [t['input']['doc_id'] for t in a]==[t['input']['doc_id'] for t in b]
    assert len(a)==200 and sum(t['double_review'] for t in a)==50
    assert sum(t['weight'] for t in a)==400
    assert any('unclassified' in t['stratum'] for t in a)


def test_review_disagreements_require_independent_adjudication(pg):
    pg.ingest([parse_openalex(work(),'2026-10-21')],'openalex','one',bootstrap=True)
    create_batch(pg)
    task=tasks_page(pg)['results'][0]
    a={'relevant':True,'mineral_ids':['LI'],'stage_ids':['extraction_refining']}
    b={'relevant':True,'mineral_ids':['LI'],'stage_ids':[]}
    submit(pg,task['id'],'Alice',a)
    with pytest.raises(ValueError):submit(pg,task['id'],'ALICE',a)
    submit(pg,task['id'],'Bob',b)
    assert quality_status(pg)['classification']['unresolved_disagreements']==1
    with pytest.raises(ValueError):submit(pg,task['id'],'Alice',{**a,'adjudication':True,'notes':'An independently explained resolution'})
    submit(pg,task['id'],'Carol',{**a,'adjudication':True,'notes':'Independent source inspection supports the extraction stage.'})
    s=quality_status(pg)
    assert s['classification']['unresolved_disagreements']==0
    assert not s['validated']


def test_rate_limit_deferral_survives_restart(pg):
    from ingest.research import ResearchHTTP
    from ingest.epo_ops import Deferred
    import urllib.error
    class Opener:
        def open(self,*args,**kwargs):raise urllib.error.HTTPError('https://api.openalex.org/works',429,'limit',{'Retry-After':'3600'},None)
    client=ResearchHTTP(pg,'openalex',sleep=lambda _:None);client.opener=Opener()
    with pytest.raises(Deferred):client.fetch('https://api.openalex.org/works')
    with pytest.raises(Deferred):ResearchHTTP(pg,'openalex',sleep=lambda _:None).fetch('https://api.openalex.org/works')
    with pg.connection() as c:assert c.execute("SELECT requests FROM research_usage WHERE source_id='openalex'").fetchone()['requests']==1


def test_new_research_source_failure_does_not_block_other_research(pg,monkeypatch):
    import ingest.research as research
    import ingest.live as live
    def unavailable(*args):raise ValueError('source down')
    monkeypatch.setattr(research.OpenAlexHarvester,'harvest',unavailable)
    monkeypatch.setattr(research,'harvest_projects',lambda repo,source,day:repo.ingest([] if source=='mines_projects' else [{'source_id':source,'source_url':'https://example.test/project','kind':'rd','title':'Rare earth recycling','fetched_at':'2026-10-21','matrix_eligible':False}],source,'test'))
    outcome=live.run_feed(pg,sources=('openalex','csir_nml_live','mines_projects'),day=dt.date(2026,10,21))
    assert not outcome['openalex'] and outcome['csir_nml_live'] and outcome['mines_projects']
    assert pg.snapshot()[1][0]['kind']=='rd'


def test_monthly_backfill_windows_are_recent_first_and_cover_all_days():
    from ingest.research import month_windows
    ranges=list(month_windows(dt.date(2025,1,15),dt.date(2025,3,10)))
    assert ranges==[(dt.date(2025,3,1),dt.date(2025,3,10)),(dt.date(2025,2,1),dt.date(2025,2,28)),(dt.date(2025,1,15),dt.date(2025,1,31))]


def test_new_daily_research_precedes_unfinished_history(pg,monkeypatch):
    from ingest.epo_ops import Deferred
    seen=[]
    h=OpenAlexHarvester(pg,client=object())
    def partition(mineral,query,start,end,cycle,initial,one_page=False):
        seen.append((cycle,end))
        if cycle.startswith('history'):
            raise Deferred('Budget',dt.datetime.now(dt.timezone.utc))
    monkeypatch.setattr(h,'window',partition)
    with pytest.raises(Deferred):h.harvest(dt.date(2026,10,21))
    seen.clear()
    with pytest.raises(Deferred):h.harvest(dt.date(2026,10,22))
    assert seen[0]==('recent:2026-10-22',dt.date(2026,10,22))
    assert seen[-1][1]==dt.date(2026,10,19)


def test_relationship_filters_apply_before_count_and_follow_evidence_hash(pg):
    from psycopg.types.json import Jsonb
    patent=ipo_record();patent['title']='Lithium brine selective membrane recovery';patent['abstract']='Patent cites 10.1234/paper1'
    pg.ingest([patent],'ipo_journal','patent',bootstrap=True)
    pg.ingest([parse_openalex(work(),'2026-10-21')],'openalex','paper',bootstrap=True)
    rebuild_links(pg)
    all_links=list_links(pg,limit=1)
    assert all_links['count'] >= 1 and len(all_links['results']) == 1
    link=all_links['results'][0]
    assert list_links(pg,q='MEMBRANE')['count'] >= 1
    assert list_links(pg,q='unmatchedphrase')['count'] == 0
    assert list_links(pg,relation='explicit_reference')['count'] >= 1
    assert list_links(pg,review_state='unreviewed')['count'] >= 1
    batch=create_batch(pg)
    task={'from_id':link['from_id'],'to_id':link['to_id'],'evidence':{'input_hash':link['evidence']['input_hash']}}
    with pg.connection() as c:
        c.execute("INSERT INTO quality_tasks(id,batch_id,kind,input,prediction,stratum) VALUES(%s,%s,'link',%s,%s,'test')",('manual-link-test',batch,Jsonb(task),Jsonb({})))
        c.execute('INSERT INTO quality_reviews(task_id,reviewer,labels) VALUES(%s,%s,%s)',('manual-link-test','Test reviewer',Jsonb({'supported':True})))
    assert list_links(pg,review_state='supported')['count']==1
    with pg.connection() as c:
        c.execute("UPDATE record_relationships SET evidence=jsonb_set(evidence,'{input_hash}',to_jsonb('changed'::text))")
    assert list_links(pg,review_state='supported')['count']==0
    assert list_links(pg,review_state='unreviewed')['count']>=1
