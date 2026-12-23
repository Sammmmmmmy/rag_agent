from __future__ import annotations

import io
import zipfile

import pytest

from app.container import build_services
from app.services.ingestion import (
    DocumentConflictError,
    IncomingFile,
    InvalidDocumentError,
)
from tests.fakes import (
    FakeChatClient,
    FakeReranker,
    HashingEmbedder,
    build_test_services,
    make_settings,
)


REFUND_V1 = (
    "# 退款\n"
    "退款需要在签收后 7 天内申请。\n\n"
    "## 到账\n"
    "退款通常在 3 个工作日内到账。\n"
)
REFUND_V2 = "# 退款\n退款申请需要联系人工客服。\n"
PLAN = "# 套餐\n基础版每月 10 元。\n"


def test_import_conflict_replace_and_delete(tmp_path):
    services, _, _, _ = build_test_services(tmp_path)

    result = services.documents.import_files(
        [
            IncomingFile("refund.md", REFUND_V1.encode()),
            IncomingFile("plan.md", PLAN.encode()),
        ]
    )
    assert result.snapshot_id == 1
    assert {doc.name for doc in result.documents} == {"refund.md", "plan.md"}
    assert all(doc.chunk_count > 0 for doc in result.documents)

    snapshot = services.retrieval.snapshot()
    assert snapshot.snapshot_id == 1
    assert snapshot.chunks
    search = services.retrieval.search(snapshot, "退款 到账")
    assert search.rerank_error is None
    assert search.hits
    assert "refund.md" in {hit.chunk.doc_name for hit in search.hits}

    with pytest.raises(DocumentConflictError):
        services.documents.import_files(
            [IncomingFile("refund.md", REFUND_V2.encode())],
            on_conflict="reject",
        )
    assert len(services.documents.list_documents()) == 2
    assert services.retrieval.snapshot().snapshot_id == 1

    replaced = services.documents.import_files(
        [IncomingFile("refund.md", REFUND_V2.encode())],
        on_conflict="replace",
    )
    assert replaced.replaced == ["refund.md"]
    assert replaced.snapshot_id == 2
    refund = next(
        doc for doc in services.documents.list_documents() if doc.name == "refund.md"
    )
    assert refund.doc_version == 2
    assert refund.chunk_count == 1
    assert "人工客服" in services.documents.get_document(refund.id).content
    old_chunks = {
        chunk.chunk_id for chunk in snapshot.chunks if chunk.doc_name == "refund.md"
    }
    new_chunks = {chunk.chunk_id for chunk in services.retrieval.snapshot().chunks}
    assert old_chunks.isdisjoint(new_chunks)
    assert services.retrieval.search(services.retrieval.snapshot(), "退款").hits

    deleted_snapshot = services.documents.delete_document(refund.id)
    assert deleted_snapshot == 3
    assert services.documents.list_documents()
    assert all(
        chunk.doc_name != "refund.md"
        for chunk in services.retrieval.snapshot().chunks
    )


def test_zip_import_and_duplicate_names(tmp_path):
    services, _, _, _ = build_test_services(tmp_path)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("refund.md", REFUND_V1)
        archive.writestr("plan.md", PLAN)
        archive.writestr("ignore.txt", "not markdown")
    result = services.documents.import_files(
        [IncomingFile("bundle.zip", buffer.getvalue())]
    )
    assert {doc.name for doc in result.documents} == {"refund.md", "plan.md"}

    with pytest.raises(InvalidDocumentError):
        services.documents.import_files(
            [
                IncomingFile("dup.md", b"# one\nbody\n"),
                IncomingFile("dup.md", b"# two\nbody\n"),
            ]
        )
    with pytest.raises(InvalidDocumentError):
        services.documents.import_files([IncomingFile("notes.txt", b"hello")])


def test_rerank_failure_falls_back_to_rrf(tmp_path):
    settings = make_settings(tmp_path)
    services = build_services(
        settings,
        chat_client=FakeChatClient(),
        embedding_client=HashingEmbedder(),
        rerank_client=FakeReranker(fail=True),
    )
    services.documents.import_files([IncomingFile("refund.md", REFUND_V1.encode())])
    result = services.retrieval.search(services.retrieval.snapshot(), "退款")
    assert result.hits
    assert result.rerank_error is not None
    assert result.hits[0].rerank_score is None
