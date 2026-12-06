"""Test setup.

- Uses a real Postgres + pgvector database (TEST_DATABASE_URL), because
  mocking the database hides real bugs. CI starts one as a service container.
- Replaces the OpenAI calls with fakes: tests must be free, fast, and work
  offline.
"""
import hashlib
import io
import json
import math
import os
import re
import tempfile

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://bookmind:bookmind@localhost:5432/bookmind_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["LOCAL_STORAGE_DIR"] = tempfile.mkdtemp(prefix="bookmind-test-")
os.environ["STORAGE_BACKEND"] = "local"
os.environ["EMBEDDING_DIM"] = "64"  # small vectors keep tests fast

import fitz  # noqa: E402
import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, text  # noqa: E402

from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.routers.books import get_enqueue  # noqa: E402
from app.services import ai  # noqa: E402
from app.services.processing import process_book  # noqa: E402

# ---------- fake AI ----------

def fake_embed(texts: list[str], batch_size: int = 100) -> list[list[float]]:
    """Bag-of-words hashing: texts that share words get similar vectors,
    so semantic search behaves sensibly in tests."""
    vectors = []
    for t in texts:
        v = [0.0] * 64
        for word in re.findall(r"[a-z]{4,}", t.lower()):
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        vectors.append([x / norm for x in v])
    return vectors


def fake_answer(system_prompt: str, user_prompt: str) -> str:
    first_page = re.search(r"\[p\. (\d+)\]", user_prompt).group(1)
    return f"Fake answer based on the book [p. {first_page}]."


async def fake_answer_stream(system_prompt: str, user_prompt: str):
    # The fake answer in several pieces, like a real model streaming words.
    answer = fake_answer(system_prompt, user_prompt)
    for i in range(0, len(answer), 6):
        yield answer[i : i + 6]


def fake_answer_json(system_prompt: str, user_prompt: str) -> str:
    """A well-formed 3-question quiz; individual tests swap in broken replies."""
    return json.dumps(
        {
            "questions": [
                {"question": f"Question {i}?", "choices": [f"right {i}", "wrong a", "wrong b", "wrong c"], "answer": 0}
                for i in (1, 2, 3)
            ]
        }
    )


def fake_speak(text: str, voice: str | None = None) -> bytes:
    # Different bytes per voice, so tests can tell which voice was used.
    return f"ID3-fake-mp3:{voice or 'default'}:".encode() + text[:20].encode()


@pytest.fixture(autouse=True)
def fake_ai(monkeypatch):
    monkeypatch.setattr(ai, "embed", fake_embed)
    monkeypatch.setattr(ai, "answer", fake_answer)
    monkeypatch.setattr(ai, "answer_stream", fake_answer_stream)
    monkeypatch.setattr(ai, "answer_json", fake_answer_json)
    monkeypatch.setattr(ai, "speak", fake_speak)


# ---------- database ----------

def reset_schema() -> None:
    """Drop every table, including Alembic's record of which migrations ran.

    Asks the database which tables exist instead of using the models, so it
    also drops tables that only older migrations made (e.g. user_sessions)."""
    with engine.begin() as conn:
        for table in inspect(conn).get_table_names():
            conn.execute(text(f'DROP TABLE IF EXISTS "{table}" CASCADE'))


@pytest.fixture(scope="session", autouse=True)
def database():
    # Build the test database with the real migrations, exactly as the app
    # does at startup, so the migrations themselves get tested too.
    reset_schema()
    init_db()
    yield
    reset_schema()


@pytest.fixture(autouse=True)
def fresh_storage(monkeypatch, tmp_path):
    """Each test gets an empty storage folder, just as it gets empty tables.
    Otherwise files saved by one test (e.g. cached audio) leak into the next."""
    from app.config import get_settings
    from app.services.storage import get_storage

    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    get_storage.cache_clear()  # it's cached too, and would keep the old folder
    yield
    get_settings.cache_clear()
    get_storage.cache_clear()


@pytest.fixture(autouse=True)
def reset_rate_limits():
    from app.services.ratelimit import ALL

    for limit in ALL:
        limit.reset()  # each test starts with a clean count


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE users, devices, books, pages, chunks, annotations RESTART IDENTITY CASCADE"
        ))


# ---------- API client ----------

@pytest.fixture
def make_client():
    """Makes API clients. Each one is like a separate browser: it keeps its
    own cookies, so it becomes its own user on its first upload.
    Processing runs synchronously instead of via Celery/Redis."""

    def run_now(book_id: int) -> None:
        with SessionLocal() as db:
            process_book(db, book_id)

    app.dependency_overrides[get_enqueue] = lambda: run_now
    clients = []

    def make() -> TestClient:
        c = TestClient(app)
        c.__enter__()  # runs the app's startup, like `with TestClient(app) as c`
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


@pytest.fixture
def client(make_client):
    """One browser: most tests just need *a* user."""
    return make_client()


# ---------- sample PDFs ----------

def make_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for body in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 550, 800), body, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet"]


def make_printed_pdf(n_pages: int, empty: frozenset[int] = frozenset()) -> bytes:
    """Pages laid out like a printed book: a small running head at the top,
    body text with a tiny superscript footnote marker, a small footnote at the
    bottom and a page number. Page numbers in `empty` have only the head and
    the page number."""
    doc = fitz.open()
    for n in range(n_pages):
        page = doc.new_page()  # 595 x 842 pt
        page.insert_text((50, 30), "The Protestant Reformation", fontsize=8)
        y = 100
        body_lines = 0 if n + 1 in empty else 8
        for i in range(body_lines):
            # Whole words, not lone letters ("page b"): lone letters look like
            # a broken text layer and would make the test book get OCR'd.
            words = f"page {NAMES[n]} line {NAMES[i]}"
            page.insert_text((50, y), f"Body text of {words} with plenty of ordinary words in it.", fontsize=11)
            y += 16
        if body_lines:
            x = 50 + fitz.get_text_length("the birds", fontsize=11)
            page.insert_text((50, y), "the birds", fontsize=11)
            page.insert_text((x, y - 4), "1", fontsize=6)  # superscript marker
            page.insert_text((x + 4, y), " flew away over the hill.", fontsize=11)
            page.insert_text((50, 760), "1 A footnote about the birds.", fontsize=8)
        page.insert_text((290, 820), str(17 + n), fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


SHIPWRECK = [
    "The ship crashed against the rocks on a stormy night,",
    "and the sailors swam to the shore before the morning came.",
    "Nobody in the village had ever seen such a terrible storm,",
    "so they gathered on the beach to watch the waves roll in.",
]


def make_garbled_scan(nul: bool = False) -> bytes:
    """A scanned page (a picture of clear text) with a bad hidden text layer
    on top, like a scan someone ran poor OCR on: letters spaced apart
    ("T h e  s h i p"), and optionally a NUL used as a hyphen."""
    src = fitz.open()
    for i, line in enumerate(SHIPWRECK):
        (src[0] if i else src.new_page()).insert_text((50, 100 + 30 * i), line, fontsize=16)
    pix = src[0].get_pixmap(dpi=150)
    src.close()

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    for i, line in enumerate(SHIPWRECK):  # render_mode=3: invisible text
        page.insert_text((50, 100 + 30 * i), " ".join(line.replace(" ", "  ")), fontsize=16, render_mode=3)
    if nul:
        page.insert_text((50, 300), "medi\x00", fontsize=16, render_mode=3)
        page.insert_text((50, 330), "eval history", fontsize=16, render_mode=3)
    data = doc.tobytes()
    doc.close()
    return data


def make_sideways_scan() -> bytes:
    """A scanned page placed sideways (turned 90 degrees), like some scans of
    two-page spreads. Enough text for Tesseract to tell the orientation."""
    src = fitz.open()
    page = src.new_page()
    for i in range(12):
        page.insert_text((50, 80 + 28 * i), SHIPWRECK[i % 4], fontsize=15)
    png = src[0].get_pixmap(dpi=150).tobytes("png")
    src.close()
    sideways = io.BytesIO()
    Image.open(io.BytesIO(png)).rotate(90, expand=True).save(sideways, format="PNG")

    doc = fitz.open()
    doc.new_page().insert_image(fitz.Rect(0, 0, 595, 842), stream=sideways.getvalue(), keep_proportion=True)
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf(line: str) -> bytes:
    """A PDF whose only page is an *image* of text, like a scanned book."""
    src = fitz.open()
    src.new_page().insert_text((50, 100), line, fontsize=28)
    pix = src[0].get_pixmap(dpi=150)
    src.close()

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def sample_pdf() -> bytes:
    return make_pdf(
        [
            "Chapter One. The lighthouse keeper lived alone on the rocky island.",
            "Chapter Two. Every evening she climbed the stairs to light the great lamp.",
            "Chapter Three. One stormy night a ship crashed against the rocks.",
        ]
    )
