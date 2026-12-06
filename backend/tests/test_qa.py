"""Q&A helpers that don't need a database: citations and the SSE format."""
import json

from app.services.qa import Passage, make_citations, sse


def test_citations_only_for_retrieved_pages_best_snippet_first():
    passages = [Passage(3, "best chunk on page 3"), Passage(7, "page 7"), Passage(3, "weaker chunk on page 3")]
    citations = make_citations("Yes [p. 7], and [p. 3]. Also [p. 99] [p. 7].", passages)
    # In the order cited, no duplicates, and page 99 (never retrieved) is dropped.
    assert [(c.page, c.snippet) for c in citations] == [(7, "page 7"), (3, "best chunk on page 3")]


def test_sse_event_survives_line_breaks_in_the_text():
    event = sse("token", {"text": "line one\n\nline two"})
    # A blank line ends an SSE event, so the text's line breaks must be escaped.
    assert event.count("\n\n") == 1 and event.endswith("\n\n")
    name, data = event.strip().split("\n")
    assert name == "event: token"
    assert json.loads(data.removeprefix("data: ")) == {"text": "line one\n\nline two"}
