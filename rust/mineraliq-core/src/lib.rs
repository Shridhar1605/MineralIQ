pub mod analytics;
pub mod classify;
pub mod fetcher;
pub mod search;

#[cfg(feature = "python")]
mod py_bindings {
    use crate::analytics::{
        build_matrix_and_graph, detect_term_bursts, AnalyticsDoc,
    };
    use crate::classify::{FastClassifier, LinearArtifact};
    use crate::search::{DocInput, SearchEngine, SearchFilter};
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::{PyAny, PyDict, PyList};
    use std::collections::{HashMap, HashSet};

    fn extract_str_list(obj: &Bound<'_, PyAny>, key: &str) -> Vec<String> {
        if let Ok(item) = obj.get_item(key) {
            if let Ok(v) = item.extract::<Vec<String>>() {
                return v;
            }
        }
        Vec::new()
    }

    fn extract_opt_str(obj: &Bound<'_, PyAny>, key: &str) -> Option<String> {
        if let Ok(item) = obj.get_item(key) {
            if !item.is_none() {
                if let Ok(s) = item.extract::<String>() {
                    return Some(s);
                }
            }
        }
        None
    }

    fn extract_bool(obj: &Bound<'_, PyAny>, key: &str, default: bool) -> bool {
        if let Ok(item) = obj.get_item(key) {
            if let Ok(b) = item.extract::<bool>() {
                return b;
            }
        }
        default
    }

    #[pyclass]
    pub struct RustSearchIndex {
        engine: SearchEngine,
    }

    #[pymethods]
    impl RustSearchIndex {
        #[new]
        pub fn new(records: &Bound<'_, PyList>) -> PyResult<Self> {
            let mut docs = Vec::with_capacity(records.len());
            for item in records.iter() {
                let doc_id = extract_opt_str(&item, "doc_id").unwrap_or_default();
                let title = extract_opt_str(&item, "title").unwrap_or_default();
                let applicants = extract_str_list(&item, "applicants");
                let tax_text = extract_opt_str(&item, "tax_text").unwrap_or_default();
                let abstract_text = extract_opt_str(&item, "abstract").unwrap_or_default();
                let kind = extract_opt_str(&item, "kind").unwrap_or_default();
                let mineral_ids = extract_str_list(&item, "mineral_ids");
                let stage_ids = extract_str_list(&item, "stage_ids");
                let orgs = extract_str_list(&item, "orgs");
                let mut trl_band = None;
                if let Ok(trl_obj) = item.get_item("trl") {
                    if !trl_obj.is_none() {
                        trl_band = extract_opt_str(&trl_obj, "band");
                    }
                }
                let relevance = extract_opt_str(&item, "relevance");
                let matrix_eligible = extract_bool(&item, "matrix_eligible", true);
                let publication_date = extract_opt_str(&item, "publication_date");
                docs.push(DocInput {
                    doc_id,
                    title,
                    applicants,
                    tax_text,
                    abstract_text,
                    kind,
                    mineral_ids,
                    stage_ids,
                    orgs,
                    trl_band,
                    relevance,
                    matrix_eligible,
                    publication_date,
                });
            }
            Ok(Self {
                engine: SearchEngine::build(docs),
            })
        }

        #[pyo3(signature = (
            q,
            mineral=None,
            stage=None,
            kind=None,
            limit=10,
            offset=0,
            org=None,
            publication_from=None,
            publication_to=None,
            publication_months=None,
            relevance="all",
            classified_only=false,
            trl_band=None,
            mode="hybrid"
        ))]
        #[allow(clippy::too_many_arguments)]
        pub fn search_indices(
            &self,
            py: Python<'_>,
            q: &str,
            mineral: Option<String>,
            stage: Option<String>,
            kind: Option<String>,
            limit: usize,
            offset: usize,
            org: Option<String>,
            publication_from: Option<String>,
            publication_to: Option<String>,
            publication_months: Option<Vec<String>>,
            relevance: &str,
            classified_only: bool,
            trl_band: Option<String>,
            mode: &str,
        ) -> (usize, Vec<(usize, f64)>) {
            let months_set: Option<HashSet<String>> =
                publication_months.map(|v| v.into_iter().collect());
            let filter = SearchFilter {
                mineral,
                stage,
                kind,
                org,
                trl_band,
                relevance: relevance.to_string(),
                classified_only,
                publication_from,
                publication_to,
                publication_months: months_set,
                limit,
                offset,
                mode: mode.to_string(),
            };
            py.allow_threads(|| self.engine.search_indices(q, &filter))
        }

        pub fn len(&self) -> usize {
            self.engine.len()
        }
    }

    #[pyclass]
    pub struct RustLinearClassifier {
        clf: FastClassifier,
    }

    #[pymethods]
    impl RustLinearClassifier {
        #[new]
        pub fn from_json(serialized: &str) -> PyResult<Self> {
            let art: LinearArtifact = serde_json::from_str(serialized)
                .map_err(|e| PyValueError::new_err(format!("invalid artifact JSON: {e}")))?;
            Ok(Self {
                clf: FastClassifier::from_artifact(art),
            })
        }

        #[pyo3(signature = (title, abstract_text="", temperature=1.0))]
        pub fn probabilities(
            &self,
            py: Python<'_>,
            title: &str,
            abstract_text: &str,
            temperature: f64,
        ) -> HashMap<String, f64> {
            let out = py.allow_threads(|| self.clf.predict_one(title, abstract_text, temperature));
            out.probabilities
        }

        #[pyo3(signature = (title, abstract_text="", temperature=1.0))]
        pub fn predict(
            &self,
            py: Python<'_>,
            title: &str,
            abstract_text: &str,
            temperature: f64,
        ) -> PyResult<Py<PyDict>> {
            let out = py.allow_threads(|| self.clf.predict_one(title, abstract_text, temperature));
            let d = PyDict::new(py);
            d.set_item("mineral_ids", out.mineral_ids)?;
            d.set_item("stage_ids", out.stage_ids)?;
            d.set_item("process_family_ids", Vec::<String>::new())?;
            d.set_item("relevance", out.relevance)?;
            d.set_item("probabilities", out.probabilities)?;
            Ok(d.into())
        }

        #[pyo3(signature = (items, temperature=1.0))]
        pub fn predict_batch(
            &self,
            py: Python<'_>,
            items: Vec<(String, String)>,
            temperature: f64,
        ) -> PyResult<Vec<Py<PyDict>>> {
            let outputs = py.allow_threads(|| self.clf.predict_batch(&items, temperature));
            let mut res = Vec::with_capacity(outputs.len());
            for out in outputs {
                let d = PyDict::new(py);
                d.set_item("mineral_ids", out.mineral_ids)?;
                d.set_item("stage_ids", out.stage_ids)?;
                d.set_item("process_family_ids", Vec::<String>::new())?;
                d.set_item("relevance", out.relevance)?;
                res.push(d.into());
            }
            Ok(res)
        }
    }

    fn to_analytics_docs(records: &Bound<'_, PyList>, include_text: bool) -> Vec<AnalyticsDoc> {
        let mut docs = Vec::with_capacity(records.len());
        for item in records.iter() {
            docs.push(AnalyticsDoc {
                doc_id: extract_opt_str(&item, "doc_id").unwrap_or_default(),
                kind: if include_text {
                    String::new()
                } else {
                    extract_opt_str(&item, "kind").unwrap_or_default()
                },
                title: if include_text {
                    extract_opt_str(&item, "title").unwrap_or_default()
                } else {
                    String::new()
                },
                abstract_text: if include_text {
                    extract_opt_str(&item, "abstract").unwrap_or_default()
                } else {
                    String::new()
                },
                mineral_ids: if include_text {
                    Vec::new()
                } else {
                    extract_str_list(&item, "mineral_ids")
                },
                stage_ids: if include_text {
                    Vec::new()
                } else {
                    extract_str_list(&item, "stage_ids")
                },
                orgs: if include_text {
                    Vec::new()
                } else {
                    extract_str_list(&item, "orgs")
                },
                publication_date: if include_text {
                    extract_opt_str(&item, "publication_date")
                } else {
                    None
                },
            });
        }
        docs
    }

    #[pyfunction]
    #[pyo3(signature = (records, minerals=None, stages=None, policy_weights=None, focus_org=None, collab_limit=20))]
    pub fn build_gap_matrix_and_graph(
        py: Python<'_>,
        records: &Bound<'_, PyList>,
        minerals: Option<Vec<String>>,
        stages: Option<Vec<String>>,
        policy_weights: Option<HashMap<String, f64>>,
        focus_org: Option<String>,
        collab_limit: usize,
    ) -> PyResult<String> {
        let docs = to_analytics_docs(records, false);
        let mins = minerals.unwrap_or_default();
        let stgs = stages.unwrap_or_default();
        let pweights = policy_weights.unwrap_or_default();
        let res = py.allow_threads(|| {
            build_matrix_and_graph(
                &docs,
                &mins,
                &stgs,
                &pweights,
                focus_org.as_deref(),
                collab_limit,
            )
        });
        serde_json::to_string(&res)
            .map_err(|e| PyValueError::new_err(format!("serialization error: {e}")))
    }

    #[pyfunction]
    #[pyo3(signature = (records, top_k=15, min_total=2))]
    pub fn detect_term_bursts_json(
        py: Python<'_>,
        records: &Bound<'_, PyList>,
        top_k: usize,
        min_total: usize,
    ) -> PyResult<String> {
        let docs = to_analytics_docs(records, true);
        let bursts = py.allow_threads(|| detect_term_bursts(&docs, top_k, min_total));
        serde_json::to_string(&bursts)
            .map_err(|e| PyValueError::new_err(format!("serialization error: {e}")))
    }

    #[pymodule]
    pub fn mineraliq_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add_class::<RustSearchIndex>()?;
        m.add_class::<RustLinearClassifier>()?;
        m.add_function(wrap_pyfunction!(build_gap_matrix_and_graph, m)?)?;
        m.add_function(wrap_pyfunction!(detect_term_bursts_json, m)?)?;
        Ok(())
    }
}
