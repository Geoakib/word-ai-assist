from __future__ import annotations

from app.context import prepare_context
from app.grounding import validate_grounding
from app.models import ProposalEnvelope

from helpers import make_chunk, make_context, sample_envelope

SELECTION = "The system is very fast and it is also quick."


def _envelope(**overrides):
    return ProposalEnvelope.model_validate(sample_envelope(**overrides))


def test_table_cell_excerpts_ground_against_document_tables() -> None:
    context = make_context(
        scope="full_document",
        selection="",
        selection_chars=0,
        context_fallback="full_document",
        cursor_paragraph="",
        chunks=[],
        tables=[
            {
                "id": "table-1",
                "rows": [["Household Resident", "200"], ["Non-resident", "176"]],
                "truncated": False,
            }
        ],
    )
    envelope = _envelope(
        proposals=[
            {
                "target_scope": "paragraph",
                "original_excerpt": "Household Resident",
                "proposed_text": "Household residents",
                "rationale": "Consistent capitalization.",
                "mode_hint": "track_changes",
            }
        ]
    )
    assert validate_grounding(envelope, context) == []


def test_auxiliary_header_footnote_comment_excerpts_are_not_editable() -> None:
    context = make_context(
        scope="full_document",
        selection="",
        selection_chars=0,
        context_fallback="full_document",
        cursor_paragraph="",
        chunks=[],
        auxiliary_blocks=[
            {
                "kind": "footnote",
                "label": "Footnote 1",
                "text": "See Smith (2020) for the calibration method.",
                "truncated": False,
            }
        ],
    )
    envelope = _envelope(
        proposals=[
            {
                "target_scope": "paragraph",
                "original_excerpt": "See Smith (2020) for the calibration method.",
                "proposed_text": "See Smith (2021) for the calibration method.",
                "rationale": "Updates the citation.",
                "mode_hint": "track_changes",
            }
        ]
    )
    errors = validate_grounding(envelope, context)
    assert any("verbatim full paragraph" in error for error in errors)


def test_flattened_cross_paragraph_and_cross_cell_excerpts_are_rejected() -> None:
    context = make_context(
        scope="full_document",
        selection="",
        selection_chars=0,
        context_fallback="full_document",
        cursor_paragraph="",
        chunks=[
            make_chunk(
                0,
                "First paragraph ends here.\n\nSecond paragraph starts here.",
            )
        ],
        tables=[
            {
                "id": "table-1",
                "rows": [["Alpha", "Beta"], ["Gamma", "Delta"]],
                "truncated": False,
            }
        ],
    )

    valid = ProposalEnvelope.model_validate(
        {
            "summary": "Valid targets.",
            "proposals": [
                {
                    "target_scope": "paragraph",
                    "original_excerpt": "First paragraph ends here.",
                    "proposed_text": "First paragraph ends here, tightened.",
                    "rationale": "Tighten one full paragraph.",
                    "mode_hint": "diff_preview",
                },
                {
                    "target_scope": "paragraph",
                    "original_excerpt": "Alpha",
                    "proposed_text": "Alpha revised",
                    "rationale": "Edit one exact table cell.",
                    "mode_hint": "diff_preview",
                },
            ],
        }
    )
    assert validate_grounding(valid, context) == []

    invalid = _envelope(
        proposals=[
            {
                "target_scope": "paragraph",
                "original_excerpt": "ends here. Second paragraph",
                "proposed_text": "Changed across paragraphs.",
                "rationale": "Invalid joined paragraph target.",
                "mode_hint": "diff_preview",
            },
            {
                "target_scope": "paragraph",
                "original_excerpt": "Alpha Beta Gamma",
                "proposed_text": "Changed across cells.",
                "rationale": "Invalid joined table-cell target.",
                "mode_hint": "diff_preview",
            },
            {
                "target_scope": "insert_after",
                "original_excerpt": "Alpha",
                "proposed_text": " Inserted text.",
                "rationale": "Invalid table-cell anchor for insertion.",
                "mode_hint": "diff_preview",
            },
        ]
    )
    errors = validate_grounding(invalid, context)
    assert len(errors) == 3
    assert all("verbatim full paragraph or one exact table cell" in error for error in errors[:2])
    assert "verbatim full paragraph" in errors[2]


def test_selection_scope_accepts_exact_excerpt_with_whitespace_normalization() -> None:
    context = make_context(scope="selection", selection=SELECTION, context_fallback="none")
    envelope = _envelope(
        proposals=[
            {
                "target_scope": "selection",
                "original_excerpt": "The   system is very fast\r\nand it is also quick.  ",
                "proposed_text": "The system is fast and responsive.",
                "rationale": "Tighter.",
                "mode_hint": "track_changes",
            }
        ]
    )
    assert validate_grounding(envelope, context) == []


def test_prose_with_entities_and_inequalities_survives_context_and_grounding() -> None:
    text = "R&D spending rose (p < 0.05) and x > y."
    context = make_context(scope="selection", selection=text, selection_chars=len(text), cursor_paragraph=text)
    prepared = prepare_context(context, "tighten this", 160_000)
    assert text in prepared.text

    envelope = ProposalEnvelope.model_validate(
        {
            "summary": "Tightened.",
            "proposals": [
                {
                    "target_scope": "selection",
                    "original_excerpt": text,
                    "proposed_text": "R&D spending increased (p < 0.05), with x > y.",
                    "rationale": "Tighter.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )
    assert validate_grounding(envelope, context, "tighten this") == []


def test_selection_scope_rejects_wrong_excerpt_and_non_selection_target() -> None:
    context = make_context(scope="selection", selection=SELECTION, context_fallback="none")
    wrong = _envelope(
        proposals=[
            {
                "target_scope": "selection",
                "original_excerpt": "The system is fast.",
                "proposed_text": "The system is quick.",
                "rationale": "Tighter.",
                "mode_hint": "track_changes",
            }
        ]
    )
    errors = validate_grounding(wrong, context)
    assert any("must match the selected text exactly" in error for error in errors)

    wrong_scope = _envelope(
        proposals=[
            {
                "target_scope": "paragraph",
                "original_excerpt": SELECTION,
                "proposed_text": "The system is quick.",
                "rationale": "Tighter.",
                "mode_hint": "track_changes",
            }
        ]
    )
    errors = validate_grounding(wrong_scope, context)
    assert any("selection scope only accepts 'selection'" in error for error in errors)


def test_cursor_fallback_requires_paragraph_scope_and_exact_cursor_paragraph() -> None:
    cursor = "Cursor paragraph fallback text."
    context = make_context(
        scope="selection",
        selection=cursor,
        selection_chars=len(cursor),
        context_fallback="cursor_paragraph",
        cursor_paragraph=cursor,
    )

    valid = ProposalEnvelope.model_validate(
        {
            "summary": "Tightened cursor paragraph.",
            "proposals": [
                {
                    "target_scope": "paragraph",
                    "original_excerpt": cursor,
                    "proposed_text": "Cursor fallback text, tightened.",
                    "rationale": "Tighter.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )
    assert validate_grounding(valid, context) == []

    selection_scope = _envelope()
    errors = validate_grounding(selection_scope, context)
    assert any("use 'paragraph' for the cursor paragraph" in error for error in errors)


def test_surrounding_scope_accepts_neighbor_paragraphs_and_rejects_absent_text() -> None:
    context = make_context(
        scope="surrounding",
        selection=SELECTION,
        preceding_paragraphs=["Previous paragraph in the context."],
        following_paragraphs=["Following paragraph in the context."],
    )
    neighbor = ProposalEnvelope.model_validate(
        {
            "summary": "Clarify following paragraph.",
            "proposals": [
                {
                    "target_scope": "paragraph",
                    "original_excerpt": "Following paragraph in the context.",
                    "proposed_text": "Following paragraph, clarified in the context.",
                    "rationale": "Clearer.",
                    "mode_hint": "diff_preview",
                }
            ],
        }
    )
    assert validate_grounding(neighbor, context) == []

    absent = ProposalEnvelope.model_validate(
        {
            "summary": "Hallucinated paragraph.",
            "proposals": [
                {
                    "target_scope": "paragraph",
                    "original_excerpt": "This paragraph was never supplied.",
                    "proposed_text": "Changed.",
                    "rationale": "Clearer.",
                    "mode_hint": "diff_preview",
                }
            ],
        }
    )
    errors = validate_grounding(absent, context)
    assert any("verbatim full paragraph" in error for error in errors)


def test_empty_document_allows_insertion_scopes_with_empty_excerpt() -> None:
    context = make_context(
        scope="full_document",
        selection="",
        selection_chars=0,
        context_fallback="full_document",
        cursor_paragraph="",
        total_paragraphs=1,
        total_chars=0,
        outline=[],
        chunks=[],
    )
    envelope = ProposalEnvelope.model_validate(
        {
            "summary": "Drafted a leave letter.",
            "proposals": [
                {
                    "target_scope": "insert_at_end",
                    "original_excerpt": "",
                    "proposed_text": "Dear [Manager Name],\n\nI request two days of leave.\n\nSincerely,\n[Your Name]",
                    "rationale": "Creates the requested draft in the empty document.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )
    assert validate_grounding(envelope, context) == []


def test_full_document_scope_validates_against_chunks_and_requires_selection_for_selection_scope() -> None:
    paragraph = "Methods paragraph describing the calibration procedure."
    context = make_context(
        scope="full_document",
        selection="",
        selection_chars=0,
        context_fallback="full_document",
        cursor_paragraph="",
        chunks=[make_chunk(0, paragraph)],
    )

    document_target = ProposalEnvelope.model_validate(
        {
            "summary": "Clarify methods.",
            "proposals": [
                {
                    "target_scope": "document",
                    "original_excerpt": paragraph,
                    "proposed_text": "Methods paragraph describing the calibration procedure in detail.",
                    "rationale": "More specific.",
                    "mode_hint": "diff_preview",
                }
            ],
        }
    )
    assert validate_grounding(document_target, context) == []

    no_selection = _envelope(
        proposals=[
            {
                "target_scope": "selection",
                "original_excerpt": paragraph,
                "proposed_text": "Changed.",
                "rationale": "Clarity.",
                "mode_hint": "track_changes",
            }
        ]
    )
    errors = validate_grounding(no_selection, context)
    assert any("no selection is available" in error for error in errors)


def test_positional_insertion_requires_grounded_excerpt_and_allows_before_or_after() -> None:
    selection = "The results were good."
    context = make_context(scope="selection", selection=selection, selection_chars=len(selection))

    for scope, text in (("insert_after", " The improvement was consistent."), ("insert_before", "Overall, ")):
        valid = ProposalEnvelope.model_validate(
            {
                "summary": "Added generated text.",
                "proposals": [
                    {
                        "target_scope": scope,
                        "original_excerpt": selection,
                        "proposed_text": text,
                        "rationale": "Places new text beside the selected sentence.",
                        "mode_hint": "track_changes",
                    }
                ],
            }
        )
        assert validate_grounding(valid, context, "Add generated text at the selection.") == []

    wrong_excerpt = ProposalEnvelope.model_validate(
        {
            "summary": "Added generated text.",
            "proposals": [
                {
                    "target_scope": "insert_after",
                    "original_excerpt": "A sentence that was not selected.",
                    "proposed_text": " New text.",
                    "rationale": "Incorrect anchor.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )
    errors = validate_grounding(wrong_excerpt, context, "Add generated text at the selection.")
    assert any("must match the selected text exactly" in error for error in errors)


def test_insert_at_end_is_rejected_when_content_and_selection_exist_without_end_request() -> None:
    context = make_context(scope="selection", selection=SELECTION, selection_chars=len(SELECTION))
    envelope = ProposalEnvelope.model_validate(
        {
            "summary": "Added text.",
            "proposals": [
                {
                    "target_scope": "insert_at_end",
                    "original_excerpt": "",
                    "proposed_text": "Generated text.",
                    "rationale": "Adds text.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )

    errors = validate_grounding(envelope, context, "Add generated text at the selection.")
    assert any("insert_at_end" in error and "only valid for an empty document" in error for error in errors)

    assert validate_grounding(envelope, context, "Add a closing sentence at the end of the document.") == []
    assert validate_grounding(envelope, context, "Append a closing paragraph to the document.") == []
    assert validate_grounding(envelope, context, "Add a closing sentence at the end.") == []

    paragraph_end = validate_grounding(envelope, context, "Add a sentence at the end of this paragraph.")
    assert any("insert_at_end" in error and "only valid for an empty document" in error for error in paragraph_end)

    sentence_end = validate_grounding(envelope, context, "Add a sentence at the end of this sentence.")
    assert any("insert_at_end" in error for error in sentence_end)

    append_paragraph = validate_grounding(envelope, context, "Append a sentence to this paragraph.")
    assert any("insert_at_end" in error for error in append_paragraph)

    paragraph_start = validate_grounding(envelope, context, "Add a sentence at the start of this paragraph.")
    assert any("insert_at_end" in error for error in paragraph_start)


def test_insert_at_cursor_is_rejected_when_selection_exists_without_cursor_request() -> None:
    context = make_context(scope="selection", selection=SELECTION, selection_chars=len(SELECTION))
    envelope = ProposalEnvelope.model_validate(
        {
            "summary": "Added text.",
            "proposals": [
                {
                    "target_scope": "insert_at_cursor",
                    "original_excerpt": "",
                    "proposed_text": "Generated text.",
                    "rationale": "Adds text.",
                    "mode_hint": "track_changes",
                }
            ],
        }
    )

    errors = validate_grounding(envelope, context, "Add generated text at the selection.")
    assert any("insert_at_cursor" in error and "only valid when no selection exists" in error for error in errors)
    assert validate_grounding(envelope, context, "Insert this text at the cursor.") == []
