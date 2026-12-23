from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class GoldEvidence(BaseModel):
    id: str
    doc_name: str
    heading_path: list[str] = Field(default_factory=list)
    quote: str
    required: bool = True
    supports_key_points: list[str] = Field(default_factory=list)


class DistractorEvidence(BaseModel):
    doc_name: str
    quote: str
    why_related: str = ""


class KeyPoint(BaseModel):
    id: str
    text: str
    weight: float = 1.0
    evidence: list[str] = Field(default_factory=list)
    required: bool = True


class EvalQuestion(BaseModel):
    id: str
    question: str
    category: str
    subtype: str
    answerability_scope: Literal["full", "partial", "none"]
    expected_action: Literal["answer", "partial", "refuse"]
    gold_answer: str
    key_points: list[KeyPoint] = Field(default_factory=list)
    evidence: list[GoldEvidence] = Field(default_factory=list)
    unsupported_subquestions: list[str] = Field(default_factory=list)
    distractor_evidence: list[DistractorEvidence] = Field(default_factory=list)
    notes: str = ""


class EvalSet(BaseModel):
    version: str
    name: str
    description: str
    questions: list[EvalQuestion]

    @property
    def full(self) -> list[EvalQuestion]:
        return [q for q in self.questions if q.answerability_scope == "full"]

    @property
    def partial(self) -> list[EvalQuestion]:
        return [q for q in self.questions if q.answerability_scope == "partial"]

    @property
    def unanswerable(self) -> list[EvalQuestion]:
        return [q for q in self.questions if q.answerability_scope == "none"]


def load_eval_set(path: Path | str) -> EvalSet:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    eval_set = EvalSet.model_validate(raw)
    validate_eval_set(eval_set)
    return eval_set


def validate_eval_set(eval_set: EvalSet) -> None:
    errors: list[str] = []
    if len(eval_set.questions) != 30:
        errors.append("eval set must contain exactly 30 questions")
    if len(eval_set.full) != 18:
        errors.append("eval set must contain exactly 18 fully answerable questions")
    if len(eval_set.partial) != 2:
        errors.append("eval set must contain exactly 2 partial questions")
    if len(eval_set.unanswerable) != 10:
        errors.append("eval set must contain exactly 10 unanswerable questions")
    no_relevant = [q for q in eval_set.unanswerable if q.subtype == "no_relevant_content"]
    related = [q for q in eval_set.unanswerable if q.subtype == "related_but_insufficient"]
    if len(no_relevant) != 5:
        errors.append("eval set must contain exactly 5 no-relevant-content questions")
    if len(related) != 5:
        errors.append("eval set must contain exactly 5 related-but-insufficient questions")
    for question in eval_set.full:
        if question.expected_action != "answer":
            errors.append(f"{question.id}: full question expected_action must be answer")
    for question in eval_set.partial:
        if question.expected_action != "partial":
            errors.append(f"{question.id}: partial question expected_action must be partial")
        if len(question.unsupported_subquestions) != 1:
            errors.append(f"{question.id}: partial question must have exactly 1 unsupported subquestion")
    for question in eval_set.unanswerable:
        if question.expected_action != "refuse":
            errors.append(f"{question.id}: unanswerable question expected_action must be refuse")
        if question.evidence:
            errors.append(f"{question.id}: unanswerable question must not have gold evidence")
        if question.key_points:
            errors.append(f"{question.id}: unanswerable question must not have key points")
        if question.subtype == "related_but_insufficient" and not question.distractor_evidence:
            errors.append(f"{question.id}: related-but-insufficient question must have distractor evidence")
    ids = [question.id for question in eval_set.questions]
    if len(ids) != len(set(ids)):
        errors.append("question ids must be unique")
    for question in eval_set.questions:
        evidence_ids = {evidence.id for evidence in question.evidence}
        for key_point in question.key_points:
            if key_point.required and not key_point.evidence:
                errors.append(f"{question.id}/{key_point.id}: required key point has no evidence mapping")
            for evidence_id in key_point.evidence:
                if evidence_id not in evidence_ids:
                    errors.append(
                        f"{question.id}/{key_point.id}: unknown evidence id {evidence_id}"
                    )
    if errors:
        raise ValueError("invalid eval set: " + "; ".join(errors))
