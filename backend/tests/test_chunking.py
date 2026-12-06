import pytest

from app.services.chunking import chunk_pages, split_text


def test_short_text_is_one_chunk():
    assert split_text("hello world", size=100, overlap=10) == ["hello world"]


def test_empty_text_has_no_chunks():
    assert split_text("   \n  ") == []


def test_chunks_respect_size_and_overlap():
    text = " ".join(f"word{i}" for i in range(500))
    chunks = split_text(text, size=200, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    # consecutive chunks share some text (the overlap)
    assert chunks[0][-20:].split()[-1] in chunks[1]


def test_chunks_do_not_split_words():
    text = " ".join(["supercalifragilistic"] * 50)
    for chunk in split_text(text, size=100, overlap=20):
        assert all(w == "supercalifragilistic" for w in chunk.split())


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        split_text("abc", size=10, overlap=10)


def test_chunk_pages_keeps_page_numbers():
    chunks = chunk_pages([(1, "first page"), (2, "second page")], size=100, overlap=10)
    assert [(c.page_number, c.text) for c in chunks] == [(1, "first page"), (2, "second page")]
