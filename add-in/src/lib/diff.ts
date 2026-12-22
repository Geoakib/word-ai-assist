import { diffWordsWithSpace } from "diff";

export interface DiffPart {
  value: string;
  added: boolean;
  removed: boolean;
}

export const DIFF_FULL_DIFF_LIMIT = 12_000;

export function exceedsFullDiffLimit(original: string, proposed: string): boolean {
  return original.length + proposed.length > DIFF_FULL_DIFF_LIMIT;
}

export function buildDiffParts(original: string, proposed: string): DiffPart[] {
  if (original === proposed) {
    return original ? [{ value: original, added: false, removed: false }] : [];
  }
  if (!original) {
    return [{ value: proposed, added: true, removed: false }];
  }
  if (!proposed) {
    return [{ value: original, added: false, removed: true }];
  }
  if (exceedsFullDiffLimit(original, proposed)) {
    return [
      { value: original, added: false, removed: true },
      { value: proposed, added: true, removed: false },
    ];
  }
  return diffWordsWithSpace(original, proposed).map((change) => ({
    value: change.value,
    added: Boolean(change.added),
    removed: Boolean(change.removed),
  }));
}

export interface SplitColumns {
  original: DiffPart[];
  proposed: DiffPart[];
}

export function buildSplitColumns(parts: DiffPart[]): SplitColumns {
  const original: DiffPart[] = [];
  const proposed: DiffPart[] = [];
  for (const part of parts) {
    if (part.added) {
      proposed.push({ value: part.value, added: true, removed: false });
    } else if (part.removed) {
      original.push({ value: part.value, added: false, removed: true });
    } else {
      original.push({ value: part.value, added: false, removed: false });
      proposed.push({ value: part.value, added: false, removed: false });
    }
  }
  return { original, proposed };
}
