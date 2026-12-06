import type { Metadata } from "next";
import Link from "next/link";
import ThemeToggle from "@/components/ThemeToggle";
import { THEME_KEY } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "BookMind",
  description: "Read, listen to, and ask questions about your books",
};

// Runs in <head> before the page is drawn: applies the saved theme (light
// if you never chose), so a dark-mode user never sees a white flash while
// React loads.
const themeScript = `(function () {
  try {
    var t = JSON.parse(localStorage.getItem("${THEME_KEY}"));
    if (t !== "light" && t !== "dark") t = "light"; // the default
    document.documentElement.dataset.theme = t;
  } catch (e) {}
})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: the script above sets data-theme on <html>
    // before React loads, so React must not complain that it differs.
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <header className="topbar">
          <Link href="/" className="logo">
            BookMind
          </Link>
          <ThemeToggle />
        </header>
        <main className="container">{children}</main>
      </body>
    </html>
  );
}
