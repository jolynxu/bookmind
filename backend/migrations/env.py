"""How Alembic connects: the same database URL and models as the app."""
from alembic import context
from sqlalchemy import create_engine, pool

import pgvector.sqlalchemy  # noqa: F401  (lets Alembic understand the vector column type)
from app import models  # noqa: F401  (registers the tables on Base)
from app.config import get_settings
from app.db import Base

target_metadata = Base.metadata


def run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


# init_db() passes its own connection; the command line makes one from the settings.
connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    engine = create_engine(get_settings().database_url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        run(conn)
