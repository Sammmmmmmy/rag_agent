from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..schemas import ClaimVerificationResult, SynthesisResult
from .retrieval import ChunkRecord


@dataclass(frozen=True)
class ValidatedCitation:
    chunk_id: str
    doc_id: str
    doc_name: str
    heading_path: list[str]
    quote: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class ValidatedClaim:
    id: str
    text: str
    citations: list[ValidatedCitation]


@dataclass
class CitationValidationOutcome:
    claims: list[ValidatedClaim] = field(default_factory=list)
    dropped_claims: list[dict] = field(default_factory=list)
    invalid_citations: list[dict] = field(default_factory=list)


@dataclass
class ClaimFilterOutcome:
    claims: list[ValidatedClaim] = field(default_factory=list)
    dropped_claims: list[dict] = field(default_factory=list)
    removed_citations: list[dict] = field(default_factory=list)


def _normalized_with_positions(text: str) -> tuple[str, list[int], list[int]]:
    chars: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    index = 0
    while index < len(text):
        if text[index].isspace():
            end = index + 1
            while end < len(text) and text[end].isspace():
                end += 1
            chars.append(" ")
            starts.append(index)
            ends.append(end)
            index = end
        else:
            chars.append(text[index])
            starts.append(index)
            ends.append(index + 1)
            index += 1
    return "".join(chars), starts, ends


def _normalize_quote(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _find_quote(content: str, quote: str) -> tuple[int, int] | None:
    normalized_quote = _normalize_quote(quote)
    if not normalized_quote:
        return None
    normalized_content, starts, ends = _normalized_with_positions(content)
    position = normalized_content.find(normalized_quote)
    if position < 0:
        return None
    start = starts[position]
    end = ends[position + len(normalized_quote) - 1]
    return start, end


def validate_claims(
    synthesis: SynthesisResult,
    trusted_chunks: list[ChunkRecord],
) -> CitationValidationOutcome:
    by_id = {chunk.chunk_id: chunk for chunk in trusted_chunks}
    outcome = CitationValidationOutcome()
    used_ids: set[str] = set()

    for index, draft in enumerate(synthesis.claims):
        base_id = draft.id.strip() or f"c{index + 1}"
        claim_id = base_id
        suffix = 2
        while claim_id in used_ids:
            claim_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(claim_id)

        text = draft.text.strip()
        if not text:
            outcome.dropped_claims.append(
                {"claim_id": claim_id, "text": draft.text, "reason": "EMPTY_CLAIM"}
            )
            continue

        validated: list[ValidatedCitation] = []
        seen_citations: set[tuple[str, str]] = set()
        for citation in draft.citations:
            chunk = by_id.get(citation.chunk_id)
            if chunk is None:
                outcome.invalid_citations.append(
                    {
                        "claim_id": claim_id,
                        "chunk_id": citation.chunk_id,
                        "quote": citation.quote,
                        "reason": "CHUNK_NOT_TRUSTED",
                    }
                )
                continue
            match = _find_quote(chunk.content, citation.quote)
            if match is None:
                outcome.invalid_citations.append(
                    {
                        "claim_id": claim_id,
                        "chunk_id": citation.chunk_id,
                        "quote": citation.quote,
                        "reason": "QUOTE_NOT_FOUND",
                    }
                )
                continue
            relative_start, relative_end = match
            actual_quote = chunk.content[relative_start:relative_end]
            key = (chunk.chunk_id, actual_quote)
            if key in seen_citations:
                continue
            seen_citations.add(key)
            validated.append(
                ValidatedCitation(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    doc_name=chunk.doc_name,
                    heading_path=list(chunk.heading_path),
                    quote=actual_quote,
                    char_start=chunk.char_start + relative_start,
                    char_end=chunk.char_start + relative_end,
                )
            )
        if not validated:
            outcome.dropped_claims.append(
                {
                    "claim_id": claim_id,
                    "text": text,
                    "reason": "NO_VALID_CITATIONS",
                }
            )
            continue
        outcome.claims.append(ValidatedClaim(id=claim_id, text=text, citations=validated))
    return outcome


def apply_claim_verification(
    claims: list[ValidatedClaim],
    verification: ClaimVerificationResult,
) -> ClaimFilterOutcome:
    verdict_by_id = {verdict.claim_id: verdict for verdict in verification.verdicts}
    outcome = ClaimFilterOutcome()
    for claim in claims:
        verdict = verdict_by_id.get(claim.id)
        if verdict is None or verdict.supported != "yes":
            outcome.dropped_claims.append(
                {
                    "claim_id": claim.id,
                    "text": claim.text,
                    "reason": "CLAIM_NOT_SUPPORTED",
                    "verifier_reason": verdict.reason if verdict else "missing verdict",
                }
            )
            continue

        support_by_key = {
            (citation.chunk_id, citation.quote): citation
            for citation in verdict.citations
        }
        support_by_chunk: dict[str, list] = {}
        for citation in verdict.citations:
            support_by_chunk.setdefault(citation.chunk_id, []).append(citation)

        kept: list[ValidatedCitation] = []
        for citation in claim.citations:
            support = support_by_key.get((citation.chunk_id, citation.quote))
            if support is None:
                same_chunk = support_by_chunk.get(citation.chunk_id, [])
                if len(same_chunk) == 1:
                    support = same_chunk[0]
            if support is not None and support.supports == "no":
                outcome.removed_citations.append(
                    {
                        "claim_id": claim.id,
                        "chunk_id": citation.chunk_id,
                        "quote": citation.quote,
                        "reason": support.reason,
                    }
                )
                continue
            kept.append(citation)
        if not kept:
            outcome.dropped_claims.append(
                {
                    "claim_id": claim.id,
                    "text": claim.text,
                    "reason": "NO_SUPPORTED_CITATIONS",
                }
            )
            continue
        outcome.claims.append(ValidatedClaim(id=claim.id, text=claim.text, citations=kept))
    return outcome
