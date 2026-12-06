# MineralIQ implementation audit

Audit updated: **23 October 2026** for the AI review outcome; source acquisition measurements below retain their original observation dates. Scope: the original idea submission and stage plan, plus the subsequently approved IPO/EPO OPS live-feed plan. Evidence includes source inspection, live API responses and read-only PostgreSQL counts. Browser and performance results for the workspace are recorded in `workspace_validation.md`.

## Assessment

**The patent and initial live research pipeline is implemented and locally activated. Independent validation and expert interpretation remain incomplete.** The research extension now ingests OpenAlex publications and official NML/Ministry project portfolios, persists evidence-based relationships and offers a frozen blinded review workflow. See `research_pipeline.md` for current scope, initial counts and quality gates. Research comparison is exploratory; undated institutional portfolios are excluded. Passing fixture gates does not establish real-source coverage or model quality. No overall percentage is assigned: capability breadth, engineering effort and externally validated quality are different measures.

Status definitions:
- **Implemented:** the code path exists and has exercised local evidence.
- **Partial:** a baseline exists but intended functionality or representative validation is incomplete.
- **Missing:** no production implementation was found.
- **Externally validated:** independent/domain review is evidenced. No classifier, organisation-resolution or gap-analysis quality claim currently meets this category.

## Capability map

| Capability | Status | Evidence and limitation |
|---|---|---|
| Five-mineral taxonomy | Implemented; expert validation pending | Five minerals, six stages, process-family metadata. Expansion to 30 minerals is not implemented. |
| IPO acquisition | Implemented | Journal discovery, cached PDFs, atomic text extraction, candidate parsing, resumable PostgreSQL import. Broad candidate inclusion is not an assessed relevance filter. |
| EPO OPS | Implemented; coverage limited | Authenticated search/bibliography, token renewal, throttling, quota deferral, partition splitting, raw XML and provenance. One matching observation enriched an IPO patent. Sparse API results do not establish complete Indian coverage. |
| Live research acquisition | Implemented pilot; backfill/coverage partial | OpenAlex Indian-affiliated 2025+ metadata, NML portfolio and Ministry ongoing registry. Initial 1,337 publication observations plus 39 project entries; checkpointed history continues. Other institution adapters remain offline. |
| Identity, merging and provenance | Implemented | Country-qualified application identity, separate publication identifiers, aliases, IPO-field precedence, retained observations and field provenance. |
| Mineral/stage classification | Provisional live candidate; independent review pending | 2,100 classification tasks assessed, plus 132 entity/link cases; 394 repeat checks. Candidate failed promotion but was activated by user-authorised exception at revision 384; failed results are retained. Reserved AI-reference mineral/stage macro-F1: baseline 0.7110/0.2550 versus candidate 0.7054/0.3173. See `ai_review.md` and `analytics.md`. |
| Organisation resolution | Partial | Explicit aliases and normalized unknown names. A directory entry is not an independently verified legal entity. |
| Storage and serving | Implemented at pilot scale | PostgreSQL source of truth; per-revision in-memory search/analytics snapshot. Search retains the existing weighted token ranking; it is not PostgreSQL full-text search. |
| Research workspace | Implemented in this change | Facets, pagination, record evidence, bounded org profiles, full matrix, source status and coverage. See validation record for executed tests. |
| Trends and richer technology analytics | Publication trends implemented; richer analytics pending | Monthly patent/publication observations, retrieval states, date/mineral/stage filters and evidence drill-through are live. Growth requires six qualifying months and currently remains unavailable. Subdomain prediction, inventor networks and conversion analysis are absent. |
| Research-versus-patent gaps | Comparable-period screening implemented; expert validation pending | Full 30-cell matrix and bounded share-difference shortlist use completed research-query months and observed patents. Current verified period: Aug–Sep 2026, 334 patents/531 publications, three candidate cells. Undated projects are excluded; no opportunity or transfer validation is claimed. |
| Shared organisation activity | Implemented baseline | Bounded, selected-organisation mineral/stage overlap; co-filers excluded. Similarity is not a validated collaboration recommendation. |
| Graph and research–patent linking | Evidence baseline implemented; validation pending | Persistent explicit-reference and bounded topical-candidate edges, source/evidence hashes, record/research UI, independent review states. Initial 1,430 edges; no causation, transfer or linkage-recall claim. Legacy graph count export remains separate. |
| Alerts | Implemented within agreed scope | Durable subscriptions/events, automatic post-ingest checks, baseline suppression and deduplication; shared local inbox, without accounts or outbound delivery. |
| Scheduling/recovery | Implemented locally | 02:00 IST worker, recent 90-day refresh, weekly history, source isolation, transactional partition/checkpoint/revision. |
| Backups and deployment | Partial | Local Compose and a prior successful dump/restore drill. Backup tooling exists; an unattended backup schedule, clean external deployment and cloud evidence are not established. |
| Human deliverables | Pending external work | Representative annotation, taxonomy/organisation review, mentor gap review, demo recording and final submission sign-offs are not established by code tests. |

## Earlier patent-only snapshot (before the research extension)

At revision **84**, as observed on 21 October:

| Measurement | Value |
|---|---:|
| Canonical records / patents | 13,032 |
| R&D projects / publications | 0 / 0 |
| IPO source-associated records | 13,032 |
| OPS source-associated records | 1 (already among IPO records) |
| No mineral label | 7,393 (56.7%) |
| No stage label | 7,933 (60.9%) |

Counts describe candidates retained in the application. They do not establish 13,032 relevant critical-mineral inventions. Multi-label counts overlap; source counts are not additive. Unclassified records remain searchable and contribute to corpus totals, but not to cells requiring missing labels.

The authenticated OPS pilot returned one rare-earth publication with a title and no abstract, matching an existing IPO application; the other four pilot queries returned zero. Control searches reported 91 Indian publications from 2025 onward. These are observed query results, not a coverage guarantee. Details remain in `live_feed.md` and ignored activation diagnostics.

## Why Organisations and Gaps appeared unresponsive

Before this change, `CSIR-NML` was hardcoded as the initial organisation. It returned 404 in production, and the UI replaced every error with zero records. The new directory discovers available canonical names using case-insensitive substring search; it does not change identity resolution. Profiles return bounded, titled record pages and distinguish missing organisations from service failures.

The old collaboration endpoint enumerated all organisation pairs and returned **796,946 suggestions / 111,758,633 bytes / approximately 20.2 seconds** in the observed request. Gaps awaited that response before rendering either panel, then attempted to render the complete list. The replacement uses a per-revision mineral/stage inverted index, selected-organisation scoring, a bounded heap and a maximum of 100 returned suggestions (20 in the UI). Matrix rendering is independent of that request.

The old dashboard also returned all organisations as “top organisations” (a 374 KB response). The new frontend requests the top ten explicitly.

## Original stage gates versus the OPS plan

| Original gate | Evidence / remaining work |
|---|---|
| S1 foundation and feasibility | Taxonomy, schema and local stack exist. The approximately 200-record reviewed golden set, full live research-source spikes and domain approval remain incomplete. |
| S2 ingestion | Patent acquisition, provenance and repeated-import behaviour exist. Live research acquisition now has initial source evidence; source-appropriate completeness, relevance and final historical coverage remain to be assessed. |
| S3 quality and graph | The completed AI assessment and rejected learned candidate provide measured diagnostic evidence beyond the legacy four-example fixture, but do not meet independent classification/entity gates. Of 50 selected link candidates, AI review supports ten and rejects 40. Persistent relationship evidence still requires independent review and recall assessment. |
| S4 application | Search and live revision refresh exist; this workspace adds bounded discovery and browser evidence. Fixture rankings remain regression checks rather than live relevance validation. |
| S5 gaps and alerts | Alerts work; matrix arithmetic is testable. Research comparison is now exploratory on live metadata; top-three expert gap sign-off remains pending. |
| S6 hardening/delivery | Local deployment and prior restore exercised. External clean deployment, unattended scheduled backups, video and independent sign-offs remain pending. |

The later **OPS-specific plan** is substantially implemented: OAuth and protocol handling, bounded retrieval, application merging, provenance, PostgreSQL, initial import, revision refresh, alerts, daily/weekly orchestration, recovery and local activation. Its automated protocol/transaction tests and local deployment evidence are separate from independent data-quality validation. Backup tooling and a local restore drill do not prove an ongoing unattended backup schedule. Families, legal events, claims/full text, foreign filings, extra minerals, paid OPS and classifier retraining were explicitly excluded from that phase; their absence is not an OPS-plan regression.

## Follow-up work after the research extension

1. Complete the checkpointed historical publication reconciliation and measure the scope/quality of each source; expand institutional adapters only against real pages.
2. Have independent reviewers label the frozen real-data benchmark in Quality review. The system now supports representative sampling, population weights, blinded labels, adjudication, entity challenge tasks and link-evidence review; no independent production labels were fabricated.
3. For a further classifier iteration, obtain additional rare-stage labels and a new reserved test; the AI-reference test has been consumed and must not guide further tuning. Review exact references separately from inferred topical candidates; measure recall only with an independently constructed relationship gold set.
4. Obtain expert review before turning exploratory corpus imbalances into opportunity or technology-transfer claims. Monthly trends are now available; richer network/conversion analytics and expert conclusions remain future work.
5. Establish unattended backup retention/restore checks, external deployment evidence and original submission deliverables.

See `data_flow_current.mmd` for the implemented data path and `pipeline_overview.mmd` for the entire intended pipeline with status.
