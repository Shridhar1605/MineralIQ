"""Protocol, recovery and production database acceptance checks.

Set MINERALIQ_TEST_DATABASE_URL to a disposable PostgreSQL database. Every DB
check creates and drops its own schema; no production rows are touched.
"""
import datetime as dt
import json
import os
import uuid

import pytest

from ingest.epo_ops import OPSClient, Deferred, HTTPFailure, OPSError, parse_biblio, mineral_queries
from ingest.live import OPSHarvester
from storage.postgres import PostgresRepository, application_identity
from storage.snapshot import SnapshotCache

pytestmark = pytest.mark.live_feed

NOW = dt.datetime(2026,10,20,tzinfo=dt.timezone.utc)


def biblio(number='202511000001', title='Lithium extraction', abstract=True, kind='A', app=None):
    app = app or number
    return f'''<world-patent-data xmlns="http://www.epo.org/exchange">
    <exchange-documents><exchange-document country="IN" doc-number="{number}" kind="{kind}">
    <bibliographic-data><publication-reference><document-id document-id-type="docdb">
    <country>IN</country><doc-number>{number}</doc-number><kind>{kind}</kind><date>20251001</date>
    </document-id></publication-reference><application-reference><document-id document-id-type="docdb">
    <country>IN</country><doc-number>{app}</doc-number><kind>A</kind><date>20250101</date>
    </document-id></application-reference><invention-title lang="de">DE Titel</invention-title>
    <invention-title lang="en">{title}</invention-title><parties><applicants>
    <applicant data-format="epodoc"><applicant-name><name>CSIR-NML</name></applicant-name></applicant>
    </applicants></parties><classifications-ipcr><classification-ipcr><section>C</section><class>22</class>
    <subclass>B</subclass><main-group>26</main-group><subgroup>12</subgroup></classification-ipcr>
    </classifications-ipcr></bibliographic-data>
    {'<abstract lang="en"><p>Extraction of lithium.</p><p>Second paragraph.</p></abstract>' if abstract else ''}
    </exchange-document></exchange-documents></world-patent-data>'''.encode()


def ops_record(number='202511000001', **kwargs):
    return parse_biblio(biblio(number,**kwargs),NOW.isoformat())[0]


def ipo_record(number='202511000001'):
    return {'source_id':'ipo_journal','source_url':f'https://example.test/journal#{number}',
            'fetched_at':'2026-10-20','kind':'patent','appl_no':number,'title':'IPO lithium extraction',
            'abstract':'','filing_date':'2025-01-01','publication_date':'2025-10-01','applicants':['CSIR-NML']}


class Quota:
    def __init__(self):
        self.state = {}
    def quota_state(self,week):
        return self.state
    def account_usage(self,week,size,server_bytes=0,deferred_until=None):
        self.state['bytes_used'] = self.state.get('bytes_used',0)+size
        self.state['server_bytes'] = max(self.state.get('server_bytes',0),server_bytes)
        self.state['deferred_until'] = deferred_until


def client(responses, **kwargs):
    calls = []
    def send(*args):
        calls.append(args)
        response = responses.pop(0)
        if isinstance(response,Exception):
            raise response
        return response
    obj = OPSClient(Quota(),auth=('key','secret'),send=send,sleep=lambda _:None,now=lambda:NOW,**kwargs)
    return obj,calls


def token():
    return (200,{},b'{"access_token":"private-token","expires_in":"1199"}')


def search_xml(total=1, ids=('IN.202511000001.A',), prefix='ops'):
    refs = ''.join(f'<{prefix}:publication-reference><document-id document-id-type="docdb">'
                   f'<country>{pid.split(".")[0]}</country><doc-number>{pid.split(".")[1]}</doc-number>'
                   f'<kind>{pid.split(".")[2]}</kind></document-id></{prefix}:publication-reference>' for pid in ids)
    return f'<ops:world-patent-data xmlns:ops="http://ops.epo.org" xmlns="http://www.epo.org/exchange"><ops:biblio-search total-result-count="{total}"><ops:search-result>{refs}</ops:search-result></ops:biblio-search></ops:world-patent-data>'.encode()


def test_xml_language_paragraphs_and_application_identity():
    rec = ops_record()
    assert rec['title']=='Lithium extraction'
    assert rec['abstract']=='Extraction of lithium.\n\nSecond paragraph.'
    assert rec['ipc_codes']==['C22B 26/12']
    assert rec['applicants']==['CSIR-NML']
    assert rec['legal_status'] is None
    assert application_identity(rec)==application_identity(ipo_record())
    assert 'abstract' in rec['raw_payload']
    assert application_identity(ops_record('202511000002')) != application_identity(rec)


def test_missing_abstract_is_retained():
    assert ops_record(abstract=False)['abstract']==''


@pytest.mark.parametrize('body',[b'<broken',b'<!DOCTYPE a [<!ENTITY x "oops">]><a>&x;</a>'])
def test_malformed_and_unsafe_xml(body):
    with pytest.raises(OPSError):
        parse_biblio(body,NOW.isoformat())


def test_token_expiry_and_one_401_refresh():
    obj,calls = client([token(),(401,{},b''),token(),(200,{},search_xml()),token(),(200,{},search_xml())])
    assert obj.search('pn=IN')[0]==1
    assert len([c for c in calls if c[1].endswith('accesstoken')])==2
    obj.expires = NOW-dt.timedelta(seconds=1)
    obj.search('pn=IN')
    assert len([c for c in calls if c[1].endswith('accesstoken')])==3
    assert calls[0][3]==b'grant_type=client_credentials'
    assert calls[-1][2]['X-OPS-Range']=='1-100'
    assert 'Range=' not in calls[-1][1]


def test_second_401_fails_without_unbounded_refresh():
    obj,_ = client([token(),(401,{},b''),token(),(401,{},b'')])
    with pytest.raises(HTTPFailure):
        obj.search('pn=IN')


@pytest.mark.parametrize('code',[429,503])
def test_retry_after_defers_durably(code):
    obj,calls = client([token(),(code,{'Retry-After':'120'},b'quota')])
    with pytest.raises(Deferred):
        obj.search('pn=IN')
    assert obj.repository.state['deferred_until']>NOW
    with pytest.raises(Deferred):
        obj.search('pn=IN')
    assert len(calls)==2


def test_retryable_failure_recovers_and_honors_headers():
    obj,calls = client([token(),(503,{},b''),(200,{'X-Throttling-Control':'search=red:2'},search_xml())])
    assert obj.search('pn=IN')[0]==1
    assert obj.spacing['search']==30


def test_quota_account_and_403():
    obj,calls = client([token(),(403,{},b'Weekly quota exceeded')])
    with pytest.raises(Deferred):
        obj.search('pn=IN')
    assert obj.repository.state['deferred_until'].weekday()==0
    other,_ = client([],budget=0)
    with pytest.raises(Deferred):
        other.search('pn=IN')


def test_batch_isolation_retains_available_records():
    obj,calls = client([token(),(404,{},b''),(200,{},biblio()),(404,{},b'')])
    records,unavailable = obj.biblio(['IN.202511000001.A','IN.202511000002.A'])
    assert len(records)==1 and unavailable==['IN.202511000002.A']
    assert calls[1][0]=='POST' and calls[1][2]['Content-Type']=='text/plain'
    assert b'\n' in calls[1][3]


def test_queries_keep_multiword_terms_together():
    assert 'ta="rare earth"' in mineral_queries()['REE']
    assert 'ta="C"' not in mineral_queries()['GRA']


@pytest.fixture
def pg():
    dsn = os.getenv('MINERALIQ_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('set MINERALIQ_TEST_DATABASE_URL for real PostgreSQL acceptance tests')
    import psycopg
    from psycopg.conninfo import make_conninfo
    schema = 'feed_test_'+uuid.uuid4().hex
    with psycopg.connect(dsn,autocommit=True) as c:
        c.execute(f'CREATE SCHEMA {schema}')
    repository = PostgresRepository(make_conninfo(dsn, options=f'-c search_path={schema},public'))
    try:
        repository.migrate()
        yield repository
    finally:
        with psycopg.connect(dsn,autocommit=True) as c:
            c.execute(f'DROP SCHEMA {schema} CASCADE')


def test_pg_merges_sources_retains_provenance_and_aliases(pg):
    pg.ingest([ipo_record()],'ipo_journal','ipo',bootstrap=True)
    pg.ingest([ops_record()],'epo_ops','ops',bootstrap=True)
    revision, records, aliases = pg.snapshot()
    assert len(records)==1
    record = records[0]
    assert record['title']=='IPO lithium extraction'
    assert record['abstract'].startswith('Extraction of lithium')
    assert record['doc_id']=='202511000001'
    assert aliases['IN202511000001']==record['doc_id']
    assert {s['source_id'] for s in record['sources']}=={'epo_ops','ipo_journal'}
    assert record['provenance']['title']['source_id']=='ipo_journal'
    assert record['title_language'] is None
    assert record['abstract_language']=='en'
    assert record['legal_status'] is None
    assert record['mineral_ids']==['LI']
    assert record['taxonomy_version']=='1.0.0'
    pg.ingest([ops_record()],'epo_ops','ops-again')
    assert len(pg.snapshot()[1])==1


def test_pg_publication_kinds_merge_but_different_applications_do_not(pg):
    pg.ingest([ops_record(),ops_record(kind='B'),ops_record('202511000002')],'epo_ops','p')
    assert len(pg.snapshot()[1])==2
    assert len(pg.snapshot()[1][0]['publication_ids'])==2


def test_pg_failure_rolls_back_partition_and_revision(pg):
    before = pg.revision()
    invalid = ops_record('202511000002'); invalid['source_url']=''
    with pytest.raises(ValueError):
        pg.ingest([ops_record(),invalid],'epo_ops','broken')
    assert not pg.completed('epo_ops','broken')
    assert pg.revision()==before
    assert pg.snapshot()[1]==[]
    pg.ingest([ops_record()],'epo_ops','broken')
    assert pg.completed('epo_ops','broken')


def test_pg_alerts_are_durable_new_only_and_bootstrap_suppressed(pg):
    pg.ingest([ops_record()],'epo_ops','old')
    sub = pg.subscribe(mineral='LI')
    pg.ingest([ops_record('202511000002')],'epo_ops','new')
    assert len(pg.events())==1 and pg.events()[0]['sub_id']==sub['id']
    pg.ingest([ops_record('202511000002',title='Lithium revised')],'epo_ops','updated')
    pg.ingest([ops_record('202511000003')],'epo_ops','history',bootstrap=True)
    assert pg.check()==[] and len(PostgresRepository(pg.dsn).events())==1
    assert len(pg.snapshot()[1])==3


def test_unmatched_record_updates_do_not_later_fire(pg):
    pg.subscribe(q='recycling')
    pg.ingest([ops_record()],'epo_ops','arrived')
    pg.ingest([ops_record(title='Lithium recycling')],'epo_ops','updated')
    assert pg.events()==[]


def test_pg_api_refreshes_without_restart_and_preserves_aliases(pg,monkeypatch):
    import main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main,'REPOSITORY',pg)
    monkeypatch.setattr(main,'CACHE',SnapshotCache(pg))
    with TestClient(main.app) as app:
        assert app.get('/dashboard/summary').json()['totals']['records']==0
        pg.ingest([ipo_record()],'ipo_journal','old')
        old_revision = app.get('/search?q=lithium').headers['X-Data-Revision']
        assert app.get('/dashboard/summary').json()['totals']['records']==1
        assert app.post('/alerts/subscribe',json={'q':{'bad':'type'}}).status_code==422
        app.post('/alerts/subscribe',json={'mineral':'LI'})
        pg.ingest([ops_record(),ops_record('202511000002')],'epo_ops','new')
        response = app.get('/search?q=lithium')
        assert response.json()['count']==2
        assert int(response.headers['X-Data-Revision'])>int(old_revision)
        assert app.get('/records/IN202511000001').json()['id']=='202511000001'
        assert len(app.get('/alerts/events').json()['events'])==1
        assert app.post('/alerts/check').json()=={'fired':[]}
        assert app.get('/ingest/status').json()['mode']=='postgres'
        assert app.get('/coverage').json()['records']==2
        org = app.get('/orgs').json()['results'][0]['name']
        profile = app.get('/orgs/records', params={'name':org}).json()
        assert profile['count'] == len(profile['results'])
        assert app.get('/gaps/matrix').json()['cells']['LI']
        pg.ingest([ops_record('202511000003')], 'epo_ops', 'third')
        assert app.get('/coverage').json()['records']==3
        assert app.get('/orgs/records', params={'name':org}).json()['count'] > profile['count']


class PartitionClient:
    def __init__(self,total=201):
        self.total = total
        self.calls = []
        self.fail = False
    def search(self,query,start=1,end=100):
        self.calls.append((query,start,end))
        count = self.total
        if count>2000 and '20250101 20250102' not in query:
            count = 1
        return count,[f'IN.{n:012d}.A' for n in range(start,min(end,count)+1)]
    def biblio(self,ids):
        if self.fail:
            raise OPSError('interrupted')
        return [ops_record(pid.split('.')[1]) for pid in ids],[]


def test_partition_pagination_and_restart(pg):
    c = PartitionClient()
    h = OPSHarvester(pg,c)
    start=dt.date(2025,1,1)
    c.fail=True
    with pytest.raises(OPSError):
        h.partition('LI','ta="lithium"',start,start,'daily')
    assert pg.snapshot()[1]==[]
    c.fail=False
    h.partition('LI','ta="lithium"',start,start,'daily')
    assert len(pg.snapshot()[1])==201
    assert [x[1] for x in c.calls[-3:]]==[1,101,201]
    before = len(c.calls)
    OPSHarvester(PostgresRepository(pg.dsn),c).partition('LI','ta="lithium"',start,start,'daily')
    assert len(c.calls)==before


def test_overflow_splits_and_single_day_overflow_fails(pg):
    c = PartitionClient(2001)
    h = OPSHarvester(pg,c)
    h.partition('LI','ta="lithium"',dt.date(2025,1,1),dt.date(2025,1,2),'split')
    assert len(c.calls)==3
    c.search=lambda *args,**kwargs:(2001,[])
    with pytest.raises(OPSError,match='narrower query required'):
        h.partition('LI','ta="lithium"',dt.date(2025,1,1),dt.date(2025,1,1),'overflow')


def test_pg_unresolved_publication_reconciles_without_losing_old_links(pg):
    unresolved = ops_record()
    unresolved.pop('application_reference'); unresolved.pop('appl_no')
    pg.ingest([unresolved],'epo_ops','unresolved',bootstrap=True)
    old_link = pg.snapshot()[1][0]['doc_id']
    pg.ingest([ipo_record()],'ipo_journal','ipo',bootstrap=True)
    assert len(pg.snapshot()[1])==2
    pg.ingest([ops_record()],'epo_ops','resolved')
    revision, records, aliases = pg.snapshot()
    assert len(records)==1
    assert old_link in aliases and aliases[old_link]==records[0]['doc_id']
    assert len(records[0]['sources'])==2


def test_pg_worker_lock_excludes_parallel_runs(pg):
    with pg.feed_lock():
        with pytest.raises(RuntimeError,match='another feed worker'):
            with PostgresRepository(pg.dsn).feed_lock():
                pytest.fail('second worker acquired the lock')


def test_source_failure_does_not_block_ipo_commit(pg,monkeypatch):
    import ingest.live as live
    monkeypatch.setattr(live,'import_ipo',lambda repo,bootstrap:repo.ingest([ipo_record()],'ipo_journal','import',bootstrap=bootstrap))
    def unavailable(*args,**kwargs):
        raise OPSError('OPS unavailable')
    monkeypatch.setattr(live.OPSHarvester,'probe',unavailable)
    result = live.run_feed(pg,sources=('ipo_journal','epo_ops'),fetch_ipo=False,day=dt.date(2026,10,20))
    assert result=={'ipo_journal':True,'epo_ops':False}
    assert len(pg.snapshot()[1])==1
    states = {r['source_id']:r for r in pg.status()['sources']}
    assert states['ipo_journal']['status']=='success'
    assert states['epo_ops']['status']=='failed'


def test_weekly_retry_uses_stable_window_across_days(pg,monkeypatch):
    import ingest.live as live
    live.checkpoint(pg,'epo_ops','preflight:v1')
    historical_ends = []
    def harvest(self,start,end,cycle,bootstrap=False):
        if cycle.startswith('weekly:'):
            historical_ends.append(end)
            if len(historical_ends)==1:
                raise OPSError('interrupted historical sweep')
        return {}
    monkeypatch.setattr(live.OPSHarvester,'harvest',harvest)
    assert not live.run_feed(pg,sources=('epo_ops',),day=dt.date(2026,10,20))['epo_ops']
    assert live.run_feed(pg,sources=('epo_ops',),day=dt.date(2026,10,21))['epo_ops']
    assert historical_ends==[dt.date(2026,10,19)]*2


def test_entity_not_found_search_is_empty_but_bad_endpoint_is_failure():
    obj,_ = client([token(),(404,{},b'<error><code>SERVER.EntityNotFound</code></error>')])
    assert obj.search('pn=IN')==(0,[])
    obj,_ = client([token(),(404,{},b'<error><code>CLIENT.NotFound</code></error>')])
    with pytest.raises(HTTPFailure):
        obj.search('pn=IN')


def test_limited_resources_splits_bibliography_batch():
    obj,_ = client([token(),(503,{},b'<error><code>SERVER.LimitedServerResources</code></error>'),
                    (200,{},biblio()),(200,{},biblio('202511000002'))])
    rows,absent = obj.biblio(['IN.202511000001.A','IN.202511000002.A'])
    assert len(rows)==2 and absent==[]


def test_abstract_fragments_with_same_language_are_combined():
    body = biblio().replace(b'</exchange-document>',b'<abstract lang="en"><p>Final paragraph.</p></abstract></exchange-document>')
    assert parse_biblio(body,NOW.isoformat())[0]['abstract'].endswith('\n\nFinal paragraph.')



def test_partial_run_keeps_successful_partition_visible(pg):
    from ingest.live import run_source
    def action():
        pg.ingest([ops_record()],'epo_ops','completed-partition')
        raise OPSError('second partition failed')
    assert not run_source(pg,'epo_ops',action)
    assert len(pg.snapshot()[1])==1
    status = next(s for s in pg.status()['sources'] if s['source_id']=='epo_ops')
    assert status['status']=='partial' and status['details']['partial']
    assert pg.completed('epo_ops','completed-partition')


def test_interrupted_pdf_text_is_not_reused_as_completed_cache(tmp_path,monkeypatch):
    import importlib.util
    import subprocess
    from storage.postgres import ROOT
    spec = importlib.util.spec_from_file_location('harvest_ipo_atomic',ROOT/'scripts/harvest_ipo.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pdf = tmp_path/'journal.pdf'
    pdf.write_bytes(b'%PDF-test')
    monkeypatch.setattr(module.shutil,'which',lambda _: '/test/pdftotext')
    def interrupted(cmd,check):
        __import__('pathlib').Path(cmd[-1]).write_text('partial')
        raise subprocess.CalledProcessError(1,cmd)
    monkeypatch.setattr(module.subprocess,'run',interrupted)
    with pytest.raises(subprocess.CalledProcessError):
        module.pdf_to_text(pdf)
    assert not pdf.with_suffix('.txt').exists()
    def complete(cmd,check):
        __import__('pathlib').Path(cmd[-1]).write_text('complete')
    monkeypatch.setattr(module.subprocess,'run',complete)
    assert module.pdf_to_text(pdf)=='complete'
    assert not pdf.with_suffix('.txt.part').exists()



def test_sparse_history_does_not_issue_monthly_empty_queries(pg):
    client = PartitionClient(0)
    harvester = OPSHarvester(pg,client)
    result = harvester.harvest(dt.date(2025,1,1),dt.date(2026,10,20),'sparse',bootstrap=True)
    assert result['partitions']==5 and len(client.calls)==5
    assert pg.snapshot()[1]==[]
