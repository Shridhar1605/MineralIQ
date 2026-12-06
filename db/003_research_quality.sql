-- Live research, evidence-based relationships and immutable quality review inputs.
CREATE TABLE IF NOT EXISTS feed_cursors (
 source_id TEXT NOT NULL, partition_key TEXT NOT NULL, state JSONB NOT NULL,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(source_id,partition_key)
);
CREATE TABLE IF NOT EXISTS record_relationships (
 from_id UUID NOT NULL REFERENCES records(id) ON DELETE CASCADE,
 to_id UUID NOT NULL REFERENCES records(id) ON DELETE CASCADE,
 relation TEXT NOT NULL, method TEXT NOT NULL, score DOUBLE PRECISION NOT NULL,
 evidence JSONB NOT NULL, input_revision BIGINT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(from_id,to_id,method), CHECK(from_id<>to_id)
);
CREATE INDEX IF NOT EXISTS relationship_target ON record_relationships(to_id);
CREATE TABLE IF NOT EXISTS quality_batches (
 id TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 revision BIGINT NOT NULL, seed TEXT NOT NULL, manifest JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS quality_tasks (
 id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES quality_batches(id),
 kind TEXT NOT NULL CHECK(kind IN ('classification','organisation','link')),
 input JSONB NOT NULL, prediction JSONB NOT NULL, stratum TEXT NOT NULL,
 weight DOUBLE PRECISION NOT NULL DEFAULT 1, double_review BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS quality_reviews (
 task_id TEXT NOT NULL REFERENCES quality_tasks(id), reviewer TEXT NOT NULL,
 labels JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(task_id,reviewer)
);
CREATE TABLE IF NOT EXISTS research_usage (
 source_id TEXT NOT NULL, day DATE NOT NULL, requests INT NOT NULL DEFAULT 0,
 bytes BIGINT NOT NULL DEFAULT 0, deferred_until TIMESTAMPTZ,
 PRIMARY KEY(source_id,day)
);
