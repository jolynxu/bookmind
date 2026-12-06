"""Scoring how readable a page's text is (pure functions, no PDFs)."""
from app.services.layout import Line
from app.services.text_quality import garble_score, looks_broken, ocr_is_better

PROSE = "It was the best of times, it was the worst of times; I said: a tale (of two cities) | p. 12."


def lines(*texts: str) -> list[Line]:
    return [Line(t, 0.1 * i, 0.1 * i + 0.05, 10) for i, t in enumerate(texts)]


def test_normal_prose_scores_zero():
    assert garble_score(lines(PROSE, PROSE)) == 0.0


def test_broken_text_layers_score_high():
    spaced = "T h e T r o t est a n t R e fo r m a t io n and the reasons for it were many and varied"
    assert garble_score(lines(spaced, PROSE)) > 0.2
    assert garble_score(lines("(cid:12)(cid:7) " * 10, PROSE)) > 0.2
    assert all(looks_broken(w) for w in ["¿Admonition", "i^", "\ufffd", "T", "(cid:3)"])
    assert not any(looks_broken(w) for w in ["a", "I", "O", "Luther's", "[1523]", "12.", "well-known", "\u201cYes,\u201d"])


def test_a_short_page_is_too_short_to_judge():
    assert garble_score(lines("T h e")) == 0.0


def test_ocr_must_clearly_beat_the_text_layer():
    garbled = lines("T h e s h i p c r a s h e d " * 4, PROSE)
    clean = lines("The ship crashed " * 4, PROSE)
    assert ocr_is_better(garbled, clean)
    assert not ocr_is_better(clean, garbled)
    assert not ocr_is_better(clean, clean)  # a tie keeps the text layer
    # An OCR pass that found almost nothing isn't "better", even with a 0 score.
    assert not ocr_is_better(garbled, lines("The ship"))
