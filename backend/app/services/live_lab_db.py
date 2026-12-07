"""
Isolated PostgreSQL schema (`live_lab`) management for Stage S8 Live Lab.

Uses the exact same SQLAlchemy models as production (`Issue`, `Report`, etc.),
cloning tables into schema `live_lab` and binding connections with persistent
`SET search_path TO live_lab, public`. As a result:
  - Zero production tables (`public.*`), queries, or endpoints are touched.
  - Real PostGIS `ST_DWithin` / `ST_Contains`, `link_or_create_issue`, and
    `compute_priority_score` run directly inside `live_lab`.
  - Reset truncates only `live_lab` mutable tables cleanly.
"""

import threading
from typing import Optional
import sqlalchemy as sa
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
import backend.app.db.session as db_session
from backend.app.db.session import Base
import backend.app.db.models  # noqa: F401  Ensure all models are registered on Base.metadata

LIVE_LAB_SCHEMA = "live_lab"

_REFERENCE_TABLES = (
    "departments",
    "categories",
    "zones",
    "responsibility_rules",
    "users",
)
_MUTABLE_TABLES = (
    "attachments",
    "feedback",
    "audit_logs",
    "ml_predictions",
    "reports",
    "issues",
)

_lock = threading.Lock()
_cached_url: Optional[str] = None
_live_lab_engine: Optional[Engine] = None
_LiveLabSessionLocal: Optional[sessionmaker] = None
_schema_initialized_for_url: Optional[str] = None


def _get_engine_and_sessionmaker() -> tuple[Engine, sessionmaker]:
    """
    Lazily creates an isolated Engine tracking `db_session.engine.url` so both
    live Docker Postgres (`urban_infra`) and pytest (`urban_infra_test`) stay cleanly isolated.
    """
    global _cached_url, _live_lab_engine, _LiveLabSessionLocal, _schema_initialized_for_url
    active_url = str(db_session.engine.url)
    with _lock:
        if _live_lab_engine is None or _cached_url != active_url:
            if _live_lab_engine is not None:
                _live_lab_engine.dispose()
            eng = create_engine(
                db_session.engine.url,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10,
                connect_args={"options": f"-c search_path={LIVE_LAB_SCHEMA},public,extensions"},
            )

            @event.listens_for(eng, "connect")
            def _set_live_lab_search_path(dbapi_conn, _connection_record):
                cur = dbapi_conn.cursor()
                cur.execute(f"SET search_path TO {LIVE_LAB_SCHEMA}, public, extensions")
                cur.close()
                dbapi_conn.commit()

            _live_lab_engine = eng
            _LiveLabSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=eng)
            _cached_url = active_url
            _schema_initialized_for_url = None
        return _live_lab_engine, _LiveLabSessionLocal  # type: ignore[return-value]


def ensure_live_lab_schema() -> None:
    """Idempotently creates `live_lab` schema, clones tables from Base.metadata, and syncs reference data."""
    global _schema_initialized_for_url
    eng, _ = _get_engine_and_sessionmaker()
    active_url = str(eng.url)
    if _schema_initialized_for_url == active_url:
        return

    with _lock:
        if _schema_initialized_for_url == active_url:
            return
        # Ensure schema exists via primary public connection
        with db_session.engine.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {LIVE_LAB_SCHEMA}"))

        live_meta = sa.MetaData(schema=LIVE_LAB_SCHEMA)
        for tbl in Base.metadata.tables.values():
            tbl.to_metadata(live_meta, schema=LIVE_LAB_SCHEMA)
        live_meta.create_all(bind=eng, checkfirst=True)

        # Sync immutable reference tables from `public` into `live_lab` idempotently
        with eng.begin() as conn:
            for ref_tbl in _REFERENCE_TABLES:
                conn.execute(
                    text(
                        f"INSERT INTO {LIVE_LAB_SCHEMA}.{ref_tbl} "
                        f"SELECT * FROM public.{ref_tbl} ON CONFLICT DO NOTHING"
                    )
                )
        _schema_initialized_for_url = active_url


def open_live_lab_session() -> Session:
    """Opens a SQLAlchemy Session bound strictly to schema `live_lab` (falls back to `public` only for PostGIS)."""
    ensure_live_lab_schema()
    _, session_factory = _get_engine_and_sessionmaker()
    return session_factory()


def reset_live_lab_tables() -> None:
    """Atomically wipes ONLY Live Lab mutable tables without touching `public.*` data."""
    ensure_live_lab_schema()
    eng, _ = _get_engine_and_sessionmaker()
    tbl_list = ", ".join(f"{LIVE_LAB_SCHEMA}.{t}" for t in _MUTABLE_TABLES)
    with eng.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {tbl_list} CASCADE"))
