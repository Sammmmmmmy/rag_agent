from __future__ import annotations

import json
import time
import uuid
from typing import Any

from ..db import Database
from ..schemas import (
    FinalAnswer,
    TraceDetail,
    TraceEventOut,
    TraceSummary,
)
from ..utils import json_dumps, utc_now
from .clients import ChatResult


class TraceService:
    def __init__(self, db: Database):
        self.db = db

    def start(self, *, question: str, snapshot_id: int) -> str:
        trace_id = uuid.uuid4().hex
        with self.db.connection() as conn:
            self.db.create_trace(
                conn,
                trace_id=trace_id,
                question=question,
                snapshot_id=snapshot_id,
                created_at=utc_now(),
            )
        return trace_id

    def event(self, trace_id: str, event_type: str, payload: dict[str, Any]) -> int:
        with self.db.connection() as conn:
            return self.db.append_trace_event(
                conn,
                trace_id=trace_id,
                event_type=event_type,
                payload=payload,
                created_at=utc_now(),
            )

    def complete(
        self,
        trace_id: str,
        *,
        final_answer: FinalAnswer,
        model_ids: list[str],
        prompt_versions: dict[str, str],
        token_usage: dict[str, Any],
        latency_ms: int,
    ) -> None:
        with self.db.connection() as conn:
            self.db.complete_trace(
                conn,
                trace_id=trace_id,
                status=final_answer.status,
                answer_text=final_answer.answer_text,
                final_answer_json=json_dumps(final_answer.model_dump(mode="json")),
                refusal_reason=final_answer.refusal_reason,
                model_ids_json=json_dumps(sorted(model_ids)),
                prompt_versions_json=json_dumps(prompt_versions),
                token_usage_json=json_dumps(token_usage),
                latency_ms=latency_ms,
            )

    def get(self, trace_id: str) -> TraceDetail | None:
        row = self.db.get_trace(trace_id)
        if not row:
            return None
        events = []
        for event in self.db.get_trace_events(trace_id):
            payload = {}
            try:
                payload = json.loads(event["payload_json"])
            except (TypeError, ValueError):
                payload = {"raw": event["payload_json"]}
            events.append(
                TraceEventOut(
                    seq=int(event["seq"]),
                    type=event["event_type"],
                    payload=payload,
                    created_at=event["created_at"],
                )
            )
        final_answer = None
        if row.get("final_answer_json"):
            try:
                final_answer = FinalAnswer.model_validate_json(row["final_answer_json"])
            except Exception:
                final_answer = None
        model_ids: list[str] = []
        if row.get("model_ids_json"):
            try:
                model_ids = list(json.loads(row["model_ids_json"]))
            except Exception:
                model_ids = []
        prompt_versions: dict[str, str] = {}
        if row.get("prompt_versions_json"):
            try:
                prompt_versions = dict(json.loads(row["prompt_versions_json"]))
            except Exception:
                prompt_versions = {}
        token_usage: dict[str, Any] = {}
        if row.get("token_usage_json"):
            try:
                token_usage = dict(json.loads(row["token_usage_json"]))
            except Exception:
                token_usage = {}
        return TraceDetail(
            id=row["id"],
            created_at=row["created_at"],
            question=row["question"],
            status=row["status"],
            refusal_reason=row.get("refusal_reason"),
            latency_ms=row.get("latency_ms"),
            final_answer=final_answer,
            events=events,
            model_ids=model_ids,
            prompt_versions=prompt_versions,
            token_usage=token_usage,
            snapshot_id=row.get("snapshot_id"),
        )

    def list(self, *, limit: int = 100, offset: int = 0) -> list[TraceSummary]:
        return [TraceSummary(**row) for row in self.db.list_traces(limit=limit, offset=offset)]


class TraceSession:
    """Collects model metadata and writes events for one question."""

    def __init__(self, service: TraceService, trace_id: str):
        self.service = service
        self.trace_id = trace_id
        self._started = time.perf_counter()
        self.model_ids: set[str] = set()
        self.prompt_versions: dict[str, str] = {}
        self.token_usage: dict[str, int] = {}

    def event(self, event_type: str, payload: dict[str, Any]) -> None:
        self.service.event(self.trace_id, event_type, payload)

    def record_llm(self, result: ChatResult, *, prompt_key: str, prompt_version: str) -> None:
        self.model_ids.add(result.model)
        self.prompt_versions[prompt_key] = prompt_version
        for key, value in (result.usage or {}).items():
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                self.token_usage[key] = self.token_usage.get(key, 0) + int(value)

    def finish(self, final_answer: FinalAnswer) -> None:
        latency_ms = int((time.perf_counter() - self._started) * 1000)
        self.service.complete(
            self.trace_id,
            final_answer=final_answer,
            model_ids=sorted(self.model_ids),
            prompt_versions=dict(self.prompt_versions),
            token_usage=dict(self.token_usage),
            latency_ms=latency_ms,
        )
