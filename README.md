# BookMind

Upload a book as a PDF, read it, have it read aloud, and ask questions about it. It also fixes "unreadable" PDFs (scanned pages, garbled or sideways text), so any book can be highlighted and read aloud.

- **OCR**: scanned books (pages that are just images) are converted to text with Tesseract. Pages whose stored text looks garbled are OCR'd too (keeping the better version), sideways scans are turned upright, and a **Make text readable** button re-reads a whole book. In the PDF view, scanned pages get an invisible text layer from the OCR, so you can select and highlight on them too
- **Text-to-speech**: any page can be read aloud by Piper, an open-source neural voice running locally, in a choice of 4 voices (US and UK), with optional continuous reading into the next page. Running headers, footers, page numbers and footnotes are detected from the layout and skipped (shown faded in the Text view)
- **Two ways to read**: the original PDF drawn by pdf.js (the default), or the extracted text, kept on the same page as everything else
- **Highlights + notes**: highlight in four colors and attach notes; a highlight made in one view appears in the other, and the Notes tab lists them all and downloads them as a Word document or PDF
- **Your own library, no sign-up**: each browser gets a random ID in an httpOnly cookie on its first upload, and sees only its own books, highlights and notes. To use it on another device, get a one-time code (8 characters, 10 minutes, works once) and type it there
- **Search + dark mode**: search books by title or author and notes by text; a light/dark theme toggle (light by default, your choice is remembered)
- **Q&A with citations**: retrieval-augmented generation (RAG) over the book using pgvector semantic search. Answers stream in word by word (Server-Sent Events) and can be stopped. Each `[p. N]` citation is clickable and jumps to that page
- **Quiz me on this page**: the LLM writes 3 multiple-choice questions about the current page; pick your answers and see your score. The model's JSON reply is validated, and malformed questions are dropped
- **Background processing**: uploads return instantly; a Celery worker handles OCR and embeddings while the UI shows live progress

**No paid APIs required:** every model is open-source. The LLM can optionally be swapped for a free hosted one (Groq, Gemini) by changing one setting.

**Stack:** TypeScript · React · Next.js · Python · FastAPI · PostgreSQL · pgvector · Redis · Celery · Tesseract OCR · Ollama (local LLM) · Piper TTS · fastembed · Docker · Caddy (HTTPS) · GitHub Actions · AWS S3 (optional storage)

## Architecture

```
 Browser (Next.js, :3000)
    │  REST / JSON
    ▼
 FastAPI (:8000) ──────────────► PostgreSQL + pgvector
    │  │  questions ──► Ollama (local LLM, :11434)
    │  │  audio ──────► Piper (local TTS, in the API process)
    │  "process book 7"                ▲  pages, chunks, embeddings
    ▼                                  │
 Redis (job queue) ──► Celery worker ──┘
                         │  PyMuPDF text extraction / Tesseract OCR
                         │  chunking → embeddings (bge-small, local)
                         ▼
                    File storage (local disk or AWS S3): PDFs + cached audio
```

**Upload flow:** the API saves the PDF, creates a `books` row with `status=queued`, puts a job on the Redis queue and responds right away. The worker extracts each page's text (OCR only when a page has no text layer), commits progress after every page, splits the text into overlapping chunks, embeds them and marks the book `ready`.

**Question flow:** embed the question → pgvector finds the 5 closest chunks by cosine distance → the LLM answers using only those passages, citing `[p. N]` → the API returns the answer and its citations.

**Audio flow:** the first request for a page's audio runs Piper to generate speech, converts it to MP3 with ffmpeg and caches it in storage. Later requests are served from the cache, so each page is generated once per voice (the cache key includes the voice and a hash of the page text).

## Tests

137 automated tests: 119 backend (pytest) and 18 frontend. GitHub Actions runs them all on every push, plus a type check and a production build of the frontend.

- **Real database, fake AI:** backend tests run against a real Postgres + pgvector, while the AI calls (LLM, embeddings, speech) are replaced with fakes, so the suite runs in under a minute with no models downloaded.
- **What they cover:** the full upload → process → ask flow, OCR on a scanned page, header/footer/footnote detection, chunking, audio caching, notes export, per-browser privacy (another browser's book is a 404), device codes, rate limits, and database migrations that keep existing data.

## Security

- **Each browser has its own library:** a random 256-bit token in an httpOnly, SameSite cookie. The database stores only its SHA-256 hash, and another browser's book is always 404.
- **Untrusted PDFs:** uploads are checked by their bytes (not the file name), capped at 50 MB and 1000 pages, and processed by a non-root user in the container. The PDF viewer (pdf.js) is kept on a version without known security bugs.
- **Limits:** per-IP rate limits on uploads, LLM questions, new audio and device-code attempts (429 + `Retry-After`), and at most 50 books per library.
- **Device codes:** about 850 billion possible codes, each valid 10 minutes and once only, stored as a hash; 10 attempts per IP per hour make guessing hopeless.
- **Network:** Postgres, Redis and Ollama listen only on the machine itself. On a server, Caddy is the only public entrance: HTTPS with automatic certificates, HSTS and other security headers.

## Project layout

```
backend/
  app/
    main.py              FastAPI app, CORS, startup
    config.py            settings from environment variables
    db.py / models.py    SQLAlchemy engine and tables (users, devices, books, pages, chunks, annotations); runs migrations at startup
    schemas.py           request/response shapes (Pydantic)
    routers/books.py     REST endpoints for books, pages, audio, quiz and Q&A
    routers/library.py   one-time codes to use a library on another device
    worker.py            Celery app + task
    services/
      processing.py      the pipeline: extract → chunk → embed
      pdf.py             PyMuPDF text extraction + Tesseract OCR fallback, with line positions and sizes
      layout.py          finds headers, footers, page numbers and footnotes
      chunking.py        overlapping chunks that never cross pages
      qa.py              RAG: retrieve → prompt → answer + citations
      ai.py              every AI call: embeddings (fastembed), LLM (Ollama), TTS (Piper)
      storage.py         local disk or S3 behind one interface
      visitors.py        the browser's cookie ID, the current_user dependency, transfer codes
      export.py          highlights + notes as a Word document (python-docx) or PDF (PyMuPDF)
      ratelimit.py       per-IP rate limits (sliding window)
  migrations/            Alembic: numbered schema changes (0001 baseline, 0002 ...)
  tests/
frontend/
  app/page.tsx           library: upload, list, live progress
  app/books/[id]/        reader: pages, audio, Q&A
  components/            upload form, PDF and text views, audio player, Ask / Notes / Quiz panels, device codes
  lib/api.ts             typed API client
deploy/
  Caddyfile              HTTPS in front of the app on a server
```


