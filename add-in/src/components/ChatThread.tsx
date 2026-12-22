import { RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { WordCapabilities } from "../office/capabilities";
import type { ApplyMode, ChatMessage } from "../types";
import { ProposalCard } from "./ProposalCard";

export interface ChatThreadProps {
  messages: ChatMessage[];
  applyMode: ApplyMode;
  capabilities: WordCapabilities;
  actionsDisabled: boolean;
  hideEmptyState?: boolean;
  onApplyProposal: (messageId: string, proposalId: string, asComment: boolean, editedProposedText?: string) => void;
  onRejectProposal: (messageId: string, proposalId: string) => void;
  onCopy: (text: string) => Promise<boolean>;
  onUpdateProposalText?: (messageId: string, proposalId: string, text: string) => void;
  onAcceptAllProposals?: (messageId: string) => void;
  onRejectAllProposals?: (messageId: string) => void;
  onRegenerate?: () => void;
}

export function ChatThread({
  messages,
  applyMode,
  capabilities,
  actionsDisabled,
  hideEmptyState = false,
  onApplyProposal,
  onRejectProposal,
  onCopy,
  onUpdateProposalText,
  onAcceptAllProposals,
  onRejectAllProposals,
  onRegenerate,
}: ChatThreadProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lastAssistantId = [...messages].reverse().find((message) => message.role === "assistant")?.id ?? null;
  const stickToBottom = useRef(true);
  const previousProposalStates = useRef(new Map<string, string>());
  const [announcement, setAnnouncement] = useState({ seq: 0, text: "" });
  const [editingProposalIds, setEditingProposalIds] = useState<Set<string>>(() => new Set());

  function setProposalEditing(proposalId: string, editing: boolean): void {
    setEditingProposalIds((previous) => {
      if (editing && previous.has(proposalId)) {
        return previous;
      }
      if (!editing && !previous.has(proposalId)) {
        return previous;
      }
      const next = new Set(previous);
      if (editing) {
        next.add(proposalId);
      } else {
        next.delete(proposalId);
      }
      return next;
    });
  }

  useEffect(() => {
    const activeIds = new Set<string>();
    for (const message of messages) {
      for (const proposal of message.proposals ?? []) {
        if (proposal.state === "pending" || proposal.state === "error") {
          activeIds.add(proposal.id);
        }
      }
    }
    setEditingProposalIds((previous) => {
      const next = new Set([...previous].filter((id) => activeIds.has(id)));
      return next.size === previous.size ? previous : next;
    });
  }, [messages]);

  useEffect(() => {
    let latest: string | null = null;
    const seen = new Set<string>();
    for (const message of messages) {
      if (message.role !== "assistant" || !message.proposals) {
        continue;
      }
      message.proposals.forEach((proposal, index) => {
        seen.add(proposal.id);
        const previous = previousProposalStates.current.get(proposal.id);
        if (previous && previous !== proposal.state) {
          const label = `Suggestion ${index + 1}`;
          if (proposal.state === "applied") {
            latest = proposal.tracked
              ? `${label} applied as a tracked revision.`
              : `${label} applied to the document.`;
          } else if (proposal.state === "commented") {
            latest = `${label} added as a Word comment. The original text is unchanged.`;
          } else if (proposal.state === "rejected") {
            latest = `${label} rejected. The document is unchanged.`;
          } else if (proposal.state === "error") {
            latest = `${label} could not be applied. Review the error message.`;
          }
        }
        previousProposalStates.current.set(proposal.id, proposal.state);
      });
    }
    for (const id of [...previousProposalStates.current.keys()]) {
      if (!seen.has(id)) {
        previousProposalStates.current.delete(id);
      }
    }
    if (latest) {
      setAnnouncement((current) => ({ seq: current.seq + 1, text: latest ?? "" }));
    }
  }, [messages]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottom.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages]);

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 96;
  };

  return (
    <>
    <div className="chat-scroll" ref={scrollRef} onScroll={handleScroll}>
      {messages.length === 0 ? (
        hideEmptyState ? null : (
          <section className="empty-state" aria-label="Getting started">
          <div className="empty-mark" aria-hidden="true">
            <Sparkles size={22} />
          </div>
          <h2>A careful editor for technical prose</h2>
          <p className="empty-copy">
            Select text in Word, choose how suggestions should land, then ask for a tighter, clearer, or more
            consistent revision.
          </p>
          <ol className="empty-steps">
            <li>
              <span>1</span>
              Select text, or place the cursor in a paragraph
            </li>
            <li>
              <span>2</span>
              Pick a Context scope and Apply mode above
            </li>
            <li>
              <span>3</span>
              Ask below, or start with a quick action
            </li>
          </ol>
        </section>
        )
      ) : (
        <div className="thread" role="log" aria-label="Editing conversation" aria-live="off">
          {messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="message-row message-user">
                <div className="user-bubble">{message.content}</div>
              </div>
            ) : (
              <div key={message.id} className="message-row message-assistant">
                <div className="assistant-avatar" aria-hidden="true">
                  <Sparkles size={13} />
                </div>
                <div className="assistant-body">
                  {message.contextNote ? (
                    <div className="context-note" title="Document context sent with this request">
                      {message.contextNote}
                    </div>
                  ) : null}

                  {message.content ? (
                    <div className="assistant-text">
                      {message.content}
                      {message.status === "streaming" ? <span className="stream-cursor" aria-hidden="true" /> : null}
                    </div>
                  ) : null}

                  {message.status === "streaming" && !message.content ? (
                    <div className="thinking-row" role="status">
                      <span className="typing-dots" aria-hidden="true">
                        <i />
                        <i />
                        <i />
                      </span>
                      <span>{message.activity ?? "Thinking"}</span>
                    </div>
                  ) : null}

                  {message.status === "streaming" && message.content && message.activity ? (
                    <div className="activity-row" role="status">
                      <span className="spinner spinner-small" aria-hidden="true" />
                      <span>{message.activity}</span>
                    </div>
                  ) : null}

                  {message.error ? (
                    <div className="message-error" role="alert">
                      <span>{message.error}</span>
                      {message.requestId ? (
                        <span className="message-error-id">
                          Request ID: <code>{message.requestId}</code>
                        </span>
                      ) : null}
                    </div>
                  ) : null}

                  {message.warnings && message.warnings.length > 0 ? (
                    <div className="message-warnings">
                      {message.warnings.map((warning, index) => (
                        <div key={`${warning.code}-${index}`} className="message-warning" role="status">
                          {warning.message}
                        </div>
                      ))}
                    </div>
                  ) : null}

                  {message.proposals && message.proposals.length > 0 ? (
                    <>
                      {message.proposals.length > 1 &&
                      message.proposals.some((proposal) => proposal.state === "pending" || proposal.state === "error") &&
                      onAcceptAllProposals &&
                      onRejectAllProposals ? (
                        (() => {
                          const pendingCount = message.proposals.filter(
                            (proposal) => proposal.state === "pending" || proposal.state === "error",
                          ).length;
                          const editingAny = message.proposals.some((proposal) =>
                            editingProposalIds.has(proposal.id),
                          );
                          const batchDisabled = actionsDisabled || editingAny;
                          const batchTitle = editingAny
                            ? "Finish editing the proposed text before using batch actions."
                            : undefined;
                          return (
                            <div className="proposal-batch-actions" role="group" aria-label="Batch suggestion actions">
                              <span className="proposal-batch-label">
                                {pendingCount} of {message.proposals.length} suggestions awaiting review
                              </span>
                              <button
                                type="button"
                                className="btn btn-secondary btn-small"
                                disabled={batchDisabled}
                                title={batchTitle ?? "Accept every pending suggestion in this reply"}
                                onClick={() => onAcceptAllProposals(message.id)}
                              >
                                Accept all
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost btn-small proposal-reject"
                                disabled={batchDisabled}
                                title={batchTitle ?? "Reject every pending suggestion in this reply"}
                                onClick={() => onRejectAllProposals(message.id)}
                              >
                                Reject all
                              </button>
                            </div>
                          );
                        })()
                      ) : null}
                      <div className="proposal-list">
                        {message.proposals.map((proposal, index) => (
                          <ProposalCard
                            key={proposal.id}
                            proposal={proposal}
                            index={index}
                            applyMode={applyMode}
                            capabilities={capabilities}
                            actionsDisabled={actionsDisabled}
                            onApply={(asComment, editedProposedText) =>
                              onApplyProposal(message.id, proposal.id, asComment, editedProposedText)
                            }
                            onReject={() => onRejectProposal(message.id, proposal.id)}
                            onCopy={onCopy}
                            onProposedTextChange={(text) =>
                              onUpdateProposalText?.(message.id, proposal.id, text)
                            }
                            onEditingChange={(editing) => setProposalEditing(proposal.id, editing)}
                          />
                        ))}
                      </div>
                    </>
                  ) : null}

                  {message.status === "stopped" ? (
                    <div className="message-footnote">
                      {message.content || (message.proposals && message.proposals.length > 0)
                        ? "Generation stopped."
                        : "Generation stopped before any output."}
                    </div>
                  ) : null}

                  {onRegenerate && message.id === lastAssistantId && message.status !== "streaming" ? (
                    <div className="message-actions">
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        disabled={actionsDisabled}
                        title="Regenerate the last assistant response from the previous request"
                        onClick={onRegenerate}
                      >
                        <RotateCcw size={13} aria-hidden="true" />
                        Regenerate
                      </button>
                    </div>
                  ) : null}
                </div>
              </div>
            ),
          )}
        </div>
      )}
    </div>
    <div key={announcement.seq} className="sr-only" role="status" aria-live="polite" aria-atomic="true">
      {announcement.text}
    </div>
    </>
  );
}
