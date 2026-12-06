"use client";

import { HIGHLIGHT_COLORS, type HighlightColor } from "@/lib/api";
import type { Anchor } from "@/lib/selection";
import Floating from "./Floating";

// Appears above selected text: pick a color to highlight it, or add a note.
export default function SelectionToolbar({
  at,
  onHighlight,
  onAddNote,
  onClose,
}: {
  at: Anchor;
  onHighlight: (color: HighlightColor) => void;
  onAddNote: () => void;
  onClose: () => void;
}) {
  return (
    <Floating at={at} placement="above" onClose={onClose} className="selection-toolbar">
      {/* preventDefault on mousedown: clicking a button would otherwise clear the selection */}
      <div className="toolbar-row" onMouseDown={(e) => e.preventDefault()} role="toolbar" aria-label="Highlight selection">
        {HIGHLIGHT_COLORS.map((color) => (
          <button
            key={color}
            className={`swatch hl-${color}`}
            onClick={() => onHighlight(color)}
            aria-label={`Highlight in ${color}`}
            title={`Highlight in ${color}`}
          />
        ))}
        <span className="toolbar-divider" />
        <button className="toolbar-note" onClick={onAddNote}>
          ✎ Note
        </button>
      </div>
    </Floating>
  );
}
