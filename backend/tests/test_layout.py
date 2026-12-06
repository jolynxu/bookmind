"""Finding headers, footers, page numbers and footnotes (pure functions, no PDFs)."""
from app.services.layout import Line, find_skippable, repeat_key

BODY = "It was the best of times, it was the worst of times, it was the age of wisdom"  # 78 chars
_counter = iter(range(1_000_000))


def body(top: float, size: float = 10.0) -> Line:
    # Every body line is different, like real text (so it never "repeats").
    # Vary letters, not digits: the repeat check treats all numbers as equal.
    word = "".join(chr(ord("a") + int(d)) for d in str(next(_counter)))
    return Line(f"{BODY} {word}.", top, top + 0.02, size)


def page(*extra: Line, size: float = 10.0) -> list[Line]:
    """A normal page: 5 body lines (enough text to judge sizes) plus extra lines."""
    return [body(0.15 + 0.1 * i, size) for i in range(5)] + list(extra)


def texts_skipped(pages: list[list[Line]]) -> list[list[str]]:
    return [[lines[i].text for i in sorted(skip)] for lines, skip in zip(pages, find_skippable(pages))]


def test_small_running_header_and_page_number_are_skipped():
    # Like Luther: "The Protestant Reformation" + page number, small, at the top.
    pages = [page(Line("The Protestant Reformation", 0.04, 0.06, 8.5), Line(str(100 + n), 0.94, 0.96, 10)) for n in range(2)]
    assert texts_skipped(pages) == [["The Protestant Reformation", "100"], ["The Protestant Reformation", "101"]]


def test_print_header_and_footer_are_skipped():
    # Like Alice printed from a browser: title/URL on top, "10 of 49" + date at the bottom.
    furniture = [
        Line("Alice's Adventures in Wonderland | Project Gutenberg", 0.0, 0.02, 10),
        Line("https://www.gutenberg.org/cache/epub/11/pg11-images.html", 0.0, 0.02, 10),
        Line("10 of 49", 0.98, 0.995, 10),
        Line("12/5/26, 12:59 PM", 0.98, 0.995, 10),
    ]
    [skipped] = texts_skipped([page(*furniture, size=10.8)])  # body text is 10.8 pt, furniture 10 pt
    assert skipped == [line.text for line in furniture]


def test_chapter_title_and_body_text_near_the_edge_are_kept():
    pages = [
        page(
            Line("CHAPTER III.", 0.05, 0.08, 18.9),  # top, but BIGGER than the body: a heading
            body(0.93),  # a normal body line that just reaches the bottom margin
        )
        for _ in range(4)  # even repeated on every page, the chapter title stays
    ]
    assert texts_skipped(pages) == [[], [], [], []]


def test_small_text_outside_the_margin_is_kept():
    # A small-print epigraph under a chapter title is part of the book.
    [skipped] = texts_skipped([page(Line("Who in the world am I?", 0.2, 0.22, 8))])
    assert skipped == []


def test_footnotes_at_the_bottom_are_skipped_but_not_small_text_above_the_body():
    footnotes = [Line("1 Rom. 13:1.", 0.86, 0.88, 8), Line("2 See the Twelve Articles.", 0.89, 0.91, 8)]
    [skipped] = texts_skipped([page(Line("(a small caption above)", 0.12, 0.14, 8), *footnotes)])
    assert skipped == ["1 Rom. 13:1.", "2 See the Twelve Articles."]


def test_small_print_verse_touching_the_margin_is_kept():
    # A poem in smaller type that happens to run into the bottom margin: its
    # lines sit right next to each other, unlike a footer, which stands apart.
    verse = [Line("How cheerfully he seems to grin,", 0.900, 0.913, 9.7), Line("How neatly spread his claws,", 0.914, 0.927, 9.7),
             Line("And welcome little fishes in", 0.928, 0.941, 9.7), Line("With gently smiling jaws!", 0.942, 0.955, 9.7)]
    [skipped] = texts_skipped([page(*verse, size=10.8)])
    assert skipped == []


def test_small_print_without_a_footnote_marker_is_kept():
    # Alice's "Mouse's Tale" is a poem in small print at the bottom of a page.
    # Small enough to look like footnotes (8 pt vs 10 pt body), but no marker.
    poem = [Line("judge, I'll", 0.85, 0.86, 8), Line("be jury,'", 0.87, 0.88, 8), Line("Said cunning old Fury", 0.89, 0.9, 8)]
    [skipped] = texts_skipped([page(*poem)])
    assert skipped == []


def test_same_size_header_counts_only_if_it_repeats():
    header = lambda n: Line(f"Friendly Admonition to Peace / {n}", 0.04, 0.06, 10)  # same size as the body
    three = [page(header(n)) for n in (105, 107, 109)]
    two = [page(header(n)) for n in (105, 107)] + [page()]
    assert all(skipped for skipped in texts_skipped(three))  # repeats on 3 pages: a running head
    assert texts_skipped(two) == [[], [], []]  # only twice: could be real text, keep it


def test_repeat_key_ignores_ocr_spacing_and_page_numbers():
    assert repeat_key("T h e ‘Protestant Reform ation") == repeat_key('The "Protestant Reformation')
    assert repeat_key("Friendly Admonition to Peace / 105") == repeat_key("Friendly Admonition to Peace / 107")


def test_a_one_page_title_book_keeps_its_title_and_author():
    # Nothing to compare with: the author line is the "body" size, so only the page number goes.
    title_page = [Line("ALICE", 0.3, 0.35, 30), Line("by Lewis Carroll", 0.04, 0.06, 9), Line("iii", 0.95, 0.97, 9)]
    assert texts_skipped([title_page]) == [["iii"]]


def test_short_pages_measure_against_the_whole_book():
    # A chapter's last page with just a few lines: its page number (10 pt) must
    # be compared with the book's 10 pt body text, not with the tiny header.
    last = [Line("The end.", 0.15, 0.17, 10), Line("Running head", 0.04, 0.06, 8), Line("23", 0.95, 0.97, 10)]
    assert texts_skipped([page(), page(), last])[2] == ["Running head", "23"]
