from __future__ import annotations

from ..schemas import (
    CitationOut,
    ClaimOut,
    FinalAnswer,
    FinalAuditResult,
    UnknownPart,
)
from .citation import ValidatedAnswerItem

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


def _dedupe_unknown_items(parts: list[UnknownPart]) -> list[UnknownPart]:
    result: list[UnknownPart] = []
    seen: set[str] = set()
    for part in parts:
        text = part.text.strip()
        if not text:
            continue
        key = " ".join(text.split())
        if key in seen:
            continue
        seen.add(key)
        result.append(UnknownPart(text=text, reason=part.reason or "NO_EVIDENCE"))
    return result


def assemble_agent_answer(
    trace_id: str,
    items: list[ValidatedAnswerItem],
    audit: FinalAuditResult,
    agent_unknown_parts: list[UnknownPart],
    dropped_count: int,
) -> FinalAnswer:
    """Assemble the agent's model-written answer using hit-level citations.

    The answer text and paragraph/list grouping come from the agent. This
    function only adds citation numbers/punctuation, applies the final audit,
    and appends the short unknown notes. It never re-splits a retrieved chunk.
    """

    if not items:
        return build_refusal_answer(trace_id, "NO_SUPPORTED_CLAIMS")

    citation_numbers: dict[str, int] = {}
    citation_objects: list[CitationOut] = []

    def number_for(citation) -> int:
        if citation.chunk_id in citation_numbers:
            return citation_numbers[citation.chunk_id]
        number = len(citation_objects) + 1
        citation_numbers[citation.chunk_id] = number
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

    blocks_by_index: dict[int, list[ValidatedAnswerItem]] = {}
    block_types: dict[int, str] = {}
    for item in items:
        blocks_by_index.setdefault(item.block_index, []).append(item)
        block_types[item.block_index] = item.block_type

    output_blocks = []
    output_claims = []
    ordered_blocks: list[str] = []
    for block_index in sorted(blocks_by_index):
        block_type = block_types[block_index]
        rendered_items: list[str] = []
        out_items = []
        for item in blocks_by_index[block_index]:
            text = _strip_terminal(item.text)
            if not text:
                continue
            numbers = [number_for(citation) for citation in item.citations]
            marker = "".join(f"[{number}]" for number in numbers)
            rendered_items.append(f"{text}{marker}。")
            out_items.append(
                {
                    "text": text,
                    "citation_numbers": numbers,
                }
            )
            output_claims.append(
                ClaimOut(id=item.id, text=text, citation_numbers=numbers)
            )
        if not out_items:
            continue
        output_blocks.append(
            {
                "type": block_type,
                "items": out_items,
            }
        )
        if block_type == "list":
            ordered_blocks.append(
                "\n".join(f"- {rendered}" for rendered in rendered_items)
            )
        else:
            ordered_blocks.append("".join(rendered_items))

    if not output_claims:
        return build_refusal_answer(trace_id, "NO_SUPPORTED_CLAIMS")

    unknown_parts = _dedupe_unknown_items(
        [
            *agent_unknown_parts,
            *[
                UnknownPart(text=text, reason="NO_EVIDENCE")
                for text in audit.missing_parts
            ],
        ]
    )
    answer_text = "\n\n".join(ordered_blocks)
    if unknown_parts:
        notes = "\n".join(
            f"关于{_strip_terminal(part.text)}，不知道。知识库中没有找到可靠依据。"
            for part in unknown_parts
            if _strip_terminal(part.text)
        )
        if notes:
            answer_text = f"{answer_text}\n\n{notes}" if answer_text else notes

    partial = (
        audit.sufficient != "full"
        or bool(unknown_parts)
        or dropped_count > 0
    )
    return FinalAnswer(
        trace_id=trace_id,
        status="partial" if partial else "answered",
        answer_text=answer_text,
        claims=output_claims,
        citations=citation_objects,
        answer_blocks=output_blocks,
        unknown_parts=unknown_parts,
        refusal_reason=None,
    )
