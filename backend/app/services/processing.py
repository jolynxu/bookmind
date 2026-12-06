"""The book-processing pipeline. Runs inside the Celery worker, never in a
web request: a 300-page scanned book can take minutes to OCR and embed,
and an HTTP request that long would time out.

upload -> [queue] -> extract text (+OCR) -> find headers/footers -> save pages -> chunk -> embed -> ready
"""
import logging

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Book, Chunk, Page
from app.services import ai
from app.services.chunking import chunk_pages
from app.services.pdf import build_pages, count_pages, extract_lines, spoken_text
from app.services.storage import get_storage

log = logging.getLogger(__name__)


def process_book(db: Session, book_id: int) -> None:
    settings = get_settings()
    book = db.get(Book, book_id)
    if book is None:
        log.warning("book %s no longer exists", book_id)
        return

    try:
        book.status = "processing"
        book.error = None
        # Idempotent: if this job is retried, start from a clean slate.
        db.execute(delete(Chunk).where(Chunk.book_id == book_id))
        db.execute(delete(Page).where(Page.book_id == book_id))
        pdf_bytes = get_storage().read(book.storage_key)
        book.page_count = count_pages(pdf_bytes)
        book.pages_processed = 0
        db.commit()

        # 1. Extract text page by page, committing progress so the UI can
        #    show a progress bar while this runs.
        extracted = []
        for p in extract_lines(pdf_bytes, settings.ocr_min_chars, book.text_mode, settings.garbled_threshold):
            extracted.append(p)
            book.pages_processed = p.number
            db.commit()

        # 2. Spot headers/footers/page numbers/footnotes. This needs every page
        #    at once ("does this line repeat on many pages?"), so pages are
        #    saved after the whole book has been read.
        page_texts: list[tuple[int, str]] = []
        for p in build_pages(extracted):
            db.add(
                Page(
                    book_id=book_id,
                    number=p.number,
                    text=p.text,
                    used_ocr=p.used_ocr,
                    skip_lines=p.skip_lines,
                    rotation=p.rotation,
                    ocr_layout=p.ocr_layout,
                )
            )
            # Q&A searches only the book's own text, not the page furniture.
            page_texts.append((p.number, spoken_text(p.text, p.skip_lines)))
        db.commit()

        # 3. Chunk + embed, then store vectors for semantic search.
        chunks = chunk_pages(page_texts, settings.chunk_size, settings.chunk_overlap)
        vectors = ai.embed([c.text for c in chunks]) if chunks else []
        db.add_all(
            Chunk(book_id=book_id, page_number=c.page_number, text=c.text, embedding=v)
            for c, v in zip(chunks, vectors, strict=True)
        )

        book.status = "ready"
        db.commit()
        log.info("book %s ready: %s pages, %s chunks", book_id, book.page_count, len(chunks))
    except Exception as exc:
        db.rollback()
        book = db.get(Book, book_id)
        if book is not None:
            book.status = "failed"
            book.error = str(exc)[:1000]
            db.commit()
        raise
