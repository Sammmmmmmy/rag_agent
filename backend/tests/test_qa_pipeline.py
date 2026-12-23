from __future__ import annotations

from app.services.ingestion import IncomingFile
from tests.fakes import FakeChatClient, build_test_services


REFUND_DOC = (
    "# 退款\n"
    "退款需要在签收后 7 天内申请。\n"
    "退款通常在 3 个工作日内到账。\n"
)


def import_refund(services) -> None:
    services.documents.import_files(
        [IncomingFile("refund.md", REFUND_DOC.encode())]
    )


def test_qa_pipeline_answers_with_citation_and_trace(tmp_path):
    chat = FakeChatClient()
    services, _, _, _ = build_test_services(tmp_path, chat=chat)
    import_refund(services)

    final = services.qa.answer("退款需要多久？")
    assert final.status == "answered"
    assert final.answer_text == "退款需要在签收后 7 天内申请[1]。"
    assert final.claims
    assert final.citations
    citation = final.citations[0]
    assert citation.doc_name == "refund.md"
    assert citation.quote == "退款需要在签收后 7 天内申请。"
    assert citation.char_start < citation.char_end

    trace = services.traces.get(final.trace_id)
    assert trace is not None
    assert trace.final_answer is not None
    assert trace.final_answer.status == "answered"
    event_types = [event.type for event in trace.events]
    for expected in [
        "question_received",
        "agent_model_call",
        "tool_call",
        "tool_result",
        "evidence_verification",
        "evidence_gate",
        "synthesis",
        "citation_check",
        "claim_verification",
        "claim_filter",
        "final_answer",
    ]:
        assert expected in event_types
    assert trace.token_usage.get("total_tokens", 0) > 0
    assert "agent" in trace.prompt_versions
    assert "fake-agent" in trace.model_ids


def test_qa_pipeline_refuses_without_trusted_evidence(tmp_path):
    services, chat, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(evidence_mode="none")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "refused"
    assert final.refusal_reason == "NO_TRUSTED_EVIDENCE"
    assert final.answer_text.startswith("不知道。")
    trace = services.traces.get(final.trace_id)
    assert trace is not None
    assert any(event.type == "refusal" for event in trace.events)
    assert "claim_verification" not in {event.type for event in trace.events}


def test_qa_pipeline_refuses_on_conflicting_evidence(tmp_path):
    services, _, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(evidence_mode="conflict")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "refused"
    assert final.refusal_reason == "CONFLICTING_EVIDENCE"


def test_qa_pipeline_empty_knowledge_base_does_not_call_models(tmp_path):
    chat = FakeChatClient()
    services, _, _, _ = build_test_services(tmp_path, chat=chat)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "refused"
    assert final.refusal_reason == "NO_RETRIEVED_CHUNKS"
    assert chat.calls == []


def test_qa_pipeline_limits_search_to_three_rounds(tmp_path):
    chat = FakeChatClient(agent_queries=["退款", "到账", "政策", "额外查询"])
    services, _, _, _ = build_test_services(tmp_path, chat=chat)
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "answered"
    agent_calls = [call for call in chat.calls if call["stage"] == "agent"]
    assert len(agent_calls) == 3
    assert chat.agent_queries == ["额外查询"]


def test_qa_pipeline_refuses_when_citations_are_invalid(tmp_path):
    services, _, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(synthesis_mode="bad_quote")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "refused"
    assert final.refusal_reason == "ALL_CITATIONS_INVALID"


def test_qa_pipeline_refuses_when_claim_is_unsupported(tmp_path):
    services, _, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(claim_mode="no")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "refused"
    assert final.refusal_reason == "NO_SUPPORTED_CLAIMS"


def test_qa_pipeline_partial_answer_keeps_unknown_part(tmp_path):
    services, _, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(synthesis_mode="partial")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "partial"
    assert "关于未覆盖的子问题，不知道" in final.answer_text
    assert final.unknown_parts


def test_qa_pipeline_records_run_error(tmp_path):
    services, _, _, _ = build_test_services(
        tmp_path, chat=FakeChatClient(fail_stage="evidence")
    )
    import_refund(services)
    final = services.qa.answer("退款需要多久？")
    assert final.status == "error"
    assert final.refusal_reason == "run_error"
    assert final.answer_text.startswith("不知道。")
    trace = services.traces.get(final.trace_id)
    assert trace is not None
    assert any(event.type == "run_error" for event in trace.events)
