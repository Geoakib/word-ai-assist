import type {
  BuiltContext,
  ContextFallback,
  ContextPayload,
  ContextSnapshot,
  ContextStats,
  OutlineEntry,
  ScopeMode,
} from "../types";
import { isWordApiSupported } from "./capabilities";
import { buildChunks, buildOutline } from "./chunking";
import {
  canonicalText,
  cleanParagraphText,
  looseKey,
  matchKey,
  truncateText,
} from "./text";

export const SURROUNDING_PARAGRAPH_LIMIT = 3;
export const SURROUNDING_SIDE_CHAR_LIMIT = 5_000;
export const SURROUNDING_PARAGRAPH_CHAR_LIMIT = 4_000;

export interface ParagraphRun {
  start: number;
  end: number;
}

export interface SurroundingNeighbors {
  preceding: string[];
  following: string[];
}

function cleanedParagraphs(texts: string[]): string[] {
  return texts.map((text) => cleanParagraphText(text));
}

/**
 * Locate the body-paragraph run that corresponds to the selected paragraphs.
 * Used only as a fallback when WordApi 1.3 paragraph traversal is unavailable.
 */
export function locateParagraphRun(
  allTexts: string[],
  selectedParagraphTexts: string[],
  selectedText: string,
): ParagraphRun | null {
  const body = cleanedParagraphs(allTexts);
  const needles = cleanedParagraphs(selectedParagraphTexts).map(matchKey).filter((key) => key.length > 0);
  const selectedKey = looseKey(canonicalText(selectedText));
  const candidates: Array<ParagraphRun & { hit: boolean }> = [];

  if (needles.length > 0) {
    for (let start = 0; start + needles.length <= body.length; start += 1) {
      let matches = true;
      for (let offset = 0; offset < needles.length; offset += 1) {
        if (matchKey(body[start + offset] ?? "") !== needles[offset]) {
          matches = false;
          break;
        }
      }
      if (!matches) {
        continue;
      }
      const joinedKey = looseKey(body.slice(start, start + needles.length).join(" "));
      const hit =
        selectedKey.length > 0 &&
        joinedKey.length > 0 &&
        (joinedKey.includes(selectedKey) || selectedKey.includes(joinedKey));
      candidates.push({ start, end: start + needles.length - 1, hit });
    }
  }

  if (candidates.length === 0 && selectedKey.length > 0) {
    for (let index = 0; index < body.length; index += 1) {
      const key = looseKey(body[index] ?? "");
      if (key && (key.includes(selectedKey) || selectedKey.includes(key))) {
        candidates.push({ start: index, end: index, hit: true });
        break;
      }
    }
  }

  if (candidates.length === 0) {
    return null;
  }
  const hit = candidates.find((candidate) => candidate.hit) ?? candidates[0];
  return hit ? { start: hit.start, end: hit.end } : null;
}

export function locateCursorAnchor(allTexts: string[], cursorParagraph: string): ParagraphRun | null {
  const key = matchKey(cursorParagraph);
  if (!key) {
    return null;
  }
  const body = cleanedParagraphs(allTexts);
  const index = body.findIndex((paragraph) => matchKey(paragraph) === key);
  return index >= 0 ? { start: index, end: index } : null;
}

export function collectNeighbors(
  allTexts: string[],
  anchor: ParagraphRun,
  sideCharLimit = SURROUNDING_SIDE_CHAR_LIMIT,
  paragraphLimit = SURROUNDING_PARAGRAPH_LIMIT,
): SurroundingNeighbors {
  const body = cleanedParagraphs(allTexts);

  const collect = (indices: number[]): string[] => {
    const collected: string[] = [];
    let used = 0;
    for (const index of indices) {
      const text = (body[index] ?? "").trim();
      if (!text) {
        continue;
      }
      const allowed = sideCharLimit - used;
      if (allowed < 80 && collected.length > 0) {
        break;
      }
      const piece = truncateText(text, Math.min(SURROUNDING_PARAGRAPH_CHAR_LIMIT, allowed));
      if (!piece.trim()) {
        break;
      }
      collected.push(piece);
      used += piece.length;
      if (collected.length >= paragraphLimit) {
        break;
      }
    }
    return collected;
  };

  const precedingIndices: number[] = [];
  for (let index = anchor.start - 1; index >= 0 && precedingIndices.length < paragraphLimit * 2; index -= 1) {
    precedingIndices.push(index);
  }
  const followingIndices: number[] = [];
  for (
    let index = anchor.end + 1;
    index < body.length && followingIndices.length < paragraphLimit * 2;
    index += 1
  ) {
    followingIndices.push(index);
  }

  return {
    preceding: collect(precedingIndices).reverse(),
    following: collect(followingIndices),
  };
}

function emptyPayload(scope: ScopeMode, documentTitle: string): ContextPayload {
  return {
    scope,
    document_title: documentTitle,
    selection: "",
    selection_chars: 0,
    context_fallback: "none",
    cursor_paragraph: "",
    preceding_paragraphs: [],
    following_paragraphs: [],
    total_paragraphs: 0,
    total_chars: 0,
    outline: [],
    chunks: [],
    truncated: false,
  };
}

async function walkNeighborParagraphs(
  context: Word.RequestContext,
  start: Word.Paragraph,
  direction: "previous" | "next",
): Promise<string[]> {
  const collected: string[] = [];
  let used = 0;
  let current: Word.Paragraph = start;

  for (let step = 0; step < SURROUNDING_PARAGRAPH_LIMIT * 2; step += 1) {
    const neighbor = direction === "previous" ? current.getPreviousOrNullObject() : current.getNextOrNullObject();
    neighbor.load("text");
    await context.sync();

    if (neighbor.isNullObject) {
      break;
    }
    const text = cleanParagraphText(neighbor.text).trim();
    if (text) {
      const allowed = SURROUNDING_SIDE_CHAR_LIMIT - used;
      if (allowed < 80 && collected.length > 0) {
        break;
      }
      const piece = truncateText(text, Math.min(SURROUNDING_PARAGRAPH_CHAR_LIMIT, allowed));
      collected.push(piece);
      used += piece.length;
      if (collected.length >= SURROUNDING_PARAGRAPH_LIMIT) {
        break;
      }
    }
    current = neighbor;
  }
  return collected;
}

function deriveTitle(
  explicitTitle: string,
  texts: string[],
  outline: OutlineEntry[],
): string {
  const title = explicitTitle.trim();
  if (title) {
    return title;
  }
  const heading = outline.find((entry) => entry.text.trim());
  if (heading) {
    return heading.text.trim().slice(0, 120);
  }
  const first = texts.find((text) => text.trim());
  return first ? truncateText(first.trim(), 80) : "Untitled document";
}

function buildSnapshot(
  scope: ScopeMode,
  selectionText: string,
  actualSelectionText: string,
  cursorParagraphText: string,
): ContextSnapshot {
  return {
    scope,
    selectionText,
    actualSelectionText,
    cursorParagraphText,
    capturedAt: Date.now(),
  };
}

function buildStats(payload: ContextPayload, targetKind: ContextStats["targetKind"]): ContextStats {
  return {
    scope: payload.scope,
    targetKind,
    selectionChars: payload.selection_chars,
    totalChars: payload.total_chars,
    totalParagraphs: payload.total_paragraphs,
    chunksTotal: payload.chunks.length,
    outlineEntries: payload.outline.length,
    surroundingParagraphsUsed: payload.preceding_paragraphs.length + payload.following_paragraphs.length,
    fallback: payload.context_fallback,
  };
}

/**
 * Extract selection, surrounding context, or the full document inside a single
 * Word.run batch (plus paragraph-traversal syncs for surrounding mode).
 */
export async function extractContext(scope: ScopeMode): Promise<BuiltContext> {
  if (typeof Word === "undefined") {
    throw new Error("Microsoft Word is not available. Open this task pane inside Word.");
  }
  const canUseParagraphApi = isWordApiSupported("1.3");

  return Word.run(async (context) => {
    const document = context.document;
    const selection = document.getSelection();
    selection.load("text");
    const selectionParagraphs = selection.paragraphs;
    selectionParagraphs.load("text");

    let title = "";
    if (canUseParagraphApi) {
      document.properties.load("title");
    }

    const needsBodyParagraphs =
      scope === "full_document" || (scope === "surrounding" && !canUseParagraphApi);
    let bodyParagraphs: Word.ParagraphCollection | null = null;
    if (needsBodyParagraphs) {
      bodyParagraphs = document.body.paragraphs;
      bodyParagraphs.load("text,style");
    }

    await context.sync();

    if (canUseParagraphApi) {
      title = (document.properties.title ?? "").trim();
    }

    const actualSelection = canonicalText(selection.text);
    const hasSelection = actualSelection.trim().length > 0;
    const selectionParagraphTexts = selectionParagraphs.items.map((paragraph) =>
      cleanParagraphText(paragraph.text),
    );
    const cursorParagraph =
      selectionParagraphTexts.find((text) => text.trim().length > 0) ??
      selectionParagraphTexts[0] ??
      "";
    const allTexts = bodyParagraphs
      ? bodyParagraphs.items.map((paragraph) => cleanParagraphText(paragraph.text))
      : [];
    const allStyles = bodyParagraphs ? bodyParagraphs.items.map((paragraph) => paragraph.style ?? "") : [];
    const warnings: string[] = [];

    if (scope === "selection") {
      const effective = hasSelection ? actualSelection : cursorParagraph;
      const fallback: ContextFallback = hasSelection ? "none" : effective ? "cursor_paragraph" : "none";
      const documentTitle = deriveTitle(title, effective ? [effective] : [], []);
      const payload: ContextPayload = {
        ...emptyPayload(scope, documentTitle),
        selection: effective,
        selection_chars: effective.length,
        context_fallback: fallback,
        cursor_paragraph: cursorParagraph,
        total_paragraphs: effective ? 1 : 0,
        total_chars: effective.length,
      };
      if (!hasSelection && effective) {
        warnings.push("No text selected — using the paragraph at the cursor.");
      } else if (!effective) {
        warnings.push("Nothing is selected and the cursor paragraph is empty.");
      }
      const targetKind = effective ? (fallback === "cursor_paragraph" ? "cursor_paragraph" : "selection") : "none";
      return {
        payload,
        snapshot: buildSnapshot(scope, effective, hasSelection ? actualSelection : "", cursorParagraph),
        stats: buildStats(payload, targetKind),
        warnings,
      } satisfies BuiltContext;
    }

    if (scope === "surrounding") {
      const effective = hasSelection ? actualSelection : cursorParagraph;
      const fallback: ContextFallback = hasSelection ? "none" : effective ? "cursor_paragraph" : "none";
      let preceding: string[] = [];
      let following: string[] = [];

      if (effective) {
        if (canUseParagraphApi && selectionParagraphs.items.length > 0) {
          const first = selectionParagraphs.items[0];
          const last = selectionParagraphs.items[selectionParagraphs.items.length - 1];
          if (first && last) {
            const precedingNearest = await walkNeighborParagraphs(context, first, "previous");
            preceding = [...precedingNearest].reverse();
            following = await walkNeighborParagraphs(context, last, "next");
          }
        } else if (allTexts.length > 0) {
          const anchor = hasSelection
            ? locateParagraphRun(allTexts, selectionParagraphTexts, actualSelection)
            : locateCursorAnchor(allTexts, cursorParagraph);
          if (anchor) {
            const neighbors = collectNeighbors(allTexts, anchor);
            preceding = neighbors.preceding;
            following = neighbors.following;
          }
        }
      }

      const documentTitle = deriveTitle(title, effective ? [effective] : [], []);
      const totalParagraphs = allTexts.length > 0 ? allTexts.length : effective ? preceding.length + 1 + following.length : 0;
      const totalChars =
        allTexts.length > 0
          ? allTexts.reduce((sum, text) => sum + text.length, 0)
          : effective.length + preceding.reduce((sum, text) => sum + text.length, 0) + following.reduce((sum, text) => sum + text.length, 0);
      const payload: ContextPayload = {
        ...emptyPayload(scope, documentTitle),
        selection: effective,
        selection_chars: effective.length,
        context_fallback: fallback,
        cursor_paragraph: cursorParagraph,
        preceding_paragraphs: preceding,
        following_paragraphs: following,
        total_paragraphs: totalParagraphs,
        total_chars: totalChars,
      };
      if (!hasSelection && effective) {
        warnings.push("No text selected — using the paragraph at the cursor with its neighbors.");
      } else if (!effective) {
        warnings.push("Nothing is selected and the cursor paragraph is empty.");
      }
      const targetKind = effective ? (fallback === "cursor_paragraph" ? "cursor_paragraph" : "selection") : "none";
      return {
        payload,
        snapshot: buildSnapshot(scope, effective, hasSelection ? actualSelection : "", cursorParagraph),
        stats: buildStats(payload, targetKind),
        warnings,
      } satisfies BuiltContext;
    }

    // Full document
    const outline = buildOutline(allTexts, allStyles);
    const chunks = buildChunks(allTexts);
    const documentTitle = deriveTitle(title, allTexts, outline);
    const fallback: ContextFallback = hasSelection ? "none" : "full_document";
    const payload: ContextPayload = {
      ...emptyPayload("full_document", documentTitle),
      selection: hasSelection ? actualSelection : "",
      selection_chars: hasSelection ? actualSelection.length : 0,
      context_fallback: fallback,
      cursor_paragraph: cursorParagraph,
      total_paragraphs: allTexts.length,
      total_chars: allTexts.reduce((sum, text) => sum + text.length, 0),
      outline,
      chunks,
    };
    if (chunks.length === 0 && !hasSelection && !cursorParagraph) {
      warnings.push("The document appears to be empty.");
    }
    return {
      payload,
      snapshot: buildSnapshot("full_document", hasSelection ? actualSelection : "", hasSelection ? actualSelection : "", cursorParagraph),
      stats: buildStats(payload, "document"),
      warnings,
    } satisfies BuiltContext;
  });
}
