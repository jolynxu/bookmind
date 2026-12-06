"""Each browser is a user, known by a cookie, and sees only its own books."""
import hashlib

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Book, Device, User
from app.services.visitors import COOKIE_NAME
from tests.test_api import upload


def user_count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(User))


def test_looking_around_does_not_make_a_user(client):
    assert client.get("/books").json() == []
    assert COOKIE_NAME not in client.cookies
    assert user_count() == 0


def test_first_upload_gives_the_browser_a_cookie(client, sample_pdf):
    res = upload(client, sample_pdf)
    assert res.status_code == 201
    cookie = res.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert user_count() == 1

    # The second upload reuses the same user: no new cookie, no new user.
    second = upload(client, sample_pdf)
    assert "set-cookie" not in second.headers
    assert user_count() == 1
    assert len(client.get("/books").json()) == 2


def test_only_a_hash_of_the_token_is_stored(client, sample_pdf):
    upload(client, sample_pdf)
    token = client.cookies[COOKIE_NAME]
    with SessionLocal() as db:
        device = db.scalar(select(Device))
    assert device.token_hash != token
    assert device.token_hash == hashlib.sha256(token.encode()).hexdigest()


def test_a_made_up_cookie_is_a_new_browser(client, sample_pdf):
    client.cookies.set(COOKIE_NAME, "guess")
    assert client.get("/books").json() == []
    res = upload(client, sample_pdf)
    # The server doesn't accept "guess" as an identity: it hands out a real token.
    new_cookie = res.headers["set-cookie"].split(";")[0]
    assert new_cookie.startswith(f"{COOKIE_NAME}=") and new_cookie != f"{COOKIE_NAME}=guess"
    assert user_count() == 1


def test_browsers_only_see_their_own_books(make_client, sample_pdf):
    ann = make_client()
    book_id = upload(ann, sample_pdf).json()["id"]
    note = ann.post(f"/books/{book_id}/annotations", json={"page_number": 1, "quote": "light"}).json()

    bob = make_client()
    upload(bob, sample_pdf)  # Bob has his own cookie and book
    stranger = make_client()  # no cookie at all

    assert [b["id"] for b in ann.get("/books").json()] == [book_id]
    assert book_id not in [b["id"] for b in bob.get("/books").json()]
    assert stranger.get("/books").json() == []

    # Every way into Ann's book is "not found" for the others, as if it didn't exist.
    base = f"/books/{book_id}"
    for other in (bob, stranger):
        attempts = [
            other.get(base),
            other.get(f"{base}/file"),
            other.get(f"{base}/pages/1"),
            other.get(f"{base}/pages/1/audio"),
            other.post(f"{base}/pages/1/quiz"),
            other.post(f"{base}/ask", json={"question": "Who lights the lamp?"}),
            other.post(f"{base}/ask/stream", json={"question": "Who lights the lamp?"}),
            other.post(f"{base}/reprocess"),
            other.get(f"{base}/annotations"),
            other.post(f"{base}/annotations", json={"page_number": 1, "quote": "light"}),
            other.patch(f"{base}/annotations/{note['id']}", json={"note": "mine now"}),
            other.delete(f"{base}/annotations/{note['id']}"),
            other.delete(base),
        ]
        assert [r.status_code for r in attempts] == [404] * len(attempts)

    # And nothing they tried changed Ann's data.
    assert ann.get(base).status_code == 200
    assert ann.get(f"{base}/annotations").json() == [note]
    with SessionLocal() as db:
        assert db.get(Book, book_id) is not None
