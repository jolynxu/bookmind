"""How readable is a page's text? Used to decide whether to OCR a page.

Many scanned books come with a hidden text layer made by someone else's OCR,
and it can be poor: letters spaced apart ("T h e T r o t est a n t"), junk
symbols ("¿Admonition"), or codes like "(cid:12)" from fonts the PDF can't
decode. A person sees at once that this is broken; this module does the same
with a simple, explainable score: the share of words that look broken.

No dictionary is needed: real text (in any topic) is mostly made of normal
words and punctuation, so even a few percent of broken-looking words is a
strong sign something is wrong.
"""
import re
from collections.abc import Sequence

from app.services.layout import Line

MIN_WORDS = 20  # fewer words than this: too little text to judge
PUNCTUATION = set(".,;:!?'\"()[]{}-–—‒‐’‘“”«»/\\|&%$#@*+=<>…·•°§")
SINGLE_LETTER_WORDS = {"a", "A", "I", "O"}
# OCR has to beat the text layer by at least this much (2 broken words per
# 1,000). A good digital PDF's own text is exact; tiny differences are noise.
MARGIN = 0.002
CID = re.compile(r"\(cid:\d+\)")  # a glyph the PDF couldn't map to a letter


def words_of(lines: Sequence[Line]) -> list[str]:
    return " ".join(line.text for line in lines).split()


def looks_broken(word: str) -> bool:
    if CID.search(word):
        return True
    if any(not (ch.isalnum() or ch in PUNCTUATION) for ch in word):
        return True  # odd symbols or invisible characters
    # A lone letter: "a" and "I" are words; "T h e" is a spaced-out word.
    return len(word) == 1 and word.isalpha() and word not in SINGLE_LETTER_WORDS


def garble_score(lines: Sequence[Line]) -> float:
    """Share of the page's words that look broken: about 0.00-0.02 for good
    text, much higher for a bad text layer. Short pages score 0."""
    words = words_of(lines)
    if len(words) < MIN_WORDS:
        return 0.0
    return sum(looks_broken(w) for w in words) / len(words)


def letters_of(lines: Sequence[Line]) -> int:
    return sum(ch.isalnum() for line in lines for ch in line.text)


def ocr_is_better(layer: Sequence[Line], ocr: Sequence[Line]) -> bool:
    """Keep the OCR text only if it reads better than the text layer. It must
    also have found most of the text: an OCR pass that read almost nothing
    would score 0 ("too short to judge") without being better. Letters are
    counted, not words: "T h e" is 3 words but still 3 letters."""
    if letters_of(ocr) < 0.5 * letters_of(layer):
        return False
    return garble_score(ocr) < garble_score(layer) - MARGIN  # a tie keeps the text layer
