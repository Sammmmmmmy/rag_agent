from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, Field

from ..schemas import FinalAnswer
from ..services.clients import ChatClient, ChatResult
from ..services.structured import _extract_json_object
from .prompts import EvalPromptStore

ModelT = TypeVar("ModelT", bound=BaseModel)


class GateVerdict(BaseModel):
    unsupported_item: bool = False
    hallucinated_answer: bool = False
    unsupported_subquestion_answered: bool = False
    reason: str = ""


class KeyPointScore(BaseModel):
    id: str
    score: int = Field(ge=0, le=2)
    reason: str = ""


class AnswerVerdict(BaseModel):
    key_points: list[KeyPointScore] = Field(default_factory=list)
    unsupported_subquestions_refused: bool = True
    reason: str = ""


class CitationSupportEval(BaseModel):
    chunk_id: str
    quote: str = ""
    supports: bool = False


class ClaimSupportEval(BaseModel):
    claim_id: str
    supported_by_citations: bool = False
    supported_by_retrieved_context: bool = False
    citations: list[CitationSupportEval] = Field(default_factory=list)
    reason: str = ""


class SupportVerdict(BaseModel):
    claims: list[ClaimSupportEval] = Field(default_factory=list)
    reason: str = ""


class JudgeOutputError(RuntimeError):
    pass


@dataclass(frozen=True)
class JudgeCallResult:
    parsed: Any
    raw: str
    usage: dict[str, Any] = field(default_factory=dict)
    model: str = ""


@dataclass
class EvalJudge:
    chat: ChatClient
    prompts: EvalPromptStore
    prompt_versions: dict[str, str] = field(default_factory=dict)
    token_usage: dict[str, int] = field(default_factory=dict)
    model_ids: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if not self.prompt_versions:
            self.prompt_versions = dict(self.prompts.versions)

    def _record(self, result: ChatResult) -> None:
        self.model_ids.add(result.model)
        for key, value in (result.usage or {}).items():
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                self.token_usage[key] = self.token_usage.get(key, 0) + int(value)

    def _call_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        result_type: type[ModelT],
        prompt_key: str,
    ) -> JudgeCallResult:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        last_error: Exception | None = None
        for attempt in range(1, 3):
            result = self.chat.chat(
                messages,
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=4096,
            )
            self._record(result)
            raw = result.message.get("content") or ""
            try:
                payload = json.loads(_extract_json_object(raw))
                if not isinstance(payload, dict):
                    raise ValueError("judge JSON is not an object")
                parsed = result_type.model_validate(payload)
                return JudgeCallResult(parsed=parsed, raw=raw, usage=result.usage, model=result.model)
            except Exception as exc:
                last_error = exc
                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": (
                            "你上一次的输出不符合要求的 JSON 格式或字段。"
                            "请只输出一个符合系统要求的 JSON 对象，不要添加解释或代码围栏。"
                        ),
                    },
                ]
        raise JudgeOutputError(
            f"{prompt_key} did not return valid JSON after 2 attempts: {last_error}"
        )

    def gate(
        self,
        *,
        question: str,
        final_answer: FinalAnswer,
        retrieved_context: list[dict[str, Any]],
        unsupported_subquestions: list[str],
    ) -> JudgeCallResult:
        user_prompt = json.dumps(
            {
                "question": question,
                "final_answer": final_answer.model_dump(mode="json"),
                "retrieved_context": retrieved_context,
                "unsupported_subquestions": unsupported_subquestions,
            },
            ensure_ascii=False,
            indent=2,
        )
        result = self._call_json(
            system_prompt=self.prompts.gate_system,
            user_prompt=user_prompt,
            result_type=GateVerdict,
            prompt_key="gate_judge",
        )
        return result

    def answer_quality(
        self,
        *,
        question: str,
        final_answer: FinalAnswer,
        gold_answer: str,
        key_points: list[dict[str, Any]],
        unsupported_subquestions: list[str],
    ) -> JudgeCallResult:
        user_prompt = json.dumps(
            {
                "question": question,
                "final_answer": final_answer.model_dump(mode="json"),
                "gold_answer": gold_answer,
                "required_key_points": key_points,
                "unsupported_subquestions": unsupported_subquestions,
            },
            ensure_ascii=False,
            indent=2,
        )
        return self._call_json(
            system_prompt=self.prompts.answer_system,
            user_prompt=user_prompt,
            result_type=AnswerVerdict,
            prompt_key="answer_judge",
        )

    def support(
        self,
        *,
        question: str,
        final_answer: FinalAnswer,
        retrieved_context: list[dict[str, Any]],
        chunks_by_id: dict[str, Any],
    ) -> JudgeCallResult:
        citations_by_number = {citation.number: citation for citation in final_answer.citations}
        claims_payload = []
        for claim in final_answer.claims:
            citations = []
            for number in claim.citation_numbers:
                citation = citations_by_number.get(number)
                if citation is None:
                    continue
                chunk = chunks_by_id.get(citation.chunk_id)
                citations.append(
                    {
                        "chunk_id": citation.chunk_id,
                        "quote": citation.quote,
                        "chunk_content": chunk.content if chunk else "",
                    }
                )
            claims_payload.append(
                {
                    "claim_id": claim.id,
                    "text": claim.text,
                    "citations": citations,
                }
            )
        user_prompt = json.dumps(
            {
                "question": question,
                "displayed_claims": claims_payload,
                "retrieved_context": retrieved_context,
            },
            ensure_ascii=False,
            indent=2,
        )
        return self._call_json(
            system_prompt=self.prompts.support_system,
            user_prompt=user_prompt,
            result_type=SupportVerdict,
            prompt_key="support_judge",
        )
