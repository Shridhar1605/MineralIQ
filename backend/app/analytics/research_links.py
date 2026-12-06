"""Explainable research relationships; inferred matches never establish transfer."""
import collections
import datetime as dt
import hashlib
import heapq
import re
from psycopg.types.json import Jsonb
from ingest.research import normalize_doi

METHOD='evidence-v1'
STOP=set('the a an and or of for to from with by in on using based study development process method system synthesis properties application materials metal metals extraction recovery india novel'.split())


def words(r):
    return {w for w in re.findall(r'[a-z][a-z0-9]{3,}',r.get('title','').lower()) if w not in STOP}


def derive_links(records, per_record=10):
    records={r['doc_id']:r for r in records if r.get('relevance')!='out_of_scope'}
    postings=collections.defaultdict(set)
    dois={normalize_doi(r.get('doi')):i for i,r in records.items() if r.get('doi')}
    refs={r.get('project_reference'):i for i,r in records.items() if r.get('project_reference')}
    applications={re.sub(r'\W','',str(r.get('appl_no',''))):i for i,r in records.items() if r.get('kind')=='patent' and r.get('appl_no')}
    tokenized={i:words(r) for i,r in records.items()}
    for i,r in records.items():
        if r.get('kind') in ('patent','publication'):
            for token in tokenized[i]:postings[token].add(i)
    output={}
    def add(a,b,relation,score,evidence):
        if a==b:return
        if (a,b) in output and output[(a,b)]['relation']=='explicit_reference':return
        evidence['input_hash']=hashlib.sha256((METHOD+relation+str(evidence)+'\n'+'\n'.join(str(records[i].get(k,'')) for i in (a,b) for k in ('title','abstract','mineral_ids','stage_ids','orgs'))).encode()).hexdigest()
        output[(a,b)]={'from':a,'to':b,'relation':relation,'method':METHOD,'score':score,'evidence':evidence}
    for i,r in records.items():
        text=r.get('title','')+' '+r.get('abstract','')
        if r.get('kind')=='patent':
            for raw in re.findall(r'10\.\d{4,9}/[^\s<>"\]]+',text,re.I):
                doi=normalize_doi(raw.rstrip(').,;'))
                if doi in dois:add(dois[doi],i,'explicit_reference',1.0,{'doi':doi,'source_record':i,'source_url':r.get('source_url'),'meaning':'Patent text references this DOI; not evidence of technology transfer.'})
        else:
            for raw in re.findall(r'\b(?:IN[ .-]?)?(20\d{10})\b',text):
                if raw in applications:add(i,applications[raw],'explicit_reference',1.0,{'application':raw,'source_url':r.get('source_url'),'meaning':'Research source contains the application identifier.'})
            for ref in re.findall(r'SNTMOM/\d+/\d{4}',text):
                if ref in refs:add(refs[ref],i,'explicit_reference',1.0,{'project_reference':ref,'source_url':r.get('source_url')})
    for i,r in records.items():
        if r.get('kind')=='patent':continue
        counts=collections.Counter()
        # Broad tokens cannot produce a quadratic corpus cross-product.
        for token in tokenized[i]:
            if len(postings[token])<=1000:counts.update(postings[token])
        scored=[]
        for j,n in counts.items():
            if n<3:continue
            patent=records[j]
            if j==i or (r.get('kind')=='publication' and patent.get('kind')!='patent'):continue
            minerals=set(r.get('mineral_ids',[])) & set(patent.get('mineral_ids',[]))
            stages=set(r.get('stage_ids',[])) & set(patent.get('stage_ids',[]))
            orgs=set(r.get('orgs',[])) & set(patent.get('orgs',[]))
            if not minerals or not (stages or orgs):continue
            shared=tokenized[i]&tokenized[j]
            similarity=len(shared)/max(1,len(tokenized[i]|tokenized[j]))
            if similarity<0.15:continue
            score=round(similarity+0.1*bool(orgs)+0.05*bool(stages),4)
            scored.append((score,j,shared,minerals,stages,orgs))
        for score,j,shared,minerals,stages,orgs in heapq.nsmallest(per_record,scored,key=lambda x:(-x[0],x[1])):
            add(i,j,'candidate',score,{'shared_title_terms':sorted(shared),'shared_minerals':sorted(minerals),
                'shared_stages':sorted(stages),'shared_organisations':sorted(orgs),
                'meaning':'Inferred topical similarity; unreviewed. Score is a heuristic, not a probability.',
                'from_url':r.get('source_url'),'to_url':records[j].get('source_url')})
    return list(output.values())


def rebuild_links(repository):
    # Keep snapshot and derived edges on the same revision, retry if ingestion commits.
    revision,records,_=repository.snapshot()
    links=derive_links(records)
    with repository.connection() as c:
        c.execute('SELECT pg_advisory_xact_lock(%s)',(732941,))
        if c.execute('SELECT revision FROM feed_revision').fetchone()['revision']!=revision:
            raise ValueError('Corpus changed while linking; retry required')
        write_links(c,links,revision)
    return {'links':len(links),'input_revision':revision,'method':METHOD}


def write_links(c,links,revision):
    """Use the caller's transaction, including during classifier deployment."""
    ids={r['public_id']:r['id'] for r in c.execute('SELECT id,public_id FROM records WHERE public_id IS NOT NULL')}
    c.execute('DELETE FROM record_relationships WHERE method=%s',(METHOD,))
    with c.cursor() as cursor:
        cursor.executemany('INSERT INTO record_relationships(from_id,to_id,relation,method,score,evidence,input_revision) VALUES(%s,%s,%s,%s,%s,%s,%s)',
            [(ids[l['from']],ids[l['to']],l['relation'],METHOD,l['score'],Jsonb(l['evidence']),revision) for l in links])
    c.execute('INSERT INTO ingestion_checkpoints(source_id,partition_key,metadata) VALUES(%s,%s,%s) ON CONFLICT(source_id,partition_key) DO UPDATE SET completed_at=now(),metadata=excluded.metadata',
        ('research_links','latest',Jsonb({'input_revision':revision,'links':len(links),'method':METHOD})))


def list_links(repository, record=None, limit=20, offset=0, q=None, mineral=None, stage=None,
               relation=None, review_state=None, ai_state=None):
    """Filter before pagination; assessments are scoped to the current evidence hash."""
    with repository.connection() as c:
        where = []
        args = []
        if record:
            row = c.execute('SELECT record_id FROM record_aliases WHERE alias=%s', (record,)).fetchone()
            if not row: return {'count': 0, 'results': [], 'offset': offset, 'limit': limit}
            where.append('(l.from_id=%s OR l.to_id=%s)'); args.extend([row['record_id'], row['record_id']])
        if q:
            where.append('(a.title ILIKE %s OR b.title ILIKE %s)'); args.extend(['%' + q + '%'] * 2)
        if mineral:
            where.append('(%s=ANY(a.mineral_ids) OR %s=ANY(b.mineral_ids))'); args.extend([mineral] * 2)
        if stage:
            where.append('(%s=ANY(a.stage_ids) OR %s=ANY(b.stage_ids))'); args.extend([stage] * 2)
        if relation:
            where.append('l.relation=%s'); args.append(relation)
        if review_state:
            where.append("COALESCE(human.state, 'unreviewed')=%s"); args.append(review_state)
        if ai_state:
            where.append("COALESCE(ai.state, 'unreviewed')=%s"); args.append(ai_state)
        prefix = """WITH human AS MATERIALIZED (
          SELECT t.input->>'from_id' AS from_id, t.input->>'to_id' AS to_id, t.input->'evidence'->>'input_hash' AS hash,
             CASE WHEN bool_and((r.labels->>'supported')::boolean) THEN 'supported'
             WHEN bool_and(NOT (r.labels->>'supported')::boolean) THEN 'rejected' ELSE 'disputed' END AS state
          FROM quality_reviews r JOIN quality_tasks t ON t.id=r.task_id WHERE t.kind='link'
          GROUP BY 1,2,3
        ), ai AS MATERIALIZED (
          SELECT DISTINCT ON (t.input->>'from_id', t.input->>'to_id', t.input->'evidence'->>'input_hash')
             t.input->>'from_id' AS from_id,t.input->>'to_id' AS to_id,t.input->'evidence'->>'input_hash' AS hash,
             CASE WHEN p.assessment->>'decision'='insufficient_evidence' OR
             (co.assessment IS NOT NULL AND ((p.assessment->>'decision') IS DISTINCT FROM (co.assessment->>'decision') OR
             (p.assessment->'labels'->'supported') IS DISTINCT FROM (co.assessment->'labels'->'supported'))) THEN 'uncertain'
             WHEN (p.assessment->'labels'->>'supported')::boolean THEN 'supported' ELSE 'not_supported' END AS state,
             p.assessment, co.assessment AS consistency
          FROM ai_review_tasks t JOIN ai_assessments p ON p.run_id=t.run_id AND p.task_id=t.id AND p.pass='primary'
          LEFT JOIN ai_assessments co ON co.run_id=t.run_id AND co.task_id=t.id AND co.pass='consistency'
          WHERE t.kind='link' ORDER BY t.input->>'from_id', t.input->>'to_id', t.input->'evidence'->>'input_hash', p.created_at DESC
        ) """
        source = """ FROM record_relationships l
          JOIN records a ON a.id=l.from_id JOIN records b ON b.id=l.to_id
          LEFT JOIN human ON human.from_id=a.public_id AND human.to_id=b.public_id AND human.hash=l.evidence->>'input_hash'
          LEFT JOIN ai ON ai.from_id=a.public_id AND ai.to_id=b.public_id AND ai.hash=l.evidence->>'input_hash'
        """
        condition = ' WHERE ' + ' AND '.join(where) if where else ''
        count = c.execute(prefix + 'SELECT count(*) AS n' + source + condition, args).fetchone()['n']
        rows = c.execute(prefix + """SELECT a.public_id AS from_id,b.public_id AS to_id,a.title AS from_title,b.title AS to_title,
           a.kind AS from_kind,b.kind AS to_kind,a.payload->>'publication_date' AS from_date,b.payload->>'publication_date' AS to_date,
           a.payload->'orgs' AS from_orgs,b.payload->'orgs' AS to_orgs,
           l.relation,l.method,l.score,l.evidence,l.input_revision,
           COALESCE(human.state,'unreviewed') AS review_state, ai.state AS ai_state,ai.assessment AS ai_assessment, ai.consistency
        """ + source + condition + " ORDER BY (l.relation='explicit_reference') DESC,l.score DESC,a.public_id,b.public_id,l.method LIMIT %s OFFSET %s", args + [limit, offset]).fetchall()
        for row in rows:
            consistency = row.pop('consistency')
            if row['ai_assessment'] and consistency:
                from quality.ai_review import conflict
                if conflict(row['ai_assessment'], consistency):
                    row['ai_assessment'] = {**row['ai_assessment'], 'decision': 'insufficient_evidence', 'consistency_conflict': True}
                    row['ai_state'] = 'uncertain'
        return {'count': count, 'results': rows, 'offset': offset, 'limit': limit}
