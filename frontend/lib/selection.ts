"use client";

import { useEffect, useRef, type RefObject } from "react";
import { makeSelector, type Selector } from "./anchoring";

// The browser side of highlighting: turning a mouse selection into character
// positions, and character positions back into boxes on screen. The pure text
// logic (finding a quote) lives in anchoring.ts, which has unit tests.

/** A view's text as one string, plus where each DOM text node starts in it. */
export interface TextIndex {
  text: string;
  nodes: { node: Text; start: number }[];
}

/** A spot on the page in document coordinates, for placing a toolbar/popover. */
export interface Anchor {
  x: number; // horizontal center
  top: number;
  bottom: number;
}

export interface PendingSelection {
  selector: Selector;
  at: Anchor;
}

export function anchorOf(rect: DOMRect): Anchor {
  // getBoundingClientRect is relative to the window; adding the scroll
  // position gives page coordinates, so the popup stays put when you scroll.
  return { x: rect.left + rect.width / 2 + window.scrollX, top: rect.top + window.scrollY, bottom: rect.bottom + window.scrollY };
}

/** Character position of a DOM point (a node + offset, as in a selection). */
export function pointToOffset(index: TextIndex, container: Node, offset: number): number {
  const hit = index.nodes.find((n) => n.node === container);
  if (hit) return hit.start + offset; // the usual case: inside one of our text nodes
  // The point is between elements (e.g. a triple-click ends at a paragraph
  // boundary): use the first text node that comes after it.
  const point = document.createRange();
  point.setStart(container, offset);
  for (const n of index.nodes) if (point.comparePoint(n.node, 0) >= 0) return n.start;
  const last = index.nodes[index.nodes.length - 1];
  return last ? last.start + last.node.length : 0;
}

/** On-screen boxes covering text[start, end): one per line piece. */
export function rectsFor(index: TextIndex, start: number, end: number): DOMRect[] {
  const rects: DOMRect[] = [];
  for (const { node, start: s } of index.nodes) {
    if (s + node.length <= start || s >= end) continue;
    const range = document.createRange();
    range.setStart(node, Math.max(0, start - s));
    range.setEnd(node, Math.min(node.length, end - s));
    rects.push(...Array.from(range.getClientRects()));
  }
  return rects.filter((r) => r.width > 0 && r.height > 0);
}

/**
 * Calls onSelect with the selected quote whenever the user finishes selecting
 * text inside `rootRef`, or with null when the selection goes away.
 */
export function useTextSelection(
  rootRef: RefObject<HTMLElement | null>,
  getIndex: () => TextIndex | null,
  onSelect: (selection: PendingSelection | null) => void,
) {
  // Keep the latest callbacks in a ref so the listeners are added only once.
  const latest = useRef({ getIndex, onSelect });
  useEffect(() => {
    latest.current = { getIndex, onSelect };
  });

  useEffect(() => {
    function check() {
      const { getIndex, onSelect } = latest.current;
      const root = rootRef.current;
      const sel = window.getSelection();
      if (!root || !sel || sel.rangeCount === 0 || sel.isCollapsed) return onSelect(null);
      const range = sel.getRangeAt(0);
      if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return onSelect(null);
      const index = getIndex();
      if (!index) return onSelect(null);
      const start = pointToOffset(index, range.startContainer, range.startOffset);
      const end = pointToOffset(index, range.endContainer, range.endOffset);
      const selector = makeSelector(index.text, start, end);
      onSelect(selector ? { selector, at: anchorOf(range.getBoundingClientRect()) } : null);
    }
    // Wait one tick: the selection is final only after the mouseup is handled.
    const later = () => setTimeout(check, 0);
    const onKeyUp = (e: KeyboardEvent) => e.shiftKey && later(); // Shift+arrows also select
    document.addEventListener("mouseup", later);
    document.addEventListener("keyup", onKeyUp);
    return () => {
      document.removeEventListener("mouseup", later);
      document.removeEventListener("keyup", onKeyUp);
    };
  }, [rootRef]);
}
