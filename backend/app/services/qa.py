"""Question answering with RAG (Retrieval-Augmented Generation).

1. Retrieve: embed the question, then ask Postgres (pgvector) for the chunks
   whose vectors are closest to it (cosine distance).
2. Augment: paste those chunks, labelled with page numbers, into the prompt.
3. Generate: the LLM answers using only those passages and cites pages.

The LLM never sees the whole book - only the ~5 most relevant passages. That
keeps it fast, cheap, and grounded (less making things up).

Answers can also be streamed word by word as Server-Sent Events (SSE), so the
reader sees the first words right away instead of waiting for the whole answer.
"""
import json
import logging
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Chunk
from app.schemas import AskOut, Citation
from app.services import ai

log = logging.getLogger(__name__)
NO_TEXT = "This book has no searchable text yet."

SYSTEM_PROMPT = (
    "You are a reading companion. Answer the reader's question using ONLY the "
    "passages provided from their book. After each claim, cite the page in the "
    "form [p. N]. If the passages don't contain the answer, say you couldn't "
    "find it in the book rather than guessing. Be concise."
)


def retrieve(db: Session, book_id: int, question: str, k: int) -> list[Chunk]:
    query_vector = ai.embed([question])[0]
    stmt = (
        select(Chunk)
        .where(Chunk.book_id == book_id)
        .order_by(Chunk.embedding.cosine_distance(query_vector))
        .limit(k)
    )
    return list(db.scalars(stmt))


@dataclass
class Passage:
    """A retrieved chunk as plain data, safe to use after the database session closes."""
    page_number: int
    text: str


def build_prompt(question: str, chunks: Sequence[Chunk | Passage]) -> str:
    passages = "\n\n".join(f"[p. {c.page_number}]\n{c.text}" for c in chunks)
    return f"Passages from the book:\n\n{passages}\n\nQuestion: {question}"


def cited_pages(answer_text: str) -> list[int]:
    """Pull the page numbers the model actually cited, in order, no duplicates."""
    seen: list[int] = []
    for match in re.findall(r"\[p\.\s*(\d+)\]", answer_text):
        page = int(match)
        if page not in seen:
            seen.append(page)
    return seen


def make_citations(answer_text: str, chunks: Sequence[Chunk | Passage]) -> list[Citation]:
    """One citation per page the model cited, with a snippet from the best chunk.
    Pages that weren't among the retrieved passages are dropped (made up)."""
    by_page: dict[int, Chunk | Passage] = {}
    for c in chunks:  # chunks are already sorted best-first
        by_page.setdefault(c.page_number, c)
    return [Citation(page=p, snippet=by_page[p].text[:200]) for p in cited_pages(answer_text) if p in by_page]


def ask(db: Session, book_id: int, question: str) -> AskOut:
    chunks = retrieve(db, book_id, question, get_settings().top_k)
    if not chunks:
        return AskOut(answer=NO_TEXT, citations=[])
    answer_text = ai.answer(SYSTEM_PROMPT, build_prompt(question, chunks))
    return AskOut(answer=answer_text, citations=make_citations(answer_text, chunks))


# ---------- streaming ----------

def sse(event: str, data: dict) -> str:
    """One Server-Sent Event. The data is JSON, so line breaks inside the
    answer can't break the format (a blank line ends an event)."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def stream_answer(question: str, passages: list[Passage]) -> AsyncIterator[str]:
    """Yield the answer as SSE events: many "token" events, then one "done"
    with the citations. Never touches the database: by the time this runs,
    the request's session is already closed."""
    if not passages:
        yield sse("token", {"text": NO_TEXT})
        yield sse("done", {"citations": []})
        return
    pieces: list[str] = []
    try:
        async for piece in ai.answer_stream(SYSTEM_PROMPT, build_prompt(question, passages)):
            pieces.append(piece)
            yield sse("token", {"text": piece})
    except Exception:  # not CancelledError (the reader left): that one must propagate
        # The 200 status was sent with the first byte, so an error can't change
        # it any more; it has to travel inside the stream instead.
        log.exception("LLM failed while streaming an answer")
        yield sse("error", {"detail": "The language model stopped responding. Please try again."})
        return
    citations = make_citations("".join(pieces), passages)
    yield sse("done", {"citations": [c.model_dump() for c in citations]})
