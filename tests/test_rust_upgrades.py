"""Regression, parity, and upgrade tests for MineralIQ Rust + AI upgrades."""
import http.server
import json
import pathlib
import socketserver
import threading
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_rust_extension_importable():
    import mineraliq_core

    assert hasattr(mineraliq_core, "RustSearchIndex")
    assert hasattr(mineraliq_core, "RustLinearClassifier")
    assert hasattr(mineraliq_core, "build_gap_matrix_and_graph")
    assert hasattr(mineraliq_core, "detect_term_bursts_json")


def test_search_legacy_parity_and_hybrid_chemical_formula_recall():
    from search.index import SearchIndex
    from search.store import load_golden_records

    records = load_golden_records()
    # Check legacy mode returns identical golden query top-1 hits
    gq = json.loads((ROOT / "fixtures" / "golden_queries.json").read_text())
    legacy_idx = SearchIndex(records)
    rust_legacy_idx = SearchIndex(records, use_rust=True)
    for q in gq["queries"]:
        py_res = legacy_idx.search(
            q["q"], mineral=q.get("mineral"), stage=q.get("stage"), kind=q.get("kind"), mode="legacy"
        )
        rs_res = rust_legacy_idx.search(
            q["q"], mineral=q.get("mineral"), stage=q.get("stage"), kind=q.get("kind"), mode="legacy"
        )
        assert [r["id"] for r in rs_res["results"]] == [r["id"] for r in py_res["results"]], q
        assert rs_res["results"][0]["id"] == q["expected_top"], q

    # Check hybrid mode improves recall on chemical formulas & typos
    augmented = records + [
        {
            "doc_id": "SYN-CHEM-LI",
            "title": "Continuous precipitation of battery-grade Li2CO3 from geothermal brine",
            "abstract": "Direct lithium extraction sorbent with low sodium co-precipitation.",
            "applicants": ["CSIR-NML"],
            "orgs": ["CSIR-National Metallurgical Laboratory"],
            "kind": "patent",
            "mineral_ids": ["LI"],
            "stage_ids": ["extraction_refining"],
            "tax_text": "Lithium Extraction / Refining",
        },
        {
            "doc_id": "SYN-CHEM-REE",
            "title": "Hydrometallurgical NdFeB magnet scrap leaching using organic acids",
            "abstract": "Selective recovery of neodymium and dysprosium from end-of-life rotors.",
            "applicants": ["CSIR-IMMT"],
            "orgs": ["CSIR-Institute of Minerals and Materials Technology"],
            "kind": "patent",
            "mineral_ids": ["REE"],
            "stage_ids": ["recycling"],
            "tax_text": "Rare Earth Elements Recycling",
        },
    ]
    hyb_idx = SearchIndex(augmented, use_rust=True)
    # Formula query that fails exact token match on 'lithium'
    chem_res = hyb_idx.search("Li2CO3 lithium", mode="hybrid")
    assert chem_res["results"] and chem_res["results"][0]["id"] == "SYN-CHEM-LI"

    # Typo/fuzzy char-ngram query
    typo_res = hyb_idx.search("neodymum magnet recyling", mode="hybrid")
    assert typo_res["results"] and typo_res["results"][0]["id"] == "SYN-CHEM-REE"


def test_fast_linear_classifier_matches_python_and_batch():
    from classify.fast import FastLinearClassifier, HybridMineralClassifier
    from classify.learned import LinearClassifier

    artifact = {
        "vocabulary": {
            "w:lithium": 0,
            "w:carbonate": 1,
            "w:spodumene": 2,
            "w:leaching": 3,
            "w:magnet": 4,
            "w:recycling": 5,
            "c:li2": 6,
        },
        "idf": [1.8, 1.5, 2.0, 1.6, 1.9, 1.7, 2.1],
        "weights": [
            [3.0, 2.0, 2.5, 1.5, 2.5, 2.0, 2.5],  # relevant
            [4.5, 2.0, 4.0, 0.2, -1.0, 0.0, 3.0],  # m:LI
            [-1.0, -0.5, -1.0, 0.2, 4.5, 0.5, -1.0],  # m:REE
            [0.2, 0.5, 0.2, 4.0, -0.5, 0.2, 0.2],  # s:extraction_refining
            [-0.5, -0.2, -0.5, 0.2, 1.5, 4.5, -0.5],  # s:recycling
        ],
        "bias": [-0.5, -1.0, -1.0, -1.0, -1.0],
        "labels": ["relevant", "m:LI", "m:REE", "s:extraction_refining", "s:recycling"],
        "thresholds": {
            "relevant": 0.65,
            "m:LI": 0.5,
            "m:REE": 0.5,
            "s:extraction_refining": 0.5,
            "s:recycling": 0.5,
        },
    }

    py_clf = LinearClassifier(artifact)
    fast_clf = FastLinearClassifier(artifact)
    assert fast_clf.backend == "rust"

    samples = [
        ("Spodumene leaching for lithium carbonate", "Acid roasting and water leach"),
        ("NdFeB magnet recycling", "Hydrometallurgical recovery of rare earth oxides"),
    ]
    for title, abs_txt in samples:
        py_p = py_clf.probabilities(f"{title}\n{abs_txt}")
        rs_p = fast_clf.probabilities(f"{title}\n{abs_txt}")
        for k in py_p:
            assert abs(py_p[k] - rs_p[k]) < 1e-9, (k, py_p[k], rs_p[k])
        py_pred = py_clf.predict(title, abs_txt)
        rs_pred = fast_clf.predict(title, abs_txt)
        assert rs_pred["mineral_ids"] == py_pred["mineral_ids"]
        assert rs_pred["stage_ids"] == py_pred["stage_ids"]
        assert rs_pred["relevance"] == py_pred["relevance"]

    batch = fast_clf.predict_batch(samples)
    assert len(batch) == 2
    assert batch[0]["mineral_ids"] == ["LI"]
    assert batch[1]["mineral_ids"] == ["REE"]

    hyb = HybridMineralClassifier(artifact, ROOT / "taxonomy" / "taxonomy_v1.json")
    h_out = hyb.predict("Spodumene leaching for Li2CO3", "solvent extraction")
    assert "LI" in h_out["mineral_ids"]
    assert "solvent_extraction" in h_out["process_family_ids"]


def test_strategic_whitespace_graph_and_bursts():
    from analytics.gaps import collaboration_graph, emerging_topics

    records = [
        {
            "doc_id": "R1",
            "kind": "patent",
            "title": "Direct lithium extraction resin",
            "abstract": "Brine ion exchange",
            "mineral_ids": ["LI"],
            "stage_ids": ["extraction_refining"],
            "orgs": ["CSIR-NML"],
            "publication_date": "2025-01-10",
        },
        {
            "doc_id": "R2",
            "kind": "publication",
            "title": "Black mass bioleaching for cobalt",
            "abstract": "Black mass hydrometallurgical recovery",
            "mineral_ids": ["LI", "CO"],
            "stage_ids": ["extraction_refining", "recycling"],
            "orgs": ["IIT Bombay"],
            "publication_date": "2025-07-10",
        },
        {
            "doc_id": "R3",
            "kind": "publication",
            "title": "Black mass organic acid leaching",
            "abstract": "Black mass cathode recycling",
            "mineral_ids": ["LI", "CO"],
            "stage_ids": ["recycling"],
            "orgs": ["IIT Bombay"],
            "publication_date": "2025-08-12",
        },
    ]
    g = collaboration_graph(records, limit=10)
    assert g["strategic_whitespace"][0]["policy_weight"] >= 1.7
    assert any(o["org"] == "IIT Bombay" for o in g["org_metrics"])
    assert len(g["collaborations"]) == 1
    assert g["collaborations"][0]["priority_score"] > 0

    bursts = emerging_topics(records, top_k=10, min_total=2)
    assert any("black mass" in b["term"] for b in bursts)


def test_assistant_dynamic_taxonomy_planner():
    from inference.assistant import plan

    p = plan("Show rare earth and cobalt recycling gaps from 2025 to 2026", {})
    assert p["operation"] == "gaps"
    assert p["mineral"] in ("REE", "CO")
    assert set(p["minerals"]) >= {"REE", "CO"}
    assert p["stage"] == "recycling"
    assert p["start"] == "2025-01-01"


def test_rust_fetch_plan_and_etag_cached_execution(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("fetch_research", ROOT / "scripts" / "fetch_research.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 1. Verify full live plan
    live_plan = mod.run_fetch(plan=True, manifest=tmp_path / "m_live.json")
    source_ids = {s["source_id"] for s in live_plan["sources"]}
    assert {"openalex", "nml_eprints", "niscpr_nopr", "csir_nml_live", "mines_projects", "ipo_journal"} <= source_ids

    # 2. Spin up deterministic local HTTP server with ETag support
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            etag = f'"etag-{self.path}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.end_headers()
                return
            payload = json.dumps({"path": self.path, "mineral": "lithium carbonate"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True

    with ReusableTCPServer(("127.0.0.1", 0), Handler) as srv:
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            cache_dir = tmp_path / "cache"
            manifest = tmp_path / "manifest.json"
            out_jsonl = tmp_path / "out.jsonl"
            base_url = f"http://127.0.0.1:{port}"

            cold = mod.run_fetch(
                cache_dir=cache_dir,
                manifest=manifest,
                out=out_jsonl,
                concurrency=8,
                mock_base_url=base_url,
                mock_count=10,
            )
            assert cold["total_tasks"] == 10
            assert cold["fetched_200"] == 10
            assert cold["cached_304"] == 0
            assert cold["errors"] == 0
            assert out_jsonl.exists()

            warm = mod.run_fetch(
                cache_dir=cache_dir,
                manifest=manifest,
                out=out_jsonl,
                concurrency=8,
                mock_base_url=base_url,
                mock_count=10,
            )
            assert warm["cached_304"] == 10
            assert warm["fetched_200"] == 0
            assert warm["errors"] == 0
        finally:
            srv.shutdown()
