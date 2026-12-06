"""Turn a PDF into per-page text.

Most PDFs have a real text layer, which PyMuPDF reads directly (fast).
Scanned books are just pictures of pages, so the text layer is empty. For
those pages we render the page to an image and run Tesseract OCR on it (slow,
which is one reason this runs in a background worker).

Some PDFs have a text layer that is there but bad (often a scan with someone
else's poor OCR). Each page's text gets a quality score (services/text_quality.py);
if it looks garbled, the page is OCR'd too and the better version is kept.

Each line keeps its position and font size, so services/layout.py can tell
headers, footers, page numbers and footnotes apart from the book's text.
"""
import io
import re
import statistics
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

from app.services.layout import Line, body_size, find_skippable
from app.services.text_quality import garble_score, ocr_is_better


@dataclass
class PageLines:
    number: int  # 1-based
    lines: list[Line]
    used_ocr: bool
    rotation: int = 0  # degrees clockwise the page was turned to be upright for OCR


@dataclass
class PageText:
    number: int  # 1-based
    text: str
    used_ocr: bool
    skip_lines: list[int] = field(default_factory=list)  # indexes into text.split("\n")
    rotation: int = 0
    ocr_layout: list[dict] | None = None  # OCR'd pages: where each word is (see layout_of)


# A footnote reference inside a sentence: a tiny "1", "23", "*", "†"...
MARKER = re.compile(r"^[\d*†‡§¹²³⁴⁵⁶⁷⁸⁹⁰]{1,3}$")
SUPERSCRIPT = 1  # PyMuPDF's span flag for superscript text

# Characters some PDFs use as a line-end hyphen: the soft hyphen, and (in badly
# made PDFs) NUL. PostgreSQL can't store NUL at all: one in a book made the
# whole upload fail.
HYPHEN_LIKE = "\x00\xad"


def clean_chars(text: str) -> str:
    """Remove invisible control characters. A NUL or soft hyphen at the end of
    a line becomes "-", so assemble() re-joins the word ("medi-" + "eval")."""
    lines = []
    for line in text.split("\n"):
        stripped = line.rstrip()
        if stripped and stripped[-1] in HYPHEN_LIKE:
            line = stripped.rstrip(HYPHEN_LIKE).rstrip() + "-"
        # Category "Cc" = control characters (NUL, bell, escape, ...); also drop
        # soft hyphens left in the middle of a line. Tabs are kept.
        lines.append("".join(ch for ch in line if ch == "\t" or (unicodedata.category(ch) != "Cc" and ch != "\xad")))
    return "\n".join(lines)


def text_layer_lines(page: "fitz.Page") -> list[Line]:
    height = page.rect.height or 1
    raw = [line for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
    spans = [s for line in raw for s in line["spans"] if s["text"].strip()]
    body = body_size([Line(s["text"], 0, 0, s["size"]) for s in spans])
    lines = []
    for line in raw:
        kept = [
            s for s in line["spans"]
            # Drop footnote markers so the narrator doesn't read "the birds one".
            if not (MARKER.match(s["text"].strip()) and (s["flags"] & SUPERSCRIPT or s["size"] < 0.7 * body)
                    and len(line["spans"]) > 1)
        ]
        text = clean_chars("".join(s["text"] for s in kept))
        if not text.strip():
            continue
        # The line's size = the size of the span holding most of its characters.
        size = max(kept, key=lambda s: len(s["text"].strip()))["size"]
        lines.append(Line(text, line["bbox"][1] / height, line["bbox"][3] / height, size))
    return lines


MIN_OSD_CONFIDENCE = 5.0  # below this, Tesseract's orientation guess isn't trusted


def upright(image: Image.Image) -> tuple[Image.Image, int]:
    """Turn a sideways or upside-down scan upright before OCR. Also returns how
    far it was turned (degrees clockwise), so the PDF view can turn it too.

    Tesseract can often still read sideways text, but then it reports word
    boxes in sideways coordinates: "near the top of the page" and "font size"
    become meaningless, and header/footer detection skips real sentences.
    OSD (orientation and script detection) says how far to turn the page.
    """
    try:
        osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractError:
        return image, 0  # e.g. too little text to tell: leave it as it is
    if osd["rotate"] and osd["orientation_conf"] >= MIN_OSD_CONFIDENCE:
        # Tesseract's "rotate" is clockwise; PIL's rotate() is counterclockwise.
        return image.rotate(-osd["rotate"], expand=True), osd["rotate"]
    return image, 0


def ocr_lines(page: "fitz.Page", dpi: int = 300) -> tuple[list[Line], int]:
    """OCR a page image. Tesseract reports every word with its box; words are
    grouped into lines, and the typical word height stands in for font size.
    Returns the lines and how far the page was turned to be upright."""
    pix = page.get_pixmap(dpi=dpi)
    image, rotation = upright(Image.open(io.BytesIO(pix.tobytes("png"))))
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    words: dict[tuple[int, int, int], list[int]] = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            words.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
    lines = []
    for ids in words.values():  # dicts keep insertion order = reading order
        top = min(data["top"][i] for i in ids)
        bottom = max(data["top"][i] + data["height"][i] for i in ids)
        words = [
            (clean_chars(data["text"][i]), data["left"][i] / image.width, (data["left"][i] + data["width"][i]) / image.width)
            for i in ids
        ]
        lines.append(
            Line(
                clean_chars(" ".join(data["text"][i] for i in ids)),
                top / image.height,
                bottom / image.height,
                statistics.median(data["height"][i] for i in ids),
                words=[w for w in words if w[0]],
            )
        )
    return lines, rotation


def layout_of(lines: list[Line]) -> list[dict]:
    """Where each OCR'd word sits on the page, saved for the PDF view's
    selectable text: one entry per line, positions as fractions of the
    (upright) page, rounded to keep the JSON small."""
    return [
        {
            "top": round(line.top, 4),
            "bottom": round(line.bottom, 4),
            "words": [[text, round(left, 4), round(right, 4)] for text, left, right in line.words],
        }
        for line in lines
        if line.words
    ]


def assemble(lines: list[Line], skip: set[int]) -> tuple[str, list[int]]:
    """Join lines into the page text (like clean()), and say which output lines to skip."""
    out: list[str] = []
    out_skip: list[int] = []
    for i, line in enumerate(lines):
        flagged = i in skip
        # One PDF "line" can contain line breaks of its own (browser-printed
        # PDFs do this). Split them here, so out has exactly one entry per
        # line of the final text and the skip indexes line up.
        for part in line.text.split("\n"):
            text = part.strip()
            if not text:
                continue
            prev_flagged = bool(out) and (len(out) - 1) in out_skip
            # Re-join a word hyphenated across lines ("experi-" + "ment"), but
            # never glue a skipped line onto a kept one.
            if out and out[-1].endswith("-") and flagged == prev_flagged:
                out[-1] = out[-1][:-1] + text
                continue
            if flagged:
                out_skip.append(len(out))
            out.append(text)
    return "\n".join(out), out_skip


def spoken_text(text: str, skip_lines: list[int]) -> str:
    """The page text without its furniture: what is read aloud and searched."""
    skip = set(skip_lines)
    return "\n".join(line for i, line in enumerate(text.split("\n")) if i not in skip)


def clean(text: str) -> str:
    # Re-join words hyphenated across line breaks ("experi-\nment" -> "experiment")
    text = text.replace("-\n", "")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def count_pages(pdf_bytes: bytes) -> int:
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return doc.page_count


def extract_lines(
    pdf_bytes: bytes,
    ocr_min_chars: int = 25,
    text_mode: str = "auto",
    garbled_threshold: float = 0.02,
) -> Iterator[PageLines]:
    """Yield pages one at a time so the caller can report progress.

    For each page:
      - no text layer (a plain scan): OCR it.
      - text_mode "auto": use the text layer, unless it looks garbled; then OCR
        the page too and keep whichever version reads better.
      - text_mode "ocr" (the "Make text readable" button): OCR every page and
        keep whichever version reads better, so good pages never get worse.
    """
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc):
            number = i + 1
            if len(page.get_text("text").strip()) < ocr_min_chars:
                ocr, rotation = ocr_lines(page)
                yield PageLines(number=number, lines=ocr, used_ocr=True, rotation=rotation)
                continue
            layer = text_layer_lines(page)
            if text_mode == "ocr" or garble_score(layer) > garbled_threshold:
                ocr, rotation = ocr_lines(page)  # slow (~3 s), so only when needed
                if ocr_is_better(layer, ocr):
                    yield PageLines(number=number, lines=ocr, used_ocr=True, rotation=rotation)
                    continue
            yield PageLines(number=number, lines=layer, used_ocr=False)


def build_pages(pages: list[PageLines]) -> list[PageText]:
    """Find the furniture across the whole book, then build each page's text."""
    result = []
    for page, skip in zip(pages, find_skippable([p.lines for p in pages]), strict=True):
        text, skip_lines = assemble(page.lines, skip)
        result.append(
            PageText(
                number=page.number,
                text=text,
                used_ocr=page.used_ocr,
                skip_lines=skip_lines,
                rotation=page.rotation,
                ocr_layout=layout_of(page.lines) if page.used_ocr else None,
            )
        )
    return result


def extract_pages(pdf_bytes: bytes, ocr_min_chars: int = 25, text_mode: str = "auto") -> list[PageText]:
    """All pages' text in one call (processing.py uses the two steps above, for progress)."""
    return build_pages(list(extract_lines(pdf_bytes, ocr_min_chars, text_mode)))
