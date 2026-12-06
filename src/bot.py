"""Telegram Bot handlers for the Bank Internal Audit Assistant."""

from __future__ import annotations

import asyncio
import hashlib
import html
import io
import logging
import re
import signal
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import tornado.web
from tornado.httpserver import HTTPServer as TornadoHTTPServer
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputFile,
    MenuButtonCommands,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.ext._utils.webhookhandler import TelegramHandler

from .audit_engine import AuditEngine, AuditReport, ClarificationRequest
from .config import Settings
from .exporter import (
    export_issue_tracker_xlsx,
    export_management_report_docx,
    export_master_audit_xlsx,
    export_working_paper_docx,
    reports_to_structured_findings,
)
from .pdf_processor import PdfOcrEngine
from .audit_repository import Actor, AuditRepository, scope_label, scope_of
from .redaction import PiiRedactor
from .security import (
    ROLE_BY_CODE,
    SUPPORTED_DOC_EXTENSIONS,
    AccessController,
    normalize_role_code,
    parse_user_scope,
    sanitize_doc_filename,
    sanitize_pdf_filename,
    secure_delete_file,
)
from .vector_store import KnowledgeBaseStore
from .web_portal import build_web_handlers

ACCESS_DENIED_MSG = (
    "⛔ <b>Access Denied.</b>\n"
    "Your Telegram User ID is not authorized to access this Internal Audit Assistant.\n"
    "Please contact the Bank Internal Audit Administrator."
)

MAX_TELEGRAM_CHARS = 4000


def split_telegram_message(text: str, limit: int = MAX_TELEGRAM_CHARS) -> list[str]:
    """Split long messages cleanly on double-newlines or newlines within Telegram limits."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 3:
            cut = remaining.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def _start_health_server(port: int, logger: logging.Logger) -> None:
    if port <= 0:
        return

    class _HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Health check server listening on 0.0.0.0:%d", port)


def _export_keyboard(basket_count: int = 0) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("📄 Working Paper (.docx)", callback_data="export_docx"),
            InlineKeyboardButton("📊 Master Workbook (.xlsx)", callback_data="export_xlsx"),
        ],
        [
            InlineKeyboardButton("📑 Mgmt Report (.docx)", callback_data="export_mgmt"),
            InlineKeyboardButton("✉️ Management Memo", callback_data="audit_memo"),
        ],
        [
            InlineKeyboardButton("🔎 Deep-Dive All Books", callback_data="audit_deep"),
            InlineKeyboardButton(
                f"➕ Add to Batch ({basket_count})",
                callback_data="batch_add",
            ),
        ],
    ]
    if basket_count >= 1:
        rows.append(
            [
                InlineKeyboardButton(f"📦 Batch WP ({basket_count})", callback_data="batch_docx"),
                InlineKeyboardButton(f"📊 Master .xlsx ({basket_count})", callback_data="batch_xlsx"),
                InlineKeyboardButton(f"📑 Mgmt Rpt ({basket_count})", callback_data="batch_mgmt"),
                InlineKeyboardButton("🗑️", callback_data="batch_clear"),
            ]
        )
    return InlineKeyboardMarkup(rows)


def _clarify_keyboard(choices: list[str]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx, label in enumerate(choices):
        rows.append([InlineKeyboardButton(f"▸ {label}", callback_data=f"clarify:{idx}")])
    rows.append(
        [
            InlineKeyboardButton("🔍 Analyze All / General", callback_data="clarify:all"),
            InlineKeyboardButton("✖️ Cancel", callback_data="clarify:cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


class AuditTelegramBot:
    """Encapsulates Telegram bot commands, confidential PDF ingestion, RBAC, and exports."""

    def __init__(
        self,
        settings: Settings,
        access: AccessController,
        store: KnowledgeBaseStore,
        engine: AuditEngine,
        logger: logging.Logger,
        ocr_engine: PdfOcrEngine | None = None,
        audit_repo: "AuditRepository | None" = None,
    ) -> None:
        self.settings = settings
        self.access = access
        self.store = store
        self.engine = engine
        self.logger = logger
        self.ocr_engine = ocr_engine
        self.audit_repo = audit_repo
        self._last_reports: dict[int, AuditReport] = {}
        self._last_findings: dict[int, str] = {}
        self._audit_baskets: dict[int, list[AuditReport]] = {}
        self._message_reports: dict[int, AuditReport] = {}
        self._pending_clarifications: dict[int, dict[str, object]] = {}
        self._active_uploads: dict[str, str] = {}
        self._bg_tasks: set[asyncio.Task] = set()
        self._backfill_running: bool = False
        self._pending_redactors: dict[int, "PiiRedactor"] = {}

    def _get_basket(self, user_id: int) -> list[AuditReport]:
        if user_id in self._audit_baskets:
            return self._audit_baskets[user_id]
        if user_id >= 0:
            try:
                saved = self.store.get_user_batch(user_id)
                if saved:
                    items = [AuditReport.from_dict(x) for x in saved if isinstance(x, dict)]
                    if items:
                        self._audit_baskets[user_id] = items
                        return items
            except Exception:
                pass
        return []

    def _save_basket(self, user_id: int, items: list[AuditReport]) -> None:
        if items:
            self._audit_baskets[user_id] = items
        else:
            self._audit_baskets.pop(user_id, None)
        if user_id >= 0:
            try:
                self.store.save_user_batch(user_id, [r.to_dict() for r in items])
            except Exception as exc:
                self.logger.warning("Failed persisting user batch for %s: %s", user_id, exc)

    def _get_last_report(self, user_id: int) -> AuditReport | None:
        if user_id in self._last_reports:
            return self._last_reports[user_id]
        if user_id >= 0:
            try:
                hist = self.store.get_user_history(user_id)
                if hist:
                    rep = AuditReport.from_dict(hist[0])
                    self._last_reports[user_id] = rep
                    return rep
            except Exception:
                pass
        return None

    def _save_last_report(self, user_id: int, report: AuditReport, finding_text: str = "") -> None:
        self._last_reports[user_id] = report
        if finding_text:
            self._last_findings[user_id] = finding_text
        if user_id >= 0:
            try:
                self.store.append_user_history(user_id, report.to_dict())
            except Exception as exc:
                self.logger.warning("Failed persisting finding history for %s: %s", user_id, exc)

    @staticmethod
    def _rehydrate_report(report: "AuditReport | None", redactor: "PiiRedactor | None") -> "AuditReport | None":
        """Restore real customer identifiers inside a model-generated report (local only)."""
        if report is None or redactor is None or not redactor.token_count:
            return report
        try:
            for name in (
                "condition", "criteria", "root_cause", "risk_type", "risk_severity",
                "control_gap", "potential_impact", "recommendation", "verification_evidence",
                "annex_title", "finding_title", "action_owner", "mgmt_response",
            ):
                value = getattr(report, name, "")
                if isinstance(value, str) and value:
                    setattr(report, name, redactor.rehydrate(value))
            report.annex_rows = [
                [redactor.rehydrate(str(cell)) if isinstance(cell, str) else cell for cell in row]
                for row in (report.annex_rows or [])
            ]
        except Exception:  # re-hydration must never break analysis
            return report
        return report

    def _log_persistent(self, update: Update, action: str, detail: str = "", status: str = "OK") -> None:
        user = update.effective_user
        uid = user.id if user else 0
        uname = (user.username or user.first_name or f"user_{uid}") if user else "unknown"
        role_info = self.access.get_user_role_info(uid)
        try:
            self.store.append_audit_log(uid, uname, str(role_info.get("role") or "auditor"), action, detail, status=status)
        except Exception:
            pass

    def _report_keyboard(self, user_id: int) -> InlineKeyboardMarkup:
        return _export_keyboard(len(self._get_basket(user_id)))

    def _mini_app_markup(self) -> InlineKeyboardMarkup | None:
        base = (self.settings.webhook_url or "").strip().rstrip("/")
        if not base.startswith("https://"):
            return None
        return InlineKeyboardMarkup(
            [[InlineKeyboardButton("🌐 Open Audit Mini App", web_app=WebAppInfo(url=f"{base}/mini-app"))]]
        )

    async def _reply_chunks(
        self,
        update: Update,
        html_text: str,
        reply_markup: InlineKeyboardMarkup | None = None,
        track_report: AuditReport | None = None,
    ) -> None:
        if not update.effective_message:
            return
        chunks = split_telegram_message(html_text)
        for idx, chunk in enumerate(chunks):
            is_last = idx == len(chunks) - 1
            markup = reply_markup if is_last else None
            sent_msg = None
            try:
                sent_msg = await update.effective_message.reply_text(
                    chunk,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=markup,
                )
            except BadRequest as exc:
                self.logger.warning("HTML parse fallback in _reply_chunks (%s)", exc)
                plain = html.unescape(re.sub(r"</?(?:b|i|code|pre|u|s|a)(?:\s[^>]*)?>", "", chunk))
                sent_msg = await update.effective_message.reply_text(
                    plain,
                    disable_web_page_preview=True,
                    reply_markup=markup,
                )
            if is_last and track_report is not None and sent_msg is not None and hasattr(sent_msg, "message_id"):
                self._message_reports[sent_msg.message_id] = track_report
                if len(self._message_reports) > 500:
                    oldest_key = next(iter(self._message_reports))
                    self._message_reports.pop(oldest_key, None)

    async def _require_auth(
        self,
        update: Update,
        action: str,
        admin: bool = False,
        uploader: bool = False,
    ) -> bool:
        user = update.effective_user
        user_id = user.id if user else None
        username = user.username if user else None
        if self.access.check_and_log(
            user_id,
            username,
            action,
            require_admin=admin,
            require_uploader=uploader,
        ):
            return True

        if update.effective_message:
            if admin and self.access.is_authorized(user_id):
                await update.effective_message.reply_text(
                    "🔒 <b>Admin Privilege Required.</b>\n"
                    "Only designated Audit Administrators can delete documents or run /reload.",
                    parse_mode=ParseMode.HTML,
                )
            elif uploader and self.access.is_authorized(user_id):
                await update.effective_message.reply_text(
                    "🔒 <b>Upload Permission Required.</b>\n"
                    "Your ID is authorized for audit queries, but PDF uploads require Admin or Uploader permission.",
                    parse_mode=ParseMode.HTML,
                )
            else:
                id_hint = (
                    f"\n\nYour Telegram ID: <code>{user_id}</code> "
                    "(Share this ID with your Internal Audit Administrator to request access.)"
                    if user_id
                    else ""
                )
                await update.effective_message.reply_text(
                    ACCESS_DENIED_MSG + id_hint,
                    parse_mode=ParseMode.HTML,
                )
        return False

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/start"):
            return

        user = update.effective_user
        uid = user.id if user else None
        is_admin = self.access.is_admin(uid)
        can_up = self.access.can_upload(uid)
        docs = await asyncio.to_thread(self.store.list_documents)

        upload_line = (
            "\n• Send any <code>.pdf</code> (including scanned image PDFs) to confidentially index it"
            if can_up
            else ""
        )
        admin_lines = (
            "\n• /list_docs — (Admin) View indexed policy titles &amp; page counts\n"
            "• /users — (Admin) List authorized audit users &amp; admins\n"
            "• /add_user &lt;id&gt; [auditor|admin] [name] — (Admin) Add/promote user or admin\n"
            "• /remove_user &lt;id&gt; — (Admin) Revoke user/admin access\n"
            "• /reload — (Admin) Sync PDFs in server folder\n"
            "• /delete_doc &lt;filename.pdf&gt; — (Admin) Remove an indexed document"
            if is_admin
            else ""
        )

        msg = (
            "🏦 <b>Bank Internal Audit Assistant</b>\n\n"
            f"Knowledge Base loaded: <b>{len(docs)}</b> confidential document(s).\n\n"
            "<b>How to use:</b>\n"
            "Send an audit observation or branch/department case in English, and I will analyze it strictly "
            "against your uploaded policies, SOPs, and directives:\n"
            "1. Condition\n2. Criteria\n3. Root Cause\n4. Risk Type\n"
            "5. Risk / Severity Level\n6. Control Gap Classification\n"
            "7. Potential Impact / Exposure\n8. Recommendation &amp; Action Plan\n"
            "9. Verification Evidence for Closure\n"
            "+ Dynamic Structured <b>Annex Schedules</b> (Dr/Cr, Suspense Aging, Cash Excess)\n\n"
            "After each analysis, tap the buttons below the report to export a formatted "
            "<b>Word Working Paper (.docx)</b> or <b>Excel Issue Tracker (.xlsx)</b>.\n\n"
            "<b>Commands:</b>\n"
            "• /portal — Open the Audit Mini App (Analyzer, Annexes &amp; Batch Tracker)\n"
            "• /search &lt;keywords&gt; — Look up policy citations &amp; pages\n"
            "• /export_docx — Export your latest finding as a Word Working Paper\n"
            "• /export_xlsx — Export your latest finding as an Excel Issue Tracker\n"
            "• /help — Usage guide &amp; confidentiality details"
            f"{upload_line}"
            f"{admin_lines}"
        )
        await self._reply_chunks(update, msg, reply_markup=self._mini_app_markup())

    async def cmd_portal(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/portal"):
            return
        markup = self._mini_app_markup()
        if markup is None:
            await self._reply_chunks(
                update,
                "🌐 <b>Audit Mini App</b> requires an HTTPS <code>WEBHOOK_URL</code> (active automatically on Render).",
            )
            return
        uid = update.effective_user.id if update.effective_user else None
        is_admin = self.access.is_admin(uid)
        admin_portal_lines = (
            "\n• <b>📚 Upload &amp; Library</b> — (Admin) Confidential browser-side OCR PDF upload &amp; doc management\n"
            "• <b>🛡️ Users &amp; Access</b> — (Admin) Add or manage Audit Users &amp; Additional Admins"
            if is_admin
            else ""
        )
        await self._reply_chunks(
            update,
            "🌐 <b>Bank Internal Audit Mini App</b>\n\n"
            "Tap below to open the unified in-Telegram workspace:\n"
            "• <b>🔍 Audit Analyzer</b> — Analyze findings &amp; inspect page citations\n"
            "• <b>📑 Annex Schedules</b> — Structured Dr/Cr, Suspense Aging &amp; Cash Excess tables\n"
            "• <b>📦 Batch Tracker</b> — Combine findings into .docx / .xlsx exports"
            f"{admin_portal_lines}",
            reply_markup=markup,
        )

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/help"):
            return

        msg = (
            "📘 <b>Internal Audit Assistant — Guide</b>\n\n"
            "<b>1. Submitting a Finding</b>\n"
            "Describe your observation in English (roles, amounts, control behavior). "
            "Avoid pasting customer PII (names, full account numbers, national IDs).\n\n"
            "<b>2. Scanned Image PDFs &amp; Confidentiality</b>\n"
            "• Scanned PDFs are automatically OCR'd in English during upload (typically ~3–6s per page).\n"
            "• Uploaded raw PDF files are purged from the server immediately after indexing—nobody can download or view the original PDF files through the bot.\n\n"
            "<b>3. Working Paper Export</b>\n"
            "Tap the inline buttons under any finding or send /export_docx or /export_xlsx.\n\n"
            "<b>4. Commands</b>\n"
            "• /list_docs — Show indexed document titles (and any active OCR uploads)\n"
            "• /search &lt;keywords&gt; — Quick citation lookup\n"
            "• /export_docx | /export_xlsx — Export latest audit finding\n"
            "• /reload | /delete_doc &lt;filename&gt; — (Admin only)"
        )
        await self._reply_chunks(update, msg, reply_markup=self._mini_app_markup())

    async def cmd_list_docs(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/list_docs", admin=True):
            return

        docs = await asyncio.to_thread(self.store.list_documents)
        parts: list[str] = []

        if self._active_uploads:
            active_lines = ["⏳ <b>Currently Processing (OCR / Indexing):</b>"]
            for fname, status in list(self._active_uploads.items()):
                active_lines.append(f"• <code>{html.escape(fname)}</code> — {html.escape(status)}")
            parts.append("\n".join(active_lines))

        if not docs:
            if not parts:
                await self._reply_chunks(
                    update,
                    "📂 <b>Knowledge Base is currently empty.</b>\n"
                    "Authorized personnel or Admins can upload a policy/directive PDF directly in this chat.",
                )
                return
            parts.append("📂 <i>No completed documents indexed yet.</i>")
            await self._reply_chunks(update, "\n\n".join(parts))
            return

        lines = [f"📚 <b>Indexed Audit Knowledge Base ({len(docs)} documents):</b>\n"]
        for i, d in enumerate(docs, start=1):
            warn = ""
            if d.ocr_warning_pages:
                warn = f"\n   ⚠️ Low text on page(s): {', '.join(map(str, d.ocr_warning_pages[:5]))}"
            lines.append(
                f"<b>{i}. {html.escape(d.doc_title)}</b>\n"
                f"   Ref: <code>{html.escape(d.filename)}</code> | Pages: {d.total_pages} | "
                f"Chunks: {d.chunk_count} | Indexed: {html.escape(d.indexed_at)}"
                f"{warn}"
            )
        lines.append("\n<i>🔒 Original PDF files are confidential and cannot be viewed or downloaded.</i>")
        parts.append("\n\n".join(lines))
        await self._reply_chunks(update, "\n\n".join(parts))

    async def _safe_typing(self, update: Update) -> None:
        if not update.effective_chat:
            return
        try:
            await update.effective_chat.send_action(ChatAction.TYPING)
        except Exception as exc:
            self.logger.warning("Non-fatal typing indicator error: %s", exc)

    async def cmd_search(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/search"):
            return
        if not update.effective_message:
            return

        query = " ".join(context.args).strip()
        if not query:
            await update.effective_message.reply_text(
                "Usage: <code>/search teller cash limit</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        await self._safe_typing(update)
        hits = await asyncio.to_thread(
            self.store.search,
            query,
            min(4, self.settings.top_k_chunks),
            self.settings.min_relevance_score,
        )
        if not hits:
            await update.effective_message.reply_text(
                "🔍 Policy reference not found in uploaded documents for that query."
            )
            return

        blocks = [f"🔍 <b>Matching Policy Citations for:</b> <i>{html.escape(query)}</i>\n"]
        for i, h in enumerate(hits, start=1):
            excerpt = h.content[:350] + ("..." if len(h.content) > 350 else "")
            blocks.append(
                f"<b>[{i}] {html.escape(h.doc_title)}</b>\n"
                f"Section: <i>{html.escape(h.section_heading)}</i> | Page: <b>{h.page_number}</b>\n"
                f"<pre>{html.escape(excerpt)}</pre>"
            )
        await self._reply_chunks(update, "\n\n".join(blocks))

    async def cmd_reload(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/reload", admin=True):
            return
        if not update.effective_message:
            return

        status_msg = await update.effective_message.reply_text("⏳ Syncing PDFs in knowledge_base/ ...")
        report = await asyncio.to_thread(
            self.store.sync_directory,
            self.settings.knowledge_base_dir,
            self.settings.chunk_size_chars,
            self.settings.chunk_overlap_chars,
            False,
            self.ocr_engine,
        )
        summary = (
            "🔄 <b>Knowledge Base Sync Complete</b>\n"
            f"• Added: {len(report.added)}\n"
            f"• Updated: {len(report.updated)}\n"
            f"• Unchanged (skipped): {len(report.skipped)}\n"
            f"• Removed: {len(report.removed)}"
        )
        if report.warnings:
            warn_text = "\n".join(f"⚠️ {html.escape(w)}" for w in report.warnings[:5])
            summary += f"\n\n<b>Warnings:</b>\n{warn_text}"
        await status_msg.edit_text(summary, parse_mode=ParseMode.HTML)

    async def cmd_delete_doc(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/delete_doc", admin=True):
            return
        if not update.effective_message:
            return

        if not context.args:
            await update.effective_message.reply_text(
                "Usage: <code>/delete_doc filename.pdf</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        safe_name = sanitize_pdf_filename(" ".join(context.args))
        deleted_db = await asyncio.to_thread(self.store.delete_document, safe_name)
        disk_path = (self.settings.knowledge_base_dir / safe_name).resolve()
        deleted_file = False
        if disk_path.parent == self.settings.knowledge_base_dir.resolve() and disk_path.exists():
            secure_delete_file(disk_path)
            deleted_file = True

        if deleted_db or deleted_file:
            await update.effective_message.reply_text(
                f"🗑️ Permanently removed <code>{html.escape(safe_name)}</code> from the knowledge base.",
                parse_mode=ParseMode.HTML,
            )
        else:
            await update.effective_message.reply_text(
                f"Document <code>{html.escape(safe_name)}</code> was not found.",
                parse_mode=ParseMode.HTML,
            )

    async def cmd_rename_doc(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/rename_doc", admin=True):
            return
        if not update.effective_message:
            return

        raw_args = " ".join(context.args).strip()
        if "|" not in raw_args:
            await update.effective_message.reply_text(
                "Usage: <code>/rename_doc filename.pdf | Official Procedure Name (Edition 2)</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        raw_name, new_title = [part.strip() for part in raw_args.split("|", 1)]
        if not raw_name or not new_title:
            await update.effective_message.reply_text(
                "Usage: <code>/rename_doc filename.pdf | Official Procedure Name (Edition 2)</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        safe_name = sanitize_pdf_filename(raw_name)
        renamed = await asyncio.to_thread(self.store.rename_document, safe_name, new_title)
        if renamed:
            await update.effective_message.reply_text(
                f"✏️ Updated official procedure title for <code>{html.escape(safe_name)}</code> to:\n"
                f"<b>{html.escape(new_title)}</b>",
                parse_mode=ParseMode.HTML,
            )
        else:
            await update.effective_message.reply_text(
                f"Document <code>{html.escape(safe_name)}</code> was not found.",
                parse_mode=ParseMode.HTML,
            )

    async def cmd_backfill_vectors(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/backfill_vectors", admin=True):
            return
        if not update.effective_message:
            return
        if not self.store.embedding_client.is_semantic_enabled:
            await update.effective_message.reply_text(
                "⚠️ <code>GEMINI_API_KEY</code> is not configured, so semantic vectors are disabled (lexical BM25+TF-IDF is active).",
                parse_mode=ParseMode.HTML,
            )
            return
        if self._backfill_running:
            await update.effective_message.reply_text(
                "⏳ Semantic vector indexing is already running in the background. You can keep using the bot normally!"
            )
            return

        status_msg = await update.effective_message.reply_text(
            "⚡ Starting background Gemini semantic vector indexing (rate-paced under 100 chunks/min free tier so normal queries keep working)..."
        )
        self._backfill_running = True

        async def _run_backfill() -> None:
            total_updated = 0
            last_edit = 0.0
            try:
                for _round in range(140):
                    res = await asyncio.to_thread(
                        self.store.backfill_missing_embeddings,
                        40,   # 2 batches of 20 per round (~28s)
                        20,   # safe batch size under 100/min limit
                        14.0, # ~85 chunks/min pacing
                    )
                    total_updated += int(res.get("updated", 0))
                    remaining = int(res.get("remaining", 0))
                    status = str(res.get("status", ""))

                    now = time.monotonic()
                    if remaining == 0 or status == "complete":
                        await status_msg.edit_text(
                            f"✅ <b>Semantic Vector Indexing Complete!</b>\n"
                            f"• Newly vectorized chunks: <b>{total_updated}</b>\n"
                            f"• Remaining without vectors: <b>0</b>",
                            parse_mode=ParseMode.HTML,
                        )
                        return

                    if status == "error":
                        k = self.settings.gemini_api_key
                        fp = f"{k[:4]}...{k[-4:]} (len={len(k)})" if len(k) >= 10 else f"len={len(k)}"
                        err_txt = html.escape(str(res.get("error") or "Unknown Gemini embedding error"))
                        await status_msg.edit_text(
                            f"❌ <b>Semantic Vector Indexing Failed</b>\n"
                            f"• Vectorized before error: <b>{total_updated}</b>\n"
                            f"• Remaining: <b>{remaining}</b>\n"
                            f"• Key loaded on server: <code>{html.escape(fp)}</code>\n"
                            f"• Reason: <code>{err_txt}</code>",
                            parse_mode=ParseMode.HTML,
                        )
                        return

                    if status == "quota_paused":
                        wait_s = min(max(float(res.get("retry_after", 35.0)) + 3.0, 20.0), 68.0)
                        err_txt = html.escape(str(res.get("error") or ""))
                        if now - last_edit >= 15.0:
                            last_edit = now
                            try:
                                detail_line = f"\n• Detail: <code>{err_txt[:140]}</code>" if err_txt else ""
                                await status_msg.edit_text(
                                    f"⚡ <b>Semantic Vector Indexing (Running in Background)</b>\n"
                                    f"• Vectorized so far: <b>{total_updated}</b>\n"
                                    f"• Remaining: <b>{remaining}</b>\n"
                                    f"• Cooling down {int(wait_s)}s for Gemini free-tier window...{detail_line}",
                                    parse_mode=ParseMode.HTML,
                                )
                            except Exception:
                                pass
                        await asyncio.sleep(wait_s)
                        self.store.embedding_client._cooldown_until = 0.0
                        continue

                    if now - last_edit >= 25.0:
                        last_edit = now
                        try:
                            await status_msg.edit_text(
                                f"⚡ <b>Semantic Vector Indexing (Running in Background)</b>\n"
                                f"• Vectorized so far: <b>{total_updated}</b>\n"
                                f"• Remaining: <b>{remaining}</b>\n"
                                f"• You can continue auditing normally while this finishes.",
                                parse_mode=ParseMode.HTML,
                            )
                        except Exception:
                            pass
                    await asyncio.sleep(14.0)

                await status_msg.edit_text(
                    f"⚡ <b>Semantic Vector Indexing Paused</b>\n"
                    f"• Vectorized this run: <b>{total_updated}</b>\n"
                    f"• Run <code>/backfill_vectors</code> again to finish any remaining chunks.",
                    parse_mode=ParseMode.HTML,
                )
            except Exception as exc:
                self.logger.exception("Background vector backfill failed: %s", exc)
                try:
                    await status_msg.edit_text(f"❌ Vector indexing stopped: {html.escape(str(exc)[:200])}")
                except Exception:
                    pass
            finally:
                self._backfill_running = False

        task = context.application.create_task(_run_backfill())
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def cmd_users(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/users", admin=True):
            return
        users = self.access.list_all_users()
        lines = [f"🛡️ <b>Authorized Audit Users &amp; Roles ({len(users)}):</b>\n"]
        for u in users:
            badge = "👑 ADMIN" if u.get("is_admin") else "👤"
            r_lbl = html.escape(str(u.get("role_label") or u.get("role") or "Auditor"))
            unit_txt = f" · <i>{html.escape(str(u['unit']))}</i>" if u.get("unit") else ""
            lbl = html.escape(str(u.get("label") or ""))
            src = html.escape(str(u.get("source") or "env"))
            lines.append(f"• <code>{u['user_id']}</code> — {badge} <b>{r_lbl}</b>{unit_txt} | {lbl} <i>({src})</i>")
        lines.append(
            "\n<b>Manage from Telegram:</b>\n"
            "• <code>/add_user 123456789 branch_auditor Abebe K. | Bole Branch</code>\n"
            "• <code>/add_user 987654321 ho_kyc_auditor Sara M. | KYC Unit</code>\n"
            "• <code>/add_user 555666777 audit_director Dawit T.</code>\n"
            "• <b>Roles:</b> <code>branch_auditor</code>, <code>district_auditor</code>, <code>ho_corporate_auditor</code>, <code>ho_kyc_auditor</code>, <code>ho_finance_auditor</code>, <code>ho_credit_auditor</code>, <code>ho_trade_finance_auditor</code>, <code>ho_it_digital_auditor</code>, <code>ho_operation_auditor</code>, <code>audit_team_leader</code>, <code>district_manager</code>, <code>division_manager</code>, <code>audit_director</code>, <code>chief_audit_officer</code>, <code>admin</code>\n"
            "• <code>/remove_user 123456789</code>"
        )
        await self._reply_chunks(update, "\n".join(lines))

    async def cmd_add_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/add_user", admin=True):
            return
        if not update.effective_message:
            return
        args = list(context.args or [])
        if not args or not args[0].isdigit():
            await update.effective_message.reply_text(
                "Usage:\n"
                "• <code>/add_user 123456789 branch_auditor Abebe Kebede | Bole Branch | ADE-002</code>\n"
                "• <code>/add_user 123456789 branch_auditor Abebe Kebede | Bole Branch | ADE-002,ADE-005</code>\n"
                "• <code>/add_user 987654321 district_auditor Sara Ali | District Office | ADE</code>\n"
                "• <code>/add_user 555666777 chief_audit_officer Dawit M.</code>\n"
                "\nThe third segment is the scope: branch codes (ADE-002) and/or district codes (ADE). "
                "A branch or district role with no scope sees no branches.",
                parse_mode=ParseMode.HTML,
            )
            return
        target_uid = int(args[0])
        role = "auditor"
        rest_parts = args[1:]
        if rest_parts:
            cand = rest_parts[0].strip().lower()
            if cand in ROLE_BY_CODE or cand in ("auditor", "user", "admin"):
                role = normalize_role_code(cand)
                rest_parts = rest_parts[1:]
        raw_rest = " ".join(rest_parts).strip()
        if "|" in raw_rest:
            head, _, scope_text = raw_rest.partition("|")
            label = head.strip()
            unit, scope_districts, scope_branches = parse_user_scope(f"{label} | {scope_text}")
        else:
            label, scope_districts, scope_branches = raw_rest, [], []
            unit = ""
        actor_uid = update.effective_user.id if update.effective_user else 0
        try:
            rec = self.access.upsert_dynamic_user(
                target_uid,
                role=role,
                label=label,
                added_by=actor_uid,
                unit=unit,
                districts=scope_districts,
                branches=scope_branches,
            )
            await asyncio.to_thread(self.store.save_rbac_users, self.access.export_dynamic_users())
            self._log_persistent(update, "RBAC_ADD_USER", f"uid={target_uid} role={rec['role']} unit={unit or '-'}")
        except Exception as exc:
            await update.effective_message.reply_text(f"❌ Could not update user: {html.escape(str(exc))}", parse_mode=ParseMode.HTML)
            return

        spec = ROLE_BY_CODE.get(rec["role"], ROLE_BY_CODE["auditor"])
        adm_badge = " (Additional Admin 👑)" if rec.get("is_admin") else ""
        lbl_txt = f" ({html.escape(rec['label'])})" if rec["label"] else ""
        unit_txt = f"\nUnit / Scope: <b>{html.escape(rec['unit'])}</b>" if rec.get("unit") else ""
        scope_bits = []
        if rec.get("districts"):
            scope_bits.append("districts " + ", ".join(html.escape(d) for d in rec["districts"]))
        if rec.get("branches"):
            scope_bits.append("branches " + ", ".join(html.escape(b) for b in rec["branches"]))
        scope_txt = f"\nSees: <b>{' · '.join(scope_bits)}</b>" if scope_bits else ""
        no_scope_warning = ""
        if not scope_bits:
            no_scope_warning = (
                "\n\n⚠️ <b>No scope set</b> — this role will see no branches until you add district or "
                "branch codes, e.g. <code>/add_user "
                f"{target_uid} {rec['role']} {html.escape(rec['label'] or 'Name')} | Unit | ADE-002</code>"
            )
        await update.effective_message.reply_text(
            f"✅ <b>Access Granted:</b> <code>{target_uid}</code>{lbl_txt}\n"
            f"Role: <b>{html.escape(spec['label'])}</b>{adm_badge}{unit_txt}{scope_txt}\n"
            "<i>Active immediately and saved permanently.</i>" + no_scope_warning,
            parse_mode=ParseMode.HTML,
        )

    # ------------------------------------------------------------------ #
    # Enterprise register commands (field companion for the 30-branch pilot)
    # ------------------------------------------------------------------ #
    def _actor_for(self, user_id: int, username: str) -> "Actor | None":
        if self.audit_repo is None:
            return None
        info = self.access.get_user_role_info(user_id)
        return Actor(
            user_id=int(user_id),
            username=str(username or "unknown"),
            role=str(info.get("role") or "auditor"),
            role_label=str(info.get("role_label") or ""),
            is_admin=self.access.is_admin(user_id),
            permissions=dict(info.get("permissions") or {}),
            districts=list(info.get("districts") or []),
            branches=list(info.get("branches") or []),
            unit=str(info.get("unit") or ""),
        )

    async def cmd_queue(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or not self._authorized(update, user.id, "queue"):
            return
        actor = self._actor_for(user.id, user.username or user.full_name)
        if actor is None:
            await update.message.reply_text("Enterprise register is not available on this deployment.")
            return
        queue = self.audit_repo.review_queue(actor)
        lines = [
            f"<b>🗂️ My Review Queue</b>\n<i>{html.escape(str(queue.get('scope') or ''))}</i>\n",
            f"🔎 To review: <b>{queue.get('to_review_count', 0)}</b>",
            f"✅ To approve: <b>{queue.get('to_approve_count', 0)}</b>",
            f"🔒 To lock: <b>{queue.get('to_lock_count', 0)}</b>",
            f"↩️ Returned to me: <b>{queue.get('returned_to_me_count', 0)}</b>",
        ]
        for label, key in (("Review", "to_review"), ("Approve", "to_approve"), ("Lock", "to_lock")):
            bucket = queue.get(key) or []
            if not bucket:
                continue
            lines.append(f"\n<b>— {label} —</b>")
            for item in bucket[:5]:
                lines.append(
                    f"• <code>{html.escape(str(item.get('finding_id')))}</code> "
                    f"{html.escape(str(item.get('finding_title'))[:60])} "
                    f"({html.escape(str(item.get('branch_code')))} · {html.escape(str(item.get('severity')))}"
                )
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_tickets(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or not self._authorized(update, user.id, "tickets"):
            return
        actor = self._actor_for(user.id, user.username or user.full_name)
        if actor is None:
            await update.message.reply_text("Enterprise register is not available on this deployment.")
            return
        tickets = self.audit_repo.list_tickets(actor, overdue=True)
        if not tickets:
            await update.message.reply_text("✅ No overdue Management Action Plan items in your scope.")
            return
        lines = [f"<b>⏰ Overdue Action Plan Items ({len(tickets)})</b>\n"]
        for ticket in tickets[:10]:
            days = ticket.get("ageing", {}).get("days", 0)
            lines.append(
                f"• <code>{html.escape(str(ticket.get('ticket_id')))}</code> "
                f"{html.escape(str(ticket.get('branch_code')))} · "
                f"{html.escape(str(ticket.get('finding_title'))[:50])} · "
                f"<b>{days}d overdue</b> (owner: {html.escape(str(ticket.get('owner_name') or '—'))})"
            )
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_branches(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or not self._authorized(update, user.id, "branches"):
            return
        actor = self._actor_for(user.id, user.username or user.full_name)
        if actor is None:
            await update.message.reply_text("Enterprise register is not available on this deployment.")
            return
        branches = self.audit_repo.list_branches(actor)
        overdue = [b for b in branches if (b.get("cycle") or {}).get("state") == "Overdue"]
        lines = [
            f"<b>🏦 Branch Register</b> ({len(branches)} in your scope)\n",
            f"<i>{html.escape(str(scope_label(scope_of(actor))))}</i>\n",
            f"⚠️ Overdue audits: <b>{len(overdue)}</b>",
        ]
        for branch in branches[:12]:
            cycle = branch.get("cycle") or {}
            stats = branch.get("stats") or {}
            lines.append(
                f"• <code>{html.escape(str(branch.get('code')))}</code> {html.escape(str(branch.get('name')))} — "
                f"{html.escape(str(stats.get('rating', 'Not rated')))} · "
                f"{stats.get('findings', 0)} findings · {html.escape(str(cycle.get('state', '')))}"
            )
        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

    async def cmd_engage(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        if user is None or not self._authorized(update, user.id, "engage"):
            return
        actor = self._actor_for(user.id, user.username or user.full_name)
        if actor is None:
            await update.message.reply_text("Enterprise register is not available on this deployment.")
            return
        args = list(context.args or [])
        if not args:
            await update.message.reply_text("Usage: <code>/engage ADE-002 2026-12</code>", parse_mode=ParseMode.HTML)
            return
        branch_code = args[0].upper()
        period = args[1] if len(args) > 1 else ""
        try:
            engagement = self.audit_repo.create_engagement(actor, branch_code, period=period)
        except Exception as exc:  # noqa: BLE001 - surface the domain message to the user
            await update.message.reply_text(f"⚠️ {exc}")
            return
        self._log_persistent(user.id, user.username or "unknown", "ENGAGEMENT_CREATE", engagement["engagement_id"])
        await update.message.reply_text(
            f"✅ Engagement <code>{html.escape(engagement['engagement_id'])}</code> opened for "
            f"<b>{html.escape(str(engagement['branch_name']))}</b> ({html.escape(str(engagement['period']))}).\n"
            f"Start fieldwork from the Mini App → Engagements.",
            parse_mode=ParseMode.HTML,
        )

    async def cmd_logs(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/logs"):
            return
        uid = update.effective_user.id if update.effective_user else 0
        can_all = self.access.is_admin(uid) or self.access.has_permission(uid, "view_all_logs")
        logs = await asyncio.to_thread(self.store.get_audit_logs, 25, None if can_all else uid)
        if not logs:
            await update.effective_message.reply_text("📜 No persistent audit activity logs recorded yet.")
            return
        title = "📜 <b>Persistent Audit Activity Logs (Department-Wide)</b>" if can_all else "📜 <b>Your Persistent Audit Activity Logs</b>"
        lines = [title + "\n"]
        for entry in logs[:25]:
            lines.append(
                f"• <code>{html.escape(str(entry.get('ts', '')))}</code> | "
                f"<b>{html.escape(str(entry.get('action', '')))}</b> | "
                f"@{html.escape(str(entry.get('username', '')))} ({html.escape(str(entry.get('role', '')))})\n"
                f"  <i>{html.escape(str(entry.get('detail', ''))[:120])}</i>"
            )
        await self._reply_chunks(update, "\n".join(lines))

    async def cmd_remove_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/remove_user", admin=True):
            return
        if not update.effective_message:
            return
        args = list(context.args or [])
        if not args or not args[0].isdigit():
            await update.effective_message.reply_text(
                "Usage: <code>/remove_user 123456789</code>",
                parse_mode=ParseMode.HTML,
            )
            return
        target_uid = int(args[0])
        actor_uid = update.effective_user.id if update.effective_user else 0
        if target_uid == actor_uid:
            await update.effective_message.reply_text("⚠️ You cannot remove your own active admin account.")
            return
        if target_uid in self.access.env_admin_ids:
            await update.effective_message.reply_text("⚠️ Environment-configured root Admins cannot be removed via chat.")
            return
        removed = self.access.remove_dynamic_user(target_uid)
        if removed:
            await asyncio.to_thread(self.store.save_rbac_users, self.access.export_dynamic_users())
            await update.effective_message.reply_text(
                f"🗑️ Revoked dynamic access for <code>{target_uid}</code>.",
                parse_mode=ParseMode.HTML,
            )
        else:
            await update.effective_message.reply_text(
                f"ℹ️ User <code>{target_uid}</code> was not in the dynamic access list.",
                parse_mode=ParseMode.HTML,
            )

    async def _run_pdf_ingestion_job(
        self,
        safe_name: str,
        ingest_path: Path,
        temp_pdf_path: Path | None,
        status_msg,
        source_msg,
    ) -> None:
        start_ts = time.monotonic()
        last_edit_ts = start_ts
        loop = asyncio.get_running_loop()
        self._active_uploads[safe_name] = "Starting OCR..."

        def on_progress(done: int, total: int, ocr_count: int) -> None:
            nonlocal last_edit_ts
            elapsed = int(time.monotonic() - start_ts)
            status_str = f"Page {done}/{total} ({ocr_count} OCR'd, {elapsed}s)"
            self._active_uploads[safe_name] = status_str
            now = time.monotonic()
            if done == total or (now - last_edit_ts >= 8.0):
                last_edit_ts = now
                self.logger.info("PDF progress | %s | %s", safe_name, status_str)
                asyncio.run_coroutine_threadsafe(
                    status_msg.edit_text(
                        f"🔒 Processing <code>{html.escape(safe_name)}</code>...\n"
                        f"⏳ <b>Progress:</b> Page {done} / {total} ({ocr_count} scanned OCR'd, {elapsed}s elapsed)",
                        parse_mode=ParseMode.HTML,
                    ),
                    loop,
                )

        try:
            parsed = await asyncio.to_thread(
                self.store.ingest_pdf_file,
                ingest_path,
                self.settings.chunk_size_chars,
                self.settings.chunk_overlap_chars,
                self.ocr_engine,
                "telegram",
                safe_name,
                on_progress,
            )

            if temp_pdf_path is not None:
                secure_delete_file(temp_pdf_path)

            msg_deleted = False
            if self.settings.delete_uploaded_pdf_message and source_msg is not None:
                try:
                    await source_msg.delete()
                    msg_deleted = True
                except Exception:
                    msg_deleted = False

            elapsed_total = int(time.monotonic() - start_ts)
            ocr_note = (
                f"\n• <b>Scanned Pages OCR'd:</b> {len(parsed.ocr_pages)} page(s)"
                if parsed.ocr_pages
                else ""
            )
            conf_note = (
                "\n🔒 <i>Confidentiality: Raw PDF purged from server disk"
                + (" and chat attachment removed.</i>" if msg_deleted else ". Delete your chat attachment above for extra privacy.</i>")
            )
            reply = (
                f"✅ <b>Confidential Document Indexed ({elapsed_total}s)</b>\n"
                f"• <b>Title:</b> {html.escape(parsed.doc_title)}\n"
                f"• <b>Ref Name:</b> <code>{html.escape(parsed.filename)}</code>\n"
                f"• <b>Pages:</b> {parsed.total_pages} | <b>Chunks:</b> {len(parsed.chunks)}"
                f"{ocr_note}"
                f"{conf_note}"
            )
            if parsed.ocr_warning_pages:
                reply += (
                    f"\n⚠️ <b>Warning:</b> Page(s) {', '.join(map(str, parsed.ocr_warning_pages[:6]))} "
                    "had unreadable/blank text after OCR."
                )
            self.logger.info(
                "PDF indexed | %s | pages=%d | chunks=%d | ocr=%d | %ds",
                safe_name,
                parsed.total_pages,
                len(parsed.chunks),
                len(parsed.ocr_pages),
                elapsed_total,
            )
            await status_msg.edit_text(reply, parse_mode=ParseMode.HTML)
        except Exception as exc:
            self.logger.exception("Failed to ingest uploaded PDF %s", safe_name)
            try:
                await status_msg.edit_text(
                    f"❌ Failed to process <code>{html.escape(safe_name)}</code>: {html.escape(str(exc)[:300])}",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass
        finally:
            self._active_uploads.pop(safe_name, None)
            if temp_pdf_path is not None and temp_pdf_path.exists():
                secure_delete_file(temp_pdf_path)

    async def handle_pdf_upload(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        wait_for_completion: bool = False,
    ) -> None:
        if not await self._require_auth(update, "upload_pdf", uploader=True):
            return
        if not update.effective_message or not update.effective_message.document:
            return

        doc = update.effective_message.document
        fname = doc.file_name or "document.pdf"
        lower_fn = fname.lower()
        is_supported = any(lower_fn.endswith(ext) for ext in SUPPORTED_DOC_EXTENSIONS) or doc.mime_type == "application/pdf"
        if not is_supported:
            await update.effective_message.reply_text(
                "Please upload a supported audit reference file: <code>.pdf</code>, <code>.docx</code>, <code>.xlsx</code>, <code>.xlsm</code>, <code>.csv</code>, <code>.txt</code>, or <code>.md</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        if doc.file_size and doc.file_size > 20 * 1024 * 1024:
            await update.effective_message.reply_text("File exceeds Telegram's 20 MB bot download limit.")
            return

        safe_name = sanitize_doc_filename(fname)
        ext = Path(safe_name).suffix or ".pdf"
        status_msg = await update.effective_message.reply_text(
            f"📥 Downloading &amp; indexing <code>{html.escape(safe_name)}</code>...\n"
            "<i>You can keep running /search or other commands while this finishes.</i>",
            parse_mode=ParseMode.HTML,
        )

        temp_pdf_path: Path | None = None
        try:
            tg_file = await context.bot.get_file(doc.file_id)
            if self.settings.delete_raw_pdf_after_ingest:
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                    temp_pdf_path = Path(tf.name)
                await tg_file.download_to_drive(custom_path=str(temp_pdf_path))
                ingest_path = temp_pdf_path
            else:
                keep_path = self.settings.knowledge_base_dir / safe_name
                await tg_file.download_to_drive(custom_path=str(keep_path))
                ingest_path = keep_path
        except Exception as exc:
            self.logger.exception("Failed to download uploaded PDF %s", safe_name)
            if temp_pdf_path is not None and temp_pdf_path.exists():
                secure_delete_file(temp_pdf_path)
            await status_msg.edit_text(
                f"❌ Failed to download <code>{html.escape(safe_name)}</code>: {html.escape(str(exc)[:300])}",
                parse_mode=ParseMode.HTML,
            )
            return

        coro = self._run_pdf_ingestion_job(
            safe_name=safe_name,
            ingest_path=ingest_path,
            temp_pdf_path=temp_pdf_path,
            status_msg=status_msg,
            source_msg=update.effective_message,
        )
        if wait_for_completion:
            await coro
        else:
            task = asyncio.create_task(coro)
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)

    async def handle_finding_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "analyze_finding"):
            return
        if not update.effective_message or not update.effective_message.text:
            return

        finding_text = update.effective_message.text.strip()
        if len(finding_text) < 4 or finding_text.lower() in {"hi", "hello", "hey", "ok", "thanks", "thank you"}:
            await update.effective_message.reply_text(
                "Please share an audit finding or observation (for example: "
                "<i>\"transfer without securing signature\"</i> or a detailed case) and I will analyze it against your uploaded procedures.",
                parse_mode=ParseMode.HTML,
            )
            return

        await self._safe_typing(update)
        user_id = update.effective_user.id if update.effective_user else 0

        try:
            pending = self._pending_clarifications.pop(user_id, None)
            followup_prefixes = (
                "what if ",
                "check nbe",
                "check edition",
                "compare edition",
                "how about ",
                "also check ",
                "is there any exception",
                "what about ",
            )
            # Confidentiality guardrail: pseudonymise before any third-party model call.
            redactor = PiiRedactor(enabled=bool(self.settings.redact_pii_before_llm))
            if pending is not None:
                combined = f"{pending['original_finding']} — Clarification: {finding_text}"
                analyzed_input = redactor.mask(combined).text
                result: ClarificationRequest | AuditReport = await asyncio.to_thread(
                    self.engine.analyze_finding, analyzed_input
                )
            elif (
                user_id in self._last_findings
                and finding_text.lower().startswith(followup_prefixes)
            ):
                combined = f"{self._last_findings[user_id]} — Follow-up: {finding_text}"
                analyzed_input = redactor.mask(combined).text
                result = await asyncio.to_thread(self.engine.analyze_finding, analyzed_input)
            else:
                analyzed_input = finding_text
                result = await asyncio.to_thread(
                    self.engine.analyze_or_clarify, redactor.mask(finding_text).text, True
                )
            self._pending_redactors[user_id] = redactor
            self._last_findings[user_id] = finding_text
            if isinstance(result, AuditReport):
                result = self._rehydrate_report(result, redactor) or result

            if isinstance(result, ClarificationRequest):
                self._pending_clarifications[user_id] = {
                    "original_finding": result.original_finding,
                    "question": result.question,
                    "choices": result.choices,
                }
                msg = (
                    "🤔 <b>Quick Audit Clarification Needed</b>\n\n"
                    f"{html.escape(result.question)}\n\n"
                    "<i>Tap the matching option below, or reply with more details:</i>"
                )
                await update.effective_message.reply_text(
                    msg,
                    parse_mode=ParseMode.HTML,
                    reply_markup=_clarify_keyboard(result.choices),
                )
                return

            self._save_last_report(user_id, result, analyzed_input)
            self._log_persistent(update, "ANALYZE", f"[{result.audit_area}] {result.finding_title[:80]}")
            await self._reply_chunks(
                update,
                result.to_telegram_html(),
                reply_markup=self._report_keyboard(user_id),
                track_report=result,
            )
        except Exception as exc:
            self.logger.exception("Error analyzing audit finding")
            try:
                await update.effective_message.reply_text(
                    f"⚠️ Unable to complete analysis right now: <code>{html.escape(str(exc)[:300])}</code>",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                self.logger.exception("Failed sending error reply to Telegram")

    async def handle_clarify_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query:
            return
        await query.answer()

        if not await self._require_auth(update, f"callback:{query.data}"):
            return

        user_id = update.effective_user.id if update.effective_user else 0
        pending = self._pending_clarifications.pop(user_id, None)
        if not pending:
            if query.message:
                await query.message.edit_text(
                    "ℹ️ That clarification prompt has expired. Please resend your audit finding.",
                )
            return

        action = (query.data or "").split(":", 1)[1] if ":" in (query.data or "") else ""
        if action == "cancel":
            if query.message:
                await query.message.edit_text("✖️ Audit clarification cancelled. Send a new finding anytime.")
            return

        original = str(pending["original_finding"])
        choices = list(pending.get("choices") or [])

        if action == "all":
            selected_label = "All / General Procedure Rules"
            combined = original
        else:
            try:
                idx = int(action)
                selected_label = str(choices[idx])
                combined = f"{original} (Specific case: {selected_label})"
            except (ValueError, IndexError):
                selected_label = "General"
                combined = original

        if query.message:
            try:
                await query.message.edit_text(
                    f"✅ <b>Selected:</b> {html.escape(selected_label)}\n"
                    "⏳ <i>Searching uploaded procedures &amp; drafting 9-section audit report...</i>",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

        await self._safe_typing(update)
        try:
            redactor = self._pending_redactors.get(user_id) or PiiRedactor(
                enabled=bool(self.settings.redact_pii_before_llm)
            )
            report = await asyncio.to_thread(
                self.engine.analyze_finding, redactor.mask(combined).text
            )
            report = self._rehydrate_report(report, redactor) or report
            self._save_last_report(user_id, report, combined)
            self._log_persistent(update, "ANALYZE_CLARIFIED", f"[{report.audit_area}] {report.finding_title[:80]}")
            await self._reply_chunks(
                update,
                report.to_telegram_html(),
                reply_markup=self._report_keyboard(user_id),
                track_report=report,
            )
        except Exception as exc:
            self.logger.exception("Error analyzing clarified audit finding")
            if query.message:
                await query.message.reply_text(
                    f"⚠️ Unable to complete analysis right now: <code>{html.escape(str(exc)[:300])}</code>",
                    parse_mode=ParseMode.HTML,
                )

    async def handle_audit_action_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query:
            return
        await query.answer()

        if not await self._require_auth(update, f"callback:{query.data}"):
            return

        user_id = update.effective_user.id if update.effective_user else 0
        report = self._get_last_report(user_id)
        last_finding = self._last_findings.get(user_id)

        if report is None:
            if query.message:
                await query.message.reply_text(
                    "ℹ️ No recent audit report found. Send an audit finding first."
                )
            return

        await self._safe_typing(update)
        if query.data == "audit_deep":
            target_input = last_finding or report.condition
            try:
                redactor = self._pending_redactors.get(user_id) or PiiRedactor(
                    enabled=bool(self.settings.redact_pii_before_llm)
                )
                deep_report = await asyncio.to_thread(
                    self.engine.analyze_finding, redactor.mask(target_input).text, True
                )
                deep_report = self._rehydrate_report(deep_report, redactor) or deep_report
                self._last_reports[user_id] = deep_report
                await self._reply_chunks(
                    update,
                    "🔎 <b>Deep-Dive Cross-Book Analysis (All Procedures &amp; Directives)</b>\n\n"
                    + deep_report.to_telegram_html(),
                    reply_markup=self._report_keyboard(user_id),
                    track_report=deep_report,
                )
            except Exception as exc:
                self.logger.exception("Deep-dive error")
                if query.message:
                    await query.message.reply_text(
                        f"⚠️ Deep-dive failed: <code>{html.escape(str(exc)[:300])}</code>",
                        parse_mode=ParseMode.HTML,
                    )
        elif query.data == "audit_memo":
            try:
                memo_text = await asyncio.to_thread(self.engine.draft_management_memo, report)
                await self._reply_chunks(
                    update,
                    "✉️ <b>Draft Internal Audit Observation Memo</b>\n\n"
                    f"{html.escape(memo_text)}",
                )
            except Exception as exc:
                self.logger.exception("Management memo draft error")
                if query.message:
                    await query.message.reply_text(
                        f"⚠️ Could not draft memo: <code>{html.escape(str(exc)[:300])}</code>",
                        parse_mode=ParseMode.HTML,
                    )

    async def _send_export(self, update: Update, fmt: str, batch: bool = False) -> None:
        user = update.effective_user
        user_id = user.id if user else 0
        auditor_label = f"@{user.username}" if (user and user.username) else f"Auditor {user_id}"

        msg = update.effective_message
        if not msg:
            return

        if batch:
            basket = self._get_basket(user_id)
            if not basket:
                await msg.reply_text(
                    "Your Audit Batch is currently empty. Tap <b>➕ Add to Batch</b> below any finding first.",
                    parse_mode=ParseMode.HTML,
                )
                return
            target: AuditReport | list[AuditReport] = basket
            count = len(basket)
        else:
            report = self._get_last_report(user_id)
            if report is None:
                await msg.reply_text(
                    "No recent audit finding found to export. Send an audit observation first, then export it."
                )
                return
            target = report
            count = 1

        if fmt == "docx":
            data_bytes, filename = await asyncio.to_thread(
                export_working_paper_docx, target, auditor_label
            )
            caption = (
                f"📦 Consolidated Audit Working Paper ({count} Findings, .docx)"
                if batch
                else "📄 Internal Audit Working Paper (.docx)"
            )
        elif fmt == "mgmt":
            meta: dict[str, str] = {}
            if isinstance(target, list) and len(target) > 1:
                sf_list = reports_to_structured_findings(target)
                summary_in = [
                    {"id": sf.finding_id, "area": sf.audit_area, "title": sf.title, "severity": sf.severity, "status": sf.status, "exposure": sf.exposure_etb, "condition": sf.condition}
                    for sf in sf_list
                ]
                narratives = await asyncio.to_thread(self.engine.synthesize_executive_summary, summary_in, meta)
                for nk, nv in narratives.items():
                    if nv:
                        meta[nk] = nv
            data_bytes, filename = await asyncio.to_thread(
                export_management_report_docx, target, auditor_label, "IA-RPT", meta
            )
            caption = (
                f"📑 Formal Consolidated Management Audit Report ({count} Findings, .docx)"
                if batch
                else "📑 Formal Management Audit Report (.docx)"
            )
        else:
            data_bytes, filename = await asyncio.to_thread(
                export_master_audit_xlsx, target, auditor_label
            )
            caption = (
                f"📊 14-Sheet Master Audit Workbook ({count} Findings, .xlsx)"
                if batch
                else "📊 14-Sheet Master Audit Workbook (.xlsx)"
            )

        bio = io.BytesIO(data_bytes)
        bio.name = filename
        self._log_persistent(update, f"EXPORT_{fmt.upper()}", f"{filename} ({count} findings)")
        await msg.reply_document(document=InputFile(bio, filename=filename), caption=caption)

    async def cmd_export_docx(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/export_docx"):
            return
        await self._send_export(update, "docx", batch=False)

    async def cmd_export_xlsx(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/export_xlsx"):
            return
        await self._send_export(update, "xlsx", batch=False)

    async def cmd_export_report(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/export_report"):
            return
        await self._send_export(update, "mgmt", batch=False)

    async def cmd_export_batch(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/export_batch"):
            return
        await self._send_export(update, "docx", batch=True)
        uid = update.effective_user.id if update.effective_user else 0
        if self._get_basket(uid):
            await self._send_export(update, "xlsx", batch=True)
            await self._send_export(update, "mgmt", batch=True)

    async def cmd_clear_batch(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await self._require_auth(update, "/clear_batch"):
            return
        uid = update.effective_user.id if update.effective_user else 0
        self._save_basket(uid, [])
        self._log_persistent(update, "BATCH_CLEAR", "Cleared batch via /clear_batch")
        if update.effective_message:
            await update.effective_message.reply_text("🗑️ Audit Report Batch cleared.")

    async def handle_export_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query:
            return
        await query.answer()

        if not await self._require_auth(update, f"callback:{query.data}"):
            return

        if query.data == "export_docx":
            await self._send_export(update, "docx", batch=False)
        elif query.data == "export_xlsx":
            await self._send_export(update, "xlsx", batch=False)
        elif query.data == "export_mgmt":
            await self._send_export(update, "mgmt", batch=False)

    async def handle_batch_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query:
            return

        if not await self._require_auth(update, f"callback:{query.data}"):
            await query.answer()
            return

        user_id = update.effective_user.id if update.effective_user else 0
        msg_id = query.message.message_id if query.message and hasattr(query.message, "message_id") else None

        if query.data == "batch_add":
            target_report = (
                self._message_reports.get(msg_id) if msg_id is not None else None
            ) or self._get_last_report(user_id)
            if target_report is None:
                await query.answer("No finding found to add.", show_alert=True)
                return

            basket = list(self._get_basket(user_id))
            already_added = any(
                r.condition == target_report.condition and r.criteria == target_report.criteria
                for r in basket
            )
            if not already_added:
                basket.append(target_report)
                self._save_basket(user_id, basket)
                self._log_persistent(update, "BATCH_ADD", f"Saved to persistent batch (total={len(basket)})")
                toast = f"✅ Added to Persistent Batch ({len(basket)} saved)"
            else:
                toast = f"ℹ️ Already in Batch ({len(basket)} findings saved)"

            await query.answer(toast)
            if query.message and hasattr(query.message, "edit_reply_markup"):
                try:
                    await query.message.edit_reply_markup(reply_markup=self._report_keyboard(user_id))
                except Exception:
                    pass
            return

        if query.data == "batch_clear":
            self._save_basket(user_id, [])
            self._log_persistent(update, "BATCH_CLEAR", "Cleared batch via button")
            await query.answer("🗑️ Audit Batch cleared")
            if query.message and hasattr(query.message, "edit_reply_markup"):
                try:
                    await query.message.edit_reply_markup(reply_markup=self._report_keyboard(user_id))
                except Exception:
                    pass
            return

        await query.answer()
        if query.data == "batch_docx":
            await self._send_export(update, "docx", batch=True)
        elif query.data == "batch_xlsx":
            await self._send_export(update, "xlsx", batch=True)
        elif query.data == "batch_mgmt":
            await self._send_export(update, "mgmt", batch=True)


async def _register_bot_menu(app: Application, logger: logging.Logger) -> None:
    commands = [
        BotCommand("start", "Start & overview of the audit assistant"),
        BotCommand("portal", "Launch Audit Mini App (Analyzer, Batch & PDF Upload)"),
        BotCommand("help", "How to submit findings & confidentiality guide"),
        BotCommand("list_docs", "View indexed procedures, editions & page counts"),
        BotCommand("search", "Keyword search across uploaded policies"),
        BotCommand("export_docx", "Export latest finding as Word Working Paper (.docx)"),
        BotCommand("export_xlsx", "Export latest finding as 14-Sheet Master Workbook (.xlsx)"),
        BotCommand("export_report", "Export Formal Management Audit Report (.docx)"),
        BotCommand("export_batch", "Export Batch (Working Paper + Master Excel + Mgmt Report)"),
        BotCommand("clear_batch", "Clear saved findings in your current batch"),
        BotCommand("logs", "View persistent audit activity & finding logs"),
        BotCommand("queue", "My review / approval queue (findings awaiting action)"),
        BotCommand("tickets", "Overdue Management Action Plan follow-ups"),
        BotCommand("branches", "Branch register coverage, ratings & open findings"),
        BotCommand("engage", "Open a branch engagement (e.g. /engage ADE-002 2026-12)"),
        BotCommand("rename_doc", "(Admin) Rename a document's official procedure title"),
        BotCommand("backfill_vectors", "(Admin) Generate semantic vectors for existing docs"),
        BotCommand("users", "(Admin) View authorized audit users & admins"),
        BotCommand("add_user", "(Admin) Add or promote an audit user or admin"),
        BotCommand("remove_user", "(Admin) Revoke dynamic user/admin access"),
        BotCommand("delete_doc", "(Admin) Remove an indexed document"),
        BotCommand("reload", "(Admin) Sync server knowledge_base folder"),
    ]
    try:
        await app.bot.set_my_commands(commands)
        await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
        logger.info("Registered Telegram /command menu button (%d commands)", len(commands))
    except Exception as exc:
        logger.warning("Failed to register Telegram command menu: %s", exc)


async def _run_unified_webhook_server(
    app: Application,
    settings: Settings,
    store: KnowledgeBaseStore,
    access: AccessController,
    engine: AuditEngine,
    logger: logging.Logger,
    audit_repo: AuditRepository | None = None,
) -> None:
    """Run Telegram webhook alongside /health and the Telegram Mini App / Portal on one port."""
    secret_tok = hashlib.sha256(settings.telegram_bot_token.encode("utf-8")).hexdigest()[:32]
    full_webhook_url = f"{settings.webhook_url}/webhook"

    await app.initialize()
    await _register_bot_menu(app, logger)
    await app.start()
    await app.bot.set_webhook(
        url=full_webhook_url,
        secret_token=secret_tok,
        allowed_updates=Update.ALL_TYPES,
    )

    handlers = [
        (
            r"/webhook/?",
            TelegramHandler,
            {
                "bot": app.bot,
                "update_queue": app.update_queue,
                "secret_token": secret_tok,
            },
        ),
        *build_web_handlers(
            settings, store, logger, access=access, engine=engine, bot=app.bot, audit_repo=audit_repo
        ),
    ]
    tornado_app = tornado.web.Application(handlers)
    http_server = TornadoHTTPServer(tornado_app, max_buffer_size=50 * 1024 * 1024)
    http_server.listen(settings.port, address="0.0.0.0")

    logger.info("Running in WEBHOOK + MINI APP mode on 0.0.0.0:%d -> %s", settings.port, full_webhook_url)
    logger.info("Telegram Mini App available at %s/mini-app", settings.webhook_url)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    finally:
        logger.info("Shutting down webhook & portal server...")
        http_server.stop()
        await http_server.close_all_connections()
        await app.stop()
        await app.shutdown()


def run_telegram_bot(
    settings: Settings,
    store: KnowledgeBaseStore,
    engine: AuditEngine,
    logger: logging.Logger,
    ocr_engine: PdfOcrEngine | None = None,
) -> None:
    """Build and run the Telegram bot via Render Webhook (+ Web Portal) or local Long Polling."""
    errors = settings.validate_for_bot()
    if errors:
        raise RuntimeError("Configuration errors:\n- " + "\n- ".join(errors))

    if not settings.allowed_user_ids:
        logger.warning(
            "ALLOWED_USER_IDS is empty! All incoming Telegram users will be denied (fail-closed)."
        )

    access = AccessController(
        allowed_user_ids=settings.allowed_user_ids,
        admin_user_ids=settings.admin_user_ids,
        uploader_user_ids=settings.uploader_user_ids,
        allow_authorized_uploads=settings.allow_authorized_uploads,
        logger=logger,
    )
    try:
        dyn_users = store.get_rbac_users()
        if dyn_users:
            access.load_dynamic_users(dyn_users)
            logger.info("Loaded %d dynamic RBAC user(s) from database.", len(dyn_users))
        role_perms = store.get_role_permissions()
        if role_perms:
            access.load_role_permissions(role_perms)
    except Exception as exc:
        logger.warning("Could not load dynamic RBAC users at startup: %s", exc)

    audit_repo: AuditRepository | None = None
    try:
        from .audit_repository import AuditRepository as _AuditRepository

        audit_repo = _AuditRepository(store, logger=logger)
        seed = audit_repo.ensure_seeded()
        logger.info(
            "Audit register ready | backend=%s | seeded=%s | branches=%s | districts=%s",
            audit_repo.store.backend,
            seed.get("seeded"),
            seed.get("branches"),
            seed.get("districts"),
        )
    except Exception as exc:
        logger.warning("Enterprise audit register unavailable at startup: %s", exc)

    bot_handler = AuditTelegramBot(
        settings, access, store, engine, logger, ocr_engine=ocr_engine, audit_repo=audit_repo
    )

    async def _post_init(application: Application) -> None:
        await _register_bot_menu(application, logger)

    app = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .concurrent_updates(True)
        .post_init(_post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", bot_handler.cmd_start))
    app.add_handler(CommandHandler("portal", bot_handler.cmd_portal))
    app.add_handler(CommandHandler("help", bot_handler.cmd_help))
    app.add_handler(CommandHandler("list_docs", bot_handler.cmd_list_docs))
    app.add_handler(CommandHandler("search", bot_handler.cmd_search))
    app.add_handler(CommandHandler("reload", bot_handler.cmd_reload))
    app.add_handler(CommandHandler("rename_doc", bot_handler.cmd_rename_doc))
    app.add_handler(CommandHandler("backfill_vectors", bot_handler.cmd_backfill_vectors))
    app.add_handler(CommandHandler("users", bot_handler.cmd_users))
    app.add_handler(CommandHandler("add_user", bot_handler.cmd_add_user))
    app.add_handler(CommandHandler("remove_user", bot_handler.cmd_remove_user))
    app.add_handler(CommandHandler("logs", bot_handler.cmd_logs))
    app.add_handler(CommandHandler("queue", bot_handler.cmd_queue))
    app.add_handler(CommandHandler("tickets", bot_handler.cmd_tickets))
    app.add_handler(CommandHandler("branches", bot_handler.cmd_branches))
    app.add_handler(CommandHandler("engage", bot_handler.cmd_engage))
    app.add_handler(CommandHandler("delete_doc", bot_handler.cmd_delete_doc))
    app.add_handler(CommandHandler("export_docx", bot_handler.cmd_export_docx))
    app.add_handler(CommandHandler("export_xlsx", bot_handler.cmd_export_xlsx))
    app.add_handler(CommandHandler("export_report", bot_handler.cmd_export_report))
    app.add_handler(CommandHandler("export_batch", bot_handler.cmd_export_batch))
    app.add_handler(CommandHandler("clear_batch", bot_handler.cmd_clear_batch))
    app.add_handler(CallbackQueryHandler(bot_handler.handle_export_callback, pattern="^export_(docx|xlsx|mgmt)$"))
    app.add_handler(CallbackQueryHandler(bot_handler.handle_batch_callback, pattern="^batch_(add|docx|xlsx|mgmt|clear)$"))
    app.add_handler(CallbackQueryHandler(bot_handler.handle_clarify_callback, pattern="^clarify:"))
    app.add_handler(CallbackQueryHandler(bot_handler.handle_audit_action_callback, pattern="^audit_(deep|memo)$"))
    app.add_handler(MessageHandler(filters.Document.ALL, bot_handler.handle_pdf_upload))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot_handler.handle_finding_message))

    logger.info(
        "Starting Bank Internal Audit Bot | provider=%s | db=%s | allowed=%d | admins=%d",
        settings.llm_provider,
        store.backend_name,
        len(settings.allowed_user_ids),
        len(settings.admin_user_ids),
    )

    if settings.webhook_url:
        asyncio.run(
            _run_unified_webhook_server(app, settings, store, access, engine, logger, audit_repo=audit_repo)
        )
    else:
        _start_health_server(settings.health_port, logger)
        logger.info("Running in POLLING mode")
        app.run_polling(allowed_updates=Update.ALL_TYPES)
