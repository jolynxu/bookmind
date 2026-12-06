// Copies pdf.js's helper files into public/pdfjs/, where the browser can load them.
// Runs before `npm run dev` and `npm run build` (the "predev"/"prebuild" scripts),
// so the files always match the installed pdfjs-dist version. Not checked in.
//   wasm/            decoders for some scanned-image formats (JBIG2, CCITT fax, JPEG 2000);
//                    without them those pages render blank
//   standard_fonts/  the 14 standard PDF fonts, for PDFs that don't embed them
//   cmaps/           character maps for Chinese, Japanese and Korean text
import { cpSync, rmSync } from "node:fs";

const from = "node_modules/pdfjs-dist";
const to = "public/pdfjs";
rmSync(to, { recursive: true, force: true });
for (const dir of ["wasm", "standard_fonts", "cmaps"]) {
  cpSync(`${from}/${dir}`, `${to}/${dir}`, { recursive: true });
}
console.log(`Copied pdf.js assets to ${to}/`);
