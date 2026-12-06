"use client";

import { useState } from "react";
import { api, type Quiz } from "@/lib/api";

// "Quiz me on this page": ask the LLM for questions, let the reader answer,
// then reveal which answers were right. The parent renders this with
// key={pageNumber}, so turning the page starts a fresh, empty quiz.
export default function QuizPanel({ bookId, pageNumber }: { bookId: number; pageNumber: number }) {
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [picks, setPicks] = useState<(number | null)[]>([]); // the reader's choice per question
  const [revealed, setRevealed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const q = await api.quiz(bookId, pageNumber);
      setQuiz(q);
      setPicks(q.questions.map(() => null));
      setRevealed(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  function pick(question: number, choice: number) {
    setPicks((p) => p.map((old, i) => (i === question ? choice : old)));
  }

  const allAnswered = picks.length > 0 && picks.every((p) => p !== null);
  const score = quiz ? quiz.questions.filter((q, i) => picks[i] === q.answer).length : 0;

  return (
    <section className="card quiz">
      <div className="quiz-header">
        <h2>Quiz</h2>
        <button onClick={load} disabled={loading}>
          {loading ? "Writing questions…" : quiz ? "New quiz" : "Quiz me on this page"}
        </button>
      </div>
      {loading && <p className="muted">The model is reading the page. This takes about 10 seconds.</p>}
      {error && <p className="error">{error}</p>}

      {quiz &&
        !loading &&
        quiz.questions.map((q, i) => (
          <fieldset key={i} className="quiz-question" disabled={revealed}>
            <legend>
              {i + 1}. {q.question}
            </legend>
            {q.choices.map((choice, c) => {
              // After revealing: green for the right answer, red for a wrong pick.
              const mark = !revealed ? "" : c === q.answer ? "correct" : c === picks[i] ? "wrong" : "";
              return (
                <label key={c} className={`quiz-choice ${mark}`}>
                  <input type="radio" name={`quiz-${i}`} checked={picks[i] === c} onChange={() => pick(i, c)} />
                  {choice}
                </label>
              );
            })}
          </fieldset>
        ))}

      {quiz &&
        !loading &&
        (revealed ? (
          <p className="quiz-score">
            You got {score} of {quiz.questions.length} right.
          </p>
        ) : (
          <button onClick={() => setRevealed(true)} disabled={!allAnswered}>
            Check answers
          </button>
        ))}
    </section>
  );
}
