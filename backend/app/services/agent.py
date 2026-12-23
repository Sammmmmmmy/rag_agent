from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..prompt_store import PromptStore
from ..schemas import AgentFinalAnswer
from ..utils import json_dumps
from .clients import ChatClient
from .retrieval import ChunkRecord, RetrievalHit, RetrievalService
from .structured import call_json_model
from .tracing import TraceSession


SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_kb",
        "description": (
            "Search the internal customer-service knowledge base. "
            "Returns relevant Markdown chunks, each with a stable hit_id, "
            "chunk_id, document name, heading path, and original content."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "A focused Chinese search query.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class RetrievalRound:
    round_number: int
    query: str
    hits: list[RetrievalHit]
    rerank_error: str | None = None


@dataclass
class RetrievalOutcome:
    rounds: list[RetrievalRound] = field(default_factory=list)
    hits_by_id: dict[str, ChunkRecord] = field(default_factory=dict)
    executed_searches: int = 0
    attempts: int = 0


@dataclass
class AgentOutcome:
    retrieval: RetrievalOutcome
    final_answer: AgentFinalAnswer


class KnowledgeAgent:
    """One agent role: search the KB, then summarize the retrieved hits."""

    def __init__(
        self,
        retrieval: RetrievalService,
        chat: ChatClient,
        prompts: PromptStore,
        settings: Settings,
    ):
        self.retrieval = retrieval
        self.chat = chat
        self.prompts = prompts
        self.settings = settings

    def run(
        self,
        question: str,
        snapshot,
        trace: TraceSession,
    ) -> AgentOutcome:
        outcome = self._retrieve(question, snapshot, trace)
        if not outcome.hits_by_id:
            return AgentOutcome(
                retrieval=outcome,
                final_answer=AgentFinalAnswer(),
            )
        final_answer = self._answer(question, outcome, trace)
        return AgentOutcome(retrieval=outcome, final_answer=final_answer)

    def _retrieve(
        self,
        question: str,
        snapshot,
        trace: TraceSession,
    ) -> RetrievalOutcome:
        outcome = RetrievalOutcome()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.prompts.agent_system},
            {"role": "user", "content": question},
        ]
        hit_id_by_chunk: dict[str, str] = {}
        tool_attempts = 0
        executed = 0

        while True:
            started = time.perf_counter()
            result = self.chat.chat(
                messages,
                tools=[SEARCH_TOOL],
                tool_choice="auto",
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            trace.record_llm(
                result,
                prompt_key="agent",
                prompt_version=self.prompts.versions["agent"],
            )
            message = result.message
            tool_calls = message.get("tool_calls") or []
            trace.event(
                "agent_model_call",
                {
                    "content": message.get("content"),
                    "tool_calls": tool_calls,
                    "finish_reason": result.finish_reason,
                    "latency_ms": latency_ms,
                    "model": result.model,
                    "message_count": len(messages),
                },
            )
            messages.append(message)
            if not tool_calls:
                break

            reached_limit = False
            for call in tool_calls:
                if tool_attempts >= self.settings.max_tool_attempts:
                    reached_limit = True
                    break
                tool_attempts += 1
                outcome.attempts = tool_attempts
                call_id = str(call.get("id", ""))
                function = call.get("function") or {}
                name = function.get("name")
                raw_arguments = function.get("arguments") or ""
                trace.event(
                    "tool_call",
                    {
                        "call_id": call_id,
                        "tool": name,
                        "arguments": raw_arguments,
                        "attempt": tool_attempts,
                    },
                )

                if name != "search_kb":
                    error = f"tool {name!r} is not allowed"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": json_dumps({"error": error}),
                        }
                    )
                    trace.event(
                        "tool_result",
                        {"call_id": call_id, "query": None, "error": error, "hits": []},
                    )
                    continue

                try:
                    arguments = json.loads(raw_arguments)
                except (TypeError, ValueError):
                    arguments = None
                query = arguments.get("query") if isinstance(arguments, dict) else None
                if (
                    not isinstance(query, str)
                    or not query.strip()
                    or len(query.strip()) > self.settings.max_query_chars
                ):
                    error = "query must be a non-empty string within the length limit"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": json_dumps({"error": error}),
                        }
                    )
                    trace.event(
                        "tool_result",
                        {"call_id": call_id, "query": query, "error": error, "hits": []},
                    )
                    continue

                if executed >= self.settings.max_search_calls:
                    error = "search limit reached"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": json_dumps({"error": error}),
                        }
                    )
                    trace.event(
                        "tool_result",
                        {"call_id": call_id, "query": query, "error": error, "hits": []},
                    )
                    reached_limit = True
                    break

                query = query.strip()
                try:
                    search_result = self.retrieval.search(snapshot, query)
                except Exception as exc:
                    error = f"{type(exc).__name__}: {exc}"
                    trace.event(
                        "tool_result",
                        {"call_id": call_id, "query": query, "error": error, "hits": []},
                    )
                    raise
                executed += 1
                outcome.executed_searches = executed
                outcome.rounds.append(
                    RetrievalRound(
                        round_number=executed,
                        query=query,
                        hits=search_result.hits,
                        rerank_error=search_result.rerank_error,
                    )
                )

                payload_hits: list[dict[str, Any]] = []
                for hit in search_result.hits:
                    chunk_id = hit.chunk.chunk_id
                    hit_id = hit_id_by_chunk.get(chunk_id)
                    if hit_id is None:
                        hit_id = f"h{len(outcome.hits_by_id) + 1}"
                        hit_id_by_chunk[chunk_id] = hit_id
                        outcome.hits_by_id[hit_id] = hit.chunk
                    payload_hits.append({"hit_id": hit_id, **hit.to_payload()})

                payload = {
                    "results": payload_hits,
                    "rerank_error": search_result.rerank_error,
                }
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json_dumps(payload),
                    }
                )
                trace.event(
                    "tool_result",
                    {
                        "call_id": call_id,
                        "query": query,
                        "error": None,
                        "rerank_error": search_result.rerank_error,
                        "hits": payload_hits,
                    },
                )
                if executed >= self.settings.max_search_calls:
                    reached_limit = True
                    break

            if reached_limit or tool_attempts >= self.settings.max_tool_attempts:
                break

        return outcome

    def _answer(
        self,
        question: str,
        outcome: RetrievalOutcome,
        trace: TraceSession,
    ) -> AgentFinalAnswer:
        retrieved_hits = [
            {
                "hit_id": hit_id,
                "doc_name": chunk.doc_name,
                "heading_path": chunk.heading_path,
                "content": chunk.content,
            }
            for hit_id, chunk in outcome.hits_by_id.items()
        ]
        user_prompt = json_dumps(
            {
                "question": question,
                "retrieved_hits": retrieved_hits,
            }
        )
        result = call_json_model(
            self.chat,
            trace,
            prompt_key="agent_answer",
            prompt_version=self.prompts.versions["agent_answer"],
            system_prompt=self.prompts.agent_answer_system,
            user_prompt=user_prompt,
            result_type=AgentFinalAnswer,
        )
        final_answer: AgentFinalAnswer = result.parsed
        trace.event(
            "agent_answer",
            {
                "result": final_answer.model_dump(mode="json"),
                "raw": result.raw,
            },
        )
        return final_answer
