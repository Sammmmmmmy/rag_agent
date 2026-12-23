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


class EvidenceAssessment(LLMBaseModel):
    chunk_id: str
    relevant: bool = False
    answer_support: SupportLevel = "none"
    trusted: bool = False
    reason: str = ""

    @field_validator("answer_support", mode="before")
    @classmethod
    def _normalize_support(cls, value: Any) -> Any:
        return _norm_support_level(value)


class EvidenceVerification(LLMBaseModel):
    evidence: list[EvidenceAssessment] = Field(default_factory=list)
    answerable_scope: SupportLevel = "none"
    conflicts: list[str] = Field(default_factory=list)
    missing_parts: list[str] = Field(default_factory=list)

    @field_validator("answerable_scope", mode="before")
    @classmethod
    def _normalize_scope(cls, value: Any) -> Any:
        return _norm_support_level(value)


class CitationRef(LLMBaseModel):
    chunk_id: str
    quote: str


class ClaimDraft(LLMBaseModel):
    id: str = ""
    text: str
    citations: list[CitationRef] = Field(default_factory=list)


class SynthesisResult(LLMBaseModel):
    claims: list[ClaimDraft] = Field(default_factory=list)
    unknown_parts: list[UnknownPart] = Field(default_factory=list)


class CitationSupport(LLMBaseModel):
    chunk_id: str
    quote: str = ""
    supports: Verdict = "no"
    reason: str = ""

    @field_validator("supports", mode="before")
    @classmethod
    def _normalize_supports(cls, value: Any) -> Any:
        return _norm_verdict(value)


class ClaimSupport(LLMBaseModel):
    claim_id: str
    supported: Verdict = "no"
    reason: str = ""
    citations: list[CitationSupport] = Field(default_factory=list)

    @field_validator("supported", mode="before")
    @classmethod
    def _normalize_supported(cls, value: Any) -> Any:
        return _norm_verdict(value)


class ClaimVerificationResult(LLMBaseModel):
    verdicts: list[ClaimSupport] = Field(default_factory=list)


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


class FinalAnswer(BaseModel):
    trace_id: str
    status: AnswerStatus
    answer_text: str
    claims: list[ClaimOut] = Field(default_factory=list)
    citations: list[CitationOut] = Field(default_factory=list)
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
