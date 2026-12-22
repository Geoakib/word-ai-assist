from __future__ import annotations

import html
import importlib
import re
from collections import Counter
from dataclasses import dataclass

from .models import AuxiliaryBlock, ContextPayload, DocumentChunk, DocumentTable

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


def estimate_tokens(text: str, tokenizer_encoding: str = "", model: str = "") -> int:
    """Use optional tiktoken when configured; otherwise conservative mixed-script estimate."""
    encoder, _ = _resolve_tokenizer(tokenizer_encoding, model)
    if encoder is not None:
        try:
            if not text:
                return 0
            return len(encoder.encode(text, disallowed_special=()))
        except Exception:
            pass
    wide = sum(1 for char in text if _is_wide_char(char))
    narrow = len(text) - wide
    return wide + (narrow + 3) // 4


_TOKENIZER_CACHE: dict[str, object | None] = {}


def _resolve_tokenizer(tokenizer_encoding: str, model: str) -> tuple[object | None, str]:
    requested = (tokenizer_encoding or "").strip()
    if not requested or requested.lower() in {"0", "off", "none", "heuristic", "disabled"}:
        return None, "heuristic"
    key = f"{requested.lower()}|{model if requested.lower() == 'auto' else ''}"
    if key in _TOKENIZER_CACHE:
        encoder = _TOKENIZER_CACHE[key]
    else:
        encoder = None
        try:
            tiktoken = importlib.import_module("tiktoken")
        except Exception:
            tiktoken = None
        if tiktoken is not None:
            try:
                if requested.lower() == "auto":
                    try:
                        encoder = tiktoken.encoding_for_model(model)
                    except Exception:
                        encoder = tiktoken.get_encoding("o200k_base")
                else:
                    encoder = tiktoken.get_encoding(requested)
            except Exception:
                encoder = None
        _TOKENIZER_CACHE[key] = encoder
    if encoder is None:
        return None, "heuristic"
    name = str(getattr(encoder, "name", requested))
    return encoder, f"tiktoken:{name}"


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


def _normalize_table_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def _truncate_table_cell(text: str, limit: int | None) -> str:
    if limit is None or limit <= 0 or len(text) <= limit:
        return text
    marker = "…[truncated]…"
    if limit <= len(marker) + 4:
        return text[:limit]
    return text[: limit - len(marker)].rstrip() + marker


def _render_table(
    table: DocumentTable,
    rows: list[list[str]] | None = None,
    *,
    width: int | None = None,
    truncated: bool | None = None,
    cell_limit: int | None = None,
) -> str:
    source_rows = table.rows if rows is None else rows
    all_rows = [row for row in table.rows if row] if rows is None else [row for row in table.rows if row]
    rendered_rows = [row for row in source_rows if row]
    width = max((len(row) for row in all_rows), default=0) if width is None else width
    width = max(width, max((len(row) for row in rendered_rows), default=0))
    if width == 0:
        return ""

    def render_cell(raw: str) -> str:
        normalized = _normalize_table_cell(raw)
        if cell_limit is not None and len(normalized) > cell_limit:
            normalized = _truncate_table_cell(normalized, cell_limit)
        return _escape(normalized).replace("|", "\\|")

    lines = [
        "| " + " | ".join(f"Col {i + 1}" for i in range(width)) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for row in rendered_rows:
        cells = [render_cell(cell) for cell in row]
        cells.extend("" for _ in range(width - len(cells)))
        lines.append("| " + " | ".join(cells) + " |")

    total_rows = max(table.total_rows or 0, len(all_rows))
    total_columns = max(table.total_columns or 0, width)
    is_truncated = table.truncated if truncated is None else truncated
    if len(rendered_rows) < len(all_rows):
        is_truncated = True
    attrs = (
        f'id="{_escape_attr(table.id)}" rows="{len(rendered_rows)}" total_rows="{total_rows}" '
        f'columns="{width}" total_columns="{total_columns}" '
        f'truncated="{str(is_truncated).lower()}"'
    )
    return "\n".join([f"<table {attrs}>", *lines, "</table>"])


def _table_text(table: DocumentTable) -> str:
    return " ".join(cell for row in table.rows for cell in row if cell.strip())


def _score_table(
    table: DocumentTable,
    context: ContextPayload,
    query_terms: list[str],
) -> float:
    lowered = _table_text(table).lower()
    token_counts = Counter(_terms(lowered))
    score = 0.0
    for term in set(query_terms):
        if term in token_counts:
            score += 1.0 + min(token_counts[term], 3) * 0.1
        elif term in lowered:
            score += 0.35

    normalized_table = _normalize(_table_text(table))
    if context.selection and len(context.selection.strip()) >= 12:
        selection_key = _normalize(context.selection[:4_000])
        if selection_key and selection_key in normalized_table:
            score += 6.0
    if context.cursor_paragraph and len(context.cursor_paragraph.strip()) >= 12:
        cursor_key = _normalize(context.cursor_paragraph[:4_000])
        if cursor_key and cursor_key in normalized_table:
            score += 3.0
    return score


def _table_total_count(context: ContextPayload, usable_count: int) -> int:
    if context.scope == "full_document" and context.total_tables_in_document is not None:
        return max(context.total_tables_in_document, usable_count)
    return usable_count


def _fit_tables_section(
    tables: list[DocumentTable],
    context: ContextPayload,
    query_terms: list[str],
    budget: int,
) -> tuple[str, int, bool]:
    """Render tables as Markdown grids within budget; returns (section, used, truncated).

    Oversized tables are rendered partially (as many full rows as fit, then a
    cell-truncated first row) rather than dropped entirely.
    """
    usable_tables = [table for table in tables if table.rows]
    total_tables = _table_total_count(context, len(usable_tables))
    if not usable_tables or budget <= 0:
        return "", 0, bool(usable_tables) or total_tables > 0

    wrapper_reserve = 160
    remaining = max(0, budget - wrapper_reserve)
    scores = [_score_table(table, context, query_terms) for table in usable_tables]
    order = sorted(range(len(usable_tables)), key=lambda index: (-scores[index], index))
    table_widths = [
        max((len(row) for row in table.rows if row), default=0)
        for table in usable_tables
    ]
    rendered: dict[int, str] = {}
    partial_tables: set[int] = set()

    def assemble(selected: dict[int, str], truncated: bool) -> str:
        if selected:
            wrapper = (
                f'<document_tables selected="{len(selected)}" total="{total_tables}" '
                f'truncated="{str(truncated).lower()}">'
            )
            return "\n".join([wrapper, *(selected[i] for i in sorted(selected)), "</document_tables>"])
        return f'<document_tables selected="0" total="{total_tables}" truncated="true" />'

    for index in order:
        table = usable_tables[index]
        width = table_widths[index]
        candidate = _render_table(table, width=width)
        if not candidate:
            continue
        cost = len(candidate) + 1
        if cost <= remaining:
            rendered[index] = candidate
            remaining -= cost
            continue

        rows_all = [row for row in table.rows if row]
        if not rows_all or remaining <= 0:
            continue

        chosen: list[list[str]] = []
        for row in rows_all:
            trial = _render_table(table, [*chosen, row], width=width, truncated=True)
            if len(trial) + 1 > remaining:
                break
            chosen.append(row)
        if chosen:
            candidate = _render_table(table, chosen, width=width, truncated=True)
            if len(candidate) + 1 <= remaining:
                rendered[index] = candidate
                remaining -= len(candidate) + 1
                partial_tables.add(index)
                continue

        # Even the first full row is too large: render the first row with
        # progressively smaller per-cell text until it fits the remaining budget.
        first_row = rows_all[0]
        empty_row = [[""] * width]
        base_cost = len(_render_table(table, empty_row, width=width, truncated=True)) + 1
        if base_cost >= remaining:
            continue
        limit = max(8, (remaining - base_cost) // max(1, width) - 2)
        partial: str | None = None
        while limit >= 8:
            trial = _render_table(table, [first_row], width=width, truncated=True, cell_limit=limit)
            if len(trial) + 1 <= remaining:
                partial = trial
                break
            next_limit = int(limit * 0.75)
            if next_limit >= limit:
                break
            limit = max(8, next_limit)
        if partial is not None:
            rendered[index] = partial
            remaining -= len(partial) + 1
            partial_tables.add(index)

    truncated = (
        len(rendered) < len(usable_tables)
        or len(rendered) < total_tables
        or bool(partial_tables)
        or any(table.truncated for table in usable_tables)
    )
    section = assemble(rendered, truncated)
    if len(section) > budget:
        # Drop lowest-scoring tables until the section fits.
        while rendered:
            drop_index = min(rendered, key=lambda index: (scores[index], index))
            del rendered[drop_index]
            truncated = True
            section = assemble(rendered, truncated)
            if len(section) <= budget:
                break
    if len(section) > budget:
        return "", 0, bool(usable_tables) or total_tables > 0
    return section, len(rendered), truncated


def _render_auxiliary_block(block: AuxiliaryBlock) -> str:
    return (
        f'<auxiliary_block kind="{block.kind}" label="{_escape_attr(block.label)}" '
        f'truncated="{str(block.truncated).lower()}">{_escape(block.text)}</auxiliary_block>'
    )


def _score_auxiliary_block(
    block: AuxiliaryBlock,
    context: ContextPayload,
    query_terms: list[str],
) -> float:
    lowered = block.text.lower()
    token_counts = Counter(_terms(block.text))
    score = 0.0
    for term in set(query_terms):
        if term in token_counts:
            score += 1.0 + min(token_counts[term], 3) * 0.1
        elif term in lowered:
            score += 0.35
    normalized_block = _normalize(block.text)
    if normalized_block and context.selection:
        selection_key = _normalize(context.selection[:4_000])
        if selection_key and selection_key in normalized_block:
            score += 3.0
    if normalized_block and context.cursor_paragraph:
        cursor_key = _normalize(context.cursor_paragraph[:4_000])
        if cursor_key and cursor_key in normalized_block:
            score += 1.5
    return score


def _fit_auxiliary_section(
    blocks: list[AuxiliaryBlock],
    context: ContextPayload,
    query_terms: list[str],
    budget: int,
) -> tuple[str, int, bool]:
    usable = [block for block in blocks if block.text.strip()]
    if not usable or budget <= 0:
        return "", 0, bool(usable)

    wrapper_reserve = 160
    remaining = max(0, budget - wrapper_reserve)
    scores = [_score_auxiliary_block(block, context, query_terms) for block in usable]
    order = sorted(range(len(usable)), key=lambda index: (-scores[index], index))
    rendered: dict[int, str] = {}

    def assemble(selected: dict[int, str], truncated: bool) -> str:
        if selected:
            wrapper = (
                f'<document_auxiliary selected="{len(selected)}" total="{len(usable)}" '
                f'truncated="{str(truncated).lower()}">'
            )
            return "\n".join([wrapper, *(selected[i] for i in sorted(selected)), "</document_auxiliary>"])
        return f'<document_auxiliary selected="0" total="{len(usable)}" truncated="true" />'

    for index in order:
        candidate = _render_auxiliary_block(usable[index])
        cost = len(candidate) + 1
        if cost <= remaining:
            rendered[index] = candidate
            remaining -= cost

    truncated = len(rendered) < len(usable) or any(block.truncated for block in usable)
    section = assemble(rendered, truncated)
    while len(section) > budget and rendered:
        drop_index = min(rendered, key=lambda index: (scores[index], index))
        del rendered[drop_index]
        truncated = True
        section = assemble(rendered, truncated)
    if len(section) > budget:
        return "", 0, bool(usable)
    return section, len(rendered), truncated


def _document_title(context: ContextPayload) -> str:
    title = context.document_title.strip()
    return title or "Untitled document"


def _prepare_context_once(
    context: ContextPayload,
    query: str,
    max_chars: int,
    tokenizer_encoding: str = "",
    model: str = "",
) -> PreparedContext:
    if context.scope == "full_document":
        return _prepare_full_document(context, _terms(query), max_chars, tokenizer_encoding, model)
    return _prepare_targeted_context(context, _terms(query), max_chars, tokenizer_encoding, model)


def prepare_context(
    context: ContextPayload,
    query: str,
    max_chars: int,
    max_tokens: int = 0,
    tokenizer_encoding: str = "",
    model: str = "",
) -> PreparedContext:
    prepared = _prepare_context_once(context, query, max_chars, tokenizer_encoding, model)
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
        prepared = _prepare_context_once(context, query, effective_chars, tokenizer_encoding, model)

    meta = dict(prepared.meta)
    meta["max_context_chars"] = max_chars
    meta["max_context_tokens"] = budget
    if effective_chars < max_chars:
        meta["truncated"] = True
    if prepared.meta.get("estimated_tokens", 0) > budget:
        meta["truncated"] = True
    return PreparedContext(text=prepared.text, meta=meta)


def _prepare_targeted_context(
    context: ContextPayload,
    query_terms: list[str],
    max_chars: int,
    tokenizer_encoding: str = "",
    model: str = "",
) -> PreparedContext:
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

    table_section = ""
    tables_used = 0
    tables_truncated = False
    auxiliary_section = ""
    auxiliary_used = 0
    auxiliary_truncated = False

    def assemble() -> str:
        lines: list[str] = [header]
        if target_kind == "none":
            lines.append('<editable_target kind="none" />')
        else:
            lines.extend([target_open, escaped_target, target_close])
        if surrounding:
            lines.append(_render_paragraph_section("preceding_paragraphs", pre_included))
            lines.append(_render_paragraph_section("following_paragraphs", fol_included))
        if table_section:
            lines.append(table_section)
        if auxiliary_section:
            lines.append(auxiliary_section)
        lines.append(footer)
        return "\n".join(lines)

    rendered = assemble()
    if context.tables or context.auxiliary_blocks:
        remaining_budget = max(0, max_chars - len(rendered) - 1)
        if context.auxiliary_blocks:
            auxiliary_budget = (
                min(3_000, remaining_budget // 3) if context.tables else remaining_budget
            )
            if auxiliary_budget > 0:
                auxiliary_section, auxiliary_used, auxiliary_truncated = _fit_auxiliary_section(
                    context.auxiliary_blocks,
                    context,
                    query_terms,
                    auxiliary_budget,
                )
                rendered = assemble()
        if context.tables:
            remaining_budget = max(0, max_chars - len(rendered) - 1)
            if remaining_budget > 0:
                table_section, tables_used, tables_truncated = _fit_tables_section(
                    context.tables,
                    context,
                    query_terms,
                    remaining_budget,
                )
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
    if len(rendered) > max_chars and table_section:
        table_section = ""
        tables_used = 0
        tables_truncated = bool(context.tables)
        rendered = assemble()
    if len(rendered) > max_chars and auxiliary_section:
        auxiliary_section = ""
        auxiliary_used = 0
        auxiliary_truncated = bool(context.auxiliary_blocks)
        rendered = assemble()
    if len(rendered) > max_chars:
        escaped_target = ""
        target_truncated = bool(target_text)
        rendered = assemble()

    truncated = bool(
        context.truncated
        or target_truncated
        or neighbors_truncated
        or tables_truncated
        or auxiliary_truncated
    )
    meta: dict[str, object] = {
        "scope": context.scope,
        "fallback": context.context_fallback,
        "target_kind": target_kind,
        "included_chars": len(rendered),
        "estimated_tokens": estimate_tokens(rendered, tokenizer_encoding, model),
        "tokenizer": _resolve_tokenizer(tokenizer_encoding, model)[1],
        "max_context_chars": max_chars,
        "truncated": truncated,
        "selection_chars": len(target_text),
        "document_chars": context.total_chars,
        "document_paragraphs": context.total_paragraphs,
        "chunks_total": len(context.chunks),
        "chunks_used": 0,
        "outline_entries": len(context.outline),
        "surrounding_paragraphs_used": len(pre_included) + len(fol_included),
        "tables_total": len(context.tables),
        "tables_used": tables_used,
        "auxiliary_blocks_total": len(context.auxiliary_blocks),
        "auxiliary_blocks_used": auxiliary_used,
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


def _prepare_full_document(
    context: ContextPayload,
    query_terms: list[str],
    max_chars: int,
    tokenizer_encoding: str = "",
    model: str = "",
) -> PreparedContext:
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

    chunk_wrapper_reserve = 192
    base_prefix_without_tables = "\n".join([header, *optional_lines, outline_section])
    available_for_reference = max(
        0, max_chars - len(base_prefix_without_tables) - len(footer) - 2 - chunk_wrapper_reserve
    )
    auxiliary_section = ""
    auxiliary_used = 0
    auxiliary_truncated = False
    if context.auxiliary_blocks:
        auxiliary_budget = (
            min(4_000, max(0, available_for_reference // 4))
            if context.tables
            else min(4_000, available_for_reference)
        )
        if auxiliary_budget > 0:
            auxiliary_section, auxiliary_used, auxiliary_truncated = _fit_auxiliary_section(
                context.auxiliary_blocks,
                context,
                query_terms,
                auxiliary_budget,
            )
            if auxiliary_section:
                available_for_reference = max(0, available_for_reference - len(auxiliary_section) - 1)
    truncated = truncated or auxiliary_truncated

    table_budget = min(24_000, available_for_reference)
    tables_section = ""
    tables_used = 0
    tables_truncated = False
    if context.tables and table_budget > 160:
        tables_section, tables_used, tables_truncated = _fit_tables_section(
            context.tables,
            context,
            query_terms,
            table_budget,
        )
    truncated = truncated or tables_truncated

    prefix_lines = [header, *optional_lines]
    if auxiliary_section:
        prefix_lines.append(auxiliary_section)
    if tables_section:
        prefix_lines.append(tables_section)
    prefix_lines.append(outline_section)
    prefix_without_chunks = "\n".join(prefix_lines)
    # Reserve enough for the wrapper and a generous digit count.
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
        "estimated_tokens": estimate_tokens(rendered, tokenizer_encoding, model),
        "tokenizer": _resolve_tokenizer(tokenizer_encoding, model)[1],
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
        "tables_total": _table_total_count(context, len(context.tables)),
        "tables_used": tables_used,
        "auxiliary_blocks_total": len(context.auxiliary_blocks),
        "auxiliary_blocks_used": auxiliary_used,
    }
    return PreparedContext(text=rendered, meta=meta)
