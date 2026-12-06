"use client";

import { useRef, type ReactNode } from "react";
import { usePersistentState } from "@/lib/usePersistentState";

type Tab = "ask" | "notes";

// The panel beside the book, with two tabs: Ask (the chat) and Notes.
// Both tabs stay mounted and the inactive one is only hidden with CSS, so
// switching tabs never loses the chat history or a note being typed.
//
// The panel can be hidden (focus mode). It's still mounted then, just hidden,
// and a slim rail with Ask / Notes buttons takes its place, so you can see
// what's there and reopen it straight on the tab you want.
export default function SidePanel({
  ask,
  notes,
  notesCount,
  open,
  onOpenChange,
}: {
  ask: ReactNode;
  notes: ReactNode;
  notesCount: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [tab, setTab] = usePersistentState<Tab>("bookmind.panelTab", "ask");
  const panelRef = useRef<HTMLElement>(null);

  function openOn(next: Tab) {
    setTab(next);
    onOpenChange(true);
    // On a narrow screen the panel sits below the book, so bring it into view.
    if (window.matchMedia("(max-width: 900px)").matches) {
      requestAnimationFrame(() => panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    }
  }

  const count = notesCount > 0 && <span className="tab-count">{notesCount}</span>;

  return (
    <div className="side-column">
      <aside className={`card side-panel ${open ? "" : "is-hidden"}`} ref={panelRef} aria-label="Side panel">
        <div className="panel-head">
          <div className="segmented tabs" role="tablist" aria-label="Side panel tabs">
            <button role="tab" aria-selected={tab === "ask"} className={tab === "ask" ? "active" : ""} onClick={() => setTab("ask")}>
              Ask
            </button>
            <button role="tab" aria-selected={tab === "notes"} className={tab === "notes" ? "active" : ""} onClick={() => setTab("notes")}>
              Notes{count}
            </button>
          </div>
          <button className="ghost icon-button" onClick={() => onOpenChange(false)} aria-label="Hide panel" title="Hide panel">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
              <path fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" d="m13 6 6 6-6 6M5 6l6 6-6 6" />
            </svg>
          </button>
        </div>
        <div role="tabpanel" className={`tab-body ${tab === "ask" ? "" : "is-hidden"}`}>
          {ask}
        </div>
        <div role="tabpanel" className={`tab-body ${tab === "notes" ? "" : "is-hidden"}`}>
          {notes}
        </div>
      </aside>

      {!open && (
        <nav className="card panel-rail" aria-label="Open the side panel">
          <button className="rail-button" onClick={() => openOn("ask")} title="Ask a question about the book">
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
              <path
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinejoin="round"
                d="M4 5h16v11H9l-5 4V5Z"
              />
            </svg>
            <span>Ask</span>
          </button>
          <button className="rail-button" onClick={() => openOn("notes")} title="Your highlights and notes">
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
              <path
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
                d="M5 4h14v16H5zM9 9h6M9 13h6M9 17h3"
              />
            </svg>
            <span>Notes</span>
            {notesCount > 0 && <span className="rail-count">{notesCount}</span>}
          </button>
        </nav>
      )}
    </div>
  );
}
