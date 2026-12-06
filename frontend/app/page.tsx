"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, type Book } from "@/lib/api";
import { matches } from "@/lib/search";
import BookStatus from "@/components/BookStatus";
import DeviceTransfer from "@/components/DeviceTransfer";
import UploadForm from "@/components/UploadForm";

// Library page: upload a PDF and see all your books.
export default function LibraryPage() {
  const [books, setBooks] = useState<Book[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  // Filtered in the browser: the whole list is already loaded (and refreshed
  // while books process), so typing needs no extra requests.
  const shown = books.filter((b) => matches(query, b.title, b.author));

  const refresh = useCallback(async () => {
    try {
      setBooks(await api.listBooks());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // While any book is still processing, poll every 2 seconds for progress.
  // (A stretch goal is to replace polling with WebSockets or Server-Sent Events.)
  const busy = books.some((b) => b.status === "queued" || b.status === "processing");
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer); // cleanup when busy turns false or page unmounts
  }, [busy, refresh]);

  async function remove(id: number) {
    if (!confirm("Delete this book?")) return;
    await api.deleteBook(id);
    refresh();
  }

  async function retry(id: number) {
    try {
      await api.reprocessBook(id);
    } catch (e) {
      alert((e as Error).message); // e.g. "Book is already being processed" (409)
    }
    refresh(); // status is now "queued", so the polling above starts again
  }

  return (
    <>
      <h1>Your library</h1>
      <UploadForm onUploaded={refresh} />
      <DeviceTransfer hasLibrary={books.length > 0} onJoined={refresh} />
      {error && <p className="error">Couldn&apos;t reach the server: {error}</p>}

      {books.length > 0 && (
        <input
          type="search"
          className="search-input book-search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by title or author…"
          aria-label="Search books by title or author"
        />
      )}

      {books.length === 0 && !error ? (
        <p className="muted">No books yet. Upload a PDF to get started.</p>
      ) : shown.length === 0 && query.trim() ? (
        <p className="muted">No books match &ldquo;{query.trim()}&rdquo;.</p>
      ) : (
        <ul className="book-list">
          {shown.map((book) => (
            <li key={book.id} className="card book-card">
              <div className="book-info">
                {book.status === "ready" ? (
                  <Link href={`/books/${book.id}`} className="book-title">
                    {book.title}
                  </Link>
                ) : (
                  <span className="book-title">{book.title}</span>
                )}
                {book.author && <span className="muted">by {book.author}</span>}
                <BookStatus book={book} />
              </div>
              <div className="book-actions">
                {book.status === "failed" && <button onClick={() => retry(book.id)}>Retry</button>}
                <button className="ghost" onClick={() => remove(book.id)}>
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
