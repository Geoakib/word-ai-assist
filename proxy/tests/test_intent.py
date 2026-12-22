from __future__ import annotations

import pytest

from app.intent import detect_edit_intent


@pytest.mark.parametrize(
    "message",
    [
        "Tighten this sentence.",
        "Write a short leave letter for two days.",
        "Draft a conclusion for this section.",
        "Compose a professional email to the client.",
        "Create a one-paragraph summary after this section.",
        "Rewrite this paragraph.",
        "Can you make this more formal?",
        "Could you rewrite the selection to be clearer?",
        "Please fix the grammar.",
        "I want to add a conclusion after this paragraph.",
        "Add a sentence about limitations after this one.",
        "Shorten this section and remove repetition.",
        "This paragraph needs to be more concise.",
        "Change 'utilize' to 'use'.",
        "Translate this paragraph to French.",
        "Replace this with a more professional version.",
        "Proofread and polish this paragraph.",
        "I'd like to expand this paragraph with an example.",
        "What about adding a conclusion here?",
        "Is it possible to rewrite this more formally?",
        "Do not change the data, but tighten the sentence.",
        "Would you mind rewriting this selection?",
        "What if we add a supporting sentence?",
        "How about tightening this paragraph?",
        "Is it possible to add a one-sentence summary?",
        "Don't touch the numbers, instead clarify this paragraph.",
        "Check all the tables and fix their formatting.",
        "Review these tables and make them professional.",
        "Please review the paragraph, then rewrite it.",
        "Can you check this page and add a caption?",
        "Analyze these tables and prepare captions for each one.",
        "Inspect this paragraph and update it to be more formal.",
        "Review the table formatting; fix any duplicated headers.",
        "Prepare the tables professionally with captions.",
        "Review my document.",
        "Audit the tables for formatting problems.",
        "Critique this section.",
        "Review this paragraph for clarity.",
        "Check the grammar and tell me if anything is wrong.",
        "Review this paragraph and explain what is unclear.",
        "Review the tables and suggest improvements.",
    ],
)
def test_edit_commands_are_detected(message: str) -> None:
    assert detect_edit_intent(message) is True


@pytest.mark.parametrize(
    "message",
    [
        "What does this paragraph mean?",
        "How can I improve this paragraph?",
        "Explain the argument in this section.",
        "Is this sentence grammatically correct?",
        "Summarize the report.",
        "Why is this paragraph unclear?",
        "What are the weaknesses in this argument?",
        "Tell me whether the method section is missing anything.",
        "Do not change anything.",
        "Don't rewrite this.",
        "I don't want you to rewrite this paragraph.",
        "Should I add a conclusion?",
        "Could you explain why this is unclear?",
        "What about this paragraph's clarity?",
        "What is wrong with the table formatting?",
        "How can I make this clearer?",
        "Should we add a caption?",
        "",
        "   ",
    ],
)
def test_questions_and_analysis_requests_stay_conversational(message: str) -> None:
    assert detect_edit_intent(message) is False
