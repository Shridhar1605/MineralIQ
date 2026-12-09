"""In-memory and Rust-accelerated hybrid ranked search (Stage 4 + Rust RRF upgrade).

Semantics in ``mode="legacy"`` match the original weighted token scan
(title^3 + applicants^2 + taxonomy^2 + abstract^1). ``mode="hybrid"`` uses
the compiled ``mineraliq_core.RustSearchIndex`` (BM25F + chemical-formula
expansion + char-3/4-gram cosine similarity fused with Reciprocal Rank Fusion).
"""
import re
import time

try:
    from mineraliq_core import RustSearchIndex as _RustSearchIndex
except ImportError:  # pragma: no cover - pure Python fallback
    _RustSearchIndex = None

WEIGHTS = {"title": 3.0, "applicants": 2.0, "tax": 2.0, "abstract": 1.0}
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text):
    return _TOKEN.findall((text or "").lower())


class SearchIndex:
    def __init__(self, records, use_rust=None):
        self.records = records
        self.use_rust = use_rust
        self._fields = None
        self._rust = None
        self._templates = [
            {
                "id": r["doc_id"],
                "title": r.get("title"),
                "kind": r.get("kind"),
                "minerals": r.get("mineral_ids", []),
                "stages": r.get("stage_ids", []),
                "applicants": r.get("applicants", []),
                "filing_date": r.get("filing_date"),
                "publication_date": r.get("publication_date"),
                "sources": r.get("sources") or [r.get("source_id")],
                "source_id": r.get("source_id"),
                "trl": r.get("trl"),
            }
            for r in records
        ]
        want_rust = _RustSearchIndex is not None and (
            use_rust is True or (use_rust is None and len(records) > 64)
        )
        if want_rust:
            self._rust = _RustSearchIndex(records)
        if self._rust is None or use_rust is False:
            self._build_py_fields()

    def _build_py_fields(self):
        if self._fields is not None:
            return
        self._fields = [
            {
                "title": set(tokenize(r.get("title"))),
                "applicants": set(tokenize(" ".join(r.get("applicants", [])))),
                "tax": set(tokenize(r.get("tax_text"))),
                "abstract": set(tokenize(r.get("abstract"))),
            }
            for r in self.records
        ]

    @staticmethod
    def _format_hit(score, r):
        return {
            "id": r["doc_id"],
            "title": r.get("title"),
            "kind": r.get("kind"),
            "minerals": r.get("mineral_ids", []),
            "stages": r.get("stage_ids", []),
            "applicants": r.get("applicants", []),
            "filing_date": r.get("filing_date"),
            "publication_date": r.get("publication_date"),
            "sources": r.get("sources") or [r.get("source_id")],
            "source_id": r.get("source_id"),
            "trl": r.get("trl"),
            "score": round(float(score), 6),
        }

    def search(
        self,
        q,
        mineral=None,
        stage=None,
        kind=None,
        limit=10,
        offset=0,
        org=None,
        publication_from=None,
        publication_to=None,
        publication_months=None,
        relevance="all",
        classified_only=False,
        trl_band=None,
        mode="legacy",
    ):
        t0 = time.perf_counter()

        # Use Rust engine for hybrid mode, forced Rust, or large corpora (>64 records)
        if self.use_rust is not False and _RustSearchIndex is not None:
            if mode == "hybrid" and self._rust is None:
                self._rust = _RustSearchIndex(self.records)
            if self._rust is not None and (mode == "hybrid" or self.use_rust is True or len(self.records) > 64):
                months_list = sorted(publication_months) if publication_months else None
                total_count, idx_scores = self._rust.search_indices(
                    q or "",
                    mineral=mineral,
                    stage=stage,
                    kind=kind,
                    limit=max(1, min(limit, 100)),
                    offset=max(0, offset),
                    org=org,
                    publication_from=str(publication_from) if publication_from else None,
                    publication_to=str(publication_to) if publication_to else None,
                    publication_months=months_list,
                    relevance=relevance,
                    classified_only=classified_only,
                    trl_band=trl_band,
                    mode=mode,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return {
                    "query": q,
                    "elapsed_ms": round(elapsed_ms, 3),
                    "count": total_count,
                    "results": [{**self._templates[i], "score": round(float(s), 6)} for i, s in idx_scores],
                }

        self._build_py_fields()
        tokens = tokenize(q)
        hits = []
        advanced = (
            relevance != "all"
            or classified_only
            or publication_from
            or publication_to
            or publication_months
        )
        if advanced:
            from analytics.periods import in_relevance, publication_date

        for idx, (r, f) in enumerate(zip(self.records, self._fields)):
            if advanced:
                if not in_relevance(r, relevance):
                    continue
                if classified_only and not (
                    r.get("mineral_ids") and r.get("stage_ids") and r.get("matrix_eligible", True)
                ):
                    continue
                if publication_from or publication_to or publication_months:
                    published = publication_date(r)
                    if not published:
                        continue
                    value = published.isoformat()
                    if publication_from and value < str(publication_from):
                        continue
                    if publication_to and value > str(publication_to):
                        continue
                    if publication_months and value[:7] not in publication_months:
                        continue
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
            score = sum(WEIGHTS[k] for t in tokens for k in WEIGHTS if t in f[k])
            if tokens and score == 0:
                continue
            hits.append((score, r["doc_id"], idx))
        hits.sort(key=lambda h: (-h[0], h[1]))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "query": q,
            "elapsed_ms": round(elapsed_ms, 3),
            "count": len(hits),
            "results": [
                {**self._templates[idx], "score": round(float(s), 6)}
                for s, _, idx in hits[max(0, offset) : max(0, offset) + max(1, min(limit, 100))]
            ],
        }
