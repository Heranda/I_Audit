"""Unified Tornado Web Portal & Telegram Mini App: /health + /mini-app + /admin-upload."""

from __future__ import annotations

import asyncio
import hmac
import io
import json
import logging
from http import HTTPStatus
from typing import Any

import tornado.web

from .audit_engine import AuditEngine, AuditReport, ClarificationRequest
from .config import Settings
from .exporter import export_issue_tracker_xlsx, export_working_paper_docx
from .pdf_processor import build_processed_pdf_from_pages
from .security import AccessController, sanitize_pdf_filename, verify_telegram_init_data
from .vector_store import KnowledgeBaseStore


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
) -> dict[str, Any] | None:
    """Authenticate either via signed Telegram Mini App initData OR Admin Upload Passcode."""
    init_data = handler.request.headers.get("X-Telegram-Init-Data", "").strip()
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

        ok = access.check_and_log(
            uid,
            uname,
            f"mini_app:{action}",
            require_admin=require_admin,
            require_uploader=require_uploader,
        )
        if not ok:
            handler.set_status(HTTPStatus.FORBIDDEN)
            handler.finish(json.dumps({"error": "Access denied for your Telegram account."}))
            return None

        return {
            "mode": "telegram",
            "user_id": uid,
            "username": uname,
            "is_admin": access.is_admin(uid),
            "can_upload": access.can_upload(uid),
        }

    # Desktop browser fallback using Admin Upload Passcode (grants full admin access)
    if not _check_passcode(handler, settings.admin_upload_passcode):
        return None
    return {
        "mode": "passcode",
        "user_id": 0,
        "username": "admin_passcode",
        "is_admin": True,
        "can_upload": True,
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
    }


def _report_from_dict(data: dict[str, Any]) -> AuditReport:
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
        auth = _authorize_portal(self, self.app_settings, self.access, "me")
        if auth is None:
            return
        vec_stats = await asyncio.to_thread(self.store.get_vector_stats)
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    **auth,
                    "has_engine": self.engine is not None,
                    "vector_stats": vec_stats,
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
        auth = _authorize_portal(self, self.app_settings, self.access, "list_docs")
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
        safe_name = sanitize_pdf_filename(raw_name)
        deleted = await asyncio.to_thread(self.store.delete_document, safe_name)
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
        safe_name = sanitize_pdf_filename(raw_name)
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
        auth = _authorize_portal(self, self.app_settings, self.access, "ingest_pages", require_uploader=True)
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

        safe_name = sanitize_pdf_filename(raw_filename)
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
        await asyncio.to_thread(self.store.ingest_processed_pdf, parsed, "web_portal")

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
        auth = _authorize_portal(self, self.app_settings, self.access, "backfill_vectors", require_admin=True)
        if auth is None:
            return
        res = await asyncio.to_thread(self.store.backfill_missing_embeddings, 80, 20, 0.0)
        vec_stats = await asyncio.to_thread(self.store.get_vector_stats)
        self.logger.info("WEB_PORTAL | BACKFILL_VECTORS | by=%s | %s", auth["username"], res)
        self.finish(json.dumps({**res, "vector_stats": vec_stats}))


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

        if deep_dive:
            result: ClarificationRequest | AuditReport = await asyncio.to_thread(
                self.engine.analyze_finding, finding, True
            )
        else:
            result = await asyncio.to_thread(self.engine.analyze_or_clarify, finding, allow_clar)

        if isinstance(result, ClarificationRequest):
            self.finish(
                json.dumps(
                    {
                        "ok": True,
                        "type": "clarification",
                        "question": result.question,
                        "choices": result.choices,
                        "original_finding": result.original_finding,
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
        self.finish(
            json.dumps(
                {
                    "ok": True,
                    "type": "report",
                    "report": _report_to_dict(result),
                    "sources": sources,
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


class ExportApiHandler(tornado.web.RequestHandler):
    """Exports 1 or N findings as .docx or .xlsx (download OR send directly to Telegram chat)."""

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
        if fmt == "xlsx":
            data, fname = await asyncio.to_thread(export_issue_tracker_xlsx, reports, auditor_label)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            data, fname = await asyncio.to_thread(export_working_paper_docx, reports, auditor_label)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

        send_to_chat = bool(payload.get("send_to_chat", False))
        if send_to_chat:
            if self.bot is not None and int(auth["user_id"]) > 0:
                from telegram import InputFile

                bio = io.BytesIO(data)
                bio.name = fname
                caption = (
                    f"📦 Batch Export ({len(reports)} findings)"
                    if len(reports) > 1
                    else "📄 Bank Internal Audit Working Paper"
                )
                await self.bot.send_document(
                    chat_id=int(auth["user_id"]),
                    document=InputFile(bio, filename=fname),
                    caption=caption,
                )
                self.set_header("Content-Type", "application/json; charset=utf-8")
                self.finish(json.dumps({"ok": True, "sent_to_chat": True, "filename": fname}))
                return
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.set_header("Content-Type", "application/json; charset=utf-8")
            self.finish(json.dumps({"error": "Send-to-chat is only available when launched from Telegram."}))
            return

        self.set_header("Content-Type", mime)
        self.set_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.finish(data)


def build_web_handlers(
    settings: Settings,
    store: KnowledgeBaseStore,
    logger: logging.Logger,
    access: AccessController | None = None,
    engine: AuditEngine | None = None,
    bot: Any = None,
) -> list[tuple[str, Any, dict[str, Any]] | tuple[str, Any]]:
    deps = {
        "settings": settings,
        "store": store,
        "logger": logger,
        "access": access,
        "engine": engine,
        "bot": bot,
    }
    return [
        (r"/", HealthHandler),
        (r"/health/?", HealthHandler),
        (r"/mini-app/?", AdminUploadPageHandler),
        (r"/admin-upload/?", AdminUploadPageHandler),
        (r"/api/me/?", MeApiHandler, deps),
        (r"/api/docs/?", DocsApiHandler, deps),
        (r"/api/ingest-pages/?", IngestPagesHandler, deps),
        (r"/api/backfill-vectors/?", BackfillVectorsHandler, deps),
        (r"/api/analyze/?", AnalyzeApiHandler, deps),
        (r"/api/memo/?", MemoApiHandler, deps),
        (r"/api/export/?", ExportApiHandler, deps),
    ]


ADMIN_UPLOAD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>Bank Internal Audit — Mini App &amp; Confidential Portal</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    :root {
      --bg: var(--tg-theme-secondary-bg-color, #f1f5f9);
      --card: var(--tg-theme-bg-color, #ffffff);
      --text: var(--tg-theme-text-color, #0f172a);
      --hint: var(--tg-theme-hint-color, #64748b);
      --accent: var(--tg-theme-button-color, #1b365d);
      --accent-text: var(--tg-theme-button-text-color, #ffffff);
      --border: rgba(148, 163, 184, 0.28);
      --ok: #15803d;
      --warn: #b45309;
      --err: #b91c1c;
    }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); padding: 12px; font-size: 14px; }
    .wrap { max-width: 920px; margin: 0 auto; padding-bottom: 36px; }
    .header { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
    .brand { font-size: 18px; font-weight: 800; color: var(--accent); display: flex; align-items: center; gap: 8px; }
    .pill { font-size: 11.5px; padding: 4px 9px; border-radius: 99px; background: var(--card); border: 1px solid var(--border); color: var(--hint); font-weight: 600; }
    .pill.ok { color: var(--ok); border-color: rgba(21,128,61,0.35); }
    .tabs { display: flex; gap: 6px; margin-bottom: 12px; background: var(--card); padding: 5px; border-radius: 10px; border: 1px solid var(--border); }
    .tab { flex: 1; text-align: center; padding: 9px 8px; border-radius: 7px; font-weight: 700; font-size: 13px; cursor: pointer; border: none; background: transparent; color: var(--hint); }
    .tab.active { background: var(--accent); color: var(--accent-text); }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 11px; padding: 15px; margin-bottom: 12px; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    input[type="password"], input[type="text"], textarea {
      width: 100%; padding: 10px 12px; border: 1px solid var(--border); border-radius: 8px;
      font-size: 14px; background: var(--bg); color: var(--text);
    }
    textarea { min-height: 92px; resize: vertical; line-height: 1.45; }
    button {
      background: var(--accent); color: var(--accent-text); border: none; border-radius: 8px;
      padding: 9px 14px; font-size: 13.5px; font-weight: 600; cursor: pointer;
    }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    button.sec { background: #475569; color: #fff; }
    button.ghost { background: transparent; color: var(--accent); border: 1px solid var(--border); }
    button.del { background: #b91c1c; color: #fff; padding: 5px 10px; font-size: 12px; }
    button.sm { padding: 6px 10px; font-size: 12px; }
    .hidden { display: none !important; }
    .sec-block { margin-bottom: 11px; padding-bottom: 9px; border-bottom: 1px solid var(--border); }
    .sec-block:last-child { border-bottom: none; margin-bottom: 0; }
    .sec-title { font-weight: 800; font-size: 13px; color: var(--accent); margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.3px; }
    .sec-body { white-space: pre-wrap; line-height: 1.5; font-size: 13.5px; }
    .clarify-box { border: 1px solid rgba(180,83,9,0.35); background: rgba(245,158,11,0.08); border-radius: 10px; padding: 13px; margin-bottom: 12px; }
    .choice-btn { display: block; width: 100%; text-align: left; margin-top: 7px; background: var(--card); color: var(--text); border: 1px solid var(--border); }
    .drop { border: 2px dashed #94a3b8; border-radius: 10px; padding: 22px; text-align: center; background: var(--bg); cursor: pointer; margin-top: 10px; }
    .drop.drag { border-color: var(--accent); background: rgba(59,130,246,0.08); }
    .bar-bg { width: 100%; height: 9px; background: rgba(148,163,184,0.25); border-radius: 99px; overflow: hidden; margin: 10px 0 6px; }
    .bar { height: 100%; width: 0%; background: var(--accent); transition: width 0.25s; }
    .log { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; background: #0f172a; color: #e2e8f0; padding: 10px; border-radius: 8px; max-height: 190px; overflow-y: auto; white-space: pre-wrap; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }
    th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--accent); font-weight: 700; }
    details { margin-top: 8px; }
    summary { cursor: pointer; font-weight: 700; color: var(--accent); font-size: 13px; }
    .cite-card { background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 9px; margin-top: 7px; font-size: 12.5px; }
    .status-toast { font-size: 12.5px; font-weight: 600; margin-top: 8px; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div class="brand">🏦 Bank Internal Audit Portal</div>
    <span id="authBadge" class="pill">Connecting...</span>
  </div>

  <!-- Desktop browser passcode fallback (hidden automatically inside Telegram Mini App) -->
  <div id="passcodeCard" class="card hidden">
    <div style="font-weight:700;margin-bottom:6px;">🔐 Desktop Portal Unlock</div>
    <div class="row">
      <input id="passcode" type="password" style="flex:1;min-width:210px;" placeholder="Enter Admin Upload Passcode" autocomplete="off" />
      <button id="btnUnlock" type="button">Unlock Portal</button>
    </div>
  </div>

  <div id="mainTabs" class="tabs">
    <button class="tab active" data-tab="analyzer">🔍 Audit Analyzer</button>
    <button class="tab" data-tab="batch">📦 Batch (<span id="batchCount">0</span>)</button>
    <button class="tab" data-tab="library">📚 Upload &amp; Library</button>
  </div>

  <!-- TAB 1: AUDIT ANALYZER -->
  <div id="pane-analyzer">
    <div class="card">
      <div style="font-weight:700;margin-bottom:6px;">Submit Audit Observation / Finding</div>
      <textarea id="findingInput" placeholder="Example: Teller held ETB 850,000 in teller drawer overnight without vault transfer or supervisor sign-off..."></textarea>
      <div class="row" style="margin-top:9px;justify-content:space-between;">
        <label style="font-size:12.5px;color:var(--hint);display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="chkDeepDive" type="checkbox" /> 🔎 Deep-Dive All Books
        </label>
        <button id="btnAnalyze" type="button">Analyze Finding</button>
      </div>
      <div id="analyzeStatus" class="status-toast hidden"></div>
    </div>

    <div id="clarifyBox" class="clarify-box hidden">
      <div style="font-weight:800;margin-bottom:4px;">🤔 Quick Audit Clarification Needed</div>
      <div id="clarifyQuestion" style="font-size:13.5px;margin-bottom:6px;"></div>
      <div id="clarifyChoices"></div>
    </div>

    <div id="reportCard" class="card hidden">
      <div class="row" style="justify-content:space-between;margin-bottom:10px;">
        <div style="font-weight:800;font-size:15px;color:var(--accent);">📋 9-Section Grounded Audit Report</div>
        <div class="row">
          <button id="btnSaveBatch" class="sm" type="button">➕ Save to Batch</button>
          <button id="btnDraftMemo" class="sm sec" type="button">✉️ Memo</button>
        </div>
      </div>
      <div id="reportSections"></div>
      <div class="row" style="margin-top:12px;">
        <button id="btnSingleDocx" class="sm" type="button">📄 Download .docx</button>
        <button id="btnSingleXlsx" class="sm sec" type="button">📊 Download .xlsx</button>
        <button id="btnSendSingleDocx" class="sm ghost tg-only hidden" type="button">📲 Send .docx to Chat</button>
        <button id="btnSendSingleXlsx" class="sm ghost tg-only hidden" type="button">📲 Send .xlsx to Chat</button>
      </div>
      <details id="sourcesDetails" class="hidden">
        <summary>📚 Verified Book Citations (<span id="sourcesCount">0</span>)</summary>
        <div id="sourcesList"></div>
      </details>
    </div>

    <div id="memoCard" class="card hidden">
      <div class="row" style="justify-content:space-between;margin-bottom:8px;">
        <div style="font-weight:800;color:var(--accent);">✉️ Management Audit Observation Memo</div>
        <button id="btnCopyMemo" class="sm ghost" type="button">Copy</button>
      </div>
      <div id="memoBody" style="white-space:pre-wrap;font-size:13px;line-height:1.5;"></div>
    </div>
  </div>

  <!-- TAB 2: BATCH TRACKER -->
  <div id="pane-batch" class="hidden">
    <div class="card">
      <div class="row" style="justify-content:space-between;margin-bottom:8px;">
        <div>
          <div style="font-weight:800;color:var(--accent);">📦 Multi-Finding Audit Batch</div>
          <div style="font-size:12px;color:var(--hint);">Combine findings into one combined Working Paper (.docx) or row-by-row Issue Tracker (.xlsx).</div>
        </div>
        <button id="btnClearBatch" class="del" type="button">Clear All</button>
      </div>
      <div class="row" style="margin-bottom:10px;">
        <button id="btnBatchDocx" class="sm" type="button">📦 Download Batch .docx</button>
        <button id="btnBatchXlsx" class="sm sec" type="button">📊 Download Tracker .xlsx</button>
        <button id="btnSendBatchDocx" class="sm ghost tg-only hidden" type="button">📲 Send .docx to Chat</button>
        <button id="btnSendBatchXlsx" class="sm ghost tg-only hidden" type="button">📲 Send .xlsx to Chat</button>
      </div>
      <div id="batchList" style="font-size:13px;color:var(--hint);">No findings saved yet. Analyze a finding and tap "➕ Save to Batch".</div>
    </div>
  </div>

  <!-- TAB 3: UPLOAD & LIBRARY -->
  <div id="pane-library" class="hidden">
    <div id="uploaderCard" class="card">
      <div style="font-weight:800;color:var(--accent);margin-bottom:4px;">🔒 Confidential Browser-Side OCR PDF Uploader</div>
      <div style="font-size:12.5px;color:var(--hint);margin-bottom:10px;">
        PDFs are OCR'd directly on your device. Raw PDFs never leave your browser—only encrypted text &amp; page citations are saved.
      </div>
      <input id="customTitle" type="text" placeholder="Optional: Official Procedure / NBE Directive Name (e.g. Branch Operations Procedure Edition 2)" />
      <div id="dropZone" class="drop">
        <div><b>Tap or drag PDF files here</b> (multiple supported)</div>
        <div style="font-size:11.5px;color:var(--hint);margin-top:4px;">Tip: For huge 150+ page scanned PDFs, Telegram Desktop or a PC browser is fastest.</div>
        <input id="fileInput" type="file" accept="application/pdf,.pdf" multiple style="display:none" />
      </div>
      <div class="bar-bg"><div id="progBar" class="bar"></div></div>
      <div id="progText" style="font-size:12.5px;color:var(--hint);margin-bottom:8px;">Idle.</div>
      <div id="logBox" class="log">Ready.</div>
    </div>

    <div id="vectorCard" class="card admin-only hidden">
      <div class="row" style="justify-content:space-between;">
        <div>
          <div style="font-weight:800;color:var(--accent);">⚡ Semantic Vector Index</div>
          <div id="vectorText" style="font-size:12.5px;color:var(--hint);">Checking...</div>
        </div>
        <div class="row">
          <button id="btnBackfillStep" class="sm" type="button">Index 80 Chunks</button>
          <button id="btnBackfillAuto" class="sm sec" type="button">▶ Auto-Index All</button>
        </div>
      </div>
      <div class="bar-bg"><div id="vecBar" class="bar"></div></div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;margin-bottom:6px;">
        <div style="font-weight:800;color:var(--accent);">📚 Indexed Confidential Library</div>
        <button id="btnRefreshDocs" class="sm ghost" type="button">Refresh</button>
      </div>
      <div id="docsArea" style="font-size:13px;color:var(--hint);">Loading documents...</div>
    </div>
  </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js"></script>
<script type="module">
  import * as pdfjsLib from "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.min.mjs";
  pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.worker.min.mjs";

  const tg = window.Telegram?.WebApp || null;
  if (tg) {
    tg.ready();
    tg.expand();
  }
  const tgInitData = tg?.initData || "";

  let session = { authenticated: false, mode: "", user_id: 0, username: "", is_admin: false, can_upload: false };
  let currentReport = null;
  let currentSources = [];
  let ocrWorker = null;
  let autoBackfillStop = false;

  const $ = id => document.getElementById(id);
  const authBadge = $("authBadge");
  const passcodeCard = $("passcodeCard");
  const passEl = $("passcode");

  function authHeaders(extra = {}) {
    const h = { ...extra };
    if (tgInitData) h["X-Telegram-Init-Data"] = tgInitData;
    else if (passEl.value.trim()) h["X-Admin-Passcode"] = passEl.value.trim();
    return h;
  }

  function batchKey() {
    return `bank_audit_batch_v1_${session.user_id || "desktop"}`;
  }
  function loadBatch() {
    try { return JSON.parse(localStorage.getItem(batchKey()) || "[]"); } catch { return []; }
  }
  function saveBatch(arr) {
    localStorage.setItem(batchKey(), JSON.stringify(arr));
    $("batchCount").textContent = String(arr.length);
    renderBatch();
  }

  // Tab switching
  document.querySelectorAll(".tab").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
      btn.classList.add("active");
      const name = btn.dataset.tab;
      ["analyzer", "batch", "library"].forEach(p => {
        $(`pane-${p}`).classList.toggle("hidden", p !== name);
      });
      if (name === "library" && session.authenticated) loadDocs();
      if (name === "batch") renderBatch();
    });
  });

  function applySessionUI(data) {
    session = { ...data, authenticated: true };
    const role = data.is_admin ? "Admin" : (data.can_upload ? "Uploader" : "Auditor");
    authBadge.textContent = data.mode === "telegram" ? `@${data.username} · ${role}` : `Desktop · ${role}`;
    authBadge.classList.add("ok");
    passcodeCard.classList.add("hidden");

    document.querySelectorAll(".admin-only").forEach(el => el.classList.toggle("hidden", !data.is_admin));
    document.querySelectorAll(".tg-only").forEach(el => el.classList.toggle("hidden", data.mode !== "telegram"));
    $("uploaderCard").classList.toggle("hidden", !data.can_upload);
    updateVectorStats(data.vector_stats);
    $("batchCount").textContent = String(loadBatch().length);
  }

  function updateVectorStats(vs) {
    if (!vs) return;
    const total = vs.total_chunks || 0;
    const vec = vs.vectorized_chunks || 0;
    const pct = total ? Math.round((vec / total) * 100) : 0;
    $("vectorText").textContent = `${vec} / ${total} chunks indexed (${pct}%)`;
    $("vecBar").style.width = `${pct}%`;
  }

  async function initAuth() {
    if (!tgInitData) {
      authBadge.textContent = "Locked";
      passcodeCard.classList.remove("hidden");
      return;
    }
    try {
      const resp = await fetch("/api/me", { headers: authHeaders() });
      const data = await resp.json();
      if (!resp.ok) {
        authBadge.textContent = data.error || "Access Denied";
        return;
      }
      applySessionUI(data);
      loadDocs();
    } catch (e) {
      authBadge.textContent = "Connection Error";
    }
  }

  $("btnUnlock").addEventListener("click", async () => {
    if (!passEl.value.trim()) return;
    const resp = await fetch("/api/me", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) { alert(data.error || "Invalid Passcode"); return; }
    applySessionUI(data);
    loadDocs();
  });

  // -------- TAB 1: ANALYZER --------
  const SECTION_LABELS = [
    ["condition", "1. Condition"],
    ["criteria", "2. Criteria"],
    ["root_cause", "3. Root Cause"],
    ["risk_type", "4. Risk Type"],
    ["risk_severity", "5. Risk / Severity Level"],
    ["control_gap", "6. Control Gap Classification"],
    ["potential_impact", "7. Potential Impact / Exposure"],
    ["recommendation", "8. Recommendation & Action Plan"],
    ["verification_evidence", "9. Verification Evidence for Closure"],
  ];

  async function runAnalysis(findingText, allowClarification = true) {
    const txt = (findingText || "").trim();
    if (!txt) return;
    if (!session.authenticated) { alert("Unlock the portal first."); return; }

    const status = $("analyzeStatus");
    status.textContent = "🔎 Searching bank manuals & generating grounded analysis...";
    status.classList.remove("hidden");
    $("btnAnalyze").disabled = true;
    $("clarifyBox").classList.add("hidden");
    $("memoCard").classList.add("hidden");

    try {
      const resp = await fetch("/api/analyze", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          finding: txt,
          allow_clarification: allowClarification,
          deep_dive: $("chkDeepDive").checked,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        status.textContent = "❌ " + (data.error || resp.status);
        return;
      }
      status.classList.add("hidden");

      if (data.type === "clarification") {
        $("clarifyQuestion").textContent = data.question;
        const box = $("clarifyChoices");
        box.innerHTML = "";
        data.choices.forEach(c => {
          const b = document.createElement("button");
          b.className = "choice-btn";
          b.textContent = `▸ ${c}`;
          b.addEventListener("click", () => runAnalysis(`${data.original_finding} (Context: ${c})`, false));
          box.appendChild(b);
        });
        const allBtn = document.createElement("button");
        allBtn.className = "choice-btn";
        allBtn.textContent = "🔍 Analyze All / General";
        allBtn.addEventListener("click", () => runAnalysis(data.original_finding, false));
        box.appendChild(allBtn);
        $("clarifyBox").classList.remove("hidden");
        return;
      }

      currentReport = data.report;
      currentSources = data.sources || [];
      renderReport(currentReport, currentSources);
    } catch (e) {
      status.textContent = "❌ Error: " + e.message;
    } finally {
      $("btnAnalyze").disabled = false;
    }
  }

  function renderReport(rep, sources) {
    const container = $("reportSections");
    container.innerHTML = "";
    SECTION_LABELS.forEach(([key, label]) => {
      const blk = document.createElement("div");
      blk.className = "sec-block";
      const t = document.createElement("div");
      t.className = "sec-title";
      t.textContent = label;
      const b = document.createElement("div");
      b.className = "sec-body";
      b.textContent = rep[key] || "";
      blk.appendChild(t);
      blk.appendChild(b);
      container.appendChild(blk);
    });

    $("sourcesCount").textContent = String(sources.length);
    const sList = $("sourcesList");
    sList.innerHTML = "";
    sources.forEach(s => {
      const d = document.createElement("div");
      d.className = "cite-card";
      d.innerHTML = `<b>${escapeHtml(s.doc_title)}</b> · p.${s.page_number} · <span style="color:var(--hint)">${escapeHtml(s.section_heading)} (score ${s.score})</span><div style="margin-top:4px;white-space:pre-wrap;">${escapeHtml(s.excerpt)}</div>`;
      sList.appendChild(d);
    });
    $("sourcesDetails").classList.toggle("hidden", sources.length === 0);
    $("reportCard").classList.remove("hidden");
  }

  $("btnAnalyze").addEventListener("click", () => runAnalysis($("findingInput").value, true));

  $("btnSaveBatch").addEventListener("click", () => {
    if (!currentReport) return;
    const arr = loadBatch();
    if (!arr.some(r => r.condition === currentReport.condition && r.criteria === currentReport.criteria)) {
      arr.push(currentReport);
      saveBatch(arr);
      $("btnSaveBatch").textContent = `✅ Saved (${arr.length})`;
      setTimeout(() => { $("btnSaveBatch").textContent = "➕ Save to Batch"; }, 1400);
    }
  });

  $("btnDraftMemo").addEventListener("click", async () => {
    if (!currentReport) return;
    $("btnDraftMemo").disabled = true;
    try {
      const resp = await fetch("/api/memo", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ report: currentReport }),
      });
      const data = await resp.json();
      if (resp.ok) {
        $("memoBody").textContent = data.memo;
        $("memoCard").classList.remove("hidden");
      } else {
        alert(data.error || "Memo failed");
      }
    } finally {
      $("btnDraftMemo").disabled = false;
    }
  });

  $("btnCopyMemo").addEventListener("click", () => {
    navigator.clipboard?.writeText($("memoBody").textContent);
    $("btnCopyMemo").textContent = "Copied!";
    setTimeout(() => { $("btnCopyMemo").textContent = "Copy"; }, 1200);
  });

  async function doExport(reports, format, sendToChat) {
    if (!reports.length) { alert("No findings to export."); return; }
    const resp = await fetch("/api/export", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ format, reports, send_to_chat: sendToChat }),
    });
    if (sendToChat) {
      const data = await resp.json();
      if (!resp.ok) alert(data.error || "Failed to send to chat");
      else if (tg?.showAlert) tg.showAlert(`Sent ${data.filename} to your Telegram chat!`);
      else alert(`Sent ${data.filename} to your Telegram chat!`);
      return;
    }
    if (!resp.ok) {
      const data = await resp.json().catch(() => ({}));
      alert(data.error || "Export failed");
      return;
    }
    const blob = await resp.blob();
    const disp = resp.headers.get("Content-Disposition") || "";
    const m = disp.match(/filename="([^"]+)"/);
    const fname = m ? m[1] : `Audit_Export.${format}`;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  $("btnSingleDocx").addEventListener("click", () => currentReport && doExport([currentReport], "docx", false));
  $("btnSingleXlsx").addEventListener("click", () => currentReport && doExport([currentReport], "xlsx", false));
  $("btnSendSingleDocx").addEventListener("click", () => currentReport && doExport([currentReport], "docx", true));
  $("btnSendSingleXlsx").addEventListener("click", () => currentReport && doExport([currentReport], "xlsx", true));

  // -------- TAB 2: BATCH TRACKER --------
  function renderBatch() {
    const arr = loadBatch();
    const box = $("batchList");
    if (!arr.length) {
      box.innerHTML = 'No findings saved yet. Analyze a finding and tap "➕ Save to Batch".';
      return;
    }
    box.innerHTML = "";
    arr.forEach((r, idx) => {
      const item = document.createElement("div");
      item.className = "cite-card";
      item.innerHTML = `
        <div class="row" style="justify-content:space-between;">
          <b>#${idx + 1} · ${escapeHtml((r.risk_severity || "").split("—")[0].trim())} · ${escapeHtml(r.risk_type || "")}</b>
          <button class="del" data-idx="${idx}">Remove</button>
        </div>
        <div style="margin-top:5px;"><b>Condition:</b> ${escapeHtml((r.condition || "").slice(0, 220))}</div>
        <div style="margin-top:3px;color:var(--hint);"><b>Criteria:</b> ${escapeHtml((r.criteria || "").slice(0, 180))}</div>
      `;
      item.querySelector("button.del").addEventListener("click", () => {
        const next = loadBatch();
        next.splice(idx, 1);
        saveBatch(next);
      });
      box.appendChild(item);
    });
  }

  $("btnClearBatch").addEventListener("click", () => saveBatch([]));
  $("btnBatchDocx").addEventListener("click", () => doExport(loadBatch(), "docx", false));
  $("btnBatchXlsx").addEventListener("click", () => doExport(loadBatch(), "xlsx", false));
  $("btnSendBatchDocx").addEventListener("click", () => doExport(loadBatch(), "docx", true));
  $("btnSendBatchXlsx").addEventListener("click", () => doExport(loadBatch(), "xlsx", true));

  // -------- TAB 3: BROWSER OCR UPLOADER & LIBRARY --------
  function log(msg) {
    const box = $("logBox");
    box.textContent += `\n${msg}`;
    box.scrollTop = box.scrollHeight;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
  }

  async function ensureOcrWorker() {
    if (!ocrWorker) {
      log("Loading English OCR engine (one-time ~10 MB)...");
      ocrWorker = await Tesseract.createWorker("eng");
    }
    return ocrWorker;
  }

  async function sha256Hex(buf) {
    const hashBuf = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(hashBuf)).map(b => b.toString(16).padStart(2, "0")).join("");
  }

  function extractLinesFromTextContent(content) {
    const lines = [];
    let current = "";
    let lastY = null;
    for (const item of content.items) {
      const str = item.str || "";
      const y = item.transform ? item.transform[5] : null;
      if (lastY !== null && y !== null && Math.abs(y - lastY) > 4) {
        if (current.trim()) lines.push(current.trim());
        current = str;
      } else {
        current += (current && str && !current.endsWith(" ") ? " " : "") + str;
      }
      if (item.hasEOL) {
        if (current.trim()) lines.push(current.trim());
        current = "";
        lastY = null;
      } else {
        lastY = y;
      }
    }
    if (current.trim()) lines.push(current.trim());
    return lines.join("\n");
  }

  async function processSinglePdf(file) {
    if (!session.authenticated || !session.can_upload) {
      alert("Upload permission required.");
      return;
    }
    if (tg?.enableClosingConfirmation) tg.enableClosingConfirmation();
    try {
      const buf = await file.arrayBuffer();
      const fileHash = await sha256Hex(buf);
      const pdf = await pdfjsLib.getDocument({ data: new Uint8Array(buf) }).promise;
      const meta = await pdf.getMetadata().catch(() => ({}));
      const metaTitle = (meta?.info?.Title || "").trim();
      const total = pdf.numPages;
      if (total > 50 && window.innerWidth < 650) {
        log(`⚠️ Large PDF (${total}p) on mobile: keep screen awake until done.`);
      }
      const pages = [];
      let ocrUsedCount = 0;
      log(`Opened ${file.name} (${total} pages)`);

      for (let i = 1; i <= total; i++) {
        $("progBar").style.width = `${Math.round((i / total) * 100)}%`;
        $("progText").textContent = `${file.name}: Page ${i} / ${total}...`;
        const page = await pdf.getPage(i);
        const textContent = await page.getTextContent();
        let text = extractLinesFromTextContent(textContent);

        if (text.replace(/\s+/g, "").length < 40) {
          const viewport = page.getViewport({ scale: 1.8 });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          const ctx = canvas.getContext("2d");
          await page.render({ canvasContext: ctx, viewport }).promise;
          const worker = await ensureOcrWorker();
          const res = await worker.recognize(canvas);
          text = (res.data?.text || "").trim();
          ocrUsedCount++;
          canvas.width = 0; canvas.height = 0;
        }
        pages.push(text);
      }

      $("progText").textContent = `${file.name}: Uploading encrypted text chunks...`;
      const resp = await fetch("/api/ingest-pages", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          filename: file.name,
          custom_title: $("customTitle").value.trim(),
          meta_title: metaTitle,
          file_hash: fileHash,
          pages,
          ocr_pages: ocrUsedCount > 0 ? Array.from({ length: total }, (_, idx) => idx + 1) : [],
        }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      log(`✅ Indexed ${data.doc_title} (${data.total_pages}p, ${data.chunk_count} chunks)`);
      $("progText").textContent = `Done: ${data.filename}`;
      await loadDocs();
    } finally {
      if (tg?.disableClosingConfirmation) tg.disableClosingConfirmation();
    }
  }

  async function handleFiles(fileList) {
    const files = Array.from(fileList || []).filter(f => f.name.toLowerCase().endsWith(".pdf"));
    if (!files.length) return;
    for (const file of files) {
      try { await processSinglePdf(file); }
      catch (err) { log(`❌ Error on ${file.name}: ${err.message}`); }
    }
  }

  async function loadDocs() {
    const resp = await fetch("/api/docs", { headers: authHeaders() });
    const data = await resp.json();
    if (!resp.ok) { $("docsArea").textContent = data.error || "Failed to load docs."; return; }
    updateVectorStats(data.vector_stats);
    const docs = data.documents || [];
    if (!docs.length) { $("docsArea").textContent = "No documents indexed yet."; return; }

    let html = `<table><thead><tr><th>Official Title &amp; Ref</th><th>Pages</th><th>Chunks</th>${session.is_admin ? "<th>Actions</th>" : ""}</tr></thead><tbody>`;
    for (const d of docs) {
      html += `<tr>
        <td><b>${escapeHtml(d.doc_title)}</b><br><span style="color:var(--hint);font-size:11.5px;">${escapeHtml(d.filename)}</span></td>
        <td>${d.total_pages}</td>
        <td>${d.chunk_count}</td>
        ${session.is_admin ? `<td>
          <button class="sm sec ren" data-fn="${encodeURIComponent(d.filename)}" data-title="${encodeURIComponent(d.doc_title)}">Rename</button>
          <button class="del" data-fn="${encodeURIComponent(d.filename)}">Del</button>
        </td>` : ""}
      </tr>`;
    }
    html += `</tbody></table>`;
    $("docsArea").innerHTML = html;

    if (session.is_admin) {
      $("docsArea").querySelectorAll("button.ren").forEach(btn => {
        btn.addEventListener("click", async () => {
          const fn = decodeURIComponent(btn.dataset.fn);
          const cur = decodeURIComponent(btn.dataset.title);
          const next = prompt(`Official Procedure / Directive Name for ${fn}:`, cur);
          if (!next || !next.trim()) return;
          await fetch("/api/docs", {
            method: "PATCH",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ filename: fn, doc_title: next.trim() }),
          });
          await loadDocs();
        });
      });
      $("docsArea").querySelectorAll("button.del").forEach(btn => {
        btn.addEventListener("click", async () => {
          const fn = decodeURIComponent(btn.dataset.fn);
          if (!confirm(`Delete ${fn}?`)) return;
          await fetch(`/api/docs?filename=${encodeURIComponent(fn)}`, { method: "DELETE", headers: authHeaders() });
          await loadDocs();
        });
      });
    }
  }

  async function runBackfillStep() {
    const resp = await fetch("/api/backfill-vectors", { method: "POST", headers: authHeaders() });
    const data = await resp.json();
    if (data.vector_stats) updateVectorStats(data.vector_stats);
    log(`⚡ Vector index: updated=${data.updated || 0}, remaining=${data.remaining ?? "?"}, status=${data.status}${data.error ? " | " + data.error : ""}`);
    return data;
  }

  $("btnBackfillStep").addEventListener("click", async () => {
    $("btnBackfillStep").disabled = true;
    try { await runBackfillStep(); } finally { $("btnBackfillStep").disabled = false; }
  });

  $("btnBackfillAuto").addEventListener("click", async () => {
    if ($("btnBackfillAuto").dataset.running === "1") {
      autoBackfillStop = true;
      return;
    }
    autoBackfillStop = false;
    $("btnBackfillAuto").dataset.running = "1";
    $("btnBackfillAuto").textContent = "⏹ Stop";
    try {
      while (!autoBackfillStop) {
        const res = await runBackfillStep();
        if (!res.remaining || res.status === "complete" || res.status === "error") break;
        const waitMs = res.status === "quota_paused" ? 63000 : 14000;
        log(`Waiting ${Math.round(waitMs / 1000)}s for Gemini free-tier window...`);
        await new Promise(r => setTimeout(r, waitMs));
      }
    } finally {
      $("btnBackfillAuto").dataset.running = "0";
      $("btnBackfillAuto").textContent = "▶ Auto-Index All";
    }
  });

  $("btnRefreshDocs").addEventListener("click", loadDocs);
  $("dropZone").addEventListener("click", () => $("fileInput").click());
  $("fileInput").addEventListener("change", () => handleFiles($("fileInput").files));
  $("dropZone").addEventListener("dragover", e => { e.preventDefault(); $("dropZone").classList.add("drag"); });
  $("dropZone").addEventListener("dragleave", () => $("dropZone").classList.remove("drag"));
  $("dropZone").addEventListener("drop", e => {
    e.preventDefault();
    $("dropZone").classList.remove("drag");
    handleFiles(e.dataTransfer.files);
  });

  initAuth();
</script>
</body>
</html>
"""
