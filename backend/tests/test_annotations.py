"""Highlights + notes: create, list, edit, delete, and what happens around them."""
import io

import fitz
import pytest
from docx import Document

from tests.test_api import set_status, upload

HIGHLIGHT = {
    "page_number": 2,
    "quote": "light the great lamp",
    "prefix": "climbed the stairs to ",
    "suffix": ".",
    "note": "Foreshadowing?",
    "color": "green",
}


def url(book_id: int, annotation_id: int | None = None) -> str:
    base = f"/books/{book_id}/annotations"
    return base if annotation_id is None else f"{base}/{annotation_id}"


def test_create_list_update_delete(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]

    created = client.post(url(book_id), json=HIGHLIGHT)
    assert created.status_code == 201
    a = created.json()
    assert {k: a[k] for k in HIGHLIGHT} == HIGHLIGHT
    assert client.get(url(book_id)).json() == [a]

    edited = client.patch(url(book_id, a["id"]), json={"note": "Definitely foreshadowing."})
    assert edited.status_code == 200
    assert edited.json()["note"] == "Definitely foreshadowing."
    assert edited.json()["color"] == "green"  # fields not sent stay unchanged

    assert client.patch(url(book_id, a["id"]), json={"color": "pink"}).json()["color"] == "pink"

    assert client.delete(url(book_id, a["id"])).status_code == 204
    assert client.get(url(book_id)).json() == []


def test_defaults_and_page_order(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    client.post(url(book_id), json={"page_number": 3, "quote": "stormy night"})
    client.post(url(book_id), json={"page_number": 1, "quote": "lighthouse keeper"})

    listed = client.get(url(book_id)).json()
    assert [a["page_number"] for a in listed] == [1, 3]  # sorted by page, not creation order
    assert listed[0]["color"] == "yellow"  # a plain highlight: default color, empty note
    assert listed[0]["note"] == ""


def test_rejects_invalid_annotations(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]  # 3 pages
    assert client.post(url(book_id), json={**HIGHLIGHT, "color": "purple"}).status_code == 422
    assert client.post(url(book_id), json={**HIGHLIGHT, "quote": ""}).status_code == 422
    assert client.post(url(book_id), json={**HIGHLIGHT, "page_number": 0}).status_code == 422
    assert client.post(url(book_id), json={**HIGHLIGHT, "page_number": 4}).status_code == 422  # past the last page

    a = client.post(url(book_id), json=HIGHLIGHT).json()
    assert client.patch(url(book_id, a["id"]), json={"color": "purple"}).status_code == 422


def test_missing_book_or_annotation_gives_404(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    other_book = upload(client, sample_pdf).json()["id"]
    a = client.post(url(book_id), json=HIGHLIGHT).json()

    assert client.get(url(999)).status_code == 404
    assert client.post(url(999), json=HIGHLIGHT).status_code == 404
    assert client.patch(url(book_id, 999), json={"note": "x"}).status_code == 404
    # The annotation exists, but under another book: it must not be reachable from there.
    assert client.patch(url(other_book, a["id"]), json={"note": "x"}).status_code == 404
    assert client.delete(url(other_book, a["id"])).status_code == 404
    assert client.get(url(book_id)).json()[0]["note"] == HIGHLIGHT["note"]  # untouched


def test_deleting_a_book_deletes_its_annotations(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    client.post(url(book_id), json=HIGHLIGHT)
    client.delete(f"/books/{book_id}")

    new_book = upload(client, sample_pdf).json()["id"]
    assert client.get(url(new_book)).json() == []  # nothing left over in the table


def test_annotations_survive_reprocessing(client, sample_pdf):
    # Reprocessing deletes and recreates every page row; annotations are
    # anchored by quote + page number, so they must not be affected.
    book_id = upload(client, sample_pdf).json()["id"]
    a = client.post(url(book_id), json=HIGHLIGHT).json()
    set_status(book_id, "failed", "pretend")
    assert client.post(f"/books/{book_id}/reprocess").status_code == 202
    assert client.get(url(book_id)).json() == [a]


# ---------- export as Word / PDF ----------


def add_three_notes(client, book_id: int) -> None:
    client.post(url(book_id), json={**HIGHLIGHT, "page_number": 3, "quote": "the end", "note": ""})
    client.post(url(book_id), json=HIGHLIGHT)  # page 2, with a note
    client.post(url(book_id), json={**HIGHLIGHT, "quote": "line one\nline two", "note": "  ", "color": "pink"})


def test_export_as_word(client, sample_pdf):
    book_id = upload(client, sample_pdf, name="The_Lighthouse.pdf", author="A. Keeper").json()["id"]
    add_three_notes(client, book_id)

    res = client.get(f"{url(book_id)}/export", params={"format": "docx"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert res.headers["content-disposition"] == "attachment; filename*=UTF-8''The%20Lighthouse%20-%20notes.docx"

    paragraphs = [(p.style.name, p.text) for p in Document(io.BytesIO(res.content)).paragraphs]
    assert paragraphs[0] == ("Title", "Notes: The Lighthouse")
    assert paragraphs[1] == ("Normal", "by A. Keeper")
    assert paragraphs[2][1].endswith("· 3 highlights")
    # Page order (page 2 before page 3), each page once, notes under their quotes.
    assert paragraphs[3:] == [
        ("Heading 2", "Page 2"),
        ("Quote", "light the great lamp"),
        ("Normal", "Foreshadowing?"),
        ("Quote", "line one\nline two"),
        ("Heading 2", "Page 3"),
        ("Quote", "the end"),
    ]
    # Each quote is highlighted in its color, as in the app.
    quotes = [p for p in Document(io.BytesIO(res.content)).paragraphs if p.style.name == "Quote"]
    colors = [q.runs[0].font.highlight_color for q in quotes]
    assert [c.name for c in colors] == ["BRIGHT_GREEN", "PINK", "BRIGHT_GREEN"]


def test_export_as_pdf(client, sample_pdf):
    book_id = upload(client, sample_pdf, name="The_Lighthouse.pdf", author="A. Keeper").json()["id"]
    add_three_notes(client, book_id)

    res = client.get(f"{url(book_id)}/export", params={"format": "pdf"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"] == "attachment; filename*=UTF-8''The%20Lighthouse%20-%20notes.pdf"

    with fitz.open(stream=res.content, filetype="pdf") as pdf:
        text = "".join(page.get_text() for page in pdf)
    order = ["Notes: The Lighthouse", "by A. Keeper", "3 highlights", "Page 2", "light the great lamp",
             "Foreshadowing?", "line one", "line two", "Page 3", "the end"]
    positions = [text.find(piece) for piece in order]
    assert -1 not in positions, text
    assert positions == sorted(positions)  # everything there, in reading order


def test_long_exports_get_more_pdf_pages(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    for i in range(60):
        client.post(url(book_id), json={**HIGHLIGHT, "quote": f"highlight number {i}", "note": "a note " * 20})
    res = client.get(f"{url(book_id)}/export", params={"format": "pdf"})
    with fitz.open(stream=res.content, filetype="pdf") as pdf:
        assert pdf.page_count > 1
        assert "highlight number 59" in "".join(page.get_text() for page in pdf)


def test_text_in_notes_is_never_html(client, sample_pdf):
    # The PDF is built from HTML: a note containing tags must show as text.
    book_id = upload(client, sample_pdf).json()["id"]
    client.post(url(book_id), json={**HIGHLIGHT, "note": "<b>not bold</b> & <script>x</script>"})
    res = client.get(f"{url(book_id)}/export", params={"format": "pdf"})
    with fitz.open(stream=res.content, filetype="pdf") as pdf:
        assert "<b>not bold</b> & <script>x</script>" in pdf[0].get_text().replace("\n", " ")


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
def test_export_with_no_notes(client, sample_pdf, fmt):
    book_id = upload(client, sample_pdf).json()["id"]
    res = client.get(f"{url(book_id)}/export", params={"format": fmt})
    assert res.status_code == 200
    if fmt == "docx":
        text = "\n".join(p.text for p in Document(io.BytesIO(res.content)).paragraphs)
    else:
        with fitz.open(stream=res.content, filetype="pdf") as pdf:
            text = pdf[0].get_text()
    assert "0 highlights" in text and "No highlights yet." in text


def test_export_needs_a_known_format(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.get(f"{url(book_id)}/export").status_code == 422  # no format
    assert client.get(f"{url(book_id)}/export", params={"format": "md"}).status_code == 422


def test_export_is_only_for_the_owner(make_client, sample_pdf):
    owner = make_client()
    book_id = upload(owner, sample_pdf).json()["id"]
    assert make_client().get(f"{url(book_id)}/export", params={"format": "pdf"}).status_code == 404
