"use client";

import { HIGHLIGHT_COLORS, type Annotation, type AnnotationPatch } from "@/lib/api";
import type { Anchor } from "@/lib/selection";
import Floating from "./Floating";
import NoteEditor from "./NoteEditor";

// Opens when you click a highlight: write a note, change the color, or delete it.
export default function AnnotationPopover({
  annotation,
  at,
  autoFocus,
  onChange,
  onDelete,
  onClose,
}: {
  annotation: Annotation;
  at: Anchor;
  autoFocus: boolean;
  onChange: (patch: AnnotationPatch) => void;
  onDelete: () => void;
  onClose: () => void;
}) {
  return (
    <Floating at={at} placement="below" onClose={onClose} className="note-popover">
      <NoteEditor value={annotation.note} onSave={(note) => onChange({ note })} autoFocus={autoFocus} />
      <div className="note-actions">
        <div className="swatches" role="group" aria-label="Highlight color">
          {HIGHLIGHT_COLORS.map((color) => (
            <button
              key={color}
              className={`swatch hl-${color} ${annotation.color === color ? "selected" : ""}`}
              aria-pressed={annotation.color === color}
              aria-label={color}
              title={color}
              onClick={() => onChange({ color })}
            />
          ))}
        </div>
        <button className="link danger" onClick={onDelete}>
          Delete
        </button>
      </div>
    </Floating>
  );
}
