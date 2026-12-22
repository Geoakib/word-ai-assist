import { Check, Copy, MessageSquare, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { applyModeUnavailableReason, type WordCapabilities } from "../office/capabilities";
import { isInsertionScope } from "../office/appliers";
import { describeInlineFormatting, stripInlineMarkdown } from "../office/inlineFormat";
import { matchKey } from "../office/text";
import { describeFormatting, MODE_HINT_LABELS, TARGET_SCOPE_LABELS } from "../lib/format";
import type { ApplyMode, ProposalRecord } from "../types";
import { DiffView } from "./DiffView";

export interface ProposalCardProps {
  proposal: ProposalRecord;
  index: number;
  applyMode: ApplyMode;
  capabilities: WordCapabilities;
  actionsDisabled: boolean;
  onApply: (asComment: boolean, editedProposedText?: string) => void;
  onReject: () => void;
  onCopy: (text: string) => Promise<boolean>;
  onProposedTextChange?: (text: string) => void;
  onEditingChange?: (editing: boolean) => void;
}

function statusLabel(proposal: ProposalRecord): string {
  switch (proposal.state) {
    case "applying":
      return "Applying…";
    case "applied":
      return proposal.tracked ? "Applied as tracked change" : "Applied";
    case "commented":
      return "Comment added";
    case "rejected":
      return "Rejected";
    case "error":
      return "Not applied";
    default:
      return "Awaiting review";
  }
}

export function ProposalCard({
  proposal,
  index,
  applyMode,
  capabilities,
  actionsDisabled,
  onApply,
  onReject,
  onCopy,
  onProposedTextChange,
  onEditingChange,
}: ProposalCardProps) {
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const [editing, setEditing] = useState(false);
  const [draftText, setDraftText] = useState<string | null>(null);
  const effectiveProposedText = draftText ?? proposal.proposed_text;
  const mounted = useRef(true);
  const articleRef = useRef<HTMLElement>(null);
  const previousActionable = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    setCopied("idle");
    setEditing(false);
    setDraftText(null);
  }, [proposal.id]);

  const isInsertion = isInsertionScope(proposal.target_scope);
  const commentMode = applyMode === "comments";
  const displayProposedText = stripInlineMarkdown(effectiveProposedText);
  const formattingLabels = [
    ...describeFormatting(proposal.formatting),
    ...describeInlineFormatting(effectiveProposedText),
  ];
  const formattingOnly =
    !isInsertion &&
    formattingLabels.length > 0 &&
    matchKey(proposal.original_excerpt) === matchKey(displayProposedText);
  const insertionBlockedByCommentMode = isInsertion && commentMode;
  const permanentTableError = proposal.state === "error" && proposal.errorCode === "TABLE_SELECTION";
  const canApply = capabilities.hostDetected;
  const commentReason = applyModeUnavailableReason("comments", capabilities);
  const commentDisabled = actionsDisabled || !capabilities.comments || permanentTableError;
  const isApplying = proposal.state === "applying";
  const applyDisabled =
    isApplying || actionsDisabled || !canApply || insertionBlockedByCommentMode || permanentTableError;
  const copyDisabled = isApplying || !effectiveProposedText.trim();
  const actionable = proposal.state === "pending" || proposal.state === "error" || isApplying;
  const acceptLabel = permanentTableError
    ? "Unavailable"
    : isApplying
      ? "Accepting…"
      : proposal.state === "error"
        ? "Retry accept"
        : "Accept";
  const acceptTitle = permanentTableError
    ? "This selection spans multiple table cells; select one cell and run the request again."
    : insertionBlockedByCommentMode
      ? "Comment only cannot insert new text. Switch Apply mode to Track Changes or Diff Preview."
      : formattingOnly
        ? commentMode
          ? "Accept and add a Word comment describing the formatting suggestion without changing the document"
          : "Accept and apply the formatting changes in Word without changing the text"
        : isInsertion
          ? "Accept and insert this generated content into the document"
          : commentMode
            ? "Accept and add a Word comment without changing the original text"
            : "Accept and replace the verified target text in Word";

  useEffect(() => {
    const wasActionable = previousActionable.current;
    previousActionable.current = actionable;
    if (wasActionable && !actionable) {
      articleRef.current?.focus({ preventScroll: true });
    }
  }, [actionable]);

  const applyWithEditedText = (asComment: boolean) => {
    const edited =
      draftText !== null && draftText !== proposal.proposed_text ? draftText : undefined;
    if (edited !== undefined) {
      onProposedTextChange?.(edited);
    }
    setEditing(false);
    setDraftText(null);
    onEditingChange?.(false);
    if (edited === undefined) {
      onApply(asComment);
    } else {
      onApply(asComment, edited);
    }
  };

  const handleCopy = async () => {
    if (copyDisabled) {
      return;
    }
    const ok = await onCopy(effectiveProposedText);
    if (mounted.current) {
      setCopied(ok ? "copied" : "failed");
    }
  };

  return (
    <article
      ref={articleRef}
      tabIndex={-1}
      className={`proposal-card proposal-${proposal.state}`}
      aria-label={`Suggestion ${index + 1}: ${TARGET_SCOPE_LABELS[proposal.target_scope]}, ${statusLabel(proposal)}`}
    >
      <header className="proposal-header">
        <div className="proposal-badges">
          <span className="proposal-number">Suggestion {index + 1}</span>
          <span className="badge">{TARGET_SCOPE_LABELS[proposal.target_scope]}</span>
          <span className="badge badge-muted">{MODE_HINT_LABELS[proposal.mode_hint]}</span>
        </div>
        <span className={`proposal-state state-${proposal.state}`}>
          {proposal.state === "applying" ? <span className="spinner spinner-small" aria-hidden="true" /> : null}
          {statusLabel(proposal)}
        </span>
      </header>

      <p className="proposal-rationale">{proposal.rationale}</p>

      {formattingLabels.length > 0 ? (
        <div className="proposal-formatting" aria-label="Formatting changes">
          <span className="proposal-formatting-label">Formatting:</span>
          <span className="proposal-formatting-list">
            {formattingLabels.map((label) => (
              <span key={label} className="badge badge-format">
                {label}
              </span>
            ))}
          </span>
        </div>
      ) : null}

      {formattingOnly ? (
        <p className="proposal-formatting-note">
          {commentMode
            ? "Text unchanged — Comment only describes this formatting without changing the document."
            : "Text unchanged — only formatting will be applied."}
        </p>
      ) : null}

      {editing ? (
        <div className="proposal-editor-wrap">
          <textarea
            className="proposal-editor"
            aria-label={`Edit proposed text for suggestion ${index + 1}`}
            value={draftText ?? proposal.proposed_text}
            rows={5}
            disabled={actionsDisabled || isApplying}
            onChange={(event) => setDraftText(event.target.value)}
          />
          <p className="proposal-editor-hint">
            Accept applies this edited text. Use **bold** and *italic* for inline formatting.
          </p>
        </div>
      ) : (
        <DiffView
          original={proposal.original_excerpt}
          proposed={displayProposedText}
          targetScope={proposal.target_scope}
        />
      )}

      {proposal.state === "error" ? (
        <p className="proposal-error" role="alert">
          {proposal.error ?? "This suggestion could not be applied. Nothing was changed."}
        </p>
      ) : null}

      {proposal.state === "applied" ? (
        <p className="proposal-result proposal-result-success">
          <Check size={14} aria-hidden="true" />
          {proposal.tracked
            ? isInsertion
              ? "New content inserted with Track Changes. Accept or reject the insertion in Word's Review tab."
              : formattingOnly
                ? "Formatting applied with Track Changes. Accept or reject the formatting revision in Word's Review tab."
                : "Replacement applied with Track Changes. Accept or reject the revision in Word's Review tab."
            : isInsertion
              ? "New content inserted into the document."
              : formattingOnly
                ? "Formatting applied to the document."
                : "Replacement applied to the document."}
        </p>
      ) : null}

      {proposal.state === "commented" ? (
        <p className="proposal-result proposal-result-success">
          <Check size={14} aria-hidden="true" />
          Word comment inserted.
          {formattingOnly
            ? " It describes the formatting suggestion; the original prose was left untouched."
            : " The original prose was left untouched."}
        </p>
      ) : null}

      {actionable ? (
        <>
          {insertionBlockedByCommentMode ? (
            <p className="proposal-mode-note" role="note">
              Comment only cannot insert new text. Switch Apply mode to Track Changes or Diff Preview to accept this
              suggestion, or reject it without changing the document.
            </p>
          ) : null}
          <div className="proposal-actions">
            {!isApplying ? (
              <button
                type="button"
                className="btn btn-ghost btn-small"
                disabled={actionsDisabled}
                title={editing ? "Finish editing the proposed text" : "Edit the proposed text before accepting"}
                onClick={() => {
                  if (editing) {
                    if (draftText !== null && draftText !== proposal.proposed_text) {
                      onProposedTextChange?.(draftText);
                    }
                    setEditing(false);
                    onEditingChange?.(false);
                  } else {
                    setDraftText(proposal.proposed_text);
                    setEditing(true);
                    onEditingChange?.(true);
                  }
                }}
              >
                {editing ? "Done editing" : "Edit"}
              </button>
            ) : null}
            {!editing && draftText !== null && draftText !== proposal.proposed_text ? (
              <button
                type="button"
                className="btn btn-ghost btn-small"
                disabled={actionsDisabled || isApplying}
                title="Discard edits to the proposed text"
                onClick={() => {
                  setDraftText(null);
                  setEditing(false);
                  onEditingChange?.(false);
                }}
              >
                Reset
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-ghost btn-small"
              disabled={copyDisabled || actionsDisabled}
              title={copyDisabled ? "There is no replacement text to copy (this suggestion deletes text)" : "Copy the proposed text"}
              onClick={() => void handleCopy()}
            >
              {copied === "copied" ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
              {copied === "copied" ? "Copied" : copied === "failed" ? "Copy failed" : "Copy"}
            </button>
            {!isInsertion && !commentMode && !permanentTableError ? (
              <button
                type="button"
                className="btn btn-secondary btn-small"
                disabled={commentDisabled}
                title={commentReason ?? "Keep the original text and add a margin comment"}
                onClick={() => applyWithEditedText(true)}
              >
                <MessageSquare size={13} aria-hidden="true" />
                Apply as Comment
              </button>
            ) : null}
            <div className="proposal-decision">
              <button
                type="button"
                className="btn btn-primary btn-small"
                disabled={applyDisabled}
                title={capabilities.hostDetected ? acceptTitle : "Open this task pane in Word to accept"}
                onClick={() => applyWithEditedText(false)}
              >
                <Check size={13} aria-hidden="true" />
                {acceptLabel}
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-small proposal-reject"
                disabled={isApplying || actionsDisabled}
                title="Reject this suggestion without touching the document"
                onClick={() => {
                  onEditingChange?.(false);
                  onReject();
                }}
              >
                <X size={13} aria-hidden="true" />
                Reject
              </button>
            </div>
          </div>
        </>
      ) : null}
    </article>
  );
}
