from __future__ import annotations

import json

from ..prompt_store import PromptStore
from ..schemas import (
    ClaimVerificationResult,
    EvidenceVerification,
)
from .citation import ValidatedClaim
from .clients import ChatClient
from .retrieval import ChunkRecord
from .structured import call_json_model
from .tracing import TraceSession


def _evidence_payload(question: str, candidates: list[ChunkRecord]) -> str:
    evidence = [candidate.content_dict() for candidate in candidates]
    return (
        f"问题：\n{question}\n\n"
        "候选片段：\n"
        f"{json.dumps(evidence, ensure_ascii=False, indent=2)}"
    )


class EvidenceVerifier:
    def __init__(self, chat: ChatClient, prompts: PromptStore):
        self.chat = chat
        self.prompts = prompts

    def verify(
        self,
        question: str,
        candidates: list[ChunkRecord],
        trace: TraceSession,
    ) -> EvidenceVerification:
        result = call_json_model(
            self.chat,
            trace,
            prompt_key="evidence_verifier",
            prompt_version=self.prompts.versions["evidence_verifier"],
            system_prompt=self.prompts.evidence_system,
            user_prompt=_evidence_payload(question, candidates),
            result_type=EvidenceVerification,
        )
        parsed: EvidenceVerification = result.parsed
        trace.event(
            "evidence_verification",
            {
                "result": parsed.model_dump(mode="json"),
                "raw": result.raw,
            },
        )
        return parsed


def _claim_payload(
    question: str,
    claims: list[ValidatedClaim],
    chunks: dict[str, ChunkRecord],
) -> str:
    items = []
    for claim in claims:
        citations = []
        for citation in claim.citations:
            chunk = chunks.get(citation.chunk_id)
            citations.append(
                {
                    "chunk_id": citation.chunk_id,
                    "quote": citation.quote,
                    "chunk_content": chunk.content if chunk else "",
                }
            )
        items.append({"claim_id": claim.id, "text": claim.text, "citations": citations})
    return (
        f"问题：\n{question}\n\n"
        "需要校验的 claims：\n"
        f"{json.dumps(items, ensure_ascii=False, indent=2)}"
    )


class ClaimVerifier:
    def __init__(self, chat: ChatClient, prompts: PromptStore):
        self.chat = chat
        self.prompts = prompts

    def verify(
        self,
        question: str,
        claims: list[ValidatedClaim],
        chunks: dict[str, ChunkRecord],
        trace: TraceSession,
    ) -> ClaimVerificationResult:
        result = call_json_model(
            self.chat,
            trace,
            prompt_key="claim_verifier",
            prompt_version=self.prompts.versions["claim_verifier"],
            system_prompt=self.prompts.claim_system,
            user_prompt=_claim_payload(question, claims, chunks),
            result_type=ClaimVerificationResult,
        )
        parsed: ClaimVerificationResult = result.parsed
        trace.event(
            "claim_verification",
            {
                "result": parsed.model_dump(mode="json"),
                "raw": result.raw,
            },
        )
        return parsed
