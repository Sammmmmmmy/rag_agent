from __future__ import annotations

import numpy as np

from app.schemas import (
    AgentAnswerBlock,
    AgentAnswerItem,
    AgentFinalAnswer,
    FinalAuditResult,
    FinalAuditVerdict,
)
from app.services.answer import (
    assemble_agent_answer,
    build_error_answer,
    build_refusal_answer,
)
from app.services.citation import validate_agent_answer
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


def test_agent_answer_cites_a_retrieved_chunk_once_for_multiple_items():
    chunk = make_chunk()
    agent_answer = AgentFinalAnswer(
        blocks=[
            AgentAnswerBlock(
                type="paragraph",
                items=[
                    AgentAnswerItem(
                        text="退款申请需要在签收后 7 天内提出", hit_ids=["h1"]
                    ),
                    AgentAnswerItem(
                        text="退款到账时间为 3 个工作日", hit_ids=["h1"]
                    ),
                ],
            )
        ]
    )
    outcome = validate_agent_answer(agent_answer, {"h1": chunk})
    assert len(outcome.items) == 2
    assert not outcome.invalid_hit_refs
    assert all(item.citations[0].quote == chunk.content for item in outcome.items)

    audit = FinalAuditResult(
        verdicts=[
            FinalAuditVerdict(item_id=item.id, supported="yes", relevant=True)
            for item in outcome.items
        ],
        sufficient="full",
    )
    final = assemble_agent_answer(
        "trace-1", outcome.items, audit, [], dropped_count=0
    )
    assert len(final.citations) == 1
    assert final.claims[0].citation_numbers == [1]
    assert final.claims[1].citation_numbers == [1]
    assert final.answer_text == (
        "退款申请需要在签收后 7 天内提出[1]。退款到账时间为 3 个工作日[1]。"
    )
    assert final.answer_blocks[0].items[0].citation_numbers == [1]


def test_agent_answer_list_rendering_and_invalid_hit_refs():
    chunk = make_chunk()
    agent_answer = AgentFinalAnswer(
        blocks=[
            AgentAnswerBlock(
                type="list",
                items=[
                    AgentAnswerItem(text="第一点", hit_ids=["h1"]),
                    AgentAnswerItem(text="第二点", hit_ids=["h999"]),
                ],
            )
        ]
    )
    outcome = validate_agent_answer(agent_answer, {"h1": chunk})
    assert [item.text for item in outcome.items] == ["第一点"]
    assert outcome.dropped_items[0]["reason"] == "NO_RETRIEVED_HIT"
    assert outcome.invalid_hit_refs[0]["hit_id"] == "h999"

    audit = FinalAuditResult(
        verdicts=[FinalAuditVerdict(item_id="a1", supported="yes", relevant=True)],
        sufficient="full",
    )
    final = assemble_agent_answer(
        "trace-1", outcome.items, audit, [], dropped_count=1
    )
    assert final.status == "partial"
    assert final.answer_text == "- 第一点[1]。"


def test_agent_answer_partial_unknown_and_audit_missing_parts():
    chunk = make_chunk()
    agent_answer = AgentFinalAnswer(
        blocks=[
            AgentAnswerBlock(
                type="paragraph",
                items=[AgentAnswerItem(text="退款到账时间为 3 个工作日", hit_ids=["h1"])],
            )
        ]
    )
    outcome = validate_agent_answer(agent_answer, {"h1": chunk})
    audit = FinalAuditResult(
        verdicts=[
            FinalAuditVerdict(item_id="a1", supported="yes", relevant=True)
        ],
        sufficient="partial",
        missing_parts=["发票时间"],
    )
    final = assemble_agent_answer(
        "trace-1",
        outcome.items,
        audit,
        [],
        dropped_count=0,
    )
    assert final.status == "partial"
    assert "退款到账时间为 3 个工作日[1]。" in final.answer_text
    assert "关于发票时间，不知道" in final.answer_text
    assert final.unknown_parts


def test_refusal_and_error_answers():
    refused = build_refusal_answer("trace-1", "NO_TRUSTED_EVIDENCE")
    assert refused.status == "refused"
    assert refused.answer_text.startswith("不知道。")
    assert refused.refusal_reason == "NO_TRUSTED_EVIDENCE"
    errored = build_error_answer("trace-1")
    assert errored.status == "error"
    assert errored.answer_text.startswith("不知道。")
    assert errored.refusal_reason == "run_error"
