// Typed wrapper around the backend's REST API. Every network call in the
// frontend goes through this file.

import { createSSEParser } from "./sse";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type BookStatus = "queued" | "processing" | "ready" | "failed";

export interface Book {
  id: number;
  title: string;
  author: string | null;
  status: BookStatus;
  error: string | null;
  page_count: number;
  pages_processed: number;
  // "auto": the PDF's own text (OCR only for garbled pages); "ocr": "Make text readable" was used.
  text_mode: TextMode;
  created_at: string;
}

export type TextMode = "auto" | "ocr";

export interface Page {
  number: number;
  text: string;
  used_ocr: boolean;
  skip_lines: number[]; // lines that are headers/footers/page numbers/footnotes
  rotation: number; // degrees clockwise to show a scan upright
  ocr_layout: OcrLine[] | null; // OCR'd pages: where each word is, for selecting text in the PDF view
}

/** One OCR'd line. Positions are fractions of the (upright) page: 0 = top/left edge, 1 = bottom/right. */
export interface OcrLine {
  top: number;
  bottom: number;
  words: [text: string, left: number, right: number][];
}

/** The page without its headers, footers, page numbers and footnotes: what gets read aloud. */
export function spokenText(page: Page): string {
  const skip = new Set(page.skip_lines);
  return page.text
    .split("\n")
    .filter((_, i) => !skip.has(i))
    .join("\n");
}

export interface Citation {
  page: number;
  snippet: string;
}

export interface Answer {
  answer: string;
  citations: Citation[];
}

// Mirrors QuizQuestion / QuizOut in backend/app/schemas.py
export interface QuizQuestion {
  question: string;
  choices: string[]; // always 4
  answer: number; // index of the correct choice
}

export interface Quiz {
  page: number;
  questions: QuizQuestion[];
}

// Narrator voices. Mirrors VoicesOut in backend/app/schemas.py
export interface Voice {
  id: string; // sent as ?voice=
  label: string; // shown in the menu, e.g. "Ryan (US, male)"
}

export interface Voices {
  default: string;
  voices: Voice[];
}

// Highlights + notes. Mirrors AnnotationIn / AnnotationOut in backend/app/schemas.py
export type HighlightColor = "yellow" | "green" | "blue" | "pink";
export const HIGHLIGHT_COLORS: HighlightColor[] = ["yellow", "green", "blue", "pink"];

export interface Annotation {
  id: number;
  page_number: number;
  quote: string; // the highlighted words
  prefix: string; // a little text before and after: picks the right spot if
  suffix: string; // the same phrase appears twice on the page
  note: string;
  color: HighlightColor;
  created_at: string;
  updated_at: string;
}

export type AnnotationInput = Pick<Annotation, "page_number" | "quote" | "prefix" | "suffix"> &
  Partial<Pick<Annotation, "note" | "color">>;
export type AnnotationPatch = Partial<Pick<Annotation, "note" | "color">>;

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// FastAPI puts error messages in a "detail" field: a string for errors we
// raise, a list for 422 validation errors (e.g. a too-short password).
async function errorFrom(res: Response): Promise<Error> {
  const body = await res.json().catch(() => null);
  const detail = Array.isArray(body?.detail) ? body.detail[0]?.msg?.replace(/^Value error, /, "") : body?.detail;
  return new Error(typeof detail === "string" ? detail : `Request failed (${res.status})`);
}

/**
 * fetch() for the API, with credentials: "include". The browser's cookie says
 * whose books these are (see backend/app/services/visitors.py). The API is on
 * another port (8000 vs 3000), and without this option the browser would
 * neither send the cookie nor save the one the first upload hands out.
 */
function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${API_URL}${path}`, { ...init, credentials: "include" });
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) throw await errorFrom(res);
  return res.status === 204 ? (undefined as T) : res.json();
}

/**
 * Ask a question and receive the answer word by word (Server-Sent Events).
 * onToken gets each new piece of text; the promise resolves with the
 * citations once the answer is complete. Abort the signal to stop early.
 */
async function askStream(
  id: number,
  question: string,
  { onToken, signal }: { onToken: (text: string) => void; signal?: AbortSignal },
): Promise<Citation[]> {
  const res = await apiFetch(`/books/${id}/ask/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
    signal,
  });
  // Checks like "book still processing" fail before streaming starts: a normal error.
  if (!res.ok || !res.body) throw await errorFrom(res);

  let citations: Citation[] | null = null;
  let failure: string | null = null;
  const push = createSSEParser((event, data) => {
    const payload = JSON.parse(data);
    if (event === "token") onToken(payload.text);
    else if (event === "done") citations = payload.citations;
    else if (event === "error") failure = payload.detail;
  });

  const reader = res.body.getReader();
  const decoder = new TextDecoder(); // bytes -> text; {stream: true} keeps a letter split across chunks intact
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    push(decoder.decode(value, { stream: true }));
  }
  if (failure) throw new Error(failure);
  if (!citations) throw new Error("The answer was cut off. Please try again.");
  return citations;
}

// "Use on another device". Mirrors TransferCodeOut / ClaimOut in backend/app/schemas.py
export interface TransferCode {
  code: string; // e.g. "ABCD-EFGH"
  expires_at: string;
}

export const api = {
  library: {
    transferCode: () => request<TransferCode>("/library/transfer-code", { method: "POST" }),
    claim: (code: string) => request<{ books: number }>("/library/claim", json("POST", { code })),
  },

  listBooks: () => request<Book[]>("/books"),
  getBook: (id: number) => request<Book>(`/books/${id}`),
  deleteBook: (id: number) => request<void>(`/books/${id}`, { method: "DELETE" }),
  // No textMode = keep the book's current one (Retry); "ocr" = Make text readable; "auto" = undo.
  reprocessBook: (id: number, textMode?: TextMode) =>
    request<Book>(`/books/${id}/reprocess`, {
      method: "POST",
      ...(textMode && { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text_mode: textMode }) }),
    }),
  getPage: (id: number, page: number) => request<Page>(`/books/${id}/pages/${page}`),
  audioUrl: (id: number, page: number, voice?: string) =>
    `${API_URL}/books/${id}/pages/${page}/audio${voice ? `?voice=${encodeURIComponent(voice)}` : ""}`,
  voices: () => request<Voices>("/voices"),
  fileUrl: (id: number) => `${API_URL}/books/${id}/file`, // the original PDF
  quiz: (id: number, page: number) => request<Quiz>(`/books/${id}/pages/${page}/quiz`, { method: "POST" }),

  uploadBook: (file: File, author?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (author?.trim()) form.append("author", author.trim()); // only send it if filled in
    return request<Book>("/books", { method: "POST", body: form });
  },

  askStream,
  ask: (id: number, question: string) =>
    request<Answer>(`/books/${id}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),

  annotations: {
    list: (bookId: number) => request<Annotation[]>(`/books/${bookId}/annotations`),
    create: (bookId: number, input: AnnotationInput) =>
      request<Annotation>(`/books/${bookId}/annotations`, json("POST", input)),
    update: (bookId: number, id: number, patch: AnnotationPatch) =>
      request<Annotation>(`/books/${bookId}/annotations/${id}`, json("PATCH", patch)),
    remove: (bookId: number, id: number) =>
      request<void>(`/books/${bookId}/annotations/${id}`, { method: "DELETE" }),
    // A plain link: the browser sends the cookie and saves the file it gets back.
    exportUrl: (bookId: number, format: "docx" | "pdf") => `${API_URL}/books/${bookId}/annotations/export?format=${format}`,
  },
};
