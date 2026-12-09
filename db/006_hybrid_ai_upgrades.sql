-- Additive upgrades for hybrid semantic search, policy-weighted whitespace,
-- human-in-the-loop org alias proposals, and Rust fetch manifests.
-- Frozen schema_v1.sql tables are left untouched.

CREATE TABLE IF NOT EXISTS record_embeddings (
  record_id UUID PRIMARY KEY REFERENCES records(id) ON DELETE CASCADE,
  model TEXT NOT NULL,
  dims INTEGER NOT NULL,
  embedding JSONB NOT NULL,
  umap_x DOUBLE PRECISION,
  umap_y DOUBLE PRECISION,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mineral_policy_weights (
  mineral_id TEXT PRIMARY KEY,
  import_reliance DOUBLE PRECISION NOT NULL DEFAULT 1.0,
  strategic_priority DOUBLE PRECISION NOT NULL DEFAULT 1.0,
  notes TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO mineral_policy_weights(mineral_id, import_reliance, strategic_priority, notes) VALUES
  ('LI',  1.00, 1.80, 'High import reliance; EV battery supply chain priority'),
  ('CO',  1.00, 1.70, 'High import reliance; cathode & superalloy priority'),
  ('REE', 0.90, 1.75, 'Critical magnet & defence permanent-magnet supply chain'),
  ('NI',  0.85, 1.50, 'Class-1 battery nickel & laterite refining gap'),
  ('GRA', 0.65, 1.35, 'Natural/spherical anode-grade graphite processing')
ON CONFLICT (mineral_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS org_alias_candidates (
  id BIGSERIAL PRIMARY KEY,
  raw_name TEXT NOT NULL,
  proposed_canonical TEXT NOT NULL,
  similarity DOUBLE PRECISION NOT NULL,
  anti_collision_note TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  reviewed_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (raw_name, proposed_canonical)
);

CREATE TABLE IF NOT EXISTS fetch_runs (
  id BIGSERIAL PRIMARY KEY,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  total_tasks INTEGER NOT NULL DEFAULT 0,
  fetched_200 INTEGER NOT NULL DEFAULT 0,
  cached_304 INTEGER NOT NULL DEFAULT 0,
  deduplicated_sha256 INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  elapsed_ms DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS fetch_artifacts (
  url TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  etag TEXT,
  last_modified TEXT,
  sha256 TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  file_path TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
