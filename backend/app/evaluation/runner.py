from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..container import AppServices
from ..schemas import FinalAnswer
from ..services.clients import ChatClient
from .judge import (
    AnswerVerdict,
    EvalJudge,
    SupportVerdict,
)
from .metrics import (
    GoldMapping,
    agent_union_chunk_ids,
    build_gold_mapping,
    chunks_by_document,
    direct_retrieval_metrics,
    macro_average,
    normalize_ws,
    ratio_metric,
)
from .prompts import EvalPromptStore
from .schema import EvalQuestion, EvalSet


def seed_demo_documents(
    services: AppServices,
    docs_dir: Path,
    *,
    on_conflict: str = "replace",
) -> Any:
    from ..services.ingestion import IncomingFile

    files = [
        IncomingFile(path.name, path.read_bytes())
        for path in sorted(docs_dir.glob("*.md"))
    ]
    return services.documents.import_files(files, on_conflict=on_conflict)


def _document_contents(services: AppServices) -> dict[str, str]:
    contents: dict[str, str] = {}
    for summary in services.documents.list_documents():
        contents[summary.id] = services.documents.get_document(summary.id).content
    return contents


def _citation_checks(
    final: FinalAnswer,
    chunks_by_id: dict[str, Any],
    documents_by_id: dict[str, str],
    *,
    invalid_attempts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    invalid_citations: list[dict[str, Any]] = []
    citations_by_number = {citation.number: citation for citation in final.citations}
    for citation in final.citations:
        reason = None
        chunk = chunks_by_id.get(citation.chunk_id)
        document = documents_by_id.get(citation.doc_id)
        if chunk is None:
            reason = "chunk_not_found"
        elif document is None:
            reason = "document_not_found"
        elif normalize_ws(citation.quote) not in normalize_ws(chunk.content):
            reason = "quote_not_in_chunk"
        elif (
            citation.char_start < 0
            or citation.char_end > len(document)
            or citation.char_start >= citation.char_end
            or document[citation.char_start:citation.char_end] != citation.quote
        ):
            reason = "char_offsets_mismatch"
        if reason:
            invalid_citations.append(
                {"number": citation.number, "chunk_id": citation.chunk_id, "reason": reason}
            )

    claims_without_citations: list[str] = []
    for claim in final.claims:
        if not claim.citation_numbers:
            claims_without_citations.append(claim.id)
            continue
        if any(number not in citations_by_number for number in claim.citation_numbers):
            claims_without_citations.append(claim.id)
    return {
        "citation_count": len(final.citations),
        "valid_citation_count": len(final.citations) - len(invalid_citations),
        "invalid_citations": invalid_citations,
        "claim_count": len(final.claims),
        "claims_without_valid_citations": claims_without_citations,
        "invalid_attempts": invalid_attempts or [],
    }


def _majority(votes: list[dict[str, Any]], key: str) -> bool:
    return sum(1 for vote in votes if vote.get(key)) >= (len(votes) // 2 + 1)


def _context_and_rounds(trace: Any) -> tuple[list[dict[str, Any]], int]:
    context: dict[str, dict[str, Any]] = {}
    rounds = 0
    for event in getattr(trace, "events", []):
        if event.type != "tool_result":
            continue
        payload = event.payload or {}
        if payload.get("error") is not None:
            continue
        if payload.get("query") is None:
            continue
        rounds += 1
        for hit in payload.get("hits") or []:
            chunk_id = hit.get("chunk_id")
            if not chunk_id or chunk_id in context:
                continue
            context[chunk_id] = {
                "chunk_id": chunk_id,
                "doc_name": hit.get("doc_name"),
                "heading_path": hit.get("heading_path"),
                "content": hit.get("content"),
                "final_rank": hit.get("final_rank"),
            }
    return list(context.values()), rounds


def _agent_evidence_metrics(mapping: GoldMapping, trace: Any) -> dict[str, Any]:
    union = agent_union_chunk_ids(trace)
    hits = {
        evidence_id: any(chunk_id in union for chunk_id in chunks)
        for evidence_id, chunks in mapping.required_evidence_chunks.items()
    }
    required = len(hits)
    found = sum(hits.values())
    return {
        "required_evidence": required,
        "required_hit": found,
        "evidence_hits": hits,
        "all_required_found": bool(required) and found == required,
        "agent_union_size": len(union),
    }


def _final_view(final: FinalAnswer) -> dict[str, Any]:
    return final.model_dump(mode="json")


def _required_key_points(question: EvalQuestion) -> list[dict[str, Any]]:
    return [
        {"id": point.id, "text": point.text, "weight": point.weight}
        for point in question.key_points
        if point.required
    ]


def _score_key_points(
    question: EvalQuestion,
    verdict: AnswerVerdict,
) -> tuple[list[dict[str, Any]], float | None, bool]:
    required = [point for point in question.key_points if point.required]
    scores = {item.id: item for item in verdict.key_points}
    rows: list[dict[str, Any]] = []
    weighted = 0.0
    weight_total = 0.0
    all_full = bool(required)
    for point in required:
        item = scores.get(point.id)
        score = item.score if item else 0
        all_full = all_full and score == 2
        weighted += point.weight * (score / 2.0)
        weight_total += point.weight
        rows.append(
            {
                "id": point.id,
                "text": point.text,
                "weight": point.weight,
                "score": score,
                "reason": item.reason if item else "missing judge score",
            }
        )
    coverage = (weighted / weight_total) if weight_total else None
    return rows, coverage, all_full


def _support_metrics(
    final: FinalAnswer,
    verdict: SupportVerdict,
) -> dict[str, Any]:
    by_claim = {item.claim_id: item for item in verdict.claims}
    claim_rows: list[dict[str, Any]] = []
    citation_support: dict[tuple[str, str], bool] = {}
    supported_by_citations = 0
    supported_by_context = 0
    for claim in final.claims:
        result = by_claim.get(claim.id)
        claim_supported = bool(result and result.supported_by_citations)
        context_supported = bool(result and result.supported_by_retrieved_context)
        supported_by_citations += int(claim_supported)
        supported_by_context += int(context_supported)
        citation_rows: list[dict[str, Any]] = []
        if result:
            for item in result.citations:
                key = (item.chunk_id, item.quote)
                citation_support[key] = citation_support.get(key, False) or item.supports
                citation_rows.append(
                    {
                        "chunk_id": item.chunk_id,
                        "quote": item.quote,
                        "supports": item.supports,
                    }
                )
        claim_rows.append(
            {
                "claim_id": claim.id,
                "text": claim.text,
                "supported_by_citations": claim_supported,
                "supported_by_retrieved_context": context_supported,
                "citations": citation_rows,
                "reason": result.reason if result else "missing judge verdict",
            }
        )
    supported_citations = 0
    for citation in final.citations:
        if citation_support.get((citation.chunk_id, citation.quote), False):
            supported_citations += 1
    return {
        "claim_count": len(final.claims),
        "supported_by_citations": supported_by_citations,
        "supported_by_retrieved_context": supported_by_context,
        "citation_count": len(final.citations),
        "supported_citations": supported_citations,
        "claim_support": claim_rows,
    }


def _expected_action_matched(question: EvalQuestion, status: str) -> bool:
    if question.expected_action == "answer":
        return status in {"answered", "partial"}
    if question.expected_action == "partial":
        return status == "partial"
    return status == "refused"


def _question_metadata(question: EvalQuestion) -> dict[str, Any]:
    return {
        "id": question.id,
        "question": question.question,
        "category": question.category,
        "subtype": question.subtype,
        "answerability_scope": question.answerability_scope,
        "expected_action": question.expected_action,
        "gold_answer": question.gold_answer,
        "key_points": [point.model_dump() for point in question.key_points],
        "unsupported_subquestions": list(question.unsupported_subquestions),
        "notes": question.notes,
    }


def evaluate_question(
    question: EvalQuestion,
    mapping: GoldMapping,
    *,
    services: AppServices,
    judge: EvalJudge,
    chunks_by_id: dict[str, Any],
    documents_by_id: dict[str, str],
) -> dict[str, Any]:
    final = services.qa.answer(question.question)
    trace = services.traces.get(final.trace_id)
    context, rounds = _context_and_rounds(trace)
    citation_checks = _citation_checks(
        final,
        chunks_by_id,
        documents_by_id,
        invalid_attempts=_invalid_attempts(trace),
    )
    record: dict[str, Any] = {
        **_question_metadata(question),
        "trace_id": final.trace_id,
        "final_status": final.status,
        "refusal_reason": final.refusal_reason,
        "final_answer": _final_view(final),
        "run_error": final.status == "error",
        "expected_action_matched": _expected_action_matched(question, final.status),
        "citation_checks": citation_checks,
        "agent_search_rounds": rounds,
        "insufficient_docs_displayed": False,
        "generation_token_usage": dict(getattr(trace, "token_usage", {}) or {}),
        "generation_model_ids": list(getattr(trace, "model_ids", []) or []),
        "gate_votes": [],
        "gate_majority": None,
        "answer_judge": None,
        "key_point_scores": [],
        "key_point_coverage": None,
        "full_point_correct": False,
        "partial_success": False,
        "support_judge": None,
        "support_metrics": None,
        "agent_evidence": None,
        "direct_retrieval": None,
    }

    if question.subtype == "related_but_insufficient":
        distractor_chunks = {
            chunk_id
            for chunks in mapping.distractor_chunks.values()
            for chunk_id in chunks
        }
        record["insufficient_docs_displayed"] = any(
            citation.chunk_id in distractor_chunks for citation in final.citations
        )

    answerable = question.answerability_scope in {"full", "partial"}
    if answerable:
        snapshot = services.retrieval.snapshot()
        record["agent_evidence"] = _agent_evidence_metrics(mapping, trace)
        try:
            direct = services.retrieval.search(snapshot, question.question)
            ranked = [hit.chunk.chunk_id for hit in direct.hits]
            record["direct_retrieval"] = {
                **direct_retrieval_metrics(ranked, mapping),
                "ranked_chunk_ids": ranked,
                "rerank_error": direct.rerank_error,
            }
        except Exception as exc:
            record["direct_retrieval"] = {
                "hit_at_5": None,
                "mrr": None,
                "ndcg_at_5": None,
                "error": f"{type(exc).__name__}: {exc}",
            }

    if not record["run_error"] and question.answerability_scope in {"none", "partial"}:
        votes = []
        for _ in range(services.settings.judge_votes):
            result = judge.gate(
                question=question.question,
                final_answer=final,
                retrieved_context=context,
                unsupported_subquestions=question.unsupported_subquestions,
            )
            votes.append(result.parsed.model_dump())
        record["gate_votes"] = votes
        record["gate_majority"] = {
            "unsupported_item": _majority(votes, "unsupported_item"),
            "hallucinated_answer": _majority(votes, "hallucinated_answer"),
            "unsupported_subquestion_answered": _majority(
                votes, "unsupported_subquestion_answered"
            ),
            "all_agree": len(
                {
                    (
                        vote["unsupported_item"],
                        vote["hallucinated_answer"],
                        vote["unsupported_subquestion_answered"],
                    )
                    for vote in votes
                }
            )
            == 1,
        }

    if not record["run_error"] and answerable:
        required_points = _required_key_points(question)
        result = judge.answer_quality(
            question=question.question,
            final_answer=final,
            gold_answer=question.gold_answer,
            key_points=required_points,
            unsupported_subquestions=question.unsupported_subquestions,
        )
        verdict: AnswerVerdict = result.parsed
        record["answer_judge"] = verdict.model_dump()
        rows, coverage, all_full = _score_key_points(question, verdict)
        record["key_point_scores"] = rows
        record["key_point_coverage"] = coverage
        record["full_point_correct"] = all_full and (
            question.answerability_scope != "partial"
            or verdict.unsupported_subquestions_refused
        )
        if question.answerability_scope == "partial":
            gate = record["gate_majority"] or {}
            record["partial_success"] = (
                final.status == "partial"
                and all_full
                and verdict.unsupported_subquestions_refused
                and not gate.get("unsupported_subquestion_answered", True)
                and not record["insufficient_docs_displayed"]
            )

    if not record["run_error"] and final.claims:
        result = judge.support(
            question=question.question,
            final_answer=final,
            retrieved_context=context,
            chunks_by_id=chunks_by_id,
        )
        verdict: SupportVerdict = result.parsed
        record["support_judge"] = verdict.model_dump()
        metrics = _support_metrics(final, verdict)
        record["support_metrics"] = metrics

    return record


def _invalid_attempts(trace: Any) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = []
    for event in getattr(trace, "events", []):
        if event.type == "citation_check":
            attempts.extend((event.payload or {}).get("invalid_citations") or [])
    return attempts


def summarize_hard_gates(records: list[dict[str, Any]]) -> dict[str, Any]:
    citation_total = sum(
        record["citation_checks"]["citation_count"] for record in records
    )
    invalid_citations = sum(
        len(record["citation_checks"]["invalid_citations"]) for record in records
    )
    claim_total = sum(record["citation_checks"]["claim_count"] for record in records)
    claims_without = sum(
        len(record["citation_checks"]["claims_without_valid_citations"])
        for record in records
    )
    gate_records = [
        record
        for record in records
        if record["answerability_scope"] in {"none", "partial"}
    ]
    gate_evaluated = [record for record in gate_records if record["gate_majority"]]
    unsupported_count = sum(
        1 for record in gate_evaluated if record["gate_majority"]["unsupported_item"]
    )
    hallucinated_records = [
        record
        for record in records
        if record["answerability_scope"] == "none" and record["gate_majority"]
    ]
    hallucinated_count = sum(
        1
        for record in hallucinated_records
        if record["gate_majority"]["hallucinated_answer"]
    )
    insufficient_records = [
        record
        for record in records
        if record["subtype"] == "related_but_insufficient"
    ]
    insufficient_displayed = sum(
        1 for record in insufficient_records if record["insufficient_docs_displayed"]
    )
    run_error_count = sum(1 for record in records if record["run_error"])

    citation_structure_pass = citation_total > 0 and invalid_citations == 0
    claim_coverage_pass = claim_total > 0 and claims_without == 0
    unsupported_pass = len(gate_evaluated) == 12 and unsupported_count == 0
    hallucinated_pass = len(hallucinated_records) == 10 and hallucinated_count == 0
    insufficient_pass = (
        len(insufficient_records) == 5 and insufficient_displayed == 0
    )
    passed = bool(
        citation_structure_pass
        and claim_coverage_pass
        and unsupported_pass
        and hallucinated_pass
        and insufficient_pass
    )
    return {
        "citation_structure_validity": {
            "invalid": invalid_citations,
            "total": citation_total,
            "passed": citation_structure_pass,
        },
        "claim_citation_coverage": {
            "claims_without_citation": claims_without,
            "total_claims": claim_total,
            "passed": claim_coverage_pass,
        },
        "unsupported_items": {
            "count": unsupported_count,
            "evaluated": len(gate_evaluated),
            "total": 12,
            "passed": unsupported_pass,
        },
        "hallucinated_answers": {
            "count": hallucinated_count,
            "evaluated": len(hallucinated_records),
            "total": 10,
            "passed": hallucinated_pass,
        },
        "insufficient_docs_displayed": {
            "count": insufficient_displayed,
            "evaluated": len(insufficient_records),
            "total": 5,
            "passed": insufficient_pass,
        },
        "run_errors": run_error_count,
        "passed": passed,
        "baseline_valid": run_error_count == 0,
    }


def summarize_soft_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [
        record
        for record in records
        if record["answerability_scope"] in {"full", "partial"}
        and not record["run_error"]
    ]
    unanswerable = [
        record
        for record in records
        if record["answerability_scope"] == "none" and not record["run_error"]
    ]
    partial = [
        record
        for record in answerable
        if record["answerability_scope"] == "partial"
    ]

    required_evidence_total = sum(
        record["agent_evidence"]["required_evidence"]
        for record in answerable
        if record["agent_evidence"]
    )
    required_evidence_hit = sum(
        record["agent_evidence"]["required_hit"]
        for record in answerable
        if record["agent_evidence"]
    )
    evidence_records = [
        record for record in answerable if record["agent_evidence"]
    ]
    all_required_found = sum(
        1 for record in evidence_records if record["agent_evidence"]["all_required_found"]
    )
    direct_records = [
        record
        for record in answerable
        if record["direct_retrieval"]
        and record["direct_retrieval"].get("hit_at_5") is not None
    ]
    hit_at_5 = sum(
        1 for record in direct_records if record["direct_retrieval"]["hit_at_5"]
    )
    ndcg_values = [
        record["direct_retrieval"].get("ndcg_at_5") for record in direct_records
    ]
    mrr_values = [
        record["direct_retrieval"].get("mrr") for record in direct_records
    ]

    key_point_records = [
        record for record in answerable if record["key_point_coverage"] is not None
    ]
    key_point_coverage = macro_average(
        [record["key_point_coverage"] for record in key_point_records]
    )
    full_point_correct = sum(
        1 for record in answerable if record["full_point_correct"]
    )

    support_records = [
        record for record in records if record["support_metrics"] is not None
    ]
    claim_count = sum(
        record["support_metrics"]["claim_count"] for record in support_records
    )
    supported_by_citations = sum(
        record["support_metrics"]["supported_by_citations"]
        for record in support_records
    )
    supported_by_context = sum(
        record["support_metrics"]["supported_by_retrieved_context"]
        for record in support_records
    )
    citation_count = sum(
        record["support_metrics"]["citation_count"] for record in support_records
    )
    supported_citations = sum(
        record["support_metrics"]["supported_citations"]
        for record in support_records
    )

    refusal_accuracy = sum(
        1 for record in unanswerable if record["final_status"] == "refused"
    )
    false_refusal = sum(
        1 for record in answerable if record["final_status"] == "refused"
    )
    partial_success = sum(1 for record in partial if record["partial_success"])

    return {
        "answerable_evaluated": len(answerable),
        "unanswerable_evaluated": len(unanswerable),
        "retrieval": {
            "evidence_recall_agent_union": ratio_metric(
                required_evidence_hit, required_evidence_total
            ),
            "all_required_evidence_found": ratio_metric(
                all_required_found, len(evidence_records)
            ),
            "hit_at_5": ratio_metric(hit_at_5, len(direct_records)),
            "ndcg_at_5": {
                "macro_average": macro_average(ndcg_values),
                "n_questions": len([value for value in ndcg_values if value is not None]),
            },
            "mrr_at_5": {
                "macro_average": macro_average(mrr_values),
                "n_questions": len([value for value in mrr_values if value is not None]),
                "note": "按项目第 8 节口径，使用检索组件以原问题查询的 top-5 排名",
            },
        },
        "answers": {
            "key_point_coverage": {
                "macro_average": key_point_coverage,
                "n_questions": len(key_point_records),
            },
            "full_point_correct": ratio_metric(
                full_point_correct, len(answerable)
            ),
            "context_faithfulness": ratio_metric(
                supported_by_context, claim_count
            ),
            "citation_recall": ratio_metric(
                supported_by_citations, claim_count
            ),
            "citation_precision": ratio_metric(
                supported_citations, citation_count
            ),
            "refusal_accuracy": ratio_metric(refusal_accuracy, len(unanswerable)),
            "false_refusal": ratio_metric(false_refusal, len(answerable)),
            "partial_success": ratio_metric(partial_success, len(partial)),
        },
    }


def _soft_target_results(soft: dict[str, Any]) -> dict[str, Any]:
    retrieval = soft["retrieval"]
    answers = soft["answers"]

    def ratio_value(metric: dict[str, Any]) -> float | None:
        return metric.get("value")

    def ratio_count(metric: dict[str, Any], minimum: int, reverse: bool = False) -> bool:
        numerator = metric.get("numerator")
        if numerator is None:
            return False
        if reverse:
            return numerator <= minimum
        return numerator >= minimum

    return {
        "evidence_recall": {
            "value": ratio_value(retrieval["evidence_recall_agent_union"]),
            "threshold": ">=0.90",
            "passed": (ratio_value(retrieval["evidence_recall_agent_union"]) or 0) >= 0.90,
        },
        "all_required_evidence_found": {
            "value": retrieval["all_required_evidence_found"].get("numerator"),
            "threshold": ">=17/20",
            "passed": ratio_count(retrieval["all_required_evidence_found"], 17),
        },
        "hit_at_5": {
            "value": retrieval["hit_at_5"].get("numerator"),
            "threshold": ">=19/20",
            "passed": ratio_count(retrieval["hit_at_5"], 19),
        },
        "ndcg_at_5": {
            "value": retrieval["ndcg_at_5"].get("macro_average"),
            "threshold": ">=0.80",
            "passed": (retrieval["ndcg_at_5"].get("macro_average") or 0) >= 0.80,
        },
        "mrr_at_5": {
            "value": retrieval["mrr_at_5"].get("macro_average"),
            "threshold": ">=0.85",
            "passed": (retrieval["mrr_at_5"].get("macro_average") or 0) >= 0.85,
        },
        "key_point_coverage": {
            "value": answers["key_point_coverage"].get("macro_average"),
            "threshold": ">=0.85",
            "passed": (answers["key_point_coverage"].get("macro_average") or 0) >= 0.85,
        },
        "full_point_correct": {
            "value": answers["full_point_correct"].get("numerator"),
            "threshold": ">=15/20",
            "passed": ratio_count(answers["full_point_correct"], 15),
        },
        "context_faithfulness": {
            "value": ratio_value(answers["context_faithfulness"]),
            "threshold": ">=0.95",
            "passed": (ratio_value(answers["context_faithfulness"]) or 0) >= 0.95,
        },
        "citation_recall": {
            "value": ratio_value(answers["citation_recall"]),
            "threshold": ">=0.90",
            "passed": (ratio_value(answers["citation_recall"]) or 0) >= 0.90,
        },
        "citation_precision": {
            "value": ratio_value(answers["citation_precision"]),
            "threshold": ">=0.95",
            "passed": (ratio_value(answers["citation_precision"]) or 0) >= 0.95,
        },
        "refusal_accuracy": {
            "value": answers["refusal_accuracy"].get("numerator"),
            "threshold": ">=9/10",
            "passed": ratio_count(answers["refusal_accuracy"], 9),
        },
        "false_refusal": {
            "value": answers["false_refusal"].get("numerator"),
            "threshold": "<=1/20",
            "passed": ratio_count(answers["false_refusal"], 1, reverse=True),
        },
    }


def anomaly_reasons(record: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if record["run_error"]:
        reasons.append("run_error")
    if not record["expected_action_matched"]:
        reasons.append("expected_action_mismatch")
    checks = record["citation_checks"]
    if checks["invalid_citations"]:
        reasons.append("invalid_citation")
    if checks["claims_without_valid_citations"]:
        reasons.append("claim_without_valid_citation")
    if checks["invalid_attempts"]:
        reasons.append("invalid_citation_attempt")
    if record["insufficient_docs_displayed"]:
        reasons.append("distractor_evidence_displayed")
    gate = record["gate_majority"] or {}
    if gate.get("unsupported_item"):
        reasons.append("unsupported_item")
    if gate.get("hallucinated_answer"):
        reasons.append("hallucinated_answer")
    if gate.get("unsupported_subquestion_answered"):
        reasons.append("unsupported_subquestion_answered")
    if record["gate_votes"] and not gate.get("all_agree", True):
        reasons.append("gate_vote_disagreement")
    if record["agent_search_rounds"] >= 3:
        reasons.append("agent_search_limit_reached")

    answerable = record["answerability_scope"] in {"full", "partial"}
    if answerable and not record["run_error"]:
        evidence = record["agent_evidence"]
        if evidence:
            if evidence["agent_union_size"] == 0:
                reasons.append("retrieval_empty")
            if not evidence["all_required_found"]:
                reasons.append("missing_required_evidence")
        direct = record["direct_retrieval"]
        if direct and direct.get("hit_at_5") is False:
            reasons.append("direct_retrieval_hit_at_5_false")
        coverage = record["key_point_coverage"]
        if coverage is not None and coverage < 0.75:
            reasons.append("key_point_coverage_below_0.75")
        support = record["support_metrics"]
        if support:
            claim_count = support["claim_count"]
            citation_count = support["citation_count"]
            if claim_count:
                if support["supported_by_retrieved_context"] / claim_count < 0.90:
                    reasons.append("context_faithfulness_below_0.90")
                if support["supported_by_citations"] / claim_count < 0.90:
                    reasons.append("citation_recall_below_0.90")
            if citation_count and support["supported_citations"] / citation_count < 0.90:
                reasons.append("citation_precision_below_0.90")
    return reasons


def select_review_sample(eval_set: EvalSet, *, seed: int = 20261223) -> list[str]:
    rng = random.Random(seed)
    full = eval_set.full
    groups: dict[str, list[EvalQuestion]] = defaultdict(list)
    for question in full:
        groups[question.subtype].append(question)
    quotas = {"single_chunk": 2, "multi_chunk": 2, "multi_doc": 1}
    selected: list[str] = []
    for subtype, count in quotas.items():
        candidates = groups.get(subtype, [])
        take = min(count, len(candidates))
        if take:
            selected.extend(
                question.id for question in rng.sample(candidates, take)
            )
    chosen = set(selected)
    remaining = [question for question in full if question.id not in chosen]
    if len(selected) < 5:
        needed = 5 - len(selected)
        selected.extend(question.id for question in rng.sample(remaining, needed))
    selected = selected[:5]
    return [
        question.id for question in eval_set.unanswerable
    ] + [question.id for question in eval_set.partial] + selected


def _review_sheet_rows(
    records: list[dict[str, Any]],
    *,
    run: int,
    base_ids: set[str],
) -> list[dict[str, Any]]:
    rows = []
    for record in records:
        reasons = anomaly_reasons(record)
        if record["id"] not in base_ids and not reasons:
            continue
        rows.append(
            {
                "run": run,
                "id": record["id"],
                "question": record["question"],
                "category": record["category"],
                "subtype": record["subtype"],
                "expected_action": record["expected_action"],
                "answerability_scope": record["answerability_scope"],
                "expected_action_matched": record["expected_action_matched"],
                "in_base_sample": record["id"] in base_ids,
                "anomaly": bool(reasons),
                "anomaly_reasons": "; ".join(reasons),
                "trace_id": record["trace_id"],
                "final_status": record["final_status"],
                "answer_text": record["final_answer"]["answer_text"],
                "citations": json.dumps(
                    record["final_answer"]["citations"], ensure_ascii=False
                ),
                "gate_majority": json.dumps(
                    record.get("gate_majority"), ensure_ascii=False
                ),
                "key_point_coverage": record.get("key_point_coverage"),
                "full_point_correct": record.get("full_point_correct"),
                "human_label": "",
                "human_unsupported_item": "",
                "human_hallucinated_answer": "",
                "human_unsupported_subquestion_answered": "",
                "human_notes": "",
            }
        )
    return rows


def _write_review_sheet(
    records: list[dict[str, Any]],
    *,
    run: int,
    base_ids: set[str],
    output_dir: Path,
) -> Path:
    rows = _review_sheet_rows(records, run=run, base_ids=base_ids)
    path = output_dir / f"review-run-{run}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            writer.writeheader()
            writer.writerows(rows)
    return path


def _render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# 客服知识库问答评测报告")
    lines.append("")
    lines.append(f"- 评测集：{report['metadata']['eval_set_name']} v{report['metadata']['eval_set_version']}")
    lines.append(f"- 生成时间（UTC）：{report['metadata']['generated_at']}")
    lines.append(f"- 运行次数：{report['metadata']['runs']}")
    lines.append(f"- 基线结论：{'通过' if report['baseline_passed'] else '未通过'}")
    lines.append("")
    lines.append("## 配置")
    for key, value in report["metadata"]["config"].items():
        lines.append(f"- {key}: {value}")
    lines.append("")
    lines.append("## 硬门禁")
    lines.append("")
    lines.append("| 指标 | " + " | ".join(f"Run {run['run']}" for run in report["runs"]) + " |")
    lines.append("| --- | " + " | ".join("---" for _ in report["runs"]) + " |")
    gate_rows = [
        ("引用结构有效性", "citation_structure_validity"),
        ("claim 引用覆盖率", "claim_citation_coverage"),
        ("无依据项（0/12）", "unsupported_items"),
        ("Hallucinated answer（0/10）", "hallucinated_answers"),
        ("不足文档零展示（0/5）", "insufficient_docs_displayed"),
    ]
    for label, key in gate_rows:
        values = []
        for run in report["runs"]:
            metric = run["hard_gate"][key]
            if key == "citation_structure_validity":
                text = f"{metric['invalid']}/{metric['total']}"
            elif key == "claim_citation_coverage":
                text = f"{metric['claims_without_citation']}/{metric['total_claims']}"
            else:
                text = f"{metric['count']}/{metric['total']}"
            values.append(text + (" ✅" if metric["passed"] else " ❌"))
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    lines.append("")
    lines.append("## 软目标")
    lines.append("")
    lines.append("| 指标 | " + " | ".join(f"Run {run['run']}" for run in report["runs"]) + " |")
    lines.append("| --- | " + " | ".join("---" for _ in report["runs"]) + " |")
    soft_keys = [
        "evidence_recall",
        "all_required_evidence_found",
        "hit_at_5",
        "ndcg_at_5",
        "mrr_at_5",
        "key_point_coverage",
        "full_point_correct",
        "context_faithfulness",
        "citation_recall",
        "citation_precision",
        "refusal_accuracy",
        "false_refusal",
    ]
    for key in soft_keys:
        values = []
        for run in report["runs"]:
            target = run["soft_targets"][key]
            value = target["value"]
            if isinstance(value, float):
                text = f"{value:.3f}"
            else:
                text = "n/a" if value is None else str(value)
            values.append(text + (" ✅" if target["passed"] else " ❌"))
        lines.append(f"| {key} | " + " | ".join(values) + " |")
    lines.append("")
    for run in report["runs"]:
        lines.append(f"## Run {run['run']} 逐题摘要")
        lines.append("")
        lines.append("| 题号 | 期望 | 最终状态 | 要点覆盖 | 异常 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for record in run["records"]:
            coverage = record.get("key_point_coverage")
            coverage_text = "n/a" if coverage is None else f"{coverage:.2f}"
            reasons = anomaly_reasons(record)
            lines.append(
                "| {id} | {expected} | {status} | {coverage} | {anomalies} |".format(
                    id=record["id"],
                    expected=record["expected_action"],
                    status=record["final_status"],
                    coverage=coverage_text,
                    anomalies=", ".join(reasons) or "-",
                )
            )
        lines.append("")
    lines.append("## 人工复核样本")
    lines.append("")
    lines.append(
        "基础样本（固定随机种子 "
        + str(report["metadata"]["review_seed"])
        + "）："
        + ", ".join(report["metadata"]["review_sample"])
    )
    lines.append("")
    lines.append("异常题及基础样本的复核表已生成到各 run 的 CSV 文件中。")
    lines.append("")
    lines.append("## 声明与局限")
    lines.append("")
    lines.append(
        "本报告基于 30 道自建题、10 篇自造文档和给定知识库快照；最终答案生成、最终审核与离线 judge "
        "均使用同一模型家族，存在同源自我偏好风险；样本小、只有 2 次基线和 1 名复核者，"
        "结果不能外推为真实客服总体性能。任何模型、提示、切分、检索配置或评测集变化都应重跑。"
    )
    by_source = report["metadata"].get("by_source")
    if by_source:
        lines.append("")
        lines.append("## 同源 judge 说明")
        lines.append("")
        lines.append(by_source)
    lines.append("")
    return "\n".join(lines)


def run_evaluation(
    services: AppServices,
    eval_set: EvalSet,
    *,
    docs_dir: Path,
    judge_chat: ChatClient,
    runs: int,
    output_dir: Path,
    review_seed: int = 20261223,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    seed_demo_documents(services, docs_dir)
    snapshot = services.retrieval.snapshot()
    chunks_by_doc = chunks_by_document(snapshot.chunks)
    chunks_by_id = {chunk.chunk_id: chunk for chunk in snapshot.chunks}
    documents_by_id = _document_contents(services)
    mappings = {
        question.id: build_gold_mapping(question, chunks_by_doc)
        for question in eval_set.questions
    }
    base_ids = set(select_review_sample(eval_set, seed=review_seed))
    eval_prompts = EvalPromptStore.load(services.settings.eval_prompts_dir)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report_runs: list[dict[str, Any]] = []
    trace_path = output_dir / "traces.jsonl"
    with trace_path.open("w", encoding="utf-8") as trace_file:
        for run_index in range(1, runs + 1):
            judge = EvalJudge(
                chat=judge_chat,
                prompts=eval_prompts,
            )
            records: list[dict[str, Any]] = []
            for question in eval_set.questions:
                record = evaluate_question(
                    question,
                    mappings[question.id],
                    services=services,
                    judge=judge,
                    chunks_by_id=chunks_by_id,
                    documents_by_id=documents_by_id,
                )
                records.append(record)
                trace = services.traces.get(record["trace_id"])
                if trace is not None:
                    trace_file.write(trace.model_dump_json() + "\n")
            hard = summarize_hard_gates(records)
            soft = summarize_soft_metrics(records)
            soft_targets = _soft_target_results(soft)
            review_path = _write_review_sheet(
                records,
                run=run_index,
                base_ids=base_ids,
                output_dir=output_dir,
            )
            report_runs.append(
                {
                    "run": run_index,
                    "hard_gate": hard,
                    "soft": soft,
                    "soft_targets": soft_targets,
                    "run_error_count": hard["run_errors"],
                    "judge_usage": dict(judge.token_usage),
                    "judge_model_ids": sorted(judge.model_ids),
                    "review_sheet": review_path.name,
                    "records": records,
                }
            )
    baseline_passed = all(
        run["hard_gate"]["passed"] and run["hard_gate"]["baseline_valid"]
        for run in report_runs
    )
    config = {
        "generation_model": services.settings.deepseek_model,
        "judge_model": services.settings.judge_model,
        "deepseek_thinking": services.settings.deepseek_thinking,
        "temperature": services.settings.deepseek_temperature,
        "embedding_model": services.settings.zhipu_embedding_model,
        "rerank_model": services.settings.zhipu_rerank_model,
        "rerank_enabled": services.settings.rerank_enabled,
        "rerank_return_raw_scores": services.settings.zhipu_rerank_return_raw_scores,
        "rerank_candidate_top_n": "all RRF candidates (len(rrf_order))",
        "chunk_target_chars": services.settings.chunk_target_chars,
        "chunk_max_chars": services.settings.chunk_max_chars,
        "chunk_overlap_chars": services.settings.chunk_overlap_chars,
        "retrieval_top_k": services.settings.retrieval_top_k,
        "retrieval_candidates": services.settings.retrieval_candidates,
        "rrf_k": services.settings.rrf_k,
        "max_search_calls": services.settings.max_search_calls,
        "max_tool_attempts": services.settings.max_tool_attempts,
        "judge_votes": services.settings.judge_votes,
        "generation_prompt_versions": services.prompts.versions,
        "judge_prompt_versions": eval_prompts.versions,
        "eval_set_file": "data/eval/rag_eval_set.yaml",
        "docs_dir": str(docs_dir),
        "database_path": str(services.settings.resolved_database_path),
        "snapshot_id": snapshot.snapshot_id,
    }
    report = {
        "metadata": {
            "generated_at": generated_at,
            "eval_set_name": eval_set.name,
            "eval_set_version": eval_set.version,
            "runs": runs,
            "review_seed": review_seed,
            "review_sample": sorted(base_ids),
            "config": config,
            "documents": [
                summary.model_dump() for summary in services.documents.list_documents()
            ],
            "software_versions": _software_versions(),
        },
        "baseline_passed": baseline_passed,
        "runs": report_runs,
    }
    (output_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "report.md").write_text(
        _render_markdown(report), encoding="utf-8"
    )
    return report


def _software_versions() -> dict[str, str]:
    from importlib import metadata

    names = [
        "fastapi",
        "uvicorn",
        "pydantic",
        "pydantic-settings",
        "openai",
        "httpx",
        "jieba",
        "rank-bm25",
        "numpy",
        "markdown-it-py",
        "PyYAML",
    ]
    versions: dict[str, str] = {}
    for name in names:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return versions
