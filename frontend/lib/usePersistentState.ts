"use client";

import { useEffect, useState } from "react";

// Like useState, but remembered in the browser (localStorage) between visits.
// Used for reader preferences such as "show the PDF" or "hide the chat".
export function usePersistentState<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(initial);

  // Read the saved value after the first render, not during it: the server
  // renders this page too and has no localStorage, so reading it immediately
  // would make the server's HTML and the browser's first render disagree.
  useEffect(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved !== null) setValue(JSON.parse(saved) as T);
    } catch {
      // Unreadable saved value (or storage blocked): keep the default.
    }
  }, [key]);

  function update(next: T) {
    setValue(next);
    localStorage.setItem(key, JSON.stringify(next));
  }

  return [value, update] as const;
}
