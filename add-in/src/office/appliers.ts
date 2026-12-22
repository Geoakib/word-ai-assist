import type { AlignmentName, ContextSnapshot, EditProposal, FormattingSpec } from "../types";
import { describeFormatting } from "../lib/format";
import {
  describeInlineFormatting,
  parseInlineMarkdown,
  stripInlineMarkdown,
  type InlineSegment,
} from "./inlineFormat";
import { isWordApiSupported } from "./capabilities";
import {
  canonicalText,
  cleanParagraphText,
  errorMessage,
  excerptMatches,
  matchKey,
} from "./text";

export type DocumentEditErrorCode =
  | "CAPABILITY_UNSUPPORTED"
  | "DOCUMENT_CHANGED"
  | "TARGET_AMBIGUOUS"
  | "TARGET_NOT_FOUND"
  | "INVALID_TARGET"
  | "TABLE_SELECTION"
  | "WORD_ERROR";

export class DocumentEditError extends Error {
  readonly code: DocumentEditErrorCode;

  constructor(code: DocumentEditErrorCode, message: string) {
    super(message);
    this.name = "DocumentEditError";
    this.code = code;
  }
}

export interface ApplyOptions {
  asComment?: boolean;
  trackChanges?: boolean;
}

export interface ApplyResult {
  outcome: "applied" | "commented";
  target: "selection" | "paragraph" | "search" | "insert";
  tracked: boolean;
}

export function isInsertionScope(scope: EditProposal["target_scope"]): boolean {
  return (
    scope === "insert_before" ||
    scope === "insert_after" ||
    scope === "insert_at_cursor" ||
    scope === "insert_at_end"
  );
}

const SEARCH_MAX_CHARS = 200;

export function isHeadingStyleName(style: string | undefined): boolean {
  const normalized = (style ?? "").trim().toLowerCase();
  return /^heading\s*[1-9]$/.test(normalized) || normalized === "title";
}

export function isMultiCellTableRange(inTable: boolean, inSingleCell: boolean): boolean {
  return inTable && !inSingleCell;
}

const WORD_ALIGNMENT: Record<AlignmentName, "Left" | "Centered" | "Right" | "Justified"> = {
  left: "Left",
  center: "Centered",
  right: "Right",
  justified: "Justified",
};

export function hasFormatting(formatting: FormattingSpec | undefined): boolean {
  return describeFormatting(formatting).length > 0;
}

function wordErrorDetail(error: unknown): string {
  if (error && typeof error === "object") {
    const record = error as { code?: unknown; message?: unknown };
    const code = typeof record.code === "string" ? record.code.trim() : "";
    const message = typeof record.message === "string" ? record.message.trim() : "";
    if (code && message && message !== code) {
      return `${code}: ${message}`;
    }
    if (code) {
      return code;
    }
    if (message) {
      return message;
    }
  }
  return errorMessage(error);
}

export function boundarySearchSegment(excerpt: string, fromEnd: boolean): string | null {
  const text = canonicalText(excerpt);
  if (!text || (text.length <= SEARCH_MAX_CHARS && !text.includes("\n"))) {
    return null;
  }
  const lines = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (lines.length === 0) {
    return null;
  }
  let candidate = fromEnd ? (lines[lines.length - 1] ?? "") : (lines[0] ?? "");
  if (!candidate) {
    return null;
  }
  if (candidate.length > SEARCH_MAX_CHARS) {
    candidate = fromEnd
      ? candidate.slice(-SEARCH_MAX_CHARS).trim()
      : candidate.slice(0, SEARCH_MAX_CHARS).trim();
  }
  return candidate || null;
}

function targetChangedMessage(snapshot: ContextSnapshot, excerpt: string, needMoreDetail = false): string {
  const where =
    snapshot.scope === "full_document"
      ? "full document"
      : snapshot.scope === "surrounding"
        ? "selection and surrounding paragraphs"
        : "selection";
  const base = `The document may have changed while the suggestion was being generated: the target text no longer matches the ${where}. Nothing was changed.`;
  if (!needMoreDetail) {
    return base;
  }
  const keyLength = matchKey(excerpt).length;
  return keyLength > SEARCH_MAX_CHARS
    ? `${base} Re-select the exact text and run the request again.`
    : base;
}

async function findUniqueSearchRange(
  context: Word.RequestContext,
  body: Word.Body,
  excerpt: string,
  snapshot: ContextSnapshot,
): Promise<Word.Range> {
  const searchText = canonicalText(excerpt);
  if (!searchText || searchText.length > SEARCH_MAX_CHARS || searchText.includes("\n")) {
    throw new DocumentEditError("DOCUMENT_CHANGED", targetChangedMessage(snapshot, excerpt, true));
  }

  let results: Word.RangeCollection;
  try {
    results = body.search(searchText, { matchCase: true });
    results.load("items/text");
    await context.sync();
  } catch {
    throw new DocumentEditError("DOCUMENT_CHANGED", targetChangedMessage(snapshot, excerpt, true));
  }

  const excerptKey = matchKey(searchText);
  const matches = results.items.filter((range) => matchKey(range.text) === excerptKey);
  if (matches.length === 0) {
    throw new DocumentEditError("DOCUMENT_CHANGED", targetChangedMessage(snapshot, excerpt, true));
  }
  if (matches.length > 1) {
    throw new DocumentEditError(
      "TARGET_AMBIGUOUS",
      "This suggestion matches the text in more than one place. Nothing was changed; select the intended text and run the request again.",
    );
  }
  return matches[0] as Word.Range;
}

function commentBody(proposal: EditProposal): string {
  const rawProposed = proposal.proposed_text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
  const proposed = stripInlineMarkdown(canonicalText(rawProposed)).trim();
  const formatting = describeFormatting(proposal.formatting);
  const inlineFormatting = describeInlineFormatting(rawProposed);
  const formattingLines = [
    formatting.length > 0 ? `Suggested formatting: ${formatting.join(", ")}` : "",
    inlineFormatting.length > 0
      ? `Suggested inline formatting: ${inlineFormatting
          .map((label) => label.replace(/^Inline /, "").toLowerCase())
          .join(", ")}`
      : "",
  ]
    .filter((line) => line.length > 0)
    .join("\n");
  const unchanged = proposed.length > 0 && matchKey(proposed) === matchKey(proposal.original_excerpt);

  let action: string;
  if (!proposed) {
    action = "Suggested action: Delete this text.";
  } else if (unchanged && formattingLines) {
    action = formattingLines;
  } else {
    action = `Suggested rewrite:\n${proposed}`;
    if (formattingLines) {
      action = `${action}\n\n${formattingLines}`;
    }
  }
  return `${action}\n\nRationale: ${proposal.rationale.trim()}`;
}

export function buildCommentText(proposal: EditProposal): string {
  return commentBody(proposal);
}

/**
 * Apply one proposal after re-verifying the live document text.
 *
 * Target resolution order:
 * 1. Positional insertions (insert_before / insert_after) resolve the verified selection, paragraph, or unique search range and insert without deleting it.
 * 2. Unanchored insertions (insert_at_cursor / insert_at_end) create new content without an excerpt.
 * 3. The current Word selection, when its text matches original_excerpt.
 * 4. The one body paragraph whose text matches original_excerpt exactly (whitespace-tolerant).
 * 5. A unique body search for short single-line excerpts (Word's search limit is 255 chars).
 *
 * If no unique live match exists, nothing is mutated and DocumentEditError is thrown.
 */
export async function applyProposal(
  proposal: EditProposal,
  snapshot: ContextSnapshot,
  options: ApplyOptions = {},
): Promise<ApplyResult> {
  const asComment = Boolean(options.asComment);
  const trackChanges = Boolean(options.trackChanges) && !asComment;

  if (typeof Word === "undefined") {
    throw new DocumentEditError(
      "CAPABILITY_UNSUPPORTED",
      "Microsoft Word is not available. Open this task pane inside Word to apply edits.",
    );
  }
  if (asComment && !isWordApiSupported("1.4")) {
    throw new DocumentEditError(
      "CAPABILITY_UNSUPPORTED",
      "Word comments are not available in this build (WordApi 1.4 is required). Your original text was not changed.",
    );
  }
  if (trackChanges && !isWordApiSupported("1.4")) {
    throw new DocumentEditError(
      "CAPABILITY_UNSUPPORTED",
      "Track Changes is not available in this build (WordApi 1.4 is required). Your original text was not changed.",
    );
  }

  const targetScope = proposal.target_scope;
  const isInsertion = isInsertionScope(targetScope);
  const isGroundedInsertion = targetScope === "insert_before" || targetScope === "insert_after";
  const excerpt = canonicalText(proposal.original_excerpt).trim();
  const replacement = proposal.proposed_text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const parsedReplacement = parseInlineMarkdown(replacement);
  const plainReplacement = parsedReplacement.map((segment) => segment.text).join("");
  const replacementHasInlineFormatting = parsedReplacement.some((segment) => segment.bold || segment.italic);

  if (isInsertion) {
    if (!replacement.trim()) {
      throw new DocumentEditError("INVALID_TARGET", "The suggestion did not contain any content to insert. Nothing was changed.");
    }
    if (isGroundedInsertion && !excerpt) {
      throw new DocumentEditError("DOCUMENT_CHANGED", "The suggestion did not contain a target excerpt. Nothing was changed.");
    }
    if (asComment) {
      throw new DocumentEditError(
        "INVALID_TARGET",
        "Insertion suggestions create new text, so they cannot be applied as comments. Use Accept with Track Changes or Diff Preview instead.",
      );
    }
  } else if (!excerpt) {
    throw new DocumentEditError("DOCUMENT_CHANGED", "The suggestion did not contain a target excerpt. Nothing was changed.");
  }
  const excerptKey = matchKey(excerpt);
  const formatting = proposal.formatting;
  const formattingRequested = hasFormatting(formatting);
  const formattingOnly =
    !isInsertion &&
    formattingRequested &&
    !replacementHasInlineFormatting &&
    matchKey(plainReplacement) === excerptKey;

  try {
    return await Word.run(async (context) => {
      const document = context.document;
      const selection = document.getSelection();
      selection.load("text");
      await context.sync();

      const resolveExistingTarget = async (
        allowBoundaryFallback = false,
        boundaryFromEnd = false,
      ): Promise<{
        range: Word.Range;
        target: "selection" | "paragraph" | "search" | "matched_text";
        headingStyle?: boolean;
        paragraph?: Word.Paragraph;
      }> => {
        const currentSelectionText = canonicalText(selection.text);
        if (currentSelectionText.trim().length > 0 && excerptMatches(currentSelectionText, excerpt)) {
          return { range: selection, target: "selection" };
        }

        const paragraphs = document.body.paragraphs;
        paragraphs.load(isWordApiSupported("1.3") ? "text,styleBuiltIn" : "text");
        await context.sync();

        const paragraphMatches = paragraphs.items.filter(
          (paragraph) => matchKey(cleanParagraphText(paragraph.text)) === excerptKey,
        );

        if (paragraphMatches.length === 1) {
          const paragraph = paragraphMatches[0];
          if (!paragraph) {
            throw new DocumentEditError("DOCUMENT_CHANGED", targetChangedMessage(snapshot, excerpt));
          }
          if (isWordApiSupported("1.3")) {
            // "Content" excludes the paragraph mark, so replacing it cannot merge paragraphs.
            return {
              range: paragraph.getRange(Word.RangeLocation.content),
              target: "paragraph",
              headingStyle: isHeadingStyleName(String(paragraph.styleBuiltIn ?? "")),
              paragraph,
            };
          }
          return { range: await findUniqueSearchRange(context, document.body, excerpt, snapshot), target: "search" };
        }
        if (paragraphMatches.length > 1) {
          throw new DocumentEditError(
            "TARGET_AMBIGUOUS",
            "This suggestion matches more than one paragraph in the document. Nothing was changed; select the intended text and run the request again.",
          );
        }
        if (allowBoundaryFallback) {
          const boundarySegment = boundarySearchSegment(excerpt, boundaryFromEnd);
          if (boundarySegment) {
            try {
              const boundaryRange = await findUniqueSearchRange(context, document.body, boundarySegment, snapshot);
              return { range: boundaryRange, target: "matched_text" };
            } catch (error) {
              if (error instanceof DocumentEditError && error.code === "TARGET_AMBIGUOUS") {
                throw error;
              }
              // Fall through to the full-excerpt search/error path.
            }
          }
        }
        return { range: await findUniqueSearchRange(context, document.body, excerpt, snapshot), target: "search" };
      };

      const applyFormattingToRange = async (range: Word.Range | null | undefined): Promise<void> => {
        if (!range || !formatting) {
          return;
        }
        if (formatting.style && isWordApiSupported("1.3")) {
          range.styleBuiltIn = formatting.style;
        }
        if (typeof formatting.bold === "boolean") {
          range.font.bold = formatting.bold;
        }
        if (typeof formatting.italic === "boolean") {
          range.font.italic = formatting.italic;
        }
        if (typeof formatting.underline === "boolean") {
          range.font.underline = formatting.underline ? "Single" : "None";
        }
        if (typeof formatting.strikethrough === "boolean") {
          range.font.strikeThrough = formatting.strikethrough;
        }
        if (typeof formatting.font_size === "number") {
          range.font.size = formatting.font_size;
        }
        if (formatting.font_name) {
          range.font.name = formatting.font_name;
        }
        if (formatting.font_color) {
          range.font.color = formatting.font_color;
        }
        if (formatting.alignment) {
          const paragraphs = range.paragraphs;
          paragraphs.load("alignment");
          await context.sync();
          for (const paragraph of paragraphs.items) {
            paragraph.alignment = WORD_ALIGNMENT[formatting.alignment];
          }
        }
      };

      const inlineRanges: Array<{ range: Word.Range; bold: boolean; italic: boolean }> = [];
      const insertSegments = (
        target: Word.Range,
        segments: InlineSegment[],
        normalizeStyle: boolean,
        applyInlineFormatting: boolean,
      ): Word.Range[] => {
        const textSegments = segments.filter((segment) => segment.text.length > 0);
        if (textSegments.length === 0) {
          return [target.insertText("", Word.InsertLocation.replace)];
        }
        const ranges: Word.Range[] = [];
        let cursor: Word.Range | null = null;
        let previousBold = false;
        let previousItalic = false;
        for (const segment of textSegments) {
          let inserted: Word.Range;
          if (!cursor) {
            inserted = target.insertText(segment.text, Word.InsertLocation.replace);
          } else {
            const next = cursor.getRange(Word.RangeLocation.end);
            inserted = next.insertText(segment.text, Word.InsertLocation.replace);
          }
          if (normalizeStyle && isWordApiSupported("1.3")) {
            inserted.styleBuiltIn = "Normal";
          }
          if (applyInlineFormatting) {
            if (segment.bold) {
              inserted.font.bold = true;
            } else if (previousBold) {
              inserted.font.bold = false;
            }
            if (segment.italic) {
              inserted.font.italic = true;
            } else if (previousItalic) {
              inserted.font.italic = false;
            }
            inlineRanges.push({ range: inserted, bold: segment.bold, italic: segment.italic });
            previousBold = segment.bold;
            previousItalic = segment.italic;
          }
          ranges.push(inserted);
          cursor = inserted;
        }
        return ranges;
      };
      const applyFormattingToInserted = async (ranges: Word.Range[]): Promise<void> => {
        for (const range of ranges) {
          await applyFormattingToRange(range);
        }
        let previousBold = false;
        let previousItalic = false;
        for (const item of inlineRanges) {
          if (item.bold) {
            item.range.font.bold = true;
          } else if (previousBold && typeof formatting?.bold !== "boolean") {
            item.range.font.bold = false;
          }
          if (item.italic) {
            item.range.font.italic = true;
          } else if (previousItalic && typeof formatting?.italic !== "boolean") {
            item.range.font.italic = false;
          }
          previousBold = item.bold;
          previousItalic = item.italic;
        }
      };

      let targetRange: Word.Range | null = null;
      let tableGuardRange: Word.Range | null = null;
      let paragraphInsertion: { paragraph: Word.Paragraph; insertBefore: boolean } | null = null;
      let target: ApplyResult["target"] = "selection";
      let effectiveText = replacement;
      let normalizeInsertedStyle = false;

      if (isInsertion) {
        target = "insert";
        if (targetScope === "insert_at_end") {
          if (isWordApiSupported("1.3")) {
            const paragraphs = document.body.paragraphs;
            paragraphs.load("text");
            await context.sync();
            const items = paragraphs.items;
            const lastNonEmpty = [...items]
              .reverse()
              .find((paragraph) => cleanParagraphText(paragraph.text).trim().length > 0);

            if (lastNonEmpty) {
              // Insert after the last non-empty paragraph, with one blank line separating new content.
              targetRange = lastNonEmpty.getRange(Word.RangeLocation.end);
              effectiveText = `\n\n${replacement.replace(/^\n+/, "")}`;
            } else if (items[0]) {
              // Blank document: write into the existing empty paragraph instead of after its mark.
              targetRange = items[0].getRange(Word.RangeLocation.end);
            } else {
              targetRange = document.body.getRange(Word.RangeLocation.end);
            }
          } else {
            targetRange = document.body.getRange(Word.RangeLocation.end);
          }
        } else if (targetScope === "insert_at_cursor") {
          // Insert at the end of the current selection (or at the caret when it is collapsed).
          targetRange = selection.getRange(Word.RangeLocation.end);
        } else {
          const insertBefore = targetScope === "insert_before";
          const resolved = await resolveExistingTarget(true, !insertBefore);
          // Guard the original anchor range before collapsing it to an insertion boundary.
          tableGuardRange = resolved.range;
          targetRange = resolved.range.getRange(
            insertBefore ? Word.RangeLocation.start : Word.RangeLocation.end,
          );
          if (resolved.target === "paragraph" && resolved.paragraph) {
            normalizeInsertedStyle = Boolean(resolved.headingStyle);
            // Create a real new paragraph instead of inserting a leading paragraph mark
            // at the end of the anchor paragraph (Word can swallow that mark and append
            // the caption to the existing line).
            paragraphInsertion = { paragraph: resolved.paragraph, insertBefore };
            effectiveText = replacement.replace(/^\n+/, "").replace(/\n+$/, "");
          } else if (resolved.target === "paragraph") {
            normalizeInsertedStyle = Boolean(resolved.headingStyle);
            effectiveText = insertBefore
              ? /\n$/.test(replacement)
                ? replacement
                : `${replacement}\n`
              : /^\n/.test(replacement)
                ? replacement
                : `\n${replacement}`;
          } else if (resolved.target === "selection" || resolved.target === "matched_text") {
            const selectedText =
              resolved.target === "selection" ? canonicalText(selection.text) : canonicalText(excerpt);
            if (insertBefore) {
              effectiveText =
                !/\s$/.test(replacement) && !/^\s/.test(selectedText) && !/[([{'"“‘]$/.test(replacement)
                  ? `${replacement} `
                  : replacement;
            } else {
              effectiveText =
                !/^\s/.test(replacement) && !/\s$/.test(selectedText) && !/^[,.;:!?)\]}'”’]/.test(replacement)
                  ? ` ${replacement}`
                  : replacement;
            }
          }
        }
        // Word uses carriage returns as paragraph marks when inserting text.
        effectiveText = effectiveText.replace(/\n/g, "\r");
      } else {
        const resolved = await resolveExistingTarget();
        targetRange = resolved.range;
        tableGuardRange = resolved.range;
        target = resolved.target === "matched_text" ? "search" : resolved.target;
        effectiveText = replacement.replace(/\n/g, "\r");
      }

      if (!targetRange) {
        throw new DocumentEditError("DOCUMENT_CHANGED", targetChangedMessage(snapshot, excerpt));
      }

      // Plain-text replacement/comment operations cannot safely target a range that spans
      // multiple table cells (Word throws GeneralException). Allow edits confined to one
      // table cell, and block table-spanning ranges before any mutation is queued.
      if (tableGuardRange && isWordApiSupported("1.3")) {
        try {
          const parentTable = tableGuardRange.parentTableOrNullObject;
          const parentCell = tableGuardRange.parentTableCellOrNullObject;
          parentTable.load("headerRowCount");
          parentCell.load("cellIndex");
          await context.sync();
          if (isMultiCellTableRange(!parentTable.isNullObject, !parentCell.isNullObject)) {
            throw new DocumentEditError(
              "TABLE_SELECTION",
              "This target spans multiple table cells. Word cannot safely replace, comment on, or insert relative to a multi-cell table range, so nothing was changed. Select the text inside one table cell (or outside the table), then run the request again.",
            );
          }
        } catch (error) {
          if (error instanceof DocumentEditError) {
            throw error;
          }
          throw new DocumentEditError(
            "WORD_ERROR",
            "Could not verify whether this target spans multiple table cells, so nothing was changed. Select text inside one table cell (or outside the table) and try again.",
          );
        }
      }

      if (asComment) {
        targetRange.insertComment(commentBody(proposal));
        await context.sync();
        return { outcome: "commented", target, tracked: false } satisfies ApplyResult;
      }

      const effectiveSegments = parseInlineMarkdown(effectiveText);
      const applyInlineFormatting = effectiveSegments.some((segment) => segment.bold || segment.italic);
      const insertForProposal = (baseRange: Word.Range): Word.Range[] => {
        if (!paragraphInsertion) {
          return insertSegments(baseRange, effectiveSegments, normalizeInsertedStyle, applyInlineFormatting);
        }
        const insertedParagraph = paragraphInsertion.paragraph.insertParagraph(
          "",
          paragraphInsertion.insertBefore ? Word.InsertLocation.before : Word.InsertLocation.after,
        );
        if (normalizeInsertedStyle && isWordApiSupported("1.3")) {
          insertedParagraph.styleBuiltIn = "Normal";
        }
        const paragraphContent = insertedParagraph.getRange(Word.RangeLocation.content);
        return insertSegments(paragraphContent, effectiveSegments, false, applyInlineFormatting);
      };

      if (!trackChanges) {
        if (formattingOnly) {
          await applyFormattingToRange(targetRange);
          await context.sync();
          return { outcome: "applied", target, tracked: false } satisfies ApplyResult;
        }
        const insertedRanges = insertForProposal(targetRange);
        await applyFormattingToInserted(insertedRanges);
        await context.sync();
        return { outcome: "applied", target, tracked: false } satisfies ApplyResult;
      }

      // Native Track Changes: enable tracking for this replacement, then restore the user's prior mode.
      document.load("changeTrackingMode");
      await context.sync();
      const previousMode = document.changeTrackingMode;
      const trackingWasOn =
        previousMode === Word.ChangeTrackingMode.trackAll ||
        previousMode === Word.ChangeTrackingMode.trackMineOnly;
      let changedTrackingMode = false;
      try {
        if (!trackingWasOn) {
          document.changeTrackingMode = Word.ChangeTrackingMode.trackAll;
          await context.sync();
          changedTrackingMode = true;
        }
        if (formattingOnly) {
          await applyFormattingToRange(targetRange);
          await context.sync();
        } else {
          const insertedRanges = insertForProposal(targetRange);
          await applyFormattingToInserted(insertedRanges);
          await context.sync();
        }
      } finally {
        if (changedTrackingMode && previousMode) {
          try {
            document.changeTrackingMode = previousMode;
            await context.sync();
          } catch {
            // Best effort: the edit itself has already been applied as a tracked revision.
          }
        }
      }
      return { outcome: "applied", target, tracked: true } satisfies ApplyResult;
    });
  } catch (error) {
    if (error instanceof DocumentEditError) {
      throw error;
    }
    const detail = wordErrorDetail(error);
    const clipped = detail.length > 240 ? `${detail.slice(0, 237)}…` : detail;
    const generalHint = /generalexception/i.test(detail)
      ? " Word rejected the operation; this commonly happens with selections spanning table cells, content controls, or protected content. Select text inside one table cell or paragraph and try again."
      : "";
    throw new DocumentEditError(
      "WORD_ERROR",
      `Word could not apply this suggestion: ${clipped}.${generalHint}`,
    );
  }
}
