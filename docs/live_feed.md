# Production patent feed

MineralIQ adds EPO OPS to the IPO Journal corpus. Production APIs read only
PostgreSQL when `DATABASE_URL` is set; fixtures and sample adapters are used only
in development without that variable. Existing search ranking is retained.

## Setup

1. In the EPO developer portal, open **My Apps → Add a new App**, name it
   `MineralIQ`, and create it. This generates API credentials. Account approval
   or product activation may still be required by EPO. Never paste credentials
   into a chat, a source file or a commit.
2. Save the key and secret as `~/.config/mineraliq/epo_ops.json`:
   `{"key":"YOUR_KEY","secret":"YOUR_SECRET"}`. Restrict the directory to mode
   700 and file to mode 600. Alternatively supply both `EPO_OPS_KEY` and
   `EPO_OPS_SECRET` in the worker's environment. Token values stay in memory.
3. Copy `.env.example` to `.env`, set a database password and the absolute
   `EPO_OPS_CREDENTIALS` path. No additional OPS subscription is purchased.
4. For an external credential file:

   ```sh
   docker compose -f docker-compose.yml -f compose.ops-file.yml up -d --build
   ```

   For credentials provided through the environment:

   ```sh
   docker compose up -d --build
   ```

The migration service applies v1 and additive migration 002 under a database
lock before the API and worker start. The API never receives EPO credentials.
The image includes the frontend, harvest scripts and PDF utilities. Journal
caches and archives are persisted in `./data`; PostgreSQL uses `pgdata`.
The default ports bind to localhost. Open http://localhost:8000.

For local Python development (Python 3.11/3.12 recommended):

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DATABASE_URL='postgresql://mineraliq:YOUR_PASSWORD@localhost:5432/mineraliq'
.venv/bin/python scripts/live_feed.py migrate
.venv/bin/python scripts/live_feed.py import-ipo
.venv/bin/python scripts/live_feed.py probe
.venv/bin/python scripts/live_feed.py run
PYTHONPATH=backend/app .venv/bin/uvicorn main:app --port 8000
```

`migrate` is repeatable. `import-ipo` imports the existing candidate file in
resumable chunks and suppresses historical alerts; it does not download PDFs.
The normal worker also imports that file before discovering journal issues.
`probe` searches all five minerals, fetches up to ten records each and reports
match counts, title/abstract availability and overlap with known IPO
applications. The first OPS run performs this preflight automatically. A
nonzero result count with no usable sampled titles fails validation. Zero
results and missing abstracts are reported without inventing data or coverage.

## Requests and data flow

- `POST /3.2/auth/accesstoken`: Basic client authentication and form-encoded
  `grant_type=client_credentials`. Refresh before reported expiry and once on 401.
- `GET /3.2/rest-services/published-data/search`: URL-encoded CQL and
  `X-OPS-Range`. Filter `pn=IN`, publication dates from 2025-01-01 and each
  pilot mineral's taxonomy lexicon; quoted multiword terms remain together.
- `POST /3.2/rest-services/published-data/publication/docdb/biblio`:
  newline-separated publication identifiers, `Content-Type: text/plain`,
  `Accept: application/exchange+xml`, 25 identifiers per batch. Bibliography
  already includes available abstracts. The client also exposes individual
  abstract retrieval for diagnostics; it is not called for every missing abstract.

Search pages contain at most 100 results. Windows over 2,000 matches split by
date. An overflowing single day fails visibly rather than silently truncating.
A changed result count or repeated reference during pagination retries the
partition on the next run. Isolated 400/404 references are recorded as unavailable
in checkpoint metadata. Unavailable search slots are counted separately.

Source observations retain normalized fields, raw XML (OPS) or original parsed
record (IPO), timestamps and content hashes. Canonical application identities
include country and an application-reference number, never a guessed publication
number. Original 12-digit Indian application numbers can bridge DOCDB and IPO;
unrecognized references remain separate rather than risking false merges.
Publication identifiers are indexed separately. Old public identifiers remain
aliases when unresolved records are reconciled later. Patent families do not
establish identity.

IPO's populated fields take precedence; OPS fills gaps. All source values remain
in observations, and canonical fields carry provenance. Classification and
organisation resolution run after merging, with taxonomy version recorded.
Missing abstracts and other incomplete fields carry quality flags. Publication
kind does not establish current legal status.

A partition commits observations, canonical records, alert processing, revision
and checkpoint in one transaction. An API request pins one revision; later
requests refresh cached search/analytics automatically. Graph dumps also use the
database in production. The frontend polls every 30 seconds for source status
and revision changes, then refreshes its active view.

```mermaid
flowchart LR
  S[Daily worker] --> IPO[IPO Journal PDFs]
  S --> OPS[OPS search and bibliography]
  IPO --> O[Source observations]
  OPS --> O
  O --> C[Canonical application identity and enrichment]
  C --> PG[(PostgreSQL)]
  PG --> API[Revision-aware search and analytics]
  PG --> A[Durable alert events]
  API --> UI[Frontend and source freshness]
  A --> UI
```

## Schedule, limits and recovery

The worker runs at 02:00 Asia/Kolkata and catches up missed runs on startup.
It refreshes a rolling 90 publication days first. A weekly historical sweep
from January 2025 follows, with failed or quota-deferred sweeps resumed on later
days. Completed partitions survive restarts. A database advisory lock prevents
simultaneous feed workers. Source-specific failures do not block the other source.

`OPS_WEEKLY_BUDGET_BYTES` defaults to 3,500,000,000. Persisted local response bytes
and EPO's reported weekly usage are compared; the larger governs the budget.
Weeks reset Monday UTC. Response streaming is capped near 100 KB/s. Search starts
conservatively at 12 seconds between requests, retrieval at one second; response
throttle headers can slow either service. Bounded retries handle network and
429/5xx errors. Long Retry-After, quota and black throttle responses persist a
retry time rather than starting another batch. Credentials, raw error bodies and
connection strings are excluded from run details. Missing credentials are a
failed source with an actionable setup message; the app still serves IPO records.

Manual operations:

```sh
docker compose run --rm worker python scripts/live_feed.py probe
docker compose run --rm worker python scripts/live_feed.py run --source epo_ops
docker compose run --rm worker python scripts/live_feed.py run --source ipo_journal
docker compose run --rm worker python scripts/live_feed.py run --no-fetch-ipo
```

Include both compose files in these commands when using a credential file.
`--force` retries completed daily sources; already-completed partitions still
skip. For intentional reprocessing of a specific partition, remove its matching
checkpoint in a maintenance session and rerun; observation upserts and alert
uniqueness prevent duplicate output. No checkpoints should be deleted merely to
recover from an incomplete run: incomplete partitions already retry.

`GET /ingest/status` exposes source counts, run status, last success, staleness
(after 36 hours), failure/defer details and usage. `GET /alerts/events` returns
persisted newest matches. `POST /alerts/subscribe` seeds the current corpus;
new records can fire once per subscription. Updates do not fire again, including
an initially unmatched record that later gains matching text. Initial backfills
suppress alerts. These are local workspace subscriptions, as in the existing API;
this phase does not introduce accounts or outbound email.

## Backup and acceptance checks

Back up the production database (contains records, aliases, subscriptions,
events, checkpoints and quota accounting) as well as the journal archives:

```sh
mkdir -p data
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > data/pg.dump.part && mv data/pg.dump.part data/pg.dump
```

Restore into a **new empty database**, then point a test API at it:

```sh
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" mineraliq_restore'
docker compose exec -T db sh -c 'pg_restore --exit-on-error -U "$POSTGRES_USER" -d mineraliq_restore' < data/pg.dump
```

`scripts/nightly.py` uses the live feed and writes a PostgreSQL dump when
`DATABASE_URL` exists; without it, it retains the offline fixture checks. The
Compose worker itself schedules ingestion; use nightly separately for backups,
not as a second overlapping ingestion scheduler.

Run protocol tests and real PostgreSQL tests against a disposable test database:

```sh
.venv/bin/pip install httpx
MINERALIQ_TEST_DATABASE_URL='postgresql://USER:PASS@localhost:5432/TEST_DB' \
  .venv/bin/pytest -q tests/test_live_feed.py
.venv/bin/pytest -q
(cd frontend && npm ci && npm run build)
```

DB tests isolate themselves in temporary schemas and check merging, stable
aliases, idempotency, rollback, restart, pagination, overflow, durable alerts
and API refresh without restart. Authenticated OPS quality/coverage and the
first full live import remain deployment checks requiring active credentials.

Official references: [API](https://developers.epo.org/apis/ops-v32),
[reference manual](https://link.epo.org/web/searching-for-patents/data/en-ops-v3.2-documentation-version-1.3.20.pdf),
[fair use](https://www.epo.org/en/service-support/ordering/fair-use).

## Local activation verified — 20 October 2026

The MineralIQ EPO application was created and its OPS access approved. Credentials
are stored outside the repository with mode 600. The local ignored `.env` selects
`compose.ops-file.yml`, so ordinary `docker compose up` keeps the worker's
read-only credential mount across recreations. Neither the API nor the image
contains the credentials.

Authenticated control searches reported 91 Indian publications from January
2025 onward, versus 28,322 from 2010 onward. The five configured pilot searches
returned one rare-earth publication and zero matches for the other minerals.
That publication supplied a title but no abstract; its application identity
matched an existing IPO record. The live bibliographic ingest added one OPS
observation, retained the original record ID, and created no duplicate record or
historical alert. These are observed search results, not a claim of complete
Indian patent coverage. IPO remains the main feed.

The quality report and request diagnostics are saved under ignored
`data/verification/ops-quality.log` and `data/verification/ops-activation.log`.
