"""Patent source quality probes: supplemental EPO OPS and optional Lens.org.

Why this exists: the Google Patents BigQuery spike showed that a count can
mislead. That dataset holds 83,504 Indian records but only 238 have a title,
so "records exist" said nothing about "records are usable". This probe
therefore reports two things per source:

  1. how many Indian publications match each pilot mineral, and
  2. for a small sample, whether the title and abstract are actually present.

A source passes only if both look healthy.

Credentials live OUTSIDE the repository, mode 600, and are never printed:

  ~/.config/mineraliq/epo_ops.json   {"key": "...", "secret": "..."}
  ~/.config/mineraliq/lens_token     one line, the Lens access token

Compliance (plan Section 4): authenticated API access only, no scraping,
requests spaced out and backed off on throttling responses.

Usage:
  python3 scripts/source_probe.py            # both sources
  python3 scripts/source_probe.py --only ops
  python3 scripts/source_probe.py --only lens
"""
import argparse
import os
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CONF = pathlib.Path.home() / ".config" / "mineraliq"
LENS_TOKEN = CONF / "lens_token"

LENS_SEARCH = "https://api.lens.org/patent/search"

PILOT = {
    "LI": ["lithium", "spodumene", "lepidolite"],
    "REE": ["neodymium", "praseodymium", "dysprosium", "monazite", "lanthanum"],
    "GRA": ["graphite", "graphene"],
    "CO": ["cobalt"],
    "NI": ["nickel", "laterite"],
}
SINCE_YEAR = 2010
UA = "MineralIQ-CMiH2026/0.1 (academic hackathon prototype)"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _request(url, data=None, headers=None, method=None, retries=3):
    """HTTP with polite backoff. Returns (status, headers, body_text)."""
    hdrs = {"User-Agent": UA, **(headers or {})}
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code in (429, 503) and attempt < retries - 1:
                wait = int(e.headers.get("Retry-After", "0") or 0) or 15 * (attempt + 1)
                print(f"    throttled ({e.code}), waiting {wait}s")
                time.sleep(wait)
                continue
            return e.code, dict(e.headers), body
    return 0, {}, "retries exhausted"


def _sample_quality(samples):
    """Fraction of sampled records that carry a non-empty title and abstract."""
    if not samples:
        return 0.0, 0.0
    t = sum(1 for s in samples if (s.get("title") or "").strip()) / len(samples)
    a = sum(1 for s in samples if (s.get("abstract") or "").strip()) / len(samples)
    return t, a


# --------------------------------------------------------------------------- #
# EPO Open Patent Services
# --------------------------------------------------------------------------- #
def probe_ops():
    """Use the production client, parser, quota accounting and five-mineral probe."""
    print("\n=== EPO Open Patent Services ===")
    if not os.getenv('DATABASE_URL'):
        print('  configure DATABASE_URL and run scripts/live_feed.py migrate first')
        return None
    root = pathlib.Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/'backend/app'))
    from ingest.live import OPSHarvester
    from storage.postgres import PostgresRepository
    repository = PostgresRepository()
    with repository.feed_lock():
        report = OPSHarvester(repository).probe()
    n = sum(r['sample'] for r in report.values())
    return {'source':'epo_ops', 'counts':{m:r['matches'] for m,r in report.items()},
            'sample_title':sum(r['with_title'] for r in report.values())/n if n else 0,
            'sample_abstract':sum(r['with_abstract'] for r in report.values())/n if n else 0}


# --------------------------------------------------------------------------- #
# Lens.org
# --------------------------------------------------------------------------- #
def lens_search(token, query_string, size=0, include=None):
    body = {"query": {"query_string": {"query": query_string}}, "size": size}
    if include:
        body["include"] = include
    status, headers, text = _request(
        LENS_SEARCH, data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST")
    remaining = {k: v for k, v in headers.items() if k.lower().startswith("x-rate-limit")}
    time.sleep(PAUSE_S)
    return status, text, remaining


def probe_lens():
    print("\n=== Lens.org ===")
    if not LENS_TOKEN.exists():
        print(f"  no token at {LENS_TOKEN}; skipping")
        return None
    token = LENS_TOKEN.read_text().strip()
    base = f"jurisdiction:IN AND year_published:[{SINCE_YEAR} TO 2026]"
    counts = {}
    status, text, remaining = lens_search(token, base)
    if status != 200:
        print(f"  search failed [{status}]: {text[:240]}")
        return None
    counts["ALL_IN"] = json.loads(text).get("total", 0)
    print(f"  Indian publications {SINCE_YEAR}+ : {counts['ALL_IN']:,}")
    if remaining:
        print(f"  rate-limit headers           : {remaining}")
    for mineral, terms in PILOT.items():
        ors = " OR ".join(terms)
        q = f"{base} AND (title:({ors}) OR abstract:({ors}))"
        status, text, _ = lens_search(token, q)
        counts[mineral] = json.loads(text).get("total", 0) if status == 200 else f"error {status}"
        shown = f"{counts[mineral]:,}" if isinstance(counts[mineral], int) else counts[mineral]
        print(f"  {mineral:4s} title/abstract matches  : {shown}")

    ors = " OR ".join(PILOT["LI"] + PILOT["REE"])
    q = f"{base} AND (title:({ors}) OR abstract:({ors}))"
    status, text, _ = lens_search(token, q, size=10,
                                  include=["lens_id", "doc_number", "kind",
                                           "biblio.invention_title", "abstract"])
    samples = []
    if status == 200:
        for d in json.loads(text).get("data", []):
            titles = (d.get("biblio") or {}).get("invention_title") or []
            abstracts = d.get("abstract") or []
            pick = lambda xs: next((x.get("text", "") for x in xs if x.get("lang") == "en"),
                                   xs[0].get("text", "") if xs else "")
            samples.append({"id": f"IN{d.get('doc_number','')}{d.get('kind','')}",
                            "title": pick(titles), "abstract": pick(abstracts)})
    t, a = _sample_quality(samples)
    print(f"  sample of {len(samples)}: {t:.0%} have a title, {a:.0%} have an abstract")
    for s in samples[:4]:
        print(f"    {s['id']:18s} {s['title'][:70]}")
    return {"source": "lens", "counts": counts, "sample_title": t, "sample_abstract": a}


# --------------------------------------------------------------------------- #
def verdict(result):
    """Pass only if the volume is there AND the sampled content is real."""
    if not result:
        return "NOT RUN"
    c = result["counts"]
    pilot = sum(v for k, v in c.items() if k != "ALL_IN" and isinstance(v, int))
    ok_volume = pilot >= 2000
    ok_content = result["sample_title"] >= 0.8 and result["sample_abstract"] >= 0.6
    return (f"{'PASS' if ok_volume and ok_content else 'FAIL'} "
            f"(pilot matches {pilot:,} vs 2,000 target, overlaps counted per mineral; "
            f"titles {result['sample_title']:.0%}, abstracts {result['sample_abstract']:.0%})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["ops", "lens"])
    args = ap.parse_args()
    results = {}
    if args.only in (None, "ops"):
        results["ops"] = probe_ops()
    if args.only in (None, "lens"):
        results["lens"] = probe_lens()
    print("\n=== Verdict (Stage 1 volume check) ===")
    for name, r in results.items():
        print(f"  {name:5s} {verdict(r)}")
    print(json.dumps({k: v for k, v in results.items() if v}, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
