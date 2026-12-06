// Unit tests for anchoring, with no test framework to install:
//   node --experimental-strip-types --test lib/anchoring.test.ts   (or: npm test)
import { test } from "node:test";
import assert from "node:assert/strict";
import { findQuote, makeSelector } from "./anchoring.ts";

const found = (text: string, quote: string, prefix = "", suffix = "") => {
  const r = findQuote(text, { quote, prefix, suffix });
  return r && text.slice(r[0], r[1]);
};

test("finds an exact quote", () => {
  assert.equal(found("Alice was beginning to get very tired.", "very tired"), "very tired");
});

test("matches across a line break and different spacing", () => {
  // Text view has one line; pdf.js puts each line in its own piece.
  assert.equal(found("the White\nRabbit   with pink eyes", "White Rabbit with"), "White\nRabbit   with");
});

test("matches a word hyphenated at a line break", () => {
  // PyMuPDF's clean() re-joined it; pdf.js still has the hyphen.
  assert.equal(found("a curious experi-\nment indeed", "experiment"), "experi-\nment");
  assert.equal(found("a curious experiment indeed", "experi-\nment"), "experiment");
});

test("ignores case, curly quotes and ligatures", () => {
  assert.equal(found("\u201CDRINK ME\u201D she read", '"drink me"'), "\u201CDRINK ME\u201D");
  assert.equal(found("a \uFB01ne day", "fine day"), "\uFB01ne day");
});

test("uses prefix/suffix to choose between repeats", () => {
  const text = "Oh dear! said the Rabbit. Later the Duchess said: Oh dear! once more.";
  const second = findQuote(text, { quote: "Oh dear!", prefix: "Duchess said: ", suffix: " once more" });
  assert.deepEqual(second, [text.lastIndexOf("Oh dear!"), text.lastIndexOf("Oh dear!") + 8]);
  const first = findQuote(text, { quote: "Oh dear!", prefix: "", suffix: " said the Rabbit" });
  assert.deepEqual(first, [0, 8]);
});

test("returns null when the quote isn't on the page", () => {
  assert.equal(findQuote("Down the rabbit hole", { quote: "Cheshire Cat", prefix: "", suffix: "" }), null);
  assert.equal(findQuote("anything", { quote: "   ", prefix: "", suffix: "" }), null);
});

test("makeSelector trims edges and keeps context", () => {
  const text = "She found a little bottle on the table.";
  const start = text.indexOf(" little"); // selection starts on a space
  assert.deepEqual(makeSelector(text, start, start + " little bottle ".length), {
    quote: "little bottle",
    prefix: "She found a ",
    suffix: " on the table.",
  });
  assert.equal(makeSelector(text, 3, 4), null); // just a space
});

test("round trip: a selector made in one text is found in the other", () => {
  const textView = "Alice took up the fan and gloves, and, as the hall was very hot";
  const pdfView = "Alice took up the fan and\ngloves, and, as the hall\nwas very hot";
  const start = textView.indexOf("fan and gloves");
  const sel = makeSelector(textView, start, start + "fan and gloves".length)!;
  const r = findQuote(pdfView, sel)!;
  assert.equal(pdfView.slice(r[0], r[1]), "fan and\ngloves");
});
