"use client";

import { useRef, useState } from "react";
import { api } from "@/lib/api";

export default function UploadForm({ onUploaded }: { onUploaded: () => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [author, setAuthor] = useState("");

  async function handleFile(file: File | undefined) {
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      await api.uploadBook(file, author);
      setAuthor(""); // ready for the next book
      onUploaded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = ""; // allow re-uploading the same file
    }
  }

  return (
    <div className="card upload">
      {/* Uploading starts the moment a file is picked, so the author goes first. */}
      <input
        type="text"
        className="author-input"
        placeholder="Author (optional)"
        maxLength={300}
        value={author}
        disabled={uploading}
        onChange={(e) => setAuthor(e.target.value)}
      />
      <label className="upload-label">
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          disabled={uploading}
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
        <span className="button">{uploading ? "Uploading…" : "Upload a PDF"}</span>
        <span className="muted">Scanned books work too: pages without text, or with garbled text, get OCR&apos;d.</span>
      </label>
      {error && <p className="error">{error}</p>}
    </div>
  );
}
