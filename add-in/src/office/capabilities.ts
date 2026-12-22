import type { ApplyMode } from "../types";

export interface WordCapabilities {
  hostDetected: boolean;
  paragraphRanges: boolean;
  comments: boolean;
  trackChanges: boolean;
}

export function isWordApiSupported(version: string): boolean {
  try {
    if (typeof Office === "undefined") {
      return false;
    }
    const requirements = Office.context?.requirements;
    if (!requirements || typeof requirements.isSetSupported !== "function") {
      return false;
    }
    return Boolean(requirements.isSetSupported("WordApi", version));
  } catch {
    return false;
  }
}

export function detectCapabilities(wordHostDetected: boolean): WordCapabilities {
  if (!wordHostDetected) {
    return {
      hostDetected: false,
      paragraphRanges: false,
      comments: false,
      trackChanges: false,
    };
  }
  return {
    hostDetected: true,
    // Paragraph.getRange and document.properties.title are WordApi 1.3.
    paragraphRanges: isWordApiSupported("1.3"),
    // Range.insertComment and document.changeTrackingMode are WordApi 1.4.
    comments: isWordApiSupported("1.4"),
    trackChanges: isWordApiSupported("1.4"),
  };
}

export function isApplyModeSupported(mode: ApplyMode, capabilities: WordCapabilities): boolean {
  if (mode === "comments") {
    return capabilities.comments;
  }
  if (mode === "track_changes") {
    return capabilities.trackChanges;
  }
  return true;
}

export function defaultApplyMode(capabilities: WordCapabilities): ApplyMode {
  if (capabilities.trackChanges) {
    return "track_changes";
  }
  if (capabilities.comments) {
    return "comments";
  }
  return "diff_preview";
}

export function applyModeUnavailableReason(mode: ApplyMode, capabilities: WordCapabilities): string | null {
  if (isApplyModeSupported(mode, capabilities)) {
    return null;
  }
  if (!capabilities.hostDetected) {
    return "Open this task pane inside Microsoft Word to edit the document.";
  }
  return mode === "track_changes"
    ? "Track Changes needs WordApi 1.4 (recent Office 365 or Word 2021+ builds)."
    : "Word comments need WordApi 1.4 (recent Office 365 or Word 2021+ builds).";
}
