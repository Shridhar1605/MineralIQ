-- Machine assessments are deliberately separate from independent human labels.
CREATE TABLE IF NOT EXISTS ai_review_runs (
 id TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 human_batch TEXT NOT NULL REFERENCES quality_batches(id), revision BIGINT NOT NULL,
 model TEXT NOT NULL, effort TEXT NOT NULL, rubric JSONB NOT NULL, manifest JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_review_tasks (
 run_id TEXT NOT NULL REFERENCES ai_review_runs(id), id TEXT NOT NULL,
 kind TEXT NOT NULL, split TEXT NOT NULL CHECK(split IN ('evaluation','train','development','challenge')),
 input JSONB NOT NULL, input_hash TEXT NOT NULL, weight DOUBLE PRECISION NOT NULL DEFAULT 1,
 PRIMARY KEY(run_id,id)
);
CREATE TABLE IF NOT EXISTS ai_assessments (
 run_id TEXT NOT NULL, task_id TEXT NOT NULL, pass TEXT NOT NULL DEFAULT 'primary',
 assessment JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(run_id,task_id,pass),
 FOREIGN KEY(run_id,task_id) REFERENCES ai_review_tasks(run_id,id)
);
CREATE TABLE IF NOT EXISTS classifier_versions (
 id TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 run_id TEXT NOT NULL REFERENCES ai_review_runs(id), artifact_hash TEXT NOT NULL,
 artifact JSONB NOT NULL, report JSONB NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS classifier_one_evaluation_per_run ON classifier_versions(run_id);
CREATE TABLE IF NOT EXISTS classifier_deployments (
 id BIGSERIAL PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 version TEXT REFERENCES classifier_versions(id), revision BIGINT NOT NULL,
 previous_version TEXT, action TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active_classifier (
 singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK(singleton),
 version TEXT REFERENCES classifier_versions(id)
);
INSERT INTO active_classifier(singleton,version) VALUES(TRUE,NULL) ON CONFLICT DO NOTHING;
