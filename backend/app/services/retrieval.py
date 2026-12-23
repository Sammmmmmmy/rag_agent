from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from ..config import Settings
from ..db import Database
from .chunking import build_embedding_text, tokenize_for_bm25
from .clients import EmbeddingClient, RerankClient


@dataclass
class ChunkRecord:
    chunk_id: str
    doc_id: str
    doc_version: int
    doc_name: str
    heading_path: list[str]
    content: str
    char_start: int
    char_end: int
    embedding: np.ndarray

    @property
    def embedding_text(self) -> str:
        return build_embedding_text(self.heading_path, self.content)

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "doc_version": self.doc_version,
            "doc_name": self.doc_name,
            "heading_path": self.heading_path,
            "char_start": self.char_start,
            "char_end": self.char_end,
        }

    def content_dict(self) -> dict[str, Any]:
        return {**self.metadata_dict(), "content": self.content}


@dataclass(frozen=True)
class RetrievalHit:
    chunk: ChunkRecord
    dense_rank: int | None = None
    bm25_rank: int | None = None
    rrf_rank: int | None = None
    rerank_rank: int | None = None
    dense_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    final_rank: int = 0

    def to_payload(self) -> dict[str, Any]:
        return {
            **self.chunk.metadata_dict(),
            "content": self.chunk.content,
            "final_rank": self.final_rank,
            "dense_rank": self.dense_rank,
            "bm25_rank": self.bm25_rank,
            "rrf_rank": self.rrf_rank,
            "rerank_rank": self.rerank_rank,
            "dense_score": self.dense_score,
            "bm25_score": self.bm25_score,
            "rrf_score": self.rrf_score,
            "rerank_score": self.rerank_score,
        }


@dataclass(frozen=True)
class SearchResult:
    hits: list[RetrievalHit]
    rerank_error: str | None = None


@dataclass
class IndexSnapshot:
    snapshot_id: int
    chunks: list[ChunkRecord] = field(default_factory=list)
    bm25: BM25Okapi | None = None
    matrix: np.ndarray = field(
        default_factory=lambda: np.empty((0, 0), dtype=np.float32)
    )

    @classmethod
    def empty(cls, snapshot_id: int = 0) -> "IndexSnapshot":
        return cls(snapshot_id=snapshot_id)


class RetrievalService:
    def __init__(
        self,
        db: Database,
        embedder: EmbeddingClient,
        reranker: RerankClient,
        settings: Settings,
    ):
        self.db = db
        self.embedder = embedder
        self.reranker = reranker
        self.settings = settings
        self._lock = threading.RLock()
        self._snapshot = IndexSnapshot.empty()

    def reload(self) -> None:
        snapshot_id, rows = self.db.load_kb_state()
        chunks: list[ChunkRecord] = []
        embeddings: list[np.ndarray] = []
        dimension: int | None = None
        for row in rows:
            try:
                heading_path = json.loads(row["heading_path"])
            except (TypeError, json.JSONDecodeError):
                heading_path = []
            raw = row["embedding"]
            vector = np.frombuffer(raw, dtype=np.float32).copy()
            if dimension is None:
                dimension = int(vector.shape[0])
            elif vector.shape[0] != dimension:
                raise ValueError("Inconsistent embedding dimensions in the knowledge base")
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
            chunk = ChunkRecord(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                doc_version=int(row["doc_version"]),
                doc_name=row["doc_name"],
                heading_path=list(heading_path),
                content=row["content"],
                char_start=int(row["char_start"]),
                char_end=int(row["char_end"]),
                embedding=vector,
            )
            chunks.append(chunk)
            embeddings.append(vector)

        if chunks:
            matrix = np.vstack(embeddings).astype(np.float32)
            tokens = [tokenize_for_bm25(chunk.embedding_text) for chunk in chunks]
            bm25 = BM25Okapi(tokens) if any(tokens) else None
        else:
            matrix = np.empty((0, self.settings.zhipu_embedding_dim), dtype=np.float32)
            bm25 = None
        snapshot = IndexSnapshot(
            snapshot_id=snapshot_id,
            chunks=chunks,
            bm25=bm25,
            matrix=matrix,
        )
        with self._lock:
            self._snapshot = snapshot

    def snapshot(self) -> IndexSnapshot:
        with self._lock:
            return self._snapshot

    def _dense_ranks(self, snapshot: IndexSnapshot, query: str) -> tuple[np.ndarray, list[int]]:
        if not snapshot.chunks:
            return np.empty(0, dtype=np.float32), []
        vector = self.embedder.embed([query])[0]
        query_vector = np.asarray(vector, dtype=np.float32)
        if query_vector.ndim != 1:
            raise ValueError("Embedding service returned a non-vector result")
        norm = float(np.linalg.norm(query_vector))
        if norm > 0:
            query_vector = query_vector / norm
        if snapshot.matrix.shape[1] != query_vector.shape[0]:
            raise ValueError(
                f"Query embedding dimension {query_vector.shape[0]} does not match "
                f"index dimension {snapshot.matrix.shape[1]}"
            )
        scores = snapshot.matrix @ query_vector
        count = min(len(scores), self.settings.retrieval_candidates)
        ranked = [int(index) for index in np.argsort(-scores, kind="stable")]
        # Drop non-positive similarities: they are not useful evidence and
        # would otherwise introduce arbitrary ties into RRF, especially in
        # tiny demo knowledge bases.
        order = [index for index in ranked if scores[index] > 0.0][:count]
        return scores, order

    def _bm25_ranks(self, snapshot: IndexSnapshot, query: str) -> tuple[np.ndarray, list[int]]:
        if snapshot.bm25 is None or not snapshot.chunks:
            return np.empty(0, dtype=np.float32), []
        scores = snapshot.bm25.get_scores(tokenize_for_bm25(query))
        count = min(len(scores), self.settings.retrieval_candidates)
        ranked = [int(index) for index in np.argsort(-scores, kind="stable")]
        # BM25Okapi can assign 0 (or less) to every document in a tiny corpus;
        # such a ranking carries no signal and should not enter RRF.
        order = [index for index in ranked if scores[index] > 0.0][:count]
        return scores, order

    def search(self, snapshot: IndexSnapshot, query: str) -> SearchResult:
        query = query.strip()
        if not query:
            raise ValueError("query must not be empty")
        if len(query) > self.settings.max_query_chars:
            raise ValueError("query is too long")
        if not snapshot.chunks:
            return SearchResult([])

        dense_scores, dense_order = self._dense_ranks(snapshot, query)
        bm25_scores, bm25_order = self._bm25_ranks(snapshot, query)

        dense_rank = {index: rank for rank, index in enumerate(dense_order, start=1)}
        bm25_rank = {index: rank for rank, index in enumerate(bm25_order, start=1)}
        rrf_scores: dict[int, float] = {}
        for rank, index in enumerate(dense_order, start=1):
            rrf_scores[index] = rrf_scores.get(index, 0.0) + 1.0 / (
                self.settings.rrf_k + rank
            )
        for rank, index in enumerate(bm25_order, start=1):
            rrf_scores[index] = rrf_scores.get(index, 0.0) + 1.0 / (
                self.settings.rrf_k + rank
            )
        rrf_order = sorted(
            rrf_scores,
            key=lambda index: (-rrf_scores[index], index),
        )[: self.settings.retrieval_candidates]
        rrf_rank = {index: rank for rank, index in enumerate(rrf_order, start=1)}
        if not rrf_order:
            return SearchResult([])

        rerank_error: str | None = None
        selected: list[tuple[int, int | None, float | None]] = []
        if self.settings.rerank_enabled:
            documents = [snapshot.chunks[index].embedding_text for index in rrf_order]
            try:
                reranked = self.reranker.rerank(
                    query, documents, len(rrf_order)
                )
                valid: list[tuple[int, float]] = []
                for local_index, score in reranked:
                    if (
                        not isinstance(local_index, int)
                        or local_index < 0
                        or local_index >= len(rrf_order)
                    ):
                        continue
                    valid.append((local_index, float(score)))
                # A reranker can return ties (the default Zhipu relevance score is
                # often saturated at 1.0). Sorting with local_index makes the RRF
                # order the deterministic tie-break and does not depend on API
                # response order.
                valid.sort(key=lambda pair: (-pair[1], pair[0]))
                seen: set[int] = set()
                for local_index, score in valid:
                    if local_index in seen:
                        continue
                    seen.add(local_index)
                    selected.append(
                        (rrf_order[local_index], len(selected) + 1, score)
                    )
                    if len(selected) >= self.settings.retrieval_top_k:
                        break
                if not selected:
                    raise ValueError("rerank returned no usable candidates")
            except Exception as exc:
                rerank_error = f"{type(exc).__name__}: {exc}"
                selected = []
        if not selected:
            selected = [
                (index, None, None)
                for index in rrf_order[: self.settings.retrieval_top_k]
            ]

        hits: list[RetrievalHit] = []
        for final_rank, (index, rerank_rank, rerank_score) in enumerate(selected, start=1):
            chunk = snapshot.chunks[index]
            hits.append(
                RetrievalHit(
                    chunk=chunk,
                    dense_rank=dense_rank.get(index),
                    bm25_rank=bm25_rank.get(index),
                    rrf_rank=rrf_rank.get(index),
                    rerank_rank=rerank_rank,
                    dense_score=(
                        float(dense_scores[index])
                        if dense_scores.size > index
                        else None
                    ),
                    bm25_score=(
                        float(bm25_scores[index])
                        if bm25_scores.size > index
                        else None
                    ),
                    rrf_score=rrf_scores.get(index),
                    rerank_score=rerank_score,
                    final_rank=final_rank,
                )
            )
        return SearchResult(hits=hits, rerank_error=rerank_error)
