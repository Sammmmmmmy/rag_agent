from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..services.retrieval import ChunkRecord
from .schema import EvalQuestion, GoldEvidence


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + (z * z) / total
    centre = (p + (z * z) / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(
            (p * (1 - p) / total) + (z * z) / (4 * total * total)
        )
        / denominator
    )
    return max(0.0, centre - margin), min(1.0, centre + margin)


def ratio_metric(successes: int, total: int) -> dict[str, Any]:
    interval = wilson_interval(successes, total)
    return {
        "numerator": successes,
        "denominator": total,
        "value": (successes / total) if total else None,
        "wilson_95": list(interval) if interval else None,
    }


def macro_average(values: Iterable[float | None]) -> float | None:
    usable = [value for value in values if value is not None]
    if not usable:
        return None
    return sum(usable) / len(usable)


@dataclass(frozen=True)
class GoldMapping:
    required_evidence_chunks: dict[str, tuple[str, ...]] = field(default_factory=dict)
    supporting_evidence_chunks: dict[str, tuple[str, ...]] = field(default_factory=dict)
    distractor_chunks: dict[int, tuple[str, ...]] = field(default_factory=dict)
    required_chunk_ids: frozenset[str] = frozenset()
    supporting_chunk_ids: frozenset[str] = frozenset()

    def relevant_grades(self) -> dict[str, int]:
        grades: dict[str, int] = {}
        for chunk_id in self.supporting_chunk_ids:
            grades[chunk_id] = max(grades.get(chunk_id, 0), 1)
        for chunk_id in self.required_chunk_ids:
            grades[chunk_id] = max(grades.get(chunk_id, 0), 2)
        return grades


def chunks_by_document(chunks: Iterable[ChunkRecord]) -> dict[str, list[ChunkRecord]]:
    grouped: dict[str, list[ChunkRecord]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk.doc_name, []).append(chunk)
    return grouped


def _matching_chunk_ids(evidence: GoldEvidence, chunks: list[ChunkRecord]) -> tuple[str, ...]:
    needle = normalize_ws(evidence.quote)
    matches = [
        chunk.chunk_id
        for chunk in chunks
        if needle and needle in normalize_ws(chunk.content)
    ]
    if not matches:
        raise ValueError(
            f"gold evidence quote not found in chunks: {evidence.doc_name}: {evidence.quote[:80]}"
        )
    return tuple(matches)


def build_gold_mapping(
    question: EvalQuestion,
    chunks_by_doc: dict[str, list[ChunkRecord]],
) -> GoldMapping:
    required: dict[str, tuple[str, ...]] = {}
    supporting: dict[str, tuple[str, ...]] = {}
    required_chunks: set[str] = set()
    supporting_chunks: set[str] = set()
    for evidence in question.evidence:
        chunks = chunks_by_doc.get(evidence.doc_name, [])
        matched = _matching_chunk_ids(evidence, chunks)
        if evidence.required:
            required[evidence.id] = matched
            required_chunks.update(matched)
        else:
            supporting[evidence.id] = matched
            supporting_chunks.update(matched)
    distractor: dict[int, tuple[str, ...]] = {}
    for index, evidence in enumerate(question.distractor_evidence):
        chunks = chunks_by_doc.get(evidence.doc_name, [])
        matched = _matching_chunk_ids(evidence, chunks)
        distractor[index] = matched
    return GoldMapping(
        required_evidence_chunks=required,
        supporting_evidence_chunks=supporting,
        distractor_chunks=distractor,
        required_chunk_ids=frozenset(required_chunks),
        supporting_chunk_ids=frozenset(supporting_chunks),
    )


def agent_union_chunk_ids(trace_detail: Any) -> set[str]:
    chunk_ids: set[str] = set()
    for event in getattr(trace_detail, "events", []):
        if event.type != "tool_result":
            continue
        payload = event.payload or {}
        for hit in payload.get("hits") or []:
            chunk_id = hit.get("chunk_id")
            if chunk_id:
                chunk_ids.add(chunk_id)
    return chunk_ids


def agent_evidence_metrics(
    mapping: GoldMapping, agent_union: set[str]
) -> dict[str, Any]:
    evidence_hits: dict[str, bool] = {}
    for evidence_id, chunks in mapping.required_evidence_chunks.items():
        evidence_hits[evidence_id] = any(chunk_id in agent_union for chunk_id in chunks)
    required_total = len(evidence_hits)
    required_hits = sum(evidence_hits.values())
    return {
        "required_evidence": required_total,
        "required_hit": required_hits,
        "evidence_hits": evidence_hits,
        "all_required_found": bool(required_total) and required_hits == required_total,
    }


def _dcg(grades: list[int]) -> float:
    return sum(
        (2**grade - 1) / math.log2(rank + 1)
        for rank, grade in enumerate(grades, start=1)
        if grade > 0
    )


def ndcg_at_k(ranked_chunk_ids: list[str], grades: dict[str, int], k: int) -> float | None:
    ideal_grades = sorted(grades.values(), reverse=True)[:k]
    if not ideal_grades or sum(ideal_grades) == 0:
        return None
    actual = [grades.get(chunk_id, 0) for chunk_id in ranked_chunk_ids[:k]]
    ideal = _dcg(ideal_grades)
    if ideal == 0:
        return None
    return _dcg(actual) / ideal


def direct_retrieval_metrics(
    ranked_chunk_ids: list[str],
    mapping: GoldMapping,
    *,
    k: int = 5,
) -> dict[str, Any]:
    grades = mapping.relevant_grades()
    required_rank = next(
        (
            rank
            for rank, chunk_id in enumerate(ranked_chunk_ids[:k], start=1)
            if chunk_id in mapping.required_chunk_ids
        ),
        None,
    )
    return {
        "hit_at_5": required_rank is not None,
        "mrr": (1.0 / required_rank) if required_rank else 0.0,
        "ndcg_at_5": ndcg_at_k(ranked_chunk_ids, grades, k),
    }
