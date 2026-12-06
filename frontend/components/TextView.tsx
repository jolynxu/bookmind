"use client";

import { useEffect, useMemo, useRef } from "react";
import type { Annotation, Page } from "@/lib/api";
import { findQuote } from "@/lib/anchoring";
import { anchorOf, useTextSelection, type Anchor, type PendingSelection, type TextIndex } from "@/lib/selection";

interface Piece {
  start: number; // position in page.text
  end: number;
  annotation?: Annotation; // set if this piece is highlighted
}

// The page's extracted text, with highlights drawn as <mark> elements.
export default function TextView({
  page,
  annotations,
  onSelect,
  onHighlightClick,
  onMissing,
}: {
  page: Page | null;
  annotations: Annotation[]; // this page's annotations
  onSelect: (selection: PendingSelection | null) => void;
  onHighlightClick: (id: number, at: Anchor) => void;
  onMissing: (ids: number[]) => void;
}) {
  const rootRef = useRef<HTMLElement>(null);
  const text = page?.text ?? "";

  // Where is each highlight in this text? (null = its words aren't here)
  const found = useMemo(
    () => annotations.map((a) => ({ annotation: a, range: findQuote(text, a) })),
    [annotations, text],
  );

  // Tell the reader which highlights couldn't be shown, for the Notes tab.
  useEffect(() => {
    if (page) onMissing(found.filter((f) => !f.range).map((f) => f.annotation.id));
  }, [found, page, onMissing]);

  // Split each line into pieces at every highlight's start and end, so each
  // piece is either fully highlighted or not at all. Where highlights overlap,
  // the newest one wins (annotations arrive oldest first).
  const lines = useMemo(() => {
    const ranges = found.flatMap((f) => (f.range ? [{ start: f.range[0], end: f.range[1], annotation: f.annotation }] : []));
    let lineStart = 0;
    return text.split("\n").map((line) => {
      const start = lineStart;
      const end = start + line.length;
      lineStart = end + 1; // + 1 for the "\n"
      const cuts = new Set([start, end]);
      for (const r of ranges) {
        if (r.start > start && r.start < end) cuts.add(r.start);
        if (r.end > start && r.end < end) cuts.add(r.end);
      }
      const sorted = [...cuts].sort((a, b) => a - b);
      const pieces: Piece[] = [];
      for (let i = 0; i < sorted.length - 1; i++) {
        const [s, e] = [sorted[i], sorted[i + 1]];
        const covering = ranges.filter((r) => r.start <= s && r.end >= e);
        pieces.push({ start: s, end: e, annotation: covering[covering.length - 1]?.annotation });
      }
      return pieces;
    });
  }, [found, text]);

  const skipped = useMemo(() => new Set(page?.skip_lines ?? []), [page]);

  // Each piece's element has data-start, so a selection can be turned back
  // into positions in page.text.
  useTextSelection(
    rootRef,
    (): TextIndex | null => {
      const root = rootRef.current;
      if (!root || !page) return null;
      const nodes = Array.from(root.querySelectorAll<HTMLElement>("[data-start]")).flatMap((el) =>
        el.firstChild instanceof Text ? [{ node: el.firstChild, start: Number(el.dataset.start) }] : [],
      );
      return { text, nodes };
    },
    onSelect,
  );

  function onClick(e: React.MouseEvent) {
    if (!window.getSelection()?.isCollapsed) return; // finishing a selection, not clicking
    const mark = (e.target as HTMLElement).closest<HTMLElement>("mark[data-id]");
    if (mark) onHighlightClick(Number(mark.dataset.id), anchorOf(mark.getBoundingClientRect()));
  }

  return (
    <article className="card page-text" ref={rootRef} onClick={onClick}>
      {page === null ? (
        <p className="muted">Loading page…</p>
      ) : text.trim() ? (
        <>
          {page.used_ocr && <p className="badge">Text recognized with OCR</p>}
          {lines.map((pieces, i) => (
            // Headers, footers, page numbers and footnotes: shown faded, not read aloud.
            <p
              key={i}
              className={skipped.has(i) ? "skipped-line" : undefined}
              title={skipped.has(i) ? "Not read aloud: header, footer, page number or footnote" : undefined}
            >
              {pieces.map(({ start, end, annotation: a }) =>
                a ? (
                  <mark
                    key={start}
                    data-start={start}
                    data-id={a.id}
                    className={`hl hl-${a.color}${a.note ? " has-note" : ""}`}
                    title={a.note || "Click to add a note"}
                  >
                    {text.slice(start, end)}
                  </mark>
                ) : (
                  <span key={start} data-start={start}>
                    {text.slice(start, end)}
                  </span>
                ),
              )}
            </p>
          ))}
        </>
      ) : (
        <p className="muted">This page has no text (it may be an image or blank).</p>
      )}
    </article>
  );
}
