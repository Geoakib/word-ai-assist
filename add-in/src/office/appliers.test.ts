import { afterEach, describe, expect, it, vi } from "vitest";

import type { ContextSnapshot, EditProposal } from "../types";
import {
  applyProposal,
  boundarySearchSegment,
  buildCommentText,
  DocumentEditError,
  hasFormatting,
  isHeadingStyleName,
  isInsertionScope,
  isMultiCellTableRange,
} from "./appliers";

const snapshot: ContextSnapshot = {
  scope: "selection",
  selectionText: "The system is very fast and it is also quick.",
  actualSelectionText: "The system is very fast and it is also quick.",
  cursorParagraphText: "The system is very fast and it is also quick.",
  capturedAt: 0,
};

const proposal: EditProposal = {
  id: "test-1",
  target_scope: "selection",
  original_excerpt: "The system is very fast and it is also quick.",
  proposed_text: "The system is fast and responsive.",
  rationale: "Removes redundancy.",
  mode_hint: "track_changes",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("comment drafting", () => {
  it("includes the rewrite and concise rationale", () => {
    expect(buildCommentText(proposal)).toBe(
      "Suggested rewrite:\nThe system is fast and responsive.\n\nRationale: Removes redundancy.",
    );
  });

  it("turns an empty proposed text into an explicit deletion suggestion", () => {
    const text = buildCommentText({ ...proposal, proposed_text: "" });
    expect(text).toContain("Suggested action: Delete this text.");
    expect(text).toContain("Rationale: Removes redundancy.");
  });

  it("normalizes CRLF in proposed text", () => {
    const text = buildCommentText({ ...proposal, proposed_text: "First paragraph.\r\n\r\nSecond paragraph." });
    expect(text).toContain("First paragraph.\n\nSecond paragraph.");
  });

  it("describes formatting-only suggestions without repeating unchanged text", () => {
    const text = buildCommentText({
      ...proposal,
      proposed_text: proposal.original_excerpt,
      formatting: { bold: true, style: "Heading2", alignment: "center" },
    });
    expect(text).toContain("Suggested formatting: Bold, Style: Heading 2, Alignment: Center");
    expect(text).not.toContain("Suggested rewrite:");
    expect(text).toContain("Rationale: Removes redundancy.");
  });

  it("includes formatting alongside a rewritten text suggestion", () => {
    const text = buildCommentText({
      ...proposal,
      formatting: { italic: true, font_size: 11.5, font_color: "#ff0000" },
    });
    expect(text).toContain("Suggested rewrite:\nThe system is fast and responsive.");
    expect(text).toContain("Suggested formatting: Italic, Font size: 11.5 pt, Color: #FF0000");
  });

  it("detects empty and non-empty formatting specs", () => {
    expect(hasFormatting(undefined)).toBe(false);
    expect(hasFormatting({})).toBe(false);
    expect(hasFormatting({ bold: true })).toBe(true);
  });

  it("strips inline Markdown markers from comment text and summarizes them", () => {
    const text = buildCommentText({
      ...proposal,
      original_excerpt: "The old sentence.",
      proposed_text: "The **new** *sentence*.",
    });
    expect(text).toContain("Suggested rewrite:\nThe new sentence.");
    expect(text).not.toContain("**");
    expect(text).toContain("Suggested inline formatting: bold, italic");
  });

  it("describes inline-only formatting without repeating unchanged text", () => {
    const text = buildCommentText({
      ...proposal,
      original_excerpt: "Keep this sentence.",
      proposed_text: "**Keep** this sentence.",
    });
    expect(text).toContain("Suggested inline formatting: bold");
    expect(text).not.toContain("Suggested rewrite:");
  });
});

describe("apply safety guards", () => {
  it("refuses to touch the document when the Word host is unavailable", async () => {
    await expect(applyProposal(proposal, snapshot)).rejects.toMatchObject({
      name: "DocumentEditError",
      code: "CAPABILITY_UNSUPPORTED",
    });
  });

  it("refuses comments when WordApi 1.4 is unavailable, before entering Word.run", async () => {
    vi.stubGlobal("Word", {});
    vi.stubGlobal("Office", {
      context: { requirements: { isSetSupported: () => false } },
    });

    await expect(applyProposal(proposal, snapshot, { asComment: true })).rejects.toMatchObject({
      code: "CAPABILITY_UNSUPPORTED",
    });
    await expect(DocumentEditError).toBeDefined();
  });

  it("rejects a blank original excerpt without entering Word.run", async () => {
    vi.stubGlobal("Word", {});
    vi.stubGlobal("Office", {
      context: { requirements: { isSetSupported: () => true } },
    });

    await expect(applyProposal({ ...proposal, original_excerpt: "   " }, snapshot)).rejects.toMatchObject({
      code: "DOCUMENT_CHANGED",
    });
  });

  it("derives short boundary search segments for long or multiline selections", () => {
    expect(boundarySearchSegment("Short selection.", false)).toBeNull();
    expect(boundarySearchSegment("Short selection.", true)).toBeNull();

    const multiline = "First line of the selection.\nSecond line in the middle.\nLast line ends the selection.";
    expect(boundarySearchSegment(multiline, false)).toBe("First line of the selection.");
    expect(boundarySearchSegment(multiline, true)).toBe("Last line ends the selection.");

    const long = "word ".repeat(100).trim();
    const startSegment = boundarySearchSegment(long, false);
    const endSegment = boundarySearchSegment(long, true);
    expect(startSegment).not.toBeNull();
    expect(endSegment).not.toBeNull();
    expect(startSegment?.startsWith("word word")).toBe(true);
    expect(endSegment?.endsWith("word")).toBe(true);
    expect((startSegment ?? "").length).toBeLessThanOrEqual(200);
    expect((endSegment ?? "").length).toBeLessThanOrEqual(200);
    expect((endSegment ?? "").length).toBeGreaterThan(150);
  });

  it("flags ranges that span multiple table cells while allowing a single cell", () => {
    expect(isMultiCellTableRange(true, false)).toBe(true);
    expect(isMultiCellTableRange(true, true)).toBe(false);
    expect(isMultiCellTableRange(false, false)).toBe(false);
    expect(isMultiCellTableRange(false, true)).toBe(false);
  });

  it("recognizes heading and title built-in styles for Normal-style insertion normalization", () => {
    expect(isHeadingStyleName("Heading1")).toBe(true);
    expect(isHeadingStyleName("heading 2")).toBe(true);
    expect(isHeadingStyleName("Heading9")).toBe(true);
    expect(isHeadingStyleName("Title")).toBe(true);
    expect(isHeadingStyleName("Normal")).toBe(false);
    expect(isHeadingStyleName("Quote")).toBe(false);
    expect(isHeadingStyleName(undefined)).toBe(false);
  });

  it("classifies insertion scopes separately from replacement scopes", () => {
    expect(isInsertionScope("insert_at_cursor")).toBe(true);
    expect(isInsertionScope("insert_at_end")).toBe(true);
    expect(isInsertionScope("insert_before")).toBe(true);
    expect(isInsertionScope("insert_after")).toBe(true);
    expect(isInsertionScope("selection")).toBe(false);
    expect(isInsertionScope("paragraph")).toBe(false);
    expect(isInsertionScope("document")).toBe(false);
  });

  it("exposes a typed error class with a stable name", () => {
    const error = new DocumentEditError("TARGET_AMBIGUOUS", "ambiguous");
    expect(error).toBeInstanceOf(Error);
    expect(error.name).toBe("DocumentEditError");
    expect(error.code).toBe("TARGET_AMBIGUOUS");
  });
});
