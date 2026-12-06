// Simple text search, shared by the book search (library page) and the note
// search (Notes tab). Everything is already loaded in the browser, so filtering
// happens here: instant, with no request per keystroke.

/** Collapse runs of whitespace (quotes can contain line breaks) into one space. */
export const squash = (text: string) => text.replace(/\s+/g, " ").trim();

/** True if every word of the query appears somewhere in the fields (any order, any case). */
export function matches(query: string, ...fields: (string | null | undefined)[]): boolean {
  const words = squash(query).toLowerCase().split(" ").filter(Boolean);
  const haystack = squash(fields.filter(Boolean).join(" ")).toLowerCase();
  return words.every((w) => haystack.includes(w));
}

/** Split text into pieces, marking the ones that match a query word, for highlighting results. */
export function splitMatches(text: string, query: string): { text: string; hit: boolean }[] {
  const words = squash(query).split(" ").filter(Boolean);
  if (words.length === 0) return [{ text, hit: false }];
  // Escape regex special characters, so searching "c++" or "(note)" is safe.
  const pattern = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text
    .split(pattern)
    .filter(Boolean)
    .map((part) => ({ text: part, hit: words.some((w) => w.toLowerCase() === part.toLowerCase()) }));
}
