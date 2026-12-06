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


PERMISSION_KEYS: tuple[tuple[str, str], ...] = (
    ("analyze_findings", "Analyze Findings & Draft Memos (AI)"),
    ("create_findings", "Create & Draft Findings in the Register"),
    ("submit_findings", "Submit Findings for Review"),
    ("review_findings", "Review Team / Unit Findings"),
    ("approve_reports", "Approve Branch Reports & Findings"),
    ("lock_reports", "Lock Final Reports (Immutable)"),
    ("reopen_reports", "Re-open Locked Findings (with reason)"),
    ("manage_engagements", "Create & Manage Branch Engagements"),
    ("manage_maps", "Raise & Update Follow-Up Action Plans"),
    ("verify_remediation", "Verify & Close Remediation Evidence"),
    ("export_working_paper", "Export Working Paper (.docx)"),
    ("export_master_xlsx", "Export 14-Sheet Master (.xlsx)"),
    ("export_mgmt_report", "Export Management Report (.docx)"),
    ("view_all_branches", "View All Branches (no district restriction)"),
    ("manage_audit_plan", "Manage Branch Register & Audit Plan"),
    ("view_own_logs", "View Own Activity & History Logs"),
    ("view_all_logs", "View Department-Wide Audit Logs"),
    ("upload_kb", "Upload / Delete Confidential KB Docs"),
    ("manage_users", "Manage Users, Roles & Permissions"),
    ("export_consolidated", "Export Consolidated Audit Report (.docx / .xlsx)"),
    ("view_qaip", "View QAIP Metrics & IIA Standards Conformance"),
    ("manage_web_identity", "Manage Web Identities (Password + TOTP 2FA)"),
)

_BASE_AUDITOR_PERMS: dict[str, bool] = {
    "analyze_findings": True,
    "create_findings": True,
    "submit_findings": True,
    "review_findings": False,
    "approve_reports": False,
    "lock_reports": False,
    "reopen_reports": False,
    "manage_engagements": False,
    "manage_maps": False,
    "verify_remediation": True,
    "export_working_paper": True,
    "export_master_xlsx": True,
    "export_mgmt_report": True,
    "view_all_branches": False,
    "manage_audit_plan": False,
    "view_own_logs": True,
    "view_all_logs": False,
    "upload_kb": False,
    "manage_users": False,
    "export_consolidated": True,
    "view_qaip": False,
    "manage_web_identity": False,
}

_SUPERVISOR_PERMS: dict[str, bool] = {
    **_BASE_AUDITOR_PERMS,
    "review_findings": True,
    "manage_engagements": True,
    "manage_maps": True,
    "verify_remediation": True,
    "view_all_logs": True,
    "export_consolidated": True,
    "view_qaip": True,
}

_MANAGER_PERMS: dict[str, bool] = {
    **_SUPERVISOR_PERMS,
    "approve_reports": True,
    "lock_reports": True,
}

_QA_PERMS: dict[str, bool] = {
    **_BASE_AUDITOR_PERMS,
    "analyze_findings": False,
    "create_findings": False,
    "submit_findings": False,
    "review_findings": True,
    "view_all_branches": True,
    "view_all_logs": True,
    "export_consolidated": True,
    "view_qaip": True,
}

_READONLY_ALL_PERMS: dict[str, bool] = {
    **_BASE_AUDITOR_PERMS,
    "analyze_findings": False,
    "create_findings": False,
    "submit_findings": False,
    "export_working_paper": False,
    "export_master_xlsx": False,
    "view_all_branches": True,
    "export_consolidated": True,
    "view_qaip": True,
}

_MAP_OWNER_PERMS: dict[str, bool] = {
    **_BASE_AUDITOR_PERMS,
    "analyze_findings": False,
    "create_findings": False,
    "submit_findings": False,
    "export_working_paper": False,
    "export_master_xlsx": False,
    "review_findings": False,
    "manage_maps": True,
}

_ADMIN_EXEC_PERMS: dict[str, bool] = {
    k: True for k, _ in PERMISSION_KEYS
}

AUDIT_ROLES: tuple[dict[str, Any], ...] = (
    {
        "code": "branch_auditor",
        "label": "Branch Operation Auditor",
        "tier": "Branch & District",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "district_auditor",
        "label": "District Auditor",
        "tier": "Branch & District",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_corporate_auditor",
        "label": "Head Office — Corporate Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_kyc_auditor",
        "label": "Head Office — KYC / AML Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_finance_auditor",
        "label": "Head Office — Finance / GL Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_credit_auditor",
        "label": "Head Office — Credit Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_trade_finance_auditor",
        "label": "Head Office — Trade Finance Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_it_digital_auditor",
        "label": "Head Office — IT & Digital Banking Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "ho_operation_auditor",
        "label": "Head Office — General Operation Auditor",
        "tier": "Head Office",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "audit_team_leader",
        "label": "Operation Audit Team Leader",
        "tier": "Management & Review",
        "default_is_admin": False,
        "permissions": dict(_SUPERVISOR_PERMS),
    },
    {
        "code": "district_manager",
        "label": "Operation Audit District Manager",
        "tier": "Management & Review",
        "default_is_admin": False,
        "permissions": dict(_MANAGER_PERMS),
    },
    {
        "code": "division_manager",
        "label": "Division Manager",
        "tier": "Management & Review",
        "default_is_admin": False,
        "permissions": dict(_MANAGER_PERMS),
    },
    {
        "code": "audit_director",
        "label": "Internal Audit Department Director",
        "tier": "Executive & Admin",
        "default_is_admin": True,
        "permissions": dict(_ADMIN_EXEC_PERMS),
    },
    {
        "code": "chief_audit_officer",
        "label": "Chief Internal Audit Officer",
        "tier": "Executive & Admin",
        "default_is_admin": True,
        "permissions": dict(_ADMIN_EXEC_PERMS),
    },
    {
        "code": "audit_manager",
        "label": "Operation Audit Manager (Branch Report Lock)",
        "tier": "Management & Review",
        "default_is_admin": False,
        "permissions": dict(_MANAGER_PERMS),
    },
    {
        "code": "qa_reviewer",
        "label": "Quality Assurance Reviewer (QAIP)",
        "tier": "Management & Review",
        "default_is_admin": False,
        "permissions": dict(_QA_PERMS),
    },
    {
        "code": "branch_manager",
        "label": "Branch Manager (Action Plan Owner)",
        "tier": "Business & Management",
        "default_is_admin": False,
        "permissions": dict(_MAP_OWNER_PERMS),
    },
    {
        "code": "district_business_director",
        "label": "District Business Director",
        "tier": "Business & Management",
        "default_is_admin": False,
        "permissions": dict(_READONLY_ALL_PERMS),
    },
    {
        "code": "executive_top_mgmt",
        "label": "Chief Executive / Top Management",
        "tier": "Executive & Board",
        "default_is_admin": False,
        "permissions": dict(_READONLY_ALL_PERMS),
    },
    {
        "code": "audit_committee_member",
        "label": "Board Audit Committee Member",
        "tier": "Executive & Board",
        "default_is_admin": False,
        "permissions": dict(_READONLY_ALL_PERMS),
    },
    {
        "code": "auditor",
        "label": "General Auditor",
        "tier": "General",
        "default_is_admin": False,
        "permissions": dict(_BASE_AUDITOR_PERMS),
    },
    {
        "code": "admin",
        "label": "System Admin",
        "tier": "Executive & Admin",
        "default_is_admin": True,
        "permissions": dict(_ADMIN_EXEC_PERMS),
    },
)

ROLE_BY_CODE: dict[str, dict[str, Any]] = {r["code"]: r for r in AUDIT_ROLES}


def _clean_code_list(raw: Any) -> list[str]:
    """Normalise a district/branch code list coming from JSON, CSV, or a form."""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p for seg in raw.split(",") for p in seg.split()]
    elif isinstance(raw, (list, tuple, set)):
        parts = [str(p) for p in raw]
    else:
        parts = [str(raw)]
    out: list[str] = []
    for part in parts:
        code = str(part).strip().upper()
        if not code:
            continue
        if re.fullmatch(r"[A-Z0-9\-]{1,12}", code) and code not in out:
            out.append(code)
    return out[:60]


def normalize_role_code(raw_role: str) -> str:
    txt = " ".join(str(raw_role or "").strip().lower().replace("-", "_").split())
    if txt in ROLE_BY_CODE:
        return txt
    slug = re.sub(r"[^a-z0-9]+", "_", txt).strip("_")
    if slug in ROLE_BY_CODE:
        return slug
    aliases = (
        ("quality_assurance", "qa_reviewer"),
        ("qaip", "qa_reviewer"),
        ("qa_review", "qa_reviewer"),
        ("audit_manager", "audit_manager"),
        ("branch_manager", "branch_manager"),
        ("branch_mgr", "branch_manager"),
        ("business_director", "district_business_director"),
        ("executive", "executive_top_mgmt"),
        ("ceo", "executive_top_mgmt"),
        ("top_mgmt", "executive_top_mgmt"),
        ("board", "audit_committee_member"),
        ("audit_committee", "audit_committee_member"),
        ("chief", "chief_audit_officer"),
        ("ciao", "chief_audit_officer"),
        ("director", "audit_director"),
        ("division", "division_manager"),
        ("district_manager", "district_manager"),
        ("district_mgr", "district_manager"),
        ("team_leader", "audit_team_leader"),
        ("team_lead", "audit_team_leader"),
        ("corporate", "ho_corporate_auditor"),
        ("kyc", "ho_kyc_auditor"),
        ("aml", "ho_kyc_auditor"),
        ("finance", "ho_finance_auditor"),
        ("credit", "ho_credit_auditor"),
        ("trade", "ho_trade_finance_auditor"),
        ("digital", "ho_it_digital_auditor"),
        ("it_audit", "ho_it_digital_auditor"),
        ("head_office", "ho_operation_auditor"),
        ("district", "district_auditor"),
        ("branch", "branch_auditor"),
        ("admin", "admin"),
        ("user", "auditor"),
    )
    for needle, code in aliases:
        if needle in txt or needle in slug:
            return code
    return "auditor"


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
        self.role_permission_overrides: dict[str, dict[str, bool]] = {}
        self.admin_ids: set[int] = set()
        self.uploader_ids: set[int] = set()
        self.allowed_ids: set[int] = set()
        self._recompute_sets()

    def _recompute_sets(self) -> None:
        dyn_admins = {
            uid
            for uid, rec in self.dynamic_users.items()
            if rec.get("is_admin") or ROLE_BY_CODE.get(str(rec.get("role") or ""), {}).get("default_is_admin")
        }
        dyn_all = set(self.dynamic_users.keys())
        self.admin_ids = self.env_admin_ids | dyn_admins
        self.uploader_ids = self.env_uploader_ids | self.admin_ids
        self.allowed_ids = self.env_allowed_ids | self.admin_ids | dyn_all

    def load_role_permissions(self, overrides: dict[str, dict[str, bool]] | None) -> None:
        cleaned: dict[str, dict[str, bool]] = {}
        for role_code, perms in (overrides or {}).items():
            rc = normalize_role_code(role_code)
            if isinstance(perms, dict):
                cleaned[rc] = {k: bool(v) for k, v in perms.items() if any(k == pk for pk, _ in PERMISSION_KEYS)}
        self.role_permission_overrides = cleaned

    def export_role_permissions(self) -> dict[str, dict[str, bool]]:
        return {k: dict(v) for k, v in self.role_permission_overrides.items()}

    def get_role_catalog(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for spec in AUDIT_ROLES:
            code = spec["code"]
            merged_perms = dict(spec["permissions"])
            merged_perms.update(self.role_permission_overrides.get(code, {}))
            out.append(
                {
                    "code": code,
                    "label": spec["label"],
                    "tier": spec["tier"],
                    "default_is_admin": bool(spec["default_is_admin"]),
                    "permissions": merged_perms,
                }
            )
        return out

    def get_user_role_info(self, user_id: int | None) -> dict[str, Any]:
        if user_id is None:
            return {
                "role": "guest", "role_label": "Guest", "unit": "", "is_admin": False,
                "permissions": {}, "districts": [], "branches": [],
            }
        if user_id in self.env_admin_ids:
            dyn = self.dynamic_users.get(user_id)
            code = normalize_role_code(str(dyn.get("role"))) if dyn else "admin"
            spec = ROLE_BY_CODE.get(code, ROLE_BY_CODE["admin"])
            return {
                "role": code,
                "role_label": spec["label"],
                "unit": str(dyn.get("unit") or "") if dyn else "Root Admin",
                "is_admin": True,
                "permissions": dict(_ADMIN_EXEC_PERMS),
                "districts": list(dyn.get("districts") or []) if dyn else [],
                "branches": list(dyn.get("branches") or []) if dyn else [],
            }
        dyn = self.dynamic_users.get(user_id)
        if dyn is not None:
            code = normalize_role_code(str(dyn.get("role") or "auditor"))
            spec = ROLE_BY_CODE.get(code, ROLE_BY_CODE["auditor"])
            perms = dict(spec["permissions"])
            perms.update(self.role_permission_overrides.get(code, {}))
            is_adm = bool(dyn.get("is_admin")) or bool(spec["default_is_admin"]) or bool(perms.get("manage_users") and perms.get("upload_kb"))
            if is_adm:
                for pk, _ in PERMISSION_KEYS:
                    perms[pk] = True
            return {
                "role": code,
                "role_label": spec["label"],
                "unit": str(dyn.get("unit") or ""),
                "is_admin": is_adm,
                "permissions": perms,
                "districts": list(dyn.get("districts") or []),
                "branches": list(dyn.get("branches") or []),
            }
        if user_id in self.allowed_ids:
            spec = ROLE_BY_CODE["auditor"]
            perms = dict(spec["permissions"])
            perms.update(self.role_permission_overrides.get("auditor", {}))
            if self.allow_authorized_uploads and user_id in self.uploader_ids:
                perms["upload_kb"] = True
            return {
                "role": "auditor",
                "role_label": spec["label"],
                "unit": "",
                "is_admin": False,
                "permissions": perms,
                "districts": [],
                "branches": [],
            }
        return {
            "role": "unauthorized", "role_label": "Unauthorized", "unit": "", "is_admin": False,
            "permissions": {}, "districts": [], "branches": [],
        }

    def has_permission(self, user_id: int | None, permission: str) -> bool:
        if user_id is None or not self.is_authorized(user_id):
            return False
        if self.is_admin(user_id):
            return True
        info = self.get_user_role_info(user_id)
        return bool(info["permissions"].get(permission, False))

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
            role = normalize_role_code(str(item.get("role", "auditor")))
            spec = ROLE_BY_CODE.get(role, ROLE_BY_CODE["auditor"])
            is_adm = bool(item.get("is_admin")) if "is_admin" in item else bool(spec["default_is_admin"])
            loaded[uid] = {
                "user_id": uid,
                "role": role,
                "is_admin": is_adm,
                "label": str(item.get("label") or "").strip()[:80],
                "unit": str(item.get("unit") or "").strip()[:80],
                "districts": _clean_code_list(item.get("districts")),
                "branches": _clean_code_list(item.get("branches")),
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
        unit: str = "",
        is_admin: bool | None = None,
        districts: Iterable[str] | None = None,
        branches: Iterable[str] | None = None,
    ) -> dict[str, Any]:
        uid = int(user_id)
        if uid <= 0:
            raise ValueError("Telegram User ID must be a positive integer.")
        norm_role = normalize_role_code(role)
        spec = ROLE_BY_CODE.get(norm_role, ROLE_BY_CODE["auditor"])
        resolved_admin = bool(spec["default_is_admin"]) if is_admin is None else bool(is_admin)
        if uid in self.env_admin_ids and not resolved_admin:
            raise ValueError("Environment-configured root Admin cannot be demoted.")
        previous = self.dynamic_users.get(uid, {})
        rec = {
            "user_id": uid,
            "role": norm_role,
            "is_admin": resolved_admin,
            "label": " ".join(str(label or "").split()).strip()[:80],
            "unit": " ".join(str(unit or "").split()).strip()[:80],
            "districts": _clean_code_list(districts) if districts is not None else list(previous.get("districts") or []),
            "branches": _clean_code_list(branches) if branches is not None else list(previous.get("branches") or []),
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
                role = normalize_role_code(str(dyn.get("role"))) if dyn else "admin"
                is_adm = True
                source = "env"
                removable = False
            elif dyn is not None:
                role = normalize_role_code(str(dyn.get("role") or "auditor"))
                is_adm = bool(dyn.get("is_admin")) or bool(ROLE_BY_CODE.get(role, {}).get("default_is_admin"))
                source = "env+db" if is_env_allowed else "db"
                removable = True
            else:
                role = "auditor"
                is_adm = False
                source = "env"
                removable = False

            spec = ROLE_BY_CODE.get(role, ROLE_BY_CODE["auditor"])
            info = self.get_user_role_info(uid)
            rows.append(
                {
                    "user_id": uid,
                    "role": role,
                    "role_label": spec["label"],
                    "tier": spec["tier"],
                    "is_admin": is_adm,
                    "unit": (dyn.get("unit") if dyn else "") or "",
                    "districts": list(dyn.get("districts") or []) if dyn else [],
                    "branches": list(dyn.get("branches") or []) if dyn else [],
                    "label": (dyn.get("label") if dyn else "") or ("Root Admin (Env)" if is_env_admin else "Env Allowed"),
                    "source": source,
                    "added_by": int(dyn.get("added_by") or 0) if dyn else 0,
                    "added_at": str(dyn.get("added_at") or "") if dyn else "",
                    "removable": removable,
                    "permissions": info["permissions"],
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

_DISTRICT_RE = __import__("re").compile(r"^[A-Z]{2,4}$")
_BRANCH_RE = __import__("re").compile(r"^[A-Z]{2,4}-\d{1,4}$")


def parse_user_scope(raw: str) -> tuple[str, list[str], list[str]]:
    """Split an ``/add_user`` scope tail into ``(unit, districts, branches)``.

    Accepts the third ``|`` segment (or a bare comma list)::

        "Bole Branch | ADE-002,ADE-005"   ->  ("Bole Branch", [], ["ADE-002", "ADE-005"])
        "Head Office | ADE,ADW"           ->  ("Head Office", ["ADE", "ADW"], [])
        "Bole Branch"                     ->  ("Bole Branch", [], [])

    Branch codes look like ``ADE-002``; anything without a dash is a district code.
    """

    text = str(raw or "").strip()
    if not text:
        return "", [], []
    parts = [p.strip() for p in text.split("|")]
    unit = parts[0][:80] if parts else ""
    scope_text = parts[1] if len(parts) > 1 else ""
    districts: list[str] = []
    branches: list[str] = []
    for token in scope_text.replace(";", ",").split(","):
        code = token.strip().upper()
        if not code:
            continue
        if _BRANCH_RE.match(code):
            branches.append(code)
        elif _DISTRICT_RE.match(code):
            districts.append(code)
    return unit, districts, branches
