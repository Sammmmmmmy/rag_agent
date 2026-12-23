from __future__ import annotations

import json

from ..prompt_store import PromptStore
from ..schemas import EvidenceVerification, SynthesisResult
from .clients import ChatClient
from .retrieval import ChunkRecord
from .structured import call_json_model
from .tracing import TraceSession


class AnswerSynthesizer:
    def __init__(self, chat: ChatClient, prompts: PromptStore):
        self.chat = chat
        self.prompts = prompts

    def synthesize(
        self,
        question: str,
        evidence: EvidenceVerification,
        trusted_chunks: list[ChunkRecord],
        trace: TraceSession,
    ) -> SynthesisResult:
        payload = {
            "question": question,
            "answerable_scope": evidence.answerable_scope,
            "missing_parts": evidence.missing_parts,
            "trusted_evidence": [chunk.content_dict() for chunk in trusted_chunks],
        }
        user_prompt = (
            "请根据以下问题和可信证据综合答案。\n\n"
            f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )
        result = call_json_model(
            self.chat,
            trace,
            prompt_key="answer_synthesizer",
            prompt_version=self.prompts.versions["answer_synthesizer"],
            system_prompt=self.prompts.synthesis_system,
            user_prompt=user_prompt,
            result_type=SynthesisResult,
        )
        parsed: SynthesisResult = result.parsed
        trace.event(
            "synthesis",
            {"result": parsed.model_dump(mode="json"), "raw": result.raw},
        )
        return parsed
