-- Temel şema. Deney ve paylaşım akışı için ardından deney-ve-yetki.sql çalıştırılır.
BEGIN;

CREATE SCHEMA foot_analysis;
SET LOCAL search_path TO foot_analysis, pg_catalog;

CREATE TABLE patients (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    patient_code text NOT NULL UNIQUE CHECK (btrim(patient_code) <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cases (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_code text NOT NULL UNIQUE CHECK (btrim(case_code) <> ''),
    patient_id bigint REFERENCES patients(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE radiographs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id bigint NOT NULL REFERENCES cases(id),
    side text NOT NULL DEFAULT 'unknown' CHECK (side IN ('unknown', 'left', 'right')),
    storage_key text NOT NULL CHECK (btrim(storage_key) <> ''),
    original_storage_key text CHECK (btrim(original_storage_key) <> ''),
    mime_type text NOT NULL CHECK (btrim(mime_type) <> ''),
    width_px integer NOT NULL CHECK (width_px > 0),
    height_px integer NOT NULL CHECK (height_px > 0),
    captured_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

COMMENT ON COLUMN radiographs.storage_key IS
    'Görüntüleyicide kullanılan ve maske koordinatlarıyla aynı boyutlardaki dosyanın depolama anahtarı.';
COMMENT ON COLUMN radiographs.original_storage_key IS
    'Görünüm için dönüştürülmüş bir dosya kullanıldığında, varsa özgün yüklemenin depolama anahtarı.';

CREATE TABLE bones (
    code text PRIMARY KEY,
    name_tr text NOT NULL
);

CREATE TABLE keypoint_types (
    code text PRIMARY KEY,
    bone_code text NOT NULL REFERENCES bones(code),
    point_number smallint NOT NULL CHECK (point_number > 0),
    UNIQUE (bone_code, point_number)
);

CREATE TABLE angle_types (
    code text PRIMARY KEY,
    name_tr text NOT NULL
);

CREATE TABLE angle_keypoints (
    angle_code text NOT NULL REFERENCES angle_types(code),
    keypoint_code text NOT NULL REFERENCES keypoint_types(code),
    display_order smallint NOT NULL CHECK (display_order > 0),
    PRIMARY KEY (angle_code, keypoint_code),
    UNIQUE (angle_code, display_order)
);

CREATE TABLE analysis_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    radiograph_id bigint NOT NULL REFERENCES radiographs(id),
    parent_run_id bigint,
    source text NOT NULL CHECK (source IN ('reference', 'model', 'manual', 'calculated')),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    model_version text CHECK (btrim(model_version) <> ''),
    method_version text CHECK (btrim(method_version) <> ''),
    source_note text,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE (id, radiograph_id),
    FOREIGN KEY (parent_run_id, radiograph_id) REFERENCES analysis_runs(id, radiograph_id),
    CHECK (parent_run_id IS DISTINCT FROM id),
    CHECK (source <> 'model' OR model_version IS NOT NULL),
    CHECK ((status IN ('completed', 'failed')) = (finished_at IS NOT NULL)),
    CHECK (finished_at >= created_at)
);

COMMENT ON COLUMN analysis_runs.parent_run_id IS
    'Elle düzeltme veya yeniden hesaplama için kullanılan, aynı röntgene ait temel analiz.';

CREATE TABLE bone_masks (
    analysis_run_id bigint NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    bone_code text NOT NULL REFERENCES bones(code),
    storage_key text NOT NULL CHECK (btrim(storage_key) <> ''),
    PRIMARY KEY (analysis_run_id, bone_code)
);

CREATE TABLE analysis_keypoints (
    analysis_run_id bigint NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    keypoint_code text NOT NULL REFERENCES keypoint_types(code),
    x_px numeric(12,4),
    y_px numeric(12,4),
    confidence numeric(6,5) CHECK (confidence BETWEEN 0 AND 1),
    point_mask_storage_key text CHECK (btrim(point_mask_storage_key) <> ''),
    expanded_mask_storage_key text CHECK (btrim(expanded_mask_storage_key) <> ''),
    PRIMARY KEY (analysis_run_id, keypoint_code),
    CHECK ((x_px IS NULL) = (y_px IS NULL)),
    CHECK (x_px >= 0 AND x_px <> 'NaN'::numeric),
    CHECK (y_px >= 0 AND y_px <> 'NaN'::numeric),
    CHECK (x_px IS NOT NULL OR point_mask_storage_key IS NOT NULL OR expanded_mask_storage_key IS NOT NULL)
);

COMMENT ON TABLE analysis_keypoints IS
    'Piksel başlangıcı görüntünün sol üst köşesidir. Uygulama koordinatların görüntünün genişliği ve yüksekliği içinde kaldığını kontrol eder.';

CREATE TABLE angle_measurements (
    analysis_run_id bigint NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    angle_code text NOT NULL REFERENCES angle_types(code),
    value_deg numeric(9,4) NOT NULL CHECK (value_deg BETWEEN -180 AND 180),
    convention text NOT NULL CHECK (convention IN ('unspecified', 'signed', 'unsigned', 'acute', 'supplement_of_acute')),
    PRIMARY KEY (analysis_run_id, angle_code),
    CHECK (CASE convention
        WHEN 'acute' THEN value_deg BETWEEN 0 AND 90
        WHEN 'supplement_of_acute' THEN value_deg BETWEEN 90 AND 180
        WHEN 'unsigned' THEN value_deg BETWEEN 0 AND 180
        ELSE true
    END)
);

CREATE TABLE reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    radiograph_id bigint NOT NULL,
    analysis_run_id bigint NOT NULL,
    version_no integer NOT NULL CHECK (version_no > 0),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'finalized')),
    title text NOT NULL CHECK (btrim(title) <> ''),
    template_version text CHECK (btrim(template_version) <> ''),
    snapshot jsonb CHECK (jsonb_typeof(snapshot) = 'object'),
    pdf_storage_key text CHECK (btrim(pdf_storage_key) <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    finalized_at timestamptz,
    UNIQUE (radiograph_id, version_no),
    FOREIGN KEY (analysis_run_id, radiograph_id) REFERENCES analysis_runs(id, radiograph_id),
    CHECK ((status = 'finalized') = (finalized_at IS NOT NULL)),
    CHECK (status = 'draft' OR (snapshot IS NOT NULL AND template_version IS NOT NULL)),
    CHECK (pdf_storage_key IS NULL OR status = 'finalized'),
    CHECK (finalized_at >= created_at)
);

COMMENT ON COLUMN reports.snapshot IS
    'Rapor tamamlanırken kullanılan ölçümlerin, açı kurallarının, kaynak bilgilerinin ve rapor metninin uygulama tarafından kaydedilen kopyası.';

CREATE FUNCTION check_report_write() RETURNS trigger
LANGUAGE plpgsql
SET search_path TO pg_catalog, foot_analysis
AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.status = 'finalized' THEN
            IF (to_jsonb(NEW) - 'pdf_storage_key') IS DISTINCT FROM
                    (to_jsonb(OLD) - 'pdf_storage_key')
                OR (OLD.pdf_storage_key IS NOT NULL AND NEW.pdf_storage_key IS DISTINCT FROM OLD.pdf_storage_key)
            THEN
                RAISE EXCEPTION 'Tamamlanmış raporu değiştirmek için yeni bir sürüm oluşturun.'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END IF;
    END IF;

    IF NEW.status = 'finalized' THEN
        PERFORM id FROM analysis_runs
        WHERE id = NEW.analysis_run_id AND status = 'completed'
        FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Raporu tamamlamak için analizin tamamlanmış olması gerekir.'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER check_report_write
BEFORE INSERT OR UPDATE ON reports
FOR EACH ROW EXECUTE FUNCTION check_report_write();

CREATE INDEX cases_patient_idx ON cases(patient_id);
CREATE INDEX radiographs_case_idx ON radiographs(case_id);
CREATE INDEX analysis_runs_radiograph_idx ON analysis_runs(radiograph_id, created_at DESC, id DESC);
CREATE INDEX analysis_runs_parent_idx ON analysis_runs(parent_run_id);
CREATE INDEX reports_analysis_run_idx ON reports(analysis_run_id);

INSERT INTO bones (code, name_tr) VALUES
    ('talus', 'Talus'),
    ('calcaneus', 'Kalkaneus'),
    ('first_metatarsal', '1. metatars'),
    ('fifth_metatarsal', '5. metatars'),
    ('navicular', 'Naviküler kemik');

INSERT INTO keypoint_types (code, bone_code, point_number) VALUES
    ('pt1', 'talus', 1), ('pt2', 'talus', 2), ('pt3', 'talus', 3), ('pt4', 'talus', 4),
    ('pc1', 'calcaneus', 1), ('pc2', 'calcaneus', 2),
    ('pmo1', 'first_metatarsal', 1), ('pmo2', 'first_metatarsal', 2),
    ('pmo3', 'first_metatarsal', 3), ('pmo4', 'first_metatarsal', 4),
    ('pms1', 'fifth_metatarsal', 1), ('pms2', 'fifth_metatarsal', 2);

INSERT INTO angle_types (code, name_tr) VALUES
    ('CPA', 'Kalkaneal eğim açısı'),
    ('C5MA', 'Kalkaneus-beşinci metatars açısı'),
    ('LTCA', 'Lateral talokalkaneal açı'),
    ('T1MA', 'Talus-birinci metatars açısı');

INSERT INTO angle_keypoints (angle_code, keypoint_code, display_order) VALUES
    ('CPA', 'pc1', 1), ('CPA', 'pc2', 2), ('CPA', 'pms2', 3),
    ('C5MA', 'pc1', 1), ('C5MA', 'pc2', 2), ('C5MA', 'pms1', 3), ('C5MA', 'pms2', 4),
    ('LTCA', 'pt1', 1), ('LTCA', 'pt2', 2), ('LTCA', 'pt3', 3), ('LTCA', 'pt4', 4),
    ('LTCA', 'pc1', 5), ('LTCA', 'pc2', 6),
    ('T1MA', 'pt1', 1), ('T1MA', 'pt2', 2), ('T1MA', 'pt3', 3), ('T1MA', 'pt4', 4),
    ('T1MA', 'pmo1', 5), ('T1MA', 'pmo2', 6), ('T1MA', 'pmo3', 7), ('T1MA', 'pmo4', 8);

COMMIT;
