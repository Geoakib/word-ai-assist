import type {
  AuxiliaryBlock,
  BuiltContext,
  ContextFallback,
  ContextPayload,
  ContextSnapshot,
  ContextStats,
  DocumentTable,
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
export const MAX_CONTEXT_TABLES = 40;
export const MAX_TABLE_ROWS = 120;
export const MAX_TABLE_COLUMNS = 30;
export const MAX_TABLE_CELL_CHARS = 1_500;
export const MAX_AUXILIARY_BLOCKS = 60;
export const MAX_AUXILIARY_BLOCK_CHARS = 4_000;
export const MAX_HEADER_FOOTER_BLOCKS = 12;
export const MAX_SECTIONS_FOR_AUXILIARY = 8;
export const MAX_NOTES_FOR_AUXILIARY = 40;
export const MAX_COMMENTS_FOR_AUXILIARY = 40;
export const BODY_PARAGRAPH_BATCH_SIZE = 250;
export const TABLE_CELL_VALUE_BATCH_SIZE = 400;

export function batchItems<T>(items: T[], size: number): T[][] {
  if (size <= 0 || items.length === 0) {
    return [];
  }
  const batches: T[][] = [];
  for (let start = 0; start < items.length; start += size) {
    batches.push(items.slice(start, start + size));
  }
  return batches;
}

export function normalizeTableCellText(value: string): string {
  return cleanParagraphText(value).replace(/\s+/g, " ").trim();
}

export function normalizeAuxiliaryBlockText(value: string): string {
  return cleanParagraphText(value).replace(/\s+/g, " ").trim();
}

export function selectRelevantTables(
  tables: DocumentTable[],
  selection: string,
  cursorParagraph: string,
  preceding: string[],
  following: string[],
): DocumentTable[] {
  const keys = [selection, cursorParagraph, ...preceding, ...following]
    .map((text) => looseKey(text))
    .filter((key) => key.length > 0);
  if (keys.length === 0) {
    return [];
  }
  return tables.filter((table) =>
    table.rows.some((row) =>
      row.some((cell) => {
        const normalized = looseKey(cell);
        if (!normalized) {
          return false;
        }
        return keys.some(
          (key) =>
            key === normalized ||
            (normalized.length >= 4 && key.includes(normalized)) ||
            (key.length >= 4 && normalized.includes(key)),
        );
      }),
    ),
  );
}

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
    tables: [],
    auxiliary_blocks: [],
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
      // Load only paragraph references first; scalar properties are loaded in batches
      // below so very large documents do not transfer all paragraph payloads at once.
      bodyParagraphs.load(canUseParagraphApi ? "items" : "text,style");
    }

    await context.sync();
    const warnings: string[] = [];

    const loadDocumentTables = async (): Promise<{ tables: DocumentTable[]; total: number }> => {
      if (!canUseParagraphApi) {
        warnings.push("Table context requires WordApi 1.3; table content was omitted.");
        return { tables: [], total: 0 };
      }
      try {
        const tableCollection = document.body.tables;
        tableCollection.load("items");
        await context.sync();
        const totalTableCount = tableCollection.items.length;
        if (totalTableCount === 0) {
          return { tables: [], total: 0 };
        }
        if (totalTableCount > MAX_CONTEXT_TABLES) {
          warnings.push(
            `Only the first ${MAX_CONTEXT_TABLES} of ${totalTableCount} tables were extracted; tables beyond that limit were omitted.`,
          );
        }
        const tableItems = tableCollection.items.slice(0, MAX_CONTEXT_TABLES);
        for (const table of tableItems) {
          table.rows.load("items");
        }
        await context.sync();

        const limitedRows = tableItems.map((table) => table.rows.items.slice(0, MAX_TABLE_ROWS));
        for (const rows of limitedRows) {
          for (const row of rows) {
            row.cells.load("items");
          }
        }
        await context.sync();

        const limitedCells = limitedRows.map((rows) =>
          rows.map((row) => row.cells.items.slice(0, MAX_TABLE_COLUMNS)),
        );
        const cellsToLoad = limitedCells.flatMap((rows) => rows.flatMap((cells) => cells));
        for (const batch of batchItems(cellsToLoad, TABLE_CELL_VALUE_BATCH_SIZE)) {
          for (const cell of batch) {
            cell.load("value");
          }
          await context.sync();
        }

        const tables: DocumentTable[] = [];
        let anyTableTruncated = false;
        tableItems.forEach((table, tableIndex) => {
          let truncated = false;
          const totalRows = table.rows.items.length;
          if (totalRows > MAX_TABLE_ROWS) {
            truncated = true;
          }
          let totalColumns = 0;
          for (const row of table.rows.items) {
            totalColumns = Math.max(totalColumns, row.cells.items.length);
          }
          const rows: string[][] = [];
          const sourceRows = limitedRows[tableIndex] ?? [];
          sourceRows.forEach((row, rowIndex) => {
            if (row.cells.items.length > MAX_TABLE_COLUMNS) {
              truncated = true;
            }
            const cells = limitedCells[tableIndex]?.[rowIndex] ?? [];
            rows.push(
              cells.map((cell) => {
                const normalized = normalizeTableCellText(cell.value ?? "");
                if (normalized.length > MAX_TABLE_CELL_CHARS) {
                  truncated = true;
                  return truncateText(normalized, MAX_TABLE_CELL_CHARS);
                }
                return normalized;
              }),
            );
          });
          if (truncated) {
            anyTableTruncated = true;
          }
          if (rows.some((row) => row.some((cell) => cell.length > 0))) {
            tables.push({
              id: `table-${tableIndex + 1}`,
              rows,
              truncated,
              total_rows: totalRows,
              total_columns: totalColumns,
            });
          }
        });
        if (anyTableTruncated) {
          warnings.push(
            "Some large tables were truncated for context (row, column, or cell length limits).",
          );
        }
        return { tables, total: totalTableCount };
      } catch {
        warnings.push("Table content could not be read from Word; table-aware suggestions may be unavailable.");
        return { tables: [], total: 0 };
      }
    };

    const loadAuxiliaryBlocks = async (): Promise<AuxiliaryBlock[]> => {
      if (scope !== "full_document" && scope !== "surrounding") {
        return [];
      }
      const blocks: AuxiliaryBlock[] = [];
      let droppedAuxiliary = false;
      const pushBlock = (kind: AuxiliaryBlock["kind"], label: string, raw: string): void => {
        const text = normalizeAuxiliaryBlockText(raw);
        if (!text) {
          return;
        }
        if (blocks.length >= MAX_AUXILIARY_BLOCKS) {
          droppedAuxiliary = true;
          return;
        }
        const truncated = text.length > MAX_AUXILIARY_BLOCK_CHARS;
        blocks.push({
          kind,
          label,
          text: truncated ? truncateText(text, MAX_AUXILIARY_BLOCK_CHARS) : text,
          truncated,
        });
      };

      try {
        const sectionsCollection = document.sections;
        sectionsCollection.load("items");
        await context.sync();
        if (sectionsCollection.items.length > MAX_SECTIONS_FOR_AUXILIARY) {
          warnings.push(
            `Header and footer context was limited to the first ${MAX_SECTIONS_FOR_AUXILIARY} sections.`,
          );
        }
        const sectionItems = sectionsCollection.items.slice(0, MAX_SECTIONS_FOR_AUXILIARY);
        const headerFooterBodies: Array<{ body: Word.Body; kind: "header" | "footer"; label: string }> = [];
        sectionItems.forEach((section, sectionIndex) => {
          const variants = [
            { type: "Primary" as const, label: "primary" },
            { type: "FirstPage" as const, label: "first-page" },
            { type: "EvenPages" as const, label: "even-page" },
          ];
          for (const variant of variants) {
            headerFooterBodies.push({
              body: section.getHeader(variant.type),
              kind: "header",
              label: `Section ${sectionIndex + 1} ${variant.label} header`,
            });
            headerFooterBodies.push({
              body: section.getFooter(variant.type),
              kind: "footer",
              label: `Section ${sectionIndex + 1} ${variant.label} footer`,
            });
          }
        });
        for (const item of headerFooterBodies) {
          item.body.load("text");
        }
        await context.sync();
        let headerFooterLimited = false;
        for (const item of headerFooterBodies) {
          if (blocks.length >= MAX_HEADER_FOOTER_BLOCKS) {
            headerFooterLimited = true;
            break;
          }
          pushBlock(item.kind, item.label, item.body.text ?? "");
        }
        if (headerFooterLimited) {
          warnings.push(
            `Only the first ${MAX_HEADER_FOOTER_BLOCKS} non-empty header/footer blocks were included.`,
          );
        }
      } catch {
        warnings.push("Header and footer reference text could not be read; it was omitted from context.");
      }

      if (isWordApiSupported("1.5")) {
        try {
          const footnotes = document.body.footnotes;
          footnotes.load("items");
          await context.sync();
          if (footnotes.items.length > MAX_NOTES_FOR_AUXILIARY) {
            warnings.push(`Footnotes were limited to the first ${MAX_NOTES_FOR_AUXILIARY} entries.`);
          }
          const noteItems = footnotes.items.slice(0, MAX_NOTES_FOR_AUXILIARY);
          for (const note of noteItems) {
            note.body.load("text");
          }
          await context.sync();
          noteItems.forEach((note, index) => pushBlock("footnote", `Footnote ${index + 1}`, note.body.text ?? ""));
        } catch {
          warnings.push("Footnote reference text could not be read; it was omitted from context.");
        }
        try {
          const endnotes = document.body.endnotes;
          endnotes.load("items");
          await context.sync();
          if (endnotes.items.length > MAX_NOTES_FOR_AUXILIARY) {
            warnings.push(`Endnotes were limited to the first ${MAX_NOTES_FOR_AUXILIARY} entries.`);
          }
          const noteItems = endnotes.items.slice(0, MAX_NOTES_FOR_AUXILIARY);
          for (const note of noteItems) {
            note.body.load("text");
          }
          await context.sync();
          noteItems.forEach((note, index) => pushBlock("endnote", `Endnote ${index + 1}`, note.body.text ?? ""));
        } catch {
          warnings.push("Endnote reference text could not be read; it was omitted from context.");
        }
      }

      if (isWordApiSupported("1.4")) {
        try {
          const comments = document.body.getComments();
          comments.load("items");
          await context.sync();
          if (comments.items.length > MAX_COMMENTS_FOR_AUXILIARY) {
            warnings.push(`Comments were limited to the first ${MAX_COMMENTS_FOR_AUXILIARY} entries.`);
          }
          const commentItems = comments.items.slice(0, MAX_COMMENTS_FOR_AUXILIARY);
          for (const comment of commentItems) {
            comment.load("content,authorName,resolved");
          }
          await context.sync();
          commentItems.forEach((comment, index) => {
            const author = (comment.authorName ?? "").trim() || "Unknown author";
            const status = comment.resolved ? " (resolved)" : "";
            pushBlock("comment", `Comment ${index + 1} by ${author}${status}`, comment.content ?? "");
          });
        } catch {
          warnings.push("Comment reference text could not be read; it was omitted from context.");
        }
      }

      if (droppedAuxiliary) {
        warnings.push(`Reference context was limited to ${MAX_AUXILIARY_BLOCKS} blocks.`);
      }

      return blocks;
    };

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

    const paragraphItems: Word.Paragraph[] = bodyParagraphs ? bodyParagraphs.items : [];
    const rawTexts: string[] = [];
    const tableParagraphFlags: boolean[] = [];
    const allStyles: string[] = [];
    const allBuiltInStyles: string[] = [];
    if (bodyParagraphs && canUseParagraphApi) {
      for (const batch of batchItems(paragraphItems, BODY_PARAGRAPH_BATCH_SIZE)) {
        for (const paragraph of batch) {
          paragraph.load("text,style,styleBuiltIn,tableNestingLevel");
        }
        await context.sync();
        for (const paragraph of batch) {
          const isTableParagraph = Number(paragraph.tableNestingLevel ?? 0) > 0;
          rawTexts.push(cleanParagraphText(paragraph.text));
          tableParagraphFlags.push(isTableParagraph);
          allStyles.push(isTableParagraph ? "" : (paragraph.style ?? ""));
          allBuiltInStyles.push(isTableParagraph ? "" : (paragraph.styleBuiltIn ?? ""));
        }
      }
    } else if (bodyParagraphs) {
      for (const paragraph of paragraphItems) {
        rawTexts.push(cleanParagraphText(paragraph.text));
        tableParagraphFlags.push(false);
        allStyles.push(paragraph.style ?? "");
        allBuiltInStyles.push("");
      }
    }
    const allTexts = rawTexts.map((text, index) => (tableParagraphFlags[index] ? "" : text));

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
      const extractedTables = canUseParagraphApi
        ? await loadDocumentTables()
        : { tables: [], total: 0 };
      const relevantTables = selectRelevantTables(
        extractedTables.tables,
        effective,
        cursorParagraph,
        preceding,
        following,
      );
      const auxiliaryBlocks = await loadAuxiliaryBlocks();
      const totalParagraphs = allTexts.length > 0 ? allTexts.length : effective ? preceding.length + 1 + following.length : 0;
      const totalChars =
        rawTexts.length > 0
          ? rawTexts.reduce((sum, text) => sum + text.length, 0)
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
        tables: relevantTables,
        total_tables_in_document: extractedTables.total,
        auxiliary_blocks: auxiliaryBlocks,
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
    const extractedTables = await loadDocumentTables();
    const tables = extractedTables.tables;
    const auxiliaryBlocks = await loadAuxiliaryBlocks();
    const outline = buildOutline(allTexts, allStyles, allBuiltInStyles);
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
      total_chars: rawTexts.reduce((sum, text) => sum + text.length, 0),
      outline,
      chunks,
      tables,
      total_tables_in_document: extractedTables.total,
      auxiliary_blocks: auxiliaryBlocks,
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
