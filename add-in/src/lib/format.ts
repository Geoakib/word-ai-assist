import type {
  ApplyMode,
  ContextMeta,
  ContextStats,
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
  if (meta.scope === "full_document") {
    const chunks = `${meta.chunks_used}/${meta.chunks_total} chunks`;
    return `Full document · ${chunks} · ${formatCount(meta.included_chars)} chars${meta.truncated ? " · trimmed to budget" : ""}`;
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
  return `${target}${neighbors} · ${formatCount(meta.selection_chars)} chars${meta.truncated ? " · truncated" : ""}`;
}
