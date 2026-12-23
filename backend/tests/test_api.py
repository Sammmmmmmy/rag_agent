from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.application import create_app
from tests.fakes import FakeChatClient, build_test_services

ROOT = Path(__file__).resolve().parents[2]


REFUND_DOC = (
    "# 退款\n"
    "退款需要在签收后 7 天内申请。\n"
    "退款通常在 3 个工作日内到账。\n"
)
PLAN_DOC = "# 套餐\n基础版每月 10 元。\n"


def make_client(tmp_path):
    chat = FakeChatClient()
    services, _, _, _ = build_test_services(tmp_path, chat=chat)
    client = TestClient(create_app(services))
    return client, services, chat


def upload(client: TestClient, on_conflict: str | None = None):
    url = "/api/documents/import"
    if on_conflict:
        url += f"?on_conflict={on_conflict}"
    return client.post(
        url,
        files=[
            ("files", ("refund.md", REFUND_DOC.encode(), "text/markdown")),
            ("files", ("plan.md", PLAN_DOC.encode(), "text/markdown")),
        ],
    )


def test_api_upload_query_trace_export_conflict_and_delete(tmp_path):
    client, _, _ = make_client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["chunk_count"] == 0

    imported = upload(client)
    assert imported.status_code == 200
    payload = imported.json()
    assert payload["snapshot_id"] == 1
    assert {doc["name"] for doc in payload["documents"]} == {"refund.md", "plan.md"}
    refund_id = next(
        doc["id"] for doc in payload["documents"] if doc["name"] == "refund.md"
    )

    documents = client.get("/api/documents")
    assert documents.status_code == 200
    assert len(documents.json()) == 2

    detail = client.get(f"/api/documents/{refund_id}")
    assert detail.status_code == 200
    assert "退款需要" in detail.json()["content"]

    answer = client.post("/api/qa", json={"question": "退款需要多久？"})
    assert answer.status_code == 200
    final = answer.json()
    assert final["status"] == "answered"
    assert final["citations"][0]["doc_name"] == "refund.md"
    trace_id = final["trace_id"]

    traces = client.get("/api/traces")
    assert traces.status_code == 200
    assert any(item["id"] == trace_id for item in traces.json())
    trace_detail = client.get(f"/api/traces/{trace_id}")
    assert trace_detail.status_code == 200
    assert trace_detail.json()["final_answer"]["status"] == "answered"
    assert trace_detail.json()["events"]

    exported = client.get(f"/api/traces/{trace_id}/export")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    exported_payload = exported.json()
    assert exported_payload["id"] == trace_id
    assert exported_payload["final_answer"]["trace_id"] == trace_id

    conflict = upload(client)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "NAME_CONFLICT"
    conflict_names = {
        item["name"] for item in conflict.json()["detail"]["conflicts"]
    }
    assert conflict_names == {"refund.md", "plan.md"}

    replaced = upload(client, on_conflict="replace")
    assert replaced.status_code == 200
    assert {name for name in replaced.json()["replaced"]} == {"refund.md", "plan.md"}

    deleted = client.delete(f"/api/documents/{refund_id}")
    assert deleted.status_code == 200
    assert deleted.json()["snapshot_id"] == replaced.json()["snapshot_id"] + 1

    missing = client.get("/api/documents/does-not-exist")
    assert missing.status_code == 404
    missing_trace = client.get("/api/traces/does-not-exist")
    assert missing_trace.status_code == 404


def test_api_rejects_non_markdown_upload(tmp_path):
    client, _, _ = make_client(tmp_path)
    response = client.post(
        "/api/documents/import",
        files=[("files", ("notes.txt", b"hello", "text/plain"))],
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "INVALID_DOCUMENT"


@pytest.mark.skipif(
    not (ROOT / "frontend" / "dist" / "index.html").exists(),
    reason="frontend production build is not present",
)
def test_spa_fallback_and_api_404(tmp_path):
    client, _, _ = make_client(tmp_path)
    root = client.get("/")
    assert root.status_code == 200
    assert 'id="root"' in root.text
    chat = client.get("/chat")
    assert chat.status_code == 200
    assert chat.headers["content-type"].startswith("text/html")
    docs = client.get("/docs")
    assert docs.status_code == 200
    api_missing = client.get("/api/does-not-exist")
    assert api_missing.status_code == 404
    assert api_missing.headers["content-type"].startswith("application/json")
