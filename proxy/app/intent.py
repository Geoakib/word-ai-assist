from __future__ import annotations

import re

_POLITE_PREFIX_RE = re.compile(
    r"^(?:(?:please|kindly|would you mind|do you mind|is it possible to|would it be possible to|"
    r"what about|how about|what if (?:we|i|you)|"
    r"can you|could you|would you|will you|"
    r"i want you to|i need you to|i want to|i need to|i'd like to|i would like to|"
    r"we want to|we need to|help me(?: to)?|go ahead and|let'?s|lets|now|just)[\s,:-]*)+",
    re.IGNORECASE,
)

_EDIT_GERUND_START_RE = re.compile(
    r"^(?:adding|appending|rewriting|re-writing|rephrasing|paraphrasing|editing|changing|modifying|"
    r"revising|fixing|correcting|proofreading|improving|tightening|shortening|condensing|clarifying|"
    r"simplifying|expanding|elaborating|polishing|replacing|removing|deleting|inserting|converting|"
    r"translating|restructuring|reorganizing|reordering|rewording|trimming|cutting|strengthening|"
    r"softening|making\s+(?:this|it|the|that|these|those|my|our|your)|"
    r"turning\s+(?:this|it|the|that|these|those)\b)\b",
    re.IGNORECASE,
)

_NEGATED_START_RE = re.compile(r"^(?:do\s+not|don't|never|no\s+need\s+to|stop)\b", re.IGNORECASE)
_REFUSAL_START_RE = re.compile(r"^(?:i|we)\s+(?:do\s+not|don't)\s+want\s+(?:you\s+)?to\b", re.IGNORECASE)
_CONTRAST_RE = re.compile(r"\b(?:but|instead|rather|except|yet)\b", re.IGNORECASE)

_EDIT_VERB_START_RE = re.compile(
    r"^(?:write|draft|compose|create|generate|produce|rewrite|re-write|rephrase|paraphrase|"
    r"edit|change|modify|update|revise|fix|correct|"
    r"proofread|improve|tighten|shorten|condense|clarify|simplify|expand|elaborate|polish|"
    r"replace|remove|delete|insert|add|append|prepend|convert|translate|restructure|reorganize|"
    r"reorder|reword|trim|cut|strengthen|soften|make|turn|apply)\b",
    re.IGNORECASE,
)

_QUESTION_OR_ANALYSIS_START_RE = re.compile(
    r"^(?:what|why|how|when|where|who|which|is|are|was|were|do|does|did|should|would|could|"
    r"explain|describe|tell me|show me|list|analy[sz]e|review|audit|check|suggest|recommend|"
    r"find|identify|summari[sz]e|compare|critique|evaluate)\b",
    re.IGNORECASE,
)

_EDIT_ACTION_RE = re.compile(
    r"\b(?:write|draft|compose|create|generate|produce|rewrite|re-write|rephrase|paraphrase|"
    r"edit|change|modify|revise|fix|correct|proofread|"
    r"improve|tighten|shorten|condense|clarify|simplify|expand|elaborate|polish|replace|remove|"
    r"delete|insert|add|append|prepend|convert|translate|restructure|reorganize|reorder|reword|"
    r"trim|cut|strengthen|soften|apply)\b",
    re.IGNORECASE,
)

_NEEDS_CHANGE_RE = re.compile(
    r"\b(?:needs? to be|should be|must be|has to be)\b.{0,60}\b(?:shorter|longer|clearer|"
    r"more formal|more concise|more professional|simpler|stronger|less formal|less wordy|"
    r"rewritten|edited|fixed|improved|rephrased)\b",
    re.IGNORECASE,
)


def detect_edit_intent(text: str) -> bool:
    """Return True when a freeform message reads like a command to modify the document.

    This is intentionally conservative: pure questions and analysis requests stay on the
    chat path, while imperative or politely prefixed edit commands force at least one
    grounded proposal (with one repair pass if the model answered in prose only).
    """
    raw = text.strip()
    if not raw:
        return False

    core = _POLITE_PREFIX_RE.sub("", raw).strip() or raw
    if _REFUSAL_START_RE.match(core):
        return False
    if _NEGATED_START_RE.match(core):
        parts = _CONTRAST_RE.split(core, maxsplit=1)
        if len(parts) == 2:
            follow_up = parts[1].strip()
            if (
                _EDIT_VERB_START_RE.match(follow_up)
                or _EDIT_GERUND_START_RE.match(follow_up)
                or _NEEDS_CHANGE_RE.search(follow_up)
            ):
                return True
            return bool(_EDIT_ACTION_RE.search(follow_up))
        return False
    if _EDIT_VERB_START_RE.match(core) or _EDIT_GERUND_START_RE.match(core):
        return True
    if _NEEDS_CHANGE_RE.search(core):
        return True
    if _QUESTION_OR_ANALYSIS_START_RE.match(core):
        return False
    return bool(_EDIT_ACTION_RE.search(core))
