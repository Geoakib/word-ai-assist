import { ArrowUp, Square } from "lucide-react";
import { useEffect, useRef, type KeyboardEvent } from "react";

import type { QuickAction } from "../lib/quickActions";

export interface ComposerProps {
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  onQuickAction: (action: QuickAction) => void;
  quickActions: QuickAction[];
  streaming: boolean;
  busy: boolean;
  applying: boolean;
  disabled: boolean;
  disabledReason: string | null;
}

export function Composer({
  draft,
  onDraftChange,
  onSend,
  onStop,
  onQuickAction,
  quickActions,
  streaming,
  busy,
  applying,
  disabled,
  disabledReason,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const canSend = draft.trim().length > 0 && !busy && !disabled;

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 148)}px`;
  }, [draft]);

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSend) {
        onSend();
      }
    }
  };

  return (
    <footer className="composer-area">
      <div className="quick-actions" role="group" aria-label="Quick actions">
        {quickActions.map((action) => (
          <button
            key={action.id}
            type="button"
            className="chip"
            disabled={busy || disabled}
            title={action.description}
            onClick={() => onQuickAction(action)}
          >
            {action.label}
          </button>
        ))}
      </div>

      <div className={`composer ${busy ? "composer-busy" : ""}`}>
        <textarea
          ref={textareaRef}
          className="composer-input"
          value={draft}
          rows={1}
          placeholder="Ask for a revision, or tell the editor what to check…"
          aria-label="Message the editing assistant"
          disabled={disabled}
          onChange={(event) => onDraftChange(event.target.value)}
          onKeyDown={handleKeyDown}
        />

        {streaming ? (
          <button type="button" className="composer-button stop-button" aria-label="Stop generating" title="Stop generating" onClick={onStop}>
            <Square size={14} fill="currentColor" aria-hidden="true" />
          </button>
        ) : (
          <button
            type="button"
            className="composer-button send-button"
            aria-label={applying ? "Applying suggestions" : "Send message"}
            title={disabledReason ?? (applying ? "Applying suggestions…" : "Send (Enter)")}
            disabled={!canSend}
            onClick={onSend}
          >
            {applying ? (
              <span className="spinner spinner-small spinner-on-accent" aria-hidden="true" />
            ) : (
              <ArrowUp size={18} strokeWidth={2.4} aria-hidden="true" />
            )}
          </button>
        )}
      </div>

      <p className="composer-hint" title={disabledReason ?? undefined}>
        {disabledReason ?? "Enter to send · Shift+Enter for a new line"}
      </p>
    </footer>
  );
}
