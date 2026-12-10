# MineralIQ — Rust + AI Upgrades Summary

This repository is an upgraded fork of [`Shridhar1605/MineralIQ`](https://github.com/Shridhar1605/MineralIQ) that adds a compiled **Rust core (`mineraliq_core` + `mineraliq-fetch`)** and **AI/search/analytics upgrades** while keeping 100% compatibility with the existing Python backend, frozen `db/schema_v1.sql`, and `learned.py` integrity checks.

---

## What Improved (Measured Old Python vs. New Rust + AI)

| Area | Old (Python Baseline) | New (Rust + AI) | Gain |
|---|---|---|---|
| **Search Speed (25k records)** | `22.87 ms` p50 (`43.4 QPS`) | `6.32 ms` p50 (`144.2 QPS`) | **3.62x faster** |
| **Search Speed (1k records)** | `0.80 ms` p50 (`1,207 QPS`) | `0.20 ms` p50 (`4,171 QPS`) | **4.01x faster** |
| **Chemical Formula & Typo Recall@10** | `0.75` (MRR `0.50`) | **`1.00`** (MRR `0.75`) | **+25 pp Recall** |
| **ML Classifier Batch (10k records)** | `1,353.0 ms` (`7,391 rec/s`) | `94.4 ms` (`105,955 rec/s`) | **14.34x faster** (100% parity) |
| **Research/File Fetch (60 endpoints, cold)** | `2.255 s` (`26.6 docs/s`) | `0.199 s` (`302.2 docs/s`) | **11.36x faster** |
| **Research/File Fetch (warm ETag 304)** | `2.255 s` | `0.170 s` (`60/60` cache hits, `0 B` payload) | **13.27x faster** |

Full benchmark methodology and tables: [`benchmarks/BENCHMARK_REPORT.md`](benchmarks/BENCHMARK_REPORT.md).

---

## What Was Added

1. **Rust Hybrid Search (`rust/mineraliq-core/src/search.rs`, `backend/app/search/index.py`)**
   - Combines **BM25F** field weighting (`title^3`, `applicants^2`, `tax^2`, `abstract^1`), **chemical-formula expansion** (`Li2CO3`, `NdFeB`, `DLE`, `MHP`, `LFP`), and **pruned char 3/4-gram cosine similarity** fused via **Reciprocal Rank Fusion (RRF)** (`mode="hybrid"`).
   - Preserves `mode="legacy"` and pure-Python fallback if the Rust extension is not built.

2. **Parallel Rust ML Inference (`rust/mineraliq-core/src/classify.rs`, `backend/app/classify/fast.py`)**
   - Leaves `backend/app/classify/learned.py` untouched (preserving `training.py`'s `feature_code_hash`), while accelerating inference via `rayon` (`FastLinearClassifier.predict_batch`) and adding `HybridMineralClassifier` (linear model + stage-gated taxonomy lexicon).

3. **Policy-Weighted Gaps, PageRank Collaboration Graph & Emerging Tech Bursts (`rust/mineraliq-core/src/analytics.rs`, `backend/app/analytics/gaps.py`)**
   - `GET /gaps/strategic`: Ranks mineral/stage gaps weighted by critical-mineral import reliance & strategic priority.
   - `GET /analytics/graph`: Computes **Weighted PageRank**, **bridge scores**, and ranked non-cofiled collaboration partners (Jaccard + Cosine similarity).
   - `GET /analytics/emerging`: Parallel monthly z-score burst detection to flag surging sub-technologies (e.g., *black mass bioleaching*).

4. **Concurrent Research & File Fetch Planner (`rust/mineraliq-core/src/fetcher.rs`, `scripts/fetch_research.py`)**
   - Plans and concurrently fetches across **OpenAlex**, **CSIR-NML OAI-PMH**, **NIScPR CSIR OAI-PMH**, **CSIR-NML projects**, **Ministry of Mines S&T projects**, and **IPO Patent Journal** with per-host rate limits, `ETag`/`If-Modified-Since` caching, and SHA-256 deduplication.

5. **Taxonomy-Driven Assistant Planner (`backend/app/inference/assistant.py`)**
   - Loads mineral terms, symbols, and members dynamically from `taxonomy/taxonomy_v1.json` and extracts multiple minerals per query while keeping strict citation/numeric grounding in `validate_answer()`.

6. **Additive Database Migration (`db/006_hybrid_ai_upgrades.sql`)**
   - Adds `record_embeddings`, `mineral_policy_weights`, `org_alias_candidates`, `fetch_runs`, and `fetch_artifacts`.

---

## Quick Start (Build Rust + Run Tests & Benchmark)

```powershell
# 1. Build mineraliq-fetch CLI
cargo build --release --manifest-path rust/mineraliq-core/Cargo.toml --bin mineraliq-fetch

# 2. Build mineraliq_core Python extension (Windows example with .venv)
$env:PYO3_PYTHON = (Resolve-Path ".venv\Scripts\python.exe").Path
cargo build --release --manifest-path rust/mineraliq-core/Cargo.toml --features "python,extension-module" --lib
Copy-Item "rust\mineraliq-core\target\release\mineraliq_core.dll" ".venv\Lib\site-packages\mineraliq_core.pyd" -Force

# 3. Generate the full research & patent fetch plan
.venv\Scripts\python.exe scripts\fetch_research.py --plan

# 4. Run Rust + Python upgrade tests and Old vs New benchmark
cargo test --manifest-path rust/mineraliq-core/Cargo.toml
.venv\Scripts\python.exe -m pytest tests/test_rust_upgrades.py -v
.venv\Scripts\python.exe benchmarks\run_benchmark.py
```
