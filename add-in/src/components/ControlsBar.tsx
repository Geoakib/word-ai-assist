import {
  applyModeUnavailableReason,
  isApplyModeSupported,
  type WordCapabilities,
} from "../office/capabilities";
import { APPLY_MODE_LABELS, SCOPE_LABELS } from "../lib/format";
import type { ApplyMode, ScopeMode } from "../types";

export interface ControlsBarProps {
  scope: ScopeMode;
  applyMode: ApplyMode;
  capabilities: WordCapabilities;
  disabled: boolean;
  onScopeChange: (scope: ScopeMode) => void;
  onApplyModeChange: (mode: ApplyMode) => void;
}

const SCOPES: Array<{ value: ScopeMode; title: string }> = [
  {
    value: "selection",
    title: "Selected text only. Falls back to the paragraph at the cursor when nothing is selected.",
  },
  {
    value: "surrounding",
    title: "The selection plus up to three neighboring paragraphs before and after for continuity.",
  },
  {
    value: "full_document",
    title: "The whole document, chunked and trimmed to the proxy's context budget.",
  },
];

const APPLY_MODES: Array<{ value: ApplyMode; title: string }> = [
  {
    value: "track_changes",
    title: "Accepting a suggestion applies it as a tracked revision you can accept or reject in Word.",
  },
  {
    value: "comments",
    title: "Accepting a suggestion leaves the original prose untouched and adds a margin comment with the rewrite and rationale.",
  },
  {
    value: "diff_preview",
    title: "Accepting a suggestion edits the document directly without Track Changes or a comment.",
  },
];

const MODE_DESCRIPTIONS: Record<ApplyMode, string> = {
  track_changes:
    "Each suggestion waits in the sidebar with Accept and Reject. Accept applies it as a tracked revision; your previous tracking setting is restored.",
  comments:
    "Each suggestion waits in the sidebar with Accept and Reject. Accept adds a Word comment and leaves the prose untouched; insertions need Track Changes or Diff Preview.",
  diff_preview:
    "Each suggestion waits in the sidebar with Accept and Reject. Accept edits the document directly; nothing changes until you choose.",
};

function capabilityNote(capabilities: WordCapabilities): string | null {
  if (!capabilities.hostDetected) {
    return null;
  }
  if (!capabilities.comments && !capabilities.trackChanges) {
    return "This Word build lacks WordApi 1.4: Diff Preview still works, while Comments and Track Changes are disabled.";
  }
  if (!capabilities.comments) {
    return "Word comments need WordApi 1.4 and are disabled in this Word build.";
  }
  if (!capabilities.trackChanges) {
    return "Track Changes needs WordApi 1.4 and is disabled in this Word build.";
  }
  if (!capabilities.paragraphRanges) {
    return "Paragraph lookup is limited in this Word build. Select the exact text before applying a suggestion.";
  }
  return null;
}

export function ControlsBar({
  scope,
  applyMode,
  capabilities,
  disabled,
  onScopeChange,
  onApplyModeChange,
}: ControlsBarProps) {
  const note = capabilityNote(capabilities);

  return (
    <section className="controls" aria-label="Editing controls">
      <div className="control-row">
        <div className="control-group">
          <span className="control-label" id="scope-label">
            Context
          </span>
          <div className="segmented" role="group" aria-labelledby="scope-label">
            {SCOPES.map((option) => (
              <button
                key={option.value}
                type="button"
                className={scope === option.value ? "is-active" : ""}
                aria-pressed={scope === option.value}
                disabled={disabled}
                title={option.title}
                onClick={() => onScopeChange(option.value)}
              >
                {SCOPE_LABELS[option.value]}
              </button>
            ))}
          </div>
        </div>

        <div className="control-group">
          <span className="control-label" id="apply-label">
            Apply
          </span>
          <div className="segmented" role="group" aria-labelledby="apply-label">
            {APPLY_MODES.map((option) => {
              const supported = isApplyModeSupported(option.value, capabilities);
              const unavailable = applyModeUnavailableReason(option.value, capabilities);
              return (
                <button
                  key={option.value}
                  type="button"
                  className={applyMode === option.value ? "is-active" : ""}
                  aria-pressed={applyMode === option.value}
                  disabled={disabled || !supported}
                  title={unavailable ?? option.title}
                  onClick={() => onApplyModeChange(option.value)}
                >
                  {APPLY_MODE_LABELS[option.value]}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <p className="control-description">{MODE_DESCRIPTIONS[applyMode]}</p>
      {note ? (
        <p className="capability-note" role="status">
          {note}
        </p>
      ) : null}
    </section>
  );
}
