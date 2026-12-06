import type { Book } from "@/lib/api";

// A book's processing status in one line: page count when ready, the error if
// it failed, or a progress bar while pages are being read. Used by the library
// and by the reader (while a book is being re-read).
export default function BookStatus({ book }: { book: Book }) {
  if (book.status === "ready") return <span className="muted">{book.page_count} pages</span>;
  if (book.status === "failed") return <span className="error">Failed: {book.error}</span>;
  if (book.status === "queued") return <span className="muted">Waiting in queue…</span>;

  const pct = book.page_count ? Math.round((book.pages_processed / book.page_count) * 100) : 0;
  return (
    <span className="progress-wrap">
      <span className="progress">
        <span className="progress-bar" style={{ width: `${pct}%` }} />
      </span>
      <span className="muted">
        Reading page {book.pages_processed} of {book.page_count || "?"}
      </span>
    </span>
  );
}
