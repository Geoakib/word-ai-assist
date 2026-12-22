from __future__ import annotations

import re

from .models import ContextPayload, ProposalEnvelope

_EMPTY_EXCERPT_INSERTIONS = frozenset({"insert_at_cursor", "insert_at_end"})
_GROUNDED_INSERTIONS = frozenset({"insert_before", "insert_after"})

_EXPLICIT_DOCUMENT_END_RE = re.compile(
    r"\b(?:at|to)\s+(?:the\s+)?(?:very\s+)?(?:end|bottom)\s+of\s+(?:the\s+)?(?:document|doc|file)\b"
    r"|\b(?:document|doc|file)\s+(?:end|bottom)\b"
    r"|\bappend\b[^.\n]{0,80}\b(?:to\s+)?(?:the\s+)?(?:document|doc|file)\b",
    re.IGNORECASE,
)

_AMBIGUOUS_END_RE = re.compile(
    r"\b(?:at|to)\s+(?:the\s+)?(?:very\s+)?(?:end|bottom)\b"
    r"|\bappend(?:ed|ing)?\b"
    r"|\bafter\s+the\s+(?:last|final)\s+(?:paragraph|sentence|section|line)\b",
    re.IGNORECASE,
)

_NARROW_END_RE = re.compile(
    r"\b(?:at|to)\s+(?:the\s+)?(?:very\s+)?(?:end|bottom)\s+of\s+"
    r"(?:this|that|the|my|our|your)?\s*(?:paragraph|sentence|line|selection|cell|row|table|list|bullet|section|chapter|heading|title|block|quote)\b"
    r"|\bappend(?:ed|ing)?\b[^.\n]{0,80}\b(?:to|into|in)\s+"
    r"(?:this|that|the|my|our|your)?\s*(?:paragraph|sentence|line|selection|cell|row|table|list|bullet|section|chapter|heading|title|block|quote)\b",
    re.IGNORECASE,
)

_CURSOR_REQUEST_RE = re.compile(
    r"\b(?:cursor|caret|at\s+this\s+point|right\s+here|insert\s+here|add\s+here|put\s+it\s+here|"
    r"at\s+this\s+location)\b",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _paragraph_units(context: ContextPayload) -> set[str]:
    units: list[str] = []
    for text in (context.cursor_paragraph, *context.preceding_paragraphs, *context.following_paragraphs):
        if text and text.strip():
            units.append(text)
    for chunk in context.chunks:
        for paragraph in re.split(r"\n{2,}", chunk.text):
            if paragraph.strip():
                units.append(paragraph)
    normalized = (_norm(unit) for unit in units)
    return {unit for unit in normalized if unit}


def _table_cell_units(context: ContextPayload) -> set[str]:
    cells = (
        cell
        for table in context.tables
        for row in table.rows
        for cell in row
        if cell and cell.strip()
    )
    normalized = (_norm(cell) for cell in cells)
    return {cell for cell in normalized if cell}


def _requests_document_end(user_request: str) -> bool:
    """Return True only when the writer means the end of the document, not a paragraph."""
    if _EXPLICIT_DOCUMENT_END_RE.search(user_request):
        return True
    if _NARROW_END_RE.search(user_request):
        return False
    return bool(_AMBIGUOUS_END_RE.search(user_request))


def validate_grounding(
    envelope: ProposalEnvelope,
    context: ContextPayload,
    user_request: str = "",
) -> list[str]:
    """Validate proposal excerpts and insertion placement against the supplied context.

    Returns concise issues suitable for a repair prompt. An empty list means every
    proposal targets text that was actually supplied to the model, and insertion
    scopes are not being used as a shortcut to append unrelated content.
    """
    errors: list[str] = []
    selection_key = _norm(context.selection)
    paragraph_units = _paragraph_units(context)
    table_cell_units = _table_cell_units(context)
    has_content = bool(selection_key or paragraph_units or table_cell_units)

    for index, proposal in enumerate(envelope.proposals):
        prefix = f"proposals[{index}]"
        excerpt_key = _norm(proposal.original_excerpt)

        if proposal.target_scope in _EMPTY_EXCERPT_INSERTIONS:
            if proposal.target_scope == "insert_at_end":
                if has_content and not _requests_document_end(user_request):
                    errors.append(
                        f"{prefix}.target_scope: 'insert_at_end' is only valid for an empty document or an "
                        "explicit request to add at the end of the document; for a paragraph or selected text, "
                        "use 'insert_after' or 'insert_before' with that text as original_excerpt"
                    )
            elif selection_key and not _CURSOR_REQUEST_RE.search(user_request):
                errors.append(
                    f"{prefix}.target_scope: 'insert_at_cursor' is only valid when no selection exists or the "
                    "writer explicitly asks to insert at the cursor; use 'insert_after' or 'insert_before' "
                    "with the selected text as original_excerpt"
                )
            continue

        if proposal.target_scope in _GROUNDED_INSERTIONS:
            before_or_after = "insert before/after"
            if context.scope == "selection":
                if context.context_fallback == "cursor_paragraph":
                    if not selection_key or excerpt_key != selection_key:
                        errors.append(
                            f"{prefix}.original_excerpt: must match the cursor paragraph text exactly for "
                            f"'{proposal.target_scope}'"
                        )
                elif not selection_key or excerpt_key != selection_key:
                    errors.append(
                        f"{prefix}.original_excerpt: must match the selected text exactly for "
                        f"'{proposal.target_scope}'"
                    )
            elif not (
                (selection_key and excerpt_key == selection_key)
                or (excerpt_key and excerpt_key in paragraph_units)
            ):
                errors.append(
                    f"{prefix}.original_excerpt: to {before_or_after}, must match the selected text or a "
                    "verbatim full paragraph from the supplied document context"
                )
            continue

        if context.scope == "selection":
            if context.context_fallback == "cursor_paragraph":
                if proposal.target_scope != "paragraph":
                    errors.append(
                        f"{prefix}.target_scope: no selection is active; use 'paragraph' for the cursor paragraph"
                    )
                elif not selection_key or excerpt_key != selection_key:
                    errors.append(
                        f"{prefix}.original_excerpt: must match the cursor paragraph text exactly"
                    )
            else:
                if proposal.target_scope != "selection":
                    errors.append(
                        f"{prefix}.target_scope: selection scope only accepts 'selection' proposals"
                    )
                elif not selection_key or excerpt_key != selection_key:
                    errors.append(
                        f"{prefix}.original_excerpt: must match the selected text exactly"
                    )
            continue

        if proposal.target_scope == "selection":
            if not selection_key:
                errors.append(
                    f"{prefix}.target_scope: no selection is available; use 'paragraph' or 'document'"
                )
            elif excerpt_key != selection_key:
                errors.append(
                    f"{prefix}.original_excerpt: must match the selected text exactly for 'selection'"
                )
            continue

        if not excerpt_key or (
            excerpt_key not in paragraph_units and excerpt_key not in table_cell_units
        ):
            errors.append(
                f"{prefix}.original_excerpt: must be a verbatim full paragraph or one exact table cell "
                "from the supplied document context"
            )

    return errors
