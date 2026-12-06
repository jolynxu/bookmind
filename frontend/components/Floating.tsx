"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Anchor } from "@/lib/selection";

// A small box floating above or below a spot on the page (a selection or a
// highlight). Rendered into <body> with a portal so no parent's layout or
// overflow can clip it. Closes on Escape or a click outside it.
export default function Floating({
  at,
  placement,
  onClose,
  className = "",
  children,
}: {
  at: Anchor;
  placement: "above" | "below";
  onClose: () => void;
  className?: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && onCloseRef.current();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCloseRef.current();
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  // Keep it on screen horizontally (it's centered on `at.x`).
  const half = 150;
  const left = Math.min(Math.max(at.x, half + 8), document.documentElement.clientWidth - half - 8);
  const style =
    placement === "above"
      ? { left, top: at.top - 8, transform: "translate(-50%, -100%)" }
      : { left, top: at.bottom + 8, transform: "translateX(-50%)" };

  return createPortal(
    <div ref={ref} className={`floating ${className}`} style={style}>
      {children}
    </div>,
    document.body,
  );
}
