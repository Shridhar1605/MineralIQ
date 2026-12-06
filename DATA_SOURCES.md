# DATA_SOURCES.md — every source, licence/terms, access date (Stage-plan §4)
All harvesting respects robots.txt + ≤1 req/s. No CAPTCHA/login bypass. Every record stores source_url + fetched_at.

| Source | Kind | Access | Licence / terms | Date checked |
|---|---|---|---|---|
| Google Patents Public Datasets (BigQuery `patents-public-data`) | patent bulk | BigQuery export, select columns only, export once to Parquet | Google Patents ToS; free tier 1 TB/mo — dry-run first | 2026-09-17 |
| WIPO PATENTSCOPE (IN filings) | patent | Web + API, bibliographic only | WIPO ToS, attribution | 2026-09-17 |
| InPASS (ipindiaservices.gov.in) | patent legal status | MANUAL spot checks only (CAPTCHA site, never scraped) | IPO terms; manual fair use | 2026-09-17 |
| CSIR-NML site + annual reports | rd | requests ≤1/s, PDF via pdfplumber | Public reports, attribution | 2026-09-17 |
| CSIR-IMMT site + annual reports | rd | requests ≤1/s | Public reports, attribution | 2026-09-17 |
| JNARDDC / NCMM portals | rd | requests ≤1/s | Public info, attribution | 2026-09-17 |
| DST / SERB project listings | rd | requests ≤1/s | Public info, attribution | 2026-09-17 |
| OpenAlex / CrossRef | publication metadata | API (check if OpenAlex now needs key — see spike) | CC0 / Crossref ToS | 2026-09-17 |
| PSU annual reports (NALCO/HCL/IREL/KABIL/MECL), Ministry of Mines reports | rd | PDF download | Public reports, attribution | 2026-09-17 |

## Google Patents via BigQuery — access and cost control

Table: `patents-public-data.patents.publications` (Google Patents Public Data,
CC BY 4.0, attribution required in the report and the UI footer).

Billing is on **bytes scanned**, not rows returned, and the table is multi
terabyte. The free tier is 1 TB per calendar month. `scripts/bq_spike.py`
therefore always dry-runs first, prints the estimate, and refuses to bill a
query above `--budget-gb` (default 25). The export is written once to local
Parquet and the pipeline reads that file; the table is never re-queried.

Setup:

1. Service-account key stored outside the repo, mode 600.
2. `GOOGLE_APPLICATION_CREDENTIALS` points at it.
3. The service account needs `roles/bigquery.jobUser` on the billing project.
   Reading the public dataset alone is not enough: creating any job, including
   a dry run, requires that role.

## PRIMARY patent source: Official Journal of the Patent Office (India)

Decided 2026-09-23 after the Google Patents BigQuery spike failed for India
(see docs/spikes/patent_source.md) and alternative API access was not yet configured. EPO OPS now supplements
this source; it has a free 4 GB/week tier and requires an approved developer
account and application credentials. See [live feed setup](docs/live_feed.md).

- Publisher: Office of the Controller General of Patents, Designs and Trade
  Marks, Government of India. Weekly, public.
- Listing: https://search.ipindia.gov.in/IPOJournal/Journal/Patent
  (1,031 journals, 39/2005 to date, as of 2026-09-23).
- Access: no login, no CAPTCHA. `robots.txt` on ipindia.gov.in is
  `Disallow:` (empty); search.ipindia.gov.in serves none. Checked 2026-09-23.
- Mechanism: each part is a POST to /IPOJournal/Journal/ViewJournal with a
  hidden FileName the listing page renders. **We only submit FileName values
  read from the page**; a constructed or edited value is refused in code
  before any request (guidelines Section 15). Up to four workers by default (hard cap eight), with a shared one-second
  minimum request-start gap, adaptive backoff, an identified User-Agent and
  cached PDFs.
- Content used: Parts I and II (published applications, WIPO INID fields:
  application number, dates, title, IPC, applicants, inventors, abstract).
  Part III (weekly FER lists) and Part IV (designs) are skipped by default.
- Volume, issue 38/2026: 2,753 published applications in Parts I and II,
  about 43 MB, about 2.5 minutes to fetch at the polite pace.
- Parser completeness on that issue: 100% for application number, title,
  abstract, applicants, IPC and dates; 99.3% for inventors (Part II).
- Attribution: "Source: Official Journal of the Patent Office, Government of
  India" in the report and the UI footer.
- Tooling: `scripts/harvest_ipo.py`, parser `backend/app/ingest/ipo_journal.py`,
  requires `pdftotext` (poppler).

Google Patents BigQuery is retained only as a documented negative result.

## Supplemental patent source: EPO Open Patent Services

Authenticated REST retrieval of Indian publications from January 2025 for the
five pilot minerals. Search pages discover publication numbers; batch biblio
retrieval supplies titles, applicants, application references, IPC and available
abstracts. Application identities deduplicate the two sources without merging
families. Original observations and field provenance remain in PostgreSQL.

The client enforces adaptive throttling and a persisted 3.5 GB/week application
budget within the free tier. Indian title/abstract coverage is measured by the
initial authenticated quality probe; it is not assumed. Families, legal events
and full text are outside this integration.

[Official API](https://developers.epo.org/apis/ops-v32) ·
[Fair-use policy](https://www.epo.org/en/service-support/ordering/fair-use)

Authenticated validation on 2026-10-20: OPS reported 91 Indian publications
from 2025 onward. Pilot queries returned one REE match (title present, abstract
absent) already held through IPO. It was merged successfully with source
provenance retained. This measured coverage supports keeping IPO as the main
source; OPS is supplemental.

## Live research sources — activated 21 October 2026

OpenAlex public works metadata now supplies Indian-affiliated publications from
January 2025 for the five pilot mineral vocabularies. DOI, actual publication
date, affiliation country evidence and original JSON are retained. Metadata is
CC0; missing abstracts remain missing. Basic numbered pages are used, with date
partitioning beyond 10,000 results. No account or paid API access was purchased.
[Authentication/paging](https://help.openalex.org/api/authentication/) and
[filter semantics](https://help.openalex.org/api/filtering/) were checked live.

Live institutional project records now come from the official
[NML project portfolio](https://www.nmlindia.org/projects/projects-non-ferrous-processing-group)
and [Ministry of Mines ongoing registry](https://research.mines.gov.in/OngoingProjectsDetails.aspx).
Robots policies and observed public pagination are respected. Public project text
is retained with attribution and raw evidence; the Ministry is not assumed to be
the performer. Undated portfolio entries are explicitly excluded from the
publication-date comparison. Other sample institutional adapters remain offline;
this implementation does not claim universal Indian R&D coverage.

See [research pipeline and review workflow](docs/research_pipeline.md).

## Indian institutional repositories over OAI-PMH (added 2026-12-06)

OAI-PMH is the standard metadata-harvesting protocol for open-access
repositories, so one adapter (`backend/app/ingest/oai.py`) serves any Indian
repository that exposes it. Only Dublin Core metadata is fetched (title,
abstract, authors, date, identifiers); full text is never downloaded. Requests
go through the same `ResearchHTTP` client as the other research sources
(robots.txt check, ≥1.1 s between requests, daily request budget, 10 MB cap).
Items are kept when the text mentions a pilot mineral and `dc:date` is on or
after January 2025. OAI `from` datestamps are last-modified dates, so they
only bound the request; the publication date comes from `dc:date`.

| Source id | Repository | Endpoint | Scope | Checked |
|---|---|---|---|---|
| `nml_eprints` | Eprints@NML, CSIR-National Metallurgical Laboratory | https://eprints.nmlindia.org/cgi/oai2 | Whole repository (≈2,400 items; NML papers, reports, theses) | 2026-12-06, `Identify` and `ListRecords` OK |
| `niscpr_nopr` | NIScPR Online Periodical Repository (CSIR) | https://nopr.niscpr.res.in/oai/request | Sets: Indian J. Chemical Technology (`com_123456789_55`), Indian J. Engineering & Materials Sciences (`_36`), J. Scientific & Industrial Research (`_46`) | 2026-12-06, 2025–26 lithium, nickel, cerium and graphite papers returned |

Run one source by hand: `python3 scripts/live_feed.py --source nml_eprints`.

Probed on 2026-12-06 and **not** added (no working OAI-PMH endpoint from
this network): Shodhganga/INFLIBNET (`/oai/request` returns 404), IISc etd
(under maintenance), IISc ePrints (blocked by a web application firewall),
CSIR-CECRI KRC (404), CSIR Central (404), IIT Bombay DSpace (TLS failure).
Retry these before the next release; each needs only a new entry in
`REPOSITORIES`.
