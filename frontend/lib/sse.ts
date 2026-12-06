// A tiny Server-Sent Events (SSE) parser.
//
// The server sends events as text blocks separated by a blank line:
//
//   event: token
//   data: {"text": "Alice"}
//
// The network delivers this in arbitrary chunks: one chunk can hold several
// events, or end in the middle of a word (or between "\r" and "\n"). So the
// parser keeps whatever is incomplete and waits for the rest.
//
// (The browser has EventSource built in, but it only does GET requests with
// no body. Asking a question is a POST, so we read the stream with fetch and
// parse it ourselves.)

export function createSSEParser(onEvent: (event: string, data: string) => void) {
  let buffer = "";

  function dispatch(block: string) {
    let event = "message"; // the SSE default when no "event:" line is sent
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line === "" || line.startsWith(":")) continue; // ":" starts a comment
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") event = value;
      else if (field === "data") data.push(value);
    }
    if (data.length > 0) onEvent(event, data.join("\n"));
  }

  return function push(chunk: string) {
    buffer += chunk;
    // Normalize line endings, but leave a trailing "\r" alone: its "\n" may
    // still be on the way in the next chunk.
    buffer = buffer.replace(/\r\n|\r(?!$)/g, "\n");
    let end: number;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      dispatch(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
    }
  };
}
