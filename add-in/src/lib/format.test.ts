import { describe, expect, it } from "vitest";

import { applyOptionsForMode, describeContextMeta, describeFormatting, describePendingContext } from "./format";
import type { ContextMeta, ContextStats } from "../types";

const baseMeta: ContextMeta = {
  scope: "selection",
  fallback: "none",
  target_kind: "selection",
  included_chars: 120,
  estimated_tokens: 30,
  max_context_chars: 160000,
  truncated: false,
  selection_chars: 46,
  document_chars: 400,
  document_paragraphs: 5,
  chunks_total: 0,
  chunks_used: 0,
  outline_entries: 0,
  surrounding_paragraphs_used: 0,
};

describe("context labels", () => {
  it("describes selection context and cursor fallback", () => {
    expect(describeContextMeta(baseMeta)).toBe("Selection · 46 chars");
    expect(describeContextMeta({ ...baseMeta, fallback: "cursor_paragraph", target_kind: "cursor_paragraph" })).toBe(
      "Cursor paragraph · 46 chars",
    );
  });

  it("describes surrounding context with neighbor count and truncation", () => {
    expect(
      describeContextMeta({
        ...baseMeta,
        scope: "surrounding",
        surrounding_paragraphs_used: 4,
        truncated: true,
      }),
    ).toBe("Selection + 4 neighbors · 46 chars · truncated");
  });

  it("describes full-document chunk usage and budget trimming", () => {
    expect(
      describeContextMeta({
        ...baseMeta,
        scope: "full_document",
        target_kind: "document",
        chunks_total: 40,
        chunks_used: 12,
        included_chars: 18000,
        truncated: true,
      }),
    ).toBe("Full document · 12/40 chunks · 18,000 chars · trimmed to budget");
  });

  it("shows table and auxiliary-block usage in the context pill", () => {
    expect(
      describeContextMeta({
        ...baseMeta,
        scope: "full_document",
        target_kind: "document",
        chunks_total: 1,
        chunks_used: 1,
        included_chars: 9419,
        tables_total: 20,
        tables_used: 20,
        auxiliary_blocks_total: 3,
        auxiliary_blocks_used: 2,
        truncated: false,
      }),
    ).toBe("Full document · 1/1 chunks · 9,419 chars · 20/20 tables · 2/3 reference blocks");
  });

  it("describes pending context stats before the meta event arrives", () => {
    const stats: ContextStats = {
      scope: "full_document",
      targetKind: "document",
      selectionChars: 0,
      totalChars: 5000,
      totalParagraphs: 24,
      chunksTotal: 5,
      outlineEntries: 3,
      surroundingParagraphsUsed: 0,
      fallback: "full_document",
    };
    expect(describePendingContext(stats)).toBe("Full document · 24 paragraphs · 5 chunks");
  });

  it("maps each apply mode to the options used when a suggestion is accepted", () => {
    expect(applyOptionsForMode("track_changes")).toEqual({ trackChanges: true });
    expect(applyOptionsForMode("diff_preview")).toEqual({ trackChanges: false });
    expect(applyOptionsForMode("comments")).toEqual({ asComment: true });
    expect(applyOptionsForMode("diff_preview", true)).toEqual({ asComment: true });
    expect(applyOptionsForMode("track_changes", true)).toEqual({ asComment: true });
  });

  it("describes formatting properties as readable badges", () => {
    expect(describeFormatting(undefined)).toEqual([]);
    expect(describeFormatting({})).toEqual([]);
    expect(
      describeFormatting({
        bold: true,
        italic: false,
        underline: true,
        strikethrough: false,
        style: "Heading2",
        alignment: "center",
        font_name: "Calibri",
        font_size: 11.5,
        font_color: "#ff0000",
      }),
    ).toEqual([
      "Bold",
      "Not italic",
      "Underline",
      "No strikethrough",
      "Style: Heading 2",
      "Alignment: Center",
      "Font: Calibri",
      "Font size: 11.5 pt",
      "Color: #FF0000",
    ]);
  });
});
