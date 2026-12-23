from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from app.container import build_services
from app.evaluation.metrics import (
    direct_retrieval_metrics,
    ndcg_at_k,
    ratio_metric,
    wilson_interval,
)
from app.evaluation.runner import run_evaluation, select_review_sample
from app.evaluation.schema import load_eval_set
from app.services.clients import ChatResult
from tests.fakes import (
    FakeChatClient,
    FakeReranker,
    HashingEmbedder,
    make_settings,
)

ROOT = Path(__file__).resolve().parents[2]


class FakeJudgeChat:
    def __init__(self):
        self.calls = 0

    def chat(
        self,
        messages,
        *,
        tools=None,
        tool_choice=None,
        response_format=None,
        temperature=None,
        max_tokens=None,
    ) -> ChatResult:
        self.calls += 1
        system = str(messages[0].get("content", ""))
        user = str(messages[-1].get("content", ""))
        data = json.loads(user)
        if "0/1 判定" in system:
            status = data["final_answer"]["status"]
            answered = status != "refused"
            payload = {
                "unsupported_item": answered,
                "hallucinated_answer": answered,
                "unsupported_subquestion_answered": bool(
                    data.get("unsupported_subquestions")
                )
                and answered,
                "reason": "fake gate judge",
            }
        elif "覆盖情况" in system:
            payload = {
                "key_points": [
                    {"id": point["id"], "score": 2, "reason": "fake full coverage"}
                    for point in data.get("required_key_points", [])
                ],
                "unsupported_subquestions_refused": True,
                "reason": "fake answer judge",
            }
        elif "supported_by_citations" in system:
            claims = []
            for claim in data.get("displayed_claims", []):
                claims.append(
                    {
                        "claim_id": claim["claim_id"],
                        "supported_by_citations": True,
                        "supported_by_retrieved_context": True,
                        "citations": [
                            {
                                "chunk_id": citation["chunk_id"],
                                "quote": citation["quote"],
                                "supports": True,
                            }
                            for citation in claim.get("citations", [])
                        ],
                        "reason": "fake support judge",
                    }
                )
            payload = {"claims": claims, "reason": "fake support judge"}
        else:
            raise AssertionError(f"unknown judge stage: {system[:80]}")
        return ChatResult(
            message={"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            model="fake-judge",
            finish_reason="stop",
        )


def test_eval_set_loading_and_shape():
    eval_set = load_eval_set(ROOT / "data" / "eval" / "rag_eval_set.yaml")
    assert len(eval_set.questions) == 30
    assert len(eval_set.full) == 18
    assert len(eval_set.partial) == 2
    assert len(eval_set.unanswerable) == 10
    sample = select_review_sample(eval_set)
    assert len(sample) == 17
    full_ids = {question.id for question in eval_set.full}
    selected_full = [question_id for question_id in sample if question_id in full_ids]
    assert len(selected_full) == 5
    full_by_id = {question.id: question for question in eval_set.full}
    assert {full_by_id[question_id].subtype for question_id in selected_full} == {
        "single_chunk",
        "multi_chunk",
        "multi_doc",
    }


def test_retrieval_metrics_and_wilson():
    interval = wilson_interval(0, 10)
    assert interval is not None
    assert interval[0] == 0
    assert interval[1] == pytest.approx(0.2775, abs=0.002)
    ratio = ratio_metric(3, 4)
    assert ratio["value"] == 0.75
    assert ratio["numerator"] == 3

    from app.evaluation.metrics import GoldMapping

    mapping = GoldMapping(
        required_evidence_chunks={"E1": ("chunk-a",)},
        supporting_evidence_chunks={"E2": ("chunk-b",)},
        required_chunk_ids=frozenset({"chunk-a"}),
        supporting_chunk_ids=frozenset({"chunk-b"}),
    )
    metrics = direct_retrieval_metrics(["chunk-b", "chunk-a"], mapping)
    assert metrics["hit_at_5"] is True
    assert metrics["mrr"] == 0.5
    assert metrics["ndcg_at_5"] is not None
    assert 0 < metrics["ndcg_at_5"] < 1
    assert ndcg_at_k(["chunk-b", "chunk-a"], {"chunk-a": 2, "chunk-b": 1}, 5) == metrics["ndcg_at_5"]


def test_eval_runner_with_fake_generation_and_judge(tmp_path):
    settings = make_settings(
        tmp_path,
        chunk_target_chars=500,
        chunk_max_chars=800,
        chunk_overlap_chars=80,
    )
    chat = FakeChatClient(agent_queries=["退款"] * (30 * 3))
    services = build_services(
        settings,
        chat_client=chat,
        embedding_client=HashingEmbedder(),
        rerank_client=FakeReranker(),
    )
    eval_set = load_eval_set(ROOT / "data" / "eval" / "rag_eval_set.yaml")
    output_dir = tmp_path / "eval"
    report = run_evaluation(
        services,
        eval_set,
        docs_dir=ROOT / "data" / "demo_docs",
        judge_chat=FakeJudgeChat(),
        runs=1,
        output_dir=output_dir,
    )
    assert (output_dir / "report.json").exists()
    assert (output_dir / "report.md").exists()
    assert (output_dir / "traces.jsonl").exists()
    assert (output_dir / "review-run-1.csv").exists()
    assert len(report["runs"]) == 1
    assert len(report["metadata"]["review_sample"]) == 17
    assert report["baseline_passed"] is False
    run = report["runs"][0]
    assert report["metadata"]["config"]["rerank_return_raw_scores"] is True
    assert report["metadata"]["config"]["rerank_candidate_top_n"] == "all RRF candidates (len(rrf_order))"
    assert "mrr_at_5" in run["soft"]["retrieval"]
    assert "mrr_at_10" not in run["soft"]["retrieval"]
    assert "mrr_at_5" in run["soft_targets"]
    assert "mrr_at_10" not in run["soft_targets"]
    assert run["hard_gate"]["unsupported_items"]["count"] == 12
    assert run["hard_gate"]["hallucinated_answers"]["count"] == 10
    assert run["hard_gate"]["citation_structure_validity"]["invalid"] == 0
    assert run["hard_gate"]["claim_citation_coverage"]["claims_without_citation"] == 0
    assert run["soft"]["retrieval"]["evidence_recall_agent_union"]["denominator"] > 0
    assert chat.agent_queries == []
    with (output_dir / "review-run-1.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        first_review_row = next(reader)
    for column in [
        "human_label",
        "human_unsupported_item",
        "human_hallucinated_answer",
        "human_unsupported_subquestion_answered",
        "human_notes",
    ]:
        assert column in fieldnames
    assert first_review_row["human_label"] == ""
