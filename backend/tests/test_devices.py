"""Use a library on another device: one-time codes."""
import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Device, User
from app.services.ratelimit import claim_limit
from app.services.visitors import CODE_ALPHABET
from tests.test_api import upload


def get_code(client) -> str:
    res = client.post("/library/transfer-code")
    assert res.status_code == 200, res.text
    return res.json()["code"]


def claim(client, code: str):
    return client.post("/library/claim", json={"code": code})


def book_ids(client) -> list[int]:
    return sorted(b["id"] for b in client.get("/books").json())


def test_a_code_links_another_browser_to_the_library(make_client, sample_pdf):
    laptop, phone = make_client(), make_client()
    book_id = upload(laptop, sample_pdf).json()["id"]

    code = get_code(laptop)
    assert len(code) == 9 and code[4] == "-"
    assert set(code.replace("-", "")) <= set(CODE_ALPHABET)

    res = claim(phone, code)
    assert res.status_code == 200
    assert res.json() == {"books": 1}
    assert book_ids(phone) == [book_id]
    assert book_ids(laptop) == [book_id]  # both devices, one library
    assert phone.get(f"/books/{book_id}/pages/1").status_code == 200

    # A highlight made on the phone shows on the laptop.
    note = phone.post(f"/books/{book_id}/annotations", json={"page_number": 1, "quote": "light"}).json()
    assert laptop.get(f"/books/{book_id}/annotations").json() == [note]

    with SessionLocal() as db:
        assert len(db.scalars(select(Device)).all()) == 2
        assert len(db.scalars(select(User)).all()) == 1


def test_a_code_works_once(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    code = get_code(laptop)
    assert claim(make_client(), code).status_code == 200
    res = claim(make_client(), code)
    assert res.status_code == 400
    assert res.json()["detail"] == "That code is wrong or has expired"


def test_a_new_code_replaces_the_old_one(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    old = get_code(laptop)
    new = get_code(laptop)
    assert claim(make_client(), old).status_code == 400
    assert claim(make_client(), new).status_code == 200


def test_an_expired_code_fails(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    code = get_code(laptop)
    with SessionLocal() as db:
        user = db.scalar(select(User))
        user.transfer_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert claim(make_client(), code).status_code == 400


def test_wrong_codes_fail(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    get_code(laptop)
    phone = make_client()
    assert claim(phone, "AAAA-AAAA").status_code == 400
    assert phone.get("/books").json() == []


def test_how_the_code_is_typed_does_not_matter(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    code = get_code(laptop)
    typed = f" {code[:4].lower()} {code[5:].lower()} "  # "abcd efgh" with extra spaces
    assert claim(make_client(), typed).status_code == 200


def test_books_already_on_the_new_device_are_kept(make_client, sample_pdf):
    laptop, phone = make_client(), make_client()
    laptop_book = upload(laptop, sample_pdf).json()["id"]
    phone_book = upload(phone, sample_pdf).json()["id"]

    assert claim(phone, get_code(laptop)).json() == {"books": 2}
    assert book_ids(phone) == book_ids(laptop) == sorted([laptop_book, phone_book])
    with SessionLocal() as db:
        assert len(db.scalars(select(User)).all()) == 1  # the phone's old library is gone


def test_using_your_own_code_changes_nothing(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    res = claim(laptop, get_code(laptop))
    assert res.status_code == 200 and res.json() == {"books": 1}
    with SessionLocal() as db:
        assert len(db.scalars(select(Device)).all()) == 1


def test_no_library_no_code(client):
    assert client.post("/library/transfer-code").status_code == 409


def test_only_a_hash_of_the_code_is_stored(make_client, sample_pdf):
    laptop = make_client()
    upload(laptop, sample_pdf)
    code = get_code(laptop).replace("-", "")
    with SessionLocal() as db:
        user = db.scalar(select(User))
    assert user.transfer_code_hash == hashlib.sha256(code.encode()).hexdigest()


def test_guessing_is_rate_limited(make_client, monkeypatch):
    monkeypatch.setattr(claim_limit, "limit", 3)
    guesser = make_client()
    statuses = [claim(guesser, f"AAAA-AAA{c}").status_code for c in "ABCD"]
    assert statuses == [400, 400, 400, 429]
