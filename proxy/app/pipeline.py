from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from typing import Any, Literal

from .config import Settings
from .context import PreparedContext, prepare_context
from .grounding import validate_grounding
from .intent import detect_edit_intent
from .models import AssistantRequest, ContextPayload, ProposalEnvelope
from .prompts import build_editor_messages, build_repair_messages
from .protocol import (
    ProposalFormatError,
    ProposalStreamSplitter,
    finalize_envelope,
    parse_envelope,
)
from .provider import (
    FinishUpdate,
    ProviderClient,
    ProviderError,
    TextDelta,
    UsageUpdate,
)
from .trace import RequestTrace

logger = logging.getLogger("word_assist.pipeline")

StreamEvent = tuple[str, dict[str, Any]]
GenerationKind = Literal["edit", "chat"]

_NO_EDIT_WARNING = "The model did not return a grounded edit proposal, so nothing was changed."
_INVALID_PROPOSAL_WARNING = (
    "The model's suggestion could not be validated, so nothing was changed. Try rephrasing the request."
)
_OUTPUT_TRUNCATED_WARNING = (
    "The model reached its output token limit before returning a usable suggestion. "
    "Increase API_MAX_TOKENS (for example 16384 for reasoning models) or ask for fewer edits at a time "
    "(at most 24 suggestions are returned per reply)."
)
_RETRY_OUTPUT_BUDGET_MIN = 16_384


def _retry_output_budget(settings: Settings) -> int:
    return max(settings.max_tokens, _RETRY_OUTPUT_BUDGET_MIN)


def _is_length_finish(finish_reason: str | None) -> bool:
    return (finish_reason or "").strip().lower() in {"length", "max_tokens"}


def _merge_usage(usage: dict[str, int | None], event: UsageUpdate) -> None:
    if event.input_tokens is not None:
        usage["input_tokens"] = event.input_tokens
    if event.output_tokens is not None:
        usage["output_tokens"] = event.output_tokens


async def _attempt_repair(
    client: ProviderClient,
    prepared: PreparedContext,
    draft: str,
    validation_error: str,
    context: ContextPayload,
    session_id: str,
    user_request: str = "",
    original_payload: str = "",
    *,
    max_tokens: int | None = None,
) -> tuple[ProposalEnvelope | None, str | None]:
    system, messages = build_repair_messages(prepared, draft, validation_error, user_request, original_payload)
    repair_finish_reason: str | None = None
    try:
        raw, repair_finish_reason = await client.complete_with_finish(
            system, messages, session_id, max_tokens=max_tokens
        )
        if _is_length_finish(repair_finish_reason):
            retry_budget = max(max_tokens or 0, _RETRY_OUTPUT_BUDGET_MIN)
            if retry_budget > (max_tokens or 0):
                logger.warning(
                    "repair response hit output limit (finish=%s); retrying with max_tokens=%s",
                    repair_finish_reason,
                    retry_budget,
                )
                raw, repair_finish_reason = await client.complete_with_finish(
                    system, messages, session_id, max_tokens=retry_budget
                )
        repaired = parse_envelope(raw)
        grounding_errors = validate_grounding(repaired, context, user_request)
        if grounding_errors:
            raise ProposalFormatError(
                "Grounding validation failed: " + "; ".join(grounding_errors[:5])
            )
        return repaired, None
    except ProposalFormatError as exc:
        message = str(exc)
        if _is_length_finish(repair_finish_reason):
            message = f"{message} (repair response hit the output token limit)"
        logger.warning("repair output still failed validation: %s", message)
        return None, message
    except ProviderError as exc:
        logger.warning("repair call failed: code=%s status=%s", exc.code, exc.status)
        return None, exc.message


async def run_assistant_stream(
    client: ProviderClient,
    settings: Settings,
    request: AssistantRequest,
    generation_kind: GenerationKind,
    request_id: str,
) -> AsyncIterator[StreamEvent]:
    """Yield (event_name, data) pairs for one /v1/edit or /v1/chat call."""
    started = time.perf_counter()
    user_request = request.messages[-1].content
    quick_action = request.quick_action or ""
    query = f"{user_request}\n{quick_action}".strip()
    edit_required = generation_kind == "edit" or detect_edit_intent(user_request)
    prepared = prepare_context(
        request.context,
        query,
        settings.max_context_chars,
        settings.context_window_tokens,
        tokenizer_encoding=settings.tokenizer_encoding,
        model=settings.model,
    )
    trace = RequestTrace(
        request_id=request_id,
        kind=generation_kind,
        provider=client.provider,
        model=client.model,
        protocol=client.protocol,
        edit_required=edit_required,
        secrets=(client.state.api_key,),
    )
    trace.set_context(prepared.meta)
    system, messages = build_editor_messages(
        request,
        prepared,
        "edit" if edit_required else "chat",
        settings.max_history_chars,
    )

    yield (
        "meta",
        {
            "request_id": request_id,
            "model": client.model,
            "protocol": client.protocol,
            "provider": client.provider,
            "session_id": request.session_id,
            "edit_required": edit_required,
            "context": prepared.meta,
        },
    )

    splitter = ProposalStreamSplitter()
    draft_parts: list[str] = []
    usage: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
    finish_reason: str | None = None
    upstream_text_received = False
    proposal_count = 0
    repaired = False
    warning_codes: list[str] = []
    draft = ""
    json_text: str | None = None
    max_tokens_override: int | None = None

    for stream_attempt in range(2):
        splitter = ProposalStreamSplitter()
        draft_parts = []
        finish_reason = None
        upstream_text_received = False
        try:
            async for event in client.stream_chat(
                system,
                messages,
                request.session_id,
                max_tokens_override=max_tokens_override,
            ):
                if isinstance(event, TextDelta):
                    upstream_text_received = True
                    for piece in splitter.feed(event.text):
                        if piece:
                            draft_parts.append(piece)
                            yield ("delta", {"text": piece})
                elif isinstance(event, UsageUpdate):
                    _merge_usage(usage, event)
                elif isinstance(event, FinishUpdate):
                    if event.reason:
                        finish_reason = event.reason
        except ProviderError as exc:
            logger.warning(
                "request_id=%s kind=%s upstream failure code=%s status=%s retryable=%s",
                request_id, generation_kind, exc.code, exc.status, exc.retryable,
            )
            trace.update(
                error={"code": exc.code, "message": exc.message, "status": exc.status},
                completed=False,
                finish_reason=finish_reason,
            )
            trace.emit()
            yield ("error", exc.to_public())
            return

        remaining_prose, json_text = splitter.finish()
        if remaining_prose:
            draft_parts.append(remaining_prose)
            yield ("delta", {"text": remaining_prose})
        draft = "".join(draft_parts)

        if _is_length_finish(finish_reason) and not draft and stream_attempt == 0:
            retry_budget = _retry_output_budget(settings)
            if retry_budget > settings.max_tokens:
                logger.warning(
                    "request_id=%s model hit output limit during hidden reasoning with no visible text; "
                    "retrying with max_tokens=%s (configured %s)",
                    request_id,
                    retry_budget,
                    settings.max_tokens,
                )
                yield (
                    "status",
                    {"message": "The model reached its output limit while reasoning; retrying with a larger budget…"},
                )
                max_tokens_override = retry_budget
                continue
        break

    saw_marker = json_text is not None
    envelope: ProposalEnvelope | None = None
    validation_error: str | None = None

    if saw_marker:
        try:
            envelope = parse_envelope(json_text or "")
        except ProposalFormatError as exc:
            validation_error = str(exc)
            logger.warning("request_id=%s initial proposal payload invalid: %s", request_id, exc)
        else:
            grounding_errors = validate_grounding(envelope, request.context, user_request)
            if grounding_errors:
                validation_error = "Grounding validation failed: " + "; ".join(grounding_errors[:5])
                logger.warning(
                    "request_id=%s initial proposal failed grounding: %s",
                    request_id,
                    "; ".join(grounding_errors[:5]),
                )
                envelope = None

    records, dropped_count = finalize_envelope(envelope, request_id) if envelope is not None else ([], 0)
    trace.update(
        initial_json_received=saw_marker,
        initial_validation_error=validation_error,
    )

    needs_repair = validation_error is not None or (edit_required and not records)
    if not saw_marker and edit_required:
        validation_error = validation_error or (
            "The response did not include the required <<<EDIT_PROPOSALS>>> delimiter and JSON object. "
            "The writer asked for a document change, so prose alone is not sufficient."
        )
        needs_repair = True

    repair_failed = False
    if needs_repair:
        yield (
            "status",
            {"message": "Repairing proposal format…" if saw_marker else "Structuring edit proposal…"},
        )
        repair_error = validation_error or (
            "The JSON object contained no usable edit proposals; at least one grounded proposal is required."
        )
        trace.update(repair_attempted=True, repair_validation_error=repair_error)
        repair_max_tokens = (
            _retry_output_budget(settings) if _is_length_finish(finish_reason) else None
        )
        repaired_envelope, failure = await _attempt_repair(
            client,
            prepared,
            draft,
            repair_error,
            request.context,
            request.session_id,
            user_request,
            json_text or "",
            max_tokens=repair_max_tokens,
        )
        if repaired_envelope is not None:
            envelope = repaired_envelope
            repaired = True
            records, dropped_count = finalize_envelope(envelope, request_id)
        else:
            repair_failed = True
            records = []
            envelope = None
            if saw_marker:
                message = _INVALID_PROPOSAL_WARNING
                code = "invalid_proposal"
            else:
                message = (
                    "The edit suggestion could not be structured safely, so nothing was changed. "
                    "Try a narrower selection or rephrase the request."
                )
                code = "no_edit_proposal"
            logger.warning("request_id=%s repair unsuccessful: %s", request_id, failure)
            trace.update(repaired=False, repair_failed=True, repair_failure=failure)
            warning_codes.append(code)
            yield ("warning", {"code": code, "message": message})

    if edit_required and not records and not repair_failed:
        warning_codes.append("no_edit_proposal")
        yield ("warning", {"code": "no_edit_proposal", "message": _NO_EDIT_WARNING})

    summary = envelope.summary if envelope is not None else ""
    trace.set_proposals(records)
    for record in records:
        proposal_count += 1
        yield ("proposal", record.model_dump(mode="json"))

    if _is_length_finish(finish_reason) and "output_truncated" not in warning_codes:
        warning_codes.append("output_truncated")
        yield ("warning", {"code": "output_truncated", "message": _OUTPUT_TRUNCATED_WARNING})
    elif not upstream_text_received and not records:
        warning_codes.append("empty_response")
        yield (
            "warning",
            {"code": "empty_response", "message": "The model returned an empty response. No changes were made."},
        )

    public_usage = usage if any(value is not None for value in usage.values()) else None
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    trace.update(
        completed=True,
        repaired=repaired,
        repair_failed=repair_failed,
        dropped_proposals=dropped_count,
        proposal_total=proposal_count,
        finish_reason=finish_reason or "stop",
        warning_codes=warning_codes,
        usage=public_usage,
    )
    trace.emit()
    logger.info(
        "request_id=%s kind=%s model=%s protocol=%s completed in %sms proposals=%s repaired=%s "
        "finish=%s context_chars=%s chunks=%s/%s truncated=%s",
        request_id,
        generation_kind,
        client.model,
        client.protocol,
        elapsed_ms,
        proposal_count,
        repaired,
        finish_reason,
        prepared.meta.get("included_chars"),
        prepared.meta.get("chunks_used"),
        prepared.meta.get("chunks_total"),
        prepared.meta.get("truncated"),
    )
    yield (
        "done",
        {
            "finish_reason": finish_reason or "stop",
            "summary": summary,
            "usage": public_usage,
            "proposals_count": proposal_count,
            "repaired": repaired,
            "dropped_proposals": dropped_count,
        },
    )
