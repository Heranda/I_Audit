"""Durable record store for the enterprise audit register.

The bank runs on Supabase (REST, no DDL access from the app), so this layer is a
small, boring, dependency-free document store with three interchangeable
backends:

* ``sqlite``   – local development and unit tests (real table + indexes)
* ``postgres`` – any Postgres connection string (real table + indexes)
* ``supabase`` – REST storage inside the existing ``kb_meta`` table using a
  reserved ``arec:`` key prefix (no schema migration required in Supabase)

Guarantees the rest of the code relies on:

* **Atomic per-record writes** – a record is written with a single statement /
  single REST upsert, so a Render restart mid-audit cannot half-write a finding.
* **Encryption at rest** – payloads are Fernet-encrypted when ``KB_ENCRYPTION_KEY``
  is configured, so branch-level findings are unreadable in a raw DB dump.
* **Prefix scans** – collections are listed through an indexed prefix, not a
  full-table scan.
"""

from __future__ import annotations

import json
import logging
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable

from .security import ChunkEncryptor

KEY_PREFIX = "arec"
_MAX_PAGE = 500


class RecordStore:
    """Collection/key document store with JSON payloads and at-rest encryption."""

    def __init__(
        self,
        vector_store: Any,
        encryptor: ChunkEncryptor | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.vs = vector_store
        self.encryptor = encryptor or getattr(vector_store, "encryptor", None) or ChunkEncryptor()
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self._lock = threading.RLock()
        self._sql_ready = False
        self._init_sql()

    # -- backend ------------------------------------------------------------
    @property
    def backend(self) -> str:
        if getattr(self.vs, "is_supabase", False):
            return "supabase"
        if getattr(self.vs, "is_postgres", False):
            return "postgres"
        return "sqlite"

    def _init_sql(self) -> None:
        if self.backend == "supabase":
            return
        try:
            if self.backend == "postgres":
                with self._conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS audit_records (
                                collection TEXT NOT NULL,
                                rec_key TEXT NOT NULL,
                                payload TEXT NOT NULL,
                                updated_at TEXT NOT NULL,
                                PRIMARY KEY (collection, rec_key)
                            );
                            CREATE INDEX IF NOT EXISTS idx_audit_records_collection
                                ON audit_records(collection);
                            """
                        )
                    conn.commit()
            else:
                with self._conn() as conn:
                    conn.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS audit_records (
                            collection TEXT NOT NULL,
                            rec_key TEXT NOT NULL,
                            payload TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            PRIMARY KEY (collection, rec_key)
                        );
                        CREATE INDEX IF NOT EXISTS idx_audit_records_collection
                            ON audit_records(collection);
                        """
                    )
                    conn.commit()
            self._sql_ready = True
        except Exception as exc:  # pragma: no cover - defensive
            self.logger.warning("audit_records table init failed: %s", exc)

    @contextmanager
    def _conn(self):
        """Open a connection and always close it (SQLite's ``with`` does not)."""
        conn = self.vs._connect()
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    @staticmethod
    def _norm_key(key: str) -> str:
        return str(key or "").strip()

    def _meta_key(self, collection: str, key: str) -> str:
        return f"{KEY_PREFIX}:{collection}:{self._norm_key(key)}"

    def _encode(self, data: Any) -> str:
        return self.encryptor.encrypt(json.dumps(data, ensure_ascii=False, default=str))

    def _decode(self, raw: str | None) -> dict[str, Any] | None:
        if not raw:
            return None
        try:
            text = self.encryptor.decrypt(raw)
        except Exception:
            return None
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None

    # -- CRUD ---------------------------------------------------------------
    def put(self, collection: str, key: str, data: dict[str, Any]) -> dict[str, Any]:
        payload = self._encode(data)
        stamp = self._now()
        with self._lock:
            if self.backend == "supabase":
                self.vs._sb_request(
                    "POST",
                    "kb_meta",
                    json_body={"key": self._meta_key(collection, key), "value": payload},
                    prefer="resolution=merge-duplicates",
                )
            elif self.backend == "postgres":
                with self._conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO audit_records(collection, rec_key, payload, updated_at)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (collection, rec_key)
                            DO UPDATE SET payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at
                            """,
                            (collection, self._norm_key(key), payload, stamp),
                        )
                    conn.commit()
            else:
                with self._conn() as conn:
                    conn.execute(
                        """
                        INSERT INTO audit_records(collection, rec_key, payload, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (collection, rec_key)
                        DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at
                        """,
                        (collection, self._norm_key(key), payload, stamp),
                    )
                    conn.commit()
        return data

    def get(self, collection: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            if self.backend == "supabase":
                rows = self.vs._sb_request(
                    "GET",
                    "kb_meta",
                    params={
                        "key": f"eq.{self._meta_key(collection, key)}",
                        "select": "value",
                    },
                ).json()
                return self._decode(rows[0]["value"]) if rows else None
            if self.backend == "postgres":
                with self._conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT payload FROM audit_records WHERE collection = %s AND rec_key = %s",
                            (collection, self._norm_key(key)),
                        )
                        row = cur.fetchone()
                return self._decode(row["payload"]) if row else None
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT payload FROM audit_records WHERE collection = ? AND rec_key = ?",
                    (collection, self._norm_key(key)),
                ).fetchone()
            return self._decode(row["payload"]) if row else None

    def delete(self, collection: str, key: str) -> bool:
        with self._lock:
            if self.backend == "supabase":
                self.vs._sb_request(
                    "DELETE",
                    "kb_meta",
                    params={"key": f"eq.{self._meta_key(collection, key)}"},
                )
                return True
            if self.backend == "postgres":
                with self._conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "DELETE FROM audit_records WHERE collection = %s AND rec_key = %s",
                            (collection, self._norm_key(key)),
                        )
                        deleted = cur.rowcount
                    conn.commit()
                return bool(deleted)
            with self._conn() as conn:
                cur = conn.execute(
                    "DELETE FROM audit_records WHERE collection = ? AND rec_key = ?",
                    (collection, self._norm_key(key)),
                )
                conn.commit()
                return bool(cur.rowcount)

    def list(self, collection: str, limit: int = 4000) -> list[dict[str, Any]]:
        """Return every record in a collection (ordered by key)."""
        return self.list_prefix(collection, "", limit=limit)

    def list_prefix(self, collection: str, prefix: str, limit: int = 4000) -> list[dict[str, Any]]:
        """Return records whose key starts with ``prefix`` (indexed scan)."""
        with self._lock:
            if self.backend == "supabase":
                return self._list_supabase(collection, limit, prefix)
            if self.backend == "postgres":
                with self._conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT rec_key, payload FROM audit_records "
                            "WHERE collection = %s AND rec_key LIKE %s ORDER BY rec_key LIMIT %s",
                            (collection, f"{prefix}%", limit),
                        )
                        rows = cur.fetchall()
                return self._hydrate(rows, "rec_key", "payload")
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT rec_key, payload FROM audit_records "
                    "WHERE collection = ? AND rec_key LIKE ? ORDER BY rec_key LIMIT ?",
                    (collection, f"{prefix}%", limit),
                ).fetchall()
            return self._hydrate(rows, "rec_key", "payload")

    def _hydrate(self, rows: Iterable[Any], key_field: str, payload_field: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in rows or []:
            decoded = self._decode(row[payload_field])
            if decoded:
                decoded["_key"] = str(row[key_field])
                out.append(decoded)
        return out

    def _list_supabase(self, collection: str, limit: int, prefix: str = "") -> list[dict[str, Any]]:
        base = f"{KEY_PREFIX}:{collection}:{prefix}"
        out: list[dict[str, Any]] = []
        offset = 0
        while len(out) < limit:
            page = min(_MAX_PAGE, limit - len(out))
            resp = self.vs._sb_request(
                "GET",
                "kb_meta",
                params={
                    "key": f"like.{base}*",
                    "select": "key,value",
                    "order": "key.asc",
                    "limit": str(page),
                    "offset": str(offset),
                },
            )
            rows = resp.json() or []
            if not rows:
                break
            for row in rows:
                decoded = self._decode(row.get("value"))
                if decoded:
                    decoded["_key"] = str(row.get("key", ""))[len(f"{KEY_PREFIX}:{collection}:"):]
                    out.append(decoded)
            offset += len(rows)
            if len(rows) < page:
                break
        return out

    def count(self, collection: str) -> int:
        return len(self.list(collection))

    def next_sequence(self, name: str) -> int:
        """Monotonic counter used for human-readable IDs (ENG/FND/TKT)."""
        with self._lock:
            rec = self.get("sequences", name) or {}
            try:
                current = int(rec.get("value") or 0)
            except (TypeError, ValueError):
                current = 0
            current += 1
            self.put("sequences", name, {"value": current, "updated_at": self._now()})
            return current


def iter_records(records: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for record in records or []:
        if isinstance(record, dict):
            yield record
