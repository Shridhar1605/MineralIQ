use rayon::prelude::*;
use std::collections::{HashMap, HashSet};

pub const WEIGHT_TITLE: f64 = 3.0;
pub const WEIGHT_APPLICANTS: f64 = 2.0;
pub const WEIGHT_TAX: f64 = 2.0;
pub const WEIGHT_ABSTRACT: f64 = 1.0;

#[derive(Clone, Debug)]
pub struct DocInput {
    pub doc_id: String,
    pub title: String,
    pub applicants: Vec<String>,
    pub tax_text: String,
    pub abstract_text: String,
    pub kind: String,
    pub mineral_ids: Vec<String>,
    pub stage_ids: Vec<String>,
    pub orgs: Vec<String>,
    pub trl_band: Option<String>,
    pub relevance: Option<String>,
    pub matrix_eligible: bool,
    pub publication_date: Option<String>,
}

#[derive(Clone, Debug)]
struct IndexedDoc {
    doc_id: String,
    kind: String,
    mineral_ids: HashSet<String>,
    stage_ids: HashSet<String>,
    orgs: HashSet<String>,
    trl_band: Option<String>,
    relevance: Option<String>,
    matrix_eligible: bool,
    pub_date: Option<String>, // YYYY-MM-DD
    pub_month: Option<String>, // YYYY-MM
    // Legacy field token sets
    title_set: HashSet<String>,
    applicants_set: HashSet<String>,
    tax_set: HashSet<String>,
    abstract_set: HashSet<String>,
    // BM25F field term freqs & lengths
    title_tf: HashMap<String, u32>,
    applicants_tf: HashMap<String, u32>,
    tax_tf: HashMap<String, u32>,
    abstract_tf: HashMap<String, u32>,
    len_title: f64,
    len_applicants: f64,
    len_tax: f64,
    len_abstract: f64,
    // Normalized char 3/4-gram sparse vector (FNV-1a hashed u64 keys)
    char_norm: f64,
}

#[inline]
pub fn tokenize(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for ch in text.chars() {
        if ch.is_ascii_alphanumeric() {
            cur.push(ch.to_ascii_lowercase());
        } else if !cur.is_empty() {
            out.push(std::mem::take(&mut cur));
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

#[inline]
fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for &b in bytes {
        h ^= b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}

fn char_ngrams(text: &str) -> HashMap<u64, f64> {
    let mut counts: HashMap<u64, f64> = HashMap::new();
    let norm: String = text
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() { c.to_ascii_lowercase() } else { ' ' })
        .collect();
    for word in norm.split_whitespace() {
        if word.len() < 2 {
            continue;
        }
        let padded = format!(" {word} ");
        let b = padded.as_bytes();
        for n in [3usize, 4usize] {
            if b.len() >= n {
                for w in b.windows(n) {
                    let h = fnv1a_64(w) ^ ((n as u64) << 56);
                    *counts.entry(h).or_insert(0.0) += 1.0;
                }
            }
        }
    }
    counts
}

fn expand_chemical_synonyms(tokens: &[String]) -> Vec<(String, f64)> {
    let mut expanded: Vec<(String, f64)> = tokens.iter().map(|t| (t.clone(), 1.0)).collect();
    let mut seen: HashSet<String> = tokens.iter().cloned().collect();
    let mut push = |term: &str, w: f64| {
        if seen.insert(term.to_string()) {
            expanded.push((term.to_string(), w));
        }
    };
    for t in tokens {
        match t.as_str() {
            "li2co3" | "lioh" | "licl" | "li2o" | "licoo2" | "lifepo4" | "lfp" | "spodumene"
            | "lepidolite" | "petalite" | "dle" => {
                push("lithium", 0.85);
                push("li", 0.6);
            }
            "ndfeb" | "nd2fe14b" | "dy2o3" | "nd2o3" | "prnd" | "monazite" | "bastnaesite"
            | "reo" | "ree" => {
                push("rare", 0.75);
                push("earth", 0.75);
                push("neodymium", 0.7);
            }
            "coso4" | "co3o4" | "cobaltite" | "heterogenite" | "nmc" | "nca" => {
                push("cobalt", 0.8);
                push("nickel", 0.65);
            }
            "niso4" | "mhp" | "msp" | "laterite" | "hpal" | "npi" => {
                push("nickel", 0.85);
            }
            "graphene" | "spheronised" | "spheronized" | "anode" => {
                push("graphite", 0.8);
            }
            "hydrometallurgy" | "hydrometallurgical" | "leaching" | "bioleaching" => {
                push("leach", 0.75);
                push("extraction", 0.7);
            }
            "blackmass" => {
                push("black", 0.8);
                push("mass", 0.8);
                push("recycling", 0.75);
            }
            _ => {}
        }
    }
    // Also detect adjacent "black mass" -> recycling
    for pair in tokens.windows(2) {
        if pair[0] == "black" && pair[1] == "mass" {
            push("recycling", 0.75);
            push("hydrometallurgical", 0.6);
        }
    }
    expanded
}

fn tf_map(tokens: &[String]) -> (HashMap<String, u32>, HashSet<String>) {
    let mut tf = HashMap::with_capacity(tokens.len());
    let mut set = HashSet::with_capacity(tokens.len());
    for t in tokens {
        *tf.entry(t.clone()).or_insert(0) += 1;
        set.insert(t.clone());
    }
    (tf, set)
}

#[derive(Clone, Debug, Default)]
pub struct SearchFilter {
    pub mineral: Option<String>,
    pub stage: Option<String>,
    pub kind: Option<String>,
    pub org: Option<String>,
    pub trl_band: Option<String>,
    pub relevance: String,
    pub classified_only: bool,
    pub publication_from: Option<String>,
    pub publication_to: Option<String>,
    pub publication_months: Option<HashSet<String>>,
    pub limit: usize,
    pub offset: usize,
    pub mode: String, // "legacy" | "hybrid"
}

pub struct SearchEngine {
    docs: Vec<IndexedDoc>,
    avg_len_title: f64,
    avg_len_applicants: f64,
    avg_len_tax: f64,
    avg_len_abstract: f64,
    df: HashMap<String, usize>,
    postings: HashMap<String, Vec<usize>>,
    char_postings: HashMap<u64, Vec<(usize, f64)>>,
    char_idf: HashMap<u64, f64>,
}

impl SearchEngine {
    pub fn build(inputs: Vec<DocInput>) -> Self {
        let n = inputs.len();
        let mut docs: Vec<IndexedDoc> = inputs
            .into_par_iter()
            .map(|d| {
                let title_toks = tokenize(&d.title);
                let app_joined = d.applicants.join(" ");
                let app_toks = tokenize(&app_joined);
                let tax_toks = tokenize(&d.tax_text);
                let abs_toks = tokenize(&d.abstract_text);
                let len_title = title_toks.len().max(1) as f64;
                let len_applicants = app_toks.len().max(1) as f64;
                let len_tax = tax_toks.len().max(1) as f64;
                let len_abstract = abs_toks.len().max(1) as f64;

                let (title_tf, title_set) = tf_map(&title_toks);
                let (applicants_tf, applicants_set) = tf_map(&app_toks);
                let (tax_tf, tax_set) = tf_map(&tax_toks);
                let (abstract_tf, abstract_set) = tf_map(&abs_toks);

                let pub_date = d
                    .publication_date
                    .filter(|s| s.len() == 10);
                let pub_month = pub_date.as_ref().map(|s| s[..7].to_string());

                IndexedDoc {
                    doc_id: d.doc_id,
                    kind: d.kind,
                    mineral_ids: d.mineral_ids.into_iter().collect(),
                    stage_ids: d.stage_ids.into_iter().collect(),
                    orgs: d.orgs.into_iter().collect(),
                    trl_band: d.trl_band,
                    relevance: d.relevance,
                    matrix_eligible: d.matrix_eligible,
                    pub_date,
                    pub_month,
                    title_set,
                    applicants_set,
                    tax_set,
                    abstract_set,
                    title_tf,
                    applicants_tf,
                    tax_tf,
                    abstract_tf,
                    len_title,
                    len_applicants,
                    len_tax,
                    len_abstract,
                    char_norm: 1.0,
                }
            })
            .collect();

        let mut sum_t = 0.0;
        let mut sum_a = 0.0;
        let mut sum_x = 0.0;
        let mut sum_b = 0.0;
        let mut df: HashMap<String, usize> = HashMap::new();
        let mut postings: HashMap<String, Vec<usize>> = HashMap::new();

        for (idx, doc) in docs.iter().enumerate() {
            sum_t += doc.len_title;
            sum_a += doc.len_applicants;
            sum_x += doc.len_tax;
            sum_b += doc.len_abstract;
            let mut doc_terms: HashSet<&str> = HashSet::new();
            for t in doc.title_set.iter() {
                doc_terms.insert(t.as_str());
            }
            for t in doc.applicants_set.iter() {
                doc_terms.insert(t.as_str());
            }
            for t in doc.tax_set.iter() {
                doc_terms.insert(t.as_str());
            }
            for t in doc.abstract_set.iter() {
                doc_terms.insert(t.as_str());
            }
            for term in doc_terms {
                *df.entry(term.to_string()).or_insert(0) += 1;
                postings.entry(term.to_string()).or_default().push(idx);
            }
        }

        let denom = n.max(1) as f64;
        // Build char 3/4-gram sparse index from doc fields
        let raw_grams: Vec<HashMap<u64, f64>> = docs
            .par_iter()
            .map(|doc| {
                // Reconstruct compact weighted text for char n-grams
                let mut combined = String::new();
                for t in &doc.title_set {
                    combined.push_str(t);
                    combined.push(' ');
                    combined.push_str(t);
                    combined.push(' ');
                }
                for t in &doc.tax_set {
                    combined.push_str(t);
                    combined.push(' ');
                }
                for t in &doc.abstract_set {
                    combined.push_str(t);
                    combined.push(' ');
                }
                for t in &doc.applicants_set {
                    combined.push_str(t);
                    combined.push(' ');
                }
                char_ngrams(&combined)
            })
            .collect();

        let mut char_df: HashMap<u64, usize> = HashMap::new();
        for gmap in &raw_grams {
            for &g in gmap.keys() {
                *char_df.entry(g).or_insert(0) += 1;
            }
        }
        let mut char_idf: HashMap<u64, f64> = HashMap::with_capacity(char_df.len());
        let max_df = if n > 50 { (n * 45) / 100 } else { n + 1 };
        for (&g, &c) in &char_df {
            if c <= max_df {
                let idf = ((n as f64 + 1.0) / (c as f64 + 1.0)).ln() + 1.0;
                char_idf.insert(g, idf);
            }
        }

        let mut char_postings: HashMap<u64, Vec<(usize, f64)>> = HashMap::new();
        for (idx, gmap) in raw_grams.into_iter().enumerate() {
            let mut sq_sum = 0.0;
            let mut weighted = Vec::with_capacity(gmap.len());
            for (g, tf) in gmap {
                let Some(&idf_val) = char_idf.get(&g) else {
                    continue;
                };
                let w = (1.0 + tf.ln()) * idf_val;
                sq_sum += w * w;
                weighted.push((g, w));
            }
            let norm = sq_sum.sqrt().max(1e-9);
            docs[idx].char_norm = norm;
            for (g, w) in weighted {
                char_postings.entry(g).or_default().push((idx, w / norm));
            }
        }

        Self {
            docs,
            avg_len_title: (sum_t / denom).max(1.0),
            avg_len_applicants: (sum_a / denom).max(1.0),
            avg_len_tax: (sum_x / denom).max(1.0),
            avg_len_abstract: (sum_b / denom).max(1.0),
            df,
            postings,
            char_postings,
            char_idf,
        }
    }

    pub fn len(&self) -> usize {
        self.docs.len()
    }

    #[inline]
    fn passes_filter(&self, doc: &IndexedDoc, f: &SearchFilter, advanced: bool) -> bool {
        if advanced {
            if f.relevance != "all" {
                let val = doc.relevance.as_deref();
                let ok = val == Some("in_scope")
                    || (f.relevance == "include_uncertain" && val == Some("uncertain"));
                if !ok {
                    return false;
                }
            }
            if f.classified_only
                && (doc.mineral_ids.is_empty() || doc.stage_ids.is_empty() || !doc.matrix_eligible)
            {
                return false;
            }
            if f.publication_from.is_some()
                || f.publication_to.is_some()
                || f.publication_months.is_some()
            {
                let Some(ref d) = doc.pub_date else {
                    return false;
                };
                if let Some(ref from) = f.publication_from {
                    if d < from {
                        return false;
                    }
                }
                if let Some(ref to) = f.publication_to {
                    if d > to {
                        return false;
                    }
                }
                if let Some(ref months) = f.publication_months {
                    let Some(ref m) = doc.pub_month else {
                        return false;
                    };
                    if !months.contains(m) {
                        return false;
                    }
                }
            }
        }
        if let Some(ref org) = f.org {
            if !doc.orgs.contains(org) {
                return false;
            }
        }
        if let Some(ref mineral) = f.mineral {
            if !doc.mineral_ids.contains(mineral) {
                return false;
            }
        }
        if let Some(ref stage) = f.stage {
            if !doc.stage_ids.contains(stage) {
                return false;
            }
        }
        if let Some(ref kind) = f.kind {
            if &doc.kind != kind {
                return false;
            }
        }
        if let Some(ref trl_band) = f.trl_band {
            if doc.trl_band.as_deref() != Some(trl_band.as_str()) {
                return false;
            }
        }
        true
    }

    pub fn search_indices(&self, query: &str, f: &SearchFilter) -> (usize, Vec<(usize, f64)>) {
        let tokens = tokenize(query);
        let advanced = f.relevance != "all"
            || f.classified_only
            || f.publication_from.is_some()
            || f.publication_to.is_some()
            || f.publication_months.is_some();
        let limit = f.limit.clamp(1, 100);

        if tokens.is_empty() {
            let mut hits: Vec<(usize, f64)> = self
                .docs
                .iter()
                .enumerate()
                .filter(|(_, d)| self.passes_filter(d, f, advanced))
                .map(|(i, _)| (i, 0.0))
                .collect();
            hits.sort_by(|a, b| self.docs[a.0].doc_id.cmp(&self.docs[b.0].doc_id));
            let total = hits.len();
            let slice = hits.into_iter().skip(f.offset).take(limit).collect();
            return (total, slice);
        }

        if f.mode == "legacy" {
            // Exact candidate union from inverted postings when corpus is large
            let mut candidates: Vec<usize> = if self.docs.len() <= 256 {
                (0..self.docs.len()).collect()
            } else {
                let mut set = HashSet::new();
                for t in &tokens {
                    if let Some(list) = self.postings.get(t) {
                        set.extend(list.iter().copied());
                    }
                }
                set.into_iter().collect()
            };
            candidates.sort_unstable();
            let mut hits: Vec<(usize, f64)> = Vec::new();
            for idx in candidates {
                let doc = &self.docs[idx];
                if !self.passes_filter(doc, f, advanced) {
                    continue;
                }
                let mut score = 0.0;
                for t in &tokens {
                    if doc.title_set.contains(t) {
                        score += WEIGHT_TITLE;
                    }
                    if doc.applicants_set.contains(t) {
                        score += WEIGHT_APPLICANTS;
                    }
                    if doc.tax_set.contains(t) {
                        score += WEIGHT_TAX;
                    }
                    if doc.abstract_set.contains(t) {
                        score += WEIGHT_ABSTRACT;
                    }
                }
                if score > 0.0 {
                    hits.push((idx, score));
                }
            }
            hits.sort_by(|a, b| {
                b.1.partial_cmp(&a.1)
                    .unwrap_or(std::cmp::Ordering::Equal)
                    .then_with(|| self.docs[a.0].doc_id.cmp(&self.docs[b.0].doc_id))
            });
            let total = hits.len();
            let slice = hits.into_iter().skip(f.offset).take(limit).collect();
            return (total, slice);
        }

        // Hybrid mode: BM25F + Chemical-Formula Expansion + Char-3/4-gram Cosine fused with RRF (k=60)
        let expanded = expand_chemical_synonyms(&tokens);
        let n_docs = self.docs.len().max(1) as f64;
        let k1 = 1.2_f64;
        let b = 0.75_f64;

        let mut bm25_scores: HashMap<usize, f64> = HashMap::new();
        for (term, q_weight) in &expanded {
            let Some(doc_ids) = self.postings.get(term) else {
                continue;
            };
            let df = self.df.get(term).copied().unwrap_or(1) as f64;
            let idf = ((n_docs - df + 0.5) / (df + 0.5) + 1.0).ln().max(0.01);
            for &idx in doc_ids {
                let doc = &self.docs[idx];
                if !self.passes_filter(doc, f, advanced) {
                    continue;
                }
                let tf_t = doc.title_tf.get(term).copied().unwrap_or(0) as f64;
                let tf_a = doc.applicants_tf.get(term).copied().unwrap_or(0) as f64;
                let tf_x = doc.tax_tf.get(term).copied().unwrap_or(0) as f64;
                let tf_b = doc.abstract_tf.get(term).copied().unwrap_or(0) as f64;

                let pseudo_tf =
                    WEIGHT_TITLE * tf_t / ((1.0 - b) + b * doc.len_title / self.avg_len_title)
                        + WEIGHT_APPLICANTS * tf_a
                            / ((1.0 - b) + b * doc.len_applicants / self.avg_len_applicants)
                        + WEIGHT_TAX * tf_x / ((1.0 - b) + b * doc.len_tax / self.avg_len_tax)
                        + WEIGHT_ABSTRACT * tf_b
                            / ((1.0 - b) + b * doc.len_abstract / self.avg_len_abstract);
                if pseudo_tf > 0.0 {
                    let s = q_weight * idf * ((pseudo_tf * (k1 + 1.0)) / (pseudo_tf + k1));
                    *bm25_scores.entry(idx).or_insert(0.0) += s;
                }
            }
        }

        // Char-3/4-gram cosine similarity via inverted char postings (highest-IDF query grams first)
        let q_grams = char_ngrams(query);
        let mut q_sq = 0.0;
        let mut q_vec = Vec::with_capacity(q_grams.len());
        for (g, tf) in q_grams {
            let Some(&idf_val) = self.char_idf.get(&g) else {
                continue;
            };
            let w = (1.0 + tf.ln()) * idf_val;
            q_sq += w * w;
            q_vec.push((g, w));
        }
        q_vec.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
        let q_norm = q_sq.sqrt().max(1e-9);
        let mut char_scores: HashMap<usize, f64> = HashMap::new();
        for (g, w) in q_vec.into_iter().take(24) {
            let qw = w / q_norm;
            if let Some(plist) = self.char_postings.get(&g) {
                for &(idx, dw) in plist {
                    *char_scores.entry(idx).or_insert(0.0) += qw * dw;
                }
            }
        }
        // Keep only filtered docs above a small similarity noise threshold
        char_scores.retain(|&idx, &mut s| {
            s >= 0.06 && self.passes_filter(&self.docs[idx], f, advanced)
        });

        let mut bm25_ranked: Vec<(usize, f64)> = bm25_scores.iter().map(|(&i, &s)| (i, s)).collect();
        bm25_ranked.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| self.docs[a.0].doc_id.cmp(&self.docs[b.0].doc_id))
        });

        let mut char_ranked: Vec<(usize, f64)> = char_scores.iter().map(|(&i, &s)| (i, s)).collect();
        char_ranked.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| self.docs[a.0].doc_id.cmp(&self.docs[b.0].doc_id))
        });

        let rrf_k = 60.0_f64;
        let mut fused: HashMap<usize, f64> = HashMap::new();
        for (rank, (idx, _)) in bm25_ranked.iter().take(500).enumerate() {
            *fused.entry(*idx).or_insert(0.0) += 1.4 / (rrf_k + (rank + 1) as f64);
        }
        for (rank, (idx, sim)) in char_ranked.iter().take(500).enumerate() {
            let boost = if bm25_scores.contains_key(idx) { 1.0 } else { 0.85 };
            *fused.entry(*idx).or_insert(0.0) +=
                boost * (1.0 / (rrf_k + (rank + 1) as f64)) + 0.01 * sim;
        }

        let mut hits: Vec<(usize, f64)> = fused.into_iter().collect();
        hits.sort_by(|a, b| {
            b.1.partial_cmp(&a.1)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| self.docs[a.0].doc_id.cmp(&self.docs[b.0].doc_id))
        });
        let total = hits.len();
        let slice = hits.into_iter().skip(f.offset).take(limit).collect();
        (total, slice)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_docs() -> Vec<DocInput> {
        vec![
            DocInput {
                doc_id: "PAT-LI-001".into(),
                title: "Recovery of battery-grade Li2CO3 from spodumene concentrate".into(),
                applicants: vec!["CSIR".into()],
                tax_text: "Lithium Extraction / Refining".into(),
                abstract_text: "Acid roasting and water leaching to precipitate lithium carbonate.".into(),
                kind: "patent".into(),
                mineral_ids: vec!["LI".into()],
                stage_ids: vec!["extraction_refining".into()],
                orgs: vec!["Council of Scientific and Industrial Research".into()],
                trl_band: Some("development".into()),
                relevance: Some("in_scope".into()),
                matrix_eligible: true,
                publication_date: Some("2025-04-10".into()),
            },
            DocInput {
                doc_id: "PAT-REE-002".into(),
                title: "Recycling of sintered NdFeB magnet scrap via hydrometallurgy".into(),
                applicants: vec!["CSIR-NML".into()],
                tax_text: "Rare Earth Elements Recycling".into(),
                abstract_text: "Oxalic acid precipitation of neodymium and dysprosium.".into(),
                kind: "patent".into(),
                mineral_ids: vec!["REE".into()],
                stage_ids: vec!["recycling".into()],
                orgs: vec!["CSIR-National Metallurgical Laboratory".into()],
                trl_band: Some("development".into()),
                relevance: Some("in_scope".into()),
                matrix_eligible: true,
                publication_date: Some("2025-06-15".into()),
            },
        ]
    }

    #[test]
    fn hybrid_finds_formula_and_typo_queries() {
        let engine = SearchEngine::build(sample_docs());
        let f = SearchFilter {
            relevance: "all".into(),
            limit: 10,
            mode: "hybrid".into(),
            ..Default::default()
        };
        let (cnt, res) = engine.search_indices("lithium carbonate Li2CO3", &f);
        assert!(cnt >= 1);
        assert_eq!(res[0].0, 0);

        let (cnt2, res2) = engine.search_indices("neodymium magnet recyling", &f);
        assert!(cnt2 >= 1);
        assert_eq!(res2[0].0, 1);
    }
}
