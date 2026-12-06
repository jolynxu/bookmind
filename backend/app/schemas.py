"""Pydantic models = the shape of JSON going in and out of the API."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TransferCodeOut(BaseModel):
    code: str  # e.g. "ABCD-EFGH"
    expires_at: datetime


class ClaimIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)


class ClaimOut(BaseModel):
    books: int  # how many books the library has now


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str | None
    status: str
    error: str | None
    page_count: int
    pages_processed: int
    text_mode: str  # "auto" or "ocr"
    created_at: datetime


class ReprocessIn(BaseModel):
    # None = keep the book's current mode (the library's Retry button sends nothing).
    text_mode: Literal["auto", "ocr"] | None = None


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    text: str
    used_ocr: bool
    skip_lines: list[int]  # lines that are headers/footers/page numbers/footnotes
    rotation: int  # degrees clockwise to show the scan upright
    # OCR'd pages: [{"top", "bottom", "words": [[text, left, right], ...]}, ...]
    ocr_layout: list[dict] | None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class Citation(BaseModel):
    page: int
    snippet: str


class AskOut(BaseModel):
    answer: str
    citations: list[Citation]


class QuizQuestion(BaseModel):
    question: str = Field(min_length=1)
    choices: list[str] = Field(min_length=4, max_length=4)  # exactly 4 options
    answer: int = Field(ge=0, le=3)  # index of the correct choice


class QuizOut(BaseModel):
    page: int
    questions: list[QuizQuestion]



class VoiceOut(BaseModel):
    id: str  # e.g. "en_US-ryan-medium": what to send as ?voice=
    label: str  # e.g. "Ryan (US, male)": what to show


class VoicesOut(BaseModel):
    default: str
    voices: list[VoiceOut]


HighlightColor = Literal["yellow", "green", "blue", "pink"]


class AnnotationIn(BaseModel):
    page_number: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=5000)  # the highlighted words
    prefix: str = Field(default="", max_length=200)  # text just before, to tell repeats apart
    suffix: str = Field(default="", max_length=200)  # text just after
    note: str = Field(default="", max_length=5000)
    color: HighlightColor = "yellow"


class AnnotationUpdate(BaseModel):
    # Both optional: send only what changed.
    note: str | None = Field(default=None, max_length=5000)
    color: HighlightColor | None = None


class AnnotationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    page_number: int
    quote: str
    prefix: str
    suffix: str
    note: str
    color: str
    created_at: datetime
    updated_at: datetime
