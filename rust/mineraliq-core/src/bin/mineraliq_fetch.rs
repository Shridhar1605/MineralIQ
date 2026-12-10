use clap::Parser;
use mineraliq_core::fetcher::{build_fetch_plan, execute_fetch_plan};
use std::path::PathBuf;

#[derive(Parser, Debug)]
#[command(
    name = "mineraliq-fetch",
    about = "High-speed Rust research & patent file fetch planner and concurrent downloader for MineralIQ"
)]
struct Args {
    /// Print the JSON fetch plan without downloading files
    #[arg(long)]
    plan: bool,

    /// Path to taxonomy_v1.json
    #[arg(long, default_value = "taxonomy/taxonomy_v1.json")]
    taxonomy: PathBuf,

    /// Cache directory for fetched raw files
    #[arg(long, default_value = "data/fetch_cache")]
    cache_dir: PathBuf,

    /// Path to ETag/SHA-256 cache manifest
    #[arg(long, default_value = "data/fetch_cache/manifest.json")]
    manifest: PathBuf,

    /// Output JSONL metadata file
    #[arg(long, default_value = "data/raw_fetched.jsonl")]
    out: PathBuf,

    /// Start date (YYYY-MM-DD)
    #[arg(long, default_value = "2025-01-01")]
    since: String,

    /// End date (YYYY-MM-DD)
    #[arg(long, default_value = "2026-12-09")]
    until: String,

    /// Max global concurrent HTTP requests
    #[arg(long, default_value_t = 12)]
    concurrency: usize,

    /// Optional local mock HTTP base URL for deterministic benchmarking
    #[arg(long)]
    mock_base_url: Option<String>,

    /// Number of mock endpoints when --mock-base-url is set
    #[arg(long, default_value_t = 60)]
    mock_count: usize,
}

#[tokio::main]
async fn main() {
    let args = Args::parse();
    let plan = match build_fetch_plan(
        &args.taxonomy,
        &args.manifest,
        &args.since,
        &args.until,
        args.mock_base_url.as_deref(),
        args.mock_count,
    ) {
        Ok(p) => p,
        Err(e) => {
            eprintln!("error building fetch plan: {e}");
            std::process::exit(1);
        }
    };

    if args.plan {
        println!("{}", serde_json::to_string_pretty(&plan).unwrap());
        return;
    }

    match execute_fetch_plan(&plan, &args.cache_dir, &args.manifest, &args.out, args.concurrency).await {
        Ok(stats) => {
            println!("{}", serde_json::to_string_pretty(&stats).unwrap());
        }
        Err(e) => {
            eprintln!("error executing fetch plan: {e}");
            std::process::exit(1);
        }
    }
}
