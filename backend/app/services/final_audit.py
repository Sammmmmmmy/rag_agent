from __future__ import annotations

from ..prompt_store import PromptStore
from ..schemas import FinalAuditResult, UnknownPart
from ..utils import json_dumps
from .citation import ValidatedAnswerItem
from .clients import ChatClient
from .retrieval import ChunkRecord
from .structured import call_json_model
from .tracing import TraceSession


class FinalAuditor:
    """One independent check over the agent's final answer.

    It never rewrites the answer and never creates new citations. It only
    decides which final items are supported and relevant, and whether the
    answer is sufficient.
    """

    def __init__(self, chat: ChatClient, prompts: PromptStore):
        self.chat = chat
        self.prompts = prompts

    def audit(
        self,
        question: str,
        items: list[ValidatedAnswerItem],
        hits_by_id: dict[str, ChunkRecord],
        agent_unknown_parts: list[UnknownPart],
        trace: TraceSession,
    ) -> FinalAuditResult:
        payload = {
            "question": question,
            "final_items": [
                {
                    "item_id": item.id,
                    "text": item.text,
                    "hit_ids": item.hit_ids,
                }
                for item in items
            ],
            "retrieved_hits": [
                {
                    "hit_id": hit_id,
                    "doc_name": chunk.doc_name,
                    "heading_path": chunk.heading_path,
                    "content": chunk.content,
                }
                for hit_id, chunk in hits_by_id.items()
            ],
            "unknown_parts_from_generator": [
                part.model_dump(mode="json") for part in agent_unknown_parts
            ],
        }
        result = call_json_model(
            self.chat,
            trace,
            prompt_key="final_auditor",
            prompt_version=self.prompts.versions["final_auditor"],
            system_prompt=self.prompts.final_auditor_system,
            user_prompt=json_dumps(payload),
            result_type=FinalAuditResult,
        )
        audit: FinalAuditResult = result.parsed
        trace.event(
            "final_audit",
            {
                "result": audit.model_dump(mode="json"),
                "raw": result.raw,
            },
        )
        return audit
