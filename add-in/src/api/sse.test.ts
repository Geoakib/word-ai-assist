import { describe, expect, it } from "vitest";

import { createSSEParser } from "./sse";

function collect(chunks: string[], flush = true): Array<[string, string]> {
  const events: Array<[string, string]> = [];
  const parser = createSSEParser((event, data) => events.push([event, data]));
  for (const chunk of chunks) {
    parser.push(chunk);
  }
  if (flush) {
    parser.flush();
  }
  return events;
}

describe("SSE parser", () => {
  it("parses named events, default message events, comments, and blank lines in one chunk", () => {
    const input =
      ": keepalive\n\n" +
      "event: meta\ndata: {\"request_id\":\"abc\"}\n\n" +
      "data: plain message\n\n" +
      "event: delta\ndata: {\"text\":\"hello\"}\n\n";

    expect(collect([input])).toEqual([
      ["meta", "{\"request_id\":\"abc\"}"],
      ["message", "plain message"],
      ["delta", "{\"text\":\"hello\"}"],
    ]);
  });

  it("handles events split at arbitrary chunk boundaries, including a split CRLF", () => {
    const input = "event: delta\r\ndata: {\"text\":\"hi\"}\r\n\r\nevent: done\r\ndata: {\"finish_reason\":\"stop\"}\r\n\r\n";
    const events = collect([...input], false);

    expect(events).toEqual([
      ["delta", "{\"text\":\"hi\"}"],
      ["done", "{\"finish_reason\":\"stop\"}"],
    ]);
  });

  it("joins multi-line data fields with newlines", () => {
    const events = collect(["event: delta\ndata: line one\ndata: line two\n\n"]);
    expect(events).toEqual([["delta", "line one\nline two"]]);
  });

  it("does not emit comment-only or data-less blocks", () => {
    const events = collect([": ping\n\nevent: status\n\n\n\n"]);
    expect(events).toEqual([]);
  });

  it("flushes a final event that has no trailing blank line", () => {
    const events = collect(["event: done\ndata: {\"ok\":true}"]);
    expect(events).toEqual([["done", "{\"ok\":true}"]]);
  });

  it("continues parsing after a chunk with multiple events", () => {
    const events = collect([
      "event: delta\ndata: a\n\nevent: delta\ndata: b\n\nevent: delta\ndata: c",
      "\n\n",
    ]);
    expect(events.map(([, data]) => data)).toEqual(["a", "b", "c"]);
  });
});
