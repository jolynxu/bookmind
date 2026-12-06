"""Database engine + session handling (SQLAlchemy 2.0, synchronous)."""
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
BASELINE = "0001"  # the first migration: the schema create_all() used to make


def init_db() -> None:
    """Bring the database schema up to date by running Alembic migrations.

    Runs when the API starts (not in the worker, so two processes never
    migrate at once). A database created before migrations existed already has
    the baseline tables but no alembic_version table: it's "stamped" as being
    at the baseline, and only the newer migrations run on it."""
    from alembic import command
    from alembic.config import Config

    config = Config(str(ALEMBIC_INI))
    with engine.begin() as conn:
        config.attributes["connection"] = conn  # migrations/env.py uses this connection
        tables = inspect(conn)
        if tables.has_table("books") and not tables.has_table("alembic_version"):
            command.stamp(config, BASELINE)
        command.upgrade(config, "head")


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
