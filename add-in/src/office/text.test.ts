import { describe, expect, it } from "vitest";

import { canonicalText, cleanParagraphText, excerptMatches, looseKey, matchKey, truncateText } from "./text";

describe("Word text normalization", () => {
  it("converts CR/CRLF paragraph marks and non-breaking spaces, and trims trailing breaks", () => {
    expect(canonicalText("First line\rSecond line\r\nThird\u00a0line\r\r")).toBe(
      "First line\nSecond line\nThird line",
    );
  });

  it("strips trailing paragraph marks for paragraph excerpts", () => {
    expect(cleanParagraphText("A complete paragraph.\r")).toBe("A complete paragraph.");
  });

  it("matches excerpts while tolerating Word whitespace differences", () => {
    expect(excerptMatches("The   system is fast.\r\n", "The system is fast.")).toBe(true);
    expect(matchKey("  one  two \r\n three \r\n")).toBe("one two\nthree");
    expect(excerptMatches("The system is fast.", "The system is quick.")).toBe(false);
    expect(excerptMatches("", "")).toBe(false);
  });

  it("produces a case-folded, whitespace-collapsed key for anchor searches", () => {
    expect(looseKey("  The   Quick\nBrown  ")).toBe("the quick brown");
  });

  it("truncates with an ellipsis and respects very small limits", () => {
    expect(truncateText("abcdefghij", 6)).toBe("abcde…");
    expect(truncateText("abc", 10)).toBe("abc");
    expect(truncateText("abcdefghij", 1)).toBe("a");
    expect(truncateText("abcdefghij", 0)).toBe("");
  });
});
