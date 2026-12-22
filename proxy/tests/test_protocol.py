from __future__ import annotations

import json

import pytest

from app.models import MAX_PROPOSALS_PER_REPLY
from app.protocol import (
    ProposalFormatError,
    ProposalStreamSplitter,
    extract_json_object,
    finalize_envelope,
    parse_envelope,
)

from helpers import sample_envelope


def test_stream_splitter_handles_marker_split_across_chunks() -> None:
    envelope = sample_envelope()
    full = "Here is a tighter version.\n\n<<<EDIT_PROPOSALS>>>\n" + json.dumps(envelope)
    # Feed one character at a time so the marker is always split.
    splitter = ProposalStreamSplitter()
    prose_parts: list[str] = []
    for char in full:
        prose_parts.extend(splitter.feed(char))
    remaining, json_text = splitter.finish()
    prose_parts.append(remaining)

    assert "".join(prose_parts).strip() == "Here is a tighter version."
    assert "<<<EDIT_PROPOSALS>>>" not in "".join(prose_parts)
    assert json_text is not None
    parsed = parse_envelope(json_text)
    assert parsed.proposals[0].proposed_text == "The system is fast and responsive."


def test_stream_splitter_accepts_case_and_spacing_variant() -> None:
    splitter = ProposalStreamSplitter()
    pieces = splitter.feed("Some notes.\n<<< edit_proposals >>>\n" + json.dumps(sample_envelope()))
    remaining, json_text = splitter.finish()
    assert "".join(pieces + [remaining]).strip() == "Some notes."
    assert json_text is not None
    assert parse_envelope(json_text).summary == "Tightened one sentence."


def test_stream_splitter_without_marker_returns_all_prose_and_no_json() -> None:
    splitter = ProposalStreamSplitter()
    emitted = splitter.feed("This is a conversational answer with enough characters to flush the holdback buffer.")
    remaining, json_text = splitter.finish()
    assert "".join(emitted + [remaining]) == (
        "This is a conversational answer with enough characters to flush the holdback buffer."
    )
    assert json_text is None


def test_stream_splitter_delimiter_at_start_emits_no_prose() -> None:
    splitter = ProposalStreamSplitter()
    emitted = splitter.feed("<<<EDIT_PROPOSALS>>>" + json.dumps(sample_envelope()))
    remaining, json_text = splitter.finish()
    assert emitted == []
    assert remaining == ""
    assert json_text is not None


def test_extract_json_object_strips_code_fences_and_noise() -> None:
    raw = "```json\n" + json.dumps(sample_envelope()) + "\n```\ntrailing notes"
    extracted = extract_json_object(raw)
    assert json.loads(extracted)["summary"] == "Tightened one sentence."


@pytest.mark.parametrize("raw", ["", "   ", "not json at all", "{unterminated"])
def test_extract_json_object_rejects_missing_objects(raw: str) -> None:
    with pytest.raises(ProposalFormatError):
        extract_json_object(raw)


def test_parse_envelope_reports_schema_errors_without_leaking_excerpt() -> None:
    broken = sample_envelope()
    del broken["proposals"][0]["rationale"]
    with pytest.raises(ProposalFormatError) as exc_info:
        parse_envelope(json.dumps(broken))
    message = str(exc_info.value)
    assert "proposals.0.rationale" in message
    assert "The system is very fast" not in message


def test_parse_envelope_rejects_extra_fields_and_too_many_proposals() -> None:
    envelope = sample_envelope()
    envelope["proposals"][0]["unexpected"] = True
    with pytest.raises(ProposalFormatError):
        parse_envelope(json.dumps(envelope))

    too_many = sample_envelope()
    too_many["proposals"] = [
        {
            "target_scope": "paragraph",
            "original_excerpt": f"Paragraph {i}",
            "proposed_text": f"Revised paragraph {i}",
            "rationale": "Clarity",
            "mode_hint": "diff_preview",
        }
        for i in range(MAX_PROPOSALS_PER_REPLY + 1)
    ]
    with pytest.raises(ProposalFormatError):
        parse_envelope(json.dumps(too_many))


def test_parse_envelope_rejects_whitespace_only_excerpt_and_rationale() -> None:
    blank_excerpt = sample_envelope()
    blank_excerpt["proposals"][0]["original_excerpt"] = "   "
    with pytest.raises(ProposalFormatError):
        parse_envelope(json.dumps(blank_excerpt))

    blank_rationale = sample_envelope()
    blank_rationale["proposals"][0]["rationale"] = "\n\t"
    with pytest.raises(ProposalFormatError):
        parse_envelope(json.dumps(blank_rationale))


def test_parse_envelope_allows_empty_proposed_text_for_deletion() -> None:
    envelope = sample_envelope()
    envelope["proposals"][0]["proposed_text"] = ""
    parsed = parse_envelope(json.dumps(envelope))
    assert parsed.proposals[0].proposed_text == ""


def test_parse_envelope_accepts_insertion_scopes_with_empty_excerpt() -> None:
    envelope = {
        "summary": "Drafted a leave letter.",
        "proposals": [
            {
                "target_scope": "insert_at_end",
                "original_excerpt": "",
                "proposed_text": "Dear [Manager Name],\n\nI request two days of annual leave.\n\nSincerely,\n[Your Name]",
                "rationale": "Creates the requested draft in the empty document.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_at_cursor",
                "original_excerpt": "",
                "proposed_text": "P.S. Please confirm receipt.",
                "rationale": "Adds a closing note at the cursor.",
                "mode_hint": "diff_preview",
            },
        ],
    }
    parsed = parse_envelope(json.dumps(envelope))
    assert [proposal.target_scope for proposal in parsed.proposals] == ["insert_at_end", "insert_at_cursor"]
    assert parsed.proposals[0].original_excerpt == ""


def test_parse_envelope_accepts_grounded_positional_insertions() -> None:
    envelope = {
        "summary": "Added a sentence after the selection.",
        "proposals": [
            {
                "target_scope": "insert_after",
                "original_excerpt": "The results were good.",
                "proposed_text": " The improvement was consistent across all trials.",
                "rationale": "Adds the requested sentence right after the selected sentence.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_before",
                "original_excerpt": "The results were good.",
                "proposed_text": "Across all three trials, ",
                "rationale": "Adds context before the selected sentence.",
                "mode_hint": "diff_preview",
            },
        ],
    }
    parsed = parse_envelope(json.dumps(envelope))
    assert [proposal.target_scope for proposal in parsed.proposals] == ["insert_after", "insert_before"]
    assert parsed.proposals[0].original_excerpt == "The results were good."


def test_parse_envelope_rejects_invalid_insertion_field_combinations() -> None:
    empty_insert = sample_envelope()
    empty_insert["proposals"] = [
        {
            "target_scope": "insert_at_end",
            "original_excerpt": "",
            "proposed_text": "   ",
            "rationale": "Nothing to insert.",
            "mode_hint": "track_changes",
        }
    ]
    with pytest.raises(ProposalFormatError) as exc_info:
        parse_envelope(json.dumps(empty_insert))
    assert "proposed_text must contain" in str(exc_info.value)

    excerpt_on_insert = sample_envelope()
    excerpt_on_insert["proposals"] = [
        {
            "target_scope": "insert_at_cursor",
            "original_excerpt": "Some existing text",
            "proposed_text": "New text",
            "rationale": "Insertion with excerpt.",
            "mode_hint": "track_changes",
        }
    ]
    with pytest.raises(ProposalFormatError) as exc_info:
        parse_envelope(json.dumps(excerpt_on_insert))
    assert "original_excerpt must be empty" in str(exc_info.value)

    empty_excerpt_on_grounded_insert = sample_envelope()
    empty_excerpt_on_grounded_insert["proposals"] = [
        {
            "target_scope": "insert_after",
            "original_excerpt": "",
            "proposed_text": "New text",
            "rationale": "Missing target.",
            "mode_hint": "track_changes",
        }
    ]
    with pytest.raises(ProposalFormatError) as exc_info:
        parse_envelope(json.dumps(empty_excerpt_on_grounded_insert))
    assert "must identify the selection or paragraph" in str(exc_info.value)

    empty_excerpt_on_replace = sample_envelope()
    empty_excerpt_on_replace["proposals"][0]["original_excerpt"] = ""
    with pytest.raises(ProposalFormatError):
        parse_envelope(json.dumps(empty_excerpt_on_replace))


def test_finalize_keeps_distinct_insertions_and_drops_exact_duplicates() -> None:
    envelope = {
        "summary": "Multiple insertions.",
        "proposals": [
            {
                "target_scope": "insert_at_cursor",
                "original_excerpt": "",
                "proposed_text": "First insertion.",
                "rationale": "First.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_at_cursor",
                "original_excerpt": "",
                "proposed_text": "First   insertion.",
                "rationale": "Exact duplicate after normalization.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_at_cursor",
                "original_excerpt": "",
                "proposed_text": "Second different insertion.",
                "rationale": "Distinct insertion.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_at_end",
                "original_excerpt": "",
                "proposed_text": "End insertion.",
                "rationale": "End.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "insert_at_end",
                "original_excerpt": "",
                "proposed_text": "End insertion.",
                "rationale": "Exact duplicate.",
                "mode_hint": "track_changes",
            },
        ],
    }
    records, dropped = finalize_envelope(parse_envelope(json.dumps(envelope)), "abcd1234efgh")
    assert dropped == 2
    assert [record.target_scope for record in records] == ["insert_at_cursor", "insert_at_cursor", "insert_at_end"]
    assert [record.proposed_text for record in records] == [
        "First insertion.",
        "Second different insertion.",
        "End insertion.",
    ]


def test_finalize_keeps_insertion_whose_content_equals_its_anchor() -> None:
    envelope = {
        "summary": "Duplicate the selected text after itself.",
        "proposals": [
            {
                "target_scope": "insert_after",
                "original_excerpt": "Repeat this sentence.",
                "proposed_text": "Repeat this sentence.",
                "rationale": "Duplicates the selected sentence.",
                "mode_hint": "track_changes",
            },
            {
                "target_scope": "selection",
                "original_excerpt": "Remove this sentence.",
                "proposed_text": "Remove this sentence.",
                "rationale": "No-op replacement.",
                "mode_hint": "track_changes",
            },
        ],
    }
    records, dropped = finalize_envelope(parse_envelope(json.dumps(envelope)), "abcd1234efgh")
    assert dropped == 1
    assert len(records) == 1
    assert records[0].target_scope == "insert_after"
    assert records[0].proposed_text == "Repeat this sentence."


def test_parse_envelope_accepts_many_table_caption_proposals_up_to_limit() -> None:
    envelope = sample_envelope()
    envelope["proposals"] = [
        {
            "target_scope": "insert_after",
            "original_excerpt": f"Section {i}",
            "proposed_text": f"Table {i}. Description.",
            "rationale": f"Adds a caption for table {i}.",
            "mode_hint": "track_changes",
        }
        for i in range(20)
    ]
    parsed = parse_envelope(json.dumps(envelope))
    assert len(parsed.proposals) == 20
    assert len(parsed.proposals) <= MAX_PROPOSALS_PER_REPLY


def test_parse_envelope_accepts_formatting_actions() -> None:
    envelope = {
        "summary": "Formatted a heading and emphasized one sentence.",
        "proposals": [
            {
                "target_scope": "paragraph",
                "original_excerpt": "1. = Household Resident",
                "proposed_text": "1. = Household Resident",
                "rationale": "Makes this header bold and centered.",
                "mode_hint": "diff_preview",
                "formatting": {
                    "bold": True,
                    "style": "Heading2",
                    "alignment": "center",
                },
            },
            {
                "target_scope": "selection",
                "original_excerpt": "The old sentence.",
                "proposed_text": "The clearer sentence.",
                "rationale": "Clarifies wording and italicizes the revision.",
                "mode_hint": "track_changes",
                "formatting": {"italic": True, "font_size": 11.5},
            },
        ],
    }
    parsed = parse_envelope(json.dumps(envelope))
    first = parsed.proposals[0].formatting
    assert first is not None
    assert first.bold is True
    assert first.style == "Heading2"
    assert first.alignment == "center"
    second = parsed.proposals[1].formatting
    assert second is not None
    assert second.italic is True
    assert second.font_size == 11.5


def test_parse_envelope_rejects_invalid_formatting_fields() -> None:
    base = {
        "target_scope": "selection",
        "original_excerpt": "The old sentence.",
        "proposed_text": "The old sentence.",
        "rationale": "Format change.",
        "mode_hint": "diff_preview",
    }
    invalid_values = [
        {},
        {"style": "NotAWordStyle"},
        {"alignment": "justify"},
        {"font_color": "red"},
        {"font_color": "#12345"},
        {"font_size": 2},
        {"font_size": 500},
        {"font_name": "   "},
        {"unknown": True},
    ]
    for formatting in invalid_values:
        envelope = sample_envelope()
        envelope["proposals"][0] = {**base, "formatting": formatting}
        with pytest.raises(ProposalFormatError):
            parse_envelope(json.dumps(envelope))


def test_finalize_preserves_formatting_only_noop_and_propagates_formatting() -> None:
    envelope = sample_envelope()
    envelope["proposals"][0] = {
        "target_scope": "selection",
        "original_excerpt": "The old sentence.",
        "proposed_text": "The old sentence.",
        "rationale": "Makes the sentence bold.",
        "mode_hint": "diff_preview",
        "formatting": {"bold": True, "underline": True},
    }
    records, dropped = finalize_envelope(parse_envelope(json.dumps(envelope)), "abcd1234efgh")
    assert dropped == 0
    assert len(records) == 1
    assert records[0].formatting is not None
    assert records[0].formatting.bold is True
    assert records[0].formatting.underline is True


def test_finalize_drops_noops_and_duplicates_and_assigns_stable_ids() -> None:
    envelope = sample_envelope()
    envelope["proposals"].append(
        {
            "target_scope": "selection",
            "original_excerpt": "The system is very fast and it is also quick.",
            "proposed_text": "Completely different rewrite.",
            "rationale": "Duplicate target.",
            "mode_hint": "comments",
        }
    )
    envelope["proposals"].append(
        {
            "target_scope": "paragraph",
            "original_excerpt": "Another paragraph.",
            "proposed_text": "Another   paragraph.",
            "rationale": "Whitespace-only no-op.",
            "mode_hint": "diff_preview",
        }
    )
    envelope["proposals"].append(
        {
            "target_scope": "paragraph",
            "original_excerpt": "Second paragraph to change.",
            "proposed_text": "Changed second paragraph.",
            "rationale": "Clarifies the subject.",
            "mode_hint": "track_changes",
        }
    )
    parsed = parse_envelope(json.dumps(envelope))
    records, dropped = finalize_envelope(parsed, "abcd1234efgh")

    assert dropped == 2
    assert [record.id for record in records] == ["abcd1234-1", "abcd1234-2"]
    assert records[0].proposed_text == "The system is fast and responsive."
    assert records[1].original_excerpt == "Second paragraph to change."
