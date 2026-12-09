"""Transactional feed storage, canonical identities and durable alerts."""
import datetime as dt
import hashlib
import json
import os
import re
import uuid
from contextlib import contextmanager
from functools import lru_cache

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from alerts.store import AlertStore
from ingest.base import record_id
from search.store import ROOT, _enricher

LOCK = 732941


def application_identity(record):
    """Only application-reference numbers establish cross-source identity.

    IN modern IPO numbers are 12 digits. DOCDB's application kind (A/W/etc.)
    is a separate component, never stripped heuristically from arbitrary IDs.
    Unknown formats stay source-qualified rather than risking a false merge.
    """
    if record.get('kind') == 'publication' and record.get('doi'):
        from ingest.research import normalize_doi
        doi = normalize_doi(record['doi'])
        if doi:
            return 'doi:' + doi
    raw = record.get('application_reference')
    if raw:
        country = raw.get('country', '').upper()
        number = re.sub(r'[^A-Z0-9]', '', raw.get('number', '').upper())
        if number.startswith(country) and country:
            number = number[len(country):]
        # DOCDB IN application kind is supplied separately, not part of number.
        if country and number:
            return f'application:{country}:{number}'
    if record.get('source_id') == 'ipo_journal':
        number = re.sub(r'[^0-9]', '', str(record.get('appl_no', '')))
        if len(number) == 12:
            return f'application:IN:{number}'
    pub = record.get('publication_id')
    if pub:
        return f'publication:{pub}'
    return f"source:{record['source_id']}:{record['source_url']}"


@lru_cache(maxsize=1)
def enricher():
    return _enricher()


def merge_observations(observations, public_id):
    """IPO wins populated fields; OPS supplies missing fields. Keep provenance."""
    ordered = sorted(observations, key=lambda o: (
        o['source_id'] != 'ipo_journal', o['source_id'], o['source_url']))
    result, provenance = {}, {}
    ignored = {'doc_id', 'raw_payload', 'orgs', 'tax_text', 'provenance',
               'mineral_ids', 'stage_ids', 'process_family_ids', 'legal_status'}
    for obs in ordered:
        for field, value in obs.items():
            if field in ignored or value in (None, '', [], {}):
                continue
            if result.get(field) in (None, '', [], {}):
                result[field] = value
                provenance[field] = {'source_id': obs['source_id'], 'source_url': obs['source_url']}
    # Publication does not establish a patent's current legal standing.
    result['legal_status'] = None
    result['sources'] = [{'source_id': o['source_id'], 'source_url': o['source_url'],
                          'fetched_at': o.get('fetched_at')} for o in ordered]
    result['publication_ids'] = sorted({o['publication_id'] for o in ordered if o.get('publication_id')})
    result['provenance'] = provenance
    latest = max(ordered,key=lambda o:str(o.get('fetched_at','')))
    result['fetched_at'] = latest.get('fetched_at')
    provenance['fetched_at'] = {'source_id':latest['source_id'],'source_url':latest['source_url']}
    for field in ('title','abstract'):
        origin = provenance.get(field)
        selected = next((o for o in ordered if origin and o['source_id']==origin['source_id']
                         and o['source_url']==origin['source_url']),{})
        result[field+'_language'] = selected.get(field+'_language')
        if result[field+'_language'] and origin:
            provenance[field+'_language'] = origin
        else:
            provenance.pop(field+'_language',None)
    result['quality_flags'] = [f'missing_{k}' for k in ('title', 'abstract', 'applicants', 'filing_date')
                               if not result.get(k) and (k != 'filing_date' or result.get('kind') == 'patent')]
    result['taxonomy_version'] = json.loads((ROOT / 'taxonomy/taxonomy_v1.json').read_text())['version']
    return enricher()(result, public_id)


def _date(value):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


class PostgresRepository:
    def __init__(self, dsn=None):
        self.dsn = dsn or os.environ['DATABASE_URL']

    @contextmanager
    def connection(self):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            yield conn

    @contextmanager
    def feed_lock(self):
        with self.connection() as c:
            if not c.execute('SELECT pg_try_advisory_lock(%s) AS acquired',(732942,)).fetchone()['acquired']:
                raise RuntimeError('another feed worker is running')
            try:
                yield
            finally:
                c.execute('SELECT pg_advisory_unlock(%s)',(732942,))

    def migrate(self):
        with self.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK,))
            for path in (ROOT / 'db/schema_v1.sql', ROOT / 'db/002_live_feed.sql', ROOT / 'db/003_research_quality.sql', ROOT / 'db/004_ai_review.sql', ROOT / 'db/005_provisional_analytics.sql', ROOT / 'db/006_hybrid_ai_upgrades.sql'):
                c.execute(path.read_text())
            tax = json.loads((ROOT / 'taxonomy/taxonomy_v1.json').read_text())
            c.execute('INSERT INTO taxonomy_versions(version,payload) VALUES(%s,%s) ON CONFLICT DO NOTHING',
                      (tax['version'], Jsonb(tax)))
            for source, name in [('ipo_journal', 'IPO Official Journal'), ('epo_ops', 'EPO Open Patent Services')]:
                c.execute('INSERT INTO sources(id,name,kind,access_method,licence_note) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                          (source, name, 'patent', 'authenticated REST' if source == 'epo_ops' else 'public journal PDF',
                           'Retain attribution and source provenance; EPO OPS fair use applies.' if source == 'epo_ops'
                           else 'Indian Patent Office public journal.'))

            for source, name, kind in [('openalex','OpenAlex','publication'),('csir_nml_live','CSIR-NML project portfolio','rd'),('mines_projects','Ministry of Mines ongoing projects','rd'),('nml_eprints','Eprints@NML (CSIR-NML repository)','publication'),('niscpr_nopr','NIScPR Online Periodical Repository','publication')]:
                c.execute('INSERT INTO sources(id,name,kind,access_method,licence_note) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING', (source,name,kind,'public metadata API' if source == 'openalex' else 'OAI-PMH metadata harvest' if kind == 'publication' else 'public project listing','OpenAlex CC0 metadata' if source == 'openalex' else 'Open-access repository metadata; retain attribution and link to the repository record.' if kind == 'publication' else 'Public institutional project information; retain attribution.'))

    def cursor(self, source, key):
        with self.connection() as c:
            row = c.execute('SELECT state FROM feed_cursors WHERE source_id=%s AND partition_key=%s', (source,key)).fetchone()
            return row['state'] if row else {}

    def revision(self):
        with self.connection() as c:
            return c.execute('SELECT revision FROM feed_revision').fetchone()['revision']

    def snapshot(self,include_context=False):
        with self.connection() as c:
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            revision = c.execute('SELECT revision FROM feed_revision').fetchone()['revision']
            rows = c.execute('SELECT payload FROM records WHERE public_id IS NOT NULL ORDER BY public_id').fetchall()
            aliases = c.execute('SELECT a.alias,r.public_id FROM record_aliases a JOIN records r ON r.id=a.record_id').fetchall()
            result=(revision, [r['payload'] for r in rows], {a['alias']: a['public_id'] for a in aliases})
            if include_context:
                from storage.deployment import deployment_status
                checkpoints=c.execute("SELECT partition_key,metadata FROM ingestion_checkpoints WHERE source_id='openalex'").fetchall()
                return (*result,{'checkpoints':checkpoints,'classifier':deployment_status(c)})
            return result

    def completed(self, source, key):
        with self.connection() as c:
            return c.execute('SELECT 1 FROM ingestion_checkpoints WHERE source_id=%s AND partition_key=%s',
                             (source, key)).fetchone() is not None

    def ingest(self, records, source, partition, *, bootstrap=False, metadata=None, cursor=None):
        """Records, checkpoint, cache revision and alerts share one commit."""
        count = changed = 0
        with self.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK,))
            for rec in records:
                if rec.get('source_id') != source or not rec.get('source_url') or not _date(rec.get('fetched_at')):
                    raise ValueError('record needs a matching source, source_url and valid fetched_at')
                identity = application_identity(rec)
                obs = c.execute('SELECT record_id,content_hash FROM source_observations WHERE source_id=%s AND source_url=%s',
                                (source, rec['source_url'])).fetchone()
                payload = {k: v for k, v in rec.items() if k != 'raw_payload'}
                digest = hashlib.sha256(json.dumps({k: v for k, v in payload.items() if k != 'fetched_at'},
                                                  sort_keys=True).encode()).hexdigest()
                row = c.execute('SELECT id,public_id,identity_key FROM records WHERE identity_key=%s', (identity,)).fetchone()
                if not row and obs:
                    row = c.execute('SELECT id,public_id,identity_key FROM records WHERE id=%s', (obs['record_id'],)).fetchone()
                    if row['identity_key'].startswith(('publication:', 'source:')) and identity.startswith('application:'):
                        c.execute('UPDATE records SET identity_key=%s WHERE id=%s', (identity, row['id']))
                if not row:
                    public_id = record_id(rec)
                    if c.execute('SELECT 1 FROM record_aliases WHERE alias=%s', (public_id,)).fetchone():
                        public_id = f'{source}-{uuid.uuid5(uuid.NAMESPACE_URL, identity)}'
                    row = c.execute('INSERT INTO records(source_id,source_url,fetched_at,kind,title,public_id,identity_key) '
                                    'VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id,public_id,identity_key',
                                    (source, rec['source_url'], _date(rec['fetched_at']), rec.get('kind','patent'),
                                     rec.get('title') or '', public_id, identity)).fetchone()
                    count += 1
                rid = row['id']
                if obs and obs['record_id'] != rid:
                    # A previously unresolved publication was identified later.
                    old_id = obs['record_id']
                    c.execute('UPDATE source_observations SET record_id=%s WHERE record_id=%s', (rid, old_id))
                    c.execute('UPDATE record_aliases SET record_id=%s WHERE record_id=%s', (rid, old_id))
                    c.execute('UPDATE publication_identifiers SET record_id=%s WHERE record_id=%s', (rid, old_id))
                    c.execute('INSERT INTO alert_seen SELECT sub_id,%s FROM alert_seen WHERE record_id=%s ON CONFLICT DO NOTHING', (rid, old_id))
                    c.execute('DELETE FROM alert_events WHERE record_id=%s AND sub_id IN (SELECT sub_id FROM alert_events WHERE record_id=%s)', (old_id, rid))
                    c.execute('UPDATE alert_events SET record_id=%s WHERE record_id=%s', (rid, old_id))
                    c.execute('DELETE FROM records WHERE id=%s', (old_id,))
                c.execute('INSERT INTO source_observations(source_id,source_url,record_id,publication_id,fetched_at,payload,raw_payload,content_hash) '
                          'VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(source_id,source_url) DO UPDATE SET '
                          'record_id=excluded.record_id,publication_id=excluded.publication_id,fetched_at=excluded.fetched_at,'
                          'payload=excluded.payload,raw_payload=excluded.raw_payload,content_hash=excluded.content_hash',
                          (source,rec['source_url'],rid,rec.get('publication_id'),rec['fetched_at'],Jsonb(payload),rec.get('raw_payload'),digest))
                aliases = {row['public_id'], record_id(rec), rec.get('doc_id')}
                for alias in aliases - {None, ''}:
                    c.execute('INSERT INTO record_aliases(alias,record_id) VALUES(%s,%s) ON CONFLICT DO NOTHING', (alias,rid))
                if rec.get('publication_id'):
                    c.execute('INSERT INTO publication_identifiers(identifier,record_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',
                              (rec['publication_id'],rid))
                observations = [o['payload'] for o in c.execute('SELECT payload FROM source_observations WHERE record_id=%s', (rid,))]
                merged = merge_observations(observations, row['public_id'])
                from classify.learned import apply_classifier
                merged = apply_classifier(c,merged)
                c.execute('UPDATE records SET payload=%s,title=%s,abstract=%s,appl_no=%s,applicants=%s,inventors=%s,'
                          'ipc_codes=%s,filing_date=%s,legal_status=NULL,mineral_ids=%s,stage_ids=%s,process_family_ids=%s,'
                          'source_id=%s,source_url=%s,fetched_at=%s WHERE id=%s',
                          (Jsonb(merged), merged.get('title',''), merged.get('abstract'),merged.get('appl_no'),
                           merged.get('applicants',[]),merged.get('inventors',[]),merged.get('ipc_codes',[]),
                           _date(merged.get('filing_date')),merged.get('mineral_ids',[]),merged.get('stage_ids',[]),
                           merged.get('process_family_ids',[]),merged['source_id'],merged['source_url'],
                           _date(merged['fetched_at']),rid))
                # Keep the existing relational organisation graph usable too.
                c.execute('DELETE FROM record_org_links WHERE record_id=%s', (rid,))
                for name in merged.get('orgs',[]):
                    org = c.execute('INSERT INTO organisations(canonical_name) VALUES(%s) ON CONFLICT(canonical_name) '
                                    'DO UPDATE SET canonical_name=excluded.canonical_name RETURNING id', (name,)).fetchone()
                    c.execute('INSERT INTO record_org_links(record_id,org_id,role) VALUES(%s,%s,%s)', (rid,org['id'],'author_affil' if merged.get('kind') == 'publication' else 'applicant'))
                changed += not obs or obs['content_hash'] != digest
            if cursor:
                c.execute('INSERT INTO feed_cursors(source_id,partition_key,state) VALUES(%s,%s,%s) ON CONFLICT(source_id,partition_key) DO UPDATE SET state=excluded.state,updated_at=now()', (source,cursor[0],Jsonb(cursor[1])))
            fired = self._check(c, suppress=bootstrap)
            c.execute('UPDATE feed_revision SET revision=revision+1')
            c.execute('INSERT INTO ingestion_checkpoints(source_id,partition_key,metadata) VALUES(%s,%s,%s) '
                      'ON CONFLICT(source_id,partition_key) DO UPDATE SET completed_at=now(),metadata=excluded.metadata',
                      (source,partition,Jsonb(metadata or {})))
        return {'new': count, 'changed': changed, 'alerts': len(fired)}

    def start_run(self, source):
        with self.connection() as c:
            return c.execute('INSERT INTO ingestion_runs(source_id) VALUES(%s) RETURNING id', (source,)).fetchone()['id']

    def finish_run(self, run_id, status, details):
        with self.connection() as c:
            c.execute('UPDATE ingestion_runs SET status=%s,details=%s,finished_at=now() WHERE id=%s',
                      (status,Jsonb(details),run_id))

    def subscribe(self, mineral=None, stage=None, kind=None, q='', known_records=None):
        sub = {'id': f'sub-{uuid.uuid4()}', 'mineral': mineral, 'stage': stage, 'kind': kind, 'q': q or ''}
        with self.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK,))
            c.execute('INSERT INTO alert_subscriptions(id,criteria) VALUES(%s,%s)', (sub['id'],Jsonb(sub)))
            c.execute('INSERT INTO alert_seen SELECT %s,id FROM records', (sub['id'],))
        return sub

    @staticmethod
    def _check(c, suppress=False):
        fired = []
        for subrow in c.execute('SELECT id,criteria FROM alert_subscriptions').fetchall():
            sub = subrow['criteria']
            rows = c.execute('SELECT id,public_id,payload FROM records r WHERE public_id IS NOT NULL AND NOT EXISTS '
                             '(SELECT 1 FROM alert_seen s WHERE s.sub_id=%s AND s.record_id=r.id)', (sub['id'],)).fetchall()
            for row in rows:
                c.execute('INSERT INTO alert_seen VALUES(%s,%s) ON CONFLICT DO NOTHING', (sub['id'],row['id']))
                if not suppress and AlertStore._matches(sub,row['payload']):
                    hit = c.execute('INSERT INTO alert_events(sub_id,record_id,title) VALUES(%s,%s,%s) '
                                    'ON CONFLICT DO NOTHING RETURNING id',
                                    (sub['id'],row['id'],row['payload'].get('title',''))).fetchone()
                    if hit:
                        fired.append({'sub_id':sub['id'],'record_id':row['public_id'],'title':row['payload'].get('title','')})
        return fired

    def check(self, records=None):
        with self.connection() as c:
            c.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK,))
            return self._check(c)

    def events(self, limit=100):
        with self.connection() as c:
            return [dict(r, created_at=r['created_at'].isoformat()) for r in c.execute(
                'SELECT e.id,e.sub_id,r.public_id AS record_id,e.title,e.created_at FROM alert_events e '
                'JOIN records r ON r.id=e.record_id ORDER BY e.id DESC LIMIT %s', (limit,))]

    def status(self):
        with self.connection() as c:
            sources = []
            for source in ('ipo_journal','epo_ops','openalex','csir_nml_live','mines_projects','nml_eprints','niscpr_nopr'):
                run = c.execute('SELECT status,started_at,finished_at,details FROM ingestion_runs '
                                'WHERE source_id=%s ORDER BY started_at DESC LIMIT 1', (source,)).fetchone()
                last = c.execute("SELECT max(finished_at) AS t FROM ingestion_runs WHERE source_id=%s AND status='success'", (source,)).fetchone()['t']
                count = c.execute('SELECT count(DISTINCT record_id) AS n FROM source_observations WHERE source_id=%s', (source,)).fetchone()['n']
                sources.append({'source_id':source,'records':count,'status':run['status'] if run else 'not_run',
                                'last_success':last.isoformat() if last else None,
                                'stale':last is None or dt.datetime.now(dt.timezone.utc)-last > dt.timedelta(hours=36),
                                'details':run['details'] if run else {}})
            usage = c.execute('SELECT * FROM ops_usage ORDER BY week_start DESC LIMIT 1').fetchone()
            return {'mode':'postgres','revision':c.execute('SELECT revision FROM feed_revision').fetchone()['revision'],
                    'sources':sources, 'ops_usage':json.loads(json.dumps(usage,default=str)) if usage else None}

    def quota_state(self, week):
        with self.connection() as c:
            return c.execute('SELECT * FROM ops_usage WHERE week_start=%s', (week,)).fetchone() or {}

    def account_usage(self, week, size, server_bytes=0, deferred_until=None):
        with self.connection() as c:
            c.execute('INSERT INTO ops_usage(week_start,bytes_used,server_bytes,deferred_until) VALUES(%s,%s,%s,%s) '
                      'ON CONFLICT(week_start) DO UPDATE SET bytes_used=ops_usage.bytes_used+excluded.bytes_used,'
                      'server_bytes=greatest(ops_usage.server_bytes,excluded.server_bytes),'
                      'deferred_until=excluded.deferred_until', (week,size,server_bytes,deferred_until))
