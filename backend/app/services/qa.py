from __future__ import annotations

from ..config import Settings
from ..prompt_store import PromptStore
from ..schemas import FinalAnswer, EvidenceVerification
from .agent import AgentRetriever
from .answer import (
    assemble_answer,
    build_error_answer,
    build_refusal_answer,
)
from .citation import apply_claim_verification, validate_claims
from .clients import ChatClient
from .retrieval import ChunkRecord, RetrievalService
from .synthesis import AnswerSynthesizer
from .tracing import TraceService, TraceSession
from .verification import ClaimVerifier, EvidenceVerifier


class QAPipeline:
    def __init__(
        self,
        retrieval: RetrievalService,
        trace_service: TraceService,
        chat: ChatClient,
        prompts: PromptStore,
        settings: Settings,
    ):
        self.retrieval = retrieval
        self.trace_service = trace_service
        self.chat = chat
        self.prompts = prompts
        self.settings = settings
        self.agent = AgentRetriever(retrieval, chat, prompts, settings)
        self.evidence_verifier = EvidenceVerifier(chat, prompts)
        self.synthesizer = AnswerSynthesizer(chat, prompts)
        self.claim_verifier = ClaimVerifier(chat, prompts)

    def answer(self, question: str) -> FinalAnswer:
        question = question.strip()
        if not question:
            raise ValueError("question must not be empty")
        snapshot = self.retrieval.snapshot()
        trace_id = self.trace_service.start(
            question=question, snapshot_id=snapshot.snapshot_id
        )
        session = TraceSession(self.trace_service, trace_id)
        session.event(
            "question_received",
            {
                "question": question,
                "snapshot_id": snapshot.snapshot_id,
                "chunk_count": len(snapshot.chunks),
                "retrieval_params": {
                    "max_search_calls": self.settings.max_search_calls,
                    "max_tool_attempts": self.settings.max_tool_attempts,
                    "max_query_chars": self.settings.max_query_chars,
                    "retrieval_top_k": self.settings.retrieval_top_k,
                    "retrieval_candidates": self.settings.retrieval_candidates,
                    "rrf_k": self.settings.rrf_k,
                    "rerank_enabled": self.settings.rerank_enabled,
                    "chunk_target_chars": self.settings.chunk_target_chars,
                    "chunk_max_chars": self.settings.chunk_max_chars,
                    "chunk_overlap_chars": self.settings.chunk_overlap_chars,
                    "embedding_model": self.settings.zhipu_embedding_model,
                    "rerank_model": self.settings.zhipu_rerank_model,
                    "chat_model": self.settings.deepseek_model,
                },
            },
        )
        stage = "retrieval"
        try:
            if not snapshot.chunks:
                return self._finish_refusal(session, "NO_RETRIEVED_CHUNKS")

            retrieval_outcome = self.agent.retrieve(question, snapshot, session)
            candidates = retrieval_outcome.candidates
            if not candidates:
                return self._finish_refusal(session, "NO_RETRIEVED_CHUNKS")

            stage = "evidence_verification"
            evidence = self.evidence_verifier.verify(question, candidates, session)
            trusted = self._trusted_chunks(candidates, evidence)
            session.event(
                "evidence_gate",
                {
                    "answerable_scope": evidence.answerable_scope,
                    "trusted_chunk_ids": [chunk.chunk_id for chunk in trusted],
                    "conflicts": evidence.conflicts,
                    "missing_parts": evidence.missing_parts,
                },
            )
            if evidence.conflicts:
                return self._finish_refusal(session, "CONFLICTING_EVIDENCE")
            if evidence.answerable_scope == "none" or not trusted:
                return self._finish_refusal(session, "NO_TRUSTED_EVIDENCE")

            stage = "answer_synthesis"
            synthesis = self.synthesizer.synthesize(
                question, evidence, trusted, session
            )
            if not synthesis.claims:
                return self._finish_refusal(session, "NO_SUPPORTED_CLAIMS")

            stage = "citation_validation"
            validation = validate_claims(synthesis, trusted)
            session.event(
                "citation_check",
                {
                    "valid_claims": [claim.id for claim in validation.claims],
                    "dropped_claims": validation.dropped_claims,
                    "invalid_citations": validation.invalid_citations,
                },
            )
            if not validation.claims:
                return self._finish_refusal(session, "ALL_CITATIONS_INVALID")

            stage = "claim_verification"
            verification = self.claim_verifier.verify(
                question,
                validation.claims,
                {chunk.chunk_id: chunk for chunk in trusted},
                session,
            )
            filtered = apply_claim_verification(validation.claims, verification)
            session.event(
                "claim_filter",
                {
                    "kept_claim_ids": [claim.id for claim in filtered.claims],
                    "dropped_claims": filtered.dropped_claims,
                    "removed_citations": filtered.removed_citations,
                },
            )
            if not filtered.claims:
                return self._finish_refusal(session, "NO_SUPPORTED_CLAIMS")

            stage = "final_assembly"
            dropped_claim_count = len(validation.dropped_claims) + len(
                filtered.dropped_claims
            )
            final = assemble_answer(
                trace_id,
                evidence,
                synthesis,
                filtered.claims,
                dropped_claim_count,
            )
            session.event("final_answer", self._final_payload(final))
            session.finish(final)
            return final
        except Exception as exc:
            session.event(
                "run_error",
                {
                    "stage": stage,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            final = build_error_answer(trace_id)
            session.event("final_answer", self._final_payload(final))
            session.finish(final)
            return final

    @staticmethod
    def _final_payload(final: FinalAnswer) -> dict:
        return {
            "status": final.status,
            "refusal_reason": final.refusal_reason,
            "claim_count": len(final.claims),
            "citation_count": len(final.citations),
            "final_answer": final.model_dump(mode="json"),
        }

    @staticmethod
    def _trusted_chunks(
        candidates: list[ChunkRecord], evidence: EvidenceVerification
    ) -> list[ChunkRecord]:
        by_id = {assessment.chunk_id: assessment for assessment in evidence.evidence}
        trusted: list[ChunkRecord] = []
        for chunk in candidates:
            assessment = by_id.get(chunk.chunk_id)
            if (
                assessment is not None
                and assessment.trusted
                and assessment.relevant
                and assessment.answer_support in {"full", "partial"}
            ):
                trusted.append(chunk)
        return trusted

    def _finish_refusal(self, session: TraceSession, reason: str) -> FinalAnswer:
        final = build_refusal_answer(session.trace_id, reason)
        session.event(
            "refusal",
            {"reason": reason, "answer_text": final.answer_text},
        )
        session.event("final_answer", self._final_payload(final))
        session.finish(final)
        return final
