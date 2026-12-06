"""Split page text into overlapping chunks for embedding.

Why chunk? An embedding represents a piece of text's meaning as one vector.
A whole page (or book) blurs many ideas together, so search gets worse.
Small chunks = precise matches. The overlap means a sentence cut at a
boundary still appears whole in at least one chunk.

Chunks never cross page boundaries, so every chunk maps to exactly one page
number - that's what makes page citations possible.
"""
from dataclasses import dataclass


@dataclass
class TextChunk:
    page_number: int
    text: str


def split_text(text: str, size: int = 800, overlap: int = 120) -> list[str]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    text = " ".join(text.split())  # normalize whitespace
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Prefer to cut at a space so we don't split a word in half.
            space = text.rfind(" ", start + size // 2, end)
            if space != -1:
                end = space
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]


def chunk_pages(pages: list[tuple[int, str]], size: int = 800, overlap: int = 120) -> list[TextChunk]:
    """pages: list of (page_number, text)."""
    return [
        TextChunk(page_number=number, text=piece)
        for number, text in pages
        for piece in split_text(text, size, overlap)
    ]
