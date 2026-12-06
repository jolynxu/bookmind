"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { api, spokenText, type Book, type HighlightColor, type Page, type TextMode } from "@/lib/api";
import AnnotationPopover from "@/components/AnnotationPopover";
import BookStatus from "@/components/BookStatus";
import AskPanel from "@/components/AskPanel";
import AudioPlayer from "@/components/AudioPlayer";
import NotesPanel from "@/components/NotesPanel";
import PdfPage from "@/components/PdfPage";
import QuizPanel from "@/components/QuizPanel";
import SelectionToolbar from "@/components/SelectionToolbar";
import SidePanel from "@/components/SidePanel";
import TextView from "@/components/TextView";
import type { Anchor, PendingSelection } from "@/lib/selection";
import { useAnnotations } from "@/lib/useAnnotations";
import { usePersistentState } from "@/lib/usePersistentState";

// Reader page: read a page (as extracted text or the original PDF), listen to
// it, highlight and take notes, quiz yourself, and ask questions about the book.
export default function ReaderPage() {
  const { id } = useParams<{ id: string }>();
  const bookId = Number(id);

  const [book, setBook] = useState<Book | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lastPage = book?.page_count ?? 1;
  // Reader preferences, remembered between visits.
  const [view, setView] = usePersistentState<"text" | "pdf">("bookmind.view", "pdf"); // the original PDF is the main view
  const [chatOpen, setChatOpen] = usePersistentState("bookmind.chatOpen", true);

  // Highlights + notes. One list for the whole book; each view shows the
  // current page's ones by finding their quoted words in its own text.
  const notes = useAnnotations(bookId);
  const pageNotes = useMemo(() => notes.items.filter((a) => a.page_number === pageNumber), [notes.items, pageNumber]);
  const [selection, setSelection] = useState<PendingSelection | null>(null); // text selected, toolbar showing
  const [openNote, setOpenNote] = useState<{ id: number; at: Anchor; focus: boolean } | null>(null);
  const [missing, setMissing] = useState<number[]>([]); // this page's highlights the view couldn't place
  const openAnnotation = notes.items.find((a) => a.id === openNote?.id);

  // Turning the page or switching views closes the toolbar and popover.
  useEffect(() => {
    setSelection(null);
    setOpenNote(null);
  }, [pageNumber, view]);

  // Stable function (same identity every render) so the audio player's
  // effects don't re-run just because the reader re-rendered.
  const nextPage = useCallback(() => setPageNumber((n) => Math.min(n + 1, lastPage)), [lastPage]);

  useEffect(() => {
    api.getBook(bookId).then(setBook).catch((e) => setError(e.message));
  }, [bookId]);

  // While the book is being (re)processed, e.g. after "Make text readable",
  // check its progress every 2 seconds, like the library does.
  const busy = book?.status === "queued" || book?.status === "processing";
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(() => api.getBook(bookId).then(setBook).catch(() => {}), 2000);
    return () => clearInterval(timer);
  }, [busy, bookId]);

  // Load the page text whenever the page number changes, and again when the
  // book becomes ready (its pages are rebuilt while it's being processed).
  const ready = book?.status === "ready";
  useEffect(() => {
    if (!ready) return;
    let cancelled = false; // ignore stale responses if the user flips pages quickly
    setPage(null);
    api
      .getPage(bookId, pageNumber)
      .then((p) => !cancelled && setPage(p))
      .catch((e) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [bookId, pageNumber, ready]);

  // ← / → turn pages. Ignored while typing in a text box (or using a quiz
  // radio button, where the arrow keys already mean "change my answer").
  useEffect(() => {
    if (!book) return;
    const lastPage = book.page_count;
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable) return;
      if (e.key === "ArrowLeft") setPageNumber((n) => Math.max(1, n - 1));
      if (e.key === "ArrowRight") setPageNumber((n) => Math.min(lastPage, n + 1));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey); // cleanup, or listeners pile up
  }, [book]);

  if (error) return <p className="error">{error}</p>;
  if (!book) return <p className="muted">Loading…</p>;

  // Re-read the book: "ocr" = Make text readable, "auto" = back to the PDF's own text.
  async function reread(mode: TextMode) {
    if (!book) return;
    const minutes = Math.max(1, Math.round((book.page_count * 3) / 60)); // OCR takes ~3 s per page
    const question =
      mode === "ocr"
        ? `Make the text readable?\n\nBookMind will re-read all ${book.page_count} pages from the page images (OCR) ` +
          `and keep whichever version reads better on each page. This takes about ${minutes} minute${minutes > 1 ? "s" : ""}. ` +
          "Your highlights and notes are kept."
        : "Go back to the PDF's own text?\n\nOnly pages whose text looks garbled will be re-read with OCR. " +
          "Your highlights and notes are kept.";
    if (!confirm(question)) return;
    try {
      setBook(await api.reprocessBook(book.id, mode)); // now "queued": the progress view takes over
    } catch (e) {
      alert((e as Error).message);
    }
  }

  if (book.status !== "ready") {
    return (
      <div className="card processing-card">
        <h1>{book.title}</h1>
        {book.status === "failed" ? (
          <>
            <BookStatus book={book} />
            <button onClick={() => api.reprocessBook(book.id).then(setBook).catch((e) => alert(e.message))}>Retry</button>
          </>
        ) : (
          <>
            <p>
              {book.text_mode === "ocr"
                ? "Making the text readable: re-reading every page from its image."
                : "Reading the book's text."}{" "}
              This continues in the background, so you can leave this page.
            </p>
            <BookStatus book={book} />
          </>
        )}
      </div>
    );
  }

  const goTo = (n: number) => setPageNumber(Math.min(Math.max(1, n), book.page_count));

  async function highlight(color: HighlightColor, withNote: boolean) {
    if (!selection) return;
    const { selector, at } = selection;
    setSelection(null);
    window.getSelection()?.removeAllRanges();
    const saved = await notes.create({ page_number: pageNumber, ...selector, color });
    if (saved && withNote) setOpenNote({ id: saved.id, at, focus: true });
  }

  const openHighlight = (id: number, at: Anchor) => id > 0 && setOpenNote({ id, at, focus: false });

  return (
    <div className={`reader-layout ${chatOpen ? "" : "focus"}`}>
      <section>
        <div className="reader-header">
          <h1>{book.title}</h1>
        </div>

        <div className="card controls">
          <button onClick={() => goTo(pageNumber - 1)} disabled={pageNumber <= 1}>
            ← Prev
          </button>
          <span>
            Page{" "}
            <input
              type="number"
              className="page-input"
              value={pageNumber}
              min={1}
              max={book.page_count}
              onChange={(e) => goTo(Number(e.target.value))}
            />{" "}
            of {book.page_count}
          </span>
          <button onClick={() => goTo(pageNumber + 1)} disabled={pageNumber >= book.page_count}>
            Next →
          </button>
        </div>

        <AudioPlayer
          bookId={bookId}
          pageNumber={pageNumber}
          lastPage={book.page_count}
          page={page}
          onNextPage={nextPage}
        />

        <div className="view-bar">
          <div className="segmented" role="group" aria-label="How to show the page">
            <button className={view === "pdf" ? "active" : ""} aria-pressed={view === "pdf"} onClick={() => setView("pdf")}>
              Original PDF
            </button>
            <button className={view === "text" ? "active" : ""} aria-pressed={view === "text"} onClick={() => setView("text")}>
              Text
            </button>
          </div>
          <div className="view-bar-links">
            {/* For scans whose text came out garbled; the undo appears once it's been used. */}
            {book.text_mode === "ocr" ? (
              <button className="link-button" onClick={() => reread("auto")}>
                Use the PDF&apos;s own text
              </button>
            ) : (
              <button className="link-button" onClick={() => reread("ocr")} title="Text looks wrong? Re-read every page with OCR">
                Make text readable
              </button>
            )}
            <a href={api.fileUrl(bookId)} target="_blank" rel="noreferrer" className="muted">
              Open full PDF ↗
            </a>
          </div>
        </div>

        {view === "pdf" ? (
          <article className="card pdf-card">
            <PdfPage
              bookId={bookId}
              pageNumber={pageNumber}
              pageInfo={page?.number === pageNumber ? page : null}
              annotations={pageNotes}
              onSelect={setSelection}
              onHighlightClick={openHighlight}
              onMissing={setMissing}
            />
          </article>
        ) : (
          <TextView
            page={page}
            annotations={pageNotes}
            onSelect={setSelection}
            onHighlightClick={openHighlight}
            onMissing={setMissing}
          />
        )}
        {notes.error && <p className="error">{notes.error}</p>}
        <p className="muted hint">Tip: select text to highlight it, and use the ← and → keys to turn pages.</p>

        {selection && (
          <SelectionToolbar
            at={selection.at}
            onHighlight={(color) => highlight(color, false)}
            onAddNote={() => highlight("yellow", true)}
            onClose={() => setSelection(null)}
          />
        )}
        {openNote && openAnnotation && (
          <AnnotationPopover
            key={openAnnotation.id}
            annotation={openAnnotation}
            at={openNote.at}
            autoFocus={openNote.focus}
            onChange={(patch) => notes.update(openAnnotation.id, patch)}
            onDelete={() => {
              notes.remove(openAnnotation.id);
              setOpenNote(null);
            }}
            onClose={() => setOpenNote(null)}
          />
        )}

        {/* key: a new page number remounts the panel, so the old page's quiz disappears */}
        {page && spokenText(page).trim() && <QuizPanel key={pageNumber} bookId={bookId} pageNumber={pageNumber} />}
      </section>

      {/* Hiding the panel (focus mode) centers the book; the panel shows a rail to reopen it. */}
      <SidePanel
        open={chatOpen}
        onOpenChange={setChatOpen}
        notesCount={notes.items.length}
        ask={<AskPanel bookId={bookId} onCitationClick={goTo} />}
        notes={
          <NotesPanel
            annotations={notes.items}
            pageNumber={pageNumber}
            missing={missing}
            exportUrl={(format) => api.annotations.exportUrl(bookId, format)}
            onGo={goTo}
            onUpdate={notes.update}
            onRemove={notes.remove}
          />
        }
      />
    </div>
  );
}
