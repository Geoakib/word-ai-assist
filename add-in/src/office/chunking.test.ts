import { describe, expect, it } from "vitest";

import {
  buildChunks,
  buildOutline,
  detectHeadingLevel,
  MAX_OUTLINE_ENTRIES,
  splitLongText,
} from "./chunking";

describe("heading detection and outline", () => {
  it("recognizes Title, Heading N, and H N styles case-insensitively", () => {
    expect(detectHeadingLevel("Title")).toBe(0);
    expect(detectHeadingLevel("Heading 1")).toBe(1);
    expect(detectHeadingLevel("heading 3")).toBe(3);
    expect(detectHeadingLevel("H2")).toBe(2);
    expect(detectHeadingLevel("Heading 10")).toBeNull();
    expect(detectHeadingLevel("Normal")).toBeNull();
    expect(detectHeadingLevel(undefined)).toBeNull();
  });

  it("uses styleBuiltIn for headings when localized style names do not match English", () => {
    expect(detectHeadingLevel("Überschrift 1", "Heading1")).toBe(1);
    expect(detectHeadingLevel("Título", "Title")).toBe(0);
    expect(detectHeadingLevel("Heading 3", "Heading2")).toBe(2);
    expect(detectHeadingLevel("Titre 4", "Other")).toBeNull();
    expect(buildOutline(["Einleitung", "Methode"], ["Überschrift 1", "Benutzerdefiniert"], ["Heading1", "Normal"])).toEqual([
      { index: 1, level: 1, text: "Einleitung" },
    ]);
  });

  it("builds a 1-based outline and skips empty headings and body paragraphs", () => {
    const paragraphs = ["Grant Proposal", "Overview", "", "Methods", "Detail", "Results"];
    const styles = ["Title", "Heading 1", "Heading 1", "heading 2", "Normal", "Heading 1"];

    expect(buildOutline(paragraphs, styles)).toEqual([
      { index: 1, level: 0, text: "Grant Proposal" },
      { index: 2, level: 1, text: "Overview" },
      { index: 4, level: 2, text: "Methods" },
      { index: 6, level: 1, text: "Results" },
    ]);
  });

  it("caps outline entries", () => {
    const paragraphs = Array.from({ length: MAX_OUTLINE_ENTRIES + 20 }, (_, index) => `Heading ${index}`);
    const styles = paragraphs.map(() => "Heading 1");
    expect(buildOutline(paragraphs, styles)).toHaveLength(MAX_OUTLINE_ENTRIES);
  });
});

describe("long text splitting", () => {
  it("splits oversized paragraphs on sentence boundaries", () => {
    const text = Array.from({ length: 12 }, (_, index) => `Sentence number ${index + 1} has words.`).join(" ");
    const pieces = splitLongText(text, 90);

    expect(pieces.length).toBeGreaterThan(1);
    expect(pieces.every((piece) => piece.length <= 90)).toBe(true);
    expect(pieces.join(" ").replace(/\s+/g, " ")).toBe(text.replace(/\s+/g, " "));
  });

  it("hard-splits a single unbroken block", () => {
    const pieces = splitLongText("x".repeat(250), 100);
    expect(pieces.map((piece) => piece.length)).toEqual([100, 100, 50]);
  });

  it("returns the original when it already fits", () => {
    expect(splitLongText("short", 100)).toEqual(["short"]);
  });
});

describe("document chunking", () => {
  it("groups short paragraphs, skips blanks, and keeps 1-based paragraph ranges", () => {
    const chunks = buildChunks(
      ["First paragraph is short.", "Second paragraph also short.", "", "Third."],
      30,
      80,
    );

    expect(chunks.map((chunk) => chunk.id)).toEqual(["chunk-1", "chunk-2", "chunk-3"]);
    expect(chunks.map((chunk) => chunk.text)).toEqual([
      "First paragraph is short.",
      "Second paragraph also short.",
      "Third.",
    ]);
    expect(chunks.map((chunk) => [chunk.paragraph_start, chunk.paragraph_end])).toEqual([
      [1, 1],
      [2, 2],
      [4, 4],
    ]);
    expect(chunks.every((chunk) => chunk.char_count === chunk.text.length)).toBe(true);
  });

  it("combines paragraphs that fit the target size", () => {
    const chunks = buildChunks(["Alpha.", "Beta.", "Gamma."], 100, 200);
    expect(chunks).toHaveLength(1);
    expect(chunks[0]?.text).toBe("Alpha.\n\nBeta.\n\nGamma.");
    expect(chunks[0]?.paragraph_start).toBe(1);
    expect(chunks[0]?.paragraph_end).toBe(3);
  });

  it("splits oversized paragraphs into sequential chunks tied to one paragraph index", () => {
    const long = Array.from({ length: 20 }, (_, index) => `Clause ${index + 1} explains the method in detail.`).join(" ");
    const chunks = buildChunks(["Heading", long, "Tail paragraph."], 120, 140);

    expect(chunks.every((chunk) => chunk.text.length <= 140)).toBe(true);
    const longChunks = chunks.filter((chunk) => chunk.paragraph_start === 2);
    expect(longChunks.length).toBeGreaterThan(1);
    expect(longChunks.every((chunk) => chunk.paragraph_end === 2)).toBe(true);
    expect(chunks[chunks.length - 1]?.text).toBe("Tail paragraph.");
    expect(chunks[chunks.length - 1]?.paragraph_start).toBe(3);
    expect(new Set(chunks.map((chunk) => chunk.id)).size).toBe(chunks.length);
  });

  it("returns no chunks for an empty document", () => {
    expect(buildChunks(["", "   "])).toEqual([]);
  });
});
