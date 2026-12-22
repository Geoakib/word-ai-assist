import { useId, useMemo, useState } from "react";

import type { TargetScope } from "../types";
import { buildDiffParts, buildSplitColumns, exceedsFullDiffLimit, type DiffPart } from "../lib/diff";

type DiffLayout = "inline" | "split";

export interface DiffViewProps {
  original: string;
  proposed: string;
  targetScope?: TargetScope;
}

function InlineDiff({ parts }: { parts: DiffPart[] }) {
  if (parts.length === 0) {
    return <span className="diff-placeholder">(empty)</span>;
  }
  return (
    <>
      {parts.map((part, index) =>
        part.added ? (
          <ins key={index} className="diff-added">
            {part.value}
          </ins>
        ) : part.removed ? (
          <del key={index} className="diff-removed">
            {part.value}
          </del>
        ) : (
          <span key={index}>{part.value}</span>
        ),
      )}
    </>
  );
}

function SplitColumn({ label, parts }: { label: string; parts: DiffPart[] }) {
  return (
    <div className="diff-column">
      <div className="diff-column-label">{label}</div>
      <div className="diff-column-body">
        {parts.length === 0 ? (
          <span className="diff-placeholder">(no text)</span>
        ) : (
          parts.map((part, index) => (
            <span key={index} className={part.added ? "diff-added" : part.removed ? "diff-removed" : undefined}>
              {part.value}
            </span>
          ))
        )}
      </div>
    </div>
  );
}

export function DiffView({ original, proposed, targetScope }: DiffViewProps) {
  const [layout, setLayout] = useState<DiffLayout>("inline");
  const positionalInsert = targetScope === "insert_before" || targetScope === "insert_after";
  const parts = useMemo(() => {
    // For positional insertions, original_excerpt is the preserved anchor and proposed_text is
    // only the new content. Do not render the anchor as removed text.
    if (targetScope === "insert_before") {
      return [
        { value: proposed, added: true, removed: false },
        { value: original, added: false, removed: false },
      ] satisfies DiffPart[];
    }
    if (targetScope === "insert_after") {
      return [
        { value: original, added: false, removed: false },
        { value: proposed, added: true, removed: false },
      ] satisfies DiffPart[];
    }
    return buildDiffParts(original, proposed);
  }, [original, proposed, targetScope]);
  const simplified = useMemo(
    () => !positionalInsert && exceedsFullDiffLimit(original, proposed),
    [original, proposed, positionalInsert],
  );
  const split = useMemo(() => buildSplitColumns(parts), [parts]);
  const labelId = useId();

  return (
    <section className="diff" aria-labelledby={labelId}>
      <div className="diff-toolbar">
        <span id={labelId} className="diff-legend">
          <span className="diff-legend-item">
            <span className="diff-swatch diff-swatch-removed" aria-hidden="true" />
            Removed
          </span>
          <span className="diff-legend-item">
            <span className="diff-swatch diff-swatch-added" aria-hidden="true" />
            Added
          </span>
        </span>
        <div className="diff-layout-toggle" role="group" aria-label="Diff layout">
          <button
            type="button"
            className={layout === "inline" ? "is-active" : ""}
            aria-pressed={layout === "inline"}
            onClick={() => setLayout("inline")}
          >
            Inline
          </button>
          <button
            type="button"
            className={layout === "split" ? "is-active" : ""}
            aria-pressed={layout === "split"}
            onClick={() => setLayout("split")}
          >
            Side by side
          </button>
        </div>
      </div>

      {simplified ? (
        <p className="diff-simplified-note" role="note">
          Large suggestion — showing whole-text removed/added preview instead of word-level highlights.
        </p>
      ) : null}

      {layout === "inline" ? (
        <div className="diff-panel diff-inline" aria-label="Inline difference between original and proposed text">
          <InlineDiff parts={parts} />
        </div>
      ) : (
        <div className="diff-panel diff-split" aria-label="Side-by-side difference between original and proposed text">
          <SplitColumn label="Original" parts={split.original} />
          <SplitColumn label="Proposed" parts={split.proposed} />
        </div>
      )}
    </section>
  );
}
