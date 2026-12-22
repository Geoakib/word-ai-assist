import { afterEach, describe, expect, it, vi } from "vitest";

import type { DocumentTable } from "../types";
import {
  batchItems,
  collectNeighbors,
  extractContext,
  locateCursorAnchor,
  locateParagraphRun,
  normalizeAuxiliaryBlockText,
  normalizeTableCellText,
  selectRelevantTables,
} from "./contextBuilder";

afterEach(() => {
  vi.unstubAllGlobals();
});

interface FakeWordOptions {
  selectionText?: string;
  bodyTexts?: string[];
  tables?: string[][][];
  tablesError?: boolean;
  auxiliaryError?: boolean;
}

function installFakeWord(options: FakeWordOptions = {}): void {
  const paragraphs = (options.bodyTexts ?? ["Body paragraph."]).map((text) => ({
    text,
    style: "Normal",
    styleBuiltIn: "Normal",
    tableNestingLevel: 0,
    load: vi.fn(),
  }));
  const tableItems = (options.tables ?? []).map((rows) => ({
    rows: {
      load: vi.fn(),
      items: rows.map((row) => ({
        cells: {
          load: vi.fn(),
          items: row.map((value) => ({ value, load: vi.fn() })),
        },
      })),
    },
  }));
  const selection = {
    text: options.selectionText ?? "",
    load: vi.fn(),
    paragraphs: {
      load: vi.fn(),
      items: [] as unknown[],
    },
  };
  const body = {
    paragraphs: {
      load: vi.fn(),
      items: paragraphs,
    },
    get tables() {
      if (options.tablesError) {
        throw new Error("tables unavailable");
      }
      return { load: vi.fn(), items: tableItems };
    },
    ...(options.auxiliaryError
      ? {
          footnotes: { load: () => { throw new Error("footnotes unavailable"); } },
          endnotes: { load: () => { throw new Error("endnotes unavailable"); } },
          getComments: () => {
            throw new Error("comments unavailable");
          },
        }
      : {}),
  };
  const document = {
    getSelection: () => selection,
    properties: { title: "", load: vi.fn() },
    body,
    sections: options.auxiliaryError
      ? { load: () => { throw new Error("sections unavailable"); }, items: [] as unknown[] }
      : { load: vi.fn(), items: [] as unknown[] },
  };
  const context = { document, sync: vi.fn(async () => undefined) };
  vi.stubGlobal("Word", {
    run: async (callback: (requestContext: typeof context) => Promise<unknown>) => callback(context),
  });
  vi.stubGlobal("Office", {
    context: {
      requirements: {
        isSetSupported: (api: string, version: string) =>
          api === "WordApi" && (version === "1.3" || (options.auxiliaryError && (version === "1.4" || version === "1.5"))),
      },
    },
  });
}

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

describe("Word table and auxiliary extraction", () => {
  it("caps extracted tables but preserves the real document total and warns", async () => {
    const tables = Array.from({ length: 45 }, (_, index) => [
      [`Header ${index}`, "Value"],
      [`Row ${index}`, "1"],
    ]);
    installFakeWord({ tables });

    const built = await extractContext("full_document");

    expect(built.payload.tables).toHaveLength(40);
    expect(built.payload.total_tables_in_document).toBe(45);
    expect(built.payload.tables[0]).toMatchObject({
      id: "table-1",
      total_rows: 2,
      total_columns: 2,
      truncated: false,
    });
    expect(built.warnings.some((warning) => warning.includes("first 40 of 45 tables"))).toBe(true);
  });

  it("reports a warning instead of silently returning no tables when extraction fails", async () => {
    installFakeWord({ tablesError: true });

    const built = await extractContext("full_document");

    expect(built.payload.tables).toEqual([]);
    expect(built.payload.total_tables_in_document).toBe(0);
    expect(built.warnings.some((warning) => warning.includes("Table content could not be read"))).toBe(true);
  });

  it("marks oversized tables, keeps their real row/column totals, and warns", async () => {
    const rows = Array.from({ length: 130 }, (_, rowIndex) =>
      Array.from({ length: 32 }, (_, columnIndex) => `r${rowIndex}c${columnIndex}`),
    );
    installFakeWord({ tables: [rows] });

    const built = await extractContext("full_document");

    expect(built.payload.tables).toHaveLength(1);
    const table = built.payload.tables[0]!;
    expect(table.rows).toHaveLength(120);
    expect(table.rows[0]).toHaveLength(30);
    expect(table.total_rows).toBe(130);
    expect(table.total_columns).toBe(32);
    expect(table.truncated).toBe(true);
    expect(built.warnings.some((warning) => warning.includes("Some large tables were truncated"))).toBe(true);
  });

  it("warns when auxiliary reference blocks cannot be read", async () => {
    installFakeWord({ auxiliaryError: true });

    const built = await extractContext("full_document");

    expect(built.warnings).toEqual(
      expect.arrayContaining([
        expect.stringContaining("Header and footer reference text could not be read"),
        expect.stringContaining("Footnote reference text could not be read"),
        expect.stringContaining("Endnote reference text could not be read"),
        expect.stringContaining("Comment reference text could not be read"),
      ]),
    );
  });
});
