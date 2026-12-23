from __future__ import annotations

import io
import threading
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable

import numpy as np

from ..config import Settings
from ..db import Database
from ..schemas import DocumentDetail, DocumentSummary, ImportResult
from ..utils import sha256_text, utc_now
from .chunking import ChunkDraft, build_embedding_text, chunk_markdown
from .clients import EmbeddingClient


class DocumentServiceError(RuntimeError):
    pass


class InvalidDocumentError(DocumentServiceError):
    pass


class DocumentNotFoundError(DocumentServiceError):
    pass


class DocumentConflictError(DocumentServiceError):
    def __init__(self, conflicts: list[dict[str, str]]):
        self.conflicts = conflicts
        super().__init__("one or more documents already exist")


@dataclass(frozen=True)
class IncomingFile:
    filename: str
    data: bytes


@dataclass
class MarkdownDocument:
    name: str
    content: str
    chunk_drafts: list[ChunkDraft] = field(default_factory=list)
    doc_id: str = ""
    doc_version: int = 0
    existing: bool = False


@dataclass
class PreparedDocument:
    doc_id: str
    name: str
    content: str
    content_hash: str
    doc_version: int
    action: str
    chunks: list[dict]
    created_at: str
    updated_at: str


def _basename(filename: str) -> str:
    name = filename.replace("\\", "/")
    base = PurePosixPath(name).name.strip()
    if not base:
        raise InvalidDocumentError("file name is empty")
    return base


def _decode_markdown(data: bytes, name: str) -> str:
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InvalidDocumentError(f"{name} is not valid UTF-8 Markdown") from exc
    if not content.strip():
        raise InvalidDocumentError(f"{name} is empty")
    return content


class DocumentService:
    def __init__(
        self,
        db: Database,
        embedder: EmbeddingClient,
        settings: Settings,
        on_changed: Callable[[], None] | None = None,
    ):
        self.db = db
        self.embedder = embedder
        self.settings = settings
        self.on_changed = on_changed
        self._lock = threading.RLock()

    # --- public API --------------------------------------------------------------
    def list_documents(self) -> list[DocumentSummary]:
        return [DocumentSummary(**row) for row in self.db.list_documents()]

    def get_document(self, doc_id: str) -> DocumentDetail:
        row = self.db.get_document(doc_id)
        if not row:
            raise DocumentNotFoundError(f"document {doc_id} not found")
        return DocumentDetail(**row)

    def import_files(
        self,
        files: list[IncomingFile],
        *,
        on_conflict: str = "reject",
    ) -> ImportResult:
        if on_conflict not in {"reject", "replace"}:
            raise InvalidDocumentError("on_conflict must be reject or replace")
        if not files:
            raise InvalidDocumentError("no files provided")

        with self._lock:
            documents = self._extract_documents(files)
            existing = self.db.get_documents_by_names([doc.name for doc in documents])
            conflicts = [
                {"name": doc.name, "document_id": existing[doc.name]["id"]}
                for doc in documents
                if doc.name in existing
            ]
            if conflicts and on_conflict == "reject":
                raise DocumentConflictError(conflicts)

            for doc in documents:
                existing_row = existing.get(doc.name)
                if existing_row:
                    doc.doc_id = existing_row["id"]
                    doc.doc_version = int(existing_row["doc_version"]) + 1
                    doc.existing = True
                else:
                    doc.doc_id = uuid.uuid4().hex
                    doc.doc_version = 1
                    doc.existing = False
                drafts = chunk_markdown(
                    doc.content,
                    target_chars=self.settings.chunk_target_chars,
                    max_chars=self.settings.chunk_max_chars,
                    overlap_chars=self.settings.chunk_overlap_chars,
                )
                if not drafts:
                    raise InvalidDocumentError(
                        f"{doc.name} has no usable Markdown content for indexing"
                    )
                doc.chunk_drafts = drafts

            embedding_texts: list[str] = []
            for doc in documents:
                for draft in doc.chunk_drafts:
                    embedding_texts.append(build_embedding_text(draft.heading_path, draft.content))
            vectors = self.embedder.embed(embedding_texts)
            if len(vectors) != len(embedding_texts):
                raise DocumentServiceError(
                    f"embedding count mismatch: got {len(vectors)}, expected {len(embedding_texts)}"
                )

            now = utc_now()
            prepared: list[PreparedDocument] = []
            cursor = 0
            for doc in documents:
                chunk_rows: list[dict] = []
                for draft in doc.chunk_drafts:
                    raw_vector = np.asarray(vectors[cursor], dtype=np.float32)
                    cursor += 1
                    if raw_vector.ndim != 1 or raw_vector.shape[0] == 0:
                        raise DocumentServiceError("embedding service returned an invalid vector")
                    norm = float(np.linalg.norm(raw_vector))
                    if norm > 0:
                        raw_vector = raw_vector / norm
                    chunk_id = f"{doc.doc_id}:{doc.doc_version}:{draft.order:04d}"
                    chunk_rows.append(
                        {
                            "id": chunk_id,
                            "doc_id": doc.doc_id,
                            "doc_version": doc.doc_version,
                            "chunk_order": draft.order,
                            "heading_path": draft.heading_path,
                            "content": draft.content,
                            "char_start": draft.char_start,
                            "char_end": draft.char_end,
                            "content_hash": sha256_text(draft.content),
                            "embedding": raw_vector.astype(np.float32).tobytes(),
                            "embedding_model": self.settings.zhipu_embedding_model,
                            "embedding_dim": int(raw_vector.shape[0]),
                            "created_at": now,
                        }
                    )
                prepared.append(
                    PreparedDocument(
                        doc_id=doc.doc_id,
                        name=doc.name,
                        content=doc.content,
                        content_hash=sha256_text(doc.content),
                        doc_version=doc.doc_version,
                        action="replace" if doc.existing else "insert",
                        chunks=chunk_rows,
                        created_at=now,
                        updated_at=now,
                    )
                )

            snapshot_id = self._write_prepared(prepared)
            self._notify_changed()

            affected_names = {doc.name for doc in documents}
            summaries = [
                DocumentSummary(
                    id=doc.doc_id,
                    name=doc.name,
                    doc_version=doc.doc_version,
                    chunk_count=len(doc.chunks),
                    updated_at=doc.updated_at,
                )
                for doc in prepared
                if doc.name in affected_names
            ]
            return ImportResult(
                documents=summaries,
                replaced=[doc.name for doc in prepared if doc.action == "replace"],
                snapshot_id=snapshot_id,
            )

    def delete_document(self, doc_id: str) -> int:
        with self._lock:
            if not self.db.get_document(doc_id):
                raise DocumentNotFoundError(f"document {doc_id} not found")
            with self.db.connection() as conn:
                self.db.delete_document(conn, doc_id)
                snapshot_id = self.db.bump_snapshot(conn)
            self._notify_changed()
            return snapshot_id

    # --- internals ---------------------------------------------------------------
    def _extract_documents(self, files: list[IncomingFile]) -> list[MarkdownDocument]:
        documents: list[MarkdownDocument] = []
        for file in files:
            name = _basename(file.filename)
            lower = name.lower()
            if lower.endswith(".md"):
                documents.append(
                    MarkdownDocument(
                        name=name,
                        content=_decode_markdown(file.data, name),
                    )
                )
            elif lower.endswith(".zip"):
                try:
                    archive = zipfile.ZipFile(io.BytesIO(file.data))
                except zipfile.BadZipFile as exc:
                    raise InvalidDocumentError(f"{name} is not a valid zip archive") from exc
                with archive:
                    found = False
                    for info in archive.infolist():
                        if info.is_dir():
                            continue
                        entry_name = _basename(info.filename)
                        if not entry_name.lower().endswith(".md"):
                            continue
                        found = True
                        documents.append(
                            MarkdownDocument(
                                name=entry_name,
                                content=_decode_markdown(archive.read(info), entry_name),
                            )
                        )
                    if not found:
                        raise InvalidDocumentError(f"{name} contains no Markdown files")
            else:
                raise InvalidDocumentError(
                    f"{name} is not supported; only .md and .zip files are accepted"
                )
        if not documents:
            raise InvalidDocumentError("no Markdown documents found")

        seen: set[str] = set()
        duplicates: set[str] = set()
        for doc in documents:
            if doc.name in seen:
                duplicates.add(doc.name)
            seen.add(doc.name)
        if duplicates:
            raise InvalidDocumentError(
                "duplicate document names in the same upload: "
                + ", ".join(sorted(duplicates))
            )
        return documents

    def _write_prepared(self, prepared: list[PreparedDocument]) -> int:
        with self.db.connection() as conn:
            for doc in prepared:
                if doc.action == "replace":
                    self.db.update_document(
                        conn,
                        doc_id=doc.doc_id,
                        content=doc.content,
                        content_hash=doc.content_hash,
                        doc_version=doc.doc_version,
                        updated_at=doc.updated_at,
                    )
                    self.db.delete_chunks_for_doc(conn, doc.doc_id)
                else:
                    self.db.insert_document(
                        conn,
                        doc_id=doc.doc_id,
                        name=doc.name,
                        content=doc.content,
                        content_hash=doc.content_hash,
                        doc_version=doc.doc_version,
                        created_at=doc.created_at,
                        updated_at=doc.updated_at,
                    )
                self.db.insert_chunks(conn, doc.chunks)
            return self.db.bump_snapshot(conn)

    def _notify_changed(self) -> None:
        if self.on_changed is not None:
            self.on_changed()
