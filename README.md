# MineralIQ — Smart Technology & Patent Tracker (CMiH 2026 PS-02)

## Deploy from scratch (teammate clean-machine gate)
1. `cp .env.example .env` (never commit `.env`)
2. Configure EPO credentials as described in [the live feed guide](docs/live_feed.md), then `docker compose up --build` — PostgreSQL, migrations, API/frontend on :8000 and the daily worker.
3. `make regress` — full cumulative suite must pass
4. Frontend is included in the image. For local development: `cd frontend && npm ci && npm run build`.
5. Ingestion is scheduled by the Compose worker at 02:00 IST. Use `scripts/nightly.py` separately for live backups (with `DATABASE_URL`), or for offline fixture checks without it.
6. DB backup (live): `pg_dump -Fc mineraliq > data/pg.dump`; file backup: `python3 scripts/backup.py --backup`, verify with `--verify`, restore with `--restore --dest <dir>`

Install `requirements.txt` in a Python 3.11/3.12 environment, then `make regress`. Real database acceptance tests additionally need `httpx` and `MINERALIQ_TEST_DATABASE_URL`; see the live feed guide.

## Layout
db/schema_v1.sql (frozen contract) · taxonomy/taxonomy_v1.json · fixtures/ (append-only golden + locked hold-out) · tests/ (markers s1..s6) · backend/app (FastAPI + search + gaps + alerts) · frontend/ (React 6 tabs, including alerts) · scripts/ (harvest, evaluate, nightly, backup, make_deck) · docs/ (report, architecture.mmd, deck, demo script, checklist).

## Regression
`make regress` runs markers s1→s6 and the live-feed tests. Database tests skip unless their disposable test database is configured. Stage N done only when s1..sN pass. See GATES.md, baselines.json. Feature freeze: only fixes after 28 Oct (Stage 6).

### PostgreSQL live patent feed (IPO + EPO OPS)

The production feed, automatic API refresh, saved alerts and daily 02:00 IST
worker are implemented. Follow [the live feed setup and recovery guide](docs/live_feed.md)
for EPO credentials, Docker deployment, the initial quality probe and backups.
`DATABASE_URL` selects PostgreSQL; without it the API serves development fixtures.


### Website structure, readiness levels and IP

The web app follows the Guidelines for Indian Government Websites (GIGW 3.0)
and is written for non-technical ministry users: Hindi/English, text size and
high-contrast controls, a question-led home page, help and glossary, sitemap
and the mandatory policy pages. Every record has an estimated Technology
Readiness Level (TRL 1–9) with the phrases it was based on. See
[GIGW structure and readiness levels](docs/gigw_and_readiness.md). Before
submitting source code, read [protecting MineralIQ's IP](docs/ip_protection.md).

### Research workspace

The web app includes faceted patent search, structured record evidence, a
mineral/stage activity map, a searchable organisation directory, bounded shared
patent activity, alert creation and a coverage page. Filters, selected records
and navigation are reflected in the URL. Research comparisons use dated live publications and remain exploratory; undated
institutional portfolios are excluded. Independent quality review remains required.

See [pipeline audit](docs/pipeline_audit.md) for the original stage gates versus
the live patent-feed implementation, and [workspace contracts and checks](docs/workspace_validation.md)
for API changes and browser validation. Run the frontend browser suite with:

```sh
cd frontend
npm ci
npm run build
npx playwright install chromium
npm run test:e2e
```

The default target is `http://127.0.0.1:8000`; override it with
`PLAYWRIGHT_BASE_URL`. The alert-creation case runs only with
`WORKSPACE_ALERT_TEST=1` against an isolated test database. CI creates a disposable
`workspace_test` database with explicit synthetic test records; these are never
loaded by the production worker.

### Live research and quality review

OpenAlex, the CSIR-NML project portfolio and Ministry of Mines project registry
now feed the production worker. Open **Research links** for reference evidence
and unreviewed topical candidates, and **Quality review** to label the frozen
real-data benchmark. Independent human reviews are still required before any
quality gate can pass. See [research setup, scope and review instructions](docs/research_pipeline.md).

### Completed AI review

The Quality page now displays 2,232 saved AI assessments and 394 repeated checks,
separately from human validation. A local TF-IDF/logistic classifier was trained
on separate training/development records and evaluated once against the reserved
AI references. It failed the fixed promotion checks and was subsequently activated
locally as a provisional model by an explicit user-authorised exception. Its
saved results remain unchanged. See [review results](docs/ai_review.md) and
[provisional activation, trends and gap analysis](docs/analytics.md).

Open **Trends** for monthly publication activity and retrieval coverage. **Gaps**
compares research/patent shares within completed research-retrieval months and
links each investigation area to the exact supporting records. Uncertain labels
are optional; undated projects stay outside the numerical comparison.
