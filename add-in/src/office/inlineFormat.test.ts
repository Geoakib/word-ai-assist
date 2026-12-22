import { describe, expect, it } from "vitest";

import {
  describeInlineFormatting,
  hasInlineMarkdown,
  parseInlineMarkdown,
  stripInlineMarkdown,
} from "./inlineFormat";

describe("inline Markdown parsing", () => {
  it("returns plain text as a single unflagged segment", () => {
    expect(parseInlineMarkdown("Plain sentence.")).toEqual([
      { text: "Plain sentence.", bold: false, italic: false },
    ]);
    expect(parseInlineMarkdown("")).toEqual([]);
  });

  it("parses bold, italic, and bold-italic markers", () => {
    expect(parseInlineMarkdown("Use **bold** and *italic* and ***both***.")).toEqual([
      { text: "Use ", bold: false, italic: false },
      { text: "bold", bold: true, italic: false },
      { text: " and ", bold: false, italic: false },
      { text: "italic", bold: false, italic: true },
      { text: " and ", bold: false, italic: false },
      { text: "both", bold: true, italic: true },
      { text: ".", bold: false, italic: false },
    ]);
  });

  it("supports nested formatting and merges adjacent matching segments", () => {
    expect(parseInlineMarkdown("**bold *italic* text**")).toEqual([
      { text: "bold ", bold: true, italic: false },
      { text: "italic", bold: true, italic: true },
      { text: " text", bold: true, italic: false },
    ]);
    expect(parseInlineMarkdown("*italic **bold** text*")).toEqual([
      { text: "italic ", bold: false, italic: true },
      { text: "bold", bold: true, italic: true },
      { text: " text", bold: false, italic: true },
    ]);
  });

  it("leaves unmatched markers, spaced asterisks, and multi-line markers literal", () => {
    expect(parseInlineMarkdown("**unclosed")).toEqual([{ text: "**unclosed", bold: false, italic: false }]);
    expect(parseInlineMarkdown("2 * 3 * 4")).toEqual([{ text: "2 * 3 * 4", bold: false, italic: false }]);
    expect(parseInlineMarkdown("*one\ntwo*")).toEqual([{ text: "*one\ntwo*", bold: false, italic: false }]);
    expect(parseInlineMarkdown("****")).toEqual([{ text: "****", bold: false, italic: false }]);
  });

  it("handles escaped asterisks and preserves them as literal text", () => {
    expect(parseInlineMarkdown("2 \\* 3 \\* 4")).toEqual([{ text: "2 * 3 * 4", bold: false, italic: false }]);
    expect(parseInlineMarkdown("**say \\*hi\\***")).toEqual([
      { text: "say *hi*", bold: true, italic: false },
    ]);
    expect(stripInlineMarkdown("**a** and *b*")).toBe("a and b");
  });

  it("reports inline formatting presence and readable labels", () => {
    expect(hasInlineMarkdown("plain")).toBe(false);
    expect(hasInlineMarkdown("**bold**")).toBe(true);
    expect(describeInlineFormatting("**a** *b* ***c***")).toEqual([
      "Inline bold",
      "Inline italic",
      "Inline bold + italic",
    ]);
    expect(describeInlineFormatting("plain")).toEqual([]);
  });
});
