import { afterEach, describe, expect, it, vi } from "vitest";

import {
  applyModeUnavailableReason,
  defaultApplyMode,
  detectCapabilities,
  isApplyModeSupported,
  isWordApiSupported,
} from "./capabilities";

function stubOffice(supportedVersions: string[]): void {
  vi.stubGlobal("Office", {
    context: {
      requirements: {
        isSetSupported: (set: string, version: string) =>
          set === "WordApi" && supportedVersions.includes(version),
      },
    },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Word capability detection", () => {
  it("reports no capabilities when the Word host is not detected", () => {
    stubOffice(["1.1", "1.3", "1.4"]);
    const capabilities = detectCapabilities(false);

    expect(capabilities).toEqual({
      hostDetected: false,
      paragraphRanges: false,
      comments: false,
      trackChanges: false,
    });
    expect(defaultApplyMode(capabilities)).toBe("diff_preview");
    expect(applyModeUnavailableReason("comments", capabilities)).toContain("inside Microsoft Word");
  });

  it("degrades cleanly on WordApi 1.3 without comments or track changes", () => {
    stubOffice(["1.1", "1.3"]);
    const capabilities = detectCapabilities(true);

    expect(capabilities.paragraphRanges).toBe(true);
    expect(capabilities.comments).toBe(false);
    expect(capabilities.trackChanges).toBe(false);
    expect(isApplyModeSupported("diff_preview", capabilities)).toBe(true);
    expect(isApplyModeSupported("comments", capabilities)).toBe(false);
    expect(isApplyModeSupported("track_changes", capabilities)).toBe(false);
    expect(defaultApplyMode(capabilities)).toBe("diff_preview");
    expect(applyModeUnavailableReason("comments", capabilities)).toContain("WordApi 1.4");
    expect(applyModeUnavailableReason("track_changes", capabilities)).toContain("WordApi 1.4");
    expect(applyModeUnavailableReason("diff_preview", capabilities)).toBeNull();
  });

  it("enables all three apply modes when WordApi 1.4 is supported", () => {
    stubOffice(["1.1", "1.3", "1.4"]);
    const capabilities = detectCapabilities(true);

    expect(capabilities).toEqual({
      hostDetected: true,
      paragraphRanges: true,
      comments: true,
      trackChanges: true,
    });
    expect(defaultApplyMode(capabilities)).toBe("track_changes");
    for (const mode of ["track_changes", "comments", "diff_preview"] as const) {
      expect(isApplyModeSupported(mode, capabilities)).toBe(true);
      expect(applyModeUnavailableReason(mode, capabilities)).toBeNull();
    }
  });

  it("survives a missing Office global or a throwing requirements API", () => {
    expect(isWordApiSupported("1.4")).toBe(false);
    vi.stubGlobal("Office", {
      context: {
        requirements: {
          isSetSupported: () => {
            throw new Error("not ready");
          },
        },
      },
    });
    expect(isWordApiSupported("1.4")).toBe(false);
    expect(detectCapabilities(true).comments).toBe(false);
  });

  it("falls back to comments when only comments are supported, and diff preview otherwise", () => {
    const base = { hostDetected: true, paragraphRanges: true, comments: true, trackChanges: false };
    expect(defaultApplyMode(base)).toBe("comments");
    expect(defaultApplyMode({ ...base, comments: false })).toBe("diff_preview");
  });
});
