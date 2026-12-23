from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .utils import json_dumps, utc_now

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    snapshot_id INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    doc_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    doc_version INTEGER NOT NULL,
    chunk_order INTEGER NOT NULL,
    heading_path TEXT NOT NULL,
    content TEXT NOT NULL,
    char_start INTEGER NOT NULL,
    char_end INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    embedding BLOB NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_dim INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_version
    ON chunks(doc_id, doc_version);

CREATE TABLE IF NOT EXISTS traces (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    question TEXT NOT NULL,
    status TEXT NOT NULL,
    answer_text TEXT,
    final_answer_json TEXT,
    refusal_reason TEXT,
    snapshot_id INTEGER,
    model_ids_json TEXT,
    prompt_versions_json TEXT,
    token_usage_json TEXT,
    latency_ms INTEGER
);

CREATE INDEX IF NOT EXISTS idx_traces_created_at
    ON traces(created_at DESC);

CREATE TABLE IF NOT EXISTS trace_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trace_id TEXT NOT NULL REFERENCES traces(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(trace_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_trace_events_trace_seq
    ON trace_events(trace_id, seq);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            row = conn.execute("SELECT id FROM kb_meta WHERE id = 1").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO kb_meta(id, snapshot_id, updated_at) VALUES (1, 0, ?)",
                    (utc_now(),),
                )

    # --- knowledge base metadata -------------------------------------------------
    def get_snapshot_id(self) -> int:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT snapshot_id FROM kb_meta WHERE id = 1"
            ).fetchone()
            return int(row["snapshot_id"]) if row else 0

    def bump_snapshot(self, conn: sqlite3.Connection) -> int:
        now = utc_now()
        cur = conn.execute(
            "UPDATE kb_meta SET snapshot_id = snapshot_id + 1, updated_at = ? WHERE id = 1",
            (now,),
        )
        if cur.rowcount == 0:
            conn.execute(
                "INSERT INTO kb_meta(id, snapshot_id, updated_at) VALUES (1, 1, ?)",
                (now,),
            )
        row = conn.execute(
            "SELECT snapshot_id FROM kb_meta WHERE id = 1"
        ).fetchone()
        return int(row["snapshot_id"])

    # --- documents ---------------------------------------------------------------
    def list_documents(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.name, d.doc_version, d.updated_at,
                       (SELECT COUNT(*) FROM chunks c
                         WHERE c.doc_id = d.id AND c.doc_version = d.doc_version) AS chunk_count
                FROM documents d
                ORDER BY d.updated_at DESC, d.name ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT d.id, d.name, d.doc_version, d.updated_at, d.content,
                       (SELECT COUNT(*) FROM chunks c
                         WHERE c.doc_id = d.id AND c.doc_version = d.doc_version) AS chunk_count
                FROM documents d
                WHERE d.id = ?
                """,
                (doc_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_documents_by_names(self, names: list[str]) -> dict[str, dict[str, Any]]:
        if not names:
            return {}
        placeholders = ",".join("?" for _ in names)
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT id, name, doc_version FROM documents WHERE name IN ({placeholders})",
                tuple(names),
            ).fetchall()
            return {row["name"]: dict(row) for row in rows}

    def insert_document(
        self,
        conn: sqlite3.Connection,
        *,
        doc_id: str,
        name: str,
        content: str,
        content_hash: str,
        doc_version: int,
        created_at: str,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO documents(id, name, content, content_hash, doc_version, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (doc_id, name, content, content_hash, doc_version, created_at, updated_at),
        )

    def update_document(
        self,
        conn: sqlite3.Connection,
        *,
        doc_id: str,
        content: str,
        content_hash: str,
        doc_version: int,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE documents
               SET content = ?, content_hash = ?, doc_version = ?, updated_at = ?
             WHERE id = ?
            """,
            (content, content_hash, doc_version, updated_at, doc_id),
        )

    def delete_chunks_for_doc(self, conn: sqlite3.Connection, doc_id: str) -> None:
        conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))

    def insert_chunks(self, conn: sqlite3.Connection, chunks: list[dict[str, Any]]) -> None:
        if not chunks:
            return
        conn.executemany(
            """
            INSERT INTO chunks(
                id, doc_id, doc_version, chunk_order, heading_path, content,
                char_start, char_end, content_hash, embedding, embedding_model,
                embedding_dim, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk["id"],
                    chunk["doc_id"],
                    chunk["doc_version"],
                    chunk["chunk_order"],
                    json_dumps(chunk["heading_path"]),
                    chunk["content"],
                    chunk["char_start"],
                    chunk["char_end"],
                    chunk["content_hash"],
                    chunk["embedding"],
                    chunk["embedding_model"],
                    chunk["embedding_dim"],
                    chunk["created_at"],
                )
                for chunk in chunks
            ],
        )

    def delete_document(self, conn: sqlite3.Connection, doc_id: str) -> None:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

    # --- search index source -----------------------------------------------------
    def load_kb_state(self) -> tuple[int, list[dict[str, Any]]]:
        with self.connection() as conn:
            meta = conn.execute(
                "SELECT snapshot_id FROM kb_meta WHERE id = 1"
            ).fetchone()
            rows = conn.execute(
                """
                SELECT c.id AS chunk_id, c.doc_id, c.doc_version, c.chunk_order,
                       d.name AS doc_name, c.heading_path, c.content,
                       c.char_start, c.char_end, c.content_hash,
                       c.embedding, c.embedding_model, c.embedding_dim
                FROM chunks c
                JOIN documents d
                  ON d.id = c.doc_id AND d.doc_version = c.doc_version
                ORDER BY d.name ASC, c.chunk_order ASC
                """
            ).fetchall()
            return (int(meta["snapshot_id"]) if meta else 0, [dict(row) for row in rows])

    def count_active_chunks(self) -> int:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS count
                FROM chunks c
                JOIN documents d
                  ON d.id = c.doc_id AND d.doc_version = c.doc_version
                """
            ).fetchone()
            return int(row["count"]) if row else 0

    # --- traces ------------------------------------------------------------------
    def create_trace(
        self,
        conn: sqlite3.Connection,
        *,
        trace_id: str,
        question: str,
        snapshot_id: int,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO traces(id, created_at, question, status, snapshot_id)
            VALUES (?, ?, ?, 'running', ?)
            """,
            (trace_id, created_at, question, snapshot_id),
        )

    def append_trace_event(
        self,
        conn: sqlite3.Connection,
        *,
        trace_id: str,
        event_type: str,
        payload: dict[str, Any],
        created_at: str,
    ) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM trace_events WHERE trace_id = ?",
            (trace_id,),
        ).fetchone()
        seq = int(row["next_seq"])
        conn.execute(
            """
            INSERT INTO trace_events(trace_id, seq, event_type, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (trace_id, seq, event_type, json_dumps(payload), created_at),
        )
        return seq

    def complete_trace(
        self,
        conn: sqlite3.Connection,
        *,
        trace_id: str,
        status: str,
        answer_text: str,
        final_answer_json: str,
        refusal_reason: str | None,
        model_ids_json: str,
        prompt_versions_json: str,
        token_usage_json: str,
        latency_ms: int,
    ) -> None:
        conn.execute(
            """
            UPDATE traces
               SET status = ?, answer_text = ?, final_answer_json = ?,
                   refusal_reason = ?, model_ids_json = ?, prompt_versions_json = ?,
                   token_usage_json = ?, latency_ms = ?
             WHERE id = ?
            """,
            (
                status,
                answer_text,
                final_answer_json,
                refusal_reason,
                model_ids_json,
                prompt_versions_json,
                token_usage_json,
                latency_ms,
                trace_id,
            ),
        )

    def list_traces(self, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, question, status, refusal_reason, latency_ms
                FROM traces
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM traces WHERE id = ?",
                (trace_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_trace_events(self, trace_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT seq, event_type, payload_json, created_at
                FROM trace_events
                WHERE trace_id = ?
                ORDER BY seq ASC
                """,
                (trace_id,),
            ).fetchall()
            return [dict(row) for row in rows]
