"""Comprehensive Old (Python Baseline) vs. New (Rust + AI Upgrades) Benchmark for MineralIQ.

Measures:
  1. Search: index build time, p50/p95/p99 latency, QPS, and Recall@10 / MRR@10
     on golden queries + chemical-formula/synonym/typo queries at 1k, 10k, 25k records.
  2. Classification: pure-Python LinearClassifier vs. Rust FastLinearClassifier
     parallel batch inference (records/sec, latency, exact parity).
  3. Analytics & Graph: Python gaps/collaborations vs. Rust matrix + PageRank graph
     + strategic whitespace + emerging topic burst detection at 1k, 10k records.
  4. Research & File Fetching: sequential Python urllib vs. Rust tokio async
     mineraliq-fetch (cold fetch + warm ETag 304 incremental re-fetch) against a
     60-endpoint local HTTP server with 30ms simulated network latency.

Usage:
  python benchmarks/run_benchmark.py
"""
import datetime as dt
import http.server
import importlib.util
import json
import math
import os
import pathlib
import random
import socketserver
import statistics
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "app"))

from analytics.gaps import build_matrix, collaborations, collaboration_graph, emerging_topics, rank_whitespace  # noqa: E402
from classify.fast import FastLinearClassifier  # noqa: E402
from classify.learned import LinearClassifier  # noqa: E402
from search.index import SearchIndex  # noqa: E402
from search.store import load_golden_records  # noqa: E402


def _rss_mb():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        h = k32.GetCurrentProcess()
        if k32.K32GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
    return 0.0


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def generate_scaled_corpus(golden, n, seed=42):
    rng = random.Random(seed)
    orgs_pool = [
        "CSIR-National Metallurgical Laboratory",
        "CSIR-Institute of Minerals and Materials Technology",
        "IIT Bombay",
        "IIT Madras",
        "IIT Delhi",
        "IIT Kharagpur",
        "JNARDDC",
        "IREL (India) Limited",
        "KABIL",
        "GSI",
        "ARCI Hyderabad",
        "NFTDC",
        "BARC",
        "Attero Recycling",
        "Lohum Cleantech",
        "Exigo Recycling",
        "NIT Rourkela",
        "CSIR-CECRI",
    ]
    extra_snippets = [
        ("LI", "extraction_refining", "Direct brine ion-exchange membrane concentration study", "Electrodialysis and alkaline salt precipitation trial."),
        ("REE", "recycling", "Rare earth rotor dismantling and acid dissolution", "Hydrometallurgical recovery of heavy oxides from scrap."),
        ("GRA", "materials", "Natural flake anode coating for energy storage cells", "Purification and carbonization for high-rate electrodes."),
        ("CO", "recycling", "Cathode black mass solvent separation of transition metals", "Cyanex extractant separation of CoSO4 and NiSO4."),
        ("NI", "extraction_refining", "High-pressure acid leaching of laterite ore", "Mixed hydroxide precipitate MHP refining for battery nickel."),
        ("LI", "exploration", "Sentinel-2 hyperspectral pegmatite prospectivity survey", "Remote sensing and geochemical assay of hard-rock deposits."),
    ]
    records = []
    # Include golden records once at the front for deterministic recall checks
    for r in golden:
        rec = dict(r)
        rec.setdefault("publication_date", "2025-05-15")
        rec.setdefault("relevance", "in_scope")
        rec.setdefault("matrix_eligible", True)
        records.append(rec)

    months = [f"2025-{m:02d}-{(m * 2 % 27) + 1:02d}" for m in range(1, 13)] + [
        f"2026-{m:02d}-{(m * 3 % 27) + 1:02d}" for m in range(1, 10)
    ]
    for i in range(len(golden), n):
        m_id, s_id, t_snip, a_snip = extra_snippets[i % len(extra_snippets)]
        org1 = orgs_pool[i % len(orgs_pool)]
        org2 = orgs_pool[(i * 7 + 3) % len(orgs_pool)]
        orgs = sorted({org1} if i % 3 else {org1, org2})
        # Inject recent surge for black mass & dle in late 2026
        pub_date = months[i % len(months)]
        burst_tag = " black mass bioleaching membrane" if (pub_date >= "2026-06-01" and i % 4 == 0) else ""
        rec = {
            "doc_id": f"BENCH-{i:06d}",
            "kind": ("patent" if i % 2 == 0 else "publication" if i % 3 == 0 else "rd"),
            "source_id": "ipo_journal" if i % 2 == 0 else "openalex",
            "title": f"{t_snip} batch {i % 97}{burst_tag}",
            "abstract": f"{a_snip} Variant {i % 31}.{burst_tag}",
            "applicants": orgs,
            "orgs": orgs,
            "mineral_ids": [m_id],
            "stage_ids": [s_id],
            "tax_text": f"{m_id} {s_id}",
            "filing_date": pub_date,
            "publication_date": pub_date,
            "relevance": "in_scope",
            "matrix_eligible": True,
            "trl": {"band": rng.choice(["research", "development", "deployment"]), "level": rng.randint(2, 8)},
        }
        records.append(rec)
    return records


def bench_search(golden):
    # Add 2 formula/typo golden targets to test semantic/formula recall
    chem_targets = [
        {
            "doc_id": "CHEM-LI2CO3",
            "kind": "patent",
            "source_id": "ipo_journal",
            "title": "Continuous precipitation of Li2CO3 from geothermal brine",
            "abstract": "Alkaline carbonate crystallization for battery grade salt.",
            "applicants": ["CSIR-NML"],
            "orgs": ["CSIR-National Metallurgical Laboratory"],
            "mineral_ids": ["LI"],
            "stage_ids": ["extraction_refining"],
            "tax_text": "Lithium Extraction / Refining",
            "publication_date": "2025-09-10",
            "relevance": "in_scope",
            "matrix_eligible": True,
        },
        {
            "doc_id": "CHEM-NDFEB",
            "kind": "publication",
            "source_id": "openalex",
            "title": "Acid leaching of sintered NdFeB rotor magnets",
            "abstract": "Selective recovery of neodymium and dysprosium.",
            "applicants": ["IIT Bombay"],
            "orgs": ["IIT Bombay"],
            "mineral_ids": ["REE"],
            "stage_ids": ["recycling"],
            "tax_text": "Rare Earth Elements Recycling",
            "publication_date": "2025-10-12",
            "relevance": "in_scope",
            "matrix_eligible": True,
        },
    ]
    base_with_chem = golden + chem_targets
    gq = json.loads((ROOT / "fixtures" / "golden_queries.json").read_text())["queries"]
    semantic_queries = [
        {"q": "lithium carbonate Li2CO3", "expected_top": "CHEM-LI2CO3"},
        {"q": "neodymum magnet recyling", "expected_top": "CHEM-NDFEB"},  # intentional typos
        {"q": "Li2CO3", "expected_top": "CHEM-LI2CO3"},
        {"q": "NdFeB", "expected_top": "CHEM-NDFEB"},
    ]

    results = {}
    for size in (1000, 10000, 25000):
        corpus = generate_scaled_corpus(base_with_chem, size)

        # Old Python SearchIndex (force pure-Python legacy engine)
        t0 = time.perf_counter()
        old_idx = SearchIndex(corpus, use_rust=False)
        old_build_ms = (time.perf_counter() - t0) * 1000.0

        # New Rust Hybrid SearchIndex
        t0 = time.perf_counter()
        new_idx = SearchIndex(corpus, use_rust=True)
        new_build_ms = (time.perf_counter() - t0) * 1000.0

        test_queries = [q["q"] for q in gq] + [q["q"] for q in semantic_queries]

        # Warm-up
        old_idx.search(test_queries[0], mode="legacy")
        new_idx.search(test_queries[0], mode="hybrid")

        old_lat = []
        new_lat = []
        # Repeat queries enough times to measure stable percentiles
        reps = 3 if size >= 10000 else 5
        for _ in range(reps):
            for q in test_queries:
                ts = time.perf_counter()
                old_idx.search(q, mode="legacy")
                old_lat.append((time.perf_counter() - ts) * 1000.0)

                ts = time.perf_counter()
                new_idx.search(q, mode="hybrid")
                new_lat.append((time.perf_counter() - ts) * 1000.0)

        old_lat.sort()
        new_lat.sort()
        old_p50 = _percentile(old_lat, 0.50)
        old_p95 = _percentile(old_lat, 0.95)
        old_p99 = _percentile(old_lat, 0.99)
        new_p50 = _percentile(new_lat, 0.50)
        new_p95 = _percentile(new_lat, 0.95)
        new_p99 = _percentile(new_lat, 0.99)

        old_qps = 1000.0 / max(statistics.mean(old_lat), 1e-6)
        new_qps = 1000.0 / max(statistics.mean(new_lat), 1e-6)

        # Recall@10 and MRR@10 on semantic/formula/typo queries (at 1k corpus)
        quality = {}
        if size == 1000:
            def eval_q(idx, mode, queries):
                hits10 = 0
                rr_sum = 0.0
                for item in queries:
                    res = idx.search(
                        item["q"],
                        mineral=item.get("mineral"),
                        stage=item.get("stage"),
                        kind=item.get("kind"),
                        limit=10,
                        mode=mode,
                    )["results"]
                    ids = [r["id"] for r in res]
                    if item["expected_top"] in ids:
                        hits10 += 1
                        rr_sum += 1.0 / (ids.index(item["expected_top"]) + 1)
                n_q = max(1, len(queries))
                return {"recall_at_10": round(hits10 / n_q, 4), "mrr_at_10": round(rr_sum / n_q, 4)}

            quality = {
                "golden_queries_old": eval_q(old_idx, "legacy", gq),
                "golden_queries_new": eval_q(new_idx, "hybrid", gq),
                "formula_typo_queries_old": eval_q(old_idx, "legacy", semantic_queries),
                "formula_typo_queries_new": eval_q(new_idx, "hybrid", semantic_queries),
            }

        results[str(size)] = {
            "old_build_ms": round(old_build_ms, 2),
            "new_build_ms": round(new_build_ms, 2),
            "old_p50_ms": round(old_p50, 3),
            "new_p50_ms": round(new_p50, 3),
            "old_p95_ms": round(old_p95, 3),
            "new_p95_ms": round(new_p95, 3),
            "old_p99_ms": round(old_p99, 3),
            "new_p99_ms": round(new_p99, 3),
            "old_qps": round(old_qps, 1),
            "new_qps": round(new_qps, 1),
            "speedup_p50": round(old_p50 / max(new_p50, 1e-6), 2),
            **({"quality": quality} if quality else {}),
        }
    return results


def bench_classifier(golden):
    # Build a synthetic 2,500-feature artifact mimicking real trained linear-tfidf-v1 scale
    vocab = {}
    base_words = [
        "lithium", "spodumene", "lepidolite", "brine", "carbonate", "li2co3", "rare", "earth",
        "neodymium", "dysprosium", "monazite", "ndfeb", "graphite", "flake", "anode", "graphene",
        "cobalt", "nickel", "laterite", "hpal", "leaching", "hydrometallurgical", "pyrometallurgical",
        "solvent", "extraction", "flotation", "magnet", "recycling", "black", "mass", "cathode",
        "exploration", "mining", "beneficiation", "refining", "materials", "membrane", "ion",
    ]
    for w in base_words:
        vocab[f"w:{w}"] = len(vocab)
    for i in range(len(vocab), 2500):
        vocab[f"c:t{i:04d}"] = i
    labels = [
        "relevant", "m:LI", "m:REE", "m:GRA", "m:CO", "m:NI",
        "s:exploration", "s:mining", "s:beneficiation", "s:extraction_refining", "s:materials", "s:recycling",
    ]
    rng = random.Random(7)
    idf = [round(1.0 + rng.random() * 2.5, 4) for _ in vocab]
    weights = [[round((rng.random() - 0.45) * 2.0, 4) for _ in vocab] for _ in labels]
    bias = [-0.2] * len(labels)
    thresholds = {l: 0.5 for l in labels}
    thresholds["relevant"] = 0.65
    artifact = {
        "vocabulary": vocab,
        "idf": idf,
        "weights": weights,
        "bias": bias,
        "labels": labels,
        "thresholds": thresholds,
    }

    py_clf = LinearClassifier(artifact)
    rs_clf = FastLinearClassifier(artifact)
    assert rs_clf.backend == "rust"

    # Verify exact prediction parity on golden records
    parity_matches = 0
    for r in golden:
        p1 = py_clf.predict(r.get("title", ""), r.get("abstract", ""))
        p2 = rs_clf.predict(r.get("title", ""), r.get("abstract", ""))
        if p1["mineral_ids"] == p2["mineral_ids"] and p1["stage_ids"] == p2["stage_ids"] and p1["relevance"] == p2["relevance"]:
            parity_matches += 1

    results = {"parity_rate": round(parity_matches / max(1, len(golden)), 4)}
    for size in (1000, 10000):
        corpus = generate_scaled_corpus(golden, size)
        pairs = [(r.get("title", ""), r.get("abstract", "")) for r in corpus]

        t0 = time.perf_counter()
        _ = [py_clf.predict(t, a) for t, a in pairs]
        old_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        _ = rs_clf.predict_batch(pairs)
        new_ms = (time.perf_counter() - t0) * 1000.0

        old_rps = size / max(old_ms / 1000.0, 1e-6)
        new_rps = size / max(new_ms / 1000.0, 1e-6)
        results[str(size)] = {
            "old_ms": round(old_ms, 2),
            "new_ms": round(new_ms, 2),
            "old_records_per_sec": round(old_rps, 1),
            "new_records_per_sec": round(new_rps, 1),
            "speedup": round(old_ms / max(new_ms, 1e-6), 2),
        }
    return results


def bench_analytics(golden):
    results = {}
    for size in (1000, 10000):
        corpus = generate_scaled_corpus(golden, size)

        t0 = time.perf_counter()
        m = build_matrix(corpus)
        _ = rank_whitespace(m)
        _ = collaborations(corpus)
        old_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        _ = collaboration_graph(corpus, limit=50)
        new_graph_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        _ = emerging_topics(corpus, top_k=15, min_total=3)
        burst_ms = (time.perf_counter() - t0) * 1000.0

        results[str(size)] = {
            "old_ms": round(old_ms, 2),
            "new_graph_ms": round(new_graph_ms, 2),
            "new_burst_ms": round(burst_ms, 2),
            "new_total_ms": round(new_graph_ms + burst_ms, 2),
        }
    return results


def bench_fetcher():
    spec = importlib.util.spec_from_file_location("fetch_research", ROOT / "scripts" / "fetch_research.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    n_endpoints = 60
    latency_s = 0.03  # 30ms realistic simulated network RTT

    class LatencyHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            time.sleep(latency_s)
            etag = f'"v1-{self.path}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.end_headers()
                return
            payload = json.dumps({
                "endpoint": self.path,
                "title": "Lithium carbonate and NdFeB recovery research record",
                "abstract": "Simulated realistic Indian critical mineral payload.",
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True

    with ReusableTCPServer(("127.0.0.1", 0), LatencyHandler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base_url = f"http://127.0.0.1:{port}"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = pathlib.Path(tmp)
                plan = mod.run_fetch(
                    plan=True,
                    manifest=tmp_path / "manifest.json",
                    mock_base_url=base_url,
                    mock_count=n_endpoints,
                )
                urls = [task["url"] for task in plan["tasks"]]

                # Old: sequential Python urllib (like ResearchHTTP)
                t0 = time.perf_counter()
                old_bytes = 0
                for u in urls:
                    with urllib.request.urlopen(u, timeout=10) as resp:
                        old_bytes += len(resp.read())
                old_sec = time.perf_counter() - t0

                # New (Cold): Rust tokio concurrent fetcher (concurrency=12)
                cold = mod.run_fetch(
                    cache_dir=tmp_path / "cache",
                    manifest=tmp_path / "manifest.json",
                    out=tmp_path / "fetched.jsonl",
                    concurrency=12,
                    mock_base_url=base_url,
                    mock_count=n_endpoints,
                )
                cold_sec = cold["elapsed_ms"] / 1000.0

                # New (Warm): Second run with ETag 304 cache validation
                warm = mod.run_fetch(
                    cache_dir=tmp_path / "cache",
                    manifest=tmp_path / "manifest.json",
                    out=tmp_path / "fetched.jsonl",
                    concurrency=12,
                    mock_base_url=base_url,
                    mock_count=n_endpoints,
                )
                warm_sec = warm["elapsed_ms"] / 1000.0

                return {
                    "endpoints": n_endpoints,
                    "simulated_rtt_ms": int(latency_s * 1000),
                    "old_seq_sec": round(old_sec, 3),
                    "old_docs_per_sec": round(n_endpoints / max(old_sec, 1e-6), 2),
                    "new_cold_sec": round(cold_sec, 3),
                    "new_cold_docs_per_sec": round(cold["docs_per_sec"], 2),
                    "new_warm_304_sec": round(warm_sec, 3),
                    "new_warm_cached_304": warm["cached_304"],
                    "speedup_cold": round(old_sec / max(cold_sec, 1e-6), 2),
                    "speedup_warm": round(old_sec / max(warm_sec, 1e-6), 2),
                    "cold_bytes": cold["total_bytes"],
                    "warm_bytes": warm["total_bytes"],
                }
        finally:
            srv.shutdown()


def render_markdown(report):
    s = report["search"]
    c = report["classifier"]
    a = report["analytics"]
    f = report["fetcher"]
    lines = [
        "# MineralIQ Benchmark Report: Old (Python Baseline) vs. New (Rust + AI Upgrades)",
        "",
        f"- **Generated at:** `{report['generated_at']}`",
        f"- **Peak RSS (MB):** `{report['rss_mb']}`",
        "",
        "## 1. Search Engine (Old Weighted Token Scan vs. New Rust BM25F + Char-Ngram RRF)",
        "",
        "| Corpus Size | Old Build (ms) | New Build (ms) | Old p50 (ms) | New p50 (ms) | Old p95 (ms) | New p95 (ms) | Old QPS | New QPS | Speedup (p50) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sz in ("1000", "10000", "25000"):
        r = s[sz]
        lines.append(
            f"| {int(sz):,} | {r['old_build_ms']} | {r['new_build_ms']} | {r['old_p50_ms']} | {r['new_p50_ms']} | "
            f"{r['old_p95_ms']} | {r['new_p95_ms']} | {r['old_qps']} | {r['new_qps']} | **{r['speedup_p50']}x** |"
        )
    q1 = s["1000"]["quality"]
    lines += [
        "",
        "### Retrieval Quality (1,000-Record Corpus)",
        "",
        "| Query Suite | Old Recall@10 | New Recall@10 | Old MRR@10 | New MRR@10 |",
        "|---|---:|---:|---:|---:|",
        f"| Frozen Golden Queries (`n=20`) | {q1['golden_queries_old']['recall_at_10']} | {q1['golden_queries_new']['recall_at_10']} | {q1['golden_queries_old']['mrr_at_10']} | {q1['golden_queries_new']['mrr_at_10']} |",
        f"| Chemical Formula & Typo Queries (`Li2CO3`, `NdFeB`, typos) | {q1['formula_typo_queries_old']['recall_at_10']} | **{q1['formula_typo_queries_new']['recall_at_10']}** | {q1['formula_typo_queries_old']['mrr_at_10']} | **{q1['formula_typo_queries_new']['mrr_at_10']}** |",
        "",
        "## 2. ML Classifier Inference (Old Python Loop vs. New Rust Rayon Batch)",
        "",
        f"- **Exact Prediction Parity on Golden Set:** `{c['parity_rate'] * 100:.1f}%`",
        "",
        "| Batch Size | Old Time (ms) | New Time (ms) | Old Throughput (rec/s) | New Throughput (rec/s) | Speedup |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for sz in ("1000", "10000"):
        r = c[sz]
        lines.append(
            f"| {int(sz):,} | {r['old_ms']} | {r['new_ms']} | {r['old_records_per_sec']} | {r['new_records_per_sec']} | **{r['speedup']}x** |"
        )
    lines += [
        "",
        "## 3. Gap Matrix, Collaboration Graph & Burst Detection (Old Python vs. New Rust)",
        "",
        "| Corpus Size | Old Matrix+Collab (ms) | New Rust Matrix+PageRank+Collab (ms) | New Rust Emerging-Burst Detection (ms) |",
        "|---:|---:|---:|---:|",
    ]
    for sz in ("1000", "10000"):
        r = a[sz]
        lines.append(f"| {int(sz):,} | {r['old_ms']} | {r['new_graph_ms']} | {r['new_burst_ms']} |")
    lines += [
        "",
        "## 4. Research & File Fetcher (Old Sequential `urllib` vs. New Rust `mineraliq-fetch`)",
        "",
        f"Simulated **{f['endpoints']} endpoints** across OpenAlex/OAI-PMH/CSIR/IPO with **{f['simulated_rtt_ms']} ms RTT**:",
        "",
        "| Mode | Wall Time (sec) | Throughput (docs/sec) | Bytes Transferred | Cache 304 Hits | Speedup vs Old |",
        "|---|---:|---:|---:|---:|---:|",
        f"| Old: Sequential Python `urllib` | {f['old_seq_sec']} | {f['old_docs_per_sec']} | - | 0 | 1.0x |",
        f"| New: Rust `tokio` Concurrent (Cold, c=12) | {f['new_cold_sec']} | {f['new_cold_docs_per_sec']} | {f['cold_bytes']:,} | 0 | **{f['speedup_cold']}x** |",
        f"| New: Rust `tokio` Incremental (Warm ETag 304) | {f['new_warm_304_sec']} | - | {f['warm_bytes']:,} | {f['new_warm_cached_304']}/{f['endpoints']} | **{f['speedup_warm']}x** |",
        "",
    ]
    return "\n".join(lines)


def main():
    golden = load_golden_records()
    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "search": bench_search(golden),
        "classifier": bench_classifier(golden),
        "analytics": bench_analytics(golden),
        "fetcher": bench_fetcher(),
        "rss_mb": _rss_mb(),
    }
    out_dir = ROOT / "benchmarks"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(report, indent=2))
    md = render_markdown(report)
    (out_dir / "BENCHMARK_REPORT.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
