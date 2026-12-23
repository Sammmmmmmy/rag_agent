from __future__ import annotations

import numpy as np

from app.schemas import (
    CitationRef,
    ClaimDraft,
    ClaimSupport,
    ClaimVerificationResult,
    CitationSupport,
    EvidenceVerification,
    SynthesisResult,
    UnknownPart,
)
from app.services.answer import assemble_answer, build_error_answer, build_refusal_answer
from app.services.citation import (
    ValidatedCitation,
    ValidatedClaim,
    apply_claim_verification,
    validate_claims,
)
from app.services.retrieval import ChunkRecord


def make_chunk() -> ChunkRecord:
    return ChunkRecord(
        chunk_id="chunk-1",
        doc_id="doc-1",
        doc_version=1,
        doc_name="refund.md",
        heading_path=["退款"],
        content="退款需要\n在签收后 7 天内申请，退款到账时间为 3 个工作日。",
        char_start=100,
        char_end=130,
        embedding=np.zeros(4, dtype=np.float32),
    )


def test_validate_claims_normalizes_whitespace_and_offsets():
    chunk = make_chunk()
    synthesis = SynthesisResult(
        claims=[
            ClaimDraft(
                id="c1",
                text="退款申请需要 7 天",
                citations=[
                    CitationRef(
                        chunk_id="chunk-1",
                        quote="退款需要 在签收后 7 天内申请",
                    )
                ],
            )
        ]
    )
    outcome = validate_claims(synthesis, [chunk])
    assert not outcome.dropped_claims
    assert len(outcome.claims) == 1
    citation = outcome.claims[0].citations[0]
    assert citation.quote == "退款需要\n在签收后 7 天内申请"
    assert citation.char_start == 100
    assert citation.char_end == 100 + len(citation.quote)


def test_validate_claims_drops_invalid_chunks_and_quotes():
    chunk = make_chunk()
    synthesis = SynthesisResult(
        claims=[
            ClaimDraft(
                id="missing",
                text="should be dropped",
                citations=[CitationRef(chunk_id="no-such-chunk", quote="退款")],
            ),
            ClaimDraft(
                id="bad-quote",
                text="should also be dropped",
                citations=[CitationRef(chunk_id="chunk-1", quote="不存在的片段")],
            ),
            ClaimDraft(
                id="valid",
                text="kept",
                citations=[CitationRef(chunk_id="chunk-1", quote="退款到账时间")],
            ),
        ]
    )
    outcome = validate_claims(synthesis, [chunk])
    assert [claim.id for claim in outcome.claims] == ["valid"]
    assert {item["reason"] for item in outcome.invalid_citations} == {
        "CHUNK_NOT_TRUSTED",
        "QUOTE_NOT_FOUND",
    }
    assert {item["claim_id"] for item in outcome.dropped_claims} == {
        "missing",
        "bad-quote",
    }


def test_apply_claim_verification_filters_unsupported_claims_and_citations():
    citation_1 = ValidatedCitation(
        chunk_id="chunk-1",
        doc_id="doc-1",
        doc_name="refund.md",
        heading_path=["退款"],
        quote="退款到账时间",
        char_start=100,
        char_end=106,
    )
    citation_2 = ValidatedCitation(
        chunk_id="chunk-1",
        doc_id="doc-1",
        doc_name="refund.md",
        heading_path=["退款"],
        quote="3 个工作日",
        char_start=120,
        char_end=125,
    )
    claims = [
        ValidatedClaim(id="c1", text="keep", citations=[citation_1, citation_2]),
        ValidatedClaim(id="c2", text="drop", citations=[citation_1]),
    ]
    verification = ClaimVerificationResult(
        verdicts=[
            ClaimSupport(
                claim_id="c1",
                supported="yes",
                citations=[
                    CitationSupport(
                        chunk_id="chunk-1",
                        quote="退款到账时间",
                        supports="yes",
                    ),
                    CitationSupport(
                        chunk_id="chunk-1",
                        quote="3 个工作日",
                        supports="no",
                        reason="not relevant",
                    ),
                ],
            ),
            ClaimSupport(claim_id="c2", supported="partial"),
        ]
    )
    result = apply_claim_verification(claims, verification)
    assert [claim.id for claim in result.claims] == ["c1"]
    assert [citation.quote for citation in result.claims[0].citations] == ["退款到账时间"]
    assert [claim["claim_id"] for claim in result.dropped_claims] == ["c2"]
    assert result.removed_citations


def make_validated_claim() -> ValidatedClaim:
    return ValidatedClaim(
        id="c1",
        text="退款需要在签收后 7 天内申请。",
        citations=[
            ValidatedCitation(
                chunk_id="chunk-1",
                doc_id="doc-1",
                doc_name="refund.md",
                heading_path=["退款"],
                quote="退款需要在签收后 7 天内申请。",
                char_start=100,
                char_end=116,
            )
        ],
    )


def test_assemble_answer_builds_text_and_citation_numbers():
    final = assemble_answer(
        "trace-1",
        EvidenceVerification(answerable_scope="full"),
        SynthesisResult(),
        [make_validated_claim()],
        0,
    )
    assert final.status == "answered"
    assert final.answer_text == "退款需要在签收后 7 天内申请[1]。"
    assert final.claims[0].citation_numbers == [1]
    assert final.citations[0].number == 1
    assert final.citations[0].doc_name == "refund.md"


def test_assemble_answer_partial_and_dropped_note():
    final = assemble_answer(
        "trace-1",
        EvidenceVerification(answerable_scope="partial", missing_parts=["发票时间"]),
        SynthesisResult(unknown_parts=[UnknownPart(text="退款到账时间")]),
        [make_validated_claim()],
        1,
    )
    assert final.status == "partial"
    assert "关于发票时间，不知道" in final.answer_text
    assert "关于退款到账时间，不知道" in final.answer_text
    assert "另有部分内容未通过可信度校验" in final.answer_text
    assert len(final.unknown_parts) == 2


def test_refusal_and_error_answers():
    refused = build_refusal_answer("trace-1", "NO_TRUSTED_EVIDENCE")
    assert refused.status == "refused"
    assert refused.answer_text.startswith("不知道。")
    assert refused.refusal_reason == "NO_TRUSTED_EVIDENCE"
    errored = build_error_answer("trace-1")
    assert errored.status == "error"
    assert errored.answer_text.startswith("不知道。")
    assert errored.refusal_reason == "run_error"
