"""'Quiz me on this page': parsing the LLM's JSON, and the endpoint."""
import json

import pytest

from app.services import ai
from app.services.quiz import QuizError, parse_quiz
from tests.test_api import upload

GOOD = {
    "question": "Who climbs the stairs every evening?",
    "choices": ["The keeper", "A sailor", "The captain", "A gull"],
    "answer": 0,
}


def quiz_json(*questions) -> str:
    return json.dumps({"questions": list(questions)})


# ---------- parsing the model's reply ----------

def test_correct_answer_survives_shuffling():
    for _ in range(20):  # shuffling is random, so check many times
        [q] = parse_quiz(quiz_json(GOOD), n=3)
        assert sorted(q.choices) == sorted(GOOD["choices"])
        assert q.choices[q.answer] == "The keeper"


def test_bad_questions_are_dropped_good_ones_kept():
    bad = [
        {**GOOD, "choices": ["a", "b", "c"]},  # only 3 choices
        {**GOOD, "answer": 4},  # points at a choice that doesn't exist
        {**GOOD, "choices": ["x", "x", "y", "z"]},  # duplicate choices: ambiguous
        {"question": "missing fields"},
        "not even an object",
    ]
    assert len(parse_quiz(quiz_json(*bad, GOOD), n=3)) == 1


def test_at_most_n_questions():
    assert len(parse_quiz(quiz_json(*[GOOD] * 5), n=3)) == 3


@pytest.mark.parametrize(
    "raw",
    [
        "Sure! Here is your quiz:",  # not JSON at all
        "[]",  # JSON, but not an object
        '{"other": []}',  # no "questions" key
        '{"questions": "nope"}',  # "questions" isn't a list
        quiz_json({"question": "bad"}),  # a list, but nothing valid in it
    ],
)
def test_unusable_replies_raise_quiz_error(raw):
    with pytest.raises(QuizError):
        parse_quiz(raw, n=3)


# ---------- the endpoint ----------

def test_quiz_uses_the_requested_page(client, sample_pdf, monkeypatch):
    prompts = []

    def spy(system_prompt, user_prompt):
        prompts.append(user_prompt)
        return quiz_json(GOOD, GOOD, GOOD)

    monkeypatch.setattr(ai, "answer_json", spy)
    book_id = upload(client, sample_pdf).json()["id"]

    res = client.post(f"/books/{book_id}/pages/2/quiz")
    assert res.status_code == 200
    body = res.json()
    assert body["page"] == 2
    assert len(body["questions"]) == 3
    assert "light the great lamp" in prompts[0]  # page 2's text went to the model
    assert "ship crashed" not in prompts[0]  # ...and not page 3's


def test_unusable_llm_reply_gives_502(client, sample_pdf, monkeypatch):
    monkeypatch.setattr(ai, "answer_json", lambda system_prompt, user_prompt: "Sure! Here is your quiz:")
    book_id = upload(client, sample_pdf).json()["id"]
    res = client.post(f"/books/{book_id}/pages/1/quiz")
    assert res.status_code == 502
    assert "JSON" in res.json()["detail"]


def test_quiz_missing_page_or_book_gives_404(client, sample_pdf):
    book_id = upload(client, sample_pdf).json()["id"]
    assert client.post(f"/books/{book_id}/pages/99/quiz").status_code == 404
    assert client.post("/books/999/pages/1/quiz").status_code == 404
