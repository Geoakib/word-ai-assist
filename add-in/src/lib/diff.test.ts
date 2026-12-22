import { describe, expect, it } from "vitest";

import {
  buildDiffParts,
  buildSplitColumns,
  DIFF_FULL_DIFF_LIMIT,
  exceedsFullDiffLimit,
} from "./diff";

function reconstruct(parts: ReturnType<typeof buildDiffParts>): { original: string; proposed: string } {
  return {
    original: parts.filter((part) => !part.added).map((part) => part.value).join(""),
    proposed: parts.filter((part) => !part.removed).map((part) => part.value).join(""),
  };
}

describe("diff parts", () => {
  it("marks insertions when the original text is empty", () => {
    const parts = buildDiffParts("", "Brand new sentence.");
    expect(parts).toEqual([{ value: "Brand new sentence.", added: true, removed: false }]);
    expect(reconstruct(parts).proposed).toBe("Brand new sentence.");
    expect(reconstruct(parts).original).toBe("");
  });

  it("marks deletions when the proposed text is empty", () => {
    const parts = buildDiffParts("Delete this sentence.", "");
    expect(parts).toEqual([{ value: "Delete this sentence.", added: false, removed: true }]);
    expect(reconstruct(parts).original).toBe("Delete this sentence.");
    expect(reconstruct(parts).proposed).toBe("");
  });

  it("returns no parts when both sides are empty", () => {
    expect(buildDiffParts("", "")).toEqual([]);
  });

  it("returns a single unchanged part for identical text", () => {
    expect(buildDiffParts("Same text.", "Same text.")).toEqual([
      { value: "Same text.", added: false, removed: false },
    ]);
  });

  it("reconstructs original and proposed text for word-level changes", () => {
    const original = "The system is very fast and it is also quick.";
    const proposed = "The system is fast and responsive.";
    const parts = buildDiffParts(original, proposed);
    const rebuilt = reconstruct(parts);

    expect(rebuilt.original).toBe(original);
    expect(rebuilt.proposed).toBe(proposed);
    expect(parts.some((part) => part.removed && part.value.includes("very"))).toBe(true);
    expect(parts.some((part) => part.added && part.value.includes("responsive"))).toBe(true);
    expect(parts.some((part) => part.removed && part.added)).toBe(false);
  });

  it("reconstructs texts with paragraph breaks and Unicode", () => {
    const original = "Première phrase.\n\nDeuxième phrase — avec précision.";
    const proposed = "Première phrase.\n\nDeuxième phrase, plus précise.";
    const rebuilt = reconstruct(buildDiffParts(original, proposed));

    expect(rebuilt.original).toBe(original);
    expect(rebuilt.proposed).toBe(proposed);
  });

  it("falls back to a whole-text preview above the full-diff limit", () => {
    const half = Math.floor(DIFF_FULL_DIFF_LIMIT / 2);
    const original = "a".repeat(half);
    const proposed = "b".repeat(half + 1);
    expect(exceedsFullDiffLimit(original, proposed)).toBe(true);

    const parts = buildDiffParts(original, proposed);
    expect(parts).toEqual([
      { value: original, added: false, removed: true },
      { value: proposed, added: true, removed: false },
    ]);
    const split = buildSplitColumns(parts);
    expect(split.original).toEqual([{ value: original, added: false, removed: true }]);
    expect(split.proposed).toEqual([{ value: proposed, added: true, removed: false }]);
  });

  it("handles maximum-size inputs without word-level diffing", () => {
    const original = "word ".repeat(8_000);
    const proposed = original.replace(/word/g, "term");
    expect(original.length + proposed.length).toBeGreaterThan(40_000);
    const start = performance.now();
    const parts = buildDiffParts(original, proposed);
    const elapsed = performance.now() - start;
    expect(parts).toHaveLength(2);
    expect(elapsed).toBeLessThan(100);
  });

  it("keeps large one-sided insertions and deletions as a single part", () => {
    const large = "text ".repeat(8_000);
    expect(buildDiffParts("", large)).toEqual([{ value: large, added: true, removed: false }]);
    expect(buildDiffParts(large, "")).toEqual([{ value: large, added: false, removed: true }]);
  });

  it("does not flag inputs at or below the limit", () => {
    const half = DIFF_FULL_DIFF_LIMIT / 2;
    expect(exceedsFullDiffLimit("a".repeat(half), "b".repeat(half))).toBe(false);
    expect(exceedsFullDiffLimit("a".repeat(half), "b".repeat(half + 1))).toBe(true);
  });

  it("builds side-by-side columns with unchanged text on both and changes only on their side", () => {
    const parts = buildDiffParts("alpha beta gamma", "alpha delta gamma");
    const split = buildSplitColumns(parts);
    const leftText = split.original.map((part) => part.value).join("");
    const rightText = split.proposed.map((part) => part.value).join("");

    expect(leftText).toBe("alpha beta gamma");
    expect(rightText).toBe("alpha delta gamma");
    expect(split.original.some((part) => part.added)).toBe(false);
    expect(split.proposed.some((part) => part.removed)).toBe(false);
    expect(split.original.some((part) => part.removed && part.value.includes("beta"))).toBe(true);
    expect(split.proposed.some((part) => part.added && part.value.includes("delta"))).toBe(true);
  });
});
