"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Annotation, type AnnotationInput, type AnnotationPatch } from "./api";

const byPosition = (a: Annotation, b: Annotation) =>
  a.page_number - b.page_number || a.created_at.localeCompare(b.created_at) || a.id - b.id;

// All of a book's highlights + notes, loaded once and kept in sync with the API.
//
// Changes are "optimistic": the screen updates immediately, then the request
// is sent. If the request fails, the change is undone and an error is shown.
// That makes highlighting feel instant even though every change is saved.
export function useAnnotations(bookId: number) {
  const [items, setItems] = useState<Annotation[]>([]);
  const [error, setError] = useState<string | null>(null);
  // The latest list, for looking up "what it was before" when undoing a change.
  const itemsRef = useRef(items);
  useEffect(() => {
    itemsRef.current = items;
  });

  useEffect(() => {
    let cancelled = false;
    api.annotations
      .list(bookId)
      .then((list) => !cancelled && setItems(list))
      .catch((e: Error) => !cancelled && setError(`Couldn't load your highlights: ${e.message}`));
    return () => {
      cancelled = true;
    };
  }, [bookId]);

  const create = useCallback(
    async (input: AnnotationInput): Promise<Annotation | null> => {
      // A temporary negative id until the server assigns the real one.
      const now = new Date().toISOString();
      const temp: Annotation = { id: -Date.now(), note: "", color: "yellow", ...input, created_at: now, updated_at: now };
      setItems((list) => [...list, temp].sort(byPosition));
      try {
        const saved = await api.annotations.create(bookId, input);
        setItems((list) => list.map((a) => (a.id === temp.id ? saved : a)));
        setError(null);
        return saved;
      } catch (e) {
        setItems((list) => list.filter((a) => a.id !== temp.id)); // undo
        setError(`Couldn't save the highlight: ${(e as Error).message}`);
        return null;
      }
    },
    [bookId],
  );

  const update = useCallback(
    async (id: number, patch: AnnotationPatch) => {
      const before = itemsRef.current.find((a) => a.id === id);
      if (!before || id < 0) return; // not saved yet
      setItems((list) => list.map((a) => (a.id === id ? { ...a, ...patch } : a)));
      try {
        const saved = await api.annotations.update(bookId, id, patch);
        setItems((list) => list.map((a) => (a.id === id ? saved : a)));
        setError(null);
      } catch (e) {
        setItems((list) => list.map((a) => (a.id === id ? before : a))); // undo
        setError(`Couldn't save your change: ${(e as Error).message}`);
      }
    },
    [bookId],
  );

  const remove = useCallback(
    async (id: number) => {
      const before = itemsRef.current.find((a) => a.id === id);
      if (!before || id < 0) return;
      setItems((list) => list.filter((a) => a.id !== id));
      try {
        await api.annotations.remove(bookId, id);
        setError(null);
      } catch (e) {
        setItems((list) => [...list, before].sort(byPosition)); // undo
        setError(`Couldn't delete the highlight: ${(e as Error).message}`);
      }
    },
    [bookId],
  );

  return { items, error, create, update, remove };
}
