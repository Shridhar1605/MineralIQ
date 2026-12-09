"""In-memory ranked search (Stage 4). Stdlib only.

Semantics mirror the planned PostgreSQL FTS deployment (tsvector over
title^3 + applicants^2 + taxonomy^2 + abstract^1, AND over query tokens):
weights live in WEIGHTS so the PG migration keeps identical ranking.
Filters (mineral/stage/kind) are exact pre-filters, like WHERE clauses.
"""
import re
import time

WEIGHTS = {"title": 3.0, "applicants": 2.0, "tax": 2.0, "abstract": 1.0}
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text):
    return _TOKEN.findall((text or "").lower())


# Chemical formulas, ores and trade terms a reader may type, mapped to the
# plain words records use. Each group of words must all appear in the same
# field. Expanded matches score at EXPANSION_WEIGHT of a direct match and always
# rank after records that match the typed words, so they only add results.
# Adapted from the query expansion in the MineralIQ-Rust-Upgrade fork; ambiguous
# entries there (anode, graphene, leaching -> one mineral) are left out.
_LITHIUM, _RARE_EARTH = ("lithium",), ("rare", "earth")
SYNONYMS = {
    **dict.fromkeys(("li2co3", "lioh", "licl", "li2o", "licoo2", "lifepo4", "lfp",
                     "spodumene", "lepidolite", "petalite"), (_LITHIUM,)),
    **dict.fromkeys(("ndfeb", "nd2fe14b", "nd2o3", "ndpr"), (("neodymium",), _RARE_EARTH)),
    "dy2o3": (("dysprosium",), _RARE_EARTH),
    **dict.fromkeys(("monazite", "bastnaesite", "bastnasite", "ree", "reo"), (_RARE_EARTH,)),
    **dict.fromkeys(("coso4", "co3o4", "cobaltite", "heterogenite"), (("cobalt",),)),
    **dict.fromkeys(("niso4", "ferronickel", "hpal", "mhp"), (("nickel",),)),
    **dict.fromkeys(("nmc", "nca"), (("nickel",), ("cobalt",))),
}
EXPANSION_WEIGHT = 0.5


def expand(tokens):
    """Synonym word groups for the typed tokens, minus words already typed."""
    typed, groups = set(tokens), []
    for t in tokens:
        for group in SYNONYMS.get(t, ()):
            if not set(group) <= typed and group not in groups:
                groups.append(group)
    return groups


class SearchIndex:
    def __init__(self, records):
        self.records = records
        self._fields = []
        for r in records:
            self._fields.append({
                "title": set(tokenize(r.get("title"))),
                "applicants": set(tokenize(" ".join(r.get("applicants", [])))),
                "tax": set(tokenize(r.get("tax_text"))),
                "abstract": set(tokenize(r.get("abstract"))),
            })

    def search(self, q, mineral=None, stage=None, kind=None, limit=10, offset=0, org=None,
               publication_from=None,publication_to=None,publication_months=None,relevance='all',classified_only=False,trl_band=None):
        from analytics.periods import publication_date,in_relevance
        t0 = time.perf_counter()
        tokens = tokenize(q)
        groups = expand(tokens)
        hits = []
        advanced=relevance!='all' or classified_only or publication_from or publication_to or publication_months
        for r, f in zip(self.records, self._fields):
            if advanced:
                if not in_relevance(r,relevance):continue
                if classified_only and not (r.get('mineral_ids') and r.get('stage_ids') and r.get('matrix_eligible',True)):continue
                if publication_from or publication_to or publication_months:
                    published=publication_date(r)
                    if not published:continue
                    value=published.isoformat()
                    if publication_from and value<str(publication_from):continue
                    if publication_to and value>str(publication_to):continue
                    if publication_months and value[:7] not in publication_months:continue
            if org and org not in r.get("orgs", []):
                continue
            if mineral and mineral not in r.get("mineral_ids", []):
                continue
            if stage and stage not in r.get("stage_ids", []):
                continue
            if kind and kind != r.get("kind"):
                continue
            if trl_band and (r.get("trl") or {}).get("band") != trl_band:
                continue
            direct = sum(WEIGHTS[k] for t in tokens for k in WEIGHTS if t in f[k])
            expanded = sum(WEIGHTS[k] for g in groups for k in WEIGHTS if all(t in f[k] for t in g)) if groups else 0
            if tokens and direct == 0 and expanded == 0:
                continue
            hits.append((direct, direct + EXPANSION_WEIGHT * expanded, r))
        # Direct matches keep exactly their previous order; records found only
        # through synonyms follow, best first.
        hits.sort(key=lambda h: (-h[0], -h[1] if h[0] == 0 else 0, h[2]["doc_id"]))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {"query": q, "elapsed_ms": round(elapsed_ms, 3),
                "count": len(hits),
                "results": [{"id": r["doc_id"], "title": r.get("title"),
                             "kind": r.get("kind"), "minerals": r.get("mineral_ids", []),
                             "stages": r.get("stage_ids", []),
                             "applicants": r.get("applicants", []),
                             "filing_date": r.get("filing_date"),
                             "publication_date": r.get("publication_date"),
                             "sources": r.get("sources") or [r.get("source_id")],
                             "source_id": r.get("source_id"), "trl": r.get("trl"), "score": s} for _, s, r in hits[max(0, offset):max(0, offset)+max(1, min(limit, 100))]]}
