export interface QuickAction {
  id: string;
  label: string;
  description: string;
  prompt: string;
}

export const QUICK_ACTIONS: QuickAction[] = [
  {
    id: "tighten",
    label: "Tighten",
    description: "Remove redundancy and sharpen verbs without changing facts.",
    prompt:
      "Tighten the target text: remove redundancy, sharpen verbs, and shorten wordy constructions. Preserve every factual claim, number, citation, technical term, and unit. Prefer surgical edits and explain each change briefly.",
  },
  {
    id: "clarify",
    label: "Clarify",
    description: "Untangle dense sentences while preserving technical meaning.",
    prompt:
      "Clarify the target text for its intended technical reader: untangle convoluted sentences, resolve ambiguous references, and make the logic easy to follow. Preserve all technical meaning, numbers, citations, qualifiers, and terminology. Do not add new claims.",
  },
  {
    id: "consistency",
    label: "Audit consistency",
    description: "Find terminology, capitalization, voice, tense, and numbering drift.",
    prompt:
      "Audit the target text for consistency in terminology, capitalization, voice, tense, and numbering. Propose only concrete edits that resolve actual inconsistencies in the supplied text; do not change facts or introduce new terminology. Mention any inconsistency you cannot fix with a safe local edit.",
  },
];
