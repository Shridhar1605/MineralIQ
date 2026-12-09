use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct LinearArtifact {
    pub vocabulary: HashMap<String, usize>,
    pub idf: Vec<f64>,
    pub weights: Vec<Vec<f64>>,
    pub bias: Vec<f64>,
    pub labels: Vec<String>,
    pub thresholds: HashMap<String, f64>,
}

#[derive(Clone, Debug, Serialize)]
pub struct ClassificationOutput {
    pub mineral_ids: Vec<String>,
    pub stage_ids: Vec<String>,
    pub relevance: String,
    pub probabilities: HashMap<String, f64>,
}

/// Exact feature extractor matching `backend/app/classify/learned.py::features`.
pub fn extract_features(text: &str) -> HashMap<String, usize> {
    let lower = text.to_lowercase();
    let mut words: Vec<&str> = Vec::new();
    let mut start: Option<usize> = None;
    for (idx, ch) in lower.char_indices() {
        let is_w = ch.is_alphanumeric() || ch == '_';
        if is_w {
            if start.is_none() {
                start = Some(idx);
            }
        } else if let Some(s) = start.take() {
            let slice = &lower[s..idx];
            if slice.chars().count() >= 2 {
                words.push(slice);
            }
        }
    }
    if let Some(s) = start {
        let slice = &lower[s..];
        if slice.chars().count() >= 2 {
            words.push(slice);
        }
    }

    let mut counts: HashMap<String, usize> = HashMap::with_capacity(words.len() * 4);
    for &w in &words {
        let mut key = String::with_capacity(2 + w.len());
        key.push_str("w:");
        key.push_str(w);
        *counts.entry(key).or_insert(0) += 1;
    }
    for pair in words.windows(2) {
        let mut key = String::with_capacity(3 + pair[0].len() + pair[1].len());
        key.push_str("w:");
        key.push_str(pair[0]);
        key.push(' ');
        key.push_str(pair[1]);
        *counts.entry(key).or_insert(0) += 1;
    }
    for word in lower.split_whitespace() {
        let padded = format!(" {word} ");
        let chars: Vec<char> = padded.chars().collect();
        for n in [3usize, 4usize, 5usize] {
            let max_i = chars.len().saturating_sub(n) + 1;
            let limit = max_i.max(1);
            for i in 0..limit {
                if i + n <= chars.len() {
                    let mut key = String::with_capacity(2 + n * 2);
                    key.push_str("c:");
                    for &c in &chars[i..i + n] {
                        key.push(c);
                    }
                    *counts.entry(key).or_insert(0) += 1;
                }
            }
        }
    }
    counts
}

pub struct FastClassifier {
    vocab: HashMap<String, usize>,
    idf: Vec<f64>,
    weights: Vec<Vec<f64>>,
    bias: Vec<f64>,
    labels: Vec<String>,
    thresholds: Vec<f64>,
}

impl FastClassifier {
    pub fn from_artifact(art: LinearArtifact) -> Self {
        let thresholds = art
            .labels
            .iter()
            .map(|l| art.thresholds.get(l).copied().unwrap_or(0.5))
            .collect();
        Self {
            vocab: art.vocabulary,
            idf: art.idf,
            weights: art.weights,
            bias: art.bias,
            labels: art.labels,
            thresholds,
        }
    }

    pub fn probabilities_vec(&self, text: &str, temperature: f64) -> Vec<f64> {
        let feats = extract_features(text);
        let mut vec_entries: Vec<(usize, f64)> = Vec::with_capacity(feats.len());
        let mut sq_sum = 0.0_f64;
        for (k, n) in feats {
            if let Some(&col) = self.vocab.get(&k) {
                let idf_val = self.idf.get(col).copied().unwrap_or(1.0);
                let val = (1.0 + (n as f64).ln()) * idf_val;
                sq_sum += val * val;
                vec_entries.push((col, val));
            }
        }
        let norm = if sq_sum > 0.0 { sq_sum.sqrt() } else { 1.0 };
        let temp = if temperature > 0.0 { temperature } else { 1.0 };

        let mut probs = Vec::with_capacity(self.labels.len());
        for i in 0..self.labels.len() {
            let w_row = &self.weights[i];
            let mut dot = 0.0_f64;
            for &(col, val) in &vec_entries {
                if let Some(&w) = w_row.get(col) {
                    dot += w * (val / norm);
                }
            }
            let z = (self.bias[i] + dot) / temp;
            let clamped = z.clamp(-35.0, 35.0);
            probs.push(1.0 / (1.0 + (-clamped).exp()));
        }
        probs
    }

    pub fn predict_one(&self, title: &str, abstract_text: &str, temperature: f64) -> ClassificationOutput {
        let combined = format!("{title}\n{abstract_text}");
        let probs = self.probabilities_vec(&combined, temperature);
        let mut mineral_ids = Vec::new();
        let mut stage_ids = Vec::new();
        let mut prob_map = HashMap::with_capacity(self.labels.len());
        let mut rp = 0.5_f64;

        for (i, label) in self.labels.iter().enumerate() {
            let p = probs[i];
            prob_map.insert(label.clone(), p);
            if label == "relevant" {
                rp = p;
            } else if let Some(mid) = label.strip_prefix("m:") {
                if p >= self.thresholds[i] {
                    mineral_ids.push(mid.to_string());
                }
            } else if let Some(sid) = label.strip_prefix("s:") {
                if p >= self.thresholds[i] {
                    stage_ids.push(sid.to_string());
                }
            }
        }
        let relevance = if rp >= 0.65 {
            "in_scope"
        } else if rp <= 0.35 {
            "out_of_scope"
        } else {
            "uncertain"
        };
        if relevance == "out_of_scope" {
            mineral_ids.clear();
            stage_ids.clear();
        }
        ClassificationOutput {
            mineral_ids,
            stage_ids,
            relevance: relevance.to_string(),
            probabilities: prob_map,
        }
    }

    pub fn predict_batch(
        &self,
        items: &[(String, String)],
        temperature: f64,
    ) -> Vec<ClassificationOutput> {
        items
            .par_iter()
            .map(|(t, a)| self.predict_one(t, a, temperature))
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn linear_parity_with_python_artifact() {
        let mut vocab = HashMap::new();
        vocab.insert("w:lithium".to_string(), 0usize);
        let art = LinearArtifact {
            vocabulary: vocab,
            idf: vec![1.0],
            weights: vec![vec![5.0], vec![5.0], vec![5.0]],
            bias: vec![0.0, 0.0, 0.0],
            labels: vec![
                "relevant".to_string(),
                "m:LI".to_string(),
                "s:materials".to_string(),
            ],
            thresholds: HashMap::from([
                ("relevant".to_string(), 0.65),
                ("m:LI".to_string(), 0.65),
                ("s:materials".to_string(), 0.65),
            ]),
        };
        let clf = FastClassifier::from_artifact(art);
        let out = clf.predict_one("lithium", "", 1.0);
        assert_eq!(out.mineral_ids, vec!["LI"]);
        assert_eq!(out.stage_ids, vec!["materials"]);
        assert_eq!(out.relevance, "in_scope");
    }
}
