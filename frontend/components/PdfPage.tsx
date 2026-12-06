"use client";

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask, TextLayer } from "pdfjs-dist";
import { api, type Annotation, type OcrLine, type Page } from "@/lib/api";
import { findQuote } from "@/lib/anchoring";
import { anchorOf, rectsFor, useTextSelection, type Anchor, type PendingSelection, type TextIndex } from "@/lib/selection";

type PdfJs = typeof import("pdfjs-dist");

interface Box {
  id: number;
  color: string;
  hasNote: boolean;
  x: number;
  y: number;
  w: number;
  h: number;
}

// Shows one page of the ORIGINAL PDF, drawn by pdf.js (the open-source engine
// behind Firefox's PDF viewer). It always shows the reader's current page, so
// Prev/Next, ← →, citations, audio and the quiz stay in sync with it.
//
// Three layers, stacked:
//   1. <canvas>     the page as an image
//   2. highlights   colored boxes for this page's highlights
//   3. text layer   invisible text placed exactly over the words, so you can
//                   select (and copy) text, just like in a real PDF viewer.
//                   Scanned pages have no real text in the PDF, so there we
//                   build it from our OCR's word positions instead.
export default function PdfPage({
  bookId,
  pageNumber,
  pageInfo,
  annotations,
  onSelect,
  onHighlightClick,
  onMissing,
}: {
  bookId: number;
  pageNumber: number;
  pageInfo: Page | null; // this page's data from our API (null while it loads)
  annotations: Annotation[]; // this page's annotations
  onSelect: (selection: PendingSelection | null) => void;
  onHighlightClick: (id: number, at: Anchor) => void;
  onMissing: (ids: number[]) => void;
}) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textLayerRef = useRef<HTMLDivElement>(null);
  const pdfjsRef = useRef<PdfJs | null>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [width, setWidth] = useState(0);
  const [rendering, setRendering] = useState(true);
  const [index, setIndex] = useState<TextIndex | null>(null); // the text layer's text
  const [boxes, setBoxes] = useState<Box[]>([]);
  const [error, setError] = useState<string | null>(null);

  // 1. Open the PDF once per book. pdf.js needs browser APIs, so it's imported
  //    here (in the browser) instead of at the top of the file.
  useEffect(() => {
    let cancelled = false;
    let task: PDFDocumentLoadingTask | undefined;
    import("pdfjs-dist")
      .then((pdfjs) => {
        if (cancelled) return;
        pdfjsRef.current = pdfjs;
        // The heavy parsing runs in a Web Worker, so the page stays responsive.
        pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
        // Helper files copied into public/pdfjs/ (see scripts/copy-pdfjs-assets.mjs).
        // Without wasmUrl, scans compressed as JBIG2 or CCITT fax render as blank pages.
        const assets = (dir: string) => new URL(`/pdfjs/${dir}/`, window.location.href).href;
        task = pdfjs.getDocument({
          url: api.fileUrl(bookId),
          withCredentials: true, // send the cookie: the PDF belongs to this browser
          wasmUrl: assets("wasm"),
          standardFontDataUrl: assets("standard_fonts"),
          cMapUrl: assets("cmaps"),
        });
        return task.promise;
      })
      .then((loaded) => {
        if (loaded && !cancelled) setDoc(loaded);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(`Couldn't open the PDF: ${e.message}`);
      });
    return () => {
      cancelled = true;
      task?.destroy(); // stop downloading and free the worker's memory
    };
  }, [bookId]);

  // 2. Track the available width, so the page always fills the column.
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // 3. Draw the current page (and its text layer) whenever the page, the
  //    document or the width changes.
  useEffect(() => {
    const canvas = canvasRef.current;
    const layer = textLayerRef.current;
    const pdfjs = pdfjsRef.current;
    setRendering(true);
    setIndex(null); // the old page's text is gone
    // Wait for the page's data too: it says whether to turn the page and
    // whether to use our OCR text.
    if (!doc || !width || !canvas || !layer || !pdfjs || !pageInfo) return;
    let cancelled = false;
    let task: RenderTask | undefined;
    let textLayer: TextLayer | undefined;
    doc
      .getPage(pageNumber)
      .then((page) => {
        if (cancelled) return;
        // A sideways scan is shown turned the same way it was turned for OCR,
        // so it's upright and the OCR word positions line up with it.
        const rotation = (page.rotate + pageInfo.rotation) % 360;
        const scale = width / page.getViewport({ scale: 1, rotation }).width;
        const dpr = window.devicePixelRatio || 1; // draw at screen resolution: sharp on Retina
        const viewport = page.getViewport({ scale: scale * dpr, rotation });
        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        canvas.style.width = `${width}px`;
        canvas.style.height = `${Math.floor(viewport.height / dpr)}px`;
        task = page.render({ canvas, viewport });

        // The text layer is laid out in CSS pixels (no dpr), and its CSS sizes
        // everything from this variable.
        layer.style.setProperty("--total-scale-factor", String(scale));
        const cssViewport = page.getViewport({ scale, rotation });
        let textReady: Promise<unknown>;
        if (pageInfo.ocr_layout) {
          // A scan: use our OCR's words (the PDF's own text is missing or garbled).
          drawOcrText(layer, pageInfo.ocr_layout, cssViewport.width, cssViewport.height);
          textReady = Promise.resolve();
        } else {
          layer.replaceChildren();
          textLayer = new pdfjs.TextLayer({
            textContentSource: page.streamTextContent(),
            container: layer,
            viewport: cssViewport,
          });
          textReady = textLayer.render();
        }
        return Promise.all([task.promise, textReady]);
      })
      .then(() => {
        if (cancelled) return;
        setIndex(indexTextLayer(layer));
        setRendering(false);
      })
      .catch((e: Error) => {
        // Flipping pages quickly cancels the old render on purpose: not an error.
        if (!cancelled && e.name !== "RenderingCancelledException" && e.name !== "AbortException")
          setError(`Couldn't draw page ${pageNumber}.`);
      });
    return () => {
      cancelled = true;
      task?.cancel(); // two renders can't share one canvas at the same time
      textLayer?.cancel();
    };
  }, [doc, pageNumber, width, pageInfo]);

  // 4. Find each highlight in the text layer and measure where its words are
  //    on screen. Those rectangles become the colored boxes.
  useEffect(() => {
    const wrap = wrapRef.current;
    if (!index || !wrap) return setBoxes([]);
    const origin = wrap.getBoundingClientRect();
    const next: Box[] = [];
    const missing: number[] = [];
    for (const a of annotations) {
      const range = findQuote(index.text, a);
      if (!range) {
        missing.push(a.id); // e.g. a scan processed before OCR word positions were saved
        continue;
      }
      for (const r of rectsFor(index, range[0], range[1])) {
        next.push({ id: a.id, color: a.color, hasNote: !!a.note, x: r.left - origin.left, y: r.top - origin.top, w: r.width, h: r.height });
      }
    }
    setBoxes(next);
    onMissing(missing);
  }, [annotations, index, onMissing]);

  useTextSelection(textLayerRef, () => index, onSelect);

  // The boxes are under the (invisible) text layer, so clicks land on the text.
  // Check by position whether a click hit a highlight.
  function onClick(e: React.MouseEvent) {
    const wrap = wrapRef.current;
    if (!wrap || !window.getSelection()?.isCollapsed) return;
    const o = wrap.getBoundingClientRect();
    const [x, y] = [e.clientX - o.left, e.clientY - o.top];
    const hit = [...boxes].reverse().find((b) => x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h);
    if (hit) {
      const r = new DOMRect(o.left + hit.x, o.top + hit.y, hit.w, hit.h);
      onHighlightClick(hit.id, anchorOf(r));
    }
  }

  return (
    <div ref={wrapRef} className="pdf-page" onClick={onClick}>
      {error ? (
        <p className="error">{error}</p>
      ) : (
        <>
          {(!doc || rendering) && <p className="muted pdf-loading">{doc ? "Drawing page…" : "Opening PDF…"}</p>}
          <canvas ref={canvasRef} aria-label={`Page ${pageNumber} of the original PDF`} />
          <div className="hl-layer" aria-hidden>
            {boxes.map((b, i) => (
              <div
                key={i}
                className={`hl-box hl-${b.color}${b.hasNote ? " has-note" : ""}`}
                style={{ left: b.x, top: b.y, width: b.w, height: b.h }}
              />
            ))}
          </div>
        </>
      )}
      {/* Outside the error branch so its ref always exists. */}
      <div ref={textLayerRef} className="textLayer" />
    </div>
  );
}

// A text layer for a scanned page, built from the OCR'd words the same way
// pdf.js builds one: each word is invisible text, placed where the word is in
// the image and stretched to cover it.
function drawOcrText(layer: HTMLElement, lines: OcrLine[], width: number, height: number) {
  layer.replaceChildren();
  const spans: { span: HTMLSpanElement; target: number }[] = [];
  for (const line of lines) {
    line.words.forEach(([text, left, right], i) => {
      const next = line.words[i + 1];
      const span = document.createElement("span");
      // A word plus its space reaches to the next word, so a selection across
      // several words looks continuous instead of having gaps.
      span.textContent = next ? `${text} ` : text;
      span.style.left = `${left * width}px`;
      span.style.top = `${line.top * height}px`;
      span.style.fontSize = `${(line.bottom - line.top) * height}px`;
      layer.append(span);
      spans.push({ span, target: ((next ? next[1] : right) - left) * width });
    });
    layer.append(document.createElement("br")); // a line break in the text (see indexTextLayer)
  }
  // Measure every word first, then stretch them all. Measuring and changing
  // styles in turn would make the browser redo the layout once per word.
  const natural = spans.map(({ span }) => span.getBoundingClientRect().width);
  spans.forEach(({ span, target }, i) => {
    if (natural[i] > 0) span.style.setProperty("--scale-x", String(target / natural[i]));
  });
}

// The text layer's words as one string, with "\n" at line ends (pdf.js marks
// them with <br>), and where each text node starts in that string.
function indexTextLayer(layer: HTMLElement): TextIndex {
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let text = "";
  const nodes: TextIndex["nodes"] = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (n instanceof Text) {
      nodes.push({ node: n, start: text.length });
      text += n.data;
    } else if ((n as Element).tagName === "BR") {
      text += "\n";
    }
  }
  return { text, nodes };
}
