"""Rate limits and caps: one visitor can't keep the server busy for everyone."""
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.config import get_settings
from app.services import ratelimit
from app.services.ratelimit import RateLimit, ai_limit, audio_limit, upload_limit
from tests.test_api import upload
from tests.test_visitors import user_count


def request_from(ip: str) -> Request:
    return Request({"type": "http", "client": (ip, 1234), "headers": []})


def test_sliding_window(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: now[0])
    limit = RateLimit("tries", limit=2, per_seconds=60)

    limit.check(request_from("1.1.1.1"))
    limit.check(request_from("1.1.1.1"))
    with pytest.raises(HTTPException) as exc:
        limit.check(request_from("1.1.1.1"))  # 3rd within a minute
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "61"

    limit.check(request_from("2.2.2.2"))  # another IP has its own count

    now[0] += 61  # the first two are now outside the window
    limit.check(request_from("1.1.1.1"))


def test_too_many_uploads(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(upload_limit, "limit", 2)
    assert upload(client, sample_pdf).status_code == 201
    assert upload(client, sample_pdf).status_code == 201
    res = upload(client, sample_pdf)
    assert res.status_code == 429
    assert "Too many uploads" in res.json()["detail"]
    assert "retry-after" in res.headers


def test_a_refused_first_upload_makes_no_user(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(upload_limit, "limit", 0)
    assert upload(client, sample_pdf).status_code == 429
    assert user_count() == 0


def test_too_many_questions(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(ai_limit, "limit", 2)
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.post(f"/books/{book_id}/ask", json={"question": "Who?"}).status_code == 200
    assert client.post(f"/books/{book_id}/pages/1/quiz").status_code == 200
    # Quiz, ask and ask/stream share one limit.
    assert client.post(f"/books/{book_id}/ask/stream", json={"question": "Who?"}).status_code == 429


def test_only_new_audio_counts(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(audio_limit, "limit", 1)
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.get(f"/books/{book_id}/pages/1/audio").status_code == 200  # generated
    assert client.get(f"/books/{book_id}/pages/1/audio").status_code == 200  # cached: free
    assert client.get(f"/books/{book_id}/pages/2/audio").status_code == 429  # would be new


def test_library_size_cap(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_books_per_browser", 2)
    upload(client, sample_pdf)
    upload(client, sample_pdf)
    res = upload(client, sample_pdf)
    assert res.status_code == 403
    assert "library is full" in res.json()["detail"]


def test_page_cap(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_pages_per_book", 2)  # the sample has 3 pages
    res = upload(client, sample_pdf)
    assert res.status_code == 413
    assert user_count() == 0  # refused before the browser became a user
