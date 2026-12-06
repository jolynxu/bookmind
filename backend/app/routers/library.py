"""Use your library on another device, with a one-time code.

POST /library/transfer-code   get a code for this browser's library (works once, for 10 minutes)
POST /library/claim           type a code in another browser: it joins that library

Why a code can't be guessed: 31**8 (about 850 billion) possible codes, each
valid for 10 minutes and once only, and 10 attempts per IP per hour. Even
1000 computers trying for the whole 10 minutes (10,000 guesses) would have
about a 1 in 85 million chance.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Book, User
from app.schemas import ClaimIn, ClaimOut, TransferCodeOut
from app.services.ratelimit import claim_limit
from app.services.visitors import add_device, claim, current_user, new_transfer_code

router = APIRouter(prefix="/library", tags=["library"])


@router.post("/transfer-code", response_model=TransferCodeOut)
def make_transfer_code(db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if user is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload a book first: there's no library to move yet")
    code = new_transfer_code(db, user)
    return TransferCodeOut(code=code, expires_at=user.transfer_expires_at)


@router.post("/claim", response_model=ClaimOut, dependencies=[Depends(claim_limit)])
def claim_transfer_code(
    body: ClaimIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    target = claim(db, body.code)
    if target is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong or has expired")

    if user is None or user.id != target.id:
        if user is not None:
            # This browser already had its own library: move its books over,
            # so nothing is lost, then delete the now-empty old one.
            db.execute(update(Book).where(Book.owner_id == user.id).values(owner_id=target.id))
            db.delete(user)  # its device rows go too (cascade); this browser gets a new one below
        add_device(db, target, response)  # commits: the code is used up at the same moment
    else:
        db.commit()  # the code was for this browser's own library: just use it up

    books = db.scalar(select(func.count()).select_from(Book).where(Book.owner_id == target.id))
    return ClaimOut(books=books)
