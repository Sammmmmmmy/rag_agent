from __future__ import annotations

from ..config import Settings
from ..prompt_store import PromptStore
from ..schemas import FinalAnswer
from .agent import KnowledgeAgent
from .answer import (
    assemble_agent_answer,
    build_error_answer,
    build_refusal_answer,
)
from .citation import validate_agent_answer
from .clients import ChatClient
from .final_audit import FinalAuditor
from .retrieval import RetrievalService
from .tracing import TraceService, TraceSession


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
        self.agent = KnowledgeAgent(retrieval, chat, prompts, settings)
        self.final_auditor = FinalAuditor(chat, prompts)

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

            outcome = self.agent.run(question, snapshot, session)
            hits_by_id = outcome.retrieval.hits_by_id
            if not hits_by_id:
                return self._finish_refusal(session, "NO_RETRIEVED_CHUNKS")

            stage = "citation_validation"
            validation = validate_agent_answer(outcome.final_answer, hits_by_id)
            agent_item_count = sum(
                len(block.items) for block in outcome.final_answer.blocks
            )
            session.event(
                "citation_check",
                {
                    "valid_items": [item.id for item in validation.items],
                    "valid_claims": [item.id for item in validation.items],
                    "dropped_items": validation.dropped_items,
                    "dropped_claims": validation.dropped_items,
                    "invalid_hit_refs": validation.invalid_hit_refs,
                    "invalid_citations": validation.invalid_hit_refs,
                    "agent_item_count": agent_item_count,
                },
            )
            if not validation.items:
                reason = (
                    "NO_SUPPORTED_CLAIMS" if agent_item_count == 0 else "ALL_CITATIONS_INVALID"
                )
                return self._finish_refusal(session, reason)

            stage = "final_audit"
            audit = self.final_auditor.audit(
                question,
                validation.items,
                hits_by_id,
                outcome.final_answer.unknown_parts,
                session,
            )
            if audit.conflicts:
                return self._finish_refusal(session, "CONFLICTING_EVIDENCE")

            verdict_by_id = {verdict.item_id: verdict for verdict in audit.verdicts}
            kept = []
            dropped_items: list[dict] = []
            for item in validation.items:
                verdict = verdict_by_id.get(item.id)
                if (
                    verdict is None
                    or verdict.supported != "yes"
                    or not verdict.relevant
                ):
                    dropped_items.append(
                        {
                            "item_id": item.id,
                            "text": item.text,
                            "reason": "FINAL_AUDIT_REJECTED",
                            "auditor_supported": verdict.supported if verdict else None,
                            "auditor_relevant": verdict.relevant if verdict else None,
                            "auditor_reason": (
                                verdict.reason if verdict else "missing verdict"
                            ),
                        }
                    )
                    continue
                kept.append(item)
            session.event(
                "final_filter",
                {
                    "kept_item_ids": [item.id for item in kept],
                    "dropped_items": dropped_items,
                },
            )
            if audit.sufficient == "none":
                return self._finish_refusal(session, "NO_TRUSTED_EVIDENCE")
            if not kept:
                return self._finish_refusal(session, "NO_SUPPORTED_CLAIMS")

            stage = "final_assembly"
            dropped_count = len(validation.dropped_items) + len(dropped_items)
            final = assemble_agent_answer(
                trace_id,
                kept,
                audit,
                outcome.final_answer.unknown_parts,
                dropped_count,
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

    def _finish_refusal(self, session: TraceSession, reason: str) -> FinalAnswer:
        final = build_refusal_answer(session.trace_id, reason)
        session.event(
            "refusal",
            {"reason": reason, "answer_text": final.answer_text},
        )
        session.event("final_answer", self._final_payload(final))
        session.finish(final)
        return final
