"""A book's highlights and notes as a Word document or a PDF, to keep or print.

Both are pure functions (data in, file bytes out, no database or HTTP), so
they're easy to test on their own. Both have the same layout: a title, then
a heading per page, each highlight as an indented quote with its note below.
"""
import html
import io
from datetime import date
from itertools import groupby

import fitz  # PyMuPDF: already used to read books, here it writes a PDF
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Pt

from app.models import Annotation, Book

# Word's highlighter colors closest to the app's four.
WORD_COLORS = {
    "yellow": WD_COLOR_INDEX.YELLOW,
    "green": WD_COLOR_INDEX.BRIGHT_GREEN,
    "blue": WD_COLOR_INDEX.TURQUOISE,
    "pink": WD_COLOR_INDEX.PINK,
}
PDF_COLORS = {"yellow": "#fff3a3", "green": "#c9f0c9", "blue": "#c8e3ff", "pink": "#ffd1e6"}


def _subtitle(annotations: list[Annotation], today: date | None) -> str:
    count = len(annotations)
    return f"Exported {(today or date.today()).isoformat()} · {count} highlight{'' if count == 1 else 's'}"


def _by_page(annotations: list[Annotation]):
    """[(page, [annotations on that page]), ...]. `annotations` must already be
    in reading order (page, then creation), as annotations_in_order returns them."""
    return [(page, list(items)) for page, items in groupby(annotations, key=lambda a: a.page_number)]


def notes_docx(book: Book, annotations: list[Annotation], today: date | None = None) -> bytes:
    doc = Document()  # python-docx's default template: has Title, Heading and Quote styles
    doc.add_heading(f"Notes: {book.title}", level=0)
    if book.author:
        doc.add_paragraph(f"by {book.author}")
    doc.add_paragraph(_subtitle(annotations, today)).runs[0].font.size = Pt(9)

    if not annotations:
        doc.add_paragraph("No highlights yet.")
    for page, items in _by_page(annotations):
        doc.add_heading(f"Page {page}", level=2)
        for a in items:
            quote = doc.add_paragraph(style="Quote")
            run = quote.add_run(a.quote)  # a line break in the quote becomes a line break in Word
            run.font.highlight_color = WORD_COLORS.get(a.color, WD_COLOR_INDEX.YELLOW)
            if a.note.strip():
                doc.add_paragraph(a.note.strip())

    out = io.BytesIO()  # a file in memory: nothing is written to disk
    doc.save(out)
    return out.getvalue()


def notes_pdf(book: Book, annotations: list[Annotation], today: date | None = None) -> bytes:
    # Write the notes as simple HTML, then let PyMuPDF's "Story" lay it out on
    # as many pages as it needs (it handles line wrapping and page breaks).
    def esc(text: str) -> str:  # user text must never become HTML tags
        return html.escape(text).replace("\n", "<br>")

    parts = [f"<h1>Notes: {esc(book.title)}</h1>"]
    if book.author:
        parts.append(f"<p>by {esc(book.author)}</p>")
    parts.append(f'<p class="meta">{esc(_subtitle(annotations, today))}</p>')
    if not annotations:
        parts.append("<p>No highlights yet.</p>")
    for page, items in _by_page(annotations):
        parts.append(f"<h2>Page {page}</h2>")
        for a in items:
            color = PDF_COLORS.get(a.color, PDF_COLORS["yellow"])
            parts.append(f'<p class="quote" style="background-color: {color}">{esc(a.quote)}</p>')
            if a.note.strip():
                parts.append(f'<p class="note">{esc(a.note.strip())}</p>')

    css = """
        body { font-family: sans-serif; font-size: 11pt; }
        h1 { font-size: 18pt; }
        h2 { font-size: 13pt; margin-top: 14pt; }
        .meta { color: #777777; font-size: 9pt; }
        .quote { font-style: italic; margin-left: 18pt; padding: 3pt; }
        .note { margin-left: 18pt; }
    """
    story = fitz.Story(html="".join(parts), user_css=css)
    out = io.BytesIO()
    writer = fitz.DocumentWriter(out)
    page_rect = fitz.paper_rect("letter")
    text_area = page_rect + (54, 54, -54, -54)  # 0.75 inch margins
    more = True
    while more:  # one PDF page per round, until the whole story is placed
        device = writer.begin_page(page_rect)
        more, _ = story.place(text_area)
        story.draw(device)
        writer.end_page()
    writer.close()
    return out.getvalue()
