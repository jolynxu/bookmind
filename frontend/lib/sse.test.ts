// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { createSSEParser } from "./sse.ts";

function collect(chunks: string[]) {
  const events: [string, string][] = [];
  const push = createSSEParser((event, data) => events.push([event, data]));
  for (const chunk of chunks) push(chunk);
  return events;
}

test("two events in one chunk", () => {
  assert.deepEqual(collect(['event: token\ndata: {"text":"Al"}\n\nevent: token\ndata: {"text":"ice"}\n\n']), [
    ["token", '{"text":"Al"}'],
    ["token", '{"text":"ice"}'],
  ]);
});

test("an event split across chunks waits for the rest", () => {
  const events = collect(["event: tok", 'en\ndata: {"te', 'xt":"Alice"}\n', "\n"]);
  assert.deepEqual(events, [["token", '{"text":"Alice"}']]);
});

test("nothing is sent until the blank line arrives", () => {
  assert.deepEqual(collect(['event: done\ndata: {"citations":[]}\n']), []);
});

test("\\r\\n line endings, even split between chunks", () => {
  // "\r" then "\n" in the next chunk is ONE line ending, not two (which would
  // look like a blank line and end the event too early).
  const events = collect(["event: token\r", "\ndata: hi\r", "\n\r", "\n"]);
  assert.deepEqual(events, [["token", "hi"]]);
});

test("multi-line data is joined, comments are ignored, default event name", () => {
  assert.deepEqual(collect([": keep-alive\n\ndata: one\ndata: two\n\n"]), [["message", "one\ntwo"]]);
});
