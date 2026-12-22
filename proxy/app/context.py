from __future__ import annotations

import html
import re
from collections import Counter
from dataclasses import dataclass

from .models import ContextPayload, DocumentChunk

_TRUNCATION_MARKER = "\n…[truncated]…"
_TOKEN_RE = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*", re.UNICODE)
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "could",
        "did", "do", "does", "for", "from", "had", "has", "have", "he", "her", "his",
        "how", "i", "if", "in", "into", "is", "it", "its", "me", "my", "of", "on", "or",
        "our", "please", "she", "should", "so", "that", "the", "their", "them", "then",
        "there", "these", "they", "this", "those", "to", "us", "was", "we", "were",
        "what", "when", "where", "which", "who", "why", "will", "with", "would", "you",
        "your",
    }
)


@dataclass(frozen=True)
class PreparedContext:
    text: str
    meta: dict[str, object]


_MARKUP_TAG_RE = re.compile(r"<!--[\s\S]*?-->|</?[A-Za-z][A-Za-z0-9:_-]*(?:[^<>\n]*)?>")


def _escape(text: str) -> str:
    """Neutralize XML/HTML-like tags without altering ordinary prose characters.

    Document prose commonly contains ampersands and inequalities ("R&D", "p < 0.05",
    "x > y"). Escaping those as HTML entities changes the text the model reads and
    breaks verbatim grounding. Only tag-shaped spans that could be mistaken for the
    context wrapper are escaped.
    """
    def escape_tag(match: re.Match[str]) -> str:
        return (
            match.group(0)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    return _MARKUP_TAG_RE.sub(escape_tag, text)


def _escape_attr(text: str) -> str:
    return html.escape(text, quote=True)


def _fit_escaped(text: str, limit: int) -> tuple[str, bool]:
    """Escape text so its rendered length is <= limit, marking truncation."""
    if limit <= 0:
        return "", bool(text)
    escaped = _escape(text)
    if len(escaped) <= limit:
        return escaped, False
    if limit <= len(_TRUNCATION_MARKER) + 8:
        return "", True
    lo, hi = 0, len(text)
    target = limit - len(_TRUNCATION_MARKER)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(_escape(text[:mid])) <= target:
            lo = mid
        else:
            hi = mid - 1
    if lo == 0:
        return _TRUNCATION_MARKER.strip(), True
    return _escape(text[:lo]) + _TRUNCATION_MARKER, True


def _terms(text: str) -> list[str]:
    tokens = [token.lower() for token in _TOKEN_RE.findall(text)]
    return [token for token in tokens if len(token) > 1 and token not in _STOPWORDS]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip().lower()


def _is_wide_char(char: str) -> bool:
    code = ord(char)
    return (
        0x1100 <= code <= 0x11FF
        or 0x2E80 <= code <= 0xA4CF
        or 0xAC00 <= code <= 0xD7AF
        or 0xF900 <= code <= 0xFAFF
        or 0xFE30 <= code <= 0xFE4F
        or 0xFF00 <= code <= 0xFF60
        or 0xFFE0 <= code <= 0xFFE6
        or 0x20000 <= code <= 0x3FFFD
    )


def estimate_tokens(text: str) -> int:
    """Conservative mixed-script estimate: wide/CJK chars ~1 token, other chars ~4/token."""
    wide = sum(1 for char in text if _is_wide_char(char))
    narrow = len(text) - wide
    return wide + (narrow + 3) // 4


def _metadata_line(context: ContextPayload, title: str) -> str:
    attrs = {
        "scope": context.scope,
        "title": title,
        "total_paragraphs": str(context.total_paragraphs),
        "total_chars": str(context.total_chars),
        "selection_chars": str(context.selection_chars),
        "fallback": context.context_fallback,
    }
    rendered = " ".join(f'{key}="{_escape_attr(value)}"' for key, value in attrs.items())
    return f"<document_metadata {rendered} />"


def _render_paragraph_section(tag: str, paragraphs: list[str]) -> str:
    if not paragraphs:
        return f"<{tag} />"
    inner = "\n".join(f"<paragraph>{paragraph}</paragraph>" for paragraph in paragraphs)
    return f"<{tag}>\n{inner}\n</{tag}>"


def _document_title(context: ContextPayload) -> str:
    title = context.document_title.strip()
    return title or "Untitled document"


def _prepare_context_once(context: ContextPayload, query: str, max_chars: int) -> PreparedContext:
    if context.scope == "full_document":
        return _prepare_full_document(context, _terms(query), max_chars)
    return _prepare_targeted_context(context, max_chars)


def prepare_context(
    context: ContextPayload,
    query: str,
    max_chars: int,
    max_tokens: int = 0,
) -> PreparedContext:
    prepared = _prepare_context_once(context, query, max_chars)
    if max_tokens <= 0:
        return prepared

    budget = int(max_tokens)
    effective_chars = max_chars
    attempts = 0
    while prepared.meta.get("estimated_tokens", 0) > budget and attempts < 8:
        attempts += 1
        estimated = max(1, int(prepared.meta.get("estimated_tokens", 1)))
        ratio = budget / estimated
        new_chars = max(200, int(effective_chars * ratio * 0.85))
        if new_chars >= effective_chars:
            new_chars = max(200, effective_chars - max(100, effective_chars // 5))
        if new_chars == effective_chars:
            break
        effective_chars = new_chars
        prepared = _prepare_context_once(context, query, effective_chars)

    meta = dict(prepared.meta)
    meta["max_context_chars"] = max_chars
    meta["max_context_tokens"] = budget
    if effective_chars < max_chars:
        meta["truncated"] = True
    if prepared.meta.get("estimated_tokens", 0) > budget:
        meta["truncated"] = True
    return PreparedContext(text=prepared.text, meta=meta)


def _prepare_targeted_context(context: ContextPayload, max_chars: int) -> PreparedContext:
    title = _document_title(context)
    header = f'<document_context scope="{context.scope}">\n{_metadata_line(context, title)}'
    footer = "</document_context>"

    fallback_cursor = context.context_fallback == "cursor_paragraph"
    if context.selection:
        target_kind = "cursor_paragraph" if fallback_cursor else "selection"
        target_text = context.selection
    elif context.cursor_paragraph:
        target_kind = "cursor_paragraph"
        target_text = context.cursor_paragraph
    else:
        target_kind = "none"
        target_text = ""

    target_open = f'<editable_target kind="{target_kind}" fallback="true">' if fallback_cursor else f'<editable_target kind="{target_kind}">'
    target_close = "</editable_target>"

    skeleton_len = len(header) + len(footer) + len(target_open) + len(target_close) + 8
    available = max(0, max_chars - skeleton_len)

    surrounding = context.scope == "surrounding"
    has_neighbors = surrounding and bool(context.preceding_paragraphs or context.following_paragraphs)
    reserve = min(9_000, available // 2) if has_neighbors else 0
    selection_limit = max(0, available - reserve)

    if target_kind == "none":
        escaped_target, target_truncated = "", False
    else:
        escaped_target, target_truncated = _fit_escaped(target_text, selection_limit)

    pre_included: list[str] = []
    fol_included: list[str] = []
    neighbors_truncated = False

    if surrounding:
        current_len = skeleton_len + len(escaped_target)
        remaining = max(0, max_chars - current_len - 160)
        preceding = list(reversed(context.preceding_paragraphs))
        following = list(context.following_paragraphs)

        pre_budget = remaining // 2 if preceding and following else remaining
        for paragraph in preceding:
            escaped = _escape(paragraph)
            cost = len("<paragraph></paragraph>\n") + len(escaped)
            if cost <= pre_budget:
                pre_included.append(escaped)
                pre_budget -= cost
                remaining -= cost
            else:
                neighbors_truncated = True
        pre_included.reverse()

        for paragraph in following:
            escaped = _escape(paragraph)
            cost = len("<paragraph></paragraph>\n") + len(escaped)
            if cost <= remaining:
                fol_included.append(escaped)
                remaining -= cost
            else:
                neighbors_truncated = True

    def assemble() -> str:
        lines: list[str] = [header]
        if target_kind == "none":
            lines.append('<editable_target kind="none" />')
        else:
            lines.extend([target_open, escaped_target, target_close])
        if surrounding:
            lines.append(_render_paragraph_section("preceding_paragraphs", pre_included))
            lines.append(_render_paragraph_section("following_paragraphs", fol_included))
        lines.append(footer)
        return "\n".join(lines)

    rendered = assemble()

    # Defensive guard for unusually small budgets: trim the target, then neighbors.
    if len(rendered) > max_chars and target_kind != "none":
        overflow = len(rendered) - max_chars
        escaped_target, extra_truncated = _fit_escaped(target_text, max(0, len(escaped_target) - overflow - 32))
        target_truncated = target_truncated or extra_truncated
        rendered = assemble()
    while len(rendered) > max_chars and (pre_included or fol_included):
        if fol_included:
            fol_included.pop()
        else:
            pre_included.pop(0)
        neighbors_truncated = True
        rendered = assemble()
    if len(rendered) > max_chars:
        escaped_target = ""
        target_truncated = bool(target_text)
        rendered = assemble()

    truncated = bool(context.truncated or target_truncated or neighbors_truncated)
    meta: dict[str, object] = {
        "scope": context.scope,
        "fallback": context.context_fallback,
        "target_kind": target_kind,
        "included_chars": len(rendered),
        "estimated_tokens": estimate_tokens(rendered),
        "max_context_chars": max_chars,
        "truncated": truncated,
        "selection_chars": len(target_text),
        "document_chars": context.total_chars,
        "document_paragraphs": context.total_paragraphs,
        "chunks_total": len(context.chunks),
        "chunks_used": 0,
        "outline_entries": len(context.outline),
        "surrounding_paragraphs_used": len(pre_included) + len(fol_included),
    }
    return PreparedContext(text=rendered, meta=meta)


def _render_chunk(chunk: DocumentChunk) -> str:
    attrs = f'id="{_escape_attr(chunk.id)}" paragraphs="{chunk.paragraph_start}-{chunk.paragraph_end}"'
    return f"<chunk {attrs}>\n{_escape(chunk.text)}\n</chunk>"


def _score_chunk(
    chunk: DocumentChunk,
    context: ContextPayload,
    query_terms: list[str],
    index: int,
    total: int,
) -> float:
    lowered = chunk.text.lower()
    token_counts = Counter(_terms(chunk.text))
    score = 0.0
    for term in set(query_terms):
        if term in token_counts:
            score += 1.0 + min(token_counts[term], 3) * 0.1
        elif term in lowered:
            score += 0.35

    normalized_chunk = _normalize(chunk.text)
    if context.selection and len(context.selection.strip()) >= 12:
        selection_key = _normalize(context.selection[:4_000])
        if selection_key and selection_key in normalized_chunk:
            score += 6.0
    if context.cursor_paragraph and len(context.cursor_paragraph.strip()) >= 12:
        cursor_key = _normalize(context.cursor_paragraph[:4_000])
        if cursor_key and cursor_key in normalized_chunk:
            score += 3.0
    if index == 0 or index == total - 1:
        score += 0.75
    return score


def _prepare_full_document(context: ContextPayload, query_terms: list[str], max_chars: int) -> PreparedContext:
    title = _document_title(context)
    header = f'<document_context scope="full_document">\n{_metadata_line(context, title)}'
    footer = "</document_context>"
    chunks = context.chunks
    truncated = bool(context.truncated)

    selection_limit = min(24_000, max(0, max_chars // 4)) if context.selection else 0
    cursor_limit = min(4_000, max(0, max_chars // 10)) if context.cursor_paragraph else 0

    escaped_selection = ""
    if context.selection:
        escaped_selection, was_truncated = _fit_escaped(context.selection, selection_limit)
        truncated = truncated or was_truncated

    escaped_cursor = ""
    if context.cursor_paragraph:
        escaped_cursor, was_truncated = _fit_escaped(context.cursor_paragraph, cursor_limit)
        truncated = truncated or was_truncated

    optional_lines: list[str] = []
    if escaped_selection:
        optional_lines.extend(["<selection>", escaped_selection, "</selection>"])
    if escaped_cursor:
        optional_lines.extend(["<cursor_paragraph>", escaped_cursor, "</cursor_paragraph>"])

    fixed_without_outline = len(header) + len(footer) + sum(len(line) + 1 for line in optional_lines) + 16

    outline_lines: list[str] = []
    outline_truncated = False
    outline_cap = min(24_000, max(1_000, (max_chars - fixed_without_outline) // 4))
    if context.outline:
        outline_budget = outline_cap - len("<document_outline>\n\n</document_outline>")
        for entry in context.outline:
            line = (
                f'<outline_entry index="{entry.index}" level="{entry.level}">'
                f"{_escape(entry.text)}</outline_entry>"
            )
            cost = len(line) + 1
            if cost <= outline_budget:
                outline_lines.append(line)
                outline_budget -= cost
            else:
                outline_truncated = True
                break
    truncated = truncated or outline_truncated

    outline_section = (
        "\n".join(["<document_outline>", *outline_lines, "</document_outline>"])
        if outline_lines
        else "<document_outline />"
    )
    prefix_without_chunks = "\n".join([header, *optional_lines, outline_section])
    # Reserve enough for the wrapper and a generous digit count.
    chunk_wrapper_reserve = 192
    chunks_budget = max(0, max_chars - len(prefix_without_chunks) - len(footer) - 2 - chunk_wrapper_reserve)

    scores = [0.0] * len(chunks)
    rendered_chunks: dict[int, str] = {}
    chunks_cut = False
    if chunks and chunks_budget > 0:
        scores = [
            _score_chunk(chunk, context, query_terms, index, len(chunks))
            for index, chunk in enumerate(chunks)
        ]
        order = sorted(range(len(chunks)), key=lambda idx: (-scores[idx], idx))
        remaining = chunks_budget
        for index in order:
            rendered = _render_chunk(chunks[index])
            cost = len(rendered) + 1
            if cost <= remaining:
                rendered_chunks[index] = rendered
                remaining -= cost
                continue
            if not rendered_chunks and remaining > 240:
                inner_limit = remaining - len("<chunk >\n\n</chunk>") - 96
                escaped_text, _ = _fit_escaped(chunks[index].text, max(0, inner_limit))
                if escaped_text:
                    attrs = (
                        f'id="{_escape_attr(chunks[index].id)}" '
                        f'paragraphs="{chunks[index].paragraph_start}-{chunks[index].paragraph_end}" '
                        f'truncated="true"'
                    )
                    rendered_chunks[index] = f"<chunk {attrs}>\n{escaped_text}\n</chunk>"
                    chunks_cut = True
                    truncated = True
                    break

    if len(rendered_chunks) < len(chunks):
        chunks_cut = True

    def assemble() -> str:
        if rendered_chunks:
            wrapper = (
                f'<document_chunks selected="{len(rendered_chunks)}" total="{len(chunks)}" '
                f'truncated="{str(chunks_cut).lower()}">'
            )
            chunk_lines = [wrapper, *(rendered_chunks[i] for i in sorted(rendered_chunks)), "</document_chunks>"]
        elif chunks:
            chunk_lines = [f'<document_chunks selected="0" total="{len(chunks)}" truncated="true" />']
        else:
            chunk_lines = ['<document_chunks selected="0" total="0" truncated="false" />']
        return "\n".join([prefix_without_chunks, *chunk_lines, footer])

    rendered = assemble()
    while len(rendered) > max_chars and rendered_chunks:
        # Drop the lowest-scoring selected chunk until the rendered context fits.
        drop_index = min(rendered_chunks, key=lambda idx: (scores[idx], idx))
        del rendered_chunks[drop_index]
        chunks_cut = True
        truncated = True
        rendered = assemble()

    if chunks and len(rendered_chunks) < len(chunks):
        truncated = True

    meta: dict[str, object] = {
        "scope": "full_document",
        "fallback": context.context_fallback,
        "target_kind": "document",
        "included_chars": len(rendered),
        "estimated_tokens": estimate_tokens(rendered),
        "max_context_chars": max_chars,
        "truncated": truncated,
        "selection_chars": len(context.selection),
        "document_chars": context.total_chars,
        "document_paragraphs": context.total_paragraphs,
        "chunks_total": len(chunks),
        "chunks_used": len(rendered_chunks),
        "outline_entries": len(outline_lines),
        "outline_truncated": outline_truncated,
        "surrounding_paragraphs_used": 0,
    }
    return PreparedContext(text=rendered, meta=meta)
