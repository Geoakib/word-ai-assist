import type {
  AlignmentName,
  ApplyMode,
  BuiltInStyleName,
  ContextMeta,
  ContextStats,
  FormattingSpec,
  ScopeMode,
  TargetScope,
} from "../types";

export const SCOPE_LABELS: Record<ScopeMode, string> = {
  selection: "Selection",
  surrounding: "Surrounding",
  full_document: "Full doc",
};

export const APPLY_MODE_LABELS: Record<ApplyMode, string> = {
  track_changes: "Track Changes",
  comments: "Comment only",
  diff_preview: "Diff Preview",
};

export function applyOptionsForMode(
  mode: ApplyMode,
  asComment = false,
): { asComment?: boolean; trackChanges?: boolean } {
  if (asComment || mode === "comments") {
    return { asComment: true };
  }
  return { trackChanges: mode === "track_changes" };
}

export const TARGET_SCOPE_LABELS: Record<TargetScope, string> = {
  selection: "Selection",
  paragraph: "Paragraph",
  document: "Document",
  insert_before: "Before target",
  insert_after: "After target",
  insert_at_cursor: "At cursor",
  insert_at_end: "End of document",
};

export const MODE_HINT_LABELS: Record<ApplyMode, string> = {
  track_changes: "Track changes hint",
  comments: "Comment hint",
  diff_preview: "Diff preview hint",
};

export const BUILT_IN_STYLE_LABELS: Record<BuiltInStyleName, string> = {
  Normal: "Normal",
  Title: "Title",
  Subtitle: "Subtitle",
  Heading1: "Heading 1",
  Heading2: "Heading 2",
  Heading3: "Heading 3",
  Heading4: "Heading 4",
  Heading5: "Heading 5",
  Heading6: "Heading 6",
  Heading7: "Heading 7",
  Heading8: "Heading 8",
  Heading9: "Heading 9",
  Quote: "Quote",
  IntenseQuote: "Intense Quote",
  Caption: "Caption",
  NoSpacing: "No Spacing",
  ListParagraph: "List Paragraph",
  Strong: "Strong",
  Emphasis: "Emphasis",
};

export const ALIGNMENT_LABELS: Record<AlignmentName, string> = {
  left: "Left",
  center: "Center",
  right: "Right",
  justified: "Justified",
};

export function describeFormatting(formatting: FormattingSpec | undefined): string[] {
  if (!formatting) {
    return [];
  }
  const labels: string[] = [];
  if (typeof formatting.bold === "boolean") {
    labels.push(formatting.bold ? "Bold" : "Not bold");
  }
  if (typeof formatting.italic === "boolean") {
    labels.push(formatting.italic ? "Italic" : "Not italic");
  }
  if (typeof formatting.underline === "boolean") {
    labels.push(formatting.underline ? "Underline" : "No underline");
  }
  if (typeof formatting.strikethrough === "boolean") {
    labels.push(formatting.strikethrough ? "Strikethrough" : "No strikethrough");
  }
  if (formatting.style) {
    labels.push(`Style: ${BUILT_IN_STYLE_LABELS[formatting.style] ?? formatting.style}`);
  }
  if (formatting.alignment) {
    labels.push(`Alignment: ${ALIGNMENT_LABELS[formatting.alignment] ?? formatting.alignment}`);
  }
  if (formatting.font_name) {
    labels.push(`Font: ${formatting.font_name}`);
  }
  if (typeof formatting.font_size === "number") {
    labels.push(`Font size: ${formatting.font_size} pt`);
  }
  if (formatting.font_color) {
    labels.push(`Color: ${formatting.font_color.toUpperCase()}`);
  }
  return labels;
}

export function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${formatCount(count)} ${count === 1 ? singular : plural}`;
}

export function describePendingContext(stats: ContextStats): string {
  if (stats.scope === "full_document") {
    return `Full document · ${pluralize(stats.totalParagraphs, "paragraph")} · ${pluralize(stats.chunksTotal, "chunk")}`;
  }
  const target =
    stats.targetKind === "cursor_paragraph"
      ? "Cursor paragraph"
      : stats.targetKind === "selection"
        ? "Selection"
        : "No target";
  const neighborText =
    stats.scope === "surrounding" && stats.surroundingParagraphsUsed > 0
      ? ` + ${pluralize(stats.surroundingParagraphsUsed, "neighbor")}`
      : "";
  return `${target}${neighborText} · ${formatCount(stats.selectionChars)} chars`;
}

export function describeContextMeta(meta: ContextMeta): string {
  const tableInfo =
    (meta.tables_total ?? 0) > 0 ? ` · ${meta.tables_used ?? 0}/${meta.tables_total} tables` : "";
  const auxiliaryInfo =
    (meta.auxiliary_blocks_total ?? 0) > 0
      ? ` · ${meta.auxiliary_blocks_used ?? 0}/${meta.auxiliary_blocks_total} reference blocks`
      : "";
  if (meta.scope === "full_document") {
    const chunks = `${meta.chunks_used}/${meta.chunks_total} chunks`;
    return `Full document · ${chunks} · ${formatCount(meta.included_chars)} chars${tableInfo}${auxiliaryInfo}${meta.truncated ? " · trimmed to budget" : ""}`;
  }
  const target =
    meta.fallback === "cursor_paragraph" || meta.target_kind === "cursor_paragraph"
      ? "Cursor paragraph"
      : meta.target_kind === "selection"
        ? "Selection"
        : "No target";
  const neighbors =
    meta.scope === "surrounding" && meta.surrounding_paragraphs_used > 0
      ? ` + ${pluralize(meta.surrounding_paragraphs_used, "neighbor")}`
      : "";
  return `${target}${neighbors} · ${formatCount(meta.selection_chars)} chars${tableInfo}${auxiliaryInfo}${meta.truncated ? " · truncated" : ""}`;
}
