"""Research & patent file fetch planner and concurrent Rust runner.

Wraps the compiled ``mineraliq-fetch`` Rust binary to:
  1. Generate a structured JSON fetch plan covering all current MineralIQ
     research & patent sources (OpenAlex, CSIR-NML, Ministry of Mines,
     OAI-PMH nml_eprints & niscpr_nopr, and IPO Patent Journal).
  2. Execute high-concurrency async HTTP fetching with per-host rate-limit
     semaphores, ETag/If-Modified-Since conditional caching, and SHA-256
     content deduplication.

Usage:
  python3 scripts/fetch_research.py --plan
  python3 scripts/fetch_research.py --mock-base-url http://127.0.0.1:8765 --mock-count 60
"""
import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN_PATHS = [
    ROOT / "rust" / "mineraliq-core" / "target" / "release" / "mineraliq-fetch.exe",
    ROOT / "rust" / "mineraliq-core" / "target" / "release" / "mineraliq-fetch",
    ROOT / "rust" / "mineraliq-core" / "target" / "debug" / "mineraliq-fetch.exe",
    ROOT / "rust" / "mineraliq-core" / "target" / "debug" / "mineraliq-fetch",
]


def find_binary():
    for p in BIN_PATHS:
        if p.exists():
            return p
    return None


def run_fetch(
    *,
    plan=False,
    taxonomy=None,
    cache_dir=None,
    manifest=None,
    out=None,
    since="2025-01-01",
    until="2026-12-09",
    concurrency=12,
    mock_base_url=None,
    mock_count=60,
):
    binary = find_binary()
    if binary is None:
        raise FileNotFoundError(
            "mineraliq-fetch binary not found. Build it with: "
            "cargo build --release --manifest-path rust/mineraliq-core/Cargo.toml --bin mineraliq-fetch"
        )
    cmd = [
        str(binary),
        "--taxonomy",
        str(taxonomy or (ROOT / "taxonomy" / "taxonomy_v1.json")),
        "--cache-dir",
        str(cache_dir or (ROOT / "data" / "fetch_cache")),
        "--manifest",
        str(manifest or (ROOT / "data" / "fetch_cache" / "manifest.json")),
        "--out",
        str(out or (ROOT / "data" / "raw_fetched.jsonl")),
        "--since",
        since,
        "--until",
        until,
        "--concurrency",
        str(concurrency),
    ]
    if plan:
        cmd.append("--plan")
    if mock_base_url:
        cmd.extend(["--mock-base-url", mock_base_url, "--mock-count", str(mock_count)])

    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"mineraliq-fetch failed ({proc.returncode}): {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def main():
    ap = argparse.ArgumentParser(description="Plan and run Rust concurrent research & file fetching")
    ap.add_argument("--plan", action="store_true", help="Print structured fetch plan JSON and exit")
    ap.add_argument("--since", default="2025-01-01")
    ap.add_argument("--until", default="2026-12-09")
    ap.add_argument("--concurrency", type=int, default=12)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--mock-base-url", default=None)
    ap.add_argument("--mock-count", type=int, default=60)
    args = ap.parse_args()

    result = run_fetch(
        plan=args.plan,
        cache_dir=args.cache_dir,
        manifest=args.manifest,
        out=args.out,
        since=args.since,
        until=args.until,
        concurrency=args.concurrency,
        mock_base_url=args.mock_base_url,
        mock_count=args.mock_count,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
