"""Security, access control, at-rest encryption, filename sanitization, and audit logging."""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from pathlib import Path
from typing import Iterable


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
    """Fail-closed Telegram User ID access control with Admin and Uploader RBAC."""

    def __init__(
        self,
        allowed_user_ids: Iterable[int],
        admin_user_ids: Iterable[int] | None = None,
        uploader_user_ids: Iterable[int] | None = None,
        allow_authorized_uploads: bool = True,
        logger: logging.Logger | None = None,
    ) -> None:
        self.admin_ids: set[int] = set(admin_user_ids or [])
        self.uploader_ids: set[int] = set(uploader_user_ids or []) | self.admin_ids
        self.allowed_ids: set[int] = set(allowed_user_ids) | self.admin_ids | self.uploader_ids
        self.allow_authorized_uploads = allow_authorized_uploads
        self.logger = logger or logging.getLogger("bank_audit_bot")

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
