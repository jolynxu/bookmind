"use client";

import { useState } from "react";
import { api, type TransferCode } from "@/lib/api";

// "Use this library on another device": there's no login, so a browser's
// cookie is its library. This card shows a one-time code to type on another
// device, and takes a code from another device to join its library.
export default function DeviceTransfer({ hasLibrary, onJoined }: { hasLibrary: boolean; onJoined: () => void }) {
  const [code, setCode] = useState<TransferCode | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [joined, setJoined] = useState<string | null>(null);

  async function getCode() {
    setBusy(true);
    setError(null);
    try {
      setCode(await api.library.transferCode());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function useCode(e: React.FormEvent) {
    e.preventDefault(); // stop the browser's own form submit (a page reload)
    setBusy(true);
    setError(null);
    try {
      const { books } = await api.library.claim(typed);
      setTyped("");
      setJoined(`Done: this device now shows that library (${books} book${books === 1 ? "" : "s"}).`);
      onJoined(); // reload the book list
    } catch (e) {
      setError((e as Error).message); // e.g. "That code is wrong or has expired"
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="card device-transfer">
      <summary>Use this library on another device</summary>
      <p className="muted">
        There&apos;s no sign-in: your library lives in this browser. To open it somewhere else, get a code here and
        type it on the other device.
      </p>

      {hasLibrary &&
        (code ? (
          <p>
            <span className="transfer-code">{code.code}</span>
            <span className="muted">
              Type it on the other device before {new Date(code.expires_at).toLocaleTimeString([], { timeStyle: "short" })}.
              It works once.
            </span>
          </p>
        ) : (
          <button onClick={getCode} disabled={busy}>
            Get a code
          </button>
        ))}

      <form onSubmit={useCode} className="code-form">
        <label htmlFor="transfer-code-input">Have a code from another device?</label>
        <div>
          <input
            id="transfer-code-input"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="ABCD-EFGH"
            maxLength={20}
            autoComplete="off"
            spellCheck={false}
            required
          />
          <button type="submit" disabled={busy || !typed.trim()}>
            Use code
          </button>
        </div>
        {hasLibrary && (
          <span className="muted">Books already on this device are added to that library, so nothing is lost.</span>
        )}
      </form>
      {joined && <p>{joined}</p>}
      {error && <p className="error">{error}</p>}
    </details>
  );
}
