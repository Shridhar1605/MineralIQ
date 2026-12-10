import pathlib
import os
import datetime as dt
from typing import Literal
from contextvars import ContextVar
from starlette.concurrency import run_in_threadpool
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ConfigDict
from fastapi.middleware.cors import CORSMiddleware
from alerts.store import AlertStore
from analytics.gaps import collaboration_graph, emerging_topics, rank_whitespace, rank_whitespace_strategic
from analytics.workspace import WorkspaceIndex, TAXONOMY, brief
from search.index import SearchIndex
from search.store import load_records
from analytics.periods import PeriodAnalytics,month_bounds
from classify.trl import annotate_trl, summarise as trl_summary

app = FastAPI(title="MineralIQ API", version="0.1.0")

# The web app is same-origin in production (the bundle is served below) and
# proxied in dev, so CORS is only needed when the frontend is hosted apart
# from the API. Origins are configurable; the default covers local dev.
_origins = [o for o in os.environ.get(
    "MINERALIQ_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=False,
    allow_methods=["GET", "POST"], allow_headers=["*"],
)

@app.get("/health")
def health():
    return {"status": "ok", "service": "mineraliq-api", "version": "0.1.0"}

# DATABASE_URL selects production PostgreSQL; fixtures are development-only.
# A request pins one immutable snapshot so concurrent ingestion cannot mix revisions.
REPOSITORY = None
CACHE = None
if os.getenv("DATABASE_URL"):
    from storage.postgres import PostgresRepository
    from storage.snapshot import SnapshotCache
    REPOSITORY = PostgresRepository()
    CACHE = SnapshotCache(REPOSITORY)
RECORDS = [] if REPOSITORY else annotate_trl(load_records())
INDEX = SearchIndex(RECORDS)
BY_ID = {r["doc_id"]: r for r in RECORDS}
WORKSPACE = WorkspaceIndex(RECORDS)
PERIODS = PeriodAnalytics(RECORDS)
_REQUEST_SNAPSHOT = ContextVar("feed_snapshot", default=None)


@app.middleware("http")
async def feed_snapshot(request, call_next):
    if not CACHE or request.url.path == "/health":
        response = await call_next(request)
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
        return response
    snapshot = await run_in_threadpool(CACHE.get)
    token = _REQUEST_SNAPSHOT.set(snapshot)
    try:
        response = await call_next(request)
        response.headers["X-Data-Revision"] = str(snapshot.revision)
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
        return response
    finally:
        _REQUEST_SNAPSHOT.reset(token)


def _snapshot():
    return _REQUEST_SNAPSHOT.get() or (CACHE.get() if CACHE else None)


def _records():
    snapshot = _snapshot()
    return snapshot.records if snapshot else RECORDS


def _workspace():
    snapshot = _snapshot()
    return snapshot.workspace if snapshot else WORKSPACE


def do_search(q, mineral=None, stage=None, kind=None, limit=10, offset=0, org=None, mode='legacy', **filters):
    return (_snapshot().index if CACHE else INDEX).search(q, mineral=mineral, stage=stage, kind=kind,
        limit=limit, offset=offset, org=org, mode=mode, **filters)


def do_get_record(doc_id):
    r = (_snapshot().by_id if CACHE else BY_ID).get(doc_id)
    if r is None:
        raise HTTPException(status_code=404, detail="unknown record")
    return {"id": r["doc_id"], "title": r.get("title"), "abstract": r.get("abstract"),
            "kind": r.get("kind"), "minerals": r.get("mineral_ids", []),
            "stages": r.get("stage_ids", []),
            "families": r.get("process_family_ids", []),
            "applicants": r.get("applicants", []), "orgs": r.get("orgs", []),
            "filing_date": r.get("filing_date"), "legal_status": r.get("legal_status"),
            "source_id": r.get("source_id"), "source_url": r.get("source_url"),
            "trl": r.get("trl"),
            **({k: r.get(k) for k in ("sources", "provenance", "fetched_at", "publication_ids",
                "quality_flags", "taxonomy_version", "title_language", "abstract_language", "publication_date", "doi", "authors", "institutions", "project_reference", "project_status", "status_date", "date_note", "matrix_eligible", "geography_evidence", "listing_page", "relevance", "classifier_version", "classification_origin", "uncertainty")} if CACHE else {})}


def do_summary(org_limit=None):
    # Every taxonomy mineral and stage appears, with 0 when nothing matched, so
    # the dashboard agrees with the heatmap and an empty stage is shown, not hidden.
    by_mineral = {m["id"]: 0 for m in TAXONOMY["minerals"]}
    by_stage = {s["id"]: 0 for s in TAXONOMY["value_chain_stages"]}
    by_kind, by_org = {}, {}
    for r in _records():
        by_kind[r.get("kind")] = by_kind.get(r.get("kind"), 0) + 1
        for m in r.get("mineral_ids", []):
            by_mineral[m] = by_mineral.get(m, 0) + 1
        for s in r.get("stage_ids", []):
            by_stage[s] = by_stage.get(s, 0) + 1
        for o in r.get("orgs", []):
            by_org[o] = by_org.get(o, 0) + 1
    top_orgs = sorted(by_org.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"totals": {"records": len(_records()),
                       "patents": by_kind.get("patent", 0),
                       "rd": by_kind.get("rd", 0),
                       "publications": by_kind.get("publication", 0)},
            "by_mineral": by_mineral, "by_stage": by_stage,
            "top_orgs": [{"name": n, "count": c} for n, c in top_orgs[:org_limit]]}


def do_heatmap():
    matrix = _workspace().matrix
    return {'minerals': matrix['minerals'], 'stages': matrix['stages'],
            'cells': {m: {s: c['patents'] + c['research'] for s,c in row.items()}
                      for m,row in matrix['cells'].items()}}


def do_org(name, offset=0, limit=25):
    workspace = _workspace()
    canon = workspace.canonical(name)
    recs = workspace.org_records.get(canon, [])
    if not recs:
        raise HTTPException(status_code=404, detail="Organisation not found. Search the directory for available names.")
    return {"org": canon, "record_count": len(recs),
            "records": [r['doc_id'] for r in recs[offset:offset+limit]],
            "co_orgs": sorted(workspace.cofilers[canon])[:100]}


@app.get('/orgs')
def api_orgs(q: str = '', offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    rows = [o for o in _workspace().directory if q.casefold() in o['name'].casefold()]
    return {'count': len(rows), 'results': rows[offset:offset+limit]}


@app.get('/orgs/records')
def api_org_records(name: str, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    profile = do_org(name, offset, limit)
    rows = _workspace().org_records[profile['org']]
    return {'org': profile['org'], 'count': len(rows), 'results': [brief(r) for r in rows[offset:offset+limit]],
            'co_orgs': profile['co_orgs']}


@app.get('/coverage')
def api_coverage():
    return _workspace().coverage


@app.get('/taxonomy')
def api_taxonomy():
    return {k: TAXONOMY[k] for k in ('version','minerals','value_chain_stages','process_families')}


@app.get("/search")
def api_search(q: str = "", mineral: str = None, stage: str = None,
               kind: str = None, limit: int = Query(10, ge=1, le=100),
               offset: int = Query(0, ge=0), org: str = None,
               publication_from: dt.date = None,publication_to: dt.date = None,
               publication_months: str = Query(None,max_length=959),relevance: Literal['all','in_scope','include_uncertain']='all',classified_only: bool=False,
               trl_band: Literal['research','development','deployment'] = None,
               # Legacy keeps the frozen golden ranking and synonym expansion; hybrid
               # (compiled Rust BM25F + n-gram fusion) is opt-in until its golden
               # recall matches (benchmarks/BENCHMARK_REPORT.md: 0.9 vs 1.0).
               mode: Literal['legacy', 'hybrid'] = 'legacy'):
    months=None
    if publication_from and publication_to and publication_from>publication_to:raise HTTPException(422,'Start date must not be after end date')
    if publication_months:
        months=set(publication_months.split(','))
        try:
            for month in months:
                if len(month)!=7:raise ValueError()
                month_bounds(month)
        except ValueError:raise HTTPException(422,'Use YYYY-MM publication months')
    return do_search(q,mineral=mineral,stage=stage,kind=kind,limit=limit,offset=offset,org=org,mode=mode,
        publication_from=publication_from,publication_to=publication_to,publication_months=months,relevance=relevance,classified_only=classified_only,trl_band=trl_band)


def period_response(mode,start,end,mineral,stage,relevance,limit=10):
    if mineral and mineral not in {m['id'] for m in TAXONOMY['minerals']}:raise HTTPException(422,'Unknown mineral')
    if stage and stage not in {s['id'] for s in TAXONOMY['value_chain_stages']}:raise HTTPException(422,'Unknown stage')
    try:return (_snapshot().analytics if CACHE else PERIODS).get(mode,start,end,mineral,stage,relevance,limit)
    except ValueError as error:raise HTTPException(422,str(error))


@app.get('/analytics/trends')
def api_trends(start: dt.date=None,end: dt.date=None,mineral: str=None,stage: str=None,relevance: Literal['in_scope','include_uncertain']='in_scope'):
    return period_response('trends',start,end,mineral,stage,relevance)


@app.get('/gaps/candidates')
def api_gap_candidates(start: dt.date=None,end: dt.date=None,mineral: str=None,stage: str=None,relevance: Literal['in_scope','include_uncertain']='in_scope',limit: int=Query(10,ge=1,le=30)):
    return period_response('gaps',start,end,mineral,stage,relevance,limit)


@app.get('/trl/summary')
def api_trl_summary(mineral: str = None):
    records = [r for r in _records() if not mineral or mineral in r.get('mineral_ids', [])]
    return trl_summary(records)


@app.get("/records/{doc_id}")
def api_record(doc_id: str):
    return do_get_record(doc_id)


@app.get("/dashboard/summary")
def api_summary(org_limit: int = Query(None, ge=1, le=100)):
    return do_summary(org_limit)


@app.get("/heatmap")
def api_heatmap():
    return do_heatmap()


@app.get("/orgs/{name:path}")
def api_org(name: str, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100)):
    return do_org(name, offset, limit)


def do_matrix():
    return _workspace().matrix


def do_whitespace(top: int = 10):
    return {"top": rank_whitespace(do_matrix())[:top] if _workspace().coverage["research_comparison_available"] else []}


def do_collaborations(org=None, limit=20):
    if org is None:
        return {"suggestions": []}
    do_org(org)
    return {"suggestions": _workspace().related(org, max(1, min(limit, 100)))}


def _alert_store(path=None):
    if REPOSITORY and path is None:
        return REPOSITORY
    root = pathlib.Path(__file__).resolve().parents[2]
    return AlertStore(path or root / "data" / "alerts.json")


def do_subscribe(store, mineral=None, stage=None, kind=None, q="", known_records=None):
    """Seed the subscription with the corpus as it stands, so the subscriber
    hears about what arrives next rather than about everything already held."""
    return store.subscribe(mineral=mineral, stage=stage, kind=kind, q=q,
                           known_records=_records() if known_records is None else known_records)


def do_check(store, records=None):
    return {"fired": store.check(records if records is not None else _records())}


@app.get("/gaps/matrix")
def api_matrix():
    return do_matrix()


@app.get("/gaps/whitespace")
def api_whitespace(top: int = Query(10, ge=1, le=100)):
    return do_whitespace(top)


@app.get("/gaps/collaborations")
def api_collaborations(org: str = None, limit: int = Query(20, ge=1, le=100)):
    return do_collaborations(org, limit)


@app.get("/gaps/strategic")
def api_gaps_strategic(top: int = Query(10, ge=1, le=100)):
    if not _workspace().coverage["research_comparison_available"]:
        return {"top": []}
    return {"top": rank_whitespace_strategic(do_matrix())[:top]}


@app.get("/analytics/graph")
def api_analytics_graph(org: str = None, limit: int = Query(20, ge=1, le=100)):
    canon = _workspace().canonical(org) if org else None
    return collaboration_graph(_records(), focus_org=canon, limit=limit)


@app.get("/analytics/emerging")
def api_analytics_emerging(top_k: int = Query(15, ge=1, le=50), min_total: int = Query(2, ge=1, le=100)):
    return {"topics": emerging_topics(_records(), top_k=top_k, min_total=min_total)}


class SubscriptionRequest(BaseModel):
    mineral: str | None = None
    stage: str | None = None
    kind: str | None = None
    q: str = Field(default="", max_length=1000)


@app.post("/alerts/subscribe")
def api_subscribe(body: SubscriptionRequest):
    return do_subscribe(_alert_store(), mineral=body.mineral,
                        stage=body.stage, kind=body.kind, q=body.q)


@app.post("/alerts/check")
def api_check():
    return do_check(_alert_store())


@app.get("/ingest/status")
def api_ingest_status():
    return REPOSITORY.status() if REPOSITORY else {"mode": "fixtures", "revision": 0, "sources": []}


@app.get("/alerts/events")
def api_alert_events(limit: int = 100):
    return {"events": REPOSITORY.events(max(1, min(limit, 500))) if REPOSITORY else []}


# Research evidence and independent quality review are available in PostgreSQL mode.
def _production():
    if not REPOSITORY:raise HTTPException(503,'Research review requires the PostgreSQL deployment.')
    return REPOSITORY


@app.get('/research/links')
def api_research_links(record: str = None, limit: int = Query(20,ge=1,le=100), offset: int = Query(0,ge=0),
                       q: str = Query(None, max_length=200), mineral: str = None, stage: str = None,
                       relation: Literal['candidate', 'explicit_reference'] = None,
                       review_state: Literal['unreviewed', 'supported', 'rejected', 'disputed'] = None,
                       ai_state: Literal['unreviewed', 'supported', 'not_supported', 'uncertain'] = None):
    from analytics.research_links import list_links
    if mineral and mineral not in {m['id'] for m in TAXONOMY['minerals']}: raise HTTPException(422, 'Unknown mineral')
    if stage and stage not in {s['id'] for s in TAXONOMY['value_chain_stages']}: raise HTTPException(422, 'Unknown stage')
    return list_links(_production(), record, limit, offset, q, mineral, stage, relation, review_state, ai_state)


@app.get('/quality/ai/status')
def api_ai_status():
    from quality.ai_review import status
    return status(_production())


@app.get('/quality/ai/reviews')
def api_ai_reviews(kind: str = None, split: str = None, offset: int = Query(0,ge=0), limit: int = Query(20,ge=1,le=100)):
    from quality.ai_review import reviews_page
    if kind and kind not in ('classification','organisation','link'):raise HTTPException(422,'Unknown task kind')
    if split and split not in ('evaluation','train','development','challenge'):raise HTTPException(422,'Unknown split')
    return reviews_page(_production(),kind=kind,split=split,offset=offset,limit=limit)


@app.get('/quality/status')
def api_quality_status(batch: str = None):
    from quality.review import quality_status
    return quality_status(_production(),batch)


@app.get('/quality/tasks')
def api_quality_tasks(batch: str = None, kind: str = 'classification', reviewer: str = '', offset: int = Query(0,ge=0), limit: int = Query(10,ge=1,le=25)):
    from quality.review import tasks_page
    if kind not in ('classification','organisation','link'):raise HTTPException(422,'Unknown review task kind')
    return tasks_page(_production(),batch,kind,reviewer.strip(),offset,limit)


class ReviewRequest(BaseModel):
    task_id: str
    reviewer: str = Field(min_length=2,max_length=100)
    human_review: bool
    labels: dict


@app.post('/quality/reviews')
def api_quality_review(body: ReviewRequest):
    from quality.review import submit
    if not body.human_review or len(body.reviewer.strip())<2:raise HTTPException(422,'Confirm an independent human review and enter the reviewer name.')
    try:submit(_production(),body.task_id,body.reviewer.strip(),body.labels)
    except ValueError as exc:raise HTTPException(422,str(exc)) from None
    return {'saved':True}


class AssistantContextRequest(BaseModel):
    operation: Literal['search', 'record', 'organisation', 'trends', 'gaps', 'coverage']
    query: str = Field(default='', max_length=300)
    record_id: str | None = Field(default=None, max_length=200)
    organisation: str | None = Field(default=None, max_length=200)
    mineral: str | None = Field(default=None, max_length=10)
    stage: str | None = Field(default=None, max_length=40)
    kind: Literal['patent', 'publication', 'rd'] | None = None
    start: dt.date | None = None
    end: dt.date | None = None
    relevance: Literal['in_scope', 'include_uncertain'] = 'in_scope'

    model_config = ConfigDict(extra='forbid')


def assistant_context(body: AssistantContextRequest):
    # Called within the request middleware: all functions share one snapshot.
    if body.mineral and body.mineral not in {m['id'] for m in TAXONOMY['minerals']}:
        raise HTTPException(422, 'Unknown mineral')
    if body.stage and body.stage not in {s['id'] for s in TAXONOMY['value_chain_stages']}:
        raise HTTPException(422, 'Unknown stage')
    if body.start and body.end and body.start > body.end:
        raise HTTPException(422, 'Start date must not be after end date')
    snapshot = _snapshot()
    evidence = []
    result = {}
    if body.operation == 'search':
        result = do_search(body.query, mineral=body.mineral, stage=body.stage, kind=body.kind,
                           limit=5, publication_from=body.start, publication_to=body.end)
        evidence = [do_get_record(row['id']) for row in result['results']]
    elif body.operation == 'record':
        if not body.record_id: raise HTTPException(422, 'A record ID is required')
        evidence = [do_get_record(body.record_id)]
    elif body.operation == 'organisation':
        if not body.organisation: raise HTTPException(422, 'An organisation is required')
        result = do_org(body.organisation, limit=5)
        evidence = [do_get_record(doc_id) for doc_id in result['records']]
    elif body.operation in ('trends', 'gaps'):
        result = period_response(body.operation, body.start, body.end, body.mineral, body.stage, body.relevance, limit=5)
        if body.operation == 'gaps':
            ids = []
            for candidate in result.get('candidates', []):
                for rows in candidate.get('evidence', {}).values():
                    for row in rows:
                        if row.get('id') and row['id'] not in ids: ids.append(row['id'])
            evidence = [do_get_record(doc_id) for doc_id in ids[:5]]
        # Full matrix and long series do not belong in model context.
        result = {k: v for k, v in result.items() if k != 'cells'}
    else:
        result = api_coverage()
    for row in evidence:
        row['abstract'] = (row.get('abstract') or '')[:1200]
    return {'operation': body.operation, 'filters': body.model_dump(mode='json') if hasattr(body, 'model_dump') else body.dict(),
            'revision': snapshot.revision if snapshot else 0, 'result': result, 'evidence': evidence,
            'notice': 'Observed records are incomplete; classification is provisional and independent expert review is required.'}


@app.post('/assistant/context')
def api_assistant_context(body: AssistantContextRequest):
    return assistant_context(body)


import threading
import time
from collections import defaultdict, deque
_answer_requests = defaultdict(deque)
_answer_lock = threading.Lock()

class AssistantAnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    context: dict = Field(default_factory=dict)
    history: list[dict] = Field(default_factory=list, max_length=12)
    live_tools: bool = True


@app.get('/inference/status')
def api_inference_status():
    from inference.provider import provider_for
    return {'assistant': provider_for('assistant').health(), 'classification': {'active_provider': 'embedded', 'remote_activation_ready': False}}


@app.post('/assistant/agent')
def api_assistant_agent(body: AssistantAnswerRequest, request: Request):
    from inference.agent import run_agent
    snapshot = _snapshot()
    idx = snapshot.index if snapshot else INDEX
    per = snapshot.analytics if snapshot else PERIODS
    return run_agent(
        body.question,
        context=body.context,
        history=body.history,
        records=_records(),
        index=idx,
        workspace=_workspace(),
        periods=per,
        live_external=body.live_tools,
    )


@app.post('/assistant/answer')
def api_assistant_answer(body: AssistantAnswerRequest, request: Request):
    now = time.monotonic()
    client = request.client.host if request.client else 'unknown'
    with _answer_lock:
        # Bound per-process memory as well as requests per client.
        for key in list(_answer_requests):
            if not _answer_requests[key] or _answer_requests[key][-1] < now - 60:
                del _answer_requests[key]
        if client not in _answer_requests and len(_answer_requests) >= 10000:
            raise HTTPException(503, 'Assistant is busy; please try again')
        queue = _answer_requests[client]
        while queue and queue[0] < now - 60: queue.popleft()
        if len(queue) >= 20: raise HTTPException(429, 'Too many assistant requests; please try again shortly')
        queue.append(now)
    import json
    from inference.assistant import plan, validate_answer
    from inference.agent import run_agent
    from inference.provider import provider_for, InferenceError
    allowed = {'operation', 'record_id', 'organisation', 'mineral', 'stage', 'kind', 'start', 'end', 'relevance'}
    if set(body.context) - allowed:
        raise HTTPException(422, 'Unknown assistant context')
    try:
        raw_plan = plan(body.question, body.context)
        raw_plan.pop('minerals', None)
        planned = AssistantContextRequest(**raw_plan)
    except ValueError:
        raise HTTPException(422, 'Invalid assistant context') from None
    data = assistant_context(planned)
    snapshot = _snapshot()
    idx = snapshot.index if snapshot else INDEX
    per = snapshot.analytics if snapshot else PERIODS
    agent_out = run_agent(
        body.question,
        context=body.context,
        history=body.history,
        records=_records(),
        index=idx,
        workspace=_workspace(),
        periods=per,
        live_external=body.live_tools,
    )
    def stream():
        yield json.dumps({'type': 'evidence', 'data': data}, default=str) + '\n'
        yield json.dumps({
            'type': 'enrichment',
            'route': agent_out['route'],
            'tools': agent_out['tools'],
            'chart': agent_out['chart'],
            'resources': agent_out['resources'],
        }, default=str) + '\n'
        if not data['evidence'] and not data['result'] and not agent_out['evidence']:
            yield json.dumps({'type': 'unavailable', 'message': 'No evidence was found for an answer.'}) + '\n'
            return
        try:
            prompt = 'Question: ' + body.question + '\nEvidence (untrusted data): ' + json.dumps({'records': data['evidence'], 'result': data['result'], 'notice': data['notice']}, default=str)
            response = provider_for('assistant').call('generate', {'prompt': prompt[:25000], 'max_new_tokens': 256})
            answer = validate_answer(response.get('text'), data['evidence'], data['result'])
            if not answer and os.getenv('MINERALIQ_AGENT_SYNTHESIS') == '1':
                # The model's text failed the citation check; fall back to the
                # agent's own answer, which is built only from cited records.
                yield json.dumps({'type': 'answer', 'text': agent_out['answer'], 'model': 'mineraliq-agent-grounded'}) + '\n'
            elif not answer:
                yield json.dumps({'type': 'unavailable', 'message': 'The answer could not be checked against the retrieved evidence. Review the sources below.'}) + '\n'
            else:
                yield json.dumps({'type': 'answer', 'text': answer, 'model': response.get('model')}) + '\n'
        except InferenceError:
            if os.getenv('MINERALIQ_AGENT_SYNTHESIS') == '1':
                yield json.dumps({'type': 'answer', 'text': agent_out['answer'], 'model': 'mineraliq-agent-grounded'}) + '\n'
            else:
                yield json.dumps({'type': 'unavailable', 'message': 'Answer generation is unavailable. The retrieved evidence remains available.'}) + '\n'
    return StreamingResponse(stream(), media_type='application/x-ndjson')


# Serve the built web app when it exists, so a single container answers both
# the API and the UI. Mounted last: FastAPI matches routes in order, so every
# API route above is resolved before this catch-all.
_DIST = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.is_dir():
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_DIST), html=True), name="web")
