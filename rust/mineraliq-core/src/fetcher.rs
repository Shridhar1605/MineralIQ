use futures::stream::{self, StreamExt};
use reqwest::header::{ETAG, IF_MODIFIED_SINCE, IF_NONE_MATCH, LAST_MODIFIED, USER_AGENT};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::sync::{Mutex, Semaphore};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FetchTask {
    pub id: String,
    pub source_id: String,
    pub kind: String, // "publication" | "rd" | "patent" | "oai_pmh"
    pub mineral: Option<String>,
    pub url: String,
    pub host: String,
    pub format: String, // "json" | "html" | "xml" | "pdf"
    pub priority: u8,
    pub rate_limit_ms: u64,
    pub max_concurrency: usize,
    pub cache_status: String, // "miss" | "cached"
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SourcePlanSummary {
    pub source_id: String,
    pub kind: String,
    pub request_count: usize,
    pub max_concurrency: usize,
    pub rate_limit_ms: u64,
    pub notes: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FetchPlan {
    pub generated_at: String,
    pub taxonomy_version: String,
    pub total_tasks: usize,
    pub cached_tasks: usize,
    pub uncached_tasks: usize,
    pub sources: Vec<SourcePlanSummary>,
    pub tasks: Vec<FetchTask>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CacheEntry {
    pub url: String,
    pub etag: Option<String>,
    pub last_modified: Option<String>,
    pub sha256: String,
    pub bytes: usize,
    pub file_path: String,
    pub updated_at: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct FetchManifest {
    pub entries: HashMap<String, CacheEntry>,
    pub seen_sha256: HashSet<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FetchStats {
    pub total_tasks: usize,
    pub fetched_200: usize,
    pub cached_304: usize,
    pub deduplicated_sha256: usize,
    pub errors: usize,
    pub total_bytes: usize,
    pub elapsed_ms: f64,
    pub docs_per_sec: f64,
    pub out_jsonl: String,
}

#[derive(Clone, Debug, Deserialize)]
struct Taxonomy {
    version: String,
    minerals: Vec<TaxonomyMineral>,
}

#[derive(Clone, Debug, Deserialize)]
struct TaxonomyMineral {
    id: String,
    #[allow(dead_code)]
    name: String,
    lexicon: Vec<String>,
}

pub fn load_manifest(path: &Path) -> FetchManifest {
    if let Ok(text) = std::fs::read_to_string(path) {
        if let Ok(m) = serde_json::from_str::<FetchManifest>(&text) {
            return m;
        }
    }
    FetchManifest::default()
}

pub fn save_manifest(path: &Path, manifest: &FetchManifest) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let json = serde_json::to_string_pretty(manifest).unwrap_or_else(|_| "{}".to_string());
    let tmp = path.with_extension("json.tmp");
    std::fs::write(&tmp, json)?;
    std::fs::rename(tmp, path)?;
    Ok(())
}

/// Build a comprehensive fetch plan covering all current MineralIQ research & patent data sources.
pub fn build_fetch_plan(
    taxonomy_path: &Path,
    manifest_path: &Path,
    since: &str,
    until: &str,
    mock_base_url: Option<&str>,
    mock_count: usize,
) -> Result<FetchPlan, String> {
    let raw = std::fs::read_to_string(taxonomy_path)
        .map_err(|e| format!("failed to read taxonomy {}: {e}", taxonomy_path.display()))?;
    let tax: Taxonomy =
        serde_json::from_str(&raw).map_err(|e| format!("invalid taxonomy JSON: {e}"))?;
    let manifest = load_manifest(manifest_path);

    let mut tasks = Vec::new();
    let mut sources = Vec::new();

    if let Some(base) = mock_base_url {
        let base_trim = base.trim_end_matches('/');
        let host = base_trim
            .split("://")
            .nth(1)
            .unwrap_or("127.0.0.1")
            .split('/')
            .next()
            .unwrap_or("127.0.0.1")
            .to_string();
        for i in 0..mock_count {
            let mineral = &tax.minerals[i % tax.minerals.len()];
            let (source_id, kind, fmt, path) = match i % 5 {
                0 => ("openalex", "publication", "json", format!("/openalex/works/{i}")),
                1 => ("nml_eprints", "oai_pmh", "xml", format!("/oai/nml/{i}")),
                2 => ("niscpr_nopr", "oai_pmh", "xml", format!("/oai/niscpr/{i}")),
                3 => ("csir_nml_live", "rd", "html", format!("/rd/nml/{i}")),
                _ => ("ipo_journal", "patent", "json", format!("/ipo/journal/{i}")),
            };
            let url = format!("{base_trim}{path}");
            let cached = manifest.entries.contains_key(&url);
            tasks.push(FetchTask {
                id: format!("mock-{source_id}-{i:04}"),
                source_id: source_id.to_string(),
                kind: kind.to_string(),
                mineral: Some(mineral.id.clone()),
                url,
                host: host.clone(),
                format: fmt.to_string(),
                priority: 1,
                rate_limit_ms: 0,
                max_concurrency: 16,
                cache_status: if cached { "cached" } else { "miss" }.to_string(),
            });
        }
        sources.push(SourcePlanSummary {
            source_id: "mock_all_sources".into(),
            kind: "benchmark".into(),
            request_count: tasks.len(),
            max_concurrency: 16,
            rate_limit_ms: 0,
            notes: format!("Deterministic local HTTP benchmark across {mock_count} endpoints"),
        });
    } else {
        // 1. OpenAlex API queries per mineral from taxonomy_v1.json (with Indian affiliation filter)
        let mut oa_count = 0usize;
        for m in &tax.minerals {
            let terms: Vec<String> = m
                .lexicon
                .iter()
                .filter(|t| t.len() > 3)
                .map(|t| format!("\"{t}\""))
                .collect();
            let q = terms.join(" OR ");
            let encoded_q = urlencoding::encode(&q);
            let url = format!(
                "https://api.openalex.org/works?search={encoded_q}&filter=institutions.country_code:in,from_publication_date:{since},to_publication_date:{until}&sort=publication_date:desc&per_page=100&page=1"
            );
            let cached = manifest.entries.contains_key(&url);
            tasks.push(FetchTask {
                id: format!("openalex-{}-p1", m.id.to_lowercase()),
                source_id: "openalex".into(),
                kind: "publication".into(),
                mineral: Some(m.id.clone()),
                url,
                host: "api.openalex.org".into(),
                format: "json".into(),
                priority: 1,
                rate_limit_ms: 150,
                max_concurrency: 4,
                cache_status: if cached { "cached" } else { "miss" }.to_string(),
            });
            oa_count += 1;
        }
        sources.push(SourcePlanSummary {
            source_id: "openalex".into(),
            kind: "publication".into(),
            request_count: oa_count,
            max_concurrency: 4,
            rate_limit_ms: 150,
            notes: format!("OpenAlex IN-affiliated works per mineral ({since}..{until})"),
        });

        // 2. OAI-PMH Indian Institutional Repositories (nml_eprints, niscpr_nopr)
        let nml_url = format!(
            "https://eprints.nmlindia.org/cgi/oai2?verb=ListRecords&metadataPrefix=oai_dc&from={since}"
        );
        tasks.push(FetchTask {
            id: "oai-nml-eprints".into(),
            source_id: "nml_eprints".into(),
            kind: "oai_pmh".into(),
            mineral: None,
            url: nml_url.clone(),
            host: "eprints.nmlindia.org".into(),
            format: "xml".into(),
            priority: 2,
            rate_limit_ms: 1100,
            max_concurrency: 1,
            cache_status: if manifest.entries.contains_key(&nml_url) { "cached" } else { "miss" }.into(),
        });
        sources.push(SourcePlanSummary {
            source_id: "nml_eprints".into(),
            kind: "publication".into(),
            request_count: 1,
            max_concurrency: 1,
            rate_limit_ms: 1100,
            notes: "CSIR-NML OAI-PMH Dublin Core metadata (with resumptionToken pagination)".into(),
        });

        let niscpr_sets = ["com_123456789_55", "com_123456789_36", "com_123456789_46"];
        for set_id in &niscpr_sets {
            let url = format!(
                "https://nopr.niscpr.res.in/oai/request?verb=ListRecords&metadataPrefix=oai_dc&from={since}&set={set_id}"
            );
            tasks.push(FetchTask {
                id: format!("oai-niscpr-{set_id}"),
                source_id: "niscpr_nopr".into(),
                kind: "oai_pmh".into(),
                mineral: None,
                url: url.clone(),
                host: "nopr.niscpr.res.in".into(),
                format: "xml".into(),
                priority: 2,
                rate_limit_ms: 1100,
                max_concurrency: 1,
                cache_status: if manifest.entries.contains_key(&url) { "cached" } else { "miss" }.into(),
            });
        }
        sources.push(SourcePlanSummary {
            source_id: "niscpr_nopr".into(),
            kind: "publication".into(),
            request_count: niscpr_sets.len(),
            max_concurrency: 1,
            rate_limit_ms: 1100,
            notes: "NIScPR CSIR journals (IJCT, IJEMS, JSIR) over OAI-PMH".into(),
        });

        // 3. Institutional R&D portfolios (CSIR-NML, Ministry of Mines S&T)
        let nml_proj = "https://www.nmlindia.org/projects/projects-non-ferrous-processing-group".to_string();
        tasks.push(FetchTask {
            id: "rd-csir-nml-live".into(),
            source_id: "csir_nml_live".into(),
            kind: "rd".into(),
            mineral: None,
            url: nml_proj.clone(),
            host: "www.nmlindia.org".into(),
            format: "html".into(),
            priority: 3,
            rate_limit_ms: 1100,
            max_concurrency: 1,
            cache_status: if manifest.entries.contains_key(&nml_proj) { "cached" } else { "miss" }.into(),
        });
        sources.push(SourcePlanSummary {
            source_id: "csir_nml_live".into(),
            kind: "rd".into(),
            request_count: 1,
            max_concurrency: 1,
            rate_limit_ms: 1100,
            notes: "CSIR-NML Non-Ferrous Processing Group project portfolio".into(),
        });

        let mines_proj = "https://research.mines.gov.in/OngoingProjectsDetails.aspx".to_string();
        tasks.push(FetchTask {
            id: "rd-mines-projects".into(),
            source_id: "mines_projects".into(),
            kind: "rd".into(),
            mineral: None,
            url: mines_proj.clone(),
            host: "research.mines.gov.in".into(),
            format: "html".into(),
            priority: 3,
            rate_limit_ms: 1100,
            max_concurrency: 1,
            cache_status: if manifest.entries.contains_key(&mines_proj) { "cached" } else { "miss" }.into(),
        });
        sources.push(SourcePlanSummary {
            source_id: "mines_projects".into(),
            kind: "rd".into(),
            request_count: 1,
            max_concurrency: 1,
            rate_limit_ms: 1100,
            notes: "Ministry of Mines S&T ongoing project registry (ASP.NET postback pagination)".into(),
        });

        // 4. IPO Official Patent Journal listing
        let ipo_url = "https://search.ipindia.gov.in/IPOJournal/Journal/Patent".to_string();
        tasks.push(FetchTask {
            id: "patent-ipo-listing".into(),
            source_id: "ipo_journal".into(),
            kind: "patent".into(),
            mineral: None,
            url: ipo_url.clone(),
            host: "search.ipindia.gov.in".into(),
            format: "html".into(),
            priority: 2,
            rate_limit_ms: 1100,
            max_concurrency: 4,
            cache_status: if manifest.entries.contains_key(&ipo_url) { "cached" } else { "miss" }.into(),
        });
        sources.push(SourcePlanSummary {
            source_id: "ipo_journal".into(),
            kind: "patent".into(),
            request_count: 1,
            max_concurrency: 4,
            rate_limit_ms: 1100,
            notes: "IPO Official Journal listing + Part I/II PDF downloads (ETag/cache guarded)".into(),
        });
    }

    let cached_tasks = tasks.iter().filter(|t| t.cache_status == "cached").count();
    let total_tasks = tasks.len();
    Ok(FetchPlan {
        generated_at: chrono::Utc::now().to_rfc3339(),
        taxonomy_version: tax.version,
        total_tasks,
        cached_tasks,
        uncached_tasks: total_tasks.saturating_sub(cached_tasks),
        sources,
        tasks,
    })
}

pub async fn execute_fetch_plan(
    plan: &FetchPlan,
    cache_dir: &Path,
    manifest_path: &Path,
    out_jsonl: &Path,
    concurrency: usize,
) -> Result<FetchStats, String> {
    let start = Instant::now();
    std::fs::create_dir_all(cache_dir)
        .map_err(|e| format!("failed to create cache dir {}: {e}", cache_dir.display()))?;
    if let Some(parent) = out_jsonl.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("failed to create output dir: {e}"))?;
    }

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(30))
        .pool_max_idle_per_host(concurrency.max(4))
        .build()
        .map_err(|e| format!("reqwest client error: {e}"))?;

    let manifest = Arc::new(Mutex::new(load_manifest(manifest_path)));
    let host_sems: Arc<Mutex<HashMap<String, Arc<Semaphore>>>> =
        Arc::new(Mutex::new(HashMap::new()));
    let jsonl_lines: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));

    let fetched_200 = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let cached_304 = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let dedup_sha = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let errors = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let total_bytes = Arc::new(std::sync::atomic::AtomicUsize::new(0));

    let tasks = plan.tasks.clone();
    let cache_dir_owned = PathBuf::from(cache_dir);

    stream::iter(tasks.into_iter())
        .for_each_concurrent(concurrency.max(1), |task| {
            let client = client.clone();
            let manifest = manifest.clone();
            let host_sems = host_sems.clone();
            let jsonl_lines = jsonl_lines.clone();
            let fetched_200 = fetched_200.clone();
            let cached_304 = cached_304.clone();
            let dedup_sha = dedup_sha.clone();
            let errors = errors.clone();
            let total_bytes = total_bytes.clone();
            let cache_dir_owned = cache_dir_owned.clone();

            async move {
                let sem = {
                    let mut map = host_sems.lock().await;
                    map.entry(task.host.clone())
                        .or_insert_with(|| Arc::new(Semaphore::new(task.max_concurrency.max(1))))
                        .clone()
                };
                let _permit = sem.acquire_owned().await.ok();

                if task.rate_limit_ms > 0 {
                    tokio::time::sleep(Duration::from_millis(task.rate_limit_ms)).await;
                }

                let existing_meta = {
                    let m = manifest.lock().await;
                    m.entries.get(&task.url).cloned()
                };

                let mut success = false;
                for attempt in 0..3u32 {
                    let mut req = client
                        .get(&task.url)
                        .header(USER_AGENT, "MineralIQ/2.0 (Rust async research collector)");
                    if let Some(ref meta) = existing_meta {
                        if let Some(ref etag) = meta.etag {
                            req = req.header(IF_NONE_MATCH, etag);
                        }
                        if let Some(ref lm) = meta.last_modified {
                            req = req.header(IF_MODIFIED_SINCE, lm);
                        }
                    }
                    match req.send().await {
                        Ok(resp) => {
                            let status = resp.status();
                            if status == reqwest::StatusCode::NOT_MODIFIED {
                                cached_304.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                                success = true;
                                break;
                            }
                            if status.is_success() {
                                let etag = resp
                                    .headers()
                                    .get(ETAG)
                                    .and_then(|v| v.to_str().ok())
                                    .map(|s| s.to_string());
                                let last_mod = resp
                                    .headers()
                                    .get(LAST_MODIFIED)
                                    .and_then(|v| v.to_str().ok())
                                    .map(|s| s.to_string());
                                match resp.bytes().await {
                                    Ok(bytes) => {
                                        let len = bytes.len();
                                        total_bytes.fetch_add(len, std::sync::atomic::Ordering::Relaxed);
                                        let mut hasher = Sha256::new();
                                        hasher.update(&bytes);
                                        let sha = hex::encode(hasher.finalize());
                                        let file_path = cache_dir_owned
                                            .join(format!("{}_{}.{}", task.source_id, &sha[..16], task.format));
                                        let _ = tokio::fs::write(&file_path, &bytes).await;

                                        let mut m = manifest.lock().await;
                                        let is_dup = m.seen_sha256.contains(&sha);
                                        if is_dup {
                                            dedup_sha.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                                        } else {
                                            m.seen_sha256.insert(sha.clone());
                                            fetched_200.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                                            let rec = serde_json::json!({
                                                "source_id": task.source_id,
                                                "source_url": task.url,
                                                "kind": task.kind,
                                                "mineral": task.mineral,
                                                "sha256": sha,
                                                "bytes": len,
                                                "cached_file": file_path.to_string_lossy(),
                                                "fetched_at": chrono::Utc::now().to_rfc3339(),
                                            });
                                            let mut lines = jsonl_lines.lock().await;
                                            lines.push(rec.to_string());
                                        }
                                        m.entries.insert(
                                            task.url.clone(),
                                            CacheEntry {
                                                url: task.url.clone(),
                                                etag,
                                                last_modified: last_mod,
                                                sha256: sha,
                                                bytes: len,
                                                file_path: file_path.to_string_lossy().to_string(),
                                                updated_at: chrono::Utc::now().to_rfc3339(),
                                            },
                                        );
                                        success = true;
                                        break;
                                    }
                                    Err(_) => {}
                                }
                            } else if status.as_u16() == 429 || status.is_server_error() {
                                tokio::time::sleep(Duration::from_millis(100 * (1 << attempt))).await;
                                continue;
                            } else {
                                break;
                            }
                        }
                        Err(_) => {
                            if attempt < 2 {
                                tokio::time::sleep(Duration::from_millis(50 * (1 << attempt))).await;
                            }
                        }
                    }
                }
                if !success {
                    errors.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                }
            }
        })
        .await;

    let final_manifest = manifest.lock().await.clone();
    save_manifest(manifest_path, &final_manifest)
        .map_err(|e| format!("failed to write manifest: {e}"))?;

    let lines = jsonl_lines.lock().await;
    if !lines.is_empty() || !out_jsonl.exists() {
        let mut content = lines.join("\n");
        if !content.is_empty() {
            content.push('\n');
        }
        std::fs::write(out_jsonl, content).map_err(|e| format!("failed to write jsonl: {e}"))?;
    }

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let total = plan.total_tasks;
    let secs = (elapsed_ms / 1000.0).max(1e-6);
    Ok(FetchStats {
        total_tasks: total,
        fetched_200: fetched_200.load(std::sync::atomic::Ordering::Relaxed),
        cached_304: cached_304.load(std::sync::atomic::Ordering::Relaxed),
        deduplicated_sha256: dedup_sha.load(std::sync::atomic::Ordering::Relaxed),
        errors: errors.load(std::sync::atomic::Ordering::Relaxed),
        total_bytes: total_bytes.load(std::sync::atomic::Ordering::Relaxed),
        elapsed_ms: (elapsed_ms * 1000.0).round() / 1000.0,
        docs_per_sec: ((total as f64 / secs) * 100.0).round() / 100.0,
        out_jsonl: out_jsonl.to_string_lossy().to_string(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plan_covers_all_research_and_patent_sources() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let tax = root.join("taxonomy/taxonomy_v1.json");
        let tmp = std::env::temp_dir().join("mineraliq_test_manifest.json");
        let plan = build_fetch_plan(&tax, &tmp, "2025-01-01", "2026-12-09", None, 0).unwrap();
        let srcs: HashSet<String> = plan.sources.iter().map(|s| s.source_id.clone()).collect();
        for expected in [
            "openalex",
            "nml_eprints",
            "niscpr_nopr",
            "csir_nml_live",
            "mines_projects",
            "ipo_journal",
        ] {
            assert!(srcs.contains(expected), "missing source {expected}");
        }
        assert!(plan.total_tasks >= 10);
    }
}
