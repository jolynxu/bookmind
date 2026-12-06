"""'Quiz me on this page': the LLM writes multiple-choice questions as JSON.

The model's reply is untrusted input. Small local models sometimes return
broken JSON, 3 choices instead of 4, or an answer index that doesn't exist,
so every question is validated with Pydantic and bad ones are dropped.
"""
import json
import random

from pydantic import ValidationError

from app.schemas import QuizQuestion
from app.services import ai

SYSTEM_PROMPT = (
    "You write reading-comprehension quizzes. Use ONLY facts stated in the page "
    "you are given. Reply with JSON only, in exactly this shape:\n"
    '{"questions": [{"question": "...", "choices": ["...", "...", "...", "..."], "answer": 0}]}\n'
    "Each question has exactly 4 different choices. \"answer\" is the 0-based "
    "index of the one correct choice."
)

MAX_PAGE_CHARS = 6000  # keeps the prompt small even for a dense page


class QuizError(Exception):
    """The model's reply couldn't be turned into a usable quiz."""


def build_prompt(page_text: str, n: int) -> str:
    return f"Write {n} questions about this page.\n\nPage:\n{page_text[:MAX_PAGE_CHARS]}"


def shuffle_choices(q: QuizQuestion) -> QuizQuestion:
    # LLMs tend to put the right answer first; shuffling stops "always pick A" from working.
    correct = q.choices[q.answer]
    choices = q.choices[:]
    random.shuffle(choices)
    return QuizQuestion(question=q.question, choices=choices, answer=choices.index(correct))


def parse_quiz(raw: str, n: int) -> list[QuizQuestion]:
    """Turn the model's raw reply into at most n valid questions."""
    try:
        items = json.loads(raw)["questions"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise QuizError("The model's reply wasn't a quiz in the expected JSON format") from exc
    if not isinstance(items, list):
        raise QuizError("The model's reply had no list of questions")

    questions = []
    for item in items:
        try:
            q = QuizQuestion.model_validate(item)
        except ValidationError:
            continue  # skip a malformed question but keep the good ones
        if len(set(q.choices)) == 4:  # duplicate choices would make the answer ambiguous
            questions.append(shuffle_choices(q))

    if not questions:
        raise QuizError("The model didn't produce any usable questions")
    return questions[:n]


def make_quiz(page_text: str, n: int = 3) -> list[QuizQuestion]:
    return parse_quiz(ai.answer_json(SYSTEM_PROMPT, build_prompt(page_text, n)), n)
