from __future__ import annotations

import re

_FORMATTING_VERBS = (
    r"bold|italicize|italicise|underline|center|centre|align|capitalize|capitalise|"
    r"strikethrough|strike\s+through"
)
_FORMATTING_GERUNDS = (
    r"bolding|italicizing|italicising|underlining|centering|centring|aligning|"
    r"capitalizing|capitalising|striking\s+through"
)

_POLITE_PREFIX_RE = re.compile(
    r"^(?:(?:please|kindly|would you mind|do you mind|is it possible to|would it be possible to|"
    r"what about|how about|what if (?:we|i|you)|"
    r"can you|could you|would you|will you|"
    r"have a look at|take a look at|look at|go through|"
    r"i want you to|i need you to|i want to|i need to|i'd like to|i would like to|"
    r"we want to|we need to|help me(?: to)?|go ahead and|let'?s|lets|now|just)[\s,:-]*)+",
    re.IGNORECASE,
)

_EDIT_GERUND_START_RE = re.compile(
    r"^(?:adding|appending|rewriting|re-writing|rephrasing|paraphrasing|editing|changing|modifying|"
    r"revising|fixing|correcting|proofreading|reviewing|auditing|checking|critiquing|inspecting|"
    r"improving|tightening|shortening|condensing|clarifying|"
    r"simplifying|expanding|elaborating|polishing|replacing|removing|deleting|inserting|converting|"
    r"translating|restructuring|reorganizing|reordering|rewording|trimming|cutting|strengthening|"
    r"softening|formatting|reformatting|restyling|standardizing|normalizing|preparing|redoing|"
    r"setting|" + _FORMATTING_GERUNDS + r"|"
    r"making\s+(?:this|it|the|that|these|those|my|our|your)|"
    r"turning\s+(?:this|it|the|that|these|those)\b)\b",
    re.IGNORECASE,
)

_NEGATED_START_RE = re.compile(r"^(?:do\s+not|don't|never|no\s+need\s+to|stop)\b", re.IGNORECASE)
_REFUSAL_START_RE = re.compile(r"^(?:i|we)\s+(?:do\s+not|don't)\s+want\s+(?:you\s+)?to\b", re.IGNORECASE)
_CONTRAST_RE = re.compile(r"\b(?:but|instead|rather|except|yet)\b", re.IGNORECASE)

_EDIT_VERB_START_RE = re.compile(
    r"^(?:write|draft|compose|create|generate|produce|prepare|rewrite|re-write|rephrase|paraphrase|"
    r"edit|change|modify|update|revise|fix|correct|format|reformat|restyle|standardize|normalize|"
    r"clean\s+up|redo|review|audit|check|critique|inspect|proofread|"
    r"improve|tighten|shorten|condense|clarify|simplify|expand|elaborate|polish|"
    r"replace|remove|delete|insert|add|append|prepend|convert|translate|restructure|reorganize|"
    r"reorder|reword|trim|cut|strengthen|soften|make|turn|set|apply|" + _FORMATTING_VERBS + r")\b",
    re.IGNORECASE,
)

_QUESTION_OR_ANALYSIS_START_RE = re.compile(
    r"^(?:what|why|how|when|where|who|which|is|are|was|were|do|does|did|should|would|could|"
    r"explain|describe|tell me|show me|list|analy[sz]e|"
    r"suggest|recommend|find|identify|summari[sz]e|compare|evaluate)\b",
    re.IGNORECASE,
)

_UNAMBIGUOUS_COMMAND_VERBS = (
    r"write|draft|compose|create|generate|produce|prepare|rewrite|re-write|rephrase|paraphrase|"
    r"edit|change|modify|update|revise|fix|correct|format|reformat|restyle|standardize|normalize|"
    r"clean\s+up|redo|improve|tighten|shorten|condense|clarify|simplify|expand|elaborate|polish|"
    r"replace|remove|delete|insert|add|append|prepend|convert|translate|restructure|reorganize|"
    r"reorder|reword|trim|cut|strengthen|soften|make|turn|set|apply|" + _FORMATTING_VERBS
)

_COMMAND_VERBS = (
    r"write|draft|compose|create|generate|produce|prepare|rewrite|re-write|rephrase|paraphrase|"
    r"edit|change|modify|update|revise|fix|correct|format|reformat|restyle|standardize|normalize|"
    r"clean\s+up|redo|review|audit|check|critique|inspect|proofread|"
    r"improve|tighten|shorten|condense|clarify|simplify|expand|elaborate|polish|"
    r"replace|remove|delete|insert|add|append|prepend|convert|translate|restructure|reorganize|"
    r"reorder|reword|trim|cut|strengthen|soften|make|turn|set|apply|" + _FORMATTING_VERBS
)

_COMMAND_AFTER_ANALYSIS_RE = re.compile(
    r"(?:,|;|\.|\?|!|--|\u2014|\band(?:\s+then)?\b|\bthen\b|\balso\b|\bbut\b|\binstead\b)\s*"
    r"(?:(?:and\s+)?then\s+|also\s+)?"
    r"(?:please|kindly|just|now|can you|could you|would you)?\s*"
    r"(?:" + _COMMAND_VERBS + r")\b",
    re.IGNORECASE,
)

_BOUNDARY_EDIT_RE = re.compile(
    r"(?:[.;:!?]|\bthen\b)\s*"
    r"(?:(?:please|kindly|just|now|can you|could you|would you)\s+)?"
    r"(?:" + _COMMAND_VERBS + r")\b",
    re.IGNORECASE,
)

_CLAUSE_EDIT_RE = re.compile(
    r"(?:,\s*(?:(?:then|please|kindly|now|just)\s+)?|\band\s+(?:(?:then|please|kindly|now|just)\s+)?)"
    r"(?:" + _UNAMBIGUOUS_COMMAND_VERBS + r")\b"
    r"|(?:,\s*|\band\s+)(?:then|please|kindly|now|just)\s+(?:" + _COMMAND_VERBS + r")\b",
    re.IGNORECASE,
)

_MAKE_CHANGE_RE = re.compile(
    r"\bmake\s+(?:this|it|that|them|the\s+[\w'-]+|my\s+[\w'-]+|our\s+[\w'-]+|your\s+[\w'-]+)\b"
    r".{0,80}?\b(?:more|less|clearer|shorter|longer|formal|professional|concise|simpler|"
    r"stronger|better|polished|organized|professional-looking)\b",
    re.IGNORECASE,
)

_NEEDS_CHANGE_RE = re.compile(
    r"\b(?:needs? to be|should be|must be|has to be)\b.{0,60}\b(?:shorter|longer|clearer|"
    r"more formal|more concise|more professional|more professional-looking|simpler|stronger|less formal|less wordy|"
    r"rewritten|edited|fixed|improved|rephrased|prepared|formatted|polished|organized|professional|"
    r"professional(?:ly)?)\b",
    re.IGNORECASE,
)

_REVIEW_START_RE = re.compile(r"^(?:review|audit|check|critique|inspect|proofread)\b", re.IGNORECASE)
_OPINION_REQUEST_RE = re.compile(
    r"\b(?:tell me what you think|what do you think|give me your (?:opinion|thoughts)|"
    r"your (?:opinion|thoughts) on|tell me your (?:opinion|thoughts))\b",
    re.IGNORECASE,
)
_EXPLICIT_EDIT_RE = re.compile(
    r"\b(?:fix|rewrite|edit|update|make|change|add|remove|delete|insert|replace|format|reformat|"
    r"correct|tighten|shorten|clarify|improve|polish|translate|restructure|prepare|set|apply|"
    + _FORMATTING_VERBS
    + r")\b",
    re.IGNORECASE,
)


def _is_command_like(text: str) -> bool:
    return bool(
        _EDIT_VERB_START_RE.match(text)
        or _EDIT_GERUND_START_RE.match(text)
        or _NEEDS_CHANGE_RE.search(text)
        or _MAKE_CHANGE_RE.search(text)
        or _BOUNDARY_EDIT_RE.search(text)
        or _CLAUSE_EDIT_RE.search(text)
    )


def detect_edit_intent(text: str) -> bool:
    """Return True when a freeform message reads like a command to modify the document.

    Imperative and politely prefixed commands take the edit path. Questions and
    explanatory statements stay conversational unless a later sentence/clause is an
    explicit edit command. Bare noun uses ("literature review", "the check") do not
    trigger edits; they must be imperative or appear after a command boundary.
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
            return _is_command_like(follow_up)
        return False

    if (
        _REVIEW_START_RE.match(core)
        and _OPINION_REQUEST_RE.search(core)
        and not _EXPLICIT_EDIT_RE.search(core)
    ):
        return False

    if _EDIT_VERB_START_RE.match(core) or _EDIT_GERUND_START_RE.match(core):
        return True
    if _QUESTION_OR_ANALYSIS_START_RE.match(core):
        # "What is wrong with this sentence? Fix it." is still an edit command.
        return bool(_COMMAND_AFTER_ANALYSIS_RE.search(core))
    if _NEEDS_CHANGE_RE.search(core) or _MAKE_CHANGE_RE.search(core):
        return True
    return bool(_BOUNDARY_EDIT_RE.search(core) or _CLAUSE_EDIT_RE.search(core))
