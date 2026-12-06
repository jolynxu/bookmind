import shutil

import fitz
import pytest

from app.services.pdf import assemble, clean, clean_chars, count_pages, extract_lines, extract_pages, ocr_lines, spoken_text
from app.services.layout import Line
from tests.conftest import SHIPWRECK, make_garbled_scan, make_pdf, make_printed_pdf, make_scanned_pdf, make_sideways_scan


def test_extracts_text_layer_without_ocr():
    pages = list(extract_pages(make_pdf(["Hello from page one, this has enough text.", "And page two."]), ocr_min_chars=5))
    assert [p.number for p in pages] == [1, 2]
    assert "Hello from page one" in pages[0].text
    assert not pages[0].used_ocr


def test_count_pages():
    assert count_pages(make_pdf(["a", "b", "c"])) == 3


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_scanned_page_uses_ocr():
    [page] = list(extract_pages(make_scanned_pdf("The quick brown fox")))
    assert page.used_ocr
    assert "quick brown fox" in page.text.lower()


def test_clean_joins_hyphenated_words():
    assert clean("an experi-\nment\n\n  here ") == "an experiment\nhere"


def test_page_furniture_is_found_in_a_real_pdf():
    [page] = extract_pages(make_printed_pdf(1))
    lines = page.text.split("\n")
    assert [lines[i] for i in page.skip_lines] == ["The Protestant Reformation", "1 A footnote about the birds.", "17"]
    spoken = spoken_text(page.text, page.skip_lines)
    assert "the birds flew away over the hill." in spoken  # the superscript "1" marker is gone
    assert "Body text of page alpha line alpha" in spoken
    assert "Protestant" not in spoken and "footnote" not in spoken


def test_assemble_splits_line_breaks_inside_a_line_so_indexes_line_up():
    # Browser-printed PDFs put line breaks inside one PDF "line".
    lines = [Line("Header", 0.0, 0.01, 8), Line("first part\nsecond part", 0.2, 0.22, 10), Line("Footer", 0.99, 1.0, 8)]
    text, skip = assemble(lines, skip={0, 2})
    assert text.split("\n") == ["Header", "first part", "second part", "Footer"]
    assert skip == [0, 3]  # the footer is line 3, not line 2
    assert spoken_text(text, skip) == "first part\nsecond part"


def test_assemble_joins_hyphens_but_never_across_skipped_lines():
    lines = [Line("an experi-", 0.2, 0.22, 10), Line("ment here", 0.23, 0.25, 10), Line("Running head-", 0.01, 0.02, 8), Line("Body", 0.3, 0.32, 10)]
    text, skip = assemble(lines, skip={2})
    assert text == "an experiment here\nRunning head-\nBody"
    assert skip == [1]


def test_clean_chars_removes_control_characters_and_keeps_hyphens():
    # A NUL or soft hyphen at a line end is a hyphen: assemble() re-joins the word.
    text = clean_chars("medi\x00\neval and soft\xad\nhyphen, a NUL\x00 inside, a bell\x07, tab\tkept")
    assert text == "medi-\neval and soft-\nhyphen, a NUL inside, a bell, tab\tkept"
    lines = [Line(part, 0.1 * i, 0.1 * i + 0.05, 10) for i, part in enumerate(text.split("\n"))]
    assert assemble(lines, set())[0].startswith("medieval and softhyphen")
    assert clean_chars("con \x00") == "con-"  # a space before the hyphen is dropped


def test_a_garbled_text_layer_is_replaced_by_ocr():
    [page] = extract_pages(make_garbled_scan())
    assert page.used_ocr
    words = page.text.split()
    assert "ship" in words and "sailors" in words and "T" not in words  # not "T h e  s h i p"


def test_a_nul_in_the_text_layer_becomes_a_hyphen():
    # Only the text layer, so the NUL handling is what's tested (OCR would hide it).
    lines = next(extract_lines(make_garbled_scan(nul=True), text_mode="auto", garbled_threshold=1.0)).lines
    text = assemble(lines, set())[0]
    assert "\x00" not in text and "medieval history" in text


def test_good_text_is_not_ocrd_and_cant_get_worse():
    pdf = make_printed_pdf(2)
    auto = extract_pages(pdf)
    forced = extract_pages(pdf, text_mode="ocr")  # "Make text readable" OCRs every page...
    assert not any(p.used_ocr for p in auto)
    assert [p.text for p in forced] == [p.text for p in auto]  # ...but keeps the better (original) text
    assert not any(p.used_ocr for p in forced)
    assert all(p.ocr_layout is None for p in forced)  # the PDF has its own selectable text


def test_ocr_pages_remember_where_each_word_is():
    # make_scanned_pdf draws the words at x = 50 pt, baseline y = 100 pt, 28 pt
    # tall, on an A4 page (595 x 842 pt).
    [page] = extract_pages(make_scanned_pdf("The quick brown fox"))
    assert page.rotation == 0
    [line] = page.ocr_layout
    words = line["words"]
    assert [w[0] for w in words] == ["The", "quick", "brown", "fox"]
    assert words[0][1] == pytest.approx(50 / 595, abs=0.01)  # the first word starts where it was drawn
    assert all(left < right for _, left, right in words)
    assert all(a[2] < b[1] for a, b in zip(words, words[1:]))  # left to right, not overlapping
    assert 0.08 < line["top"] < line["bottom"] < 0.13  # around y = 100 / 842 = 0.12


def test_a_sideways_scan_is_turned_upright_before_ocr():
    with fitz.open(stream=make_sideways_scan(), filetype="pdf") as doc:
        lines, rotation = ocr_lines(doc[0])
    # The scan was turned 90 degrees counterclockwise, so it takes 90 clockwise to
    # put it back. Saved so the PDF view can turn the page the same way.
    assert rotation == 90
    assert lines[0].text == SHIPWRECK[0]  # read in the right order, starting at the top
    # Each line is a thin strip of the page. Read sideways, a "line" would run
    # down most of the page, and header/footer detection would skip real text.
    assert max(line.bottom - line.top for line in lines) < 0.05
