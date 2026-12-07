-- veritabani.sql üzerine eklenir. Önceden kaydedilmiş JPEG vakaları ve analizleri korunur.
BEGIN;
SET LOCAL search_path TO foot_analysis, pg_catalog;

CREATE TABLE app_users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    auth_issuer text NOT NULL CHECK (btrim(auth_issuer) <> ''),
    auth_subject text NOT NULL CHECK (btrim(auth_subject) <> ''),
    display_name text,
    email text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (auth_issuer, auth_subject)
);

CREATE TABLE experiments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_user_id bigint NOT NULL REFERENCES app_users(id),
    case_id bigint NOT NULL REFERENCES cases(id),
    title text NOT NULL DEFAULT 'Yeni deney' CHECK (btrim(title) <> ''),
    side text NOT NULL CHECK (side IN ('left', 'right')),
    dicom_storage_key text NOT NULL UNIQUE CHECK (btrim(dicom_storage_key) <> ''),
    preprocess_status text NOT NULL DEFAULT 'pending'
        CHECK (preprocess_status IN ('pending', 'processing', 'ready', 'failed')),
    preprocess_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, owner_user_id),
    UNIQUE (id, case_id, side)
);

ALTER TABLE radiographs
    ADD COLUMN experiment_id bigint UNIQUE,
    ADD COLUMN dicom_frame_index integer CHECK (dicom_frame_index >= 0),
    ADD CONSTRAINT radiographs_experiment_fk
        FOREIGN KEY (experiment_id, case_id, side) REFERENCES experiments(id, case_id, side);

COMMENT ON COLUMN radiographs.dicom_frame_index IS
    'Modele ve React önizlemesine verilen görüntünün özgün DICOM içindeki sıfır tabanlı kare numarası.';

CREATE TABLE experiment_permissions (
    experiment_id bigint NOT NULL,
    user_id bigint NOT NULL REFERENCES app_users(id),
    granted_by_user_id bigint NOT NULL,
    can_add_feedback boolean NOT NULL DEFAULT false,
    can_correct boolean NOT NULL DEFAULT false,
    can_create_report boolean NOT NULL DEFAULT false,
    can_download_dicom boolean NOT NULL DEFAULT false,
    can_download_results boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (experiment_id, user_id),
    FOREIGN KEY (experiment_id, granted_by_user_id) REFERENCES experiments(id, owner_user_id) ON DELETE CASCADE,
    CHECK (user_id <> granted_by_user_id)
);

COMMENT ON TABLE experiment_permissions IS
    'Bir satır deneyin görüntülenmesine izin verir. Ek işlemleri deney sahibi ayrı ayrı açar.';

ALTER TABLE analysis_runs
    ADD COLUMN author_user_id bigint REFERENCES app_users(id),
    ADD CONSTRAINT authored_manual_run_has_parent
        CHECK (source <> 'manual' OR author_user_id IS NULL OR parent_run_id IS NOT NULL);

ALTER TABLE reports
    ADD COLUMN author_user_id bigint REFERENCES app_users(id);

CREATE TABLE analysis_feedback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analysis_run_id bigint NOT NULL REFERENCES analysis_runs(id),
    author_user_id bigint NOT NULL REFERENCES app_users(id),
    message text NOT NULL CHECK (btrim(message) <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX experiments_owner_idx ON experiments(owner_user_id, created_at DESC);
CREATE INDEX experiments_case_idx ON experiments(case_id);
CREATE INDEX experiment_permissions_user_idx ON experiment_permissions(user_id, experiment_id);
CREATE INDEX analysis_runs_author_idx ON analysis_runs(author_user_id);
CREATE INDEX reports_author_idx ON reports(author_user_id);
CREATE INDEX analysis_feedback_run_idx ON analysis_feedback(analysis_run_id, created_at);
CREATE INDEX analysis_feedback_author_idx ON analysis_feedback(author_user_id);

-- API, actor_user_id değerini doğrulanmış oturumdan ve app_users eşlemesinden alır.
-- İkinci argüman boşsa deney listesi, doluysa tek deney için erişim döner.
-- Sonuç satırı görüntüleme iznini temsil eder.
CREATE FUNCTION experiment_access_for(actor_user_id bigint, target_experiment_id bigint DEFAULT NULL)
RETURNS TABLE (
    experiment_id bigint,
    can_manage_sharing boolean,
    can_add_feedback boolean,
    can_correct boolean,
    can_create_report boolean,
    can_download_dicom boolean,
    can_download_results boolean
)
LANGUAGE sql STABLE
SET search_path TO pg_catalog, foot_analysis
AS $$
    SELECT e.id,
           e.owner_user_id = actor_user_id,
           e.owner_user_id = actor_user_id OR coalesce(p.can_add_feedback, false),
           e.owner_user_id = actor_user_id OR coalesce(p.can_correct, false),
           e.owner_user_id = actor_user_id OR coalesce(p.can_create_report, false),
           e.owner_user_id = actor_user_id OR coalesce(p.can_download_dicom, false),
           e.owner_user_id = actor_user_id OR coalesce(p.can_download_results, false)
    FROM experiments AS e
    LEFT JOIN experiment_permissions AS p ON p.experiment_id = e.id AND p.user_id = actor_user_id
    WHERE (target_experiment_id IS NULL OR e.id = target_experiment_id)
      AND (e.owner_user_id = actor_user_id OR p.user_id IS NOT NULL);
$$;

CREATE FUNCTION set_experiment_access(
    actor_user_id bigint,
    target_experiment_id bigint,
    target_user_id bigint,
    allow_view boolean,
    allow_feedback boolean DEFAULT false,
    allow_correction boolean DEFAULT false,
    allow_report boolean DEFAULT false,
    allow_dicom_download boolean DEFAULT false,
    allow_result_download boolean DEFAULT false
)
RETURNS void
LANGUAGE plpgsql
SET search_path TO pg_catalog, foot_analysis
AS $$
BEGIN
    PERFORM id FROM experiments
    WHERE id = target_experiment_id AND owner_user_id = actor_user_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Paylaşım izinlerini deney sahibi düzenleyebilir.'
            USING ERRCODE = '42501';
    END IF;

    IF allow_view IS NULL THEN
        RAISE EXCEPTION 'Görüntüleme izninin açık veya kapalı olduğu belirtilmelidir.'
            USING ERRCODE = '22004';
    END IF;

    IF allow_view THEN
        INSERT INTO experiment_permissions (
            experiment_id, user_id, granted_by_user_id, can_add_feedback, can_correct,
            can_create_report, can_download_dicom, can_download_results
        )
        VALUES (
            target_experiment_id, target_user_id, actor_user_id, allow_feedback, allow_correction,
            allow_report, allow_dicom_download, allow_result_download
        )
        ON CONFLICT (experiment_id, user_id) DO UPDATE SET
            can_add_feedback = EXCLUDED.can_add_feedback,
            can_correct = EXCLUDED.can_correct,
            can_create_report = EXCLUDED.can_create_report,
            can_download_dicom = EXCLUDED.can_download_dicom,
            can_download_results = EXCLUDED.can_download_results,
            updated_at = now();
    ELSE
        DELETE FROM experiment_permissions
        WHERE experiment_id = target_experiment_id AND user_id = target_user_id;
    END IF;
END;
$$;

REVOKE EXECUTE ON FUNCTION experiment_access_for(bigint, bigint) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION set_experiment_access(bigint, bigint, bigint, boolean, boolean, boolean, boolean, boolean, boolean) FROM PUBLIC;

COMMIT;
