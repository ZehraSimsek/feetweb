import os
import re

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from .config import EXAMPLE_AVAILABLE, EXAMPLE_SEED, ROOT

MIGRATIONS = (
    ("001-base", "veritabani.sql", "foot_analysis.reports"),
    ("002-access", "deney-ve-yetki.sql", "foot_analysis.experiment_permissions"),
    ("003-app", "backend/migrations/001-uygulama.sql", "foot_analysis.app_sessions"),
    ("004-security", "backend/migrations/002-security.sql", "foot_analysis.auth_rate_windows"),
)


def unwrapped(path):
    content = (ROOT / path).read_text(encoding="utf-8-sig")
    return re.sub(r"^[ \t]*(?:BEGIN|COMMIT);[ \t]*$", "", content, flags=re.MULTILINE)


def configure_role(db, role, password=None):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", role):
        raise RuntimeError("Uygulama rolü adı geçersiz.")
    current = db.execute("""
        SELECT current_user = %s, EXISTS (
            SELECT 1 FROM pg_roles r WHERE r.rolname = %s AND (
                r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls OR r.rolreplication
                OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
            )
        ), EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)
    """, (role, role, role)).fetchone()
    if current[0] or current[1]:
        raise RuntimeError("Uygulama rolü yönetici yetkilerine sahip olamaz.")
    identifier = sql.Identifier(role)
    if not current[2]:
        if not password:
            raise RuntimeError("Uygulama rolü DBA tarafından oluşturulmalı.")
        verifier = db.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256").decode("ascii")
        db.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}")
                   .format(identifier, sql.Literal(verifier)))
    db.execute(sql.SQL("REVOKE ALL ON SCHEMA foot_analysis FROM {}").format(identifier))
    db.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA foot_analysis FROM {}").format(identifier))
    db.execute(sql.SQL("GRANT USAGE ON SCHEMA foot_analysis TO {}").format(identifier))
    db.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA foot_analysis TO {}").format(identifier))
    db.execute(sql.SQL("""
        GRANT SELECT ON app_users, auth_credentials, app_sessions, auth_rate_windows, cases, experiments,
            experiment_permissions, radiographs, analysis_runs, bone_masks, analysis_keypoints,
            angle_measurements, analysis_feedback, reports TO {}
    """).format(identifier))
    db.execute(sql.SQL("""
        GRANT INSERT ON app_users, auth_credentials, app_sessions, auth_rate_windows, cases, experiments,
            experiment_permissions, radiographs, analysis_runs, bone_masks, analysis_keypoints,
            angle_measurements, analysis_feedback, reports TO {}
    """).format(identifier))
    db.execute(sql.SQL("GRANT DELETE ON app_sessions, auth_rate_windows, experiment_permissions TO {}").format(identifier))
    db.execute(sql.SQL("GRANT UPDATE (password_hash) ON auth_credentials TO {}").format(identifier))
    db.execute(sql.SQL("GRANT UPDATE (attempts, expires_at) ON auth_rate_windows TO {}").format(identifier))
    db.execute(sql.SQL("""
        GRANT UPDATE (preprocess_status, preprocess_error, processing_started_at, processing_token)
        ON experiments TO {}
    """).format(identifier))
    db.execute(sql.SQL("""
        GRANT UPDATE (can_add_feedback, can_correct, can_create_report, can_download_dicom, can_download_results, updated_at)
        ON experiment_permissions TO {}
    """).format(identifier))
    db.execute(sql.SQL("GRANT EXECUTE ON FUNCTION experiment_access_for(bigint, bigint) TO {}").format(identifier))
    db.execute(sql.SQL("""
        GRANT EXECUTE ON FUNCTION set_experiment_access(bigint,bigint,bigint,boolean,boolean,boolean,boolean,boolean,boolean) TO {}
    """).format(identifier))


def migrate():
    admin = os.getenv("DATABASE_ADMIN_URL") or dotenv_values(ROOT / ".env").get("DATABASE_ADMIN_URL")
    runtime = os.getenv("DATABASE_URL")
    if not admin or not runtime:
        raise RuntimeError("Geçişler için DATABASE_ADMIN_URL ve ayrı DATABASE_URL gerekli.")
    runtime_config = conninfo_to_dict(runtime)
    with psycopg.connect(admin) as db:
        if runtime_config.get("dbname", runtime_config.get("user")) != db.info.dbname:
            raise RuntimeError("Geçiş ve uygulama rolleri aynı OrtoLab veritabanını kullanmalı.")
        db.execute("SELECT pg_advisory_xact_lock(153601162)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS public.ortolab_migrations (
                id text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())
        """)
        for migration, path, marker in MIGRATIONS:
            if db.execute("SELECT 1 FROM public.ortolab_migrations WHERE id = %s", (migration,)).fetchone():
                continue
            if not db.execute("SELECT to_regclass(%s)", (marker,)).fetchone()[0]:
                db.execute(unwrapped(path))
            db.execute("INSERT INTO public.ortolab_migrations (id) VALUES (%s)", (migration,))
        if EXAMPLE_AVAILABLE:
            db.execute(unwrapped(EXAMPLE_SEED))
        db.execute("SET LOCAL search_path TO pg_catalog, foot_analysis, pg_temp")
        configure_role(db, runtime_config["user"], runtime_config.get("password"))


if __name__ == "__main__":
    migrate()
    print("OrtoLab şeması ve sınırlı uygulama rolü hazır.")
