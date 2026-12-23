from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel

from .clients import ChatClient
from .tracing import TraceSession

ModelT = TypeVar("ModelT", bound=BaseModel)


class StructuredOutputError(RuntimeError):
    pass


@dataclass(frozen=True)
class StructuredResult:
    parsed: Any
    raw: str


def _extract_json_object(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("response contains no JSON object")
    return stripped[start : end + 1]


def call_json_model(
    chat: ChatClient,
    trace: TraceSession,
    *,
    prompt_key: str,
    prompt_version: str,
    system_prompt: str,
    user_prompt: str,
    result_type: type[ModelT],
    max_tokens: int = 4096,
) -> StructuredResult:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    last_error: Exception | None = None
    for attempt in range(1, 3):
        result = chat.chat(
            messages,
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=max_tokens,
        )
        trace.record_llm(
            result,
            prompt_key=prompt_key,
            prompt_version=prompt_version,
        )
        raw = result.message.get("content") or ""
        try:
            payload = json.loads(_extract_json_object(raw))
            if not isinstance(payload, dict):
                raise ValueError("JSON response is not an object")
            return StructuredResult(parsed=result_type.model_validate(payload), raw=raw)
        except Exception as exc:
            last_error = exc
            trace.event(
                "structured_output_error",
                {
                    "stage": prompt_key,
                    "attempt": attempt,
                    "error": f"{type(exc).__name__}: {exc}",
                    "raw": raw,
                },
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": (
                        "你上一次的输出不符合要求的 JSON 结构或字段规范。"
                        "请只输出一个符合系统要求的 JSON 对象，不要添加解释或 Markdown 代码围栏。"
                    ),
                },
            ]
    raise StructuredOutputError(
        f"{prompt_key} did not return valid JSON after 2 attempts: {last_error}"
    )
