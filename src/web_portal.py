"""Unified Tornado Web Portal & Telegram Mini App: /health + /mini-app + /admin-upload."""

from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import logging
from http import HTTPStatus
from typing import Any

import tornado.web

from .audit_engine import AuditEngine, AuditReport, ClarificationRequest
from .config import Settings
from .exporter import (
    export_issue_tracker_xlsx,
    export_management_report_docx,
    export_master_audit_xlsx,
    export_working_paper_docx,
    parse_master_audit_xlsx,
)
from .mini_app_html import ADMIN_UPLOAD_HTML
from .redaction import PiiRedactor
from .pdf_processor import build_processed_pdf_from_pages
from .security import (
    PERMISSION_KEYS,
    ROLE_BY_CODE,
    AccessController,
    normalize_role_code,
    sanitize_doc_filename,
    sanitize_pdf_filename,
    verify_telegram_init_data,
)
from .audit_records import RecordStore
from .vector_store import KnowledgeBaseStore
from .web_identity import SESSION_COOKIE, IdentityService


#: Populated by :func:`build_web_handlers` so every handler can recognise a web
#: session cookie without threading the service through each call site.
_IDENTITY: dict[str, Any] = {"service": None}


def _check_passcode(handler: tornado.web.RequestHandler, expected_passcode: str) -> bool:
    if not expected_passcode:
        handler.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
        handler.finish(
            json.dumps({"error": "Admin Upload Portal disabled: ADMIN_UPLOAD_PASSCODE is not configured."})
        )
        return False

    provided = handler.request.headers.get("X-Admin-Passcode", "").strip()
    if not provided or not hmac.compare_digest(provided, expected_passcode):
        handler.set_status(HTTPStatus.UNAUTHORIZED)
        handler.finish(json.dumps({"error": "Invalid Admin Upload Passcode."}))
        return False
    return True


def _authorize_portal(
    handler: tornado.web.RequestHandler,
    settings: Settings,
    access: AccessController | None,
    action: str,
    require_admin: bool = False,
    require_uploader: bool = False,
    store: KnowledgeBaseStore | None = None,
    identity: Any = None,
) -> dict[str, Any] | None:
    """Authenticate via Telegram initData, a signed web session cookie, or the Admin Passcode."""
    init_data = handler.request.headers.get("X-Telegram-Init-Data", "").strip()

    service = identity or _IDENTITY.get("service")
    if not init_data and service is not None:
        token = ""
        try:
            token = str(handler.get_cookie(SESSION_COOKIE) or "")
        except Exception:
            token = ""
        if token:
            web_identity = service.resolve_session(token)
            if web_identity is not None:
                if require_admin and not web_identity.get("is_admin"):
                    handler.set_status(HTTPStatus.FORBIDDEN)
                    handler.finish(json.dumps({"error": "This action needs an administrator role."}))
                    return None
                if require_uploader and not web_identity.get("can_upload"):
                    handler.set_status(HTTPStatus.FORBIDDEN)
                    handler.finish(json.dumps({"error": "Your web identity cannot upload knowledge-base documents."}))
                    return None
                return web_identity
            if not handler.request.headers.get("X-Admin-Passcode", "").strip():
                handler.set_status(HTTPStatus.UNAUTHORIZED)
                handler.finish(
                    json.dumps({"error": "Your session expired. Sign in again.", "code": "session_expired"})
                )
                return None
    if init_data:
        tg_user = verify_telegram_init_data(init_data, settings.telegram_bot_token)
        if tg_user is None:
            handler.set_status(HTTPStatus.UNAUTHORIZED)
            handler.finish(json.dumps({"error": "Invalid or expired Telegram Mini App session."}))
            return None

        uid = int(tg_user["user_id"])
        uname = str(tg_user["username"])
        if access is None:
            access = AccessController(
                allowed_user_ids=settings.allowed_user_ids,
                admin_user_ids=settings.admin_user_ids,
                uploader_user_ids=settings.uploader_user_ids,
                allow_authorized_uploads=settings.allow_authorized_uploads,
            )
            if store is not None:
                try:
                    access.load_dynamic_users(store.get_rbac_users())
                    access.load_role_permissions(store.get_role_permissions())
                except Exception:
                    pass

        ok = access.check_and_log(
            uid,
            uname,
            f"mini_app:{action}",
            require_admin=require_admin,
            require_uploader=require_uploader,
        )
        if not ok:
            if store is not None:
                try:
                    store.append_audit_log(uid, uname, "denied", f"mini_app:{action}", "Access denied", status="DENIED")
                except Exception:
                    pass
            handler.set_status(HTTPStatus.FORBIDDEN)
            handler.finish(json.dumps({"error": "Access denied for your Telegram account."}))
            return None

        role_info = access.get_user_role_info(uid)
        return {
            "mode": "telegram",
            "user_id": uid,
            "username": uname,
            "role": role_info["role"],
            "role_label": role_info["role_label"],
            "unit": role_info["unit"],
            "districts": role_info.get("districts") or [],
            "branches": role_info.get("branches") or [],
            "is_admin": access.is_admin(uid),
            "can_upload": access.can_upload(uid),
            "permissions": role_info["permissions"],
        }

    # Desktop browser fallback using Admin Upload Passcode (grants full admin access)
    if not _check_passcode(handler, settings.admin_upload_passcode):
        return None
    return {
        "mode": "passcode",
        "user_id": 0,
        "username": "admin_passcode",
        "role": "admin",
        "role_label": "System Admin",
        "unit": "Head Office",
        "districts": [],
        "branches": [],
        "is_admin": True,
        "can_upload": True,
        "permissions": {k: True for k, _ in PERMISSION_KEYS},
    }


def _report_to_dict(report: AuditReport) -> dict[str, Any]:
    return {
        "condition": report.condition,
        "criteria": report.criteria,
        "root_cause": report.root_cause,
        "risk_type": report.risk_type,
        "risk_severity": report.risk_severity,
        "control_gap": report.control_gap,
        "potential_impact": report.potential_impact,
        "recommendation": report.recommendation,
        "verification_evidence": report.verification_evidence,
        "annex_title": report.annex_title,
        "annex_columns": report.annex_columns,
        "annex_rows": report.annex_rows,
        "audit_area": report.audit_area,
        "finding_title": report.finding_title,
        "exposure_etb": report.exposure_etb,
        "action_owner": report.action_owner,
        "target_due_date": report.target_due_date,
        "follow_up_status": report.follow_up_status,
        "mgmt_response": report.mgmt_response,
    }


def _report_from_dict(data: dict[str, Any]) -> AuditReport:
    raw_cols = data.get("annex_columns") or []
    raw_rows = data.get("annex_rows") or []
    cols = [str(c).strip() for c in raw_cols if str(c).strip()] if isinstance(raw_cols, list) else []
    rows = [
        [str(cell or "").strip() for cell in r[: len(cols)]]
        for r in raw_rows
        if isinstance(r, list) and cols
    ] if isinstance(raw_rows, list) else []
    try:
        exp_val = float(data.get("exposure_etb") or 0.0)
    except Exception:
        exp_val = 0.0
    return AuditReport(
        condition=str(data.get("condition") or "").strip(),
        criteria=str(data.get("criteria") or "").strip(),
        root_cause=str(data.get("root_cause") or "").strip(),
        risk_type=str(data.get("risk_type") or "").strip(),
        risk_severity=str(data.get("risk_severity") or "").strip(),
        control_gap=str(data.get("control_gap") or "").strip(),
        potential_impact=str(data.get("potential_impact") or "").strip(),
        recommendation=str(data.get("recommendation") or "").strip(),
        verification_evidence=str(data.get("verification_evidence") or "").strip(),
        retrieved_chunks=[],
        annex_title=str(data.get("annex_title") or "").strip(),
        annex_columns=cols,
        annex_rows=rows,
        audit_area=str(data.get("audit_area") or "").strip(),
        finding_title=str(data.get("finding_title") or "").strip(),
        exposure_etb=exp_val,
        action_owner=str(data.get("action_owner") or "").strip(),
        target_due_date=str(data.get("target_due_date") or "").strip(),
        follow_up_status=str(data.get("follow_up_status") or "Unrectified").strip(),
        mgmt_response=str(data.get("mgmt_response") or "").strip(),
    )


class HealthHandler(tornado.web.RequestHandler):
    """Lightweight health check for Render and keep-alive pingers (GET / or /health)."""

    def get(self) -> None:
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.set_status(HTTPStatus.OK)
        self.finish("OK")


class AdminUploadPageHandler(tornado.web.RequestHandler):
    """Serves the unified Telegram Mini App & Browser-Side OCR Uploader UI."""

    def get(self) -> None:
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_status(HTTPStatus.OK)
        self.finish(ADMIN_UPLOAD_HTML)


class MeApiHandler(tornado.web.RequestHandler):
    """Returns verified session identity, RBAC capabilities, and vector indexing progress."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access
        self.engine = engine

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "me", store=self.store)
        if auth is None:
            return
        vec_stats = await asyncio.to_thread(self.store.get_vector_stats) if auth["is_admin"] else None
        batch_items = await asyncio.to_thread(self.store.get_user_batch, int(auth["user_id"]))
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    **auth,
                    "has_engine": self.engine is not None,
                    "vector_stats": vec_stats,
                    "batch_count": len(batch_items),
                }
            )
        )


class DocsApiHandler(tornado.web.RequestHandler):
    """List, rename, or delete indexed documents."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "list_docs", require_admin=True, store=self.store)
        if auth is None:
            return
        docs = await asyncio.to_thread(self.store.list_documents)
        vec_stats = await asyncio.to_thread(self.store.get_vector_stats)
        self.finish(
            json.dumps(
                {
                    "documents": [
                        {
                            "filename": d.filename,
                            "doc_title": d.doc_title,
                            "file_hash": d.file_hash,
                            "total_pages": d.total_pages,
                            "chunk_count": d.chunk_count,
                            "source_type": d.source_type,
                            "indexed_at": d.indexed_at,
                        }
                        for d in docs
                    ],
                    "vector_stats": vec_stats,
                }
            )
        )

    async def delete(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "delete_doc", require_admin=True)
        if auth is None:
            return
        raw_name = self.get_query_argument("filename", default="").strip()
        if not raw_name:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename query parameter."}))
            return
        safe_name = sanitize_doc_filename(raw_name)
        deleted = await asyncio.to_thread(self.store.delete_document, safe_name)
        await asyncio.to_thread(
            self.store.append_audit_log,
            int(auth.get("user_id") or 0),
            str(auth.get("username") or ""),
            str(auth.get("role") or "admin"),
            "DELETE_DOC",
            f"{safe_name} (deleted={deleted})",
        )
        self.logger.info("WEB_PORTAL | DELETE %s | by=%s | deleted=%s", safe_name, auth["username"], deleted)
        self.finish(json.dumps({"deleted": deleted, "filename": safe_name}))

    async def patch(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "rename_doc", require_admin=True)
        if auth is None:
            return
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return
        raw_name = str(payload.get("filename") or "").strip()
        new_title = str(payload.get("doc_title") or "").strip()
        if not raw_name or not new_title:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename or doc_title."}))
            return
        safe_name = sanitize_doc_filename(raw_name)
        renamed = await asyncio.to_thread(self.store.rename_document, safe_name, new_title)
        self.logger.info("WEB_PORTAL | RENAME %s -> %s | by=%s | ok=%s", safe_name, new_title, auth["username"], renamed)
        self.finish(json.dumps({"renamed": renamed, "filename": safe_name, "doc_title": new_title}))


class IngestPagesHandler(tornado.web.RequestHandler):
    """Accepts pre-extracted/browser-OCR'd page texts and indexes them confidentially."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "ingest_pages", require_admin=True, store=self.store)
        if auth is None:
            return

        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        raw_filename = str(payload.get("filename") or "").strip()
        if not raw_filename:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing filename."}))
            return

        pages = payload.get("pages")
        if not isinstance(pages, list) or not pages:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "pages must be a non-empty list."}))
            return

        relative_path = str(payload.get("relative_path") or "").strip().replace("\\", "/")
        folder_tag = str(payload.get("folder_tag") or "").strip()
        include_folder_in_title = bool(payload.get("include_folder_in_title", True))

        # Preserve subfolder context cleanly to avoid name collisions across directories
        path_parts = [p.strip() for p in relative_path.split("/") if p.strip() and p.strip() not in (".", "..")]
        subfolders = path_parts[:-1] if len(path_parts) > 1 else []
        if subfolders:
            # Drop generic root folder if nested >1 level so e.g. Audit_Root/Procedures/Cash.pdf -> Procedures__Cash.pdf
            sub_for_name = subfolders[1:] if len(subfolders) > 1 else subfolders
            prefix = "_".join(sub_for_name)
            safe_name = sanitize_doc_filename(f"{prefix}__{raw_filename}")
            if not folder_tag:
                folder_tag = " / ".join(s.replace("_", " ").strip() for s in sub_for_name if s.strip())
        else:
            safe_name = sanitize_doc_filename(raw_filename)

        custom_title = str(payload.get("custom_title") or payload.get("doc_title") or "").strip()
        meta_title = str(payload.get("meta_title") or "").strip()
        file_hash = str(payload.get("file_hash") or "").strip()
        page_texts: list[str] = []
        ocr_pages: list[int] = [
            int(p)
            for p in (payload.get("ocr_pages") or [])
            if isinstance(p, (int, float, str)) and str(p).isdigit()
        ]
        for idx, item in enumerate(pages, start=1):
            if isinstance(item, dict):
                page_texts.append(str(item.get("text") or ""))
                if item.get("ocr_used"):
                    pno = int(item.get("page_number") or idx)
                    if pno not in ocr_pages:
                        ocr_pages.append(pno)
            else:
                page_texts.append(str(item or ""))

        parsed = await asyncio.to_thread(
            build_processed_pdf_from_pages,
            safe_name,
            page_texts,
            file_hash,
            custom_title,
            self.app_settings.chunk_size_chars,
            self.app_settings.chunk_overlap_chars,
            ocr_pages,
            None,
            None,
            meta_title,
        )
        if folder_tag and include_folder_in_title and not custom_title:
            tag_prefix = f"[{folder_tag}] "
            if not parsed.doc_title.startswith("["):
                parsed.doc_title = (tag_prefix + parsed.doc_title)[:160]
                for ch in parsed.chunks:
                    ch.doc_title = parsed.doc_title
        await asyncio.to_thread(self.store.ingest_processed_pdf, parsed, "web_portal")
        await asyncio.to_thread(
            self.store.append_audit_log,
            int(auth.get("user_id") or 0),
            str(auth.get("username") or ""),
            str(auth.get("role") or "admin"),
            "INGEST_DOC",
            f"{parsed.filename} ({parsed.total_pages}p, {len(parsed.chunks)} chunks)",
        )

        self.logger.info(
            "WEB_PORTAL | INGESTED %s | by=%s | title=%s | pages=%d | ocr_pages=%d | chunks=%d",
            parsed.filename,
            auth["username"],
            parsed.doc_title,
            parsed.total_pages,
            len(parsed.ocr_pages),
            len(parsed.chunks),
        )
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    "filename": parsed.filename,
                    "doc_title": parsed.doc_title,
                    "total_pages": parsed.total_pages,
                    "ocr_pages": len(parsed.ocr_pages),
                    "chunk_count": len(parsed.chunks),
                    "ocr_warning_pages": parsed.ocr_warning_pages,
                }
            )
        )


class BackfillVectorsHandler(tornado.web.RequestHandler):
    """Generates Gemini semantic vectors for already-indexed chunks missing embeddings."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "backfill_vectors", require_admin=True, store=self.store)
        if auth is None:
            return
        res = await asyncio.to_thread(self.store.backfill_missing_embeddings, 80, 20, 0.0)
        vec_stats = await asyncio.to_thread(self.store.get_vector_stats)
        self.logger.info("WEB_PORTAL | BACKFILL_VECTORS | by=%s | %s", auth["username"], res)
        self.finish(json.dumps({**res, "vector_stats": vec_stats}))


class UsersApiHandler(tornado.web.RequestHandler):
    """Admin-only RBAC management: list, add/promote Audit Users & Additional Admins, or revoke access."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    def _ensure_access(self) -> AccessController:
        if self.access is not None:
            return self.access
        ctrl = AccessController(
            allowed_user_ids=self.app_settings.allowed_user_ids,
            admin_user_ids=self.app_settings.admin_user_ids,
            uploader_user_ids=self.app_settings.uploader_user_ids,
            allow_authorized_uploads=self.app_settings.allow_authorized_uploads,
            logger=self.logger,
        )
        try:
            ctrl.load_dynamic_users(self.store.get_rbac_users())
            ctrl.load_role_permissions(self.store.get_role_permissions())
        except Exception:
            pass
        self.access = ctrl
        return ctrl

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "list_users", require_admin=True, store=self.store)
        if auth is None:
            return
        ctrl = self._ensure_access()
        self.finish(
            json.dumps(
                {
                    "users": ctrl.list_all_users(),
                    "roles": ctrl.get_role_catalog(),
                    "permission_keys": [{"key": k, "label": lbl} for k, lbl in PERMISSION_KEYS],
                }
            )
        )

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "upsert_user", require_admin=True, store=self.store)
        if auth is None:
            return
        ctrl = self._ensure_access()
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        raw_uid = str(payload.get("user_id") or "").strip()
        if not raw_uid.isdigit() or int(raw_uid) <= 0:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Telegram User ID must be a positive number."}))
            return
        target_uid = int(raw_uid)
        raw_role = str(payload.get("role") or "auditor").strip()
        role = normalize_role_code(raw_role)
        if raw_role.lower().strip() not in ROLE_BY_CODE and role == "auditor" and raw_role.lower().strip() not in ("auditor", "user", "general auditor"):
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": f"Unknown audit role: {raw_role}"}))
            return
        label = str(payload.get("label") or "").strip()
        unit = str(payload.get("unit") or "").strip()
        is_admin_flag = payload.get("is_admin")
        is_admin_val = None if is_admin_flag is None else bool(is_admin_flag)
        districts = payload.get("districts")
        branches = payload.get("branches")

        try:
            rec = ctrl.upsert_dynamic_user(
                user_id=target_uid,
                role=role,
                label=label,
                added_by=int(auth.get("user_id") or 0),
                unit=unit,
                is_admin=is_admin_val,
                districts=districts,
                branches=branches,
            )
            await asyncio.to_thread(self.store.save_rbac_users, ctrl.export_dynamic_users())
            await asyncio.to_thread(
                self.store.append_audit_log,
                int(auth.get("user_id") or 0),
                str(auth.get("username") or ""),
                str(auth.get("role") or "admin"),
                "RBAC_UPSERT",
                f"uid={target_uid} role={role} unit={unit or '-'} admin={rec['is_admin']} "
                f"districts={','.join(rec.get('districts') or []) or '-'} "
                f"branches={','.join(rec.get('branches') or []) or '-'}",
            )
        except ValueError as exc:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": str(exc)}))
            return

        self.logger.info(
            "WEB_PORTAL | RBAC_UPSERT | target=%d | role=%s | unit=%s | label=%s | by=%s",
            target_uid,
            role,
            unit,
            label,
            auth["username"],
        )
        self.finish(json.dumps({"ok": True, "user": rec, "users": ctrl.list_all_users()}))

    async def delete(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "remove_user", require_admin=True, store=self.store)
        if auth is None:
            return
        ctrl = self._ensure_access()
        raw_uid = self.get_query_argument("user_id", default="").strip()
        if not raw_uid.isdigit() or int(raw_uid) <= 0:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing or invalid user_id query parameter."}))
            return
        target_uid = int(raw_uid)
        if target_uid == int(auth.get("user_id") or 0):
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "You cannot remove your own active admin session."}))
            return
        if target_uid in ctrl.env_admin_ids:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Environment-configured root Admins cannot be removed here."}))
            return

        removed = ctrl.remove_dynamic_user(target_uid)
        if removed:
            await asyncio.to_thread(self.store.save_rbac_users, ctrl.export_dynamic_users())
            await asyncio.to_thread(
                self.store.append_audit_log,
                int(auth.get("user_id") or 0),
                str(auth.get("username") or ""),
                str(auth.get("role") or "admin"),
                "RBAC_REMOVE",
                f"Removed uid={target_uid}",
            )
        self.logger.info("WEB_PORTAL | RBAC_REMOVE | target=%d | removed=%s | by=%s", target_uid, removed, auth["username"])
        self.finish(json.dumps({"ok": True, "removed": removed, "users": ctrl.list_all_users()}))


class RolesApiHandler(tornado.web.RequestHandler):
    """Admin-only viewing & updating of organizational role permission matrix."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    def _ensure_access(self) -> AccessController:
        if self.access is not None:
            return self.access
        ctrl = AccessController(
            allowed_user_ids=self.app_settings.allowed_user_ids,
            admin_user_ids=self.app_settings.admin_user_ids,
            uploader_user_ids=self.app_settings.uploader_user_ids,
            allow_authorized_uploads=self.app_settings.allow_authorized_uploads,
            logger=self.logger,
        )
        try:
            ctrl.load_dynamic_users(self.store.get_rbac_users())
            ctrl.load_role_permissions(self.store.get_role_permissions())
        except Exception:
            pass
        self.access = ctrl
        return ctrl

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "list_roles", require_admin=True, store=self.store)
        if auth is None:
            return
        ctrl = self._ensure_access()
        self.finish(
            json.dumps(
                {
                    "roles": ctrl.get_role_catalog(),
                    "permission_keys": [{"key": k, "label": lbl} for k, lbl in PERMISSION_KEYS],
                }
            )
        )

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "update_roles", require_admin=True, store=self.store)
        if auth is None:
            return
        ctrl = self._ensure_access()
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        role_code = normalize_role_code(str(payload.get("role") or ""))
        perms = payload.get("permissions")
        if not isinstance(perms, dict):
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "permissions object is required."}))
            return
        overrides = ctrl.export_role_permissions()
        overrides[role_code] = {k: bool(v) for k, v in perms.items() if any(k == pk for pk, _ in PERMISSION_KEYS)}
        ctrl.load_role_permissions(overrides)
        await asyncio.to_thread(self.store.save_role_permissions, ctrl.export_role_permissions())
        await asyncio.to_thread(
            self.store.append_audit_log,
            int(auth.get("user_id") or 0),
            str(auth.get("username") or ""),
            str(auth.get("role") or "admin"),
            "RBAC_ROLE_PERMS",
            f"Updated permissions for role={role_code}",
        )
        self.finish(json.dumps({"ok": True, "roles": ctrl.get_role_catalog()}))


class BatchApiHandler(tornado.web.RequestHandler):
    """Persistent Supabase-backed Batch & Finding History (survives Render restarts & syncs with Telegram)."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "get_batch", store=self.store)
        if auth is None:
            return
        uid = int(auth["user_id"])
        batch = await asyncio.to_thread(self.store.get_user_batch, uid)
        history = await asyncio.to_thread(self.store.get_user_history, uid)
        self.finish(json.dumps({"ok": True, "batch": batch, "history": history}))

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "save_batch", store=self.store)
        if auth is None:
            return
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return
        uid = int(auth["user_id"])
        raw_batch = payload.get("batch")
        if isinstance(raw_batch, list):
            cleaned = [r for r in raw_batch if isinstance(r, dict)][:100]
            await asyncio.to_thread(self.store.save_user_batch, uid, cleaned)
            await asyncio.to_thread(
                self.store.append_audit_log,
                uid,
                str(auth.get("username") or ""),
                str(auth.get("role") or "auditor"),
                "BATCH_SYNC",
                f"Saved batch count={len(cleaned)}",
            )
            self.finish(json.dumps({"ok": True, "batch": cleaned}))
            return

        add_rep = payload.get("add_report")
        if isinstance(add_rep, dict):
            current = await asyncio.to_thread(self.store.get_user_batch, uid)
            if not any(
                x.get("condition") == add_rep.get("condition") and x.get("criteria") == add_rep.get("criteria")
                for x in current
            ):
                current.append(add_rep)
                await asyncio.to_thread(self.store.save_user_batch, uid, current)
                await asyncio.to_thread(
                    self.store.append_audit_log,
                    uid,
                    str(auth.get("username") or ""),
                    str(auth.get("role") or "auditor"),
                    "BATCH_ADD",
                    f"Added finding (total={len(current)}): {str(add_rep.get('finding_title') or add_rep.get('condition') or '')[:80]}",
                )
            self.finish(json.dumps({"ok": True, "batch": current}))
            return

        self.set_status(HTTPStatus.BAD_REQUEST)
        self.finish(json.dumps({"error": "Provide 'batch' list or 'add_report' object."}))

    async def delete(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "delete_batch", store=self.store)
        if auth is None:
            return
        uid = int(auth["user_id"])
        idx_raw = self.get_query_argument("index", default="").strip()
        if idx_raw != "" and idx_raw.isdigit():
            idx = int(idx_raw)
            current = await asyncio.to_thread(self.store.get_user_batch, uid)
            if 0 <= idx < len(current):
                current.pop(idx)
                await asyncio.to_thread(self.store.save_user_batch, uid, current)
            self.finish(json.dumps({"ok": True, "batch": current}))
            return

        await asyncio.to_thread(self.store.save_user_batch, uid, [])
        await asyncio.to_thread(
            self.store.append_audit_log,
            uid,
            str(auth.get("username") or ""),
            str(auth.get("role") or "auditor"),
            "BATCH_CLEAR",
            "Cleared saved batch",
        )
        self.finish(json.dumps({"ok": True, "batch": []}))


class LogsApiHandler(tornado.web.RequestHandler):
    """Persistent Supabase-backed Audit Activity & Finding Logs."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def get(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "view_logs", store=self.store)
        if auth is None:
            return
        uid = int(auth["user_id"])
        can_all = bool(auth.get("is_admin")) or bool((auth.get("permissions") or {}).get("view_all_logs"))
        scope_uid = None if can_all else uid
        logs = await asyncio.to_thread(self.store.get_audit_logs, 200, scope_uid)
        history = await asyncio.to_thread(self.store.get_user_history, uid)
        self.finish(json.dumps({"ok": True, "scope": "all" if can_all else "own", "logs": logs, "history": history}))


class AnalyzeApiHandler(tornado.web.RequestHandler):
    """Runs AuditEngine analysis (or clarification) directly for the Mini App."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access
        self.engine = engine

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "analyze")
        if auth is None:
            return
        if self.engine is None:
            self.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
            self.finish(json.dumps({"error": "Audit engine is not wired on this endpoint."}))
            return

        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        finding = str(payload.get("finding") or "").strip()
        if not finding:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Finding text is required."}))
            return

        deep_dive = bool(payload.get("deep_dive", False))
        allow_clar = bool(payload.get("allow_clarification", True)) and not deep_dive

        # Confidentiality guardrail: the model only ever sees pseudonymised text.
        redactor = PiiRedactor(enabled=bool(self.app_settings.redact_pii_before_llm))
        model_input = redactor.mask(finding).text
        if redactor.enabled and redactor.token_count:
            self.logger.info(
                "PII_REDACTION | user=%s | tokens=%d | none of the customer identifiers left the bank",
                auth.get("username"),
                redactor.token_count,
            )

        if deep_dive:
            result: ClarificationRequest | AuditReport = await asyncio.to_thread(
                self.engine.analyze_finding, model_input, True
            )
        else:
            result = await asyncio.to_thread(self.engine.analyze_or_clarify, model_input, allow_clar)

        if isinstance(result, ClarificationRequest):
            self.finish(
                json.dumps(
                    {
                        "ok": True,
                        "type": "clarification",
                        "question": redactor.rehydrate(result.question),
                        "choices": [redactor.rehydrate(c) for c in result.choices],
                        "original_finding": finding,
                        "pii_masked": redactor.token_count > 0,
                        "pii_tokens": redactor.token_count,
                    }
                )
            )
            return

        sources = [
            {
                "doc_title": rc.doc_title,
                "page_number": rc.page_number,
                "section_heading": rc.section_heading,
                "score": round(float(rc.score), 3),
                "excerpt": rc.content[:420].strip(),
            }
            for rc in result.retrieved_chunks[:8]
        ]
        rep_dict = redactor.rehydrate_obj(_report_to_dict(result))
        await asyncio.to_thread(self.store.append_user_history, int(auth["user_id"]), rep_dict)
        await asyncio.to_thread(
            self.store.append_audit_log,
            int(auth["user_id"]),
            str(auth.get("username") or ""),
            str(auth.get("role") or "auditor"),
            "ANALYZE",
            f"[{result.audit_area}] {result.finding_title[:80]}",
        )
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    "type": "report",
                    "report": rep_dict,
                    "sources": sources,
                    "pii_masked": redactor.token_count > 0,
                    "pii_tokens": redactor.token_count,
                }
            )
        )


class MemoApiHandler(tornado.web.RequestHandler):
    """Generates a formal Management Audit Observation Memo for a report."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access
        self.engine = engine

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "memo")
        if auth is None:
            return
        if self.engine is None:
            self.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
            self.finish(json.dumps({"error": "Audit engine is not wired."}))
            return
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return
        rep_dict = payload.get("report")
        if not isinstance(rep_dict, dict):
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"error": "Missing report object."}))
            return
        memo_text = await asyncio.to_thread(self.engine.draft_management_memo, _report_from_dict(rep_dict))
        self.finish(json.dumps({"ok": True, "memo": memo_text}))


def _parse_delivery_choice(raw: Any) -> tuple[bool, bool]:
    """Interpret the ``send_to_chat`` field.

    Returns ``(send_to_chat, return_bytes)``:
    * ``False``        -> file only
    * ``"chat"``       -> chat only (JSON response)
    * ``True``/"both"  -> send to chat *and* return the file so the app can save it
    """

    if raw is None or raw is False:
        return False, True
    token = str(raw).strip().lower()
    if token in {"", "0", "false", "no", "file"}:
        return False, True
    if token == "chat":
        return True, False
    return True, True


class ExportApiHandler(tornado.web.RequestHandler):
    """Exports 1 or N findings as Working Paper (.docx), 14-Sheet Master Workbook (.xlsx), or Formal Management Report (.docx)."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access
        self.engine = engine
        self.bot = bot

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "export")
        if auth is None:
            return
        try:
            payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
        except Exception:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.set_header("Content-Type", "application/json; charset=utf-8")
            self.finish(json.dumps({"error": "Invalid JSON payload."}))
            return

        fmt = str(payload.get("format") or "docx").strip().lower()
        raw_reports = payload.get("reports") or []
        if not isinstance(raw_reports, list) or not raw_reports:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.set_header("Content-Type", "application/json; charset=utf-8")
            self.finish(json.dumps({"error": "reports must be a non-empty list."}))
            return

        reports = [_report_from_dict(r) for r in raw_reports if isinstance(r, dict)]
        auditor_label = f"@{auth['username']} (Mini App)"
        raw_meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        meta = {str(k): str(v) for k, v in raw_meta.items() if v is not None}

        if fmt in ("xlsx", "master_xlsx"):
            data, fname = await asyncio.to_thread(export_master_audit_xlsx, reports, auditor_label, "IA-WP", meta)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            caption = f"📊 14-Sheet Master Audit Workbook ({len(reports)} findings)"
        elif fmt == "legacy_xlsx":
            data, fname = await asyncio.to_thread(export_issue_tracker_xlsx, reports, auditor_label)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            caption = f"📊 Issue Tracker ({len(reports)} findings)"
        elif fmt == "mgmt_docx":
            if self.engine is not None and payload.get("use_llm_summary", True):
                from .exporter import reports_to_structured_findings
                sf_list = reports_to_structured_findings(reports)
                summary_in = [
                    {"id": sf.finding_id, "area": sf.audit_area, "title": sf.title, "severity": sf.severity, "status": sf.status, "exposure": sf.exposure_etb, "condition": sf.condition}
                    for sf in sf_list
                ]
                narratives = await asyncio.to_thread(self.engine.synthesize_executive_summary, summary_in, meta)
                for nk, nv in narratives.items():
                    if nv:
                        meta[nk] = nv
            data, fname = await asyncio.to_thread(export_management_report_docx, reports, auditor_label, "IA-RPT", meta)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            caption = f"📑 Formal Management Audit Report ({len(reports)} findings)"
        else:
            data, fname = await asyncio.to_thread(export_working_paper_docx, reports, auditor_label)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            caption = (
                f"📦 Working Paper Batch ({len(reports)} findings)"
                if len(reports) > 1
                else "📄 Bank Internal Audit Working Paper"
            )

        send_to_chat, return_bytes = _parse_delivery_choice(payload.get("send_to_chat", False))
        chat_sent = False
        chat_reason = ""
        if send_to_chat:
            if self.bot is not None and int(auth["user_id"]) > 0:
                from telegram import InputFile

                bio = io.BytesIO(data)
                bio.name = fname
                try:
                    await self.bot.send_document(
                        chat_id=int(auth["user_id"]),
                        document=InputFile(bio, filename=fname),
                        caption=caption,
                    )
                    chat_sent = True
                except Exception as exc:  # noqa: BLE001 - the download must still succeed
                    self.logger.warning("telegram document delivery failed: %s", exc)
                    chat_reason = f"Telegram refused the upload: {exc}"
                finally:
                    bio.close()
            else:
                chat_reason = "Chat delivery needs a Telegram session; the file was returned for download."
            if not return_bytes:
                await asyncio.to_thread(
                    self.store.append_audit_log,
                    int(auth["user_id"]),
                    str(auth.get("username") or ""),
                    str(auth.get("role") or "auditor"),
                    f"EXPORT_{fmt.upper()}_CHAT",
                    f"{fname} ({len(reports)} findings)",
                )
                if not chat_sent:
                    self.set_status(HTTPStatus.BAD_REQUEST)
                    self.set_header("Content-Type", "application/json; charset=utf-8")
                    self.finish(json.dumps({"ok": False, "error": chat_reason or "Chat delivery failed."}))
                    return
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"ok": True, "sent_to_chat": True, "filename": fname}))
                return

        await asyncio.to_thread(
            self.store.append_audit_log,
            int(auth["user_id"]),
            str(auth.get("username") or ""),
            str(auth.get("role") or "auditor"),
            f"EXPORT_{fmt.upper()}",
            f"{fname} ({len(reports)} findings)",
        )
        if send_to_chat:
            self.set_header("X-Sent-To-Chat", "1" if chat_sent else "0")
            if chat_reason:
                self.set_header("X-Chat-Error", chat_reason[:180])
        self.set_header("Content-Type", mime)
        self.set_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.finish(data)


class XlsxToReportHandler(tornado.web.RequestHandler):
    """Converts an uploaded/edited 14-sheet Master Audit .xlsx into a Formal Management Report (.docx)."""

    def initialize(
        self,
        settings: Settings,
        store: KnowledgeBaseStore,
        logger: logging.Logger,
        access: AccessController | None = None,
        engine: AuditEngine | None = None,
        bot: Any = None,
    ) -> None:
        self.app_settings = settings
        self.store = store
        self.logger = logger
        self.access = access
        self.engine = engine
        self.bot = bot

    async def post(self) -> None:
        auth = _authorize_portal(self, self.app_settings, self.access, "xlsx_to_report")
        if auth is None:
            return

        xlsx_bytes: bytes | None = None
        meta: dict[str, str] = {}
        use_llm_summary = True
        send_to_chat = False

        content_type = (self.request.headers.get("Content-Type") or "").lower()
        if "multipart/form-data" in content_type:
            files = self.request.files.get("file") or []
            if not files:
                self.set_status(HTTPStatus.BAD_REQUEST)
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"error": "Missing .xlsx file upload."}))
                return
            xlsx_bytes = files[0]["body"]
            for k in ("bank_name", "entity_name", "audit_period", "report_ref"):
                v = self.get_body_argument(k, default="").strip()
                if v:
                    meta[k] = v
            send_to_chat = self.get_body_argument("send_to_chat", default="false").lower() == "true"
        else:
            try:
                payload: dict[str, Any] = json.loads(self.request.body.decode("utf-8"))
            except Exception:
                self.set_status(HTTPStatus.BAD_REQUEST)
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"error": "Invalid JSON payload."}))
                return
            b64 = str(payload.get("content_base64") or "").strip()
            if not b64:
                self.set_status(HTTPStatus.BAD_REQUEST)
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"error": "Missing content_base64 .xlsx payload."}))
                return
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                xlsx_bytes = base64.b64decode(b64)
            except Exception:
                self.set_status(HTTPStatus.BAD_REQUEST)
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"error": "Invalid base64 Excel data."}))
                return
            raw_meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
            meta = {str(k): str(v) for k, v in raw_meta.items() if v is not None}
            use_llm_summary = bool(payload.get("use_llm_summary", True))
            send_to_chat, return_bytes = _parse_delivery_choice(payload.get("send_to_chat", False))

        try:
            findings, xlsx_meta = await asyncio.to_thread(parse_master_audit_xlsx, xlsx_bytes)
        except Exception as exc:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.set_header("Content-Type", "application/json; charset=utf-8")
            self.finish(json.dumps({"error": f"Excel parsing failed: {exc}"}))
            return

        merged_meta = {**xlsx_meta, **meta}
        auditor_label = merged_meta.get("auditor_label") or f"@{auth['username']} (Mini App)"
        if self.engine is not None and use_llm_summary:
            summary_in = [
                {"id": sf.finding_id, "area": sf.audit_area, "title": sf.title, "severity": sf.severity, "status": sf.status, "exposure": sf.exposure_etb, "condition": sf.condition}
                for sf in findings
            ]
            narratives = await asyncio.to_thread(self.engine.synthesize_executive_summary, summary_in, merged_meta)
            for nk, nv in narratives.items():
                if nv:
                    merged_meta[nk] = nv

        data, fname = await asyncio.to_thread(
            export_management_report_docx,
            findings,
            auditor_label,
            merged_meta.get("report_ref") or "IA-RPT",
            merged_meta,
        )

        chat_sent = False
        chat_reason = ""
        if send_to_chat:
            if self.bot is not None and int(auth["user_id"]) > 0:
                from telegram import InputFile

                bio = io.BytesIO(data)
                bio.name = fname
                try:
                    await self.bot.send_document(
                        chat_id=int(auth["user_id"]),
                        document=InputFile(bio, filename=fname),
                        caption=f"📑 Formal Management Audit Report ({len(findings)} findings from Excel)",
                    )
                    chat_sent = True
                except Exception as exc:  # noqa: BLE001 - a failed chat send must not lose the file
                    self.logger.warning("telegram document delivery failed: %s", exc)
                    chat_reason = f"Telegram refused the upload: {exc}"
                finally:
                    bio.close()
            else:
                chat_reason = "Chat delivery needs a Telegram session; the file was returned for download."
            if not return_bytes:
                if not chat_sent:
                    self.set_status(HTTPStatus.BAD_REQUEST)
                    self.set_header("Content-Type", "application/json; charset=utf-8")
                    self.finish(json.dumps({"ok": False, "error": chat_reason or "Chat delivery failed."}))
                    return
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"ok": True, "sent_to_chat": True, "filename": fname, "finding_count": len(findings)}))
                return
            self.set_header("X-Sent-To-Chat", "1" if chat_sent else "0")
            if chat_reason:
                self.set_header("X-Chat-Error", chat_reason[:180])

        self.set_header("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.set_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.finish(data)


def build_web_handlers(
    settings: Settings,
    store: KnowledgeBaseStore,
    logger: logging.Logger,
    access: AccessController | None = None,
    engine: AuditEngine | None = None,
    bot: Any = None,
    audit_repo: Any = None,
) -> list[tuple[str, Any, dict[str, Any]] | tuple[str, Any]]:
    from .enterprise_api import build_enterprise_handlers

    # Web identities (email + password + TOTP) share the register's record store.
    try:
        identity_service = IdentityService(
            getattr(audit_repo, "store", None) or RecordStore(store, logger=logger),
            logger=logger,
        )
    except Exception as exc:  # pragma: no cover - identity must never block startup
        logger.warning("web identity service unavailable: %s", exc)
        identity_service = None
    _IDENTITY["service"] = identity_service

    deps = {
        "settings": settings,
        "store": store,
        "logger": logger,
        "access": access,
        "engine": engine,
        "bot": bot,
    }
    # Enterprise handlers additionally need the register and the authorizer; the
    # legacy handlers keep their original keyword-only signatures.
    enterprise_deps = {
        **deps,
        "audit_repo": audit_repo,
        "authorize": _authorize_portal,
        "identity": identity_service,
    }
    routes: list[tuple[Any, ...]] = [
        (r"/", HealthHandler),
        (r"/health/?", HealthHandler),
        (r"/mini-app/?", AdminUploadPageHandler),
        (r"/admin-upload/?", AdminUploadPageHandler),
        (r"/api/me/?", MeApiHandler, deps),
        (r"/api/docs/?", DocsApiHandler, deps),
        (r"/api/users/?", UsersApiHandler, deps),
        (r"/api/roles/?", RolesApiHandler, deps),
        (r"/api/batch/?", BatchApiHandler, deps),
        (r"/api/logs/?", LogsApiHandler, deps),
        (r"/api/ingest-pages/?", IngestPagesHandler, deps),
        (r"/api/backfill-vectors/?", BackfillVectorsHandler, deps),
        (r"/api/analyze/?", AnalyzeApiHandler, deps),
        (r"/api/memo/?", MemoApiHandler, deps),
        (r"/api/export/?", ExportApiHandler, deps),
        (r"/api/xlsx-to-report/?", XlsxToReportHandler, deps),
    ]
    routes.extend(build_enterprise_handlers(enterprise_deps))
    return routes

