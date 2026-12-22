export type ScopeMode = "selection" | "surrounding" | "full_document";
export type ApplyMode = "track_changes" | "comments" | "diff_preview";
export type TargetScope =
  | "selection"
  | "paragraph"
  | "document"
  | "insert_before"
  | "insert_after"
  | "insert_at_cursor"
  | "insert_at_end";
export type ModeHint = ApplyMode;
export type ContextFallback = "none" | "cursor_paragraph" | "full_document";
export type RequestKind = "edit" | "chat";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface OutlineEntry {
  index: number;
  level: number;
  text: string;
}

export interface DocumentChunk {
  id: string;
  text: string;
  paragraph_start: number;
  paragraph_end: number;
  char_count: number;
}

export interface DocumentTable {
  id: string;
  /** Row-first cell text, normalized to plain text; may be truncated for very large tables. */
  rows: string[][];
  truncated: boolean;
  total_rows?: number;
  total_columns?: number;
}

export type AuxiliaryBlockKind = "header" | "footer" | "footnote" | "endnote" | "comment";

export interface AuxiliaryBlock {
  kind: AuxiliaryBlockKind;
  label: string;
  text: string;
  truncated: boolean;
}

export interface ContextPayload {
  scope: ScopeMode;
  document_title: string;
  selection: string;
  selection_chars: number;
  context_fallback: ContextFallback;
  cursor_paragraph: string;
  preceding_paragraphs: string[];
  following_paragraphs: string[];
  total_paragraphs: number;
  total_chars: number;
  outline: OutlineEntry[];
  chunks: DocumentChunk[];
  tables: DocumentTable[];
  total_tables_in_document?: number;
  auxiliary_blocks: AuxiliaryBlock[];
  truncated: boolean;
}

export interface ContextSnapshot {
  scope: ScopeMode;
  /** Effective target for selection/surrounding scopes; actual selection for full_document. */
  selectionText: string;
  actualSelectionText: string;
  cursorParagraphText: string;
  capturedAt: number;
}

export interface ContextStats {
  scope: ScopeMode;
  targetKind: "selection" | "cursor_paragraph" | "none" | "document";
  selectionChars: number;
  totalChars: number;
  totalParagraphs: number;
  chunksTotal: number;
  outlineEntries: number;
  surroundingParagraphsUsed: number;
  fallback: ContextFallback;
}

export interface BuiltContext {
  payload: ContextPayload;
  snapshot: ContextSnapshot;
  stats: ContextStats;
  warnings: string[];
}

export interface ContextMeta {
  scope: ScopeMode;
  fallback: ContextFallback;
  target_kind: string;
  included_chars: number;
  estimated_tokens: number;
  max_context_chars: number;
  truncated: boolean;
  selection_chars: number;
  document_chars: number;
  document_paragraphs: number;
  chunks_total: number;
  chunks_used: number;
  outline_entries: number;
  outline_truncated?: boolean;
  surrounding_paragraphs_used: number;
  tables_total?: number;
  tables_used?: number;
  auxiliary_blocks_total?: number;
  auxiliary_blocks_used?: number;
  tokenizer?: string;
}

export type BuiltInStyleName =
  | "Normal"
  | "Title"
  | "Subtitle"
  | "Heading1"
  | "Heading2"
  | "Heading3"
  | "Heading4"
  | "Heading5"
  | "Heading6"
  | "Heading7"
  | "Heading8"
  | "Heading9"
  | "Quote"
  | "IntenseQuote"
  | "Caption"
  | "NoSpacing"
  | "ListParagraph"
  | "Strong"
  | "Emphasis";
export type AlignmentName = "left" | "center" | "right" | "justified";

export interface FormattingSpec {
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strikethrough?: boolean;
  style?: BuiltInStyleName;
  alignment?: AlignmentName;
  font_name?: string;
  font_size?: number;
  font_color?: string;
}

export interface EditProposal {
  id: string;
  target_scope: TargetScope;
  original_excerpt: string;
  proposed_text: string;
  rationale: string;
  mode_hint: ModeHint;
  formatting?: FormattingSpec;
}

export type ProposalState =
  | "pending"
  | "applying"
  | "applied"
  | "commented"
  | "rejected"
  | "error";

export interface ProposalRecord extends EditProposal {
  state: ProposalState;
  error?: string;
  errorCode?: string;
  tracked?: boolean;
}

export type MessageStatus = "streaming" | "done" | "stopped" | "error";

export interface MessageWarning {
  code: string;
  message: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: number;
  status?: MessageStatus;
  proposals?: ProposalRecord[];
  warnings?: MessageWarning[];
  error?: string;
  activity?: string;
  contextNote?: string;
  contextMeta?: ContextMeta;
  requestKind?: RequestKind;
  quickActionLabel?: string | null;
  applyMode?: ApplyMode;
  snapshot?: ContextSnapshot;
  userPrompt?: string;
  requestId?: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  provider: string;
  provider_configured: boolean;
  api_key_configured: boolean;
  requires_api_key: boolean;
  model: string;
  protocol: string;
  upstream_base_url: string;
  max_tokens: number;
  timeout_seconds: number;
  max_retries: number;
  max_context_chars: number;
  context_window_tokens?: number;
  tokenizer_encoding?: string;
  max_history_chars: number;
}

export type ProviderProtocol = "chat" | "messages";

export interface ProviderConfigInput {
  provider: string;
  base_url: string;
  model: string;
  protocol: ProviderProtocol;
  api_key: string;
  keep_existing_key?: boolean;
}

export interface ProviderTestResult {
  ok: boolean;
  provider: string;
  model: string;
  message: string;
  code?: string;
  retryable?: boolean;
  upstream_status?: number;
  latency_ms?: number;
}

export interface ProviderModelsInput {
  base_url: string;
  protocol: ProviderProtocol;
  api_key: string;
  keep_existing_key?: boolean;
}

export interface ProviderModelsResult {
  ok: boolean;
  models: string[];
  provider?: string;
  protocol?: string;
  base_url?: string;
  count?: number;
  code?: string;
  message?: string;
  retryable?: boolean;
  upstream_status?: number;
}

export interface Usage {
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface AssistantStreamEventMap {
  meta: {
    type: "meta";
    request_id: string;
    model: string;
    protocol: string;
    provider: string;
    session_id: string;
    context: ContextMeta;
  };
  delta: { type: "delta"; text: string };
  status: { type: "status"; message: string };
  proposal: EditProposal & { type: "proposal" };
  warning: { type: "warning"; code: string; message: string };
  done: {
    type: "done";
    finish_reason: string;
    summary: string;
    usage: Usage | null;
    proposals_count: number;
    repaired: boolean;
    dropped_proposals: number;
  };
  error: {
    type: "error";
    code: string;
    message: string;
    retryable: boolean;
    upstream_status?: number;
    request_id?: string;
  };
}

export type AssistantStreamEvent = AssistantStreamEventMap[keyof AssistantStreamEventMap];

export type ApplyOutcome = "applied" | "commented";
