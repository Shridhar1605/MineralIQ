# Live research, evidence links and independent validation

Implemented 21 October 2026. Production PostgreSQL remains the source of truth. No sample adapters or synthetic browser records enter production.

## Live sources

- **OpenAlex:** public `/works` GET queries for the five pilot mineral vocabularies, Indian institution affiliations (`institutions.country_code:in`) and publication dates from 2025-01-01. An IN affiliation must also be present in the returned institutions. Global co-authors are retained; this is Indian participation, not exclusive Indian authorship. Returned title/abstract text must contain a full mineral-vocabulary term. This relevance rule remains a baseline requiring review.
- **CSIR-NML:** actual project sections from its official Non-Ferrous Processing Group portfolio, using heading IDs for source identity. Objectives, outcomes and image captions are retained as source text. Dates and current project status are not invented.
- **Ministry of Mines:** actual ongoing-project listing, including project reference, stated status and status date. ASP.NET pagination uses only returned hidden form fields and observed page numbers. The Ministry is stored as funder, not automatically as the performer/applicant. Listed proposals/recommendations remain in their stated state; they are not represented as completed research.

Both institutional sites check robots.txt. NML's ten-second crawl delay is respected. All API requests run serially at least 1.1 seconds apart. Network failures are source-specific. TLS verification remains enabled, including the system HTTPS client fallback for local Python certificate-store problems. Cookie state is retained for public listing pagination; no login or CAPTCHA is bypassed.

OpenAlex abstracts are reconstructed from the inverted index, and missing abstracts stay missing. DOI identities are normalized and merged across observations while publication and project identities stay separate from patents. Raw JSON/HTML, affiliations, dates, source URLs and retrieval time are retained. Publication affiliations are stored with the author-affiliation relationship role.

## Scheduling and recovery

The existing 02:00 IST worker now includes the three research sources. OpenAlex refreshes 90 publication days first, then reconciles history in monthly windows from January 2025, newest first. Monthly windows keep deep historical offsets bounded; only the metadata fields used by the pipeline are requested. Basic numbered pages are at most 100 items; result windows over 10,000 split by date. Single-day overflow or incomplete pages fails visibly. No API key is needed for current basic paging. Optional `OPENALEX_API_KEY` goes only to the worker as a bearer token; cursor access is not assumed.

Defaults: `RESEARCH_RUN_PAGE_LIMIT=50`, `RESEARCH_DAILY_REQUEST_LIMIT=250`. Quota/rate responses defer the source. The local request budget and usage are durable. A partial run resumes after 15 minutes; pages and next-page state commit with records in the same transaction. Date windows are pinned across midnight until complete. The initial research backfill suppresses historical alerts. A rolling corpus may require multiple runs/days; source status reports partial progress rather than falsely claiming completion.

Institutional portfolios are refreshed daily, including undated and older ongoing entries. Their reference/status dates do not establish comparable publication dates, so `matrix_eligible=false` excludes them from the publication-date research/patent intensity comparison. They remain searchable and available for evidence linking. Research comparison is exploratory even when publications exist; it is not expert-validated opportunity analysis.

Commands:

```sh
docker compose run --rm worker python scripts/live_feed.py migrate
docker compose run --rm worker python scripts/live_feed.py run --source openalex
docker compose run --rm worker python scripts/live_feed.py run --source csir_nml_live
docker compose run --rm worker python scripts/live_feed.py run --source mines_projects
docker compose run --rm worker python scripts/live_feed.py link
docker compose run --rm worker python scripts/live_feed.py sample-quality
docker compose run --rm worker python scripts/live_feed.py evaluate-quality
```

## Link meanings

`record_relationships` persists bounded, explainable directed edges. Patent text containing a known DOI, or research text containing a patent application/project identifier, creates an **explicit reference**. It establishes the presence of a reference, not causation or technology transfer.

Other candidates require at least three shared nontrivial title terms, a mineral overlap, a stage or resolved-organisation overlap, and title-set similarity of at least 0.15. Very broad title-term postings are excluded, and each research record has at most ten inferred candidates. Project-to-publication and research-to-patent candidates use these rules. The score is a heuristic, not a probability. Identical organisations or taxonomy labels alone are insufficient.

Evidence includes shared terms, labels, source URLs, method version, input revision and content hash. Rebuilding replaces machine-derived edges transactionally and rejects a mixed-revision build. Independent link-review decisions apply only when the evidence hash still matches. Changed evidence returns to unreviewed status. This is a baseline linker; neither precision nor recall is established before review.

`GET /research/links?record=&limit=20&offset=0` returns both endpoints, evidence and review state; limit is at most 100. The Research links page and record drawers show the distinctions.

## Representative review workflow

`sample-quality` freezes real record text, source evidence, predictions, classifier signature and a deterministic sampling manifest. The current default target is 600 (`QUALITY_SAMPLE_SIZE`, minimum 200, maximum 2,000). Every populated kind/mineral-set/primary-stage/source stratum is represented; remaining allocations favour population-proportional inclusion. Unclassified records are included. Each record has an N/n population weight, and scored estimates report weighted metrics, effective sample size and an approximate weighted Wilson interval.

The Quality review page hides predictions. Reviewers independently enter relevance, mineral and stage labels. Fifty sampled records require two distinct reviewer identities. Disagreements block the usable label until a third reviewer submits an explained adjudication; raw initial agreement is still reported. Reviewer names are case-normalized. This is a trusted local workspace workflow, not a verified identity/account system: the team must ensure reviewers are independent humans.

Organisation tasks draw real observed applicant variants from frequent entities, including the top twenty. Reviewers independently identify the canonical entity. This is an observed-name challenge set, not a population recall estimate. Link tasks freeze a hash-selected sample of up to fifty relationship evidence entries; reviews measure evidence support rather than technology-transfer truth or linkage recall.

Review submissions are immutable. No automatic bulk approval, self-labelled “gold,” or fabricated independent review is provided. Frozen legacy fixtures and their four-record metric remain regression checks, separate from this real-data benchmark.

Validation remains false until all required conditions hold:

- All sampled classification tasks reviewed, including fifty independent overlaps; at least 200 usable labels, effective sample size ≥100, initial agreement ≥80%, and no unresolved disagreement.
- At least five reviewed positives per mineral and stage; mineral/stage weighted subset accuracy ≥85% and macro-F1 ≥0.75; classifier signature unchanged.
- At least fifty organisation cases, ≥90% reviewed identity agreement, no error among sampled top-twenty entities.
- At least fifty relationship reviews with ≥90% evidence support.

`GET /quality/status`, `GET /quality/tasks`, and `POST /quality/reviews` expose the frozen benchmark, blinded tasks and human-confirmed submissions. No independent labels were submitted to production during implementation. A working review system is not itself a passed quality gate. Expert interpretation of research/patent opportunities remains separate.

On 23 October, a separate Codex review completed 2,232 primary AI assessments and 394 repeated checks. A trained candidate failed the fixed promotion criteria and was retained for inspection without deployment. The Quality page shows these machine assessments and comparison results separately; none satisfy the human gates below. See [the full AI review outcome](ai_review.md).

Later on 23 October, the user selected provisional live activation. Deployment revision 384 records the exception and retains the failed report. Trends and the new investigation shortlist use publication dates, explicit completed-query coverage and bounded supporting evidence; see [analytics and recovery](analytics.md). The new Gaps view replaces raw-count subtraction with within-corpus shares for comparable completed months. This adds diagnostic support without passing the independent human gates above.

## Initial measured activation

The first bounded OpenAlex run retained 1,337 source observations. The official portfolios supplied three NML entries and 36 Ministry entries. The first rebuilt graph contained 1,430 evidence edges; these are predominantly unreviewed topical candidates, not confirmed project outputs. Historical publication reconciliation continues from durable checkpoints.

References: [OpenAlex authentication and paging](https://help.openalex.org/api/authentication/), [OpenAlex filters](https://help.openalex.org/api/filtering/), [NML project portfolio](https://www.nmlindia.org/projects/projects-non-ferrous-processing-group), [Ministry project registry](https://research.mines.gov.in/OngoingProjectsDetails.aspx).

## Verification results

- Full Python regression: **115 passed**, including real PostgreSQL tests for research DOI identity, atomic cursor recovery, backfill alert suppression, independent reviewer/adjudication rules, durable rate-limit deferral and source isolation. Existing patent tests remain green. The legacy drift check also passed.
- **11 browser journeys passed** against an isolated synthetic database, including blinded human-review submission. The deployed production instance passed nine read-only journeys, with alert/review writes intentionally skipped. Automated WCAG A/AA checks include the Research and Quality pages.
- Public Ministry pagination was separately checked on pages 1, 2 and 3: 19, 12 and 5 retained pilot-mineral records respectively. Wrong-page responses now fail rather than silently skipping projects.
- The API and worker run the new image. A refreshed PostgreSQL dump restored successfully into a disposable database with **13,032 patents, 2,997 publications and 39 project records**, plus 2,336 relationship rows and frozen review batches. The restore database was removed afterward. Counts are a snapshot during an ongoing backfill.
- The upstream OpenAlex run encountered a network timeout after committing pages. A fresh API probe succeeded, and a monthly historical probe returned 100 records successfully; the worker now uses smaller monthly windows and selected metadata fields. Completed data and cursors remain available; the worker retries unfinished partitions on its normal interval. No certificate verification was disabled.
- Production contains **zero human review submissions**. A 600-record real-data sample is ready. Representative validation has not passed; reviewers must supply independent evidence-based labels before measured quality claims are justified.

Artifacts: ignored `data/verification/research-*` logs, screenshots and reports. The atomic current backup is `data/pg.dump`; `data/research-before.dump` retains the pre-extension snapshot.
