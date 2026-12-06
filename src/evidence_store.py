"""Immutable evidence object storage with client-side encryption.

Audit evidence (teller logs, loan files, KYC forms, CCTV stills) must be retained
for the regulatory period, must be tamper-evident, and must never be readable by
anyone poking at the storage layer.  This module stores the *bytes*:

* **Supabase Storage** (private bucket, service key held server-side only) when
  the deployment is Supabase-backed, or a ``evidence_blobs`` table for
  Postgres/SQLite deployments.
* **Fernet-encrypted before leaving the process** — the object that lands in
  Supabase (or on disk) is ciphertext, so a storage-level leak reveals nothing.
* **Content-addressed paths** (``.../{sha256[:2]}/{sha256}.bin``) so an object can
  never be silently overwritten by a different file.

Deletion is intentionally **not supported**: evidence is superseded, never
removed (chain-of-custody requirement).
"""

from __future__ import annotations

import base64
import hashlib
import logging
import threading
from typing import Any

from .security import ChunkEncryptor

DEFAULT_BUCKET = "audit-evidence"
MAX_EVIDENCE_BYTES = 6 * 1024 * 1024  # 6 MB per object (JSON base64 transport)


class EvidenceStoreError(RuntimeError):
    """Raised when an evidence object cannot be stored or retrieved."""


class EvidenceStore:
    """Content-addressed, encrypted blob store for audit evidence."""

    def __init__(
        self,
        vector_store: Any,
        encryptor: ChunkEncryptor | None = None,
        bucket: str = DEFAULT_BUCKET,
        logger: logging.Logger | None = None,
    ) -> None:
        self.vs = vector_store
        self.encryptor = encryptor or getattr(vector_store, "encryptor", None) or ChunkEncryptor()
        self.bucket = (bucket or DEFAULT_BUCKET).strip()
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self._lock = threading.RLock()
        self._bucket_ready = False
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
                with self.vs._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            CREATE TABLE IF NOT EXISTS evidence_blobs (
                                path TEXT PRIMARY KEY,
                                payload TEXT NOT NULL,
                                created_at TEXT NOT NULL
                            );
                            """
                        )
                    conn.commit()
            else:
                with self.vs._connect() as conn:
                    conn.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS evidence_blobs (
                            path TEXT PRIMARY KEY,
                            payload TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        );
                        """
                    )
                    conn.commit()
        except Exception as exc:  # pragma: no cover - defensive
            self.logger.warning("evidence_blobs init failed: %s", exc)

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def content_path(sha: str, filename: str = "") -> str:
        """Content-addressed object path (prevents silent overwrites)."""
        safe_ext = ""
        lower = str(filename or "").lower()
        if "." in lower:
            candidate = lower.rsplit(".", 1)[-1]
            if candidate.isalnum() and len(candidate) <= 8:
                safe_ext = f".{candidate}"
        return f"objects/{sha[:2]}/{sha}{safe_ext}"

    def _encode(self, data: bytes) -> str:
        b64 = base64.b64encode(data).decode("ascii")
        return self.encryptor.encrypt(b64)

    def _decode(self, payload: str) -> bytes:
        raw = self.encryptor.decrypt(payload) if payload.startswith("enc:v1:") else payload
        try:
            return base64.b64decode(raw.encode("ascii"))
        except Exception as exc:  # pragma: no cover - defensive
            raise EvidenceStoreError("Stored evidence payload is not valid base64.") from exc

    # -- Supabase Storage ---------------------------------------------------
    def _ensure_bucket(self) -> None:
        """Create the private evidence bucket once per process if it is missing."""
        if self._bucket_ready:
            return
        client, owned = self._sb_client()
        try:
            listing = client.get(f"{self._storage_url}/bucket", headers=self._headers, timeout=30.0)
            names = [b.get("name") for b in (listing.json() or [])] if listing.status_code == 200 else []
            if self.bucket not in names:
                created = client.post(
                    f"{self._storage_url}/bucket",
                    headers=self._headers,
                    json={"id": self.bucket, "name": self.bucket, "public": False},
                    timeout=30.0,
                )
                if created.status_code >= 400 and "already exists" not in created.text.lower():
                    raise EvidenceStoreError(
                        f"Could not create evidence bucket ({created.status_code}): {created.text[:160]}"
                    )
                self.logger.info("Created private evidence bucket '%s'", self.bucket)
            self._bucket_ready = True
        except EvidenceStoreError:
            raise
        except Exception as exc:
            raise EvidenceStoreError(f"Supabase Storage is unavailable: {exc}") from exc
        finally:
            if owned:
                client.close()

    def _sb_client(self):
        import httpx

        client = getattr(self.vs, "_http", None)
        if client is not None:
            return client, False
        return httpx.Client(timeout=60.0), True

    @property
    def _storage_url(self) -> str:
        base = str(getattr(self.vs, "supabase_api_url", "")).rstrip("/")
        return base.replace("/rest/v1", "") + "/storage/v1"

    @property
    def _headers(self) -> dict[str, str]:
        key = self.vs.supabase_secret_key
        return {"apikey": key, "Authorization": f"Bearer {key}"}

    # -- public API ---------------------------------------------------------
    def put(self, data: bytes, filename: str = "") -> dict[str, Any]:
        """Store one evidence object and return its storage descriptor."""
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise EvidenceStoreError("Evidence payload is empty.")
        blob = bytes(data)
        if len(blob) > MAX_EVIDENCE_BYTES:
            raise EvidenceStoreError(
                f"Evidence file is {len(blob) / 1_048_576:.1f} MB; the limit is "
                f"{MAX_EVIDENCE_BYTES / 1_048_576:.0f} MB per object."
            )
        sha = self.sha256(blob)
        path = self.content_path(sha, filename)
        payload = self._encode(blob)

        with self._lock:
            if self.backend == "supabase":
                self._ensure_bucket()
                client, owned = self._sb_client()
                try:
                    resp = client.post(
                        f"{self._storage_url}/object/{self.bucket}/{path}",
                        headers={**self._headers, "Content-Type": "application/octet-stream", "x-upsert": "false"},
                        content=payload.encode("utf-8"),
                    )
                    if resp.status_code >= 400 and "already exists" not in resp.text.lower():
                        raise EvidenceStoreError(
                            f"Supabase Storage upload failed ({resp.status_code}): {resp.text[:200]}"
                        )
                finally:
                    if owned:
                        client.close()
            elif self.backend == "postgres":
                with self.vs._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO evidence_blobs(path, payload, created_at) VALUES (%s, %s, now()::text) "
                            "ON CONFLICT (path) DO NOTHING",
                            (path, payload),
                        )
                    conn.commit()
            else:
                with self.vs._connect() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO evidence_blobs(path, payload, created_at) VALUES (?, ?, datetime('now'))",
                        (path, payload),
                    )
                    conn.commit()

        return {
            "backend": self.backend,
            "bucket": self.bucket if self.backend == "supabase" else "",
            "path": path,
            "sha256": sha,
            "size": len(blob),
            "encrypted": self.encryptor.enabled,
        }

    def get(self, path: str, expected_sha: str = "") -> bytes:
        """Fetch and decrypt one object; verifies the SHA-256 before returning."""
        with self._lock:
            if self.backend == "supabase":
                self._ensure_bucket()
                client, owned = self._sb_client()
                try:
                    resp = client.get(
                        f"{self._storage_url}/object/{self.bucket}/{path}", headers=self._headers
                    )
                finally:
                    if owned:
                        client.close()
                if resp.status_code >= 400:
                    raise EvidenceStoreError(
                        f"Evidence object not found in storage ({resp.status_code})."
                    )
                payload = resp.content.decode("utf-8", errors="replace")
            elif self.backend == "postgres":
                with self.vs._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT payload FROM evidence_blobs WHERE path = %s", (path,))
                        row = cur.fetchone()
                if not row:
                    raise EvidenceStoreError("Evidence object not found in storage.")
                payload = row["payload"]
            else:
                with self.vs._connect() as conn:
                    row = conn.execute(
                        "SELECT payload FROM evidence_blobs WHERE path = ?", (path,)
                    ).fetchone()
                if not row:
                    raise EvidenceStoreError("Evidence object not found in storage.")
                payload = row["payload"]

        try:
            blob = self._decode(payload)
        except Exception as exc:
            raise EvidenceStoreError(
                "Evidence integrity check failed: the stored object could not be decrypted "
                "(ciphertext altered or encryption key rotated)."
            ) from exc
        actual = self.sha256(blob)
        if expected_sha and actual != expected_sha:
            raise EvidenceStoreError(
                "Evidence integrity check failed: the stored object no longer matches its recorded SHA-256."
            )
        return blob

    def exists(self, path: str) -> bool:
        try:
            self.get(path)
            return True
        except Exception:
            return False

    @staticmethod
    def decode_upload(data_base64: str) -> bytes:
        """Decode a base64 upload body (accepts data-URL prefixes)."""
        raw = str(data_base64 or "").strip()
        if not raw:
            raise EvidenceStoreError("No file content was supplied.")
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1]
        try:
            return base64.b64decode(raw, validate=False)
        except Exception as exc:
            raise EvidenceStoreError("Uploaded content is not valid base64.") from exc
