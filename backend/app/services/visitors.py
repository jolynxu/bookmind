"""Who is asking: each browser has a cookie, and the cookie leads to a library
(a "user"). No email or password.

The first time a browser uploads a book, we make a random token
(secrets.token_urlsafe(32): 256 random bits, impossible to guess), send it
in a cookie, and store only its SHA-256 hash in devices.token_hash. The browser
sends the cookie back with every request; current_user hashes it and looks
up the device, and through it the user. A plain hash is fine here (unlike
for passwords) because the token is long and random: there's nothing to guess.

A browser with no cookie (or an unknown one) is simply a user who owns
nothing yet: it sees an empty library, and every book is "not found".

The trade-off: the cookie IS the account. To use the library on another
browser, get a one-time code (new_transfer_code) and type it there (claim):
that browser becomes another device of the same library.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Device, User

COOKIE_NAME = "bookmind_visitor"
COOKIE_MAX_AGE = 400 * 24 * 60 * 60  # 400 days: the longest Chrome allows

# Letters and digits that can't be mixed up when read off a screen and typed:
# no 0/O, no 1/I/L. 31 characters, 8 per code: 31**8 = about 850 billion codes.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def current_user(
    token: str | None = Cookie(None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> User | None:
    """FastAPI dependency: the library this browser belongs to, or None if it
    has no (valid) cookie."""
    if not token:
        return None
    device = db.scalar(select(Device).where(Device.token_hash == _hash(token)))
    return device.user if device else None


def add_device(db: Session, user: User, response: Response) -> None:
    """Link this browser to `user`'s library: a new token, saved as a device,
    and sent as the cookie (on `response`)."""
    token = secrets.token_urlsafe(32)
    db.add(Device(user_id=user.id, token_hash=_hash(token)))
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,  # JavaScript can't read it, so injected scripts can't steal it
        samesite="lax",  # not sent with requests that other websites start (CSRF)
        secure=get_settings().cookie_secure,  # HTTPS only, once the site has HTTPS
    )


def new_user(db: Session, response: Response) -> User:
    """A new, empty library for this browser."""
    user = User()
    db.add(user)
    db.flush()  # sends the INSERT now, so user.id is known
    add_device(db, user, response)
    return user


def normalize_code(code: str) -> str:
    """What people type -> the code: "abcd efgh" and "ABCD-EFGH" are the same."""
    return "".join(ch for ch in code.upper() if ch.isalnum())


def new_transfer_code(db: Session, user: User) -> str:
    """A one-time code that links another browser to this library. Replaces
    any earlier code. Only its hash is stored."""
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    user.transfer_code_hash = _hash(code)
    user.transfer_expires_at = _now() + timedelta(minutes=get_settings().transfer_code_minutes)
    db.commit()
    return f"{code[:4]}-{code[4:]}"  # easier to read in two halves


def claim(db: Session, code: str) -> User | None:
    """The library a code belongs to, or None if it's wrong or expired.

    Uses the code up (single use), but doesn't commit: the caller does, once
    the browser is linked. FOR UPDATE locks the row, so if two browsers send
    the same code at once, the second waits, then finds it already used."""
    user = db.scalar(
        select(User)
        .where(User.transfer_code_hash == _hash(normalize_code(code)), User.transfer_expires_at > _now())
        .with_for_update()
    )
    if user is not None:
        user.transfer_code_hash = None
        user.transfer_expires_at = None
    return user
