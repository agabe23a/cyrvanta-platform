"""SQLAlchemy 2.0 database engine, session management, and health probe."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Declarative base for all CYRVANTA ORM models."""


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine with pooling for PostgreSQL or WAL/FK for SQLite."""
    connect_args: dict[str, object] = {}
    kwargs: dict[str, object] = {"future": True, "pool_pre_ping": True}

    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if ":memory:" in database_url:
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20
        kwargs["pool_recycle"] = 1800
        kwargs["pool_timeout"] = 30

    engine = create_engine(database_url, connect_args=connect_args, **kwargs)
    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
            cursor = dbapi_conn.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                if ":memory:" not in database_url:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    return engine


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


def _ensure_append_only_audit_triggers(engine: Engine) -> None:
    """Install database-level append-only triggers on immutable audit tables (Foundation 10)."""
    dialect = engine.dialect.name
    immutable_tables = ("audit_hash_chain", "trade_audit_records", "security_audit_logs")
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    with engine.begin() as conn:
        if dialect == "sqlite":
            for tbl in immutable_tables:
                if tbl not in existing_tables:
                    continue
                conn.execute(
                    text(
                        f"""
                        CREATE TRIGGER IF NOT EXISTS trg_{tbl}_no_update
                        BEFORE UPDATE ON "{tbl}"
                        BEGIN
                            SELECT RAISE(ABORT, 'Audit table {tbl} is append-only: UPDATE forbidden.');
                        END;
                        """
                    )
                )
                conn.execute(
                    text(
                        f"""
                        CREATE TRIGGER IF NOT EXISTS trg_{tbl}_no_delete
                        BEFORE DELETE ON "{tbl}"
                        BEGIN
                            SELECT RAISE(ABORT, 'Audit table {tbl} is append-only: DELETE forbidden.');
                        END;
                        """
                    )
                )
        elif dialect == "postgresql":
            conn.execute(
                text(
                    """
                    CREATE OR REPLACE FUNCTION cyrvanta_prevent_audit_mutation()
                    RETURNS trigger AS $$
                    BEGIN
                        RAISE EXCEPTION 'Audit table % is append-only: % forbidden.', TG_TABLE_NAME, TG_OP;
                    END;
                    $$ LANGUAGE plpgsql;
                    """
                )
            )
            for tbl in immutable_tables:
                if tbl not in existing_tables:
                    continue
                conn.execute(
                    text(
                        f"""
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_trigger WHERE tgname = 'trg_{tbl}_append_only'
                            ) THEN
                                CREATE TRIGGER trg_{tbl}_append_only
                                BEFORE UPDATE OR DELETE ON "{tbl}"
                                FOR EACH ROW EXECUTE FUNCTION cyrvanta_prevent_audit_mutation();
                            END IF;
                        END $$;
                        """  # noqa: S608
                    )
                )


def init_database(engine: Engine) -> None:
    """Create schema tables, apply additive column upgrades, and install append-only audit triggers."""
    import backend.database.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_additive_columns(engine)
    _ensure_append_only_audit_triggers(engine)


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
