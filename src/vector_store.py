"""Hybrid Vector + BM25 Knowledge Base supporting SQLite, PostgreSQL, and Supabase REST API."""

from __future__ import annotations

import base64
import json
import logging
import math
import re
import sqlite3
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from rank_bm25 import BM25Okapi

from .embeddings import EmbeddingClient
from .pdf_processor import PdfOcrEngine, ProcessedPdf, compute_file_hash, process_document, process_pdf
from .security import SUPPORTED_DOC_EXTENSIONS, ChunkEncryptor

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "he",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "to", "was", "were",
    "will", "with", "this", "these", "those", "there", "their", "they", "them",
    "we", "our", "you", "your", "can", "could", "should", "would", "may", "might",
    "had", "have", "been", "being", "not", "no", "but", "if", "into", "over",
    "under", "per", "any", "all", "such", "than", "then", "also", "only", "during",
    "observed", "branch", "department", "auditor", "audit", "finding", "found",
}


def tokenize_banking_text(text: str, drop_stopwords: bool = True) -> list[str]:
    """Tokenize text while preserving directive codes (SBB/78/2021), section numbers, and amounts."""
    normalized = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    raw_tokens = re.findall(r"[a-z0-9]+(?:[./\-][a-z0-9]+)*", normalized)
    tokens: list[str] = []
    for tok in raw_tokens:
        if drop_stopwords and tok in _STOPWORDS:
            continue
        if len(tok) < 2 and not tok.isdigit():
            continue
        tokens.append(tok)
        if "/" in tok or "-" in tok:
            for sub in re.split(r"[/\-]", tok):
                if len(sub) >= 2 and sub not in _STOPWORDS:
                    tokens.append(sub)
    return tokens


@dataclass
class DocumentRecord:
    doc_id: int
    filename: str
    doc_title: str
    file_hash: str
    total_pages: int
    chunk_count: int
    ocr_warning_pages: list[int]
    source_type: str
    indexed_at: str


@dataclass
class RetrievedChunk:
    chunk_id: int
    doc_title: str
    filename: str
    page_number: int
    section_heading: str
    content: str
    score: float
    bm25_score: float
    semantic_score: float


@dataclass
class SyncReport:
    added: list[str]
    updated: list[str]
    skipped: list[str]
    removed: list[str]
    warnings: list[str]


class KnowledgeBaseStore:
    """Persistent hybrid search store backed by Supabase REST, PostgreSQL, or SQLite."""

    def __init__(
        self,
        db_path: Path,
        embedding_client: EmbeddingClient | None = None,
        database_url: str = "",
        supabase_api_url: str = "",
        supabase_secret_key: str = "",
        encryptor: ChunkEncryptor | None = None,
        http_client: httpx.Client | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.db_path = db_path
        self.database_url = (database_url or "").strip()
        self.supabase_api_url = (supabase_api_url or "").strip().rstrip("/")
        if self.supabase_api_url and not self.supabase_api_url.endswith("/rest/v1"):
            self.supabase_api_url = f"{self.supabase_api_url}/rest/v1"
        self.supabase_secret_key = (supabase_secret_key or "").strip()

        self.is_supabase = bool(self.supabase_api_url and self.supabase_secret_key)
        self.is_postgres = (not self.is_supabase) and self.database_url.startswith(
            ("postgres://", "postgresql://")
        )
        if not self.is_supabase and not self.is_postgres:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.embedding_client = embedding_client or EmbeddingClient()
        self.encryptor = encryptor or ChunkEncryptor()
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self._http = http_client or (
            httpx.Client(timeout=30.0) if self.is_supabase else None
        )
        self._cache_lock = threading.RLock()
        self._meta_lock = threading.Lock()
        self._cache_signature: tuple[tuple[str, str, int], ...] | None = None
        self._cache_sig_checked_at: float = 0.0
        self._cache_rows: list[dict[str, Any]] = []
        self._cache_corpus_tokens: list[list[str]] = []
        self._cache_bm25: BM25Okapi | None = None
        self._init_db()

    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._cache_signature = None
            self._cache_sig_checked_at = 0.0
            self._cache_rows = []
            self._cache_corpus_tokens = []
            self._cache_bm25 = None

    @property
    def backend_name(self) -> str:
        if self.is_supabase:
            return "supabase"
        if self.is_postgres:
            return "postgres"
        return "sqlite"

    def _sb_headers(self, prefer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.supabase_secret_key,
            "Authorization": f"Bearer {self.supabase_secret_key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _sb_request(
        self,
        method: str,
        table: str,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        prefer: str | None = None,
    ) -> httpx.Response:
        assert self._http is not None
        url = f"{self.supabase_api_url}/{table}"
        resp = self._http.request(
            method,
            url,
            headers=self._sb_headers(prefer=prefer),
            params=params,
            json=json_body,
        )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Supabase REST error ({resp.status_code}) on {table}: {resp.text[:300]}"
            )
        return resp

    def _connect(self) -> Any:
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.database_url, row_factory=dict_row)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _ph(self, count: int = 1) -> str:
        mark = "%s" if self.is_postgres else "?"
        return ", ".join([mark] * count)

    def _init_db(self) -> None:
        if self.is_supabase:
            try:
                self._sb_request("GET", "documents", params={"select": "doc_id", "limit": "1"})
            except Exception as exc:
                self.logger.warning(
                    "Supabase tables check failed (run scripts/supabase_schema.sql in Supabase SQL Editor): %s",
                    exc,
                )
            return

        with self._connect() as conn:
            if self.is_postgres:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS kb_meta (
                            key TEXT PRIMARY KEY,
                            value TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS documents (
                            doc_id SERIAL PRIMARY KEY,
                            filename TEXT UNIQUE NOT NULL,
                            doc_title TEXT NOT NULL,
                            file_hash TEXT NOT NULL,
                            total_pages INTEGER NOT NULL,
                            chunk_count INTEGER NOT NULL,
                            ocr_warning_pages TEXT NOT NULL DEFAULT '[]',
                            source_type TEXT NOT NULL DEFAULT 'folder',
                            indexed_at TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS chunks (
                            chunk_id SERIAL PRIMARY KEY,
                            doc_id INTEGER NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
                            page_number INTEGER NOT NULL,
                            section_heading TEXT NOT NULL,
                            chunk_index INTEGER NOT NULL,
                            content TEXT NOT NULL,
                            embedding BYTEA
                        );
                        CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
                        """
                    )
                conn.commit()
            else:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS kb_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS documents (
                        doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        filename TEXT UNIQUE NOT NULL,
                        doc_title TEXT NOT NULL,
                        file_hash TEXT NOT NULL,
                        total_pages INTEGER NOT NULL,
                        chunk_count INTEGER NOT NULL,
                        ocr_warning_pages TEXT NOT NULL DEFAULT '[]',
                        source_type TEXT NOT NULL DEFAULT 'folder',
                        indexed_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS chunks (
                        chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        doc_id INTEGER NOT NULL,
                        page_number INTEGER NOT NULL,
                        section_heading TEXT NOT NULL,
                        chunk_index INTEGER NOT NULL,
                        content TEXT NOT NULL,
                        embedding BLOB,
                        FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
                    );
                    CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
                    """
                )
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(documents)").fetchall()}
                if "source_type" not in cols:
                    conn.execute("ALTER TABLE documents ADD COLUMN source_type TEXT NOT NULL DEFAULT 'folder'")
                    conn.commit()

    def _get_meta(self, conn: Any, key: str) -> str | None:
        if self.is_supabase:
            resp = self._sb_request("GET", "kb_meta", params={"key": f"eq.{key}", "select": "value"})
            rows = resp.json()
            return str(rows[0]["value"]) if rows else None
        p = self._ph()
        row = conn.execute(f"SELECT value FROM kb_meta WHERE key = {p}", (key,)).fetchone()
        return str(row["value"]) if row else None

    def _set_meta(self, conn: Any, key: str, value: str) -> None:
        if self.is_supabase:
            self._sb_request(
                "POST",
                "kb_meta",
                json_body={"key": key, "value": value},
                prefer="resolution=merge-duplicates",
            )
            return
        p = self._ph(2)
        conn.execute(
            f"INSERT INTO kb_meta(key, value) VALUES ({p}) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def get_rbac_users(self) -> list[dict[str, Any]]:
        if self.is_supabase:
            raw = self._get_meta(None, "rbac_users_v1")
        else:
            with self._connect() as conn:
                raw = self._get_meta(conn, "rbac_users_v1")
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
        except Exception:
            return []

    def save_rbac_users(self, users: list[dict[str, Any]]) -> None:
        payload = json.dumps(users, ensure_ascii=False)
        if self.is_supabase:
            self._set_meta(None, "rbac_users_v1", payload)
            return
        with self._connect() as conn:
            self._set_meta(conn, "rbac_users_v1", payload)
            conn.commit()

    def _get_meta_json(self, key: str, default: Any = None, encrypted: bool = False) -> Any:
        if self.is_supabase:
            raw = self._get_meta(None, key)
        else:
            with self._connect() as conn:
                raw = self._get_meta(conn, key)
        if not raw:
            return default
        try:
            text = self.encryptor.decrypt(raw) if encrypted else raw
            return json.loads(text)
        except Exception:
            return default

    def _set_meta_json(self, key: str, value: Any, encrypted: bool = False) -> None:
        raw_json = json.dumps(value, ensure_ascii=False)
        payload = self.encryptor.encrypt(raw_json) if encrypted else raw_json
        if self.is_supabase:
            self._set_meta(None, key, payload)
            return
        with self._connect() as conn:
            self._set_meta(conn, key, payload)
            conn.commit()

    def get_role_permissions(self) -> dict[str, dict[str, bool]]:
        data = self._get_meta_json("rbac_role_permissions_v1", default={}, encrypted=False)
        return data if isinstance(data, dict) else {}

    def save_role_permissions(self, overrides: dict[str, dict[str, bool]]) -> None:
        self._set_meta_json("rbac_role_permissions_v1", overrides or {}, encrypted=False)

    def get_user_batch(self, user_id: int) -> list[dict[str, Any]]:
        if int(user_id) < 0:
            return []
        with self._meta_lock:
            data = self._get_meta_json(f"user_batch_v1:{int(user_id)}", default=[], encrypted=True)
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []

    def save_user_batch(self, user_id: int, items: list[dict[str, Any]]) -> None:
        if int(user_id) < 0:
            return
        with self._meta_lock:
            self._set_meta_json(f"user_batch_v1:{int(user_id)}", items or [], encrypted=True)

    def get_user_history(self, user_id: int) -> list[dict[str, Any]]:
        if int(user_id) < 0:
            return []
        with self._meta_lock:
            data = self._get_meta_json(f"user_history_v1:{int(user_id)}", default=[], encrypted=True)
        return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []

    def append_user_history(self, user_id: int, item: dict[str, Any], max_items: int = 25) -> list[dict[str, Any]]:
        if int(user_id) < 0 or not isinstance(item, dict):
            return []
        with self._meta_lock:
            data = self._get_meta_json(f"user_history_v1:{int(user_id)}", default=[], encrypted=True)
            arr = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
            entry = {
                **item,
                "saved_at": item.get("saved_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            }
            arr.insert(0, entry)
            arr = arr[:max_items]
            self._set_meta_json(f"user_history_v1:{int(user_id)}", arr, encrypted=True)
            return arr

    def append_audit_log(
        self,
        user_id: int,
        username: str,
        role: str,
        action: str,
        detail: str = "",
        status: str = "OK",
        max_logs: int = 400,
    ) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "user_id": int(user_id or 0),
            "username": str(username or "unknown")[:64],
            "role": str(role or "auditor")[:48],
            "action": str(action or "")[:64],
            "status": str(status or "OK")[:24],
            "detail": str(detail or "")[:240],
        }
        with self._meta_lock:
            data = self._get_meta_json("audit_activity_logs_v1", default=[], encrypted=True)
            arr = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
            arr.insert(0, entry)
            if len(arr) > max_logs:
                arr = arr[:max_logs]
            self._set_meta_json("audit_activity_logs_v1", arr, encrypted=True)

    def get_audit_logs(self, limit: int = 150, user_id: int | None = None) -> list[dict[str, Any]]:
        with self._meta_lock:
            data = self._get_meta_json("audit_activity_logs_v1", default=[], encrypted=True)
        arr = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
        if user_id is not None:
            uid = int(user_id)
            arr = [x for x in arr if int(x.get("user_id") or 0) == uid]
        return arr[: max(1, min(limit, 400))]

    def list_documents(self) -> list[DocumentRecord]:
        if self.is_supabase:
            resp = self._sb_request(
                "GET",
                "documents",
                params={
                    "select": "doc_id,filename,doc_title,file_hash,total_pages,chunk_count,ocr_warning_pages,source_type,indexed_at",
                    "order": "filename.asc",
                },
            )
            rows = resp.json()
        else:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT doc_id, filename, doc_title, file_hash, total_pages, chunk_count, "
                    "ocr_warning_pages, source_type, indexed_at "
                    "FROM documents ORDER BY filename ASC"
                ).fetchall()

        records: list[DocumentRecord] = []
        for r in rows:
            try:
                warn_pages = json.loads(r["ocr_warning_pages"] or "[]")
            except Exception:
                warn_pages = []
            records.append(
                DocumentRecord(
                    doc_id=int(r["doc_id"]),
                    filename=str(r["filename"]),
                    doc_title=str(r["doc_title"]),
                    file_hash=str(r["file_hash"]),
                    total_pages=int(r["total_pages"]),
                    chunk_count=int(r["chunk_count"]),
                    ocr_warning_pages=[int(p) for p in warn_pages],
                    source_type=str(r["source_type"] or "folder"),
                    indexed_at=str(r["indexed_at"]),
                )
            )
        return records

    def delete_document(self, filename: str) -> bool:
        self.invalidate_cache()
        if self.is_supabase:
            resp = self._sb_request(
                "DELETE",
                "documents",
                params={"filename": f"eq.{filename}"},
                prefer="return=representation",
            )
            return len(resp.json()) > 0

        p = self._ph()
        with self._connect() as conn:
            cur = conn.execute(f"DELETE FROM documents WHERE filename = {p}", (filename,))
            conn.commit()
            return cur.rowcount > 0

    def rename_document(self, filename: str, new_title: str) -> bool:
        cleaned = " ".join(new_title.split()).strip()[:160]
        if not cleaned:
            return False
        self.invalidate_cache()

        if self.is_supabase:
            resp = self._sb_request(
                "PATCH",
                "documents",
                params={"filename": f"eq.{filename}"},
                json_body={"doc_title": cleaned},
                prefer="return=representation",
            )
            return len(resp.json()) > 0

        p1, p2 = self._ph(), self._ph()
        with self._connect() as conn:
            cur = conn.execute(
                f"UPDATE documents SET doc_title = {p1} WHERE filename = {p2}",
                (cleaned, filename),
            )
            conn.commit()
            return cur.rowcount > 0

    def clear_all(self) -> None:
        self.invalidate_cache()
        if self.is_supabase:
            self._sb_request("DELETE", "chunks", params={"chunk_id": "gte.0"})
            self._sb_request("DELETE", "documents", params={"doc_id": "gte.0"})
            return

        with self._connect() as conn:
            conn.execute("DELETE FROM chunks")
            conn.execute("DELETE FROM documents")
            conn.commit()

    def ingest_processed_pdf(self, parsed: ProcessedPdf, source_type: str = "folder") -> None:
        """Store a parsed PDF and its embeddings (optionally encrypted at rest)."""
        self.invalidate_cache()
        embed_texts = [
            f"Document: {parsed.doc_title}\nSection: {c.section_heading}\nPage: {c.page_number}\n{c.content}"
            for c in parsed.chunks
        ]
        vectors: list[np.ndarray] | None = None
        if embed_texts and self.embedding_client.is_semantic_enabled:
            vectors = self.embedding_client.embed_documents(embed_texts)

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        if self.is_supabase:
            self._sb_request("DELETE", "documents", params={"filename": f"eq.{parsed.filename}"})
            doc_resp = self._sb_request(
                "POST",
                "documents",
                json_body={
                    "filename": parsed.filename,
                    "doc_title": parsed.doc_title,
                    "file_hash": parsed.file_hash,
                    "total_pages": parsed.total_pages,
                    "chunk_count": len(parsed.chunks),
                    "ocr_warning_pages": json.dumps(parsed.ocr_warning_pages),
                    "source_type": source_type,
                    "indexed_at": now_iso,
                },
                prefer="return=representation",
            )
            doc_id = int(doc_resp.json()[0]["doc_id"])

            payloads = []
            for idx, chunk in enumerate(parsed.chunks):
                emb_b64 = (
                    base64.b64encode(vectors[idx].tobytes()).decode("ascii")
                    if (vectors is not None and idx < len(vectors))
                    else None
                )
                payloads.append(
                    {
                        "doc_id": doc_id,
                        "page_number": chunk.page_number,
                        "section_heading": self.encryptor.encrypt(chunk.section_heading),
                        "chunk_index": chunk.chunk_index,
                        "content": self.encryptor.encrypt(chunk.content),
                        "embedding_b64": emb_b64,
                    }
                )
            for start in range(0, len(payloads), 200):
                self._sb_request("POST", "chunks", json_body=payloads[start : start + 200])

            self._set_meta(None, "embed_model", self.embedding_client.active_model_label)
            return

        with self._connect() as conn:
            p1 = self._ph()
            conn.execute(f"DELETE FROM documents WHERE filename = {p1}", (parsed.filename,))

            p8 = self._ph(8)
            insert_doc_sql = (
                f"INSERT INTO documents "
                f"(filename, doc_title, file_hash, total_pages, chunk_count, ocr_warning_pages, source_type, indexed_at) "
                f"VALUES ({p8})"
            )
            if self.is_postgres:
                insert_doc_sql += " RETURNING doc_id"
                row = conn.execute(
                    insert_doc_sql,
                    (
                        parsed.filename,
                        parsed.doc_title,
                        parsed.file_hash,
                        parsed.total_pages,
                        len(parsed.chunks),
                        json.dumps(parsed.ocr_warning_pages),
                        source_type,
                        now_iso,
                    ),
                ).fetchone()
                doc_id = int(row["doc_id"])
            else:
                cur = conn.execute(
                    insert_doc_sql,
                    (
                        parsed.filename,
                        parsed.doc_title,
                        parsed.file_hash,
                        parsed.total_pages,
                        len(parsed.chunks),
                        json.dumps(parsed.ocr_warning_pages),
                        source_type,
                        now_iso,
                    ),
                )
                doc_id = int(cur.lastrowid)

            rows_to_insert = []
            for idx, chunk in enumerate(parsed.chunks):
                emb_blob = vectors[idx].tobytes() if (vectors is not None and idx < len(vectors)) else None
                rows_to_insert.append(
                    (
                        doc_id,
                        chunk.page_number,
                        self.encryptor.encrypt(chunk.section_heading),
                        chunk.chunk_index,
                        self.encryptor.encrypt(chunk.content),
                        emb_blob,
                    )
                )

            p6 = self._ph(6)
            insert_chunk_sql = (
                f"INSERT INTO chunks (doc_id, page_number, section_heading, chunk_index, content, embedding) "
                f"VALUES ({p6})"
            )
            if self.is_postgres:
                with conn.cursor() as cur:
                    cur.executemany(insert_chunk_sql, rows_to_insert)
            else:
                conn.executemany(insert_chunk_sql, rows_to_insert)

            self._set_meta(conn, "embed_model", self.embedding_client.active_model_label)
            conn.commit()

    def ingest_pdf_file(
        self,
        pdf_path: Path,
        chunk_size_chars: int = 1000,
        chunk_overlap_chars: int = 150,
        ocr_engine: PdfOcrEngine | None = None,
        source_type: str = "folder",
        display_filename: str | None = None,
        progress_callback: Any = None,
    ) -> ProcessedPdf:
        """Parse (with OCR if scanned PDF, or Word/Excel/CSV/Text) and index a single file immediately."""
        parsed = process_document(
            pdf_path,
            chunk_size_chars=chunk_size_chars,
            chunk_overlap_chars=chunk_overlap_chars,
            ocr_engine=ocr_engine,
            display_filename=display_filename,
            progress_callback=progress_callback,
        )
        self.ingest_processed_pdf(parsed, source_type=source_type)
        return parsed

    def sync_directory(
        self,
        kb_dir: Path,
        chunk_size_chars: int = 1000,
        chunk_overlap_chars: int = 150,
        rebuild: bool = False,
        ocr_engine: PdfOcrEngine | None = None,
    ) -> SyncReport:
        """Incrementally sync folder-based documents (PDF, Word, Excel, CSV, Text) while preserving uploaded docs."""
        kb_dir.mkdir(parents=True, exist_ok=True)
        pdf_files = sorted(
            [
                p
                for p in kb_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_DOC_EXTENSIONS
            ],
            key=lambda p: p.name.lower(),
        )
        disk_names = {p.name for p in pdf_files}

        report = SyncReport(added=[], updated=[], skipped=[], removed=[], warnings=[])

        if self.is_supabase:
            stored_embed_model = self._get_meta(None, "embed_model")
            docs = self.list_documents()
            existing_hashes = {d.filename: d.file_hash for d in docs}
            folder_docs = {d.filename for d in docs if d.source_type == "folder"}
        else:
            with self._connect() as conn:
                stored_embed_model = self._get_meta(conn, "embed_model")
                existing_rows = conn.execute(
                    "SELECT filename, file_hash, source_type FROM documents"
                ).fetchall()
                existing_hashes = {str(r["filename"]): str(r["file_hash"]) for r in existing_rows}
                folder_docs = {
                    str(r["filename"]) for r in existing_rows if (r["source_type"] or "folder") == "folder"
                }

        force_reembed = rebuild or (
            stored_embed_model is not None
            and stored_embed_model != self.embedding_client.active_model_label
            and self.embedding_client.is_semantic_enabled
        )
        if rebuild:
            self.clear_all()
            existing_hashes = {}
            folder_docs = set()

        for old_name in sorted(folder_docs - disk_names):
            if self.delete_document(old_name):
                report.removed.append(old_name)

        for pdf_path in pdf_files:
            file_hash = compute_file_hash(pdf_path)
            if not force_reembed and existing_hashes.get(pdf_path.name) == file_hash:
                report.skipped.append(pdf_path.name)
                continue

            is_update = pdf_path.name in existing_hashes
            parsed = self.ingest_pdf_file(
                pdf_path,
                chunk_size_chars=chunk_size_chars,
                chunk_overlap_chars=chunk_overlap_chars,
                ocr_engine=ocr_engine,
                source_type="folder",
            )
            if is_update:
                report.updated.append(pdf_path.name)
            else:
                report.added.append(pdf_path.name)

            if parsed.ocr_warning_pages:
                pages_preview = ", ".join(str(p) for p in parsed.ocr_warning_pages[:8])
                suffix = "..." if len(parsed.ocr_warning_pages) > 8 else ""
                report.warnings.append(
                    f"{pdf_path.name}: little/no text extracted on page(s) {pages_preview}{suffix}."
                )
            if len(parsed.chunks) == 0:
                report.warnings.append(f"{pdf_path.name}: 0 chunks extracted.")

        return report

    def _get_docs_signature(self) -> tuple[tuple[str, str, int], ...]:
        if self.is_supabase:
            resp = self._sb_request(
                "GET",
                "documents",
                params={"select": "filename,doc_title,chunk_count", "order": "doc_id.asc"},
            )
            return tuple(
                (str(d["filename"]), str(d["doc_title"]), int(d["chunk_count"]))
                for d in resp.json()
            )
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT filename, doc_title, chunk_count FROM documents ORDER BY doc_id ASC"
            ).fetchall()
        return tuple((str(r["filename"]), str(r["doc_title"]), int(r["chunk_count"])) for r in rows)

    def _get_indexed_corpus(self) -> tuple[list[dict[str, Any]], list[list[str]], BM25Okapi | None]:
        now = time.monotonic()
        with self._cache_lock:
            if (
                self._cache_signature is not None
                and self._cache_rows
                and (now - self._cache_sig_checked_at) < 3.0
            ):
                return self._cache_rows, self._cache_corpus_tokens, self._cache_bm25

        sig = self._get_docs_signature()
        with self._cache_lock:
            if self._cache_signature == sig and self._cache_rows:
                self._cache_sig_checked_at = now
                return self._cache_rows, self._cache_corpus_tokens, self._cache_bm25

        rows = self._fetch_all_chunks_for_search()
        corpus_tokens = [
            tokenize_banking_text(
                f"{r['doc_title']} {r['section_heading']} {r['section_heading']} {r['content']}"
            )
            for r in rows
        ]
        bm25 = BM25Okapi(corpus_tokens) if rows else None

        with self._cache_lock:
            self._cache_signature = sig
            self._cache_sig_checked_at = now
            self._cache_rows = rows
            self._cache_corpus_tokens = corpus_tokens
            self._cache_bm25 = bm25
        return rows, corpus_tokens, bm25

    def _fetch_all_chunks_for_search(self) -> list[dict[str, Any]]:
        if self.is_supabase:
            docs_resp = self._sb_request(
                "GET",
                "documents",
                params={"select": "doc_id,doc_title,filename"},
            )
            doc_map = {
                int(d["doc_id"]): (str(d["doc_title"]), str(d["filename"]))
                for d in docs_resp.json()
            }
            if not doc_map:
                return []

            all_chunks: list[dict[str, Any]] = []
            offset = 0
            page_size = 1000
            while True:
                c_resp = self._sb_request(
                    "GET",
                    "chunks",
                    params={
                        "select": "chunk_id,doc_id,page_number,section_heading,chunk_index,content,embedding_b64",
                        "order": "chunk_id.asc",
                        "limit": str(page_size),
                        "offset": str(offset),
                    },
                )
                batch = c_resp.json()
                if not batch:
                    break
                for r in batch:
                    doc_id = int(r["doc_id"])
                    if doc_id not in doc_map:
                        continue
                    doc_title, filename = doc_map[doc_id]
                    emb_b64 = r.get("embedding_b64")
                    all_chunks.append(
                        {
                            "chunk_id": int(r["chunk_id"]),
                            "doc_title": doc_title,
                            "filename": filename,
                            "page_number": int(r["page_number"]),
                            "chunk_index": int(r.get("chunk_index", 0)),
                            "section_heading": self.encryptor.decrypt(str(r["section_heading"])),
                            "content": self.encryptor.decrypt(str(r["content"])),
                            "embedding": base64.b64decode(emb_b64) if emb_b64 else None,
                        }
                    )
                if len(batch) < page_size:
                    break
                offset += page_size
            return all_chunks

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.chunk_id, d.doc_title, d.filename, c.page_number,
                       c.chunk_index, c.section_heading, c.content, c.embedding
                FROM chunks c
                JOIN documents d ON c.doc_id = d.doc_id
                """
            ).fetchall()

        return [
            {
                "chunk_id": int(r["chunk_id"]),
                "doc_title": str(r["doc_title"]),
                "filename": str(r["filename"]),
                "page_number": int(r["page_number"]),
                "chunk_index": int(r["chunk_index"]),
                "section_heading": self.encryptor.decrypt(str(r["section_heading"])),
                "content": self.encryptor.decrypt(str(r["content"])),
                "embedding": bytes(r["embedding"]) if r["embedding"] is not None else None,
            }
            for r in rows
        ]

    def search(
        self,
        query: str,
        top_k: int = 6,
        min_score: float = 0.05,
    ) -> list[RetrievedChunk]:
        """Hybrid BM25 + Vector (or TF-IDF fallback) search using Reciprocal Rank Fusion."""
        query = query.strip()
        if not query:
            return []

        decrypted_rows, corpus_tokens, bm25 = self._get_indexed_corpus()
        if not decrypted_rows or bm25 is None:
            return []

        n_chunks = len(decrypted_rows)
        query_tokens = tokenize_banking_text(query)
        if not query_tokens:
            query_tokens = tokenize_banking_text(query, drop_stopwords=False)

        bm25_raw = (
            np.asarray(bm25.get_scores(query_tokens), dtype=np.float32)
            if query_tokens
            else np.zeros(n_chunks, dtype=np.float32)
        )
        max_bm25 = float(np.max(bm25_raw)) if n_chunks else 0.0
        bm25_norm = bm25_raw / max_bm25 if max_bm25 > 0 else np.zeros(n_chunks, dtype=np.float32)

        semantic_raw = np.zeros(n_chunks, dtype=np.float32)
        used_semantic_vectors = False

        if self.embedding_client.is_semantic_enabled:
            vec_indices = [i for i, r in enumerate(decrypted_rows) if r["embedding"] is not None]
            if vec_indices:
                q_vec = self.embedding_client.embed_query(query)
                if q_vec is not None:
                    dim = int(q_vec.shape[0])
                    valid_idx: list[int] = []
                    vecs: list[np.ndarray] = []
                    for i in vec_indices:
                        arr = np.frombuffer(decrypted_rows[i]["embedding"], dtype=np.float32)
                        if arr.shape[0] == dim:
                            valid_idx.append(i)
                            vecs.append(arr)
                    if vecs:
                        mat = np.vstack(vecs)
                        sims = mat @ q_vec
                        # Blend TF-IDF for any chunks not yet vectorized
                        if len(valid_idx) < n_chunks:
                            semantic_raw = self._local_tfidf_cosine(query_tokens, corpus_tokens)
                        for pos, orig_i in enumerate(valid_idx):
                            semantic_raw[orig_i] = float(sims[pos])
                        used_semantic_vectors = True

        if not used_semantic_vectors:
            semantic_raw = self._local_tfidf_cosine(query_tokens, corpus_tokens)

        bm25_ranks = np.argsort(-bm25_raw)
        sem_ranks = np.argsort(-semantic_raw)

        bm25_rank_pos = np.empty(n_chunks, dtype=np.int32)
        sem_rank_pos = np.empty(n_chunks, dtype=np.int32)
        bm25_rank_pos[bm25_ranks] = np.arange(n_chunks)
        sem_rank_pos[sem_ranks] = np.arange(n_chunks)

        rrf_k = 60.0
        results: list[RetrievedChunk] = []

        for i, r in enumerate(decrypted_rows):
            b_norm = float(bm25_norm[i])
            s_val = float(max(0.0, semantic_raw[i]))

            if used_semantic_vectors:
                if b_norm == 0.0 and s_val < 0.32:
                    continue
            else:
                if b_norm == 0.0 and s_val < 0.04:
                    continue

            rrf = (1.0 / (rrf_k + bm25_rank_pos[i] + 1)) + (1.0 / (rrf_k + sem_rank_pos[i] + 1))
            rrf_scaled = rrf / (2.0 / (rrf_k + 1.0))
            combined = 0.45 * rrf_scaled + 0.35 * s_val + 0.20 * b_norm

            if combined < min_score:
                continue

            results.append(
                RetrievedChunk(
                    chunk_id=r["chunk_id"],
                    doc_title=r["doc_title"],
                    filename=r["filename"],
                    page_number=r["page_number"],
                    section_heading=r["section_heading"],
                    content=r["content"],
                    score=round(combined, 4),
                    bm25_score=round(float(bm25_raw[i]), 4),
                    semantic_score=round(s_val, 4),
                )
            )

        results.sort(key=lambda c: c.score, reverse=True)
        return results[:top_k]

    def search_multi(
        self,
        queries: list[str],
        top_k: int = 8,
        min_score: float = 0.04,
        stitch_neighbors: bool = True,
    ) -> list[RetrievedChunk]:
        """Run multi-query Reciprocal Rank Fusion + optional adjacent-chunk stitching."""
        clean_queries = [q.strip() for q in queries if q and q.strip()]
        if not clean_queries:
            return []

        fused_scores: dict[int, float] = {}
        chunk_by_id: dict[int, RetrievedChunk] = {}

        per_query_k = max(top_k, 8)
        for q_idx, q in enumerate(clean_queries):
            weight = 1.35 if q_idx == 0 else 1.0  # Give original user query slight priority
            hits = self.search(q, top_k=per_query_k, min_score=min_score)
            for rank, h in enumerate(hits, start=1):
                fused_scores[h.chunk_id] = fused_scores.get(h.chunk_id, 0.0) + weight * (1.0 / (25.0 + rank))
                if h.chunk_id not in chunk_by_id or h.score > chunk_by_id[h.chunk_id].score:
                    chunk_by_id[h.chunk_id] = h

        if not chunk_by_id:
            return []

        ranked = sorted(
            chunk_by_id.values(),
            key=lambda c: (fused_scores.get(c.chunk_id, 0.0), c.score),
            reverse=True,
        )[:top_k]

        if not stitch_neighbors or not ranked:
            return ranked

        rows, _, _ = self._get_indexed_corpus()
        by_doc_idx = {(r["filename"], r["chunk_index"]): r for r in rows}
        seen_ids = {c.chunk_id for c in ranked}
        stitched: list[RetrievedChunk] = list(ranked)

        # For top 3 most relevant hits, pull the immediate next chunk in the same document
        # so multi-page tables, limits, or rules are never truncated at a page break.
        row_lookup = {r["chunk_id"]: r for r in rows}
        for hit in ranked[:3]:
            cur_row = row_lookup.get(hit.chunk_id)
            if not cur_row:
                continue
            nxt_row = by_doc_idx.get((hit.filename, int(cur_row["chunk_index"]) + 1))
            if nxt_row and int(nxt_row["chunk_id"]) not in seen_ids:
                seen_ids.add(int(nxt_row["chunk_id"]))
                stitched.append(
                    RetrievedChunk(
                        chunk_id=int(nxt_row["chunk_id"]),
                        doc_title=str(nxt_row["doc_title"]),
                        filename=str(nxt_row["filename"]),
                        page_number=int(nxt_row["page_number"]),
                        section_heading=str(nxt_row["section_heading"]),
                        content=str(nxt_row["content"]),
                        score=round(hit.score * 0.9, 4),
                        bm25_score=0.0,
                        semantic_score=0.0,
                    )
                )

        return stitched[: min(top_k + 3, 14)]

    def get_vector_stats(self) -> dict[str, int]:
        """Return total vs vectorized chunk counts using the cached corpus."""
        rows, _, _ = self._get_indexed_corpus()
        total = len(rows)
        vectorized = sum(1 for r in rows if r.get("embedding") is not None)
        return {"total_chunks": total, "vectorized_chunks": vectorized}

    def backfill_missing_embeddings(
        self,
        max_chunks: int = 80,
        batch_size: int = 20,
        pace_seconds: float = 0.0,
        progress_callback: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, Any]:
        """Generate semantic vectors for existing chunks that lack them without re-uploading PDFs."""
        if not self.embedding_client.is_semantic_enabled:
            return {"updated": 0, "remaining": 0, "status": "gemini_disabled"}

        rows = self._fetch_all_chunks_for_search()
        missing = [r for r in rows if r["embedding"] is None]
        if not missing:
            return {"updated": 0, "remaining": 0, "status": "complete"}

        target = missing[:max_chunks]
        updated = 0
        chunk_batch = max(1, min(batch_size, 50))

        for start in range(0, len(target), chunk_batch):
            batch = target[start : start + chunk_batch]
            texts = [
                f"Document: {r['doc_title']}\nSection: {r['section_heading']}\nPage: {r['page_number']}\n{r['content']}"
                for r in batch
            ]
            vecs = self.embedding_client.embed_documents(texts, batch_size=chunk_batch)
            if vecs is None:
                self.invalidate_cache()
                is_rl = getattr(self.embedding_client, "last_is_rate_limit", True)
                err_msg = getattr(self.embedding_client, "last_error", "")
                if not err_msg and self.embedding_client._in_cooldown():
                    is_rl = True
                    err_msg = "In 60s embedding rate-limit cooldown"
                return {
                    "updated": updated,
                    "remaining": len(missing) - updated,
                    "status": "quota_paused" if is_rl else "error",
                    "retry_after": getattr(self.embedding_client, "last_retry_after", 30.0) or 30.0,
                    "error": err_msg[:220],
                }

            if self.is_supabase:
                from concurrent.futures import ThreadPoolExecutor

                def _patch_one(item: tuple[dict[str, Any], np.ndarray]) -> None:
                    row, vec = item
                    emb_b64 = base64.b64encode(vec.tobytes()).decode("ascii")
                    self._sb_request(
                        "PATCH",
                        "chunks",
                        params={"chunk_id": f"eq.{row['chunk_id']}"},
                        json_body={"embedding_b64": emb_b64},
                    )

                with ThreadPoolExecutor(max_workers=8) as pool:
                    list(pool.map(_patch_one, zip(batch, vecs)))
            else:
                p1, p2 = self._ph(), self._ph()
                with self._connect() as conn:
                    for row, vec in zip(batch, vecs):
                        conn.execute(
                            f"UPDATE chunks SET embedding = {p1} WHERE chunk_id = {p2}",
                            (vec.tobytes(), row["chunk_id"]),
                        )
                    conn.commit()
            updated += len(batch)
            if progress_callback:
                try:
                    progress_callback(updated, len(missing), "indexing")
                except Exception:
                    pass
            if pace_seconds > 0 and (start + chunk_batch) < len(target):
                time.sleep(pace_seconds)

        if self.is_supabase:
            self._set_meta(None, "embed_model", self.embedding_client.active_model_label)
        else:
            with self._connect() as conn:
                self._set_meta(conn, "embed_model", self.embedding_client.active_model_label)
                conn.commit()
        self.invalidate_cache()
        remaining = len(missing) - updated
        return {
            "updated": updated,
            "remaining": remaining,
            "status": "complete" if remaining == 0 else "partial",
        }

    @staticmethod
    def _local_tfidf_cosine(
        query_tokens: list[str],
        corpus_tokens: list[list[str]],
    ) -> np.ndarray:
        """Zero-dependency TF-IDF cosine similarity fallback for offline/Groq-only setups."""
        n_docs = len(corpus_tokens)
        scores = np.zeros(n_docs, dtype=np.float32)
        if not query_tokens or n_docs == 0:
            return scores

        df: Counter[str] = Counter()
        for doc_toks in corpus_tokens:
            df.update(set(doc_toks))

        q_tf = Counter(query_tokens)
        q_weights: dict[str, float] = {}
        for tok, cnt in q_tf.items():
            if tok in df:
                idf = math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0
                q_weights[tok] = (1.0 + math.log(cnt)) * idf

        if not q_weights:
            return scores

        q_norm = math.sqrt(sum(w * w for w in q_weights.values()))
        if q_norm == 0.0:
            return scores

        for idx, doc_toks in enumerate(corpus_tokens):
            if not doc_toks:
                continue
            d_tf = Counter(doc_toks)
            dot = 0.0
            d_sq = 0.0
            for tok, cnt in d_tf.items():
                idf = math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0
                w = (1.0 + math.log(cnt)) * idf
                d_sq += w * w
                if tok in q_weights:
                    dot += w * q_weights[tok]
            if dot > 0.0 and d_sq > 0.0:
                scores[idx] = float(dot / (math.sqrt(d_sq) * q_norm))

        return scores
