-- Deployment exceptions never change the immutable evaluation report.
ALTER TABLE classifier_deployments ADD COLUMN IF NOT EXISTS activation_mode TEXT NOT NULL DEFAULT 'standard';
ALTER TABLE classifier_deployments ADD COLUMN IF NOT EXISTS reason TEXT;
ALTER TABLE classifier_deployments ADD COLUMN IF NOT EXISTS failed_checks JSONB NOT NULL DEFAULT '[]';
ALTER TABLE classifier_deployments ADD COLUMN IF NOT EXISTS verification JSONB NOT NULL DEFAULT '{}';
