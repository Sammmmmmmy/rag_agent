from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from openai import OpenAI

from ..config import Settings


class ExternalServiceError(RuntimeError):
    """An error talking to an external model or embedding service."""


class LLMConfigurationError(ExternalServiceError):
    pass


class LLMError(ExternalServiceError):
    pass


@dataclass
class ChatResult:
    message: dict[str, Any]
    usage: dict[str, Any]
    model: str
    finish_reason: str | None = None


class ChatClient(Protocol):
    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult: ...


class EmbeddingClient(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class RerankClient(Protocol):
    def rerank(
        self, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]: ...


class DeepSeekChatClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client: OpenAI | None = None

    def _get_client(self) -> OpenAI:
        if not self.settings.deepseek_api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is not configured")
        if self._client is None:
            self._client = OpenAI(
                api_key=self.settings.deepseek_api_key,
                base_url=self.settings.deepseek_base_url,
                timeout=self.settings.request_timeout_s,
                max_retries=1,
            )
        return self._client

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.settings.deepseek_model,
            "messages": messages,
            "temperature": (
                self.settings.deepseek_temperature
                if temperature is None
                else temperature
            ),
            "max_tokens": max_tokens or self.settings.llm_max_tokens,
        }
        if tools is not None:
            kwargs["tools"] = tools
            if tool_choice is not None:
                kwargs["tool_choice"] = tool_choice
        if response_format is not None:
            kwargs["response_format"] = response_format
        if self.settings.thinking_disabled:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}

        try:
            response = client.chat.completions.create(**kwargs)
        except Exception as exc:  # SDK errors contain useful upstream details
            raise LLMError(f"DeepSeek request failed: {type(exc).__name__}: {exc}") from exc

        if not response.choices:
            raise LLMError("DeepSeek returned no choices")
        choice = response.choices[0]
        message = choice.message
        out: dict[str, Any] = {"role": "assistant", "content": message.content}
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls:
            out["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in tool_calls
            ]
        usage = {}
        if response.usage is not None:
            usage = response.usage.model_dump()
        return ChatResult(
            message=out,
            usage=usage,
            model=getattr(response, "model", self.settings.deepseek_model),
            finish_reason=getattr(choice, "finish_reason", None),
        )


class _ZhipuBase:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client: httpx.Client | None = None

    def _get_client(self) -> httpx.Client:
        if not self.settings.zhipu_api_key:
            raise LLMConfigurationError("ZHIPU_API_KEY is not configured")
        if self._client is None:
            self._client = httpx.Client(
                base_url=self.settings.zhipu_base_url.rstrip("/"),
                timeout=self.settings.zhipu_timeout_s,
                headers={
                    "Authorization": f"Bearer {self.settings.zhipu_api_key}",
                    "Content-Type": "application/json",
                },
            )
        return self._client

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        client = self._get_client()
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = client.post(path, json=payload)
                if response.status_code < 500 and response.status_code != 429:
                    response.raise_for_status()
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ExternalServiceError("Zhipu returned a non-object JSON response")
                return data
            except httpx.HTTPStatusError as exc:
                last_error = exc
                if exc.response.status_code < 500 and exc.response.status_code != 429:
                    break
            except Exception as exc:
                last_error = exc
            if attempt == 0:
                time.sleep(0.4)
        raise ExternalServiceError(
            f"Zhipu request failed ({path}): "
            f"{type(last_error).__name__}: {last_error}"
        ) from last_error


class ZhipuEmbeddingClient(_ZhipuBase):
    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ExternalServiceError("Embedding input contains an empty text")
        vectors: list[list[float]] = []
        batch_size = max(1, min(64, self.settings.zhipu_embedding_batch_size))
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            payload = self._post(
                "/embeddings",
                {
                    "model": self.settings.zhipu_embedding_model,
                    "input": batch,
                    "dimensions": self.settings.zhipu_embedding_dim,
                },
            )
            data = payload.get("data")
            if not isinstance(data, list):
                raise ExternalServiceError("Zhipu embedding response has no data list")
            if len(data) != len(batch):
                raise ExternalServiceError(
                    f"Zhipu embedding count mismatch: got {len(data)} for {len(batch)}"
                )
            ordered = sorted(
                data,
                key=lambda item: int(item.get("index", 0))
                if isinstance(item, dict)
                else 0,
            )
            for item in ordered:
                if not isinstance(item, dict) or not isinstance(item.get("embedding"), list):
                    raise ExternalServiceError("Zhipu embedding item is malformed")
                vector = [float(value) for value in item["embedding"]]
                if len(vector) != self.settings.zhipu_embedding_dim:
                    raise ExternalServiceError(
                        f"Zhipu returned dimension {len(vector)}, "
                        f"expected {self.settings.zhipu_embedding_dim}"
                    )
                vectors.append(vector)
        return vectors


class ZhipuRerankClient(_ZhipuBase):
    def rerank(
        self, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]:
        if not documents:
            return []
        payload = self._post(
            "/rerank",
            {
                "model": self.settings.zhipu_rerank_model,
                "query": query,
                "documents": documents,
                "top_n": max(1, top_n),
                "return_raw_scores": self.settings.zhipu_rerank_return_raw_scores,
            },
        )
        results = payload.get("results")
        if results is None:
            results = payload.get("data")
        if not isinstance(results, list):
            raise ExternalServiceError("Zhipu rerank response has no results list")
        parsed: list[tuple[int, float]] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            score = item.get("relevance_score", item.get("score"))
            if index is None or score is None:
                continue
            try:
                parsed.append((int(index), float(score)))
            except (TypeError, ValueError):
                continue
        if not parsed:
            raise ExternalServiceError("Zhipu rerank returned no usable results")
        return sorted(parsed, key=lambda value: value[1], reverse=True)[:top_n]
