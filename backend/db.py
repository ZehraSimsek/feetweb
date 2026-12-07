import os
from contextlib import contextmanager

from psycopg import RawCursor
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

pool = None


def open_db():
    global pool
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL ayarlanmalı.")
    pool = ConnectionPool(
        dsn, open=False, min_size=1, max_size=8, timeout=5,
        kwargs={
            "autocommit": True, "cursor_factory": RawCursor, "row_factory": dict_row,
            "options": "-c search_path=pg_catalog,foot_analysis,pg_temp -c statement_timeout=5000 -c lock_timeout=2500",
        },
    )
    try:
        pool.open(wait=True, timeout=10)
        role = one("""
            SELECT r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls OR r.rolreplication
                OR has_schema_privilege(current_user, 'foot_analysis', 'CREATE')
                OR has_schema_privilege(current_user, 'public', 'CREATE')
                OR has_database_privilege(current_user, current_database(), 'CREATE')
                OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member = r.oid)
                OR EXISTS (
                    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='foot_analysis' AND c.relowner=r.oid
                ) AS privileged
            FROM pg_roles r WHERE r.rolname = current_user
        """)
        if not role or role["privileged"]:
            raise RuntimeError("API için DDL ve yönetici yetkisi olmayan ayrı PostgreSQL rolü kullan.")
    except BaseException:
        close_db()
        raise


def close_db():
    global pool
    if pool:
        pool.close()
        pool = None


@contextmanager
def connection(existing=None):
    if existing is not None:
        yield existing
    else:
        with pool.connection() as active:
            yield active


@contextmanager
def transaction():
    with connection() as conn, conn.transaction():
        yield conn


def all_rows(statement, params=None, conn=None):
    with connection(conn) as client:
        return client.execute(statement, params).fetchall()


def one(statement, params=None, conn=None):
    with connection(conn) as client:
        return client.execute(statement, params).fetchone()


def run(statement, params=None, conn=None):
    with connection(conn) as client:
        return client.execute(statement, params).rowcount
