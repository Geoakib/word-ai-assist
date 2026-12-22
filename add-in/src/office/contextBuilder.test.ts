import { describe, expect, it } from "vitest";

import type { DocumentTable } from "../types";
import {
  batchItems,
  collectNeighbors,
  locateCursorAnchor,
  locateParagraphRun,
  normalizeAuxiliaryBlockText,
  normalizeTableCellText,
  selectRelevantTables,
} from "./contextBuilder";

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

describe("table context helpers", () => {
  const tables: DocumentTable[] = [
    {
      id: "table-1",
      rows: [
        ["1. = Household Resident", "Respondents By Sex"],
        ["Yes", "200"],
      ],
      truncated: false,
    },
    {
      id: "table-2",
      rows: [["Method", "Description"], ["Survey", "Questionnaire"]],
      truncated: false,
    },
  ];

  it("normalizes cell text to a single line and trims it", () => {
    expect(normalizeTableCellText("  Household\r\nResident \u00a0 200  ")).toBe("Household Resident 200");
    expect(normalizeTableCellText("")).toBe("");
  });

  it("keeps table structure when the selection, cursor, or neighbors hit a cell", () => {
    expect(selectRelevantTables(tables, "Household Resident", "", [], [])).toEqual([tables[0]]);
    expect(selectRelevantTables(tables, "", "", ["Table 2 follows."], ["Survey"])).toEqual([tables[1]]);
    expect(selectRelevantTables(tables, "Unrelated paragraph", "", [], [])).toEqual([]);
    expect(selectRelevantTables(tables, "", "", [], [])).toEqual([]);
  });

  it("normalizes auxiliary header/footer/footnote/comment text to a compact block", () => {
    expect(normalizeAuxiliaryBlockText("  Running\r\nHeader \u00a0 2026  ")).toBe("Running Header 2026");
    expect(normalizeAuxiliaryBlockText("   ")).toBe("");
  });

  it("splits large paragraph/cell lists into fixed-size batches", () => {
    expect(batchItems([1, 2, 3, 4, 5], 2)).toEqual([[1, 2], [3, 4], [5]]);
    expect(batchItems([], 2)).toEqual([]);
    expect(batchItems([1, 2], 0)).toEqual([]);
    expect(batchItems(["a"], 10)).toEqual([["a"]]);
  });
});
