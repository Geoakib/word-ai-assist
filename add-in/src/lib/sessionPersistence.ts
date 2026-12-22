import type { ApplyMode, ChatMessage, FormattingSpec, ProposalRecord, ScopeMode } from "../types";
import { ALIGNMENT_LABELS, BUILT_IN_STYLE_LABELS } from "./format";

export const SESSION_STORAGE_KEY = "word-ai-assist.session.v1";
export const MAX_SERIALIZED_SESSION_CHARS = 1_500_000;

export interface PersistedSession {
  sessionId: string;
  scope: ScopeMode;
  applyMode: ApplyMode;
  messages: ChatMessage[];
}

const SCOPE_MODES = new Set<ScopeMode>(["selection", "surrounding", "full_document"]);
const APPLY_MODES = new Set<ApplyMode>(["track_changes", "comments", "diff_preview"]);
const PROPOSAL_STATES = new Set([
  "pending",
  "applying",
  "applied",
  "commented",
  "rejected",
  "error",
]);

function normalizeFormatting(raw: unknown): FormattingSpec | undefined {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return undefined;
  }
  const input = raw as Record<string, unknown>;
  const formatting: FormattingSpec = {};
  if (typeof input.bold === "boolean") {
    formatting.bold = input.bold;
  }
  if (typeof input.italic === "boolean") {
    formatting.italic = input.italic;
  }
  if (typeof input.underline === "boolean") {
    formatting.underline = input.underline;
  }
  if (typeof input.strikethrough === "boolean") {
    formatting.strikethrough = input.strikethrough;
  }
  if (
    typeof input.style === "string" &&
    Object.prototype.hasOwnProperty.call(BUILT_IN_STYLE_LABELS, input.style)
  ) {
    formatting.style = input.style as FormattingSpec["style"];
  }
  if (
    typeof input.alignment === "string" &&
    Object.prototype.hasOwnProperty.call(ALIGNMENT_LABELS, input.alignment)
  ) {
    formatting.alignment = input.alignment as FormattingSpec["alignment"];
  }
  if (typeof input.font_name === "string") {
    const fontName = input.font_name.trim().slice(0, 100);
    if (fontName) {
      formatting.font_name = fontName;
    }
  }
  if (
    typeof input.font_size === "number" &&
    Number.isFinite(input.font_size) &&
    input.font_size >= 4 &&
    input.font_size <= 400
  ) {
    formatting.font_size = input.font_size;
  }
  if (typeof input.font_color === "string" && /^#[0-9a-f]{6}$/i.test(input.font_color)) {
    formatting.font_color = input.font_color;
  }
  return Object.keys(formatting).length > 0 ? formatting : undefined;
}

function normalizeProposal(raw: unknown, hasSnapshot: boolean): ProposalRecord | null {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const proposal = raw as Partial<ProposalRecord>;
  if (
    typeof proposal.id !== "string" ||
    typeof proposal.target_scope !== "string" ||
    typeof proposal.proposed_text !== "string" ||
    typeof proposal.rationale !== "string"
  ) {
    return null;
  }
  const state = typeof proposal.state === "string" && PROPOSAL_STATES.has(proposal.state) ? proposal.state : "pending";
  let normalized: ProposalRecord = {
    id: proposal.id,
    target_scope: proposal.target_scope,
    original_excerpt: typeof proposal.original_excerpt === "string" ? proposal.original_excerpt : "",
    proposed_text: proposal.proposed_text,
    rationale: proposal.rationale,
    mode_hint:
      proposal.mode_hint === "comments" || proposal.mode_hint === "diff_preview" || proposal.mode_hint === "track_changes"
        ? proposal.mode_hint
        : "diff_preview",
    formatting: normalizeFormatting(proposal.formatting),
    state: state as ProposalRecord["state"],
    error: typeof proposal.error === "string" ? proposal.error : undefined,
    errorCode: typeof proposal.errorCode === "string" ? proposal.errorCode : undefined,
    tracked: typeof proposal.tracked === "boolean" ? proposal.tracked : undefined,
  };
  if (normalized.state === "applying") {
    normalized = {
      ...normalized,
      state: "error",
      error: "The pane reloaded while this suggestion was being applied. Check the document, then retry or reject it.",
    };
  } else if ((normalized.state === "pending" || normalized.state === "error") && !hasSnapshot) {
    normalized = {
      ...normalized,
      state: "error",
      error: "The document context was not restored after reload. Re-run the request to create this suggestion again.",
    };
  }
  return normalized;
}

function normalizeMessage(raw: unknown): ChatMessage | null {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const message = raw as Partial<ChatMessage>;
  if (
    typeof message.id !== "string" ||
    (message.role !== "user" && message.role !== "assistant") ||
    typeof message.content !== "string"
  ) {
    return null;
  }
  const snapshot = message.snapshot && typeof message.snapshot === "object" ? message.snapshot : undefined;
  const proposals = Array.isArray(message.proposals)
    ? message.proposals
        .map((proposal) => normalizeProposal(proposal, Boolean(snapshot)))
        .filter((proposal): proposal is ProposalRecord => proposal !== null)
    : undefined;
  let status = message.status;
  let error = typeof message.error === "string" ? message.error : undefined;
  if (message.role === "assistant" && status === "streaming") {
    status = "stopped";
    error = error ?? "The pane reloaded before this response completed. Nothing was applied.";
  }
  const warnings = Array.isArray(message.warnings)
    ? message.warnings.filter(
        (warning): warning is { code: string; message: string } =>
          Boolean(warning) &&
          typeof warning === "object" &&
          typeof (warning as { code?: unknown }).code === "string" &&
          typeof (warning as { message?: unknown }).message === "string",
      )
    : undefined;
  return {
    id: message.id,
    role: message.role,
    content: message.content,
    createdAt: typeof message.createdAt === "number" ? message.createdAt : 0,
    status,
    proposals,
    warnings,
    error,
    activity: undefined,
    contextNote: typeof message.contextNote === "string" ? message.contextNote : undefined,
    contextMeta: message.contextMeta && typeof message.contextMeta === "object" ? message.contextMeta : undefined,
    requestKind: message.requestKind === "edit" || message.requestKind === "chat" ? message.requestKind : undefined,
    quickActionLabel: typeof message.quickActionLabel === "string" ? message.quickActionLabel : undefined,
    applyMode:
      message.applyMode === "comments" || message.applyMode === "diff_preview" || message.applyMode === "track_changes"
        ? message.applyMode
        : undefined,
    snapshot,
    userPrompt: typeof message.userPrompt === "string" ? message.userPrompt : undefined,
    requestId: typeof message.requestId === "string" ? message.requestId : undefined,
  };
}

export function parseSession(raw: string | null): PersistedSession | null {
  if (!raw) {
    return null;
  }
  try {
    const record = JSON.parse(raw) as Record<string, unknown>;
    if (!record || typeof record !== "object" || record.version !== 1) {
      return null;
    }
    if (typeof record.sessionId !== "string" || !record.sessionId.trim()) {
      return null;
    }
    const scope = typeof record.scope === "string" && SCOPE_MODES.has(record.scope as ScopeMode)
      ? (record.scope as ScopeMode)
      : "selection";
    const applyMode =
      typeof record.applyMode === "string" && APPLY_MODES.has(record.applyMode as ApplyMode)
        ? (record.applyMode as ApplyMode)
        : "track_changes";
    if (!Array.isArray(record.messages)) {
      return null;
    }
    const messages = record.messages
      .map(normalizeMessage)
      .filter((message): message is ChatMessage => message !== null);
    if (messages.length === 0) {
      return null;
    }
    return { sessionId: record.sessionId, scope, applyMode, messages };
  } catch {
    return null;
  }
}

export function serializeSession(input: PersistedSession): string | null {
  if (input.messages.length === 0) {
    return null;
  }
  let kept = input.messages.slice(-40);
  while (kept.length > 0) {
    const payload = {
      version: 1,
      sessionId: input.sessionId,
      scope: input.scope,
      applyMode: input.applyMode,
      messages: kept,
    };
    const serialized = JSON.stringify(payload);
    if (serialized.length <= MAX_SERIALIZED_SESSION_CHARS) {
      return serialized;
    }
    if (kept.length === 1) {
      return null;
    }
    kept = kept.slice(Math.ceil(kept.length / 4));
  }
  return null;
}
