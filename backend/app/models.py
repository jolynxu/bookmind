"""Database tables.

User 1 --- * Device    (a browser, known by its cookie; see services/visitors.py)
User 1 --- * Book      (a "user" is a library: one or more browsers share it)
Book 1 --- * Page      (the full text of each page, for the reader view)
Book 1 --- * Chunk     (small overlapping pieces of text + their embedding vector,
                        used for semantic search / RAG)
Book 1 --- * Annotation (highlights + notes)

Schema changes go through Alembic migrations (backend/migrations).
"""
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy import text as sql  # "text" is also a column name below
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.db import Base

EMBED_DIM = get_settings().embedding_dim


class User(Base):
    """A library. No email or password: one or more browsers (devices) share it,
    each with its own cookie. A one-time code links another browser to it."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The current "use on another device" code: its SHA-256 and when it stops
    # working. Both empty when there's no code. One code at a time.
    transfer_code_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    transfer_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    devices: Mapped[list["Device"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Device(Base):
    """A browser. It holds a random token in a cookie; we store only the
    token's SHA-256 hash, so someone who reads the database still can't act
    as anyone."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="devices")


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whose library it's in. Only that library's browsers can see or change the
    # book (and so its pages, chunks and annotations). Deleting the user deletes their books.
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    author: Mapped[str | None] = mapped_column(String(300), nullable=True)
    storage_key: Mapped[str] = mapped_column(String(500))
    # queued -> processing -> ready   (or -> failed)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    pages_processed: Mapped[int] = mapped_column(Integer, default=0)
    # Where page text comes from. "auto": the PDF's own text, plus OCR for pages
    # whose text looks garbled. "ocr": every page is OCR'd too ("Make text
    # readable"), keeping the better version of each page.
    text_mode: Mapped[str] = mapped_column(String(10), default="auto", server_default="auto")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    pages: Mapped[list["Page"]] = relationship(
        back_populates="book", cascade="all, delete-orphan", order_by="Page.number"
    )


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)  # 1-based, like a real book
    text: Mapped[str] = mapped_column(Text)
    used_ocr: Mapped[bool] = mapped_column(default=False)
    # Lines (indexes into text.split("\n")) that are page furniture: running
    # headers/footers, page numbers, footnotes. Shown faded, not read aloud,
    # left out of Q&A. Found by services/layout.py.
    skip_lines: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default=sql("'[]'::jsonb"))
    # Scanned (OCR'd) pages only: how far the scan was turned to be upright,
    # and where each recognized word is, so the PDF view can put selectable
    # text over the image. See pdf.layout_of for the format.
    rotation: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ocr_layout: Mapped[list[dict] | None] = mapped_column(JSONB, nullable=True)
    audio_key: Mapped[str | None] = mapped_column(String(500), nullable=True)  # unused since audio is cached per voice (see the audio endpoint); dropping a column needs a migration

    book: Mapped[Book] = relationship(back_populates="pages")

    __table_args__ = (Index("ix_pages_book_number", "book_id", "number", unique=True),)


class Annotation(Base):
    """A highlight (with an optional note) on a page.

    Stored as a *text quote* - the highlighted words plus a little text before
    and after - not as character positions. The Text view and the PDF view get
    their text from different libraries (PyMuPDF vs pdf.js), so positions
    differ between them, but the words are the same: each view searches for
    the quote and highlights it. The prefix/suffix pick the right spot when a
    phrase appears twice on a page. (Same idea as the W3C Web Annotation
    "TextQuoteSelector" used by Hypothesis.)
    """

    __tablename__ = "annotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    prefix: Mapped[str] = mapped_column(String(200), default="")
    suffix: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default="yellow")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBED_DIM))
