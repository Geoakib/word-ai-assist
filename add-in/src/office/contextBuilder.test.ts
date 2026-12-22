import { describe, expect, it } from "vitest";

import { collectNeighbors, locateCursorAnchor, locateParagraphRun } from "./contextBuilder";

describe("paragraph anchor matching", () => {
  const body = ["Intro", "The quick brown fox jumps over the lazy dog.", "Methods", "Dup", "Results", "Dup"];

  it("locates a selected paragraph run when the selection covers multiple paragraphs", () => {
    const selectedParagraphs = ["The quick brown fox jumps over the lazy dog.", "Methods"];
    expect(locateParagraphRun(body, selectedParagraphs, "The quick brown fox jumps over the lazy dog.\n\nMethods")).toEqual({
      start: 1,
      end: 2,
    });
  });

  it("uses the selected text to disambiguate duplicate paragraphs", () => {
    const all = ["A", "Dup", "B", "Dup", "C", "Dup"];
    const selectedParagraphs = ["Dup", "C"];
    const selectedText = "Dup\n\nC";

    const run = locateParagraphRun(all, selectedParagraphs, selectedText);
    expect(run).toEqual({ start: 3, end: 4 });
  });

  it("falls back to the paragraph containing a partial selected text", () => {
    const run = locateParagraphRun(body, ["The quick brown fox jumps over the lazy dog."], "quick brown fox");
    expect(run).toEqual({ start: 1, end: 1 });
  });

  it("returns null when neither selected paragraphs nor selected text occur in the body", () => {
    expect(locateParagraphRun(body, ["Missing paragraph"], "missing text")).toBeNull();
  });

  it("locates a cursor paragraph by normalized text", () => {
    expect(locateCursorAnchor(["", "One", "Two\r"], "Two")).toEqual({ start: 2, end: 2 });
    expect(locateCursorAnchor(["One"], "Missing")).toBeNull();
    expect(locateCursorAnchor(["One"], "")).toBeNull();
  });
});

describe("neighbor collection", () => {
  it("collects nearest non-empty paragraphs in natural order around the anchor", () => {
    const all = ["P1", "", "P2", "P3", "SELECTED", "F1", "", "F2", "F3"];
    const neighbors = collectNeighbors(all, { start: 4, end: 4 }, 5_000, 2);

    expect(neighbors.preceding).toEqual(["P2", "P3"]);
    expect(neighbors.following).toEqual(["F1", "F2"]);
  });

  it("never returns more than the paragraph limit", () => {
    const all = ["A", "B", "C", "D", "SEL", "E", "F", "G", "H"];
    const neighbors = collectNeighbors(all, { start: 4, end: 4 }, 5_000, 3);
    expect(neighbors.preceding).toEqual(["B", "C", "D"]);
    expect(neighbors.following).toEqual(["E", "F", "G"]);
  });

  it("enforces the side character budget independently for preceding and following paragraphs", () => {
    const all = ["12345678", "abcdefgh", "SEL", "following", "second follow"];
    const neighbors = collectNeighbors(all, { start: 2, end: 2 }, 12, 3);

    expect(neighbors.preceding).toEqual(["abcdefgh"]);
    expect(neighbors.following).toEqual(["following"]);
  });

  it("handles first and last paragraphs without neighbors", () => {
    expect(collectNeighbors(["Only"], { start: 0, end: 0 })).toEqual({ preceding: [], following: [] });
  });
});
