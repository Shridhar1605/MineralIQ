-- Additive migration: v1 remains usable by the original fixture gates.
ALTER TABLE records ADD COLUMN IF NOT EXISTS public_id TEXT;
ALTER TABLE records ADD COLUMN IF NOT EXISTS identity_key TEXT;
ALTER TABLE records ADD COLUMN IF NOT EXISTS payload JSONB NOT NULL DEFAULT '{}';
CREATE UNIQUE INDEX IF NOT EXISTS records_public_id ON records(public_id);
CREATE UNIQUE INDEX IF NOT EXISTS records_identity ON records(identity_key);
CREATE TABLE IF NOT EXISTS record_aliases (
  alias TEXT PRIMARY KEY, record_id UUID NOT NULL REFERENCES records(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS source_observations (
  source_id TEXT NOT NULL REFERENCES sources(id), source_url TEXT NOT NULL,
  record_id UUID NOT NULL REFERENCES records(id) ON DELETE CASCADE,
  publication_id TEXT, fetched_at TIMESTAMPTZ NOT NULL,
  payload JSONB NOT NULL, raw_payload TEXT, content_hash TEXT NOT NULL,
  PRIMARY KEY(source_id, source_url)
);
CREATE INDEX IF NOT EXISTS observations_record ON source_observations(record_id);
CREATE TABLE IF NOT EXISTS publication_identifiers (
  identifier TEXT PRIMARY KEY, record_id UUID NOT NULL REFERENCES records(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS feed_revision (
  singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK(singleton), revision BIGINT NOT NULL DEFAULT 0
);
INSERT INTO feed_revision(singleton) VALUES(TRUE) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS ingestion_runs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(), source_id TEXT NOT NULL,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(), finished_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'running', details JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ingestion_source_time ON ingestion_runs(source_id, started_at DESC);
CREATE TABLE IF NOT EXISTS ingestion_checkpoints (
  source_id TEXT NOT NULL, partition_key TEXT NOT NULL, completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  metadata JSONB NOT NULL DEFAULT '{}', PRIMARY KEY(source_id, partition_key)
);
CREATE TABLE IF NOT EXISTS ops_usage (
  week_start DATE PRIMARY KEY, bytes_used BIGINT NOT NULL DEFAULT 0,
  server_bytes BIGINT NOT NULL DEFAULT 0, deferred_until TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS alert_subscriptions (
  id TEXT PRIMARY KEY, criteria JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS alert_seen (
  sub_id TEXT REFERENCES alert_subscriptions(id) ON DELETE CASCADE,
  record_id UUID REFERENCES records(id) ON DELETE CASCADE,
  PRIMARY KEY(sub_id, record_id)
);
CREATE TABLE IF NOT EXISTS alert_events (
  id BIGSERIAL PRIMARY KEY, sub_id TEXT NOT NULL REFERENCES alert_subscriptions(id),
  record_id UUID NOT NULL REFERENCES records(id), title TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(sub_id, record_id)
);
