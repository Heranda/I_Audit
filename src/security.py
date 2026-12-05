"""Security, access control, at-rest encryption, filename sanitization, and audit logging."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl


def setup_logging(log_file: Path, level: int = logging.INFO) -> logging.Logger:
    """Configure application and security audit logging."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("bank_audit_bot")
    logger.setLevel(level)

    if not logger.handlers:
        fmt = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(fmt)
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)

        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)

    return logger


class AccessController:
    """Fail-closed Telegram User ID access control with dynamic Admin and Auditor RBAC."""

    def __init__(
        self,
        allowed_user_ids: Iterable[int],
        admin_user_ids: Iterable[int] | None = None,
        uploader_user_ids: Iterable[int] | None = None,
        allow_authorized_uploads: bool = True,
        logger: logging.Logger | None = None,
    ) -> None:
        self.env_admin_ids: set[int] = set(admin_user_ids or [])
        self.env_uploader_ids: set[int] = set(uploader_user_ids or []) | self.env_admin_ids
        self.env_allowed_ids: set[int] = set(allowed_user_ids) | self.env_admin_ids | self.env_uploader_ids
        self.allow_authorized_uploads = allow_authorized_uploads
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.dynamic_users: dict[int, dict[str, Any]] = {}
        self.admin_ids: set[int] = set()
        self.uploader_ids: set[int] = set()
        self.allowed_ids: set[int] = set()
        self._recompute_sets()

    def _recompute_sets(self) -> None:
        dyn_admins = {uid for uid, rec in self.dynamic_users.items() if rec.get("role") == "admin"}
        dyn_all = set(self.dynamic_users.keys())
        self.admin_ids = self.env_admin_ids | dyn_admins
        self.uploader_ids = self.env_uploader_ids | self.admin_ids
        self.allowed_ids = self.env_allowed_ids | self.admin_ids | dyn_all

    def load_dynamic_users(self, records: list[dict[str, Any]]) -> None:
        loaded: dict[int, dict[str, Any]] = {}
        for item in records or []:
            if not isinstance(item, dict):
                continue
            try:
                uid = int(item.get("user_id"))
            except (TypeError, ValueError):
                continue
            if uid <= 0:
                continue
            role = "admin" if str(item.get("role", "")).strip().lower() == "admin" else "auditor"
            loaded[uid] = {
                "user_id": uid,
                "role": role,
                "label": str(item.get("label") or "").strip()[:80],
                "added_by": int(item.get("added_by") or 0),
                "added_at": str(item.get("added_at") or "").strip(),
            }
        self.dynamic_users = loaded
        self._recompute_sets()

    def export_dynamic_users(self) -> list[dict[str, Any]]:
        return [
            dict(self.dynamic_users[uid])
            for uid in sorted(self.dynamic_users.keys())
        ]

    def upsert_dynamic_user(
        self,
        user_id: int,
        role: str = "auditor",
        label: str = "",
        added_by: int = 0,
    ) -> dict[str, Any]:
        uid = int(user_id)
        if uid <= 0:
            raise ValueError("Telegram User ID must be a positive integer.")
        norm_role = "admin" if str(role).strip().lower() == "admin" else "auditor"
        if uid in self.env_admin_ids and norm_role != "admin":
            raise ValueError("Environment-configured root Admin cannot be demoted.")
        rec = {
            "user_id": uid,
            "role": norm_role,
            "label": " ".join(str(label or "").split()).strip()[:80],
            "added_by": int(added_by or 0),
            "added_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        self.dynamic_users[uid] = rec
        self._recompute_sets()
        return dict(rec)

    def remove_dynamic_user(self, user_id: int) -> bool:
        uid = int(user_id)
        if uid not in self.dynamic_users:
            return False
        del self.dynamic_users[uid]
        self._recompute_sets()
        return True

    def list_all_users(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        all_ids = sorted(self.allowed_ids)
        for uid in all_ids:
            dyn = self.dynamic_users.get(uid)
            is_env_admin = uid in self.env_admin_ids
            is_env_allowed = uid in self.env_allowed_ids
            if is_env_admin:
                role = "admin"
                source = "env"
                removable = False
            elif dyn is not None:
                role = str(dyn.get("role") or "auditor")
                source = "env+db" if is_env_allowed else "db"
                removable = True
            else:
                role = "auditor"
                source = "env"
                removable = False

            rows.append(
                {
                    "user_id": uid,
                    "role": role,
                    "label": (dyn.get("label") if dyn else "") or ("Root Admin (Env)" if is_env_admin else "Env Allowed"),
                    "source": source,
                    "added_by": int(dyn.get("added_by") or 0) if dyn else 0,
                    "added_at": str(dyn.get("added_at") or "") if dyn else "",
                    "removable": removable,
                }
            )
        return rows

    def is_authorized(self, user_id: int | None) -> bool:
        if user_id is None:
            return False
        return user_id in self.allowed_ids

    def is_admin(self, user_id: int | None) -> bool:
        if user_id is None:
            return False
        return user_id in self.admin_ids

    def can_upload(self, user_id: int | None) -> bool:
        if user_id is None:
            return False
        if user_id in self.admin_ids or user_id in self.uploader_ids:
            return True
        if self.allow_authorized_uploads and user_id in self.allowed_ids:
            return True
        return False

    def check_and_log(
        self,
        user_id: int | None,
        username: str | None,
        action: str,
        require_admin: bool = False,
        require_uploader: bool = False,
    ) -> bool:
        uname = username or "unknown"
        if require_admin:
            ok = self.is_admin(user_id)
            if ok:
                self.logger.info("AUDIT_ACCESS | ALLOWED (ADMIN) | user_id=%s | user=@%s | action=%s", user_id, uname, action)
            else:
                self.logger.warning("AUDIT_ACCESS | DENIED (ADMIN_REQUIRED) | user_id=%s | user=@%s | action=%s", user_id, uname, action)
            return ok

        if require_uploader:
            ok = self.can_upload(user_id)
            if ok:
                self.logger.info("AUDIT_ACCESS | ALLOWED (UPLOADER) | user_id=%s | user=@%s | action=%s", user_id, uname, action)
            else:
                self.logger.warning("AUDIT_ACCESS | DENIED (UPLOAD_NOT_PERMITTED) | user_id=%s | user=@%s | action=%s", user_id, uname, action)
            return ok

        ok = self.is_authorized(user_id)
        if ok:
            self.logger.info("AUDIT_ACCESS | ALLOWED | user_id=%s | user=@%s | action=%s", user_id, uname, action)
        else:
            self.logger.warning("AUDIT_ACCESS | DENIED | user_id=%s | user=@%s | action=%s", user_id, uname, action)
        return ok


class ChunkEncryptor:
    """Optional Fernet (AES-128-CBC + HMAC-SHA256) encryption at rest for policy chunks."""

    _PREFIX = "enc:v1:"

    def __init__(self, secret_passphrase: str = "") -> None:
        self._fernet = None
        cleaned = (secret_passphrase or "").strip()
        if cleaned:
            from cryptography.fernet import Fernet

            digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
            key = base64.urlsafe_b64encode(digest)
            self._fernet = Fernet(key)

    @property
    def enabled(self) -> bool:
        return self._fernet is not None

    def encrypt(self, plaintext: str) -> str:
        if not self._fernet:
            return plaintext
        token = self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        return f"{self._PREFIX}{token}"

    def decrypt(self, stored: str) -> str:
        if not stored.startswith(self._PREFIX):
            return stored
        if not self._fernet:
            raise RuntimeError(
                "Encrypted policy chunks found in database, but KB_ENCRYPTION_KEY is not set."
            )
        token = stored[len(self._PREFIX) :].encode("ascii")
        return self._fernet.decrypt(token).decode("utf-8")


_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
SUPPORTED_DOC_EXTENSIONS = (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md")


def sanitize_pdf_filename(filename: str) -> str:
    """Sanitize uploaded PDF filename to prevent path traversal and invalid chars."""
    base = Path(filename).name.strip()
    if not base:
        base = "uploaded_document.pdf"
    cleaned = _SAFE_FILENAME_RE.sub("_", base)
    cleaned = cleaned.lstrip(".")
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:150]


def sanitize_doc_filename(filename: str) -> str:
    """Sanitize uploaded policy/reference filename while preserving supported extensions."""
    base = Path(filename).name.strip()
    if not base:
        base = "uploaded_document.pdf"
    cleaned = _SAFE_FILENAME_RE.sub("_", base).lstrip(".")
    lower = cleaned.lower()
    if not any(lower.endswith(ext) for ext in SUPPORTED_DOC_EXTENSIONS):
        if lower.endswith(".xls"):
            cleaned = cleaned + "x"
        else:
            cleaned = f"{cleaned}.pdf"
    return cleaned[:150]


def secure_delete_file(file_path: Path) -> None:
    """Overwrite file contents with zeros and remove from disk."""
    try:
        if file_path.exists() and file_path.is_file():
            size = file_path.stat().st_size
            if size > 0 and size <= 30 * 1024 * 1024:
                with open(file_path, "r+b") as f:
                    f.write(b"\x00" * size)
                    f.flush()
            file_path.unlink(missing_ok=True)
    except Exception:
        file_path.unlink(missing_ok=True)


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int = 86400,
) -> dict[str, Any] | None:
    """Verify Telegram Mini App WebApp.initData HMAC-SHA256 signature and return user metadata."""
    raw = (init_data or "").strip()
    token = (bot_token or "").strip()
    if not raw or not token:
        return None

    try:
        pairs = parse_qsl(raw, keep_blank_values=True)
    except Exception:
        return None

    data = dict(pairs)
    provided_hash = data.get("hash", "")
    if not provided_hash:
        return None

    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError:
        return None
    if auth_date <= 0 or (max_age_seconds > 0 and (time.time() - auth_date) > max_age_seconds):
        return None

    check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs) if k != "hash")
    secret_key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, provided_hash):
        return None

    user_raw = data.get("user", "")
    if not user_raw:
        return None
    try:
        user_obj = json.loads(user_raw)
        uid = int(user_obj["id"])
    except Exception:
        return None

    username = str(user_obj.get("username") or user_obj.get("first_name") or f"user_{uid}").strip()
    return {"user_id": uid, "username": username, "auth_date": auth_date}
