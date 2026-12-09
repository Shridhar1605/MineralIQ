use rayon::prelude::*;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

#[derive(Clone, Debug)]
pub struct AnalyticsDoc {
    pub doc_id: String,
    pub kind: String,
    pub title: String,
    pub abstract_text: String,
    pub mineral_ids: Vec<String>,
    pub stage_ids: Vec<String>,
    pub orgs: Vec<String>,
    pub publication_date: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct MatrixCell {
    pub patents: usize,
    pub research: usize,
}

#[derive(Clone, Debug, Serialize)]
pub struct StrategicWhitespaceEntry {
    pub mineral: String,
    pub stage: String,
    pub patents: usize,
    pub research: usize,
    pub gap: isize,
    pub neglected: bool,
    pub policy_weight: f64,
    pub strategic_score: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct OrgNodeMetrics {
    pub org: String,
    pub degree: usize,
    pub record_count: usize,
    pub pagerank: f64,
    pub bridge_score: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct CollabSuggestion {
    pub org_a: String,
    pub org_b: String,
    pub shared_cells: Vec<(String, String)>,
    pub jaccard: f64,
    pub cosine_sim: f64,
    pub priority_score: f64,
}

#[derive(Clone, Debug, Serialize)]
pub struct GraphAnalyticsResult {
    pub matrix: BTreeMap<String, BTreeMap<String, MatrixCell>>,
    pub strategic_whitespace: Vec<StrategicWhitespaceEntry>,
    pub org_metrics: Vec<OrgNodeMetrics>,
    pub collaborations: Vec<CollabSuggestion>,
}

#[derive(Clone, Debug, Serialize)]
pub struct TopicBurst {
    pub term: String,
    pub total_count: usize,
    pub recent_count: usize,
    pub prior_avg: f64,
    pub z_score: f64,
    pub growth_ratio: f64,
}

pub fn build_matrix_and_graph(
    docs: &[AnalyticsDoc],
    minerals: &[String],
    stages: &[String],
    policy_weights: &HashMap<String, f64>,
    focus_org: Option<&str>,
    collab_limit: usize,
) -> GraphAnalyticsResult {
    let min_set: BTreeSet<String> = if minerals.is_empty() {
        docs.iter().flat_map(|d| d.mineral_ids.iter().cloned()).collect()
    } else {
        minerals.iter().cloned().collect()
    };
    let stg_set: BTreeSet<String> = if stages.is_empty() {
        docs.iter().flat_map(|d| d.stage_ids.iter().cloned()).collect()
    } else {
        stages.iter().cloned().collect()
    };

    let mut matrix: BTreeMap<String, BTreeMap<String, MatrixCell>> = BTreeMap::new();
    for m in &min_set {
        let mut row = BTreeMap::new();
        for s in &stg_set {
            row.insert(s.clone(), MatrixCell { patents: 0, research: 0 });
        }
        matrix.insert(m.clone(), row);
    }

    let mut org_records: HashMap<String, usize> = HashMap::new();
    let mut org_cells: HashMap<String, HashMap<(String, String), usize>> = HashMap::new();
    let mut co_edges: HashMap<(String, String), usize> = HashMap::new();
    let mut cofiled: HashSet<(String, String)> = HashSet::new();

    for d in docs {
        let is_research = d.kind == "rd" || d.kind == "publication";
        for m in &d.mineral_ids {
            if let Some(row) = matrix.get_mut(m) {
                for s in &d.stage_ids {
                    if let Some(cell) = row.get_mut(s) {
                        if is_research {
                            cell.research += 1;
                        } else {
                            cell.patents += 1;
                        }
                    }
                }
            }
        }
        let mut uniq_orgs: Vec<String> = d.orgs.iter().cloned().collect::<BTreeSet<_>>().into_iter().collect();
        uniq_orgs.sort();
        for o in &uniq_orgs {
            *org_records.entry(o.clone()).or_insert(0) += 1;
            let cell_map = org_cells.entry(o.clone()).or_default();
            for m in &d.mineral_ids {
                for s in &d.stage_ids {
                    *cell_map.entry((m.clone(), s.clone())).or_insert(0) += 1;
                }
            }
        }
        for i in 0..uniq_orgs.len() {
            for j in (i + 1)..uniq_orgs.len() {
                let pair = (uniq_orgs[i].clone(), uniq_orgs[j].clone());
                cofiled.insert(pair.clone());
                *co_edges.entry(pair).or_insert(0) += 1;
            }
        }
    }

    let mut strategic_whitespace = Vec::new();
    for (m, row) in &matrix {
        let pw = policy_weights.get(m).copied().unwrap_or(1.0);
        for (s, cell) in row {
            let gap = cell.research as isize - cell.patents as isize;
            let total = cell.patents + cell.research;
            let stage_boost = match s.as_str() {
                "extraction_refining" | "recycling" => 1.25,
                "materials" => 1.15,
                _ => 1.0,
            };
            let base = if total == 0 {
                1.5 * pw * stage_boost
            } else {
                (gap as f64) * pw * stage_boost
            };
            strategic_whitespace.push(StrategicWhitespaceEntry {
                mineral: m.clone(),
                stage: s.clone(),
                patents: cell.patents,
                research: cell.research,
                gap,
                neglected: total == 0,
                policy_weight: pw,
                strategic_score: (base * 1000.0).round() / 1000.0,
            });
        }
    }
    strategic_whitespace.sort_by(|a, b| {
        b.strategic_score
            .partial_cmp(&a.strategic_score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.mineral.cmp(&b.mineral))
            .then_with(|| a.stage.cmp(&b.stage))
    });

    // Weighted PageRank over org co-filing + shared-cell similarity graph
    let mut org_list: Vec<String> = org_records.keys().cloned().collect();
    org_list.sort();
    let n_orgs = org_list.len();
    let org_idx: HashMap<String, usize> = org_list.iter().enumerate().map(|(i, o)| (o.clone(), i)).collect();
    let mut adj: Vec<Vec<(usize, f64)>> = vec![Vec::new(); n_orgs];
    for ((a, b), w) in &co_edges {
        if let (Some(&ia), Some(&ib)) = (org_idx.get(a), org_idx.get(b)) {
            adj[ia].push((ib, *w as f64));
            adj[ib].push((ia, *w as f64));
        }
    }

    let mut pr = if n_orgs > 0 {
        vec![1.0 / (n_orgs as f64); n_orgs]
    } else {
        Vec::new()
    };
    let damping = 0.85_f64;
    for _ in 0..25 {
        if n_orgs == 0 {
            break;
        }
        let mut next = vec![(1.0 - damping) / (n_orgs as f64); n_orgs];
        let mut dangling = 0.0;
        for u in 0..n_orgs {
            let out_w: f64 = adj[u].iter().map(|(_, w)| *w).sum();
            if out_w <= 0.0 {
                dangling += pr[u];
            } else {
                for &(v, w) in &adj[u] {
                    next[v] += damping * pr[u] * (w / out_w);
                }
            }
        }
        let share = damping * dangling / (n_orgs as f64);
        for v in &mut next {
            *v += share;
        }
        pr = next;
    }

    let mut org_metrics: Vec<OrgNodeMetrics> = org_list
        .iter()
        .enumerate()
        .map(|(i, o)| {
            let deg = adj[i].len();
            let distinct_cells = org_cells.get(o).map(|c| c.len()).unwrap_or(0);
            let bridge_score = (deg as f64 + 0.5 * distinct_cells as f64) * pr[i];
            OrgNodeMetrics {
                org: o.clone(),
                degree: deg,
                record_count: org_records.get(o).copied().unwrap_or(0),
                pagerank: (pr[i] * 1_000_000.0).round() / 1_000_000.0,
                bridge_score: (bridge_score * 1_000_000.0).round() / 1_000_000.0,
            }
        })
        .collect();
    org_metrics.sort_by(|a, b| {
        b.pagerank
            .partial_cmp(&a.pagerank)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.org.cmp(&b.org))
    });

    // Ranked candidate collaborations (non-cofiled pairs sharing mineral-stage cells)
    let mut active_orgs: Vec<&String> = org_list
        .iter()
        .filter(|o| org_cells.get(*o).map(|c| !c.is_empty()).unwrap_or(false))
        .collect();
    active_orgs.sort();

    let cell_norms: HashMap<&str, f64> = active_orgs
        .iter()
        .map(|o| {
            let sq: f64 = org_cells[o.as_str()].values().map(|&v| (v as f64).powi(2)).sum();
            (o.as_str(), sq.sqrt().max(1e-9))
        })
        .collect();

    let mut collaborations: Vec<CollabSuggestion> = if let Some(focus) = focus_org {
        let Some(fa) = org_cells.get(focus) else {
            return GraphAnalyticsResult {
                matrix,
                strategic_whitespace,
                org_metrics,
                collaborations: Vec::new(),
            };
        };
        let na = cell_norms.get(focus).copied().unwrap_or(1.0);
        let pr_focus = org_idx.get(focus).map(|&i| pr[i]).unwrap_or(0.0);
        active_orgs
            .par_iter()
            .filter_map(|ob| {
                let b = ob.as_str();
                if b == focus {
                    return None;
                }
                let pair = if focus < b {
                    (focus.to_string(), b.to_string())
                } else {
                    (b.to_string(), focus.to_string())
                };
                if cofiled.contains(&pair) {
                    return None;
                }
                let fb = &org_cells[b];
                let mut shared: Vec<(String, String)> = Vec::new();
                let mut dot = 0.0;
                for (cell, &va) in fa {
                    if let Some(&vb) = fb.get(cell) {
                        shared.push(cell.clone());
                        dot += (va as f64) * (vb as f64);
                    }
                }
                if shared.is_empty() {
                    return None;
                }
                shared.sort();
                let union_len = fa.len() + fb.len() - shared.len();
                let jaccard = shared.len() as f64 / union_len.max(1) as f64;
                let nb = cell_norms.get(b).copied().unwrap_or(1.0);
                let cosine_sim = dot / (na * nb);
                let pr_b = org_idx.get(b).map(|&i| pr[i]).unwrap_or(0.0);
                let priority = 0.55 * cosine_sim + 0.30 * jaccard + 0.15 * ((pr_focus + pr_b) * n_orgs.max(1) as f64).min(1.0);
                Some(CollabSuggestion {
                    org_a: focus.to_string(),
                    org_b: b.to_string(),
                    shared_cells: shared,
                    jaccard: (jaccard * 10000.0).round() / 10000.0,
                    cosine_sim: (cosine_sim * 10000.0).round() / 10000.0,
                    priority_score: (priority * 10000.0).round() / 10000.0,
                })
            })
            .collect()
    } else {
        (0..active_orgs.len())
            .into_par_iter()
            .flat_map(|i| {
                let a = active_orgs[i].as_str();
                let fa = &org_cells[a];
                let na = cell_norms[a];
                let pr_a = org_idx.get(a).map(|&idx| pr[idx]).unwrap_or(0.0);
                let mut local = Vec::new();
                for j in (i + 1)..active_orgs.len() {
                    let b = active_orgs[j].as_str();
                    if cofiled.contains(&(a.to_string(), b.to_string())) {
                        continue;
                    }
                    let fb = &org_cells[b];
                    let mut shared: Vec<(String, String)> = Vec::new();
                    let mut dot = 0.0;
                    for (cell, &va) in fa {
                        if let Some(&vb) = fb.get(cell) {
                            shared.push(cell.clone());
                            dot += (va as f64) * (vb as f64);
                        }
                    }
                    if shared.is_empty() {
                        continue;
                    }
                    shared.sort();
                    let union_len = fa.len() + fb.len() - shared.len();
                    let jaccard = shared.len() as f64 / union_len.max(1) as f64;
                    let nb = cell_norms[b];
                    let cosine_sim = dot / (na * nb);
                    let pr_b = org_idx.get(b).map(|&idx| pr[idx]).unwrap_or(0.0);
                    let priority = 0.55 * cosine_sim + 0.30 * jaccard + 0.15 * ((pr_a + pr_b) * n_orgs.max(1) as f64).min(1.0);
                    local.push(CollabSuggestion {
                        org_a: a.to_string(),
                        org_b: b.to_string(),
                        shared_cells: shared,
                        jaccard: (jaccard * 10000.0).round() / 10000.0,
                        cosine_sim: (cosine_sim * 10000.0).round() / 10000.0,
                        priority_score: (priority * 10000.0).round() / 10000.0,
                    });
                }
                local
            })
            .collect()
    };

    collaborations.sort_by(|a, b| {
        b.priority_score
            .partial_cmp(&a.priority_score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.org_a.cmp(&b.org_a))
            .then_with(|| a.org_b.cmp(&b.org_b))
    });
    if collab_limit > 0 && collaborations.len() > collab_limit {
        collaborations.truncate(collab_limit);
    }

    GraphAnalyticsResult {
        matrix,
        strategic_whitespace,
        org_metrics,
        collaborations,
    }
}

pub fn detect_term_bursts(docs: &[AnalyticsDoc], top_k: usize, min_total: usize) -> Vec<TopicBurst> {
    let stopwords: HashSet<&'static str> = [
        "the", "and", "for", "with", "from", "that", "this", "using", "based", "via", "into",
        "method", "process", "system", "study", "novel", "high", "low", "indian", "india",
        "mineral", "minerals", "critical", "recovery", "extraction", "patent", "application",
    ]
    .into_iter()
    .collect();

    let doc_terms_by_month: Vec<Option<(String, HashSet<String>)>> = docs
        .par_iter()
        .map(|d| {
            let pd = d.publication_date.as_deref()?;
            if pd.len() < 7 {
                return None;
            }
            let month = pd[..7].to_string();
            let text = format!("{} {}", d.title, d.abstract_text).to_lowercase();
            let toks: Vec<&str> = text
                .split(|c: char| !c.is_ascii_alphanumeric())
                .filter(|t| {
                    t.len() >= 3
                        && !stopwords.contains(*t)
                        && !t.chars().all(|c| c.is_ascii_digit())
                })
                .collect();
            let mut seen_doc_terms: HashSet<String> = HashSet::with_capacity(toks.len() * 2);
            for &t in &toks {
                seen_doc_terms.insert(t.to_string());
            }
            for pair in toks.windows(2) {
                seen_doc_terms.insert(format!("{} {}", pair[0], pair[1]));
            }
            Some((month, seen_doc_terms))
        })
        .collect();

    let mut months_set: BTreeSet<String> = BTreeSet::new();
    let mut term_month_counts: HashMap<String, HashMap<String, usize>> = HashMap::new();
    let mut term_totals: HashMap<String, usize> = HashMap::new();

    for entry in doc_terms_by_month.into_iter().flatten() {
        let (month, seen_doc_terms) = entry;
        months_set.insert(month.clone());
        for term in seen_doc_terms {
            *term_totals.entry(term.clone()).or_insert(0) += 1;
            *term_month_counts
                .entry(term)
                .or_default()
                .entry(month.clone())
                .or_insert(0) += 1;
        }
    }

    let months: Vec<String> = months_set.into_iter().collect();
    if months.len() < 2 {
        return Vec::new();
    }
    let split_idx = (months.len() * 2 / 3).max(1).min(months.len() - 1);
    let prior_months = &months[..split_idx];
    let recent_months = &months[split_idx..];

    let mut bursts: Vec<TopicBurst> = term_month_counts
        .into_iter()
        .filter_map(|(term, mcounts)| {
            let total = term_totals.get(&term).copied().unwrap_or(0);
            if total < min_total {
                return None;
            }
            let prior_vals: Vec<f64> = prior_months
                .iter()
                .map(|m| mcounts.get(m).copied().unwrap_or(0) as f64)
                .collect();
            let recent_vals: Vec<f64> = recent_months
                .iter()
                .map(|m| mcounts.get(m).copied().unwrap_or(0) as f64)
                .collect();
            let prior_mean = prior_vals.iter().sum::<f64>() / prior_vals.len().max(1) as f64;
            let recent_sum: f64 = recent_vals.iter().sum();
            let recent_mean = recent_sum / recent_vals.len().max(1) as f64;
            let var = prior_vals
                .iter()
                .map(|v| (v - prior_mean).powi(2))
                .sum::<f64>()
                / prior_vals.len().max(1) as f64;
            let std = var.sqrt().max(0.5);
            let z_score = (recent_mean - prior_mean) / std;
            let growth_ratio = (recent_mean + 0.5) / (prior_mean + 0.5);
            if z_score <= 0.0 && growth_ratio <= 1.0 {
                return None;
            }
            Some(TopicBurst {
                term,
                total_count: total,
                recent_count: recent_sum as usize,
                prior_avg: (prior_mean * 100.0).round() / 100.0,
                z_score: (z_score * 1000.0).round() / 1000.0,
                growth_ratio: (growth_ratio * 1000.0).round() / 1000.0,
            })
        })
        .collect();

    bursts.sort_by(|a, b| {
        b.z_score
            .partial_cmp(&a.z_score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| b.recent_count.cmp(&a.recent_count))
            .then_with(|| a.term.cmp(&b.term))
    });
    if top_k > 0 && bursts.len() > top_k {
        bursts.truncate(top_k);
    }
    bursts
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn graph_and_burst_smoke() {
        let docs = vec![
            AnalyticsDoc {
                doc_id: "D1".into(),
                kind: "patent".into(),
                title: "Direct lithium extraction sorbent".into(),
                abstract_text: "Brine ion exchange".into(),
                mineral_ids: vec!["LI".into()],
                stage_ids: vec!["extraction_refining".into()],
                orgs: vec!["OrgA".into()],
                publication_date: Some("2025-01-15".into()),
            },
            AnalyticsDoc {
                doc_id: "D2".into(),
                kind: "publication".into(),
                title: "Black mass bioleaching membrane".into(),
                abstract_text: "Black mass hydrometallurgy".into(),
                mineral_ids: vec!["LI".into()],
                stage_ids: vec!["extraction_refining".into()],
                orgs: vec!["OrgB".into()],
                publication_date: Some("2025-06-15".into()),
            },
            AnalyticsDoc {
                doc_id: "D3".into(),
                kind: "publication".into(),
                title: "Black mass bioleaching recovery".into(),
                abstract_text: "Black mass organic acid".into(),
                mineral_ids: vec!["LI".into()],
                stage_ids: vec!["extraction_refining".into()],
                orgs: vec!["OrgB".into()],
                publication_date: Some("2025-06-20".into()),
            },
        ];
        let res = build_matrix_and_graph(
            &docs,
            &["LI".into()],
            &["extraction_refining".into()],
            &HashMap::from([("LI".into(), 1.8)]),
            None,
            10,
        );
        assert_eq!(res.matrix["LI"]["extraction_refining"].patents, 1);
        assert_eq!(res.matrix["LI"]["extraction_refining"].research, 2);
        assert_eq!(res.collaborations.len(), 1);
        let bursts = detect_term_bursts(&docs, 5, 2);
        assert!(bursts.iter().any(|b| b.term.contains("black mass")));
    }
}
