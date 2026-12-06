"use client";

import { THEME_KEY } from "@/lib/theme";

// Light/dark switch in the top bar. The theme is an attribute on <html>
// (data-theme="dark"), and globals.css swaps the color variables based on it.
//
// No React state here on purpose: the server can't know your theme, so if the
// button's look depended on state, the server's HTML and the browser's would
// disagree. Instead CSS shows the sun or the moon based on data-theme.
export default function ThemeToggle() {
  function toggle() {
    const root = document.documentElement;
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    localStorage.setItem(THEME_KEY, JSON.stringify(next));
  }

  return (
    <button className="ghost theme-toggle" onClick={toggle} aria-label="Switch between light and dark mode" title="Light / dark mode">
      {/* moon: shown in light mode */}
      <svg className="icon-moon" viewBox="0 0 24 24" width="18" height="18" aria-hidden>
        <path fill="currentColor" d="M21 14.5A8.5 8.5 0 0 1 9.5 3a8.5 8.5 0 1 0 11.5 11.5Z" />
      </svg>
      {/* sun: shown in dark mode */}
      <svg className="icon-sun" viewBox="0 0 24 24" width="18" height="18" aria-hidden>
        <circle cx="12" cy="12" r="4.5" fill="currentColor" />
        <path
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"
        />
      </svg>
    </button>
  );
}
