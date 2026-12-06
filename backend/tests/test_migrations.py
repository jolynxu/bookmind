"""The Alembic migrations must build exactly the schema the models describe."""
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.db import ALEMBIC_INI, Base, engine, init_db
from tests.conftest import reset_schema


def test_models_and_migrations_agree():
    # If someone changes models.py but forgets to write a migration, the real
    # database would be missing the change. This catches it.
    with engine.connect() as conn:
        differences = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert differences == []


def test_a_database_from_before_migrations_is_adopted():
    # Simulate a database made by the old create_all(): baseline tables, but
    # no alembic_version table.
    reset_schema()
    config = Config(str(ALEMBIC_INI))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "0001")
        conn.execute(text("DROP TABLE alembic_version"))

    init_db()  # must stamp it as 0001 and run only the newer migrations

    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert version == ScriptDirectory.from_config(config).get_current_head()  # the newest migration
    assert "skip_lines" in {c["name"] for c in inspect(engine).get_columns("pages")}  # from 0002
    assert {"rotation", "ocr_layout"} <= {c["name"] for c in inspect(engine).get_columns("pages")}  # from 0004
    assert "text_mode" in {c["name"] for c in inspect(engine).get_columns("books")}  # from 0003


def test_moving_to_cookie_users_keeps_existing_books():
    # A database from when users had an email and password (migration 0005).
    reset_schema()
    config = Config(str(ALEMBIC_INI))
    try:
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "0005")
            conn.execute(text("INSERT INTO users (id, email, password_hash) VALUES (1, 'ann@example.com', 'x')"))
            conn.execute(text(
                "INSERT INTO books (title, storage_key, owner_id, status, page_count, pages_processed)"
                " VALUES ('Alice', 'books/a.pdf', 1, 'ready', 1, 1)"
            ))

        init_db()  # runs 0006 and later

        with engine.connect() as conn:
            owner = conn.execute(text("SELECT owner_id FROM books WHERE title = 'Alice'")).scalar()
            token_hash = conn.execute(text("SELECT token_hash FROM devices WHERE user_id = 1")).scalar()
        assert owner == 1  # the book is still there, still owned by the same user
        assert len(token_hash) == 64  # a random value no browser holds
        assert "email" not in {c["name"] for c in inspect(engine).get_columns("users")}
    finally:
        reset_schema()
        init_db()  # leave a fresh database for the other tests


def test_existing_browsers_keep_their_library_when_devices_arrive():
    # A database from before devices (migration 0006): the cookie hash was on users.
    reset_schema()
    config = Config(str(ALEMBIC_INI))
    try:
        with engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "0006")
            conn.execute(text("INSERT INTO users (id, token_hash) VALUES (7, :h)"), {"h": "a" * 64})

        init_db()  # runs 0007

        with engine.connect() as conn:
            devices = conn.execute(text("SELECT user_id, token_hash FROM devices")).all()
        assert devices == [(7, "a" * 64)]  # same cookie, same library
    finally:
        reset_schema()
        init_db()
