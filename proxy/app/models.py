from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

ScopeMode = Literal["selection", "surrounding", "full_document"]
TargetScope = Literal[
    "selection",
    "paragraph",
    "document",
    "insert_before",
    "insert_after",
    "insert_at_cursor",
    "insert_at_end",
]
ModeHint = Literal["track_changes", "comments", "diff_preview"]
FallbackMode = Literal["none", "cursor_paragraph", "full_document"]
BuiltInStyleName = Literal[
    "Normal",
    "Title",
    "Subtitle",
    "Heading1",
    "Heading2",
    "Heading3",
    "Heading4",
    "Heading5",
    "Heading6",
    "Heading7",
    "Heading8",
    "Heading9",
    "Quote",
    "IntenseQuote",
    "Caption",
    "NoSpacing",
    "ListParagraph",
    "Strong",
    "Emphasis",
]
AlignmentName = Literal["left", "center", "right", "justified"]
AuxiliaryBlockKind = Literal["header", "footer", "footnote", "endnote", "comment"]

ParagraphText = Annotated[str, StringConstraints(max_length=20_000)]
TableText = Annotated[str, StringConstraints(max_length=4_000)]
MAX_PROPOSALS_PER_REPLY = 24


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=32_000)


class OutlineEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    level: int = Field(ge=0, le=9)
    text: str = Field(min_length=1, max_length=500)


class DocumentChunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=20_000)
    paragraph_start: int = Field(ge=0)
    paragraph_end: int = Field(ge=0)
    char_count: int | None = Field(default=None, ge=0)


class DocumentTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    rows: list[list[TableText]] = Field(default_factory=list, max_length=300)
    truncated: bool = False
    total_rows: int | None = Field(default=None, ge=0)
    total_columns: int | None = Field(default=None, ge=0)


class AuxiliaryBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: AuxiliaryBlockKind
    label: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=8_000)
    truncated: bool = False


class ContextPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: ScopeMode
    document_title: str = Field(default="", max_length=500)
    selection: str = Field(default="", max_length=500_000)
    selection_chars: int = Field(default=0, ge=0)
    context_fallback: FallbackMode = "none"
    cursor_paragraph: str = Field(default="", max_length=20_000)
    preceding_paragraphs: list[ParagraphText] = Field(default_factory=list, max_length=20)
    following_paragraphs: list[ParagraphText] = Field(default_factory=list, max_length=20)
    total_paragraphs: int = Field(default=0, ge=0)
    total_chars: int = Field(default=0, ge=0)
    outline: list[OutlineEntry] = Field(default_factory=list, max_length=500)
    chunks: list[DocumentChunk] = Field(default_factory=list, max_length=4000)
    tables: list[DocumentTable] = Field(default_factory=list, max_length=100)
    total_tables_in_document: int | None = Field(default=None, ge=0)
    auxiliary_blocks: list[AuxiliaryBlock] = Field(default_factory=list, max_length=80)
    truncated: bool = False


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=256, pattern=r"^[ -~]+$")
    messages: list[ChatTurn] = Field(min_length=1, max_length=40)
    context: ContextPayload
    quick_action: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def require_user_last(self) -> "AssistantRequest":
        if self.messages[-1].role != "user":
            raise ValueError("messages must end with a user turn")
        return self


class ProviderConfigRequest(BaseModel):
    """Loose raw strings so validation errors never echo a candidate API key."""

    model_config = ConfigDict(extra="forbid")

    provider: str = ""
    base_url: str
    model: str
    protocol: str
    api_key: str = ""
    keep_existing_key: bool = False


class ProviderModelsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = ""
    base_url: str
    protocol: str
    api_key: str = ""
    keep_existing_key: bool = False


class FormattingSpec(BaseModel):
    """Optional text/paragraph appearance changes; never table layout or structure."""

    model_config = ConfigDict(extra="forbid")

    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    strikethrough: bool | None = None
    style: BuiltInStyleName | None = None
    alignment: AlignmentName | None = None
    font_name: str | None = Field(default=None, max_length=100)
    font_size: float | None = Field(default=None, ge=4, le=400)
    font_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")

    @field_validator("font_name")
    @classmethod
    def require_visible_font_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("font_name must contain visible text")
        return cleaned

    @model_validator(mode="after")
    def require_at_least_one_property(self) -> "FormattingSpec":
        if not self.model_dump(exclude_none=True):
            raise ValueError("formatting must include at least one formatting property")
        return self


class EditProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_scope: TargetScope
    original_excerpt: str = Field(default="", max_length=40_000)
    proposed_text: str = Field(max_length=40_000)
    rationale: str = Field(min_length=1, max_length=2_000)
    mode_hint: ModeHint = "diff_preview"
    formatting: FormattingSpec | None = None

    @field_validator("rationale")
    @classmethod
    def require_visible_rationale(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must contain visible text")
        return value

    @model_validator(mode="after")
    def validate_scope_fields(self) -> "EditProposal":
        if self.target_scope in {"insert_at_cursor", "insert_at_end"}:
            if not self.proposed_text.strip():
                raise ValueError("proposed_text must contain the content to insert for insertion scopes")
            if self.original_excerpt.strip():
                raise ValueError("original_excerpt must be empty for insert_at_cursor and insert_at_end")
        elif self.target_scope in {"insert_before", "insert_after"}:
            if not self.proposed_text.strip():
                raise ValueError("proposed_text must contain the content to insert for insertion scopes")
            if not self.original_excerpt.strip():
                raise ValueError("original_excerpt must identify the selection or paragraph to insert before/after")
        elif not self.original_excerpt.strip():
            raise ValueError("original_excerpt must contain visible text for replacement scopes")
        return self


class ProposalEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(default="", max_length=2_000)
    proposals: list[EditProposal] = Field(default_factory=list, max_length=MAX_PROPOSALS_PER_REPLY)


class ProposalRecord(EditProposal):
    id: str = Field(min_length=1, max_length=80)
