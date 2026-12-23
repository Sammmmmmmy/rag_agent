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

    def rerank(
        self, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]:
        self.calls += 1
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
        evidence_mode: str = "trust",
        synthesis_mode: str = "answer",
        claim_mode: str = "yes",
        fail_stage: str | None = None,
    ):
        self.agent_queries = list(agent_queries if agent_queries is not None else ["退款"])
        self.evidence_mode = evidence_mode
        self.synthesis_mode = synthesis_mode
        self.claim_mode = claim_mode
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
        if tools is not None:
            stage = "agent"
        elif "证据可信度校验器" in system:
            stage = "evidence"
        elif "答案综合器" in system:
            stage = "synthesis"
        elif "陈述支持校验器" in system:
            stage = "claim"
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

        if stage == "evidence":
            candidates = _json_after(user, "候选片段：", "[")
            evidence = []
            conflicts: list[str] = []
            scope = "full"
            if self.evidence_mode == "none":
                scope = "none"
                for candidate in candidates:
                    evidence.append(
                        {
                            "chunk_id": candidate["chunk_id"],
                            "relevant": False,
                            "answer_support": "none",
                            "trusted": False,
                            "reason": "fake no trusted evidence",
                        }
                    )
            elif self.evidence_mode == "conflict":
                conflicts = ["fake conflict"]
                for candidate in candidates:
                    evidence.append(
                        {
                            "chunk_id": candidate["chunk_id"],
                            "relevant": True,
                            "answer_support": "full",
                            "trusted": True,
                            "reason": "fake trusted",
                        }
                    )
            else:
                for candidate in candidates:
                    evidence.append(
                        {
                            "chunk_id": candidate["chunk_id"],
                            "relevant": True,
                            "answer_support": "full",
                            "trusted": True,
                            "reason": "fake trusted",
                        }
                    )
            return self._result(
                json.dumps(
                    {
                        "evidence": evidence,
                        "answerable_scope": scope,
                        "conflicts": conflicts,
                        "missing_parts": [],
                    },
                    ensure_ascii=False,
                ),
                stage,
            )

        if stage == "synthesis":
            payload = _json_after(user, "请根据以下问题和可信证据综合答案。", "{")
            trusted = payload.get("trusted_evidence") or []
            claims: list[dict[str, Any]] = []
            unknown_parts: list[dict[str, Any]] = []
            if self.synthesis_mode != "empty" and trusted:
                first = trusted[0]
                content = str(first["content"]).strip()
                quote = content.splitlines()[0].strip() if content else ""
                if not quote:
                    quote = content[:20]
                claim_text = quote.rstrip("。.!！?？;；")
                citation_quote = quote
                citations = [{"chunk_id": first["chunk_id"], "quote": citation_quote}]
                if self.synthesis_mode == "bad_quote":
                    citations[0]["quote"] = "不存在的引用片段"
                if self.synthesis_mode == "no_citations":
                    citations = []
                claims.append(
                    {"id": "c1", "text": claim_text, "citations": citations}
                )
                if self.synthesis_mode == "partial":
                    unknown_parts.append(
                        {"text": "未覆盖的子问题", "reason": "NO_EVIDENCE"}
                    )
            return self._result(
                json.dumps(
                    {"claims": claims, "unknown_parts": unknown_parts},
                    ensure_ascii=False,
                ),
                stage,
            )

        if stage == "claim":
            claims = _json_after(user, "需要校验的 claims：", "[")
            verdicts = []
            for claim in claims:
                supported = self.claim_mode
                citations = []
                for citation in claim.get("citations", []):
                    citations.append(
                        {
                            "chunk_id": citation["chunk_id"],
                            "quote": citation["quote"],
                            "supports": supported,
                            "reason": "fake claim verdict",
                        }
                    )
                verdicts.append(
                    {
                        "claim_id": claim["claim_id"],
                        "supported": supported,
                        "reason": "fake claim verdict",
                        "citations": citations,
                    }
                )
            return self._result(
                json.dumps({"verdicts": verdicts}, ensure_ascii=False),
                stage,
            )

        raise AssertionError(f"unexpected stage {stage}")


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
