from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..prompt_store import PromptStore
from ..utils import json_dumps
from .clients import ChatClient
from .retrieval import ChunkRecord, RetrievalHit, RetrievalService
from .tracing import TraceSession


SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_kb",
        "description": (
            "Search the internal customer-service knowledge base. "
            "Returns relevant Markdown chunks with chunk_id, document name, "
            "heading path, and original content."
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
class AgentRetrievalOutcome:
    rounds: list[RetrievalRound] = field(default_factory=list)
    candidates: list[ChunkRecord] = field(default_factory=list)
    executed_searches: int = 0
    attempts: int = 0


class AgentRetriever:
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

    def retrieve(
        self,
        question: str,
        snapshot,
        trace: TraceSession,
    ) -> AgentRetrievalOutcome:
        outcome = AgentRetrievalOutcome()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.prompts.agent_system},
            {"role": "user", "content": question},
        ]
        candidates: dict[str, ChunkRecord] = {}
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
                for hit in search_result.hits:
                    candidates.setdefault(hit.chunk.chunk_id, hit.chunk)

                payload = {
                    "results": [hit.to_payload() for hit in search_result.hits],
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
                        "hits": [hit.to_payload() for hit in search_result.hits],
                    },
                )
                if executed >= self.settings.max_search_calls:
                    reached_limit = True
                    break

            if reached_limit or tool_attempts >= self.settings.max_tool_attempts:
                break

        outcome.candidates = list(candidates.values())
        return outcome
