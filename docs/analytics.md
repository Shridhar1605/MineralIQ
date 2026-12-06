# Provisional classification, publication trends and investigation areas

<!-- Implementation model: GPT-6.1 Sol, High reasoning effort — user-selected. -->

## Live model and recovery

The user selected `linear-8476a27f19d75bbb` for provisional local activation on 23 October 2026. Its immutable report remains `eligible=false`: average macro-F1 gain was 0.02835 against 0.03, relevance balanced accuracy fell from 0.7455 to 0.5782, and mining/beneficiation had four/two decisive evaluation positives. This decision does not satisfy independent expert validation.

Migration 005 adds deployment mode, reason, failed checks and engineering evidence. Normal activation still rejects this candidate. Explicit provisional activation requires an explained exception, passing backend/browser/rollback verification tied to the artifact hash, the original passing speed check, intact artifact content and compatible inference code. The CLI is the only activation interface.

```
python scripts/ai_review.py activate --version VERSION --provisional \
  --reason 'Explained, user-authorised local exception' \
  --verification-file data/verification/provisional-engineering.json
python scripts/ai_review.py rollback
python scripts/ai_review.py rollback --version PREVIOUSLY_DEPLOYED_VERSION
```

Set `DATABASE_URL` externally. Activation holds the feed lock and database write lock, reconstructs records from retained observations, derives labels and relationships, then commits payloads, label columns, model pointer, deployment history, links, link checkpoint and one data revision in the same transaction. Any failure rolls back all of them. Later ingestion applies the active model. No activation path invokes alert creation or edits source observations, identities, reference labels or saved evaluation results. Rollback can restore the lexicon or a previously deployed model, including its provisional status.

## Dates, completeness and counting

Trends use canonical records' publication dates. Filing, retrieval and project-status dates are not substitutes. The 39 undated/status-dated institutional projects remain searchable and linkable; they are outside the numerical publication comparison.

The default timeline starts on 2025-01-01 and ends today in Asia/Kolkata. It shows observed monthly patent and publication counts with separate retrieval metadata. A zero count alongside unknown/partial retrieval is not an established absence. Patent coverage is labelled observed or unknown, never nationally complete. Current and partially selected calendar months are partial.

OpenAlex completeness comes from persisted completed query partitions whose mineral-query signature matches the current vocabulary. Intervals are combined only when they cover every day. A gap-comparison month requires completed queries for all five minerals, a full past calendar month within the requested range, and at least one observed patent record. Parent completed partitions and complete split-child coverage are accepted; page-level/incomplete cursors are not. A finished query establishes retrieval completion for the configured scope, not complete national research coverage. Completion advances the application revision even if it adds no records.

Analytical counts default to `relevance=in_scope`; `include_uncertain` adds uncertain predictions. Unknown relevance and out-of-scope records are excluded and counted visibly, while ordinary search continues to include all relevance states by default. Mineral/stage filters select trend observations and shortlisted cells. Gap denominators always use all eligible, fully classified patent/publication records within the effective months, so selecting a cell does not silently change its shares.

Growth needs six consecutive qualifying calendar months: the latest closed three months versus the preceding three. When the earlier count is zero, only the absolute change is shown. Missing comparable history produces an insufficient-history state.

## Investigation shortlist

For each of the full 30 mineral/stage cells:

`difference_pp = 100 × (research_in_cell / eligible_research − patents_in_cell / eligible_patents)`

Only positive differences qualify, with at least five research publications in the cell and 20 eligible records in each corpus. Sort by difference descending, research count descending, then taxonomy order. These are transparent screening defaults, not validated opportunity thresholds. Empty cells mean no observed activity. Multi-label records count once in a corpus denominator and once per applicable cell; shares across cells can exceed 100%.

Each candidate includes bounded supporting records, observed organisations, effective months, model status and coverage explanations. The evidence panel pages five records at a time; opening Search carries the exact month set, date range, relevance selection and classification requirements. Sources and record details remain inspectable. Topical similarity, explicit references and human review retain their distinct meanings. Counts do not establish technology transfer, commercial viability or freedom to operate.

## HTTP contracts

- `GET /analytics/trends?start=&end=&mineral=&stage=&relevance=`: monthly series, coverage states, effective/excluded months, excluded-record counts, growth and classifier deployment metadata. Defaults: 2025-01-01 through today, in scope only; maximum 120 months.
- `GET /gaps/candidates` accepts the same filters plus `limit` (default 10, maximum 30). Returns full matrix cells, comparison denominators, ranked candidates, screening rules and an actionable empty reason.
- `GET /search` additionally accepts inclusive `publication_from`, `publication_to`, CSV `publication_months`, `relevance=all|in_scope|include_uncertain`, and `classified_only`. Existing ranking, default relevance selection and response fields remain compatible.
- `/coverage` adds classifier deployment metadata; `/quality/ai/status` adds `active_deployment` without changing saved candidate eligibility. Legacy matrix/whitespace endpoints retain their contracts; the new Gaps page uses the comparable-period endpoint.

One request pins an immutable record/checkpoint/deployment snapshot. Each snapshot owns a thread-protected cache of at most 64 analytical results, keyed by endpoint, filters and current date. Revision changes rebuild the snapshot. UI controls and selected evidence are URL-backed; timeline, growth, matrix, shortlist and evidence loading/retry states are independent.

## Verification evidence

`data/verification/provisional-regression.log` records 134 passing backend tests. New checks cover hand-counted shares, multi-label denominators, interval gaps and split coverage, changed vocabulary signatures, missing dates, unknown versus observed zero, partial months, zero growth baselines, exact evidence filters and stable pagination. PostgreSQL tests cover exception auditing, preserved failed reports, integrity/speed enforcement, future ingestion, revision refresh, rollback and an injected relationship-write failure that leaves the prior state intact.

`provisional-browser.log` records 14 passing journeys against a separate synthetic database, including alert creation and the isolated human-form test. The AI-review browser case is skipped there because the synthetic database has no AI run. Screenshots cover desktop trends and mobile gaps; automated accessibility checks include both pages. Synthetic data never enters the production database. Live activation, preservation checks and endpoint timings are recorded separately in `data/verification/provisional-*.json`.

Local activation committed at revision **384**: **16,106 records** and **5,793 relationships**. The saved evaluation, source observation contents, record identities/aliases, AI and human assessment counts, alert events and alert seen state were verified unchanged. The daily worker was restarted with the new image. Live browser checks passed all four AI-review/analytics journeys after activation, including evidence pagination and record opening.

At that verification snapshot, completed comparable months were **August and September 2026**, with **334 eligible patents**, **531 research publications** and **three shortlisted cells**. All 30 matrix cells and every timeline month reconciled with independent PostgreSQL queries. Six qualifying months were unavailable, so growth remained explicitly unavailable. Relevance totals across the entire corpus were 5,208 in scope, 6,827 uncertain and 4,071 out of scope; all remained searchable.

Five warm requests per endpoint averaged 7.47 ms for trends, 8.02 ms for candidates, 10.24 ms for the directory and 7.17 ms for bounded shared activity. Maximum observed response time was 14.94 ms. The candidate response was approximately 35 KB. These are warm local measurements, not a cloud performance guarantee. `data/before-provisional-activation.dump` is the pre-activation backup; its archive contents were checked before activation.
