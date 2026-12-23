from __future__ import annotations

import json
import zlib
from pathlib import Path
from typing import Any

import numpy as np

from app.config import Settings
from app.container import AppServices, build_services
from app.services.chunking import tokenize_for_bm25
from app.services.clients import ChatResult


class HashingEmbedder:
    def __init__(self, dim: int = 64):
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vector = np.zeros(self.dim, dtype=np.float32)
            tokens = list(text) + tokenize_for_bm25(text)
            for token in tokens:
                index = zlib.crc32(token.encode("utf-8")) % self.dim
                vector[index] += 1.0
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
            vectors.append(vector.tolist())
        return vectors


class FakeReranker:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.calls = 0
        self.last_top_n = 0

    def rerank(
        self, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]:
        self.calls += 1
        self.last_top_n = top_n
        if self.fail:
            raise RuntimeError("fake rerank failure")
        count = min(top_n, len(documents))
        return [(index, float(count - index)) for index in range(count)]


def _json_after(text: str, marker: str, opener: str) -> Any:
    marker_pos = text.find(marker)
    if marker_pos < 0:
        raise ValueError(f"marker {marker!r} not found")
    start = text.find(opener, marker_pos)
    if start < 0:
        raise ValueError(f"JSON opener {opener!r} not found after marker")
    value, _ = json.JSONDecoder().raw_decode(text[start:])
    return value


class FakeChatClient:
    """Deterministic chat client for pipeline and API tests."""

    def __init__(
        self,
        *,
        agent_queries: list[str] | None = None,
        agent_answer_mode: str = "answer",
        audit_mode: str = "yes",
        fail_stage: str | None = None,
    ):
        self.agent_queries = list(agent_queries if agent_queries is not None else ["退款"])
        self.agent_answer_mode = agent_answer_mode
        self.audit_mode = audit_mode
        self.fail_stage = fail_stage
        self.calls: list[dict[str, Any]] = []
        self._tool_counter = 0

    def _usage(self) -> dict[str, int]:
        return {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    def _result(self, content: str, stage: str, *, tool_calls=None, finish_reason="stop") -> ChatResult:
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if tool_calls:
            message["tool_calls"] = tool_calls
        return ChatResult(
            message=message,
            usage=self._usage(),
            model=f"fake-{stage}",
            finish_reason=finish_reason,
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools=None,
        tool_choice=None,
        response_format=None,
        temperature=None,
        max_tokens=None,
    ) -> ChatResult:
        system = str(messages[0].get("content", ""))
        user = str(messages[-1].get("content", ""))
        if "检索规划器" in system:
            stage = "agent"
        elif "最终回答生成器" in system:
            stage = "agent_answer"
        elif "最终答案审核器" in system:
            stage = "audit"
        else:
            raise AssertionError(f"unknown prompt stage: {system[:80]!r}")

        self.calls.append(
            {
                "stage": stage,
                "system": system,
                "user": user,
                "messages": messages,
                "tools": tools,
                "response_format": response_format,
            }
        )
        if self.fail_stage == stage:
            raise RuntimeError(f"fake failure in {stage}")

        if stage == "agent":
            if self.agent_queries:
                query = self.agent_queries.pop(0)
                self._tool_counter += 1
                tool_call = {
                    "id": f"call-{self._tool_counter}",
                    "type": "function",
                    "function": {
                        "name": "search_kb",
                        "arguments": json.dumps({"query": query}, ensure_ascii=False),
                    },
                }
                return self._result(
                    "",
                    stage,
                    tool_calls=[tool_call],
                    finish_reason="tool_calls",
                )
            return self._result("检索完成", stage)

        if stage == "agent_answer":
            payload = json.loads(user)
            hits = payload.get("retrieved_hits") or []
            blocks: list[dict[str, Any]] = []
            unknown_parts: list[dict[str, str]] = []
            if self.agent_answer_mode == "empty" or not hits:
                blocks = []
            else:
                first = hits[0]
                content = str(first["content"]).strip()
                text = content.splitlines()[0].strip() if content else "无内容"
                hit_ids = [first["hit_id"]]
                if self.agent_answer_mode == "bad_hit":
                    hit_ids = ["h999"]
                blocks = [
                    {
                        "type": "paragraph",
                        "items": [{"text": text.rstrip("。.!！?？;；"), "hit_ids": hit_ids}],
                    }
                ]
                if self.agent_answer_mode == "partial":
                    unknown_parts.append(
                        {"text": "未覆盖的子问题", "reason": "NO_EVIDENCE"}
                    )
            return self._result(
                json.dumps(
                    {"blocks": blocks, "unknown_parts": unknown_parts},
                    ensure_ascii=False,
                ),
                stage,
            )

        if stage == "audit":
            payload = json.loads(user)
            items = payload.get("final_items") or []
            supported = "yes"
            relevant = True
            sufficient = "full"
            missing_parts: list[str] = []
            conflicts: list[str] = []
            if self.audit_mode == "unsupported":
                supported = "no"
                sufficient = "none"
            elif self.audit_mode == "irrelevant":
                relevant = False
            elif self.audit_mode == "partial":
                sufficient = "partial"
                missing_parts = ["未覆盖的子问题"]
            elif self.audit_mode == "none":
                sufficient = "none"
            elif self.audit_mode == "conflict":
                conflicts = ["fake conflict"]
            verdicts = [
                {
                    "item_id": item["item_id"],
                    "supported": supported,
                    "relevant": relevant,
                    "reason": "fake audit verdict",
                }
                for item in items
            ]
            return self._result(
                json.dumps(
                    {
                        "verdicts": verdicts,
                        "sufficient": sufficient,
                        "conflicts": conflicts,
                        "missing_parts": missing_parts,
                    },
                    ensure_ascii=False,
                ),
                stage,
            )




def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_path": str(tmp_path / "app.db"),
        "chunk_target_chars": 40,
        "chunk_max_chars": 80,
        "chunk_overlap_chars": 10,
        "retrieval_top_k": 3,
        "retrieval_candidates": 10,
        "zhipu_embedding_dim": 64,
        "rerank_enabled": True,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def build_test_services(
    tmp_path: Path,
    *,
    chat: FakeChatClient | None = None,
    rerank_enabled: bool = True,
) -> tuple[AppServices, FakeChatClient, HashingEmbedder, FakeReranker]:
    chat = chat or FakeChatClient()
    embedder = HashingEmbedder()
    reranker = FakeReranker()
    settings = make_settings(tmp_path, rerank_enabled=rerank_enabled)
    services = build_services(
        settings,
        chat_client=chat,
        embedding_client=embedder,
        rerank_client=reranker,
    )
    return services, chat, embedder, reranker
