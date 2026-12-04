"""SQLAlchemy 2.0 database engine, session management, and health probe."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Declarative base for all CYRVANTA ORM models."""


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for PostgreSQL or SQLite."""
    connect_args: dict[str, object] = {}
    kwargs: dict[str, object] = {"future": True, "pool_pre_ping": True}

    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if ":memory:" in database_url:
            kwargs["poolclass"] = StaticPool

    return create_engine(database_url, connect_args=connect_args, **kwargs)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_additive_columns(engine: Engine) -> None:
    """Safely add missing additive columns on existing tables (zero-downtime local/upgrade safety)."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    dialect = engine.dialect.name

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name in existing_cols:
                continue
            col_type = col.type.compile(dialect=engine.dialect)
            default_clause = ""
            if col.default is not None and col.default.is_scalar:
                val = getattr(col.default, "arg", None)
                if isinstance(val, str):
                    safe_val = val.replace("'", "''")
                    default_clause = f" DEFAULT '{safe_val}'"
                elif isinstance(val, bool):
                    default_clause = (
                        f" DEFAULT {'1' if val else '0'}"
                        if dialect == "sqlite"
                        else f" DEFAULT {str(val).lower()}"
                    )
                elif isinstance(val, (int, float)):
                    default_clause = f" DEFAULT {val}"
            null_clause = "" if col.nullable else (" NOT NULL" if default_clause else "")
            ddl = (
                f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}{default_clause}{null_clause}'
            )
            with engine.begin() as conn:
                conn.execute(text(ddl))


def init_database(engine: Engine) -> None:
    """Create schema tables and apply idempotent additive column upgrades."""
    import backend.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_additive_columns(engine)


def check_database_health(engine: Engine) -> bool:
    """Verify live database connectivity."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def session_scope(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = factory()
    try:
        yield session
    finally:
        session.close()
