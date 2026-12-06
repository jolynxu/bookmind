// Finding a highlight again in a page's text.
//
// A highlight is saved as a "text quote": the highlighted words plus a little
// text before (prefix) and after (suffix). It is NOT saved as character
// positions, because the two reader views get their text from different
// libraries: the Text view shows PyMuPDF's cleaned text, the PDF view shows
// pdf.js's text layer. Same words, but different spacing, line breaks and
// hyphenation ("experi-\nment" vs "experiment"), so positions don't match.
//
// So we compare a *normalized* version of both texts: no whitespace, no
// hyphens/dashes, lowercase, ligatures expanded ("ﬁ" -> "fi"), curly quotes
// straightened. `map` remembers where each normalized character came from,
// so a match can be turned back into positions in the original text.

export interface Selector {
  quote: string;
  prefix: string;
  suffix: string;
}

const CONTEXT = 32; // characters of prefix/suffix to save
const SKIP = /[\s\-\u00AD\u2010-\u2015]/; // whitespace, hyphens, soft hyphen, dashes
const QUOTES: Record<string, string> = { "\u2018": "'", "\u2019": "'", "\u201C": '"', "\u201D": '"' };

export function normalize(text: string): { text: string; map: number[] } {
  let out = "";
  const map: number[] = [];
  for (let i = 0; i < text.length; i++) {
    for (const ch of text[i].normalize("NFKC")) {
      if (SKIP.test(ch)) continue;
      out += (QUOTES[ch] ?? ch).toLowerCase();
      map.push(i);
    }
  }
  return { text: out, map };
}

// How many characters two strings share at the end (a) / start (b).
function sharedEnd(a: string, b: string) {
  let n = 0;
  while (n < a.length && n < b.length && a[a.length - 1 - n] === b[b.length - 1 - n]) n++;
  return n;
}
function sharedStart(a: string, b: string) {
  let n = 0;
  while (n < a.length && n < b.length && a[n] === b[n]) n++;
  return n;
}

/** Where is this quote in `text`? Returns [start, end) in the original text, or null. */
export function findQuote(text: string, selector: Selector): [number, number] | null {
  const hay = normalize(text);
  const quote = normalize(selector.quote).text;
  if (!quote) return null;

  // Every place the quote occurs; a phrase can appear more than once on a page.
  const hits: number[] = [];
  for (let i = hay.text.indexOf(quote); i !== -1; i = hay.text.indexOf(quote, i + 1)) hits.push(i);
  if (hits.length === 0) return null;

  // Pick the occurrence whose surroundings best match the saved prefix/suffix.
  const prefix = normalize(selector.prefix).text;
  const suffix = normalize(selector.suffix).text;
  let best = hits[0];
  let bestScore = -1;
  for (const i of hits) {
    const score = sharedEnd(hay.text.slice(0, i), prefix) + sharedStart(hay.text.slice(i + quote.length), suffix);
    if (score > bestScore) [best, bestScore] = [i, score];
  }
  return [hay.map[best], hay.map[best + quote.length - 1] + 1];
}

/** Build the selector to save for text[start, end), trimming spaces at the edges. */
export function makeSelector(text: string, start: number, end: number): Selector | null {
  while (start < end && /\s/.test(text[start])) start++;
  while (end > start && /\s/.test(text[end - 1])) end--;
  if (start >= end) return null;
  return {
    quote: text.slice(start, end),
    prefix: text.slice(Math.max(0, start - CONTEXT), start),
    suffix: text.slice(end, end + CONTEXT),
  };
}
