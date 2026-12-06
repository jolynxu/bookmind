"use client";

import { useEffect, useRef, useState } from "react";
import { api, type Citation } from "@/lib/api";

interface Exchange {
  question: string;
  text: string; // grows as the answer streams in
  citations?: Citation[]; // set when the answer is complete
  error?: string;
  stopped?: boolean; // the reader pressed Stop
}

export default function AskPanel({
  bookId,
  onCitationClick,
}: {
  bookId: number;
  onCitationClick: (page: number) => void;
}) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<Exchange[]>([]);
  const [loading, setLoading] = useState(false);
  const controllerRef = useRef<AbortController | null>(null); // to stop the current answer
  const historyRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true); // follow new text, unless the reader scrolled up

  // Leaving the page stops the answer, so the model doesn't keep working for nobody.
  useEffect(() => () => controllerRef.current?.abort(), []);

  // Keep the newest words in view while they stream in.
  useEffect(() => {
    const el = historyRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [history]);

  async function submit(e: { preventDefault: () => void }) {
    e.preventDefault();
    const q = question.trim();
    if (!q || loading) return;
    setQuestion("");
    setLoading(true);
    stickToBottom.current = true;
    const index = history.length; // this exchange's position in the list
    const update = (change: Partial<Exchange> | ((x: Exchange) => Partial<Exchange>)) =>
      setHistory((h) => h.map((x, i) => (i === index ? { ...x, ...(typeof change === "function" ? change(x) : change) } : x)));
    setHistory((h) => [...h, { question: q, text: "" }]);

    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const citations = await api.askStream(bookId, q, {
        onToken: (piece) => update((x) => ({ text: x.text + piece })),
        signal: controller.signal,
      });
      update({ citations });
    } catch (err) {
      if (controller.signal.aborted) update({ stopped: true });
      else update({ error: (err as Error).message });
    } finally {
      controllerRef.current = null;
      setLoading(false);
    }
  }

  return (
    // Lives inside the side panel's "Ask" tab (SidePanel provides the card).
    <div className="ask-panel">
      <div
        className="ask-history"
        ref={historyRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        }}
      >
        {history.length === 0 && (
          <p className="muted">Try &quot;Summarize chapter 2&quot; or &quot;Why did the character leave?&quot;</p>
        )}
        {history.map((x, i) => {
          const streaming = !x.citations && !x.error && !x.stopped;
          return (
            <div key={i} className="exchange">
              <p className="question">{x.question}</p>
              {streaming && !x.text && <p className="muted">Thinking…</p>}
              {x.text && (
                <p className="answer">
                  <AnswerText text={x.text} onCitationClick={onCitationClick} />
                  {streaming && <span className="caret" aria-hidden />}
                  {x.stopped && <span className="stopped"> (stopped)</span>}
                </p>
              )}
              {x.error && <p className="error">{x.error}</p>}
            </div>
          );
        })}
      </div>
      <form onSubmit={submit} className="ask-form">
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) submit(e); // Enter sends, Shift+Enter = new line
          }}
          placeholder="Ask a question…"
          rows={3}
        />
        {loading ? (
          <button type="button" className="stop-button" onClick={() => controllerRef.current?.abort()}>
            Stop
          </button>
        ) : (
          <button type="submit" disabled={!question.trim()}>
            Ask
          </button>
        )}
      </form>
    </div>
  );
}

// Turns "[p. 12]" in the answer into a button that jumps to page 12.
function AnswerText({ text, onCitationClick }: { text: string; onCitationClick: (page: number) => void }) {
  const parts = text.split(/(\[p\.\s*\d+\])/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = part.match(/^\[p\.\s*(\d+)\]$/);
        if (!match) return <span key={i}>{part}</span>;
        const page = Number(match[1]);
        return (
          <button key={i} className="citation" onClick={() => onCitationClick(page)}>
            p. {page}
          </button>
        );
      })}
    </>
  );
}
