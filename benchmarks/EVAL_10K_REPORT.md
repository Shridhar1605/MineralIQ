# MineralIQ 10,000-Question Realistic Human-Speech Evaluation Report

- **Questions Evaluated:** `10,000` across 14 human-speech categories
- **Answered Cleanly:** `10,000 / 10,000` (`100.00%`)
- **Crashes / Unhandled Errors:** `0`
- **Grounded Citation & Number Checks Passed:** `10,000 / 10,000` (`100.00%`)
- **Throughput & Latency:** `12.5 queries/sec` · p50 `3.762 ms` · p95 `815.694 ms` · p99 `1785.773 ms` (total `797.652 s`)

## Tool & Accuracy Summary

- **Mineral Extraction (including typos, formulas, Hinglish & Hindi):** `91.35%`
- **Intent / Operation Routing Accuracy:** `98.00%`
- **Inline Chart Generation Accuracy:** `94.11%`
- **YouTube Learning Tool Trigger Accuracy:** `100.00%`
- **Live OpenAlex Fetch Trigger Accuracy:** `100.00%`
- **Public Web Discovery Trigger Accuracy:** `100.00%`

## Per-Category Breakdown (10,000 Questions)

| Category | Total | Answered | Crashes | Grounded | Mineral Acc |
|---|---:|---:|---:|---:|---:|
| `formal_policy` | 900 | 900 | 0 | 900 | 87.4% |
| `casual_conversational` | 900 | 900 | 0 | 900 | 88.4% |
| `voice_typos` | 900 | 900 | 0 | 900 | 100.0% |
| `chemical_formulas` | 900 | 900 | 0 | 900 | 100.0% |
| `hindi_hinglish` | 900 | 900 | 0 | 900 | 89.0% |
| `chart_graph_requests` | 800 | 800 | 0 | 800 | 90.2% |
| `youtube_learning` | 700 | 700 | 0 | 700 | 88.6% |
| `web_policy_lookup` | 600 | 600 | 0 | 600 | 87.0% |
| `live_fetch_requests` | 600 | 600 | 0 | 600 | 88.7% |
| `multi_turn_followups` | 600 | 600 | 0 | 600 | 100.0% |
| `org_collaboration` | 600 | 600 | 0 | 600 | 88.0% |
| `trl_readiness` | 600 | 600 | 0 | 600 | 87.8% |
| `emerging_trends` | 500 | 500 | 0 | 500 | 88.6% |
| `safety_and_out_of_scope` | 500 | 500 | 0 | 500 | n/a |
