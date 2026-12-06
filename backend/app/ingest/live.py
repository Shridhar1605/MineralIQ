"""Resumable OPS partitions and source-isolated production feed orchestration."""
import datetime as dt
import hashlib
import json
import subprocess
import sys
import time
from zoneinfo import ZoneInfo
from psycopg.types.json import Jsonb

from ingest.epo_ops import OPSClient, OPSError, Deferred, HTTPFailure, mineral_queries
from storage.postgres import ROOT, PostgresRepository, application_identity

SINCE = dt.date(2025,1,1)


def checkpoint(repository, source, key, metadata=None):
    with repository.connection() as c:
        c.execute('SELECT pg_advisory_xact_lock(%s)',(732941,))
        c.execute('INSERT INTO ingestion_checkpoints(source_id,partition_key,metadata) VALUES(%s,%s,%s) '
                  'ON CONFLICT(source_id,partition_key) DO UPDATE SET completed_at=now(),metadata=excluded.metadata',
                  (source,key,Jsonb(metadata or {})))
        # Completed query windows change analytical coverage even without new records.
        if source=='openalex':c.execute('UPDATE feed_revision SET revision=revision+1')


class OPSHarvester:
    def __init__(self, repository, client=None):
        self.repository = repository
        self.client = client or OPSClient(repository)

    def partition(self, mineral, query, start, end, cycle, bootstrap=False):
        signature = hashlib.sha256(query.encode()).hexdigest()[:12]
        key = f'{cycle}:{mineral}:{signature}:{start}:{end}'
        if self.repository.completed('epo_ops',key):
            return {'skipped':1}
        cql = f'pn=IN and pd within "{start:%Y%m%d} {end:%Y%m%d}" and {query}'
        try:
            total, ids = self.client.search(cql)
        except HTTPFailure as exc:
            if exc.status != 408:
                raise
            # OPS asks clients to narrow queries after backend search timeout.
            total, ids = 2001, []
        if total > 2000:
            if start == end:
                raise OPSError(f'Incomplete OPS partition {mineral} {start}: over 2000 results; narrower query required')
            mid = start+(end-start)//2
            a = self.partition(mineral,query,mid+dt.timedelta(days=1),end,cycle,bootstrap)
            b = self.partition(mineral,query,start,mid,cycle,bootstrap)
            checkpoint(self.repository,'epo_ops',key,{'split':True})
            return {'children':[a,b]}
        unavailable_slots = max(0,min(total,100)-len(ids))
        for offset in range(101,total+1,100):
            page_total, page = self.client.search(cql,offset,min(offset+99,total))
            if page_total != total:
                raise OPSError('OPS search changed during pagination; partition will be retried')
            unavailable_slots += max(0,min(100,total-offset+1)-len(page))
            ids.extend(page)
        unique = list(dict.fromkeys(ids))
        if len(unique) != len(ids):
            raise OPSError('OPS search returned duplicate references across pages; retry partition')
        records, unavailable = [], []
        for offset in range(0,len(unique),25):
            batch, absent = self.client.biblio(unique[offset:offset+25])
            records.extend(batch); unavailable.extend(absent)
        return self.repository.ingest(records,'epo_ops',key,bootstrap=bootstrap,metadata={
            'matched':total,'retrieved':len(records),'unavailable':unavailable,
            'unavailable_search_slots':unavailable_slots, 'query':cql})

    def probe(self, start=SINCE, end=None):
        end = end or dt.date.today()
        _, ipo, _ = self.repository.snapshot()
        known = {application_identity(r) for r in ipo}
        report = {}
        for mineral, query in mineral_queries().items():
            cql = f'pn=IN and pd within "{start:%Y%m%d} {end:%Y%m%d}" and {query}'
            total, ids = self.client.search(cql,1,10)
            sample, absent = self.client.biblio(ids[:10])
            report[mineral] = {'matches':total,'sample':len(sample),'with_title':sum(bool(r['title']) for r in sample),
                               'with_abstract':sum(bool(r['abstract']) for r in sample),
                               'known_ipo_applications':sum(application_identity(r) in known for r in sample),
                               'unavailable':len(absent)}
            if total and not any(r['title'] for r in sample):
                raise OPSError(f'OPS quality check failed for {mineral}: no usable sampled titles')
        checkpoint(self.repository,'epo_ops','preflight:v1',report)
        print(json.dumps({'ops_quality':report}),flush=True)
        return report

    def harvest(self, start, end, cycle, bootstrap=False):
        results = []
        if start > end:
            return {'partitions':0}
        # Start with the whole window; partition() bisects only when necessary.
        # Sparse authorities need five searches rather than five per month.
        for mineral, query in mineral_queries().items():
            result = self.partition(mineral,query,start,end,cycle,bootstrap)
            results.append(result)
            print(json.dumps({'source':'epo_ops','mineral':mineral,'from':str(start),'to':str(end),**result}),flush=True)
        return {'partitions':len(results)}


def import_ipo(repository, bootstrap=False):
    path = ROOT / 'data/raw_ipo.jsonl'
    if not path.exists():
        return {'imported':0}
    # Chunk by line offset plus content hash: append-only corpus resumes without
    # holding 12k records and observations in one database transaction.
    chunk, offset, total = [], 0, 0
    def commit(rows, offset):
        digest = hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()[:16]
        key = f'import:{offset}:{digest}'
        if not repository.completed('ipo_journal',key):
            repository.ingest(rows,'ipo_journal',key,bootstrap=bootstrap)
    with path.open() as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            # Persist only actual harvested IPO publications in scope.
            published = str(record.get('publication_date',''))
            if not published or published < SINCE.isoformat():
                continue
            chunk.append(record); total += 1
            if len(chunk)==200:
                commit(chunk,offset); offset += len(chunk); chunk=[]
        if chunk:
            commit(chunk,offset)
    return {'imported':total}


def run_source(repository, source, action, success_status='success'):
    run_id = repository.start_run(source)
    before = repository.revision()
    try:
        result = action()
    except Deferred as exc:
        partial = repository.revision() != before
        repository.finish_run(run_id,'partial' if partial else 'deferred',
                              {'reason':str(exc),'retry_at':exc.until.isoformat(),'partial':partial})
        print(f'{source}: deferred until {exc.until.isoformat()}',flush=True)
        return False
    except Exception as exc:
        # Never persist raw HTTP bodies, credentials or connection strings.
        reason = str(exc) if isinstance(exc,(OPSError,ValueError)) else type(exc).__name__
        partial = repository.revision() != before
        repository.finish_run(run_id,'partial' if partial else 'failed',{'reason':reason,'partial':partial})
        print(f'{source}: failed ({reason})',flush=True)
        return False
    repository.finish_run(run_id,success_status,result or {})
    return True


def run_feed(repository, *, sources=('ipo_journal','epo_ops','openalex','csir_nml_live','mines_projects','nml_eprints','niscpr_nopr'), fetch_ipo=True, day=None, force=False):
    day = day or dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
    result = {}
    # A session lock prevents overlapping schedulers/manual runs and protects
    # the per-client throttling/quota account across processes.
    with repository.feed_lock():
        ipo_key = f'daily:{day}'
        if 'ipo_journal' in sources and (force or not repository.completed('ipo_journal',ipo_key)):
            def ipo():
                bootstrap = not repository.completed('ipo_journal','bootstrap:v1')
                imported = import_ipo(repository,bootstrap=bootstrap)
                if fetch_ipo:
                    proc = subprocess.run([sys.executable,str(ROOT/'scripts/harvest_ipo.py'),'--since','2025'],
                                          cwd=ROOT,timeout=6*3600)
                    # Import successful parts even if another part failed.
                    imported = import_ipo(repository,bootstrap=bootstrap)
                    if proc.returncode:
                        raise OPSError('IPO journal harvest incomplete; successful parts retained, retry required')
                checkpoint(repository,'ipo_journal','bootstrap:v1')
                return imported
            result['ipo_journal'] = run_source(repository,'ipo_journal',ipo)
            if result['ipo_journal']:
                checkpoint(repository,'ipo_journal',ipo_key)
        elif 'ipo_journal' in sources:
            result['ipo_journal'] = True
        ops_key = f'daily-complete:{day}'
        if 'epo_ops' in sources and (force or not repository.completed('epo_ops',ops_key)):
            def ops():
                harvester = OPSHarvester(repository)
                if not repository.completed('epo_ops','preflight:v1'):
                    harvester.probe(end=day)
                # Until history is seeded, suppress historical alert floods.
                initial = not repository.completed('epo_ops','bootstrap:v1')
                lo = max(SINCE,day-dt.timedelta(days=89))
                recent = harvester.harvest(lo,day,f'daily:{day}',bootstrap=initial)
                weekly_cycle = f'weekly:{day.isocalendar().year}-{day.isocalendar().week}'
                weekly_done = repository.completed('epo_ops',weekly_cycle)
                # Resume a partial weekly reconciliation on subsequent days.
                if initial or not weekly_done:
                    weekly_end = day-dt.timedelta(days=day.weekday())
                    harvester.harvest(SINCE,weekly_end,weekly_cycle,bootstrap=initial)
                    checkpoint(repository,'epo_ops',weekly_cycle)
                    checkpoint(repository,'epo_ops','bootstrap:v1')
                return recent
            result['epo_ops'] = run_source(repository,'epo_ops',ops)
            if result['epo_ops']:
                checkpoint(repository,'epo_ops',ops_key)
        elif 'epo_ops' in sources:
            result['epo_ops'] = True
        from ingest.research import OpenAlexHarvester, harvest_projects
        from ingest.research import SOURCES as RESEARCH_SOURCES
        from ingest.oai import SOURCES as OAI_SOURCES, harvest_oai
        SOURCES = RESEARCH_SOURCES + OAI_SOURCES
        for source in SOURCES:
            if source not in sources:continue
            key=f'daily-complete:{day}'
            if force or not repository.completed(source,key):
                def action(source=source):
                    if source in OAI_SOURCES:return harvest_oai(repository,source,day)
                    if source!='openalex':return harvest_projects(repository,source,day)
                    report=OpenAlexHarvester(repository,max_pages=int(__import__('os').getenv('RESEARCH_RUN_PAGE_LIMIT','50'))).harvest(day)
                    if report['completed_day']!=day.isoformat():
                        raise Deferred('Prior research window completed; current-day refresh queued',dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15))
                    return report
                result[source]=run_source(repository,source,action)
                if result[source]:checkpoint(repository,source,key)
            else:result[source]=True
        if any(source in sources for source in SOURCES):
            from analytics.research_links import rebuild_links
            from quality.review import create_batch
            result['research_links']=run_source(repository,'research_links',lambda:rebuild_links(repository))
            with repository.connection() as c:
                batch=c.execute('SELECT 1 FROM quality_batches LIMIT 1').fetchone()
            if not batch and any(r.get('kind')!='patent' for r in repository.snapshot()[1]):
                run_source(repository,'quality_sampling',lambda:{'batch':create_batch(repository)})
    return result


def serve(repository):
    """02:00 IST schedule; missed runs catch up on startup, success is durable."""
    while True:
        now = dt.datetime.now(ZoneInfo('Asia/Kolkata'))
        day = now.date() if now.hour >= 2 else now.date()-dt.timedelta(days=1)
        key = f'scheduled:research-v1:{day}'
        if not repository.completed('scheduler',key):
            result = run_feed(repository,day=now.date())
            if all(result.values()):
                checkpoint(repository,'scheduler',key)
        # Failed/deferred sources retry after 15 minutes; completed partitions skip.
        time.sleep(900)
