"use client";

import { useState } from "react";
import type { Annotation, AnnotationPatch } from "@/lib/api";
import { matches, splitMatches, squash } from "@/lib/search";
import NoteEditor from "./NoteEditor";

// Every highlight and note in the book, grouped by page. Click one to go there.
// The search box filters by the highlighted words and the note text.
export default function NotesPanel({
  annotations,
  pageNumber,
  missing,
  exportUrl,
  onGo,
  onUpdate,
  onRemove,
}: {
  annotations: Annotation[]; // already sorted by page
  pageNumber: number;
  missing: number[]; // ids on the current page that the current view couldn't show
  exportUrl: (format: "docx" | "pdf") => string; // download them all as Word or PDF
  onGo: (page: number) => void;
  onUpdate: (id: number, patch: AnnotationPatch) => void;
  onRemove: (id: number) => void;
}) {
  const [query, setQuery] = useState("");

  if (annotations.length === 0) {
    return (
      <p className="muted notes-empty">
        Select text on the page to highlight it. Click a highlight to add a note. They&apos;ll all be listed here.
      </p>
    );
  }

  const shown = annotations.filter((a) => matches(query, a.quote, a.note));
  const pages = new Map<number, Annotation[]>();
  for (const a of shown) pages.set(a.page_number, [...(pages.get(a.page_number) ?? []), a]);

  return (
    <>
      <p className="notes-export">
        Download notes:{" "}
        <a href={exportUrl("docx")} download>
          Word
        </a>
        {" · "}
        <a href={exportUrl("pdf")} download>
          PDF
        </a>
      </p>
      <input
        type="search"
        className="search-input"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search highlights and notes…"
        aria-label="Search highlights and notes"
      />
      {query.trim() && (
        <p className="muted search-count">
          {shown.length === 0 ? `No notes match “${query.trim()}”.` : `${shown.length} of ${annotations.length} match`}
        </p>
      )}
      <div className="notes-list">
        {[...pages].map(([page, items]) => (
          <section key={page}>
            <button className={`notes-page ${page === pageNumber ? "current" : ""}`} onClick={() => onGo(page)}>
              Page {page}
              {page === pageNumber && " · you're here"}
            </button>
            {items.map((a) => (
              <NoteItem
                key={a.id}
                annotation={a}
                query={query}
                hidden={page === pageNumber && missing.includes(a.id)}
                onGo={() => onGo(page)}
                onUpdate={(patch) => onUpdate(a.id, patch)}
                onRemove={() => onRemove(a.id)}
              />
            ))}
          </section>
        ))}
      </div>
    </>
  );
}

// Text with the search words wrapped in <mark>.
function Hits({ text, query }: { text: string; query: string }) {
  return (
    <>
      {splitMatches(text, query).map((part, i) =>
        part.hit ? (
          <mark key={i} className="search-hit">
            {part.text}
          </mark>
        ) : (
          part.text
        ),
      )}
    </>
  );
}

function NoteItem({
  annotation: a,
  query,
  hidden,
  onGo,
  onUpdate,
  onRemove,
}: {
  annotation: Annotation;
  query: string;
  hidden: boolean;
  onGo: () => void;
  onUpdate: (patch: AnnotationPatch) => void;
  onRemove: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const saving = a.id < 0; // not saved yet: wait for the real id

  return (
    <article className={`note-item hl-${a.color}`}>
      <button className="note-quote" onClick={onGo} title="Go to this page">
        &ldquo;
        <Hits text={squash(a.quote)} query={query} />
        &rdquo;
      </button>
      {hidden && <p className="muted note-hidden">Not found in this view (try the other one)</p>}
      {editing ? (
        <NoteEditor value={a.note} onSave={(note) => onUpdate({ note })} onDone={() => setEditing(false)} autoFocus />
      ) : (
        a.note && (
          <p className="note-text">
            <Hits text={a.note} query={query} />
          </p>
        )
      )}
      {!editing && (
        <div className="note-item-actions">
          <button className="link" onClick={() => setEditing(true)} disabled={saving}>
            {a.note ? "Edit note" : "Add note"}
          </button>
          <button className="link danger" onClick={onRemove} disabled={saving}>
            Delete
          </button>
        </div>
      )}
    </article>
  );
}
