from __future__ import annotations

from ..schemas import (
    CitationOut,
    ClaimOut,
    EvidenceVerification,
    FinalAnswer,
    SynthesisResult,
    UnknownPart,
)
from .citation import ValidatedClaim

REFUSAL_MESSAGES = {
    "NO_RETRIEVED_CHUNKS": "不知道。暂时没有检索到相关依据。",
    "NO_TRUSTED_EVIDENCE": "不知道。暂时没有检索到能支撑回答的可靠依据。",
    "CONFLICTING_EVIDENCE": "不知道。知识库中的现有内容存在冲突，暂时无法确认。",
    "ALL_CITATIONS_INVALID": "不知道。引用内容未通过校验，暂时无法确认。",
    "NO_SUPPORTED_CLAIMS": "不知道。检索到的内容不足以形成可靠回答。",
    "run_error": "不知道。暂时无法完成可信度校验，请稍后重试。",
}


def refusal_text(reason: str) -> str:
    return REFUSAL_MESSAGES.get(reason, "不知道。暂时无法给出可靠回答。")


def build_refusal_answer(trace_id: str, reason: str) -> FinalAnswer:
    return FinalAnswer(
        trace_id=trace_id,
        status="refused",
        answer_text=refusal_text(reason),
        refusal_reason=reason,
    )


def build_error_answer(trace_id: str) -> FinalAnswer:
    return FinalAnswer(
        trace_id=trace_id,
        status="error",
        answer_text=refusal_text("run_error"),
        refusal_reason="run_error",
    )


def _strip_terminal(text: str) -> str:
    return text.strip().rstrip("。．.!！?？;；").strip()


def _dedupe_unknown_parts(
    evidence: EvidenceVerification,
    synthesis: SynthesisResult,
) -> list[UnknownPart]:
    result: list[UnknownPart] = []
    seen: set[str] = set()
    candidates = [
        UnknownPart(text=part, reason="NO_EVIDENCE")
        for part in [*evidence.missing_parts]
        if part.strip()
    ]
    candidates.extend(synthesis.unknown_parts)
    for part in candidates:
        text = part.text.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(UnknownPart(text=text, reason=part.reason or "NO_EVIDENCE"))
    return result


def assemble_answer(
    trace_id: str,
    evidence: EvidenceVerification,
    synthesis: SynthesisResult,
    claims: list[ValidatedClaim],
    dropped_claim_count: int,
) -> FinalAnswer:
    if not claims:
        return build_refusal_answer(trace_id, "NO_SUPPORTED_CLAIMS")

    unknown_parts = _dedupe_unknown_parts(evidence, synthesis)
    citation_numbers: dict[tuple[str, str], int] = {}
    citation_objects: list[CitationOut] = []

    def number_for(citation) -> int:
        key = (citation.chunk_id, citation.quote)
        if key in citation_numbers:
            return citation_numbers[key]
        number = len(citation_objects) + 1
        citation_numbers[key] = number
        citation_objects.append(
            CitationOut(
                number=number,
                chunk_id=citation.chunk_id,
                doc_id=citation.doc_id,
                doc_name=citation.doc_name,
                heading_path=list(citation.heading_path),
                quote=citation.quote,
                char_start=citation.char_start,
                char_end=citation.char_end,
            )
        )
        return number

    answer_parts: list[str] = []
    output_claims: list[ClaimOut] = []
    for claim in claims:
        text = _strip_terminal(claim.text)
        if not text:
            continue
        numbers = [number_for(citation) for citation in claim.citations]
        marker = "".join(f"[{number}]" for number in numbers)
        answer_parts.append(f"{text}{marker}。")
        output_claims.append(
            ClaimOut(id=claim.id, text=text, citation_numbers=numbers)
        )

    if not output_claims:
        return build_refusal_answer(trace_id, "NO_SUPPORTED_CLAIMS")

    for part in unknown_parts:
        part_text = _strip_terminal(part.text)
        if part_text:
            answer_parts.append(
                f"关于{part_text}，不知道。知识库中没有找到可靠依据。"
            )

    if dropped_claim_count > 0:
        answer_parts.append("另有部分内容未通过可信度校验，未予展示。")

    partial = (
        evidence.answerable_scope != "full"
        or bool(unknown_parts)
        or dropped_claim_count > 0
    )
    return FinalAnswer(
        trace_id=trace_id,
        status="partial" if partial else "answered",
        answer_text="".join(answer_parts),
        claims=output_claims,
        citations=citation_objects,
        unknown_parts=unknown_parts,
        refusal_reason=None,
    )
