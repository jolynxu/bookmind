"""Find "page furniture": lines that are part of the page design, not the book.

Running headers and footers, page numbers, and footnotes should not be read
aloud or searched by Q&A. A PDF doesn't label them, so we use layout clues,
the same ones a human uses at a glance:

  - Where is the line? Headers/footers sit in the top or bottom margin.
  - How big is it? Running heads and footnotes use a SMALLER font than the
    body text. Chapter titles near the top use a BIGGER one, so a line bigger
    than the body text is never skipped.
  - Does it repeat? The same header appears on page after page (with only the
    page number changing), while a real sentence doesn't.
  - Does it stand apart? Headers and footers have empty space between them
    and the text. A line of a poem set in small type has neighbors right
    next to it.

Position alone isn't enough: in Alice, "CHAPTER III." sits as high on the page
as the print header does. The rules below combine the clues.
"""
import re
from collections import Counter
from dataclasses import dataclass, field
from math import ceil


@dataclass
class Line:
    text: str
    top: float  # 0 = top edge of the page, 1 = bottom edge
    bottom: float
    size: float  # font size in points (or pixel height, for OCR'd pages)
    # OCR'd lines only: each word with its left and right edge (0 = left edge
    # of the page, 1 = right edge). The PDF view places invisible text there,
    # so scanned pages can be selected and highlighted.
    words: list[tuple[str, float, float]] = field(default_factory=list)


MARGIN = 0.08  # top/bottom 8% of the page
MIN_BODY_CHARS = 200  # pages with less text than this use the whole book's body size
SMALLER = 0.95  # a running head is at least 5% smaller than the body text
FOOTNOTE = 0.85  # footnotes are at least 15% smaller
BIGGER = 1.05  # 5% bigger than the body = a heading: always kept
ISOLATED = 0.015  # empty space (as a fraction of page height) furniture has above and below it

# A footnote starts with its marker: "1 See...", "12. Ibid.", "* Note", "† Died 1525."
FOOTNOTE_START = re.compile(r"^\s*(\d{1,3}[.)]?\s|[*†‡§¹²³⁴⁵⁶⁷⁸⁹⁰])")

# "12", "xiv", "Page 3", "10 of 49", "/ 107", "- 4 -"
PAGE_NUMBER = re.compile(r"^[\W_]*(page\s*)?(\d{1,4}|[ivxlcdm]{1,7})(\s*(of|/)\s*\d{1,4})?[\W_]*$", re.IGNORECASE)


def body_size(lines: list[Line]) -> float:
    """The font size most of the page's text uses (median, weighted by characters)."""
    sizes = sorted((line.size, len(line.text.strip())) for line in lines if line.text.strip())
    total = sum(n for _, n in sizes)
    seen = 0
    for size, n in sizes:
        seen += n
        if seen * 2 >= total:
            return size
    return 0.0


def repeat_key(text: str) -> str:
    """What stays the same when a header repeats: letters only, any page
    numbers replaced with #. OCR noise like "T h e" vs "The" also matches."""
    return re.sub(r"[^a-z#]", "", re.sub(r"\d+", "#", text.lower()))


def in_margin(line: Line) -> bool:
    return line.top < MARGIN or line.bottom > 1 - MARGIN


def stands_apart(lines: list[Line], i: int) -> bool:
    """Is there empty space above and below this line? Lines on the same row
    (a header next to a page number, or the two halves of a book spread)
    don't count as neighbors."""
    me = lines[i]
    above = below = 1.0
    for j, other in enumerate(lines):
        if j == i or not other.text.strip():
            continue
        overlap = min(me.bottom, other.bottom) - max(me.top, other.top)
        if overlap > 0.5 * min(me.bottom - me.top, other.bottom - other.top):
            continue  # same row
        if other.top < me.top:
            above = min(above, max(0.0, me.top - other.bottom))
        else:
            below = min(below, max(0.0, other.top - me.bottom))
    return above >= ISOLATED and below >= ISOLATED


def find_skippable(pages: list[list[Line]]) -> list[set[int]]:
    """For each page, the indexes of its furniture lines."""
    # Count, for each repeat key, on how many pages it appears in the margin.
    seen_on = Counter()
    for lines in pages:
        seen_on.update({repeat_key(line.text) for line in lines if line.text.strip() and in_margin(line)})
    repeated = max(3, ceil(0.2 * len(pages)))
    # Short pages (a chapter's last few lines, a title page) don't have enough
    # text to measure, so they compare against the whole book's body size.
    book_body = body_size([line for lines in pages for line in lines])

    result = []
    for lines in pages:
        enough_text = sum(len(line.text.strip()) for line in lines) >= MIN_BODY_CHARS
        body = body_size(lines) if enough_text else book_body
        if not body:
            result.append(set())
            continue
        skip: set[int] = set()

        for i, line in enumerate(lines):
            text = line.text.strip()
            if not text or not in_margin(line):
                continue
            if line.size > body * BIGGER:
                continue  # a heading, e.g. a chapter title: keep
            if (
                PAGE_NUMBER.match(text)
                or seen_on[repeat_key(text)] >= repeated
                or (line.size < body * SMALLER and len(text) < 120 and stands_apart(lines, i))
            ):
                skip.add(i)

        # Footnotes: going up from the bottom of the page, the run of lines set
        # in a clearly smaller font, in the lower half of the page. Small print
        # alone isn't enough (Alice's "Mouse's Tale" poem is small print at the
        # bottom of a page): the run's first line must start with a footnote
        # marker like "1" or "*".
        remaining = [i for i, line in enumerate(lines) if i not in skip and line.text.strip()]
        run: list[int] = []
        for i in sorted(remaining, key=lambda i: lines[i].bottom, reverse=True):
            if lines[i].top < 0.5 or lines[i].size > body * FOOTNOTE:
                break
            run.append(i)
        # Keep only the part from the topmost line that starts with a marker down.
        starts = [k for k, i in enumerate(run) if FOOTNOTE_START.match(lines[i].text)]
        if starts:
            skip.update(run[: starts[-1] + 1])

        result.append(skip)
    return result
