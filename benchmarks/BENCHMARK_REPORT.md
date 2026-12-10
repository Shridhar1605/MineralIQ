# MineralIQ Benchmark Report: Old (Python Baseline) vs. New (Rust + AI Upgrades)

- **Generated at:** `2026-12-09T21:54:24.539110+00:00`
- **Peak RSS (MB):** `0.0`

## 1. Search Engine (Old Weighted Token Scan vs. New Rust BM25F + Char-Ngram RRF)

| Corpus Size | Old Build (ms) | New Build (ms) | Old p50 (ms) | New p50 (ms) | Old p95 (ms) | New p95 (ms) | Old QPS | New QPS | Speedup (p50) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 6.27 | 41.76 | 0.859 | 0.131 | 2.983 | 0.367 | 812.0 | 6519.8 | **6.53x** |
| 10,000 | 81.63 | 413.18 | 9.778 | 1.875 | 36.99 | 6.198 | 69.6 | 451.0 | **5.21x** |
| 25,000 | 329.08 | 1220.18 | 25.614 | 5.467 | 107.503 | 16.859 | 25.7 | 161.7 | **4.69x** |

### Retrieval Quality (1,000-Record Corpus)

| Query Suite | Old Recall@10 | New Recall@10 | Old MRR@10 | New MRR@10 |
|---|---:|---:|---:|---:|
| Frozen Golden Queries (`n=20`) | 1.0 | 0.9 | 1.0 | 0.8417 |
| Chemical Formula & Typo Queries (`Li2CO3`, `NdFeB`, typos) | 0.75 | **1.0** | 0.5 | **0.75** |

## 2. ML Classifier Inference (Old Python Loop vs. New Rust Rayon Batch)

- **Exact Prediction Parity on Golden Set:** `100.0%`

| Batch Size | Old Time (ms) | New Time (ms) | Old Throughput (rec/s) | New Throughput (rec/s) | Speedup |
|---:|---:|---:|---:|---:|---:|
| 1,000 | 116.54 | 11.28 | 8580.8 | 88626.3 | **10.33x** |
| 10,000 | 1162.04 | 109.25 | 8605.5 | 91530.5 | **10.64x** |

## 3. Gap Matrix, Collaboration Graph & Burst Detection (Old Python vs. New Rust)

| Corpus Size | Old Matrix+Collab (ms) | New Rust Matrix+PageRank+Collab (ms) | New Rust Emerging-Burst Detection (ms) |
|---:|---:|---:|---:|
| 1,000 | 1.28 | 2.18 | 6.63 |
| 10,000 | 11.59 | 16.92 | 62.93 |

## 4. Research & File Fetcher (Old Sequential `urllib` vs. New Rust `mineraliq-fetch`)

Simulated **60 endpoints** across OpenAlex/OAI-PMH/CSIR/IPO with **30 ms RTT**:

| Mode | Wall Time (sec) | Throughput (docs/sec) | Bytes Transferred | Cache 304 Hits | Speedup vs Old |
|---|---:|---:|---:|---:|---:|
| Old: Sequential Python `urllib` | 2.368 | 25.34 | - | 0 | 1.0x |
| New: Rust `tokio` Concurrent (Cold, c=12) | 0.254 | 236.3 | 9,746 | 0 | **9.33x** |
| New: Rust `tokio` Incremental (Warm ETag 304) | 0.24 | - | 0 | 60/60 | **9.85x** |
