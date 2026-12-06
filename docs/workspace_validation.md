# Research workspace validation

Date: 21 October 2026. This document records the bounded workspace API contract and executed evidence. The pipeline audit describes data limitations separately.

## API changes

- `GET /orgs?q=&offset=0&limit=25`: case-insensitive substring directory search, ordered by record count descending then canonical name. Maximum page size 100.
- `GET /orgs/records?name=&offset=0&limit=25`: paginated titled records plus up to 100 observed co-filers. Unknown organisations return 404; an empty directory search returns 200 with zero results.
- `GET /orgs/{name}`: existing profile shape retained, bounded to 25 IDs by default; offset/limit supported. URL-encoded slash-containing names supported.
- `GET /search`: existing ranking and response fields retained; adds `offset`, exact `org` filtering, maximum page size 100, and result dates/source metadata. Ordering is score descending then public ID. Pagination is stable within a revision, not across ingestion revisions.
- `GET /dashboard/summary?org_limit=10`: bounded optional organisation list. Omission preserves the legacy full-list contract; the workspace always supplies a limit.
- `GET /gaps/collaborations?org=&limit=20`: selected-organisation shared classified patent activity, excluding observed co-filers. Sorted by number of shared cells descending then canonical name. Maximum 100; omission of `org` returns `{"suggestions":[]}`. This intentionally replaces the unbounded all-pairs response. Shape of each suggestion remains unchanged.
- `GET /coverage`: kind counts, mineral/stage completeness, organisation count, taxonomy and research-comparison availability.
- `GET /taxonomy`: pilot mineral, stage and process-family labels.
- Matrix/heatmap use the full five-mineral/six-stage taxonomy, including zero cells. Whitespace returns an empty `top` list without research data. The frontend explains why.

All derived indexes are built with the revision-scoped snapshot. The ingestion and subscription storage schema is unchanged. Directory discovery does not merge identities.

## Reproduce

Backend: `.venv/bin/pytest -q`. Real PostgreSQL feed tests require `MINERALIQ_TEST_DATABASE_URL` pointing at a disposable database; tests isolate their schemas.

Frontend: `cd frontend && npm ci && npm run build && npx playwright install chromium && npm run test:e2e`. Set `PLAYWRIGHT_BASE_URL` when testing another local API. Set `WORKSPACE_ALERT_TEST=1` only against an isolated database so the alert-creation test does not leave test subscriptions in production.

The browser suite uses real app endpoints. Its offline/retry scenario uses browser network-offline mode rather than fake API responses. Screenshots and traces are saved under ignored `data/verification/`.

## Executed results

- **103 Python tests passed**, including OPS protocol, real PostgreSQL merge/idempotency/rollback/recovery, durable alerts, workspace contracts and revision refresh. One existing Starlette/AnyIO deprecation warning remains.
- **9 Chromium browser tests passed** against an isolated restored copy of the real 13,032-record database, including alert creation. The same nine passed against the disposable 90-record synthetic dataset used by the new CI job. CI configuration is added; no remote GitHub Actions execution is claimed.
- Automated axe WCAG A/AA checks passed on Overview, Search, Organisations, Gaps, Alerts and Coverage. Keyboard dialog focus, escape, mobile navigation and page overflow are covered separately. Automated checks do not replace human accessibility assessment.
- The deployed production API passed eight read-only browser tests; alert creation was intentionally skipped there and exercised only in isolated databases. Temporary local API processes and browser-test databases were removed after verification.
- Frontend production build and Docker API build passed. The local API service was recreated with the new image; the production worker and database remained running.
- Production coverage at revision 84 reconciles with the direct PostgreSQL counts: 13,032 patents, zero research projects/publications, 7,393 missing mineral labels and 7,933 missing stage labels.

Warm local HTTP measurements on the Docker deployment (five requests per endpoint after one warmup, revision 84):

| Request | Median | Maximum | Response bytes |
|---|---:|---:|---:|
| Directory, first 25 | 7.85 ms | 10.42 ms | 1,344 |
| Organisation records, first 25 | 6.52 ms | 8.05 ms | 11,622 |
| Shared patent activity, top 20 | 16.20 ms | 19.51 ms | 11,966 |
| Five-by-six matrix | 6.88 ms | 10.16 ms | 1,457 |
| Summary, top ten organisations | 20.10 ms | 35.58 ms | 790 |
| Lithium search, first 25 | 18.53 ms | 40.66 ms | 13,300 |

Organisation measurements use `lg energy solution ltd`. Shared-activity results are intentionally selected-organisation results, rather than the old all-pairs response. The old approximately 112 MB/20-second endpoint has been removed from the user flow; the new response contains only 20 suggestions. These local warm timings are not concurrent-load or cloud performance guarantees.

Raw logs, timing JSON and screenshots are retained under ignored `data/verification/workspace-*` files. Production alert subscriptions were not modified by browser tests.


The later [research extension](research_pipeline.md) adds live research sources, persistent evidence links and independent review. Its final validation is 115 Python tests plus 11 isolated-database browser journeys. The revision-84 measurements above remain historical evidence for the frontend change.
