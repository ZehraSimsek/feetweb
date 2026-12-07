BEGIN;
SET LOCAL search_path TO foot_analysis, pg_catalog;

CREATE TABLE auth_credentials (
    user_id bigint PRIMARY KEY REFERENCES app_users(id) ON DELETE CASCADE,
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL
);

CREATE TABLE app_sessions (
    token_hash text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

CREATE INDEX app_sessions_expiry_idx ON app_sessions(expires_at);

ALTER TABLE experiments
    DROP CONSTRAINT experiments_side_check,
    ALTER COLUMN dicom_storage_key DROP NOT NULL,
    ADD COLUMN is_example boolean NOT NULL DEFAULT false,
    ADD COLUMN source_filename text,
    ADD COLUMN processing_started_at timestamptz,
    ADD COLUMN processing_token uuid,
    ADD CONSTRAINT experiment_input_kind CHECK (
        (is_example AND side = 'unknown' AND dicom_storage_key IS NULL)
        OR (NOT is_example AND side IN ('left', 'right') AND dicom_storage_key IS NOT NULL)
    );

CREATE UNIQUE INDEX experiments_owner_example_idx ON experiments(owner_user_id) WHERE is_example;
CREATE INDEX experiments_pending_idx ON experiments(created_at) WHERE NOT is_example AND preprocess_status IN ('pending', 'processing');

ALTER TABLE analysis_runs ADD COLUMN annotation_strokes jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(annotation_strokes) = 'array');

COMMIT;
