"""REST endpoints for books.

POST   /books                          upload a PDF (returns immediately, status=queued)
GET    /books                          list books
GET    /books/{id}                     one book (the UI polls this for progress)
GET    /books/{id}/file                the original PDF (supports Range requests)
DELETE /books/{id}                     delete a book
POST   /books/{id}/reprocess           process a failed (or ready) book again
GET    /books/{id}/pages/{n}           text of page n
GET    /books/{id}/pages/{n}/audio     page n read aloud (mp3, generated once per voice, then cached)
                                       ?voice=<id from GET /voices>, default voice if omitted
POST   /books/{id}/pages/{n}/quiz      3 multiple-choice questions about page n
POST   /books/{id}/ask                 ask a question, get an answer with page citations

Each browser is a user, known by a cookie (services/visitors.py); the first
upload gives it one. A browser only ever sees its own books: someone else's
book is "404 Not Found", exactly like a book that doesn't exist, so nobody
can find out which ids are taken.
"""
import hashlib
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Book, Page, User
from app.schemas import AskIn, AskOut, BookOut, PageOut, QuizOut, ReprocessIn
from app.services import ai, qa, quiz
from app.services.visitors import current_user, new_user
from app.services.pdf import count_pages, spoken_text
from app.services.ratelimit import ai_limit, audio_limit, upload_limit
from app.services.storage import get_storage

router = APIRouter(prefix="/books", tags=["books"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


def get_enqueue() -> Callable[[int], None]:
    """Returns the function that queues a book for processing. It's a
    dependency so tests can swap in a fake instead of needing Redis."""
    from app.worker import process_book_task

    return lambda book_id: process_book_task.delay(book_id)


def get_book_or_404(db: Session, book_id: int, user: User | None, lock: bool = False) -> Book:
    """The user's book. Every endpoint about a book goes through here (or
    get_page_or_404), so this is THE place where ownership is checked.

    lock=True runs SELECT ... FOR UPDATE: other requests wait for this row
    until we commit, so two of them can't both act on the same old status.
    user=None (a browser without a cookie) owns nothing."""
    book = db.get(Book, book_id, with_for_update=lock)
    if book is None or user is None or book.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book


def get_page_or_404(db: Session, book_id: int, number: int, user: User | None) -> Page:
    # Join to the book to check its owner in the same query.
    page = user and db.scalar(
        select(Page)
        .join(Book)
        .where(Page.book_id == book_id, Page.number == number, Book.owner_id == user.id)
    )
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found")
    return page


def queue_for_processing(db: Session, book: Book, enqueue: Callable[[int], None]) -> None:
    """Mark the book queued and hand it to the worker. Used by upload and reprocess."""
    book.status = "queued"
    book.error = None
    db.commit()
    try:
        enqueue(book.id)
    except Exception:
        # Don't leave the book stuck at "queued" forever if Redis is down.
        book.status = "failed"
        book.error = "Could not queue the book for processing. Is the worker queue running?"
        db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, book.error)


@router.post(
    "",
    response_model=BookOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(upload_limit)],  # runs first: 429 if this IP uploads too often
)
def upload_book(
    file: UploadFile,
    response: Response,
    author: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
    enqueue: Callable[[int], None] = Depends(get_enqueue),
):
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "PDF must be under 50 MB")
    if not data.startswith(b"%PDF"):  # check the file's actual bytes, not just its name
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File must be a PDF")
    settings = get_settings()
    try:
        pages = count_pages(data)
    except Exception:
        pages = 0  # unreadable: let processing fail it with a proper message
    if pages > settings.max_pages_per_book:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"Books can have at most {settings.max_pages_per_book} pages"
        )
    if user is not None:
        books = db.scalar(select(func.count()).select_from(Book).where(Book.owner_id == user.id))
        if books >= settings.max_books_per_browser:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Your library is full ({settings.max_books_per_browser} books). Delete one to add another.",
            )

    # A browser's first upload makes it a user. Not earlier: just looking
    # around shouldn't create rows in the database.
    if user is None:
        user = new_user(db, response)

    key = f"books/{uuid.uuid4()}.pdf"
    get_storage().save(key, data)

    title = Path(file.filename or "Untitled").stem.replace("_", " ")[:300]
    author = (author or "").strip()[:300] or None  # blank -> no author
    book = Book(title=title, author=author, storage_key=key, owner_id=user.id)
    db.add(book)
    try:
        queue_for_processing(db, book, enqueue)
    except HTTPException as exc:
        # An error response normally leaves out the cookie set on `response`.
        # Send it anyway: the failed book is saved (for Retry), and without the
        # cookie a first-time browser could never see it.
        error = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        error.headers.raw.extend(response.headers.raw)
        return error
    return book


@router.get("", response_model=list[BookOut])
def list_books(db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    if user is None:
        return []  # no cookie yet: nothing uploaded from this browser
    return db.scalars(select(Book).where(Book.owner_id == user.id).order_by(Book.created_at.desc())).all()


@router.get("/{book_id}", response_model=BookOut)
def get_book(book_id: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    return get_book_or_404(db, book_id, user)


@router.delete("/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    db.delete(get_book_or_404(db, book_id, user))
    db.commit()


@router.get("/{book_id}/file")
def get_book_file(
    book_id: int,
    range_header: str | None = Header(None, alias="Range"),
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    book = get_book_or_404(db, book_id, user)
    response = bytes_response(get_storage().read(book.storage_key), "application/pdf", range_header)
    # "inline" = show it in the browser rather than download; the name is used if saved.
    response.headers["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(book.title)}.pdf"
    return response


@router.post("/{book_id}/reprocess", response_model=BookOut, status_code=status.HTTP_202_ACCEPTED)
def reprocess_book(
    book_id: int,
    body: ReprocessIn | None = None,
    db: Session = Depends(get_db),
    enqueue: Callable[[int], None] = Depends(get_enqueue),
    user: User | None = Depends(current_user),
):
    """Process a book again: Retry after a failure, or "Make text readable"
    ({"text_mode": "ocr"}) and its undo ({"text_mode": "auto"})."""
    book = get_book_or_404(db, book_id, user, lock=True)
    if book.status not in ("failed", "ready"):
        # Already queued or processing: a second job would race the first one.
        raise HTTPException(status.HTTP_409_CONFLICT, "Book is already being processed")
    if body and body.text_mode:
        book.text_mode = body.text_mode
    queue_for_processing(db, book, enqueue)
    return book


@router.get("/{book_id}/pages/{number}", response_model=PageOut)
def get_page(book_id: int, number: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    return get_page_or_404(db, book_id, number, user)


def bytes_response(data: bytes, media_type: str, range_header: str | None) -> Response:
    """Send a file's bytes, honoring an HTTP Range request ("Range: bytes=START-END").

    Browsers only let the user seek in audio if the server can send just part
    of the file: 206 Partial Content (without it, Chrome ignores every seek).
    pdf.js uses ranges too, to show the first page of a big PDF before the
    rest has downloaded.
    """
    headers = {"Accept-Ranges": "bytes"}  # tells the browser that ranges are supported
    size = len(data)
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header or "")
    if not match or match.groups() == ("", ""):
        # No range (or a kind we don't support, like several ranges): send it all.
        return Response(data, media_type=media_type, headers=headers)

    first, last = match.groups()
    if first == "":  # "bytes=-500" means the last 500 bytes
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    if start >= size or start > end:
        return Response(status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
                        headers={"Content-Range": f"bytes */{size}"})

    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(data[start : end + 1], status_code=status.HTTP_206_PARTIAL_CONTENT,
                    media_type=media_type, headers=headers)


@router.get("/{book_id}/pages/{number}/audio")
def get_page_audio(
    book_id: int,
    number: int,
    request: Request,
    range_header: str | None = Header(None, alias="Range"),
    voice: str | None = Query(None, description="A voice id from GET /voices (default voice if omitted)"),
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    settings = get_settings()
    voice = voice or settings.tts_voice
    # Allowlist, not just a check that it "looks ok": the name becomes part of
    # a model file path and a storage key, so "../../something" must never get in.
    if voice not in settings.voice_list:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown voice. Choose one of: {', '.join(settings.voice_list)}")

    page = get_page_or_404(db, book_id, number, user)
    # Read the book's text only: no running headers, page numbers or footnotes.
    text = spoken_text(page.text, page.skip_lines)
    if not text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This page has no text to read")

    storage = get_storage()
    # Cache: generating speech takes ~15 s of CPU per page, so do each page
    # once per voice. The key includes everything that changes the result: the
    # voice AND the text (as a short SHA-256 fingerprint). Without the voice a
    # new voice would get the old audio; without the text, a reset database
    # that reuses book ids could play another book's audio.
    fingerprint = hashlib.sha256(text.encode()).hexdigest()[:16]
    key = f"audio/{book_id}/{number}/{voice}-{fingerprint}.mp3"
    if storage.exists(key):
        audio = storage.read(key)
    else:
        audio_limit.check(request)  # only new audio counts: replaying a cached page is cheap
        audio = ai.speak(text, voice)
        storage.save(key, audio)
    return bytes_response(audio, "audio/mpeg", range_header)


@router.post("/{book_id}/pages/{number}/quiz", response_model=QuizOut, dependencies=[Depends(ai_limit)])
def quiz_page(book_id: int, number: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    page = get_page_or_404(db, book_id, number, user)
    text = spoken_text(page.text, page.skip_lines)  # no headers/footers to quiz on
    if not text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This page has no text to quiz on")
    try:
        questions = quiz.make_quiz(text)
    except quiz.QuizError as exc:
        # 502 Bad Gateway: the service *behind* us (the LLM) gave a bad reply.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc))
    return QuizOut(page=number, questions=questions)


@router.post("/{book_id}/ask", response_model=AskOut, dependencies=[Depends(ai_limit)])
def ask_question(book_id: int, body: AskIn, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    book = get_book_or_404(db, book_id, user)
    if book.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "Book is still processing")
    return qa.ask(db, book_id, body.question)


@router.post("/{book_id}/ask/stream", dependencies=[Depends(ai_limit)])
def ask_question_stream(book_id: int, body: AskIn, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    """Like /ask, but the answer arrives word by word as Server-Sent Events.

    POST (not GET) because the question goes in the body; the browser's
    EventSource only does GET, so the frontend reads this stream with fetch().
    """
    # Checks happen before streaming, so they can still be normal HTTP errors.
    book = get_book_or_404(db, book_id, user)
    if book.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "Book is still processing")
    # Do the database work now: the session is closed before the stream starts,
    # so the generator gets plain data, not database objects.
    chunks = qa.retrieve(db, book_id, body.question, get_settings().top_k)
    passages = [qa.Passage(page_number=c.page_number, text=c.text) for c in chunks]
    return StreamingResponse(
        qa.stream_answer(body.question, passages),
        media_type="text/event-stream",
        # no-cache: never store a live stream. X-Accel-Buffering: tells proxies
        # like nginx to pass each event on immediately instead of buffering.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
