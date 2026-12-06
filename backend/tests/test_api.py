"""End-to-end API tests: upload -> process -> read -> listen -> ask."""
import json

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Book, Chunk, Page


def upload(client, data: bytes, name: str = "lighthouse.pdf", author: str | None = None):
    form = {} if author is None else {"author": author}
    return client.post("/books", files={"file": (name, data, "application/pdf")}, data=form)


def set_status(book_id: int, status: str, error: str | None = None) -> None:
    """Put a book into any state directly in the database, e.g. to fake a failure."""
    with SessionLocal() as db:
        book = db.get(Book, book_id)
        book.status, book.error = status, error
        db.commit()


def count_rows(model, book_id: int) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(model.book_id == book_id))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_processes_book(client, sample_pdf):
    res = upload(client, sample_pdf)
    assert res.status_code == 201
    book_id = res.json()["id"]

    book = client.get(f"/books/{book_id}").json()
    assert book["title"] == "lighthouse"
    assert book["status"] == "ready"
    assert book["page_count"] == 3
    assert book["pages_processed"] == 3


def test_upload_saves_author(client, sample_pdf):
    res = upload(client, sample_pdf, author="  Lewis Carroll  ")
    assert res.status_code == 201
    assert res.json()["author"] == "Lewis Carroll"  # surrounding spaces trimmed

    book = client.get(f"/books/{res.json()['id']}").json()
    assert book["author"] == "Lewis Carroll"  # really saved, not just echoed back


def test_author_is_optional(client, sample_pdf):
    assert upload(client, sample_pdf).json()["author"] is None
    assert upload(client, sample_pdf, author="   ").json()["author"] is None  # blank = no author


def test_rejects_non_pdf(client):
    res = upload(client, b"definitely not a pdf", "notes.pdf")
    assert res.status_code == 400


def test_list_and_delete(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    assert [b["id"] for b in client.get("/books").json()] == [book_id]

    assert client.delete(f"/books/{book_id}").status_code == 204
    assert client.get(f"/books/{book_id}").status_code == 404
    assert client.get("/books").json() == []


def test_reprocess_failed_book(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    set_status(book_id, "failed", "Something went wrong")

    res = client.post(f"/books/{book_id}/reprocess")
    assert res.status_code == 202
    assert res.json()["status"] == "queued"  # what the UI sees right after clicking Retry
    assert res.json()["error"] is None

    book = client.get(f"/books/{book_id}").json()  # after the (synchronous, in tests) worker ran
    assert book["status"] == "ready"
    assert book["error"] is None  # the old error message is cleared
    assert book["pages_processed"] == 3


def test_reprocess_does_not_duplicate_pages_or_chunks(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    pages, chunks = count_rows(Page, book_id), count_rows(Chunk, book_id)

    assert client.post(f"/books/{book_id}/reprocess").status_code == 202  # ready books are allowed too
    assert count_rows(Page, book_id) == pages == 3
    assert count_rows(Chunk, book_id) == chunks


def test_reprocess_rejects_book_in_progress(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    for status in ("queued", "processing"):
        set_status(book_id, status)
        assert client.post(f"/books/{book_id}/reprocess").status_code == 409
    assert client.post("/books/999/reprocess").status_code == 404


def test_a_bad_scan_with_nul_characters_uploads_and_gets_ocrd(client):
    from tests.conftest import make_garbled_scan

    # Before the fix: "PostgreSQL text fields cannot contain NUL (0x00) bytes".
    book = client.get(f"/books/{upload(client, make_garbled_scan(nul=True)).json()['id']}").json()
    assert book["status"] == "ready", book["error"]
    assert book["text_mode"] == "auto"
    page = client.get(f"/books/{book['id']}/pages/1").json()
    assert page["used_ocr"]  # the garbled text layer was replaced
    assert "\x00" not in page["text"] and "sailors" in page["text"].split()
    # ...and the PDF view gets the OCR'd words and where they are, to select them.
    assert "sailors" in [w[0] for line in page["ocr_layout"] for w in line["words"]]
    assert page["rotation"] == 0


def test_make_text_readable_ocrs_every_page_and_can_be_undone(client, sample_pdf, monkeypatch):
    from app.services import pdf

    ocr_calls = []
    real_ocr = pdf.ocr_lines
    monkeypatch.setattr(pdf, "ocr_lines", lambda page: ocr_calls.append(page.number) or real_ocr(page))

    book_id = upload(client, sample_pdf).json()["id"]
    assert ocr_calls == []  # good text: no OCR at upload ("auto")

    res = client.post(f"/books/{book_id}/reprocess", json={"text_mode": "ocr"})  # "Make text readable"
    assert res.status_code == 202 and res.json()["text_mode"] == "ocr"
    assert len(ocr_calls) == 3  # every page was OCR'd...
    assert client.get(f"/books/{book_id}").json()["status"] == "ready"

    client.post(f"/books/{book_id}/reprocess")  # Retry without a body keeps the mode
    assert client.get(f"/books/{book_id}").json()["text_mode"] == "ocr"

    ocr_calls.clear()
    assert client.post(f"/books/{book_id}/reprocess", json={"text_mode": "auto"}).json()["text_mode"] == "auto"  # undo
    assert ocr_calls == []

    assert client.post(f"/books/{book_id}/reprocess", json={"text_mode": "bogus"}).status_code == 422
    assert client.get(f"/books/{book_id}").json()["text_mode"] == "auto"


def test_get_page(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    page = client.get(f"/books/{book_id}/pages/2").json()
    assert page["number"] == 2
    assert "light the great lamp" in page["text"]
    assert page["rotation"] == 0 and page["ocr_layout"] is None  # not a scan
    assert client.get(f"/books/{book_id}/pages/99").status_code == 404


def test_audio_is_generated_once_then_cached(client, sample_pdf, monkeypatch):
    from app.services import ai

    calls = []
    original = ai.speak
    monkeypatch.setattr(ai, "speak", lambda t, v=None: calls.append(v) or original(t, v))

    book_id = upload(client, sample_pdf).json()["id"]
    first = client.get(f"/books/{book_id}/pages/1/audio")
    second = client.get(f"/books/{book_id}/pages/1/audio")

    assert first.status_code == 200
    assert first.headers["content-type"] == "audio/mpeg"
    assert first.content == second.content
    assert len(calls) == 1  # second request came from the cache


def test_each_voice_is_generated_once_and_cached_separately(client, sample_pdf, monkeypatch):
    from app.services import ai

    calls = []
    original = ai.speak
    monkeypatch.setattr(ai, "speak", lambda t, v=None: calls.append(v) or original(t, v))

    book_id = upload(client, sample_pdf).json()["id"]
    url = f"/books/{book_id}/pages/1/audio"
    default = client.get(url)
    ryan = client.get(url, params={"voice": "en_US-ryan-medium"})
    assert default.status_code == ryan.status_code == 200
    assert default.content != ryan.content  # a new voice must not get the old voice's cached audio

    # Both are cached now: switching back and forth generates nothing new.
    assert client.get(url, params={"voice": "en_US-ryan-medium"}).content == ryan.content
    assert client.get(url, params={"voice": "en_US-lessac-medium"}).content == default.content  # = the default
    assert calls == ["en_US-lessac-medium", "en_US-ryan-medium"]


def test_audio_cache_follows_the_page_text(client, sample_pdf):
    # If a page's text changes (say the database was reset and book ids got
    # reused), the old cached audio must not be played for the new text.
    book_id = upload(client, sample_pdf).json()["id"]
    url = f"/books/{book_id}/pages/1/audio"
    before = client.get(url).content
    with SessionLocal() as db:
        page = db.scalar(select(Page).where(Page.book_id == book_id, Page.number == 1))
        page.text = "Completely different words."
        db.commit()
    after = client.get(url).content
    assert after != before
    assert b"Completely different" in after


def test_headers_footers_and_footnotes_are_not_read_or_searched(client, monkeypatch):
    from app.services import ai
    from tests.conftest import make_printed_pdf

    spoken = []
    original = ai.speak
    monkeypatch.setattr(ai, "speak", lambda t, v=None: spoken.append(t) or original(t, v))

    book_id = upload(client, make_printed_pdf(3)).json()["id"]
    page = client.get(f"/books/{book_id}/pages/2").json()
    lines = page["text"].split("\n")
    assert [lines[i] for i in page["skip_lines"]] == ["The Protestant Reformation", "1 A footnote about the birds.", "18"]

    assert client.get(f"/books/{book_id}/pages/2/audio").status_code == 200
    assert "Body text of page bravo" in spoken[0]
    assert "Protestant" not in spoken[0] and "footnote" not in spoken[0] and "18" not in spoken[0]

    with SessionLocal() as db:
        chunk_text = " ".join(db.scalars(select(Chunk.text).where(Chunk.book_id == book_id)))
    assert "Body text of page alpha" in chunk_text
    assert "Protestant" not in chunk_text  # Q&A doesn't search page furniture


def test_a_page_with_only_furniture_has_nothing_to_read(client):
    from tests.conftest import make_printed_pdf

    book_id = upload(client, make_printed_pdf(4, empty=frozenset({4}))).json()["id"]
    page = client.get(f"/books/{book_id}/pages/4").json()
    assert page["text"].split("\n") == ["The Protestant Reformation", "20"]
    assert page["skip_lines"] == [0, 1]  # everything on it is furniture
    assert client.get(f"/books/{book_id}/pages/4/audio").status_code == 422


def test_unknown_voice_is_rejected_before_any_work(client, sample_pdf, monkeypatch):
    from app.services import ai

    calls = []
    monkeypatch.setattr(ai, "speak", lambda t, v=None: calls.append(v))
    book_id = upload(client, sample_pdf).json()["id"]
    for voice in ["nope", "../../etc/passwd", "en_US-lessac-medium/../../x"]:
        assert client.get(f"/books/{book_id}/pages/1/audio", params={"voice": voice}).status_code == 422
    assert calls == []


def test_voices_endpoint_lists_the_menu(client):
    body = client.get("/voices").json()
    assert body["default"] == "en_US-lessac-medium"
    assert {v["id"]: v["label"] for v in body["voices"]} == {
        "en_US-lessac-medium": "Lessac (US, female)",
        "en_US-ryan-medium": "Ryan (US, male)",
        "en_GB-alan-medium": "Alan (UK, male)",
        "en_GB-jenny_dioco-medium": "Jenny (UK, female)",
    }


def test_audio_supports_range_requests_so_browsers_can_seek(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    url = f"/books/{book_id}/pages/1/audio"
    full = client.get(url)
    assert full.headers["accept-ranges"] == "bytes"
    size = len(full.content)

    first5 = client.get(url, headers={"Range": "bytes=0-4"})
    assert first5.status_code == 206
    assert first5.content == full.content[:5]
    assert first5.headers["content-range"] == f"bytes 0-4/{size}"

    assert client.get(url, headers={"Range": "bytes=5-"}).content == full.content[5:]  # to the end
    assert client.get(url, headers={"Range": "bytes=-3"}).content == full.content[-3:]  # last 3 bytes
    assert client.get(url, headers={"Range": "bytes=0-99999"}).content == full.content  # end past the file
    assert client.get(url, headers={"Range": f"bytes={size}-"}).status_code == 416  # starts past the end


def test_original_pdf_is_served_with_range_support(client, sample_pdf):
    book_id = upload(client, sample_pdf, name="The Lighthouse.pdf").json()["id"]
    res = client.get(f"/books/{book_id}/file")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.content == sample_pdf  # byte-for-byte the file that was uploaded
    assert res.headers["content-disposition"] == "inline; filename*=UTF-8''The%20Lighthouse.pdf"

    first4 = client.get(f"/books/{book_id}/file", headers={"Range": "bytes=0-3"})
    assert first4.status_code == 206
    assert first4.content == b"%PDF"
    assert client.get("/books/999/file").status_code == 404


def test_cors_lets_the_frontend_read_range_headers(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    res = client.get(f"/books/{book_id}/file", headers={"Origin": "http://localhost:3000"})
    exposed = res.headers["access-control-expose-headers"].lower()
    assert "accept-ranges" in exposed
    assert "content-range" in exposed


def test_ask_returns_answer_with_relevant_citation(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    res = client.post(f"/books/{book_id}/ask", json={"question": "Which ship crashed against the rocks on the stormy night?"})
    assert res.status_code == 200
    body = res.json()
    # The fake LLM cites the top retrieved chunk; retrieval should rank page 3 first.
    assert body["citations"][0]["page"] == 3
    assert "ship" in body["citations"][0]["snippet"]


def read_events(res) -> list[tuple[str, dict]]:
    """Split a Server-Sent Events body into (event, data) pairs."""
    events = []
    for block in res.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_ask_stream_sends_the_answer_in_pieces_then_citations(client, sample_pdf):
    from tests.conftest import fake_answer

    book_id = upload(client, sample_pdf).json()["id"]
    res = client.post(f"/books/{book_id}/ask/stream", json={"question": "Which ship crashed against the rocks on the stormy night?"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    events = read_events(res)
    tokens = [data["text"] for name, data in events if name == "token"]
    assert len(tokens) > 1  # really streamed, not one big piece
    assert events[-1][0] == "done" and [name for name, _ in events].count("done") == 1
    # Same answer and citations as the non-streaming /ask.
    plain = client.post(f"/books/{book_id}/ask", json={"question": "Which ship crashed against the rocks on the stormy night?"}).json()
    assert "".join(tokens) == plain["answer"] == fake_answer("", "[p. 3]")
    assert events[-1][1]["citations"] == plain["citations"]
    assert events[-1][1]["citations"][0]["page"] == 3


def test_ask_stream_checks_happen_before_streaming(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.post(f"/books/{book_id}/ask/stream", json={"question": ""}).status_code == 422
    assert client.post("/books/999/ask/stream", json={"question": "hi"}).status_code == 404
    with SessionLocal() as db:
        db.get(Book, book_id).status = "processing"
        db.commit()
    res = client.post(f"/books/{book_id}/ask/stream", json={"question": "hi"})
    assert res.status_code == 409 and res.json()["detail"] == "Book is still processing"


def test_ask_stream_reports_an_llm_failure_inside_the_stream(client, sample_pdf, monkeypatch):
    from app.services import ai

    async def broken_stream(system_prompt, user_prompt):
        yield "The ship"
        raise ConnectionError("Ollama went away")

    monkeypatch.setattr(ai, "answer_stream", broken_stream)
    book_id = upload(client, sample_pdf).json()["id"]
    res = client.post(f"/books/{book_id}/ask/stream", json={"question": "Which ship?"})
    assert res.status_code == 200  # already sent before the failure
    assert read_events(res) == [
        ("token", {"text": "The ship"}),
        ("error", {"detail": "The language model stopped responding. Please try again."}),
    ]


def test_ask_validates_input(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.post(f"/books/{book_id}/ask", json={"question": ""}).status_code == 422
    assert client.post("/books/999/ask", json={"question": "hi"}).status_code == 404


def test_upload_fails_cleanly_when_queue_is_down(client, sample_pdf):
    from app.main import app
    from app.routers.books import get_enqueue

    def broken_queue(book_id: int) -> None:
        raise ConnectionError("redis is down")

    app.dependency_overrides[get_enqueue] = lambda: broken_queue
    res = upload(client, sample_pdf)
    assert res.status_code == 503
    [book] = client.get("/books").json()
    assert book["status"] == "failed"
