"use client";

import { useEffect, useRef, useState } from "react";

// A text box for a highlight's note. There's no Save button: the note is saved
// when you click away (blur), press ⌘/Ctrl+Enter, or close the box.
export default function NoteEditor({
  value,
  onSave,
  onDone,
  autoFocus = false,
}: {
  value: string;
  onSave: (note: string) => void;
  onDone?: () => void;
  autoFocus?: boolean;
}) {
  const [draft, setDraft] = useState(value);

  // If the saved note changes elsewhere (e.g. edited in the Notes tab), show it.
  useEffect(() => setDraft(value), [value]);

  // Save on close too: a box removed from the page doesn't reliably get a
  // blur event first. Refs give the cleanup the latest values.
  const latest = useRef({ draft, value, onSave });
  useEffect(() => {
    latest.current = { draft, value, onSave };
  });
  useEffect(() => {
    return () => {
      const { draft, value, onSave } = latest.current;
      if (draft.trim() !== value.trim()) onSave(draft.trim());
    };
  }, []);

  function save() {
    if (draft.trim() !== value.trim()) onSave(draft.trim());
    onDone?.();
  }

  return (
    <textarea
      className="note-editor"
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={save}
      onKeyDown={(e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
          e.preventDefault();
          e.currentTarget.blur(); // blur saves
        }
      }}
      placeholder="Add a note… (saves automatically)"
      rows={3}
      autoFocus={autoFocus}
      aria-label="Note"
    />
  );
}
