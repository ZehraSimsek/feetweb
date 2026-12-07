BEGIN;
SET LOCAL search_path TO pg_catalog, foot_analysis, pg_temp;

CREATE TABLE foot_analysis.auth_rate_windows (
    bucket text PRIMARY KEY,
    attempts integer NOT NULL CHECK (attempts > 0),
    expires_at timestamptz NOT NULL
);

CREATE INDEX auth_rate_windows_expiry_idx ON foot_analysis.auth_rate_windows(expires_at);

ALTER FUNCTION foot_analysis.check_report_write() SECURITY DEFINER;
ALTER FUNCTION foot_analysis.check_report_write() SET search_path TO pg_catalog, foot_analysis, pg_temp;
ALTER FUNCTION foot_analysis.experiment_access_for(bigint, bigint) SET search_path TO pg_catalog, foot_analysis, pg_temp;
ALTER FUNCTION foot_analysis.set_experiment_access(bigint, bigint, bigint, boolean, boolean, boolean, boolean, boolean, boolean)
    SET search_path TO pg_catalog, foot_analysis, pg_temp;

REVOKE ALL ON SCHEMA foot_analysis FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA foot_analysis FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA foot_analysis FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA foot_analysis FROM PUBLIC;
COMMIT;
