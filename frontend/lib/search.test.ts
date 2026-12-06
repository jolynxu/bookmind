// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { matches, splitMatches } from "./search.ts";

test("matches ignores case and word order, across fields", () => {
  assert.ok(matches("alice WONDERLAND", "Alice in Wonderland", "Lewis Carroll"));
  assert.ok(matches("carroll alice", "Alice in Wonderland", "Lewis Carroll")); // title + author
  assert.ok(!matches("alice hatter", "Alice in Wonderland", "Lewis Carroll")); // every word must match
});

test("an empty query matches everything; missing fields are fine", () => {
  assert.ok(matches("", "anything"));
  assert.ok(matches("   ", "anything"));
  assert.ok(matches("alice", "Alice", null, undefined)); // a book with no author
});

test("matches a phrase across a line break", () => {
  assert.ok(matches("animals with their", "the animals with\ntheir fur"));
});

test("splitMatches marks every hit, keeping the original text", () => {
  assert.deepEqual(splitMatches("Oh dear! Oh DEAR!", "dear"), [
    { text: "Oh ", hit: false },
    { text: "dear", hit: true },
    { text: "! Oh ", hit: false },
    { text: "DEAR", hit: true },
    { text: "!", hit: false },
  ]);
  assert.deepEqual(splitMatches("plain", ""), [{ text: "plain", hit: false }]);
});

test("special characters in the query are searched literally", () => {
  assert.ok(matches("c++", "Learning C++ fast"));
  assert.deepEqual(splitMatches("a (note) here", "(note)"), [
    { text: "a ", hit: false },
    { text: "(note)", hit: true },
    { text: " here", hit: false },
  ]);
});
