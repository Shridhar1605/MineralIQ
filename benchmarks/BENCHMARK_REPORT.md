# MineralIQ Benchmark Report: Old (Python Baseline) vs. New (Rust + AI Upgrades)

- **Generated at:** `2026-12-09T16:21:59.499848+00:00`
- **Peak RSS (MB):** `586.76`

## 1. Search Engine (Old Weighted Token Scan vs. New Rust BM25F + Char-Ngram RRF)

| Corpus Size | Old Build (ms) | New Build (ms) | Old p50 (ms) | New p50 (ms) | Old p95 (ms) | New p95 (ms) | Old QPS | New QPS | Speedup (p50) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 9.98 | 34.03 | 0.804 | 0.2 | 1.297 | 0.697 | 1207.0 | 4170.8 | **4.01x** |
| 10,000 | 104.05 | 271.44 | 9.123 | 2.388 | 13.472 | 7.128 | 105.0 | 379.6 | **3.82x** |
| 25,000 | 334.29 | 737.74 | 22.87 | 6.324 | 33.593 | 20.721 | 43.4 | 144.2 | **3.62x** |

### Retrieval Quality (1,000-Record Corpus)

| Query Suite | Old Recall@10 | New Recall@10 | Old MRR@10 | New MRR@10 |
|---|---:|---:|---:|---:|
| Frozen Golden Queries (`n=20`) | 1.0 | 0.9 | 1.0 | 0.8417 |
| Chemical Formula & Typo Queries (`Li2CO3`, `NdFeB`, typos) | 0.75 | **1.0** | 0.5 | **0.75** |

## 2. ML Classifier Inference (Old Python Loop vs. New Rust Rayon Batch)

- **Exact Prediction Parity on Golden Set:** `100.0%`

| Batch Size | Old Time (ms) | New Time (ms) | Old Throughput (rec/s) | New Throughput (rec/s) | Speedup |
|---:|---:|---:|---:|---:|---:|
| 1,000 | 132.08 | 11.27 | 7570.9 | 88762.6 | **11.72x** |
| 10,000 | 1353.0 | 94.38 | 7391.0 | 105954.8 | **14.34x** |

## 3. Gap Matrix, Collaboration Graph & Burst Detection (Old Python vs. New Rust)

| Corpus Size | Old Matrix+Collab (ms) | New Rust Matrix+PageRank+Collab (ms) | New Rust Emerging-Burst Detection (ms) |
|---:|---:|---:|---:|
| 1,000 | 1.57 | 3.06 | 8.07 |
| 10,000 | 10.88 | 19.32 | 71.15 |

## 4. Research & File Fetcher (Old Sequential `urllib` vs. New Rust `mineraliq-fetch`)

Simulated **60 endpoints** across OpenAlex/OAI-PMH/CSIR/IPO with **30 ms RTT**:

| Mode | Wall Time (sec) | Throughput (docs/sec) | Bytes Transferred | Cache 304 Hits | Speedup vs Old |
|---|---:|---:|---:|---:|---:|
| Old: Sequential Python `urllib` | 2.255 | 26.61 | - | 0 | 1.0x |
| New: Rust `tokio` Concurrent (Cold, c=12) | 0.199 | 302.22 | 9,746 | 0 | **11.36x** |
| New: Rust `tokio` Incremental (Warm ETag 304) | 0.17 | - | 0 | 60/60 | **13.27x** |
