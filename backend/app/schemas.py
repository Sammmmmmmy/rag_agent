from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AnswerStatus = Literal["answered", "partial", "refused", "error"]
SupportLevel = Literal["full", "partial", "none"]
Verdict = Literal["yes", "partial", "no"]


class LLMBaseModel(BaseModel):
    """Tolerant base model for JSON produced by an LLM."""

    model_config = ConfigDict(extra="ignore")


def _norm_support_level(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    value = value.strip().lower()
    return {
        "yes": "full",
        "complete": "full",
        "supported": "full",
        "fully_supported": "full",
        "partial": "partial",
        "partially_supported": "partial",
        "no": "none",
        "none": "none",
        "unsupported": "none",
        "false": "none",
        "empty": "none",
    }.get(value, value)


def _norm_verdict(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    value = value.strip().lower()
    return {
        "true": "yes",
        "supported": "yes",
        "fully_supported": "yes",
        "partial": "partial",
        "partially_supported": "partial",
        "false": "no",
        "unsupported": "no",
        "contradicted": "no",
        "none": "no",
    }.get(value, value)


class UnknownPart(LLMBaseModel):
    text: str
    reason: str = "NO_EVIDENCE"


class AgentAnswerItem(LLMBaseModel):
    text: str
    hit_ids: list[str] = Field(default_factory=list)


class AgentAnswerBlock(LLMBaseModel):
    type: Literal["paragraph", "list"] = "paragraph"
    items: list[AgentAnswerItem] = Field(default_factory=list)

    @field_validator("type", mode="before")
    @classmethod
    def _normalize_type(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        normalized = value.strip().lower()
        return {
            "bullets": "list",
            "bullet": "list",
            "ul": "list",
            "list": "list",
            "paragraph": "paragraph",
            "para": "paragraph",
            "text": "paragraph",
        }.get(normalized, normalized)


class AgentFinalAnswer(LLMBaseModel):
    blocks: list[AgentAnswerBlock] = Field(default_factory=list)
    unknown_parts: list[UnknownPart] = Field(default_factory=list)


class FinalAuditVerdict(LLMBaseModel):
    item_id: str
    supported: Verdict = "no"
    relevant: bool = False
    reason: str = ""

    @field_validator("supported", mode="before")
    @classmethod
    def _normalize_supported(cls, value: Any) -> Any:
        return _norm_verdict(value)

    @field_validator("relevant", mode="before")
    @classmethod
    def _normalize_relevant(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"yes", "true", "1", "是", "相关", "relevant"}:
                return True
            if normalized in {"no", "false", "0", "否", "不相关", "irrelevant"}:
                return False
        return value


class FinalAuditResult(LLMBaseModel):
    verdicts: list[FinalAuditVerdict] = Field(default_factory=list)
    sufficient: SupportLevel = "none"
    conflicts: list[str] = Field(default_factory=list)
    missing_parts: list[str] = Field(default_factory=list)

    @field_validator("sufficient", mode="before")
    @classmethod
    def _normalize_sufficient(cls, value: Any) -> Any:
        return _norm_support_level(value)


class CitationOut(BaseModel):
    number: int
    chunk_id: str
    doc_id: str
    doc_name: str
    heading_path: list[str]
    quote: str
    char_start: int
    char_end: int


class ClaimOut(BaseModel):
    id: str
    text: str
    citation_numbers: list[int] = Field(default_factory=list)


class AnswerItemOut(BaseModel):
    text: str
    citation_numbers: list[int] = Field(default_factory=list)


class AnswerBlockOut(BaseModel):
    type: Literal["paragraph", "list"] = "paragraph"
    items: list[AnswerItemOut] = Field(default_factory=list)


class FinalAnswer(BaseModel):
    trace_id: str
    status: AnswerStatus
    answer_text: str
    claims: list[ClaimOut] = Field(default_factory=list)
    citations: list[CitationOut] = Field(default_factory=list)
    answer_blocks: list[AnswerBlockOut] = Field(default_factory=list)
    unknown_parts: list[UnknownPart] = Field(default_factory=list)
    refusal_reason: str | None = None


class DocumentSummary(BaseModel):
    id: str
    name: str
    doc_version: int
    chunk_count: int
    updated_at: str


class DocumentDetail(DocumentSummary):
    content: str


class ImportResult(BaseModel):
    documents: list[DocumentSummary]
    replaced: list[str] = Field(default_factory=list)
    snapshot_id: int


class DeleteResult(BaseModel):
    snapshot_id: int


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1)


class TraceSummary(BaseModel):
    id: str
    created_at: str
    question: str
    status: str
    refusal_reason: str | None = None
    latency_ms: int | None = None


class TraceEventOut(BaseModel):
    seq: int
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class TraceDetail(TraceSummary):
    final_answer: FinalAnswer | None = None
    events: list[TraceEventOut] = Field(default_factory=list)
    model_ids: list[str] = Field(default_factory=list)
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    token_usage: dict[str, Any] = Field(default_factory=dict)
    snapshot_id: int | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    snapshot_id: int | None = None
    chunk_count: int = 0
