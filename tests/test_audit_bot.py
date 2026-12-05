"""Automated test suite for Bank Internal Audit Assistant."""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pymupdf
from docx import Document
from openpyxl import load_workbook

from scripts.create_sample_pdfs import create_all_samples
from src.audit_engine import NO_POLICY_MESSAGE, AuditEngine
from src.bot import AuditTelegramBot, split_telegram_message
from src.config import Settings
from src.embeddings import EmbeddingClient
from src.exporter import export_issue_tracker_xlsx, export_working_paper_docx
from src.pdf_processor import process_pdf
from src.security import AccessController, ChunkEncryptor, sanitize_pdf_filename, setup_logging
from src.vector_store import KnowledgeBaseStore


class FakeGroundedLLM:
    """Deterministic fake LLM for testing AuditEngine formatting & grounding."""

    def __init__(self, mode: str = "json") -> None:
        self.mode = mode
        self.last_user_prompt = ""

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        self.last_user_prompt = user_prompt
        if "<retrieved_sources>\nNONE" in user_prompt:
            return (
                '{"condition": "Observed issue at branch.", '
                '"criteria": "Should be overridden or not found", '
                '"root_cause": "Lack of specific policy guidance.", '
                '"risk_severity": "Low — Operational oversight needed.", '
                '"recommendation": "Review with policy governance team."}'
            )

        if self.mode == "labeled":
            return (
                "Condition: Teller held ETB 850,000 overnight in cash drawer.\n"
                "Criteria: Branch Cash and Vault Operations SOP (v3.2), Section 4.2: Teller Cash Holding Limits, Page 1.\n"
                "Root Cause: Branch Manager failed to verify end-of-day vault transfer.\n"
                "Risk Type: Operational Risk & Fraud / Internal Control Risk\n"
                "Risk / Severity Level: High — Direct cash theft/loss exposure exceeding ETB 500,000 limit.\n"
                "Control Gap Classification: Operating Effectiveness Failure — Dual-custody vault closeout control was bypassed.\n"
                "Potential Impact / Exposure: Uninsured cash loss exposure of ETB 850,000 and audit compliance breach.\n"
                "Recommendation & Action Plan: Branch Manager (Immediate, 0-7 days) — Enforce EOD drawer zeroing and dual-custody vault lock verification.\n"
                "Verification Evidence for Closure: Signed Vault Register and EOD teller cash zero-balance printouts for 15 consecutive business days."
            )

        return (
            '```json\n'
            '{\n'
            '  "condition": "Teller #3 maintained ETB 850,000 overnight in drawer without vault lock.",\n'
            '  "criteria": "Branch Cash and Vault Operations SOP (v3.2) — Section 4.2: Teller Cash Holding Limits (Page 1): Max intraday balance ETB 500,000; drawers must be emptied to zero at EOD.",\n'
            '  "root_cause": "Absence of end-of-day supervisory sign-off and vault reconciliation checklist.",\n'
            '  "risk_type": "Operational Risk & Fraud / Internal Control Risk",\n'
            '  "risk_severity": "High — Significant financial loss exposure and violation of physical cash custody controls.",\n'
            '  "control_gap": "Operating Effectiveness Failure — Existing EOD cash transfer control was not enforced by branch supervision.",\n'
            '  "potential_impact": "Direct cash loss/misappropriation exposure up to ETB 850,000 and potential insurance coverage exclusion.",\n'
            '  "recommendation": "Branch Manager (Immediate, 0-7 days): Immediately enforce EOD teller cash transfers to main vault under dual custody with daily manager sign-off.",\n'
            '  "verification_evidence": "30-day Vault Dual-Custody Register, CBS end-of-day teller cash balance reports, and surprise cash count sheets."\n'
            '}\n'
            '```'
        )


def _create_image_only_scanned_pdf(out_path: Path) -> Path:
    """Create a PDF containing only a raster image (no selectable text layer)."""
    from PIL import Image

    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(50, 50, 450, 250), stream=img_buf.getvalue())
    doc.save(out_path)
    doc.close()
    return out_path


def test_pdf_extraction_preserves_pages_and_sections(tmp_path: Path) -> None:
    pdfs = create_all_samples(tmp_path / "pdfs")
    cash_sop = pdfs[0]

    parsed = process_pdf(cash_sop)
    assert parsed.doc_title == "Branch Cash and Vault Operations SOP (v3.2)"
    assert parsed.total_pages == 2
    assert len(parsed.chunks) >= 3

    sections_by_page = {(c.page_number, c.section_heading) for c in parsed.chunks}
    assert any(p == 1 and "4.2" in sec for p, sec in sections_by_page)
    assert any(p == 2 and "5.1" in sec for p, sec in sections_by_page)
    assert any(p == 2 and "6.3" in sec for p, sec in sections_by_page)


def test_scanned_image_pdf_ocr_recovery(tmp_path: Path) -> None:
    scanned_pdf = _create_image_only_scanned_pdf(tmp_path / "scanned_directive.pdf")

    def fake_ocr(_page: pymupdf.Page) -> str:
        return (
            "National Bank Directive No. SBB/99/2025\n"
            "Article 7: Foreign Exchange Position Limits\n"
            "Authorized dealer banks shall maintain an overall open foreign exchange position "
            "not exceeding 15 percent of total regulatory capital at the close of each business day."
        )

    parsed = process_pdf(scanned_pdf, ocr_callback=fake_ocr)
    assert parsed.ocr_pages == [1]
    assert parsed.ocr_warning_pages == []
    assert "SBB/99/2025" in parsed.doc_title
    assert len(parsed.chunks) >= 1
    assert any("Article 7" in c.section_heading for c in parsed.chunks)


def test_hybrid_search_encryption_and_sync_preserves_telegram_docs(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge_base"
    pdfs = create_all_samples(kb_dir)
    encryptor = ChunkEncryptor("super-secret-bank-audit-key")
    store = KnowledgeBaseStore(
        db_path=tmp_path / "kb.db",
        embedding_client=EmbeddingClient(gemini_api_key=""),
        encryptor=encryptor,
    )

    rep1 = store.sync_directory(kb_dir)
    assert len(rep1.added) == 2

    # Verify raw DB chunks are encrypted at rest
    with sqlite3.connect(tmp_path / "kb.db") as conn:
        raw_content = conn.execute("SELECT content FROM chunks LIMIT 1").fetchone()[0]
    assert raw_content.startswith("enc:v1:")
    assert "ETB" not in raw_content

    # Simulate confidential Telegram-uploaded document whose raw file is not on disk
    store.ingest_pdf_file(
        pdfs[0],
        source_type="telegram",
        display_filename="Confidential_Telegram_Upload.pdf",
    )

    # Second folder sync must NOT delete the confidential Telegram-uploaded doc
    rep2 = store.sync_directory(kb_dir)
    assert len(rep2.skipped) == 2
    assert len(rep2.removed) == 0
    doc_names = {d.filename for d in store.list_documents()}
    assert "Confidential_Telegram_Upload.pdf" in doc_names

    # Query cash holding limit decrypts cleanly
    hits = store.search("Teller kept 850,000 cash overnight in drawer", top_k=4)
    assert hits
    assert "4.2" in hits[0].section_heading
    assert hits[0].page_number == 1

    # Query totally out-of-scope topic
    none_hits = store.search("Quantum computing cryptocurrency mining hardware procurement", top_k=4)
    assert none_hits == []


def test_audit_engine_strict_five_sections_and_missing_criteria_guard(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge_base"
    create_all_samples(kb_dir)
    store = KnowledgeBaseStore(db_path=tmp_path / "kb.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)

    engine = AuditEngine(store=store, llm=FakeGroundedLLM(mode="json"))
    report = engine.analyze_finding("Teller held ETB 850,000 overnight without locking in vault.")
    html_out = report.to_telegram_html()
    for heading in [
        "<b>1. Condition</b>",
        "<b>2. Criteria</b>",
        "<b>3. Root Cause</b>",
        "<b>4. Risk Type</b>",
        "<b>5. Risk / Severity Level</b>",
        "<b>6. Control Gap Classification</b>",
        "<b>7. Potential Impact / Exposure</b>",
        "<b>8. Recommendation &amp; Action Plan</b>",
        "<b>9. Verification Evidence for Closure</b>",
    ]:
        assert heading in html_out
    assert "Section 4.2" in report.criteria
    assert "Operational Risk" in report.risk_type

    engine_lbl = AuditEngine(store=store, llm=FakeGroundedLLM(mode="labeled"))
    report_lbl = engine_lbl.analyze_finding("Teller held ETB 850,000 overnight.")
    assert report_lbl.risk_severity.startswith("High")

    report_missing = engine.analyze_finding("Cafeteria espresso machine had expired warranty sticker.")
    assert report_missing.criteria == NO_POLICY_MESSAGE


def test_working_paper_docx_and_xlsx_exports(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge_base"
    create_all_samples(kb_dir)
    store = KnowledgeBaseStore(db_path=tmp_path / "kb.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    report = engine.analyze_finding("Teller held ETB 850,000 cash overnight without dual custody.")

    docx_bytes, docx_name = export_working_paper_docx(report, auditor_label="@auditor_lead", ref_id="IA-WP-TEST-01")
    assert docx_name == "IA-WP-TEST-01.docx"
    parsed_docx = Document(io.BytesIO(docx_bytes))
    all_text = "\n".join(p.text for p in parsed_docx.paragraphs)
    assert "INTERNAL AUDIT WORKING PAPER" in all_text
    assert any("1. Condition" in c.text for t in parsed_docx.tables for r in t.rows for c in r.cells)
    assert any("Section 4.2" in c.text for t in parsed_docx.tables for r in t.rows for c in r.cells)

    xlsx_bytes, xlsx_name = export_issue_tracker_xlsx(report, auditor_label="@auditor_lead", ref_id="IA-WP-TEST-01")
    assert xlsx_name == "IA-WP-TEST-01_Tracker.xlsx"
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws["A2"].value == "IA-WP-TEST-01"
    assert "Operational Risk" in ws["D2"].value
    assert ws["E2"].value == "High"
    assert "Section 4.2" in ws["H2"].value


def test_security_access_control_and_confidential_pdf_upload(tmp_path: Path) -> None:
    logger = setup_logging(tmp_path / "audit.log")
    ac = AccessController(
        allowed_user_ids=[111],
        admin_user_ids=[999],
        uploader_user_ids=[222],
        allow_authorized_uploads=False,
        logger=logger,
    )
    assert ac.is_authorized(111) is True
    assert ac.can_upload(111) is False
    assert ac.can_upload(222) is True
    assert ac.can_upload(999) is True
    assert ac.is_authorized(555) is False

    assert sanitize_pdf_filename("../../etc/passwd") == "passwd.pdf"

    # End-to-end confidential PDF upload handler test (raw PDF deleted after ingest!)
    sample_dir = tmp_path / "src_pdfs"
    sample_pdfs = create_all_samples(sample_dir)
    raw_pdf_bytes = sample_pdfs[0].read_bytes()

    kb_dir = tmp_path / "kb_disk"
    kb_dir.mkdir()
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=True,
        delete_raw_pdf_after_ingest=True,
        delete_uploaded_pdf_message=True,
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "kb.db",
        log_file=tmp_path / "bot.log",
    )
    store = KnowledgeBaseStore(db_path=settings.db_path, embedding_client=EmbeddingClient())
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    access = AccessController(
        settings.allowed_user_ids,
        settings.admin_user_ids,
        allow_authorized_uploads=True,
        logger=logger,
    )
    bot = AuditTelegramBot(settings, access, store, engine, logger)

    status_msg = SimpleNamespace(edit_text=AsyncMock())
    upload_msg = SimpleNamespace(
        document=SimpleNamespace(file_id="f1", file_name="Secret_Cash_SOP.pdf", mime_type="application/pdf", file_size=len(raw_pdf_bytes)),
        reply_text=AsyncMock(return_value=status_msg),
        delete=AsyncMock(),
    )
    upload_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=1001, username="auditor1"),
        effective_message=upload_msg,
    )

    async def fake_download(custom_path: str) -> None:
        Path(custom_path).write_bytes(raw_pdf_bytes)

    fake_ctx = SimpleNamespace(
        bot=SimpleNamespace(get_file=AsyncMock(return_value=SimpleNamespace(download_to_drive=AsyncMock(side_effect=fake_download))))
    )
    asyncio.run(bot.handle_pdf_upload(upload_update, fake_ctx, wait_for_completion=True))

    # Indexed in DB, raw file NOT kept in knowledge_base/, chat attachment delete attempted
    assert any(d.filename == "Secret_Cash_SOP.pdf" for d in store.list_documents())
    assert list(kb_dir.glob("*.pdf")) == []
    upload_msg.delete.assert_awaited_once()
    assert "Confidential Document Indexed" in status_msg.edit_text.call_args.args[0]


def test_telegram_handlers_auth_exports_and_splitter(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge_base"
    create_all_samples(kb_dir)
    logger = setup_logging(tmp_path / "bot.log")
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "kb.db",
        log_file=tmp_path / "bot.log",
    )
    store = KnowledgeBaseStore(db_path=settings.db_path, embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    access = AccessController(settings.allowed_user_ids, settings.admin_user_ids, logger=logger)
    bot = AuditTelegramBot(settings, access, store, engine, logger)

    # Unauthorized user blocked
    unauth_msg = SimpleNamespace(text="Teller held 850,000 cash overnight", reply_text=AsyncMock())
    unauth_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=7777, username="intruder"),
        effective_message=unauth_msg,
        effective_chat=SimpleNamespace(send_action=AsyncMock()),
    )
    asyncio.run(bot.handle_finding_message(unauth_update, SimpleNamespace(args=[])))
    assert "Access Denied" in unauth_msg.reply_text.call_args.args[0]

    # Authorized auditor query + export_docx
    auth_msg = SimpleNamespace(
        text="Teller held ETB 850,000 cash overnight without dual custody.",
        reply_text=AsyncMock(),
        reply_document=AsyncMock(),
    )
    auth_update = SimpleNamespace(
        effective_user=SimpleNamespace(id=1001, username="auditor1"),
        effective_message=auth_msg,
        effective_chat=SimpleNamespace(send_action=AsyncMock()),
    )
    asyncio.run(bot.handle_finding_message(auth_update, SimpleNamespace(args=[])))
    assert "<b>1. Condition</b>" in auth_msg.reply_text.call_args.args[0]
    assert auth_msg.reply_text.call_args.kwargs["reply_markup"] is not None

    asyncio.run(bot.cmd_export_docx(auth_update, SimpleNamespace(args=[])))
    auth_msg.reply_document.assert_awaited_once()

    long_text = "\n\n".join(["Paragraph " + ("x" * 900) for _ in range(7)])
    parts = split_telegram_message(long_text, limit=4000)
    assert len(parts) >= 2
    assert all(len(p) <= 4000 for p in parts)


def test_supabase_rest_backend_and_admin_alias(tmp_path: Path, monkeypatch) -> None:
    # Verify ADMIN_TELEGRAM_ID alias works alongside ALLOWED_USER_IDS
    monkeypatch.setenv("ADMIN_TELEGRAM_ID", "336997351")
    monkeypatch.setenv("ALLOWED_USER_IDS", "5115194570")
    monkeypatch.setenv("SUPABASE_API_URL", "https://example.supabase.co/rest/v1/")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test")
    s = Settings.from_env()
    assert 336997351 in s.admin_user_ids
    assert 336997351 in s.allowed_user_ids
    assert 5115194570 in s.allowed_user_ids
    assert s.supabase_api_url == "https://example.supabase.co/rest/v1"

    # In-memory mock PostgREST state
    docs_db: list[dict] = []
    chunks_db: list[dict] = []
    meta_db: dict[str, str] = {}
    seq = {"doc": 0, "chunk": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        table = request.url.path.split("/")[-1]
        params = dict(request.url.params)
        if table == "documents":
            if request.method == "GET":
                return httpx.Response(200, json=docs_db)
            if request.method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                seq["doc"] += 1
                row = {"doc_id": seq["doc"], **body}
                docs_db.append(row)
                return httpx.Response(201, json=[row])
            if request.method == "DELETE":
                fname = params.get("filename", "").removeprefix("eq.")
                removed = [d for d in docs_db if d["filename"] == fname]
                docs_db[:] = [d for d in docs_db if d["filename"] != fname]
                rem_ids = {d["doc_id"] for d in removed}
                chunks_db[:] = [c for c in chunks_db if c["doc_id"] not in rem_ids]
                return httpx.Response(200, json=removed)
        if table == "chunks":
            if request.method == "GET":
                offset = int(params.get("offset", "0"))
                limit = int(params.get("limit", "1000"))
                return httpx.Response(200, json=chunks_db[offset : offset + limit])
            if request.method == "POST":
                items = json.loads(request.content.decode("utf-8"))
                for item in items:
                    seq["chunk"] += 1
                    chunks_db.append({"chunk_id": seq["chunk"], **item})
                return httpx.Response(201, json=[])
        if table == "kb_meta":
            if request.method == "GET":
                k = params.get("key", "").removeprefix("eq.")
                if k in meta_db:
                    return httpx.Response(200, json=[{"key": k, "value": meta_db[k]}])
                return httpx.Response(200, json=[])
            if request.method == "POST":
                body = json.loads(request.content.decode("utf-8"))
                meta_db[body["key"]] = body["value"]
                return httpx.Response(201, json=[body])
        return httpx.Response(404, json={"error": "not found"})

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    store = KnowledgeBaseStore(
        db_path=tmp_path / "unused.db",
        embedding_client=EmbeddingClient(),
        supabase_api_url="https://example.supabase.co/rest/v1/",
        supabase_secret_key="sb_secret_test",
        encryptor=ChunkEncryptor("sb-passphrase"),
        http_client=mock_http,
    )
    assert store.backend_name == "supabase"

    pdfs = create_all_samples(tmp_path / "pdfs")
    store.ingest_pdf_file(pdfs[0], source_type="telegram")
    assert len(store.list_documents()) == 1
    assert chunks_db[0]["content"].startswith("enc:v1:")

    hits = store.search("Teller cash drawer ETB 500,000 overnight", top_k=3)
    assert hits
    assert "4.2" in hits[0].section_heading
    assert store.delete_document(pdfs[0].name) is True
    assert store.list_documents() == []


def test_web_portal_browser_ocr_ingest_and_passcode_auth(tmp_path: Path) -> None:
    import tornado.testing
    import tornado.web
    from src.web_portal import build_web_handlers

    logger = setup_logging(tmp_path / "portal.log")
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        admin_upload_passcode="BankAuditSecret2026",
        db_path=tmp_path / "portal_kb.db",
        log_file=tmp_path / "portal.log",
    )
    store = KnowledgeBaseStore(db_path=settings.db_path, embedding_client=EmbeddingClient())
    app = tornado.web.Application(build_web_handlers(settings, store, logger))

    async def _run_portal_checks() -> None:
        server = app.listen(0, address="127.0.0.1")
        port = list(server._sockets.values())[0].getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        try:
            async with httpx.AsyncClient(base_url=base) as client:
                r_health = await client.get("/health")
                assert r_health.status_code == 200
                assert r_health.text == "OK"

                r_page = await client.get("/admin-upload")
                assert r_page.status_code == 200
                assert "Browser-Side OCR" in r_page.text

                # Reject missing/wrong passcode
                r_unauth = await client.get("/api/docs", headers={"X-Admin-Passcode": "wrong"})
                assert r_unauth.status_code == 401

                # Ingest browser-extracted pages
                payload = {
                    "filename": "Staff_Credit_Guideline.pdf",
                    "doc_title": "Staff Credit Facility Allocation Guideline",
                    "pages": [
                        {
                            "page_number": 1,
                            "text": "Section 3.1: Staff Eligibility\nPermanent employees with 2 years of service are eligible for staff housing loan facilities up to 5x annual gross salary.",
                            "ocr_used": True,
                        }
                    ],
                }
                r_ing = await client.post(
                    "/api/ingest-pages",
                    headers={"X-Admin-Passcode": "BankAuditSecret2026"},
                    json=payload,
                )
                assert r_ing.status_code == 200
                body = r_ing.json()
                assert body["ok"] is True
                assert body["ocr_pages"] == 1
                assert body["chunk_count"] >= 1

                # Verify searchable
                hits = store.search("staff housing loan 5x annual gross salary", top_k=3)
                assert hits
                assert "Section 3.1" in hits[0].section_heading
                assert hits[0].page_number == 1

                # Verify list + delete
                r_list = await client.get("/api/docs", headers={"X-Admin-Passcode": "BankAuditSecret2026"})
                assert len(r_list.json()["documents"]) == 1

                # Rename via PATCH /api/docs
                r_ren = await client.patch(
                    "/api/docs",
                    headers={"X-Admin-Passcode": "BankAuditSecret2026"},
                    json={
                        "filename": "Staff_Credit_Guideline.pdf",
                        "doc_title": "Staff Credit Facility Allocation Guideline (Edition 1)",
                    },
                )
                assert r_ren.status_code == 200
                assert r_ren.json()["renamed"] is True
                renamed_hits = store.search("staff housing loan 5x annual gross salary", top_k=3)
                assert renamed_hits[0].doc_title == "Staff Credit Facility Allocation Guideline (Edition 1)"

                r_del = await client.delete(
                    "/api/docs",
                    params={"filename": "Staff_Credit_Guideline.pdf"},
                    headers={"X-Admin-Passcode": "BankAuditSecret2026"},
                )
                assert r_del.json()["deleted"] is True
        finally:
            server.stop()

    asyncio.run(_run_portal_checks())


def test_cover_page_ocr_noise_title_detection() -> None:
    from src.pdf_processor import _detect_title_from_text

    noisy_staff_cover = (
        "wad - BR\n£11 -\nill\nTi ny nF T5d\nhi\nal\nil\n|\n"
        "| \\ STAFF CREDIT FACILITY ALLOCATION\n"
        "“1 \\ AND PRIORITIZATION GUIDELINE\n"
    )
    t1 = _detect_title_from_text(
        "Staff_Credit_Facility_Allocation_And_Prioritization_Guidelene_._Nov._3.2026.pdf",
        noisy_staff_cover,
    )
    assert "wad" not in t1.lower()
    assert "STAFF CREDIT FACILITY ALLOCATION" in t1
    assert "GUIDELINE" in t1

    noisy_branch_cover = "A BRANCH OPERATIONS PROCEDURE\ni (Second Edition)\ni ef 0):\n| December, 2023\n"
    t2 = _detect_title_from_text("Branch_Operations_Procedure_2nd_Edition_1_.pdf", noisy_branch_cover)
    assert "BRANCH OPERATIONS PROCEDURE" in t2
    assert "Second Edition" in t2


def test_smart_clarification_clickable_buttons_and_bulleted_formatting(tmp_path: Path) -> None:
    from src.audit_engine import ClarificationRequest
    from src.bot import AuditTelegramBot
    from src.llm_client import LLMProvider
    from src.security import AccessController

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)

    store = KnowledgeBaseStore(db_path=tmp_path / "clarify.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)

    class ClarifyingMockLLM(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            if "Should we ask the auditor" in user_prompt:
                return json.dumps(
                    {
                        "needs_clarification": True,
                        "question": "Which type of transfer occurred without securing customer/authorized signature?",
                        "choices": [
                            "Account-to-Account Transfer",
                            "RTGS Transfer",
                            "Account-to-GL Transfer",
                            "Cheque / Cash Transfer",
                        ],
                    }
                )
            return json.dumps(
                {
                    "condition": "An RTGS transfer was processed without securing customer signature.",
                    "criteria": [
                        "Branch Operations Procedure (Second Edition) — Section 4.1, Page 1: Dual verification & customer signature required prior to posting.",
                        "Branch Operations Procedure (Second Edition) — Section 4.2, Page 1: Teller / Maker limits must be verified.",
                    ],
                    "root_cause": [
                        "Maker processed transfer without signature check.",
                        "Supervisor bypassed secondary authorization.",
                    ],
                    "risk_type": "Operational Risk & Fraud / Internal Control Risk",
                    "risk_severity": "High — Unauthorized outgoing transfer exposure.",
                    "control_gap": "Operating Effectiveness Failure — Existing signature verification control was bypassed.",
                    "potential_impact": [
                        "Direct financial loss from unauthorized fund transfer.",
                        "Customer dispute and regulatory sanction risk.",
                    ],
                    "recommendation": [
                        {
                            "Action": "Enforce mandatory signature verification & checker sign-off before RTGS release.",
                            "Owner": "Branch Manager",
                            "Timeline": "Immediate (0-7 days)",
                        },
                        {
                            "Action": "Obtain retroactive customer confirmation for affected transfers.",
                            "Owner": "Operations Manager",
                            "Timeline": "Short-term (15 days)",
                        },
                    ],
                    "verification_evidence": [
                        "Signed customer transfer voucher",
                        "Core banking checker approval log",
                    ],
                }
            )

    engine = AuditEngine(store=store, llm=ClarifyingMockLLM(), top_k=4, min_relevance_score=0.01)
    logger = setup_logging(tmp_path / "clarify.log")
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "clarify.db",
        log_file=tmp_path / "clarify.log",
    )
    access = AccessController(allowed_user_ids={1001}, admin_user_ids={9001}, logger=logger)
    bot = AuditTelegramBot(settings, access, store, engine, logger)

    class _FakeUser:
        def __init__(self, uid: int) -> None:
            self.id = uid
            self.username = "auditor"

    class _FakeChat:
        async def send_action(self, action: str) -> None:
            return None

    class _FakeMessage:
        def __init__(self, text: str) -> None:
            self.text = text
            self.replies: list[tuple[str, object]] = []
            self.edits: list[str] = []

        async def reply_text(self, text: str, **kwargs) -> None:
            self.replies.append((text, kwargs.get("reply_markup")))

        async def edit_text(self, text: str, **kwargs) -> None:
            self.edits.append(text)

    class _FakeUpdate:
        def __init__(self, uid: int, text: str) -> None:
            self.effective_user = _FakeUser(uid)
            self.effective_chat = _FakeChat()
            self.effective_message = _FakeMessage(text)
            self.callback_query = None

    async def _run() -> None:
        # 1. Ambiguous finding triggers clickable clarification buttons
        upd = _FakeUpdate(1001, "transfer without securing signature")
        await bot.handle_finding_message(upd, SimpleNamespace(args=[]))
        assert len(upd.effective_message.replies) == 1
        prompt_txt, markup = upd.effective_message.replies[0]
        assert "Quick Audit Clarification Needed" in prompt_txt
        assert markup is not None
        flat_callbacks = [btn.callback_data for row in markup.inline_keyboard for btn in row]
        assert "clarify:0" in flat_callbacks
        assert "clarify:1" in flat_callbacks
        assert "clarify:all" in flat_callbacks

        # 2. Clicking "clarify:1" (RTGS Transfer) produces numbered/bulleted 9-section report
        cb_msg = _FakeMessage("")

        class _FakeCBQuery:
            data = "clarify:1"
            message = cb_msg

            async def answer(self) -> None:
                return None

        cb_upd = SimpleNamespace(
            effective_user=_FakeUser(1001),
            effective_chat=_FakeChat(),
            effective_message=cb_msg,
            callback_query=_FakeCBQuery(),
        )
        await bot.handle_clarify_callback(cb_upd, SimpleNamespace())
        assert cb_msg.edits and "RTGS Transfer" in cb_msg.edits[0]
        assert len(cb_msg.replies) == 1
        report_html, export_markup = cb_msg.replies[0]
        assert "1. Branch Operations Procedure" in report_html
        assert "• Maker processed transfer" in report_html
        assert "1. Action:" in report_html and "◦ Owner:" in report_html
        assert "☐ Signed customer transfer voucher" in report_html
        assert export_markup is not None

    asyncio.run(_run())


def test_power_upgrades_cache_multi_search_verification_and_memo(tmp_path: Path) -> None:
    from src.bot import AuditTelegramBot
    from src.llm_client import LLMProvider
    from src.security import AccessController

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)

    store = KnowledgeBaseStore(db_path=tmp_path / "power.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)

    # 1. Cached multi-query search + neighbor stitching
    hits1 = store.search_multi(["teller cash limit overnight", "EOD drawer vault custody"], top_k=4, stitch_neighbors=True)
    assert hits1
    assert store._cache_bm25 is not None
    # Cache automatically invalidates on rename
    first_fn = store.list_documents()[0].filename
    assert store.rename_document(first_fn, "Branch Cash Operations Procedure (Edition 2)") is True
    assert store._cache_bm25 is None

    # 2. 2-pass citation verification + Deep-Dive + Management Memo callback
    class PowerMockLLM(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            if "Search Strategist" in system_prompt:
                return json.dumps(["teller cash holding limit EOD vault", "dual custody drawer overnight"])
            if "Strict Internal Audit Citation" in system_prompt:
                return json.dumps(
                    {
                        "verified_criteria": (
                            "1. Branch Cash Operations Procedure (Edition 2) — Section 4.2, Page 1\n"
                            "  • Requirement: Verified max intraday teller limit ETB 500,000 and mandatory EOD vault transfer."
                        )
                    }
                )
            if "Senior Audit Writer" in system_prompt:
                return "MEMO TO: Branch Manager\nFROM: Internal Audit\nSUBJECT: Excess Teller Cash Held Overnight"
            if "Should we ask the auditor" in user_prompt:
                return json.dumps({"needs_clarification": False})
            return json.dumps(
                {
                    "condition": "Teller held ETB 850,000 overnight.",
                    "criteria": "Draft citation before 2nd pass verification.",
                    "root_cause": "• Weak EOD supervision.",
                    "risk_type": "Operational Risk",
                    "risk_severity": "High — Excess cash exposure.",
                    "control_gap": "Operating Effectiveness Failure — Vault lock bypassed.",
                    "potential_impact": "• Potential cash loss.",
                    "recommendation": "1. Enforce EOD vault lock.\n  ◦ Owner: Branch Manager\n  ◦ Timeline: Immediate",
                    "verification_evidence": "☐ Vault Dual-Custody Register",
                }
            )

    engine = AuditEngine(store=store, llm=PowerMockLLM(), top_k=6, min_relevance_score=0.01)
    logger = setup_logging(tmp_path / "power.log")
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "power.db",
        log_file=tmp_path / "power.log",
    )
    access = AccessController(allowed_user_ids={1001}, admin_user_ids={9001}, logger=logger)
    bot = AuditTelegramBot(settings, access, store, engine, logger)

    class _FakeUser:
        id = 1001
        username = "auditor"

    class _FakeChat:
        async def send_action(self, action: str) -> None:
            return None

    class _FakeMsg:
        def __init__(self, text: str) -> None:
            self.text = text
            self.replies: list[tuple[str, object]] = []

        async def reply_text(self, text: str, **kwargs) -> None:
            self.replies.append((text, kwargs.get("reply_markup")))

    async def _run() -> None:
        upd = SimpleNamespace(
            effective_user=_FakeUser(),
            effective_chat=_FakeChat(),
            effective_message=_FakeMsg("Teller held ETB 850,000 overnight in teller drawer without vault lock."),
            callback_query=None,
        )
        await bot.handle_finding_message(upd, SimpleNamespace(args=[]))
        report_html, markup = upd.effective_message.replies[0]
        assert "Verified max intraday teller limit ETB 500,000" in report_html
        cbs = [btn.callback_data for row in markup.inline_keyboard for btn in row]
        assert "audit_deep" in cbs and "audit_memo" in cbs

        # Click Deep-Dive All Books
        cb_msg = _FakeMsg("")
        await bot.handle_audit_action_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_chat=_FakeChat(),
                effective_message=cb_msg,
                callback_query=SimpleNamespace(data="audit_deep", message=cb_msg, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        assert "Deep-Dive Cross-Book Analysis" in cb_msg.replies[0][0]

        # Click Management Memo
        cb_msg2 = _FakeMsg("")
        await bot.handle_audit_action_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_chat=_FakeChat(),
                effective_message=cb_msg2,
                callback_query=SimpleNamespace(data="audit_memo", message=cb_msg2, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        assert "MEMO TO: Branch Manager" in cb_msg2.replies[0][0]

    asyncio.run(_run())


def test_multi_finding_batch_working_paper_and_row_tracker(tmp_path: Path) -> None:
    from src.audit_engine import AuditReport
    from src.bot import AuditTelegramBot
    from src.security import AccessController

    r1 = AuditReport(
        condition="Teller drawer exceeded intraday cash limit.",
        criteria="Branch Operations Procedure (Edition 2) — Section 4.2, Page 15",
        root_cause="• Missing EOD vault verification.",
        risk_type="Operational Risk",
        risk_severity="High — Excess cash theft exposure.",
        control_gap="Operating Effectiveness Failure — Dual custody bypassed.",
        potential_impact="• Direct cash loss up to ETB 850,000.",
        recommendation="1. Enforce EOD vault lock.",
        verification_evidence="☐ Vault Register",
        retrieved_chunks=[],
    )
    r2 = AuditReport(
        condition="Outgoing RTGS transfer posted without customer signature.",
        criteria="Branch Operations Procedure (Edition 2) — Section 6.4, Page 42",
        root_cause="• Maker skipped signature verification.",
        risk_type="Fraud / Internal Control Risk",
        risk_severity="Medium — Unauthorized transfer risk.",
        control_gap="Operating Effectiveness Failure — Checker did not inspect voucher.",
        potential_impact="• Potential customer dispute and reimbursement liability.",
        recommendation="1. Enforce specimen signature check before RTGS release.",
        verification_evidence="☐ Signed RTGS voucher & checker log",
        retrieved_chunks=[],
    )

    docx_bytes, docx_name = export_working_paper_docx([r1, r2], auditor_label="@auditor", ref_id="IA-BATCH")
    assert docx_name == "IA-BATCH_2_Findings.docx"
    parsed_doc = Document(io.BytesIO(docx_bytes))
    doc_text = "\n".join(p.text for p in parsed_doc.paragraphs)
    assert "CONSOLIDATED REPORT" in doc_text
    assert "FINDING 1 OF 2" in doc_text and "FINDING 2 OF 2" in doc_text

    xlsx_bytes, xlsx_name = export_issue_tracker_xlsx([r1, r2], auditor_label="@auditor", ref_id="IA-BATCH")
    assert xlsx_name == "IA-BATCH_Tracker_2_Findings.xlsx"
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb["Audit Issue Tracker"]
    assert ws.cell(row=2, column=1).value == "IA-BATCH-01"
    assert ws.cell(row=3, column=1).value == "IA-BATCH-02"
    assert ws.cell(row=2, column=5).value == "High"
    assert ws.cell(row=3, column=5).value == "Medium"
    assert "Summary & Citations" in wb.sheetnames

    # Verify Telegram batch_add / batch_xlsx / batch_clear callbacks
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    store = KnowledgeBaseStore(db_path=tmp_path / "b.db", embedding_client=EmbeddingClient())
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    logger = setup_logging(tmp_path / "b.log")
    settings = Settings(
        telegram_bot_token="test-token",
        allowed_user_ids={1001},
        admin_user_ids={9001},
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "b.db",
        log_file=tmp_path / "b.log",
    )
    bot = AuditTelegramBot(settings, AccessController({1001}, {9001}, logger=logger), store, engine, logger)

    class _FakeUser:
        id = 1001
        username = "auditor"

    class _FakeMsg:
        def __init__(self, mid: int) -> None:
            self.message_id = mid
            self.docs: list[str] = []
            self.edited_markup = None

        async def edit_reply_markup(self, reply_markup=None) -> None:
            self.edited_markup = reply_markup

        async def reply_document(self, document, caption: str = "") -> None:
            self.docs.append(caption)

    async def _run_batch() -> None:
        m1 = _FakeMsg(101)
        bot._message_reports[101] = r1
        bot._last_reports[1001] = r1
        await bot.handle_batch_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_message=m1,
                callback_query=SimpleNamespace(data="batch_add", message=m1, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        m2 = _FakeMsg(102)
        bot._message_reports[102] = r2
        bot._last_reports[1001] = r2
        await bot.handle_batch_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_message=m2,
                callback_query=SimpleNamespace(data="batch_add", message=m2, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        assert len(bot._audit_baskets[1001]) == 2
        cbs = [b.callback_data for row in m2.edited_markup.inline_keyboard for b in row]
        assert "batch_docx" in cbs and "batch_xlsx" in cbs

        await bot.handle_batch_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_message=m2,
                callback_query=SimpleNamespace(data="batch_xlsx", message=m2, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        assert "2 Findings" in m2.docs[0]

        await bot.handle_batch_callback(
            SimpleNamespace(
                effective_user=_FakeUser(),
                effective_message=m2,
                callback_query=SimpleNamespace(data="batch_clear", message=m2, answer=AsyncMock()),
            ),
            SimpleNamespace(),
        )
        assert 1001 not in bot._audit_baskets

    asyncio.run(_run_batch())

    # Verify well-explained findings skip clarification automatically
    from src.llm_client import LLMProvider
    from src.pdf_processor import _strip_ocr_edge_noise
    assert _strip_ocr_edge_noise("i Fund Management Procedure") == "Fund Management Procedure"
    assert _strip_ocr_edge_noise("Liquidity Management Procedure Manual - : Version - 2 :") == "Liquidity Management Procedure Manual - Version - 2"

    class _NeverAskMockLLM(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            raise AssertionError("LLM clarification should not be called for clear detailed findings")

    skip_engine = AuditEngine(store=store, llm=_NeverAskMockLLM(), top_k=6, min_relevance_score=0.01)
    assert skip_engine.check_clarification(
        "During surprise cash count, teller drawer had a cash shortage of Birr 15,000 and had not balanced EOD cash"
    ) is None
    assert skip_engine.check_clarification("RTGS transfer processed without customer signature") is None


def test_dual_llm_fallback_and_embedding_quota_circuit_breaker(tmp_path: Path) -> None:
    import numpy as np
    from src.llm_client import FallbackLLMClient, LLMProvider, build_llm_client

    primary_calls = {"n": 0}

    class _RateLimitedPrimary(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            primary_calls["n"] += 1
            raise RuntimeError("429 RESOURCE_EXHAUSTED quota limit")

    class _HealthyFallback(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            return "FALLBACK_OK"

    client = FallbackLLMClient(_RateLimitedPrimary(), _HealthyFallback(), "gemini", "groq")
    assert client.generate("sys", "usr") == "FALLBACK_OK"
    assert client.generate("sys", "usr") == "FALLBACK_OK"  # skips primary during 60s cooldown
    assert primary_calls["n"] == 1

    # build_llm_client wires FallbackLLMClient when both keys are present
    s = Settings(
        telegram_bot_token="tok",
        llm_provider="gemini",
        gemini_api_key="gem-test-key",
        groq_api_key="groq-test-key",
    )
    built = build_llm_client(s)
    assert isinstance(built, FallbackLLMClient)
    assert built.primary_name == "gemini" and built.fallback_name == "groq"

    # Embedding client caches query vectors and opens 60s circuit breaker on 429 without crashing search
    emb = EmbeddingClient()
    call_counter = {"n": 0}

    class _FakeEmbClient:
        pass

    emb._client = _FakeEmbClient()

    def _fake_embed_batch(texts, task_type, batch_size=64, max_retries=2):
        call_counter["n"] += 1
        if "quota_trigger" in texts[0]:
            emb._trip_cooldown(60.0)
            return None
        v = np.ones(8, dtype=np.float32)
        v /= np.linalg.norm(v)
        return [v for _ in texts]

    emb._embed_batch = _fake_embed_batch  # type: ignore[method-assign]
    v1 = emb.embed_query("teller cash shortage")
    v2 = emb.embed_query("teller cash shortage")  # cached!
    assert v1 is not None and v2 is not None
    assert call_counter["n"] == 1

    # Trigger 429 cooldown -> next call skips API cleanly without crashing
    assert emb.embed_query("quota_trigger") is None
    assert emb._in_cooldown() is True
    assert emb.embed_query("new query during cooldown") is None

    # Verify backfill_missing_embeddings works cleanly on partial vectors
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)
    store_lex = KnowledgeBaseStore(db_path=tmp_path / "bf.db", embedding_client=EmbeddingClient())
    store_lex.sync_directory(kb_dir)
    emb._cooldown_until = 0.0
    store_lex.embedding_client = emb
    bf = store_lex.backfill_missing_embeddings(max_chunks=200, batch_size=20)
    assert bf["updated"] > 0 and bf["remaining"] == 0 and bf["status"] == "complete"
    hits = store_lex.search("teller cash limit overnight", top_k=3)
    assert hits and hits[0].semantic_score > 0


def test_telegram_mini_app_init_data_auth_analyzer_batch_and_export(tmp_path: Path) -> None:
    import hashlib
    import hmac
    import time
    from urllib.parse import urlencode
    import tornado.testing
    import tornado.web
    from src.llm_client import LLMProvider
    from src.security import AccessController, verify_telegram_init_data
    from src.web_portal import build_web_handlers

    bot_token = "123456:ABC-DEF-TEST-TOKEN"

    def _make_init_data(uid: int, username: str, age_offset: int = 0) -> str:
        auth_date = int(time.time()) + age_offset
        user_json = json.dumps({"id": uid, "username": username, "first_name": username}, separators=(",", ":"))
        pairs = sorted([("auth_date", str(auth_date)), ("query_id", "AAHdF6IQAAAAAN0XohDhrOrc"), ("user", user_json)])
        check_string = "\n".join(f"{k}={v}" for k, v in pairs)
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        sig = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        return urlencode(pairs + [("hash", sig)])

    valid_auditor_init = _make_init_data(1001, "auditor_user")
    valid_admin_init = _make_init_data(9001, "admin_user")
    bad_user_init = _make_init_data(9999, "intruder")

    parsed = verify_telegram_init_data(valid_auditor_init, bot_token)
    assert parsed is not None and parsed["user_id"] == 1001 and parsed["username"] == "auditor_user"
    assert verify_telegram_init_data(valid_auditor_init + "tamper", bot_token) is None
    assert verify_telegram_init_data(_make_init_data(1001, "old", age_offset=-100000), bot_token) is None

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)
    store = KnowledgeBaseStore(db_path=tmp_path / "mini.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)

    class _MiniMockLLM(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            if "Strict Internal Audit Citation" in system_prompt:
                return json.dumps({"verified_criteria": "1. Branch Operations Manual — Page 1\n  • Requirement: Overnight cash limit ETB 500,000."})
            if "Senior Audit Writer" in system_prompt:
                return "MEMO TO: Branch Manager\nSUBJECT: Excess Cash Held Overnight"
            if "Should we ask the auditor" in user_prompt:
                return json.dumps({"needs_clarification": False})
            return json.dumps(
                {
                    "condition": "Teller held ETB 850,000 overnight.",
                    "criteria": "1. Branch Operations Manual — Page 1",
                    "root_cause": "• Weak EOD supervision.",
                    "risk_type": "Operational Risk",
                    "risk_severity": "High — Excess overnight cash.",
                    "control_gap": "Operating Effectiveness Failure — Vault transfer skipped.",
                    "potential_impact": "• Cash loss exposure.",
                    "recommendation": "1. Enforce EOD vault lock.\n  ◦ Owner: Branch Manager\n  ◦ Timeline: Immediate",
                    "verification_evidence": "☐ Vault Dual-Custody Log",
                }
            )

    engine = AuditEngine(store=store, llm=_MiniMockLLM(), top_k=6, min_relevance_score=0.01)
    logger = setup_logging(tmp_path / "mini.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="secret-pass",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "mini.db",
        log_file=tmp_path / "mini.log",
    )
    access = AccessController(
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        logger=logger,
    )

    async def _run_http() -> None:
        app = tornado.web.Application(build_web_handlers(settings, store, logger, access=access, engine=engine))
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"
        try:
            import urllib.request
            import urllib.error

            def _req(path: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None):
                r = urllib.request.Request(f"{base}{path}", data=body, method=method, headers=headers or {})
                try:
                    with urllib.request.urlopen(r, timeout=10) as resp:
                        return resp.status, resp.read()
                except urllib.error.HTTPError as e:
                    return e.code, e.read()

            st, html_bytes = await asyncio.to_thread(_req, "/mini-app")
            assert st == 200 and b"telegram-web-app.js" in html_bytes

            # Intruder blocked
            st_bad, _ = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": bad_user_init})
            assert st_bad == 403

            # Auditor allowed on /api/me, /api/analyze, /api/memo, /api/export, blocked on admin delete
            st_me, raw_me = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": valid_auditor_init})
            assert st_me == 200
            me = json.loads(raw_me)
            assert me["user_id"] == 1001 and me["is_admin"] is False and me["can_upload"] is False

            st_del, _ = await asyncio.to_thread(_req, "/api/docs?filename=x.pdf", "DELETE", {"X-Telegram-Init-Data": valid_auditor_init})
            assert st_del == 403

            st_an, raw_an = await asyncio.to_thread(
                _req,
                "/api/analyze",
                "POST",
                {"X-Telegram-Init-Data": valid_auditor_init, "Content-Type": "application/json"},
                json.dumps({"finding": "Teller held ETB 850,000 overnight without supervisor sign off"}).encode(),
            )
            assert st_an == 200
            an = json.loads(raw_an)
            assert an["type"] == "report" and an["report"]["risk_type"] == "Operational Risk" and len(an["sources"]) > 0

            st_memo, raw_memo = await asyncio.to_thread(
                _req,
                "/api/memo",
                "POST",
                {"X-Telegram-Init-Data": valid_auditor_init, "Content-Type": "application/json"},
                json.dumps({"report": an["report"]}).encode(),
            )
            assert st_memo == 200 and "MEMO TO:" in json.loads(raw_memo)["memo"]

            st_exp, docx_bytes = await asyncio.to_thread(
                _req,
                "/api/export",
                "POST",
                {"X-Telegram-Init-Data": valid_auditor_init, "Content-Type": "application/json"},
                json.dumps({"format": "docx", "reports": [an["report"], an["report"]]}).encode(),
            )
            assert st_exp == 200 and docx_bytes[:2] == b"PK"

            # Admin initData shows is_admin=True
            st_adm, raw_adm = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": valid_admin_init})
            assert st_adm == 200 and json.loads(raw_adm)["is_admin"] is True
        finally:
            server.stop()

    asyncio.run(_run_http())


def test_annex_schedule_extraction_docx_table_and_xlsx_tab(tmp_path: Path) -> None:
    import io
    from docx import Document
    from openpyxl import load_workbook
    from src.exporter import export_issue_tracker_xlsx, export_working_paper_docx
    from src.llm_client import LLMProvider

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)
    store = KnowledgeBaseStore(db_path=tmp_path / "annex.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)

    class _AnnexMockLLM(LLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
            if "Strict Internal Audit Citation" in system_prompt:
                return json.dumps(
                    {"verified_criteria": "1. Branch Operations Manual — Page 1\n  • Requirement: Daily suspense clearing."}
                )
            return json.dumps(
                {
                    "condition": "Unreconciled suspense GL entries aged up to 45 days.",
                    "criteria": "1. Branch Operations Manual — Page 1",
                    "root_cause": "• Weak daily suspense review.",
                    "risk_type": "Operational Risk",
                    "risk_severity": "High — Aged suspense items.",
                    "control_gap": "Operating Effectiveness Failure — Suspense clearing delayed.",
                    "potential_impact": "• Potential misstatement.",
                    "recommendation": "1. Clear aged suspense balances.\n  ◦ Owner: Branch Manager\n  ◦ Timeline: 7 days",
                    "verification_evidence": "☐ Cleared Suspense GL Listing",
                    "annex": {
                        "title": "Annex A — Suspense Account Aging Schedule",
                        "columns": [
                            "Serial No.",
                            "Branch",
                            "GL Type / Account",
                            "Dr / Cr",
                            "Amount",
                            "Date",
                            "Aging",
                            "Follow-Up Status",
                        ],
                        "rows": [
                            ["8841", "Piassa", "System Suspense 1045201", "Dr", "ETB 125,000", "2026-10-20", "45 days", "Open"],
                            ["8890", "Bole", "System Suspense 1045201", "Cr", "ETB 42,000", "2026-11-16", "18 days", "Open"],
                        ],
                    },
                }
            )

    engine = AuditEngine(store=store, llm=_AnnexMockLLM(), top_k=6, min_relevance_score=0.01)
    rep = engine.analyze_finding(
        "Suspense GL 1045201 at Piassa Branch Serial #8841 Dr ETB 125,000 dated 2026-10-20 aged 45 days Open; Bole #8890 Cr ETB 42,000 aged 18 days Open"
    )
    assert rep.annex_title == "Annex A — Suspense Account Aging Schedule"
    assert len(rep.annex_columns) == 8 and len(rep.annex_rows) == 2
    assert "Annex Schedule" in rep.to_telegram_html()

    # Verify .docx includes the Annex Schedule table
    docx_bytes, _ = export_working_paper_docx(rep, "Auditor")
    doc = Document(io.BytesIO(docx_bytes))
    all_cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    assert "8841" in all_cells and "Piassa" in all_cells and "ETB 125,000" in all_cells

    # Verify .xlsx includes dedicated "Annex Schedules" sheet
    xlsx_bytes, _ = export_issue_tracker_xlsx([rep], "Auditor")
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert "Annex Schedules" in wb.sheetnames
    ws_ax = wb["Annex Schedules"]
    ax_vals = [ws_ax.cell(row=r, column=c).value for r in range(1, 6) for c in range(1, 10)]
    assert "Serial No." in ax_vals and "8841" in ax_vals and "45 days" in ax_vals


def test_admin_only_upload_library_and_dynamic_user_admin_management(tmp_path: Path) -> None:
    import hashlib
    import hmac
    import time
    from urllib.parse import urlencode
    import tornado.httpserver
    import tornado.testing
    import tornado.web
    from src.bot import AuditTelegramBot
    from src.security import AccessController
    from src.web_portal import build_web_handlers

    bot_token = "123456:ABC-DEF-RBAC-TOKEN"

    def _make_init(uid: int, uname: str) -> str:
        pairs = sorted([
            ("auth_date", str(int(time.time()))),
            ("query_id", "AAHdF6IQAAAAAN0XohDhrOrc"),
            ("user", json.dumps({"id": uid, "username": uname, "first_name": uname}, separators=(",", ":"))),
        ])
        check = "\n".join(f"{k}={v}" for k, v in pairs)
        sec = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        sig = hmac.new(sec, check.encode("utf-8"), hashlib.sha256).hexdigest()
        return urlencode(pairs + [("hash", sig)])

    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    create_all_samples(kb_dir)
    store = KnowledgeBaseStore(db_path=tmp_path / "rbac.db", embedding_client=EmbeddingClient())
    store.sync_directory(kb_dir)
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    logger = setup_logging(tmp_path / "rbac.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="secret",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "rbac.db",
        log_file=tmp_path / "rbac.log",
    )
    access = AccessController(
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        logger=logger,
    )

    auditor_init = _make_init(1001, "auditor1")
    admin_init = _make_init(9001, "root_admin")
    new_aud_init = _make_init(555111, "new_auditor")
    new_adm_init = _make_init(555222, "new_admin")

    async def _run() -> None:
        app = tornado.web.Application(build_web_handlers(settings, store, logger, access=access, engine=engine))
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"
        try:
            import urllib.error
            import urllib.request

            def _req(path: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None):
                r = urllib.request.Request(f"{base}{path}", data=body, method=method, headers=headers or {})
                try:
                    with urllib.request.urlopen(r, timeout=10) as resp:
                        return resp.status, resp.read()
                except urllib.error.HTTPError as e:
                    return e.code, e.read()

            # 1. Auditor blocked from Upload & Library + Users APIs, and /api/me hides vector_stats
            st_me, raw_me = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": auditor_init})
            assert st_me == 200 and json.loads(raw_me)["vector_stats"] is None
            for path, meth in [("/api/docs", "GET"), ("/api/ingest-pages", "POST"), ("/api/users", "GET")]:
                st_blk, _ = await asyncio.to_thread(_req, path, meth, {"X-Telegram-Init-Data": auditor_init}, b"{}" if meth == "POST" else None)
                assert st_blk == 403

            # 2. New users initially blocked
            st_pre, _ = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": new_aud_init})
            assert st_pre == 403

            # 3. Root admin adds new Auditor (555111) + Additional Admin (555222)
            st_add1, _ = await asyncio.to_thread(
                _req, "/api/users", "POST",
                {"X-Telegram-Init-Data": admin_init, "Content-Type": "application/json"},
                json.dumps({"user_id": 555111, "role": "auditor", "label": "Abebe Auditor"}).encode(),
            )
            assert st_add1 == 200
            st_add2, _ = await asyncio.to_thread(
                _req, "/api/users", "POST",
                {"X-Telegram-Init-Data": admin_init, "Content-Type": "application/json"},
                json.dumps({"user_id": 555222, "role": "admin", "label": "Sara Admin"}).encode(),
            )
            assert st_add2 == 200

            # 4. New auditor has /api/me 200 (is_admin=False) & blocked from /api/docs
            st_na, raw_na = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": new_aud_init})
            assert st_na == 200 and json.loads(raw_na)["is_admin"] is False
            st_na_docs, _ = await asyncio.to_thread(_req, "/api/docs", "GET", {"X-Telegram-Init-Data": new_aud_init})
            assert st_na_docs == 403

            # 5. Additional Admin has /api/me (is_admin=True), /api/docs (200), and /api/users (200)
            st_nadm, raw_nadm = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": new_adm_init})
            assert st_nadm == 200 and json.loads(raw_nadm)["is_admin"] is True
            st_docs, _ = await asyncio.to_thread(_req, "/api/docs", "GET", {"X-Telegram-Init-Data": new_adm_init})
            assert st_docs == 200

            # 6. Persisted in DB across fresh AccessController reload
            reloaded = AccessController(allowed_user_ids={1001}, admin_user_ids={9001}, allow_authorized_uploads=False)
            reloaded.load_dynamic_users(store.get_rbac_users())
            assert reloaded.is_authorized(555111) and not reloaded.is_admin(555111)
            assert reloaded.is_admin(555222)

            # 7. Additional Admin revokes 555111, cannot remove root env admin 9001
            st_del, _ = await asyncio.to_thread(_req, "/api/users?user_id=555111", "DELETE", {"X-Telegram-Init-Data": new_adm_init})
            assert st_del == 200
            st_post_del, _ = await asyncio.to_thread(_req, "/api/me", "GET", {"X-Telegram-Init-Data": new_aud_init})
            assert st_post_del == 403
            st_root_del, _ = await asyncio.to_thread(_req, "/api/users?user_id=9001", "DELETE", {"X-Telegram-Init-Data": new_adm_init})
            assert st_root_del == 400

            # 8. Telegram /add_user & /remove_user handler test
            bot = AuditTelegramBot(settings, access, store, engine, logger)
            adm_msg = SimpleNamespace(reply_text=AsyncMock())
            adm_upd = SimpleNamespace(effective_user=SimpleNamespace(id=9001, username="root_admin"), effective_message=adm_msg)
            await bot.cmd_add_user(adm_upd, SimpleNamespace(args=["777888", "admin", "Dawit", "Audit"]))
            assert access.is_admin(777888)
            assert "Additional Admin" in adm_msg.reply_text.call_args.args[0]
            await bot.cmd_remove_user(adm_upd, SimpleNamespace(args=["777888"]))
            assert not access.is_authorized(777888)

            # 9. Folder upload relative_path preserves subfolder tags & avoids filename collisions
            st_f1, raw_f1 = await asyncio.to_thread(
                _req, "/api/ingest-pages", "POST",
                {"X-Telegram-Init-Data": admin_init, "Content-Type": "application/json"},
                json.dumps({
                    "filename": "Manual.pdf",
                    "relative_path": "Bank_KB/Directives/Manual.pdf",
                    "include_folder_in_title": True,
                    "file_hash": "hash_dir_1",
                    "pages": ["FX Directive 2026 Section 1.1"],
                }).encode(),
            )
            st_f2, raw_f2 = await asyncio.to_thread(
                _req, "/api/ingest-pages", "POST",
                {"X-Telegram-Init-Data": admin_init, "Content-Type": "application/json"},
                json.dumps({
                    "filename": "Manual.pdf",
                    "relative_path": "Bank_KB/Procedures/Manual.pdf",
                    "include_folder_in_title": True,
                    "file_hash": "hash_proc_2",
                    "pages": ["Branch Cash Procedure Section 2.1"],
                }).encode(),
            )
            assert st_f1 == 200 and st_f2 == 200
            f1, f2 = json.loads(raw_f1), json.loads(raw_f2)
            assert f1["filename"] == "Directives__Manual.pdf" and f1["doc_title"].startswith("[Directives]")
            assert f2["filename"] == "Procedures__Manual.pdf" and f2["doc_title"].startswith("[Procedures]")

            st_dl, raw_dl = await asyncio.to_thread(_req, "/api/docs", "GET", {"X-Telegram-Init-Data": admin_init})
            assert st_dl == 200
            hashes = {d["filename"]: d["file_hash"] for d in json.loads(raw_dl)["documents"]}
            assert hashes["Directives__Manual.pdf"] == "hash_dir_1" and hashes["Procedures__Manual.pdf"] == "hash_proc_2"
        finally:
            server.stop()

    asyncio.run(_run())


def test_multiformat_docx_xlsx_csv_extraction_and_chart_of_accounts_search(tmp_path: Path) -> None:
    from docx import Document
    from openpyxl import Workbook
    from src.pdf_processor import process_document
    from src.security import sanitize_doc_filename

    assert sanitize_doc_filename("Chart_of_Accounts.xlsx") == "Chart_of_Accounts.xlsx"
    assert sanitize_doc_filename("Updated_Branch_SOP.docx") == "Updated_Branch_SOP.docx"
    assert sanitize_doc_filename("Suspense_Mapping.csv") == "Suspense_Mapping.csv"

    kb_dir = tmp_path / "multi_kb"
    kb_dir.mkdir()

    # 1. Word (.docx) updated procedure with heading + limit table
    docx_path = kb_dir / "Updated_Cash_Procedure.docx"
    wdoc = Document()
    wdoc.add_heading("Updated Cash Holding Procedure 2026", level=1)
    wdoc.add_paragraph("Section 4.2: Grade A branches must not hold more than ETB 500,000 overnight.")
    tbl = wdoc.add_table(rows=2, cols=3)
    tbl.rows[0].cells[0].text = "Branch Grade"
    tbl.rows[0].cells[1].text = "Overnight Cash Limit"
    tbl.rows[0].cells[2].text = "Custody Rule"
    tbl.rows[1].cells[0].text = "Grade A"
    tbl.rows[1].cells[1].text = "ETB 500,000"
    tbl.rows[1].cells[2].text = "Dual Vault Key"
    wdoc.save(docx_path)

    # 2. Excel (.xlsx) Chart of Accounts
    xlsx_path = kb_dir / "Chart_of_Accounts.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Chart of Accounts"
    ws.append(["GL Code", "Account Title", "Category", "Normal Balance"])
    ws.append(["1045201", "System Suspense Account", "Asset", "Dr"])
    ws.append(["2081005", "Unclaimed Teller Overage", "Liability", "Cr"])
    wb.save(xlsx_path)

    # 3. CSV (.csv) Suspense Aging Rules
    csv_path = kb_dir / "Suspense_Aging_Matrix.csv"
    csv_path.write_text(
        "GL Code,Aging Threshold,Escalation Owner,Follow-Up Action\n"
        "1045201,> 15 days,Branch Operations Manager,Clear or escalate to Finance\n",
        encoding="utf-8",
    )

    parsed_docx = process_document(docx_path)
    parsed_xlsx = process_document(xlsx_path)
    parsed_csv = process_document(csv_path)
    assert any("ETB 500,000" in c.content and "Dual Vault Key" in c.content for c in parsed_docx.chunks)
    assert any("1045201" in c.content and "System Suspense Account" in c.content and "Columns:" in c.content for c in parsed_xlsx.chunks)
    assert any("Branch Operations Manager" in c.content for c in parsed_csv.chunks)

    store = KnowledgeBaseStore(db_path=tmp_path / "multi.db", embedding_client=EmbeddingClient())
    rep = store.sync_directory(kb_dir)
    assert set(rep.added) == {"Chart_of_Accounts.xlsx", "Suspense_Aging_Matrix.csv", "Updated_Cash_Procedure.docx"}

    hits = store.search("1045201 System Suspense Account normal balance Dr", top_k=5)
    assert any(h.filename == "Chart_of_Accounts.xlsx" for h in hits)
    hits_sop = store.search("Grade A Dual Vault Key ETB 500,000", top_k=5)
    assert any(h.filename == "Updated_Cash_Procedure.docx" for h in hits_sop)


def test_three_deliverables_master_14_sheet_xlsx_and_xlsx_to_mgmt_docx(tmp_path: Path) -> None:
    import base64
    import urllib.request
    import tornado.httpserver
    import tornado.testing
    import tornado.web
    from docx import Document
    from openpyxl import load_workbook
    from src.audit_engine import AuditReport
    from src.audit_taxonomy import AUDIT_AREA_SPECS, normalize_audit_area
    from src.exporter import (
        export_management_report_docx,
        export_master_audit_xlsx,
        export_working_paper_docx,
        parse_master_audit_xlsx,
    )
    from src.security import AccessController
    from src.web_portal import build_web_handlers

    # 1. Verify deterministic 11-area taxonomy classification
    assert normalize_audit_area("", "Vault held ETB 8,500,000 above approved cash holding limit of ETB 5,000,000") == "2. Cash Management"
    assert normalize_audit_area("", "Suspense GL 1045201 aged 45 days unreconciled") == "5. Suspense Account and GL Management"
    assert normalize_audit_area("", "Expired trade license and missing beneficial owner UBO on corporate KYC file") == "8. KYC and Account Due Diligence"
    assert normalize_audit_area("", "Import LC# LC-2026-019 expired margin coverage under UCP 600") == "10. Trade Finance (LC, CAD & Guarantees)"

    # 2. Build 3 multi-domain AuditReport findings (including domain Annex rows)
    r_cash = AuditReport(
        condition="Vault held ETB 8,500,000 against approved limit of ETB 5,000,000 on 2026-11-18.",
        criteria="Branch Operations Procedure — Section 3.1: Insured vault limit ETB 5,000,000.",
        root_cause="• Delayed CIT evacuation.",
        risk_type="Operational Risk",
        risk_severity="High — Uninsured excess cash of ETB 3,500,000.",
        control_gap="Operating Effectiveness Failure — Excess cash not evacuated.",
        potential_impact="• Financial loss above insurance ceiling.",
        recommendation="1. Arrange immediate CIT evacuation.\n  ◦ Owner Role: Branch Manager\n  ◦ Target Timeline: 2026-11-25",
        verification_evidence="☐ CIT slip and updated vault register",
        audit_area="2. Cash Management",
        finding_title="Excess Vault Cash Above Insured Limit",
        exposure_etb=3500000.0,
        action_owner="Branch Manager",
        target_due_date="2026-11-25",
        follow_up_status="Unrectified",
        mgmt_response="CIT evacuation scheduled.",
        annex_title="Cash Management Exceptions",
        annex_columns=["Count / Event Date", "Vault / Till ID", "Custodian / Teller", "Approved Limit (ETB)", "Actual Balance (ETB)", "Variance / Excess (ETB)", "Specific Exception / Control Breach", "Status"],
        annex_rows=[["2026-11-18", "VAULT-01", "Chief Cashier", "5000000", "8500000", "3500000", "Held ETB 3.5M above insured vault limit", "Unrectified"]],
    )
    r_susp = AuditReport(
        condition="Suspense GL 1045201 had open Dr balance of ETB 125,000 aged 45 days.",
        criteria="GL Procedure — Clear suspense items within 15 days.",
        root_cause="• Missing EOD reconciliation.",
        risk_type="Operational Risk",
        risk_severity="Medium — Aged suspense misstatement.",
        control_gap="Operating Effectiveness Failure — Unreconciled GL.",
        potential_impact="• Financial misstatement.",
        recommendation="1. Clear aged suspense item.",
        verification_evidence="☐ Cleared GL voucher",
        audit_area="5. Suspense Account and GL Management",
        finding_title="Aged Open Suspense Balance",
        exposure_etb=125000.0,
        action_owner="Branch Accountant",
        target_due_date="2026-12-01",
        follow_up_status="Rectified",
        mgmt_response="Cleared via voucher #9912.",
        annex_title="Suspense Exceptions",
        annex_columns=["Posting Date", "GL Account No.", "GL Account Name", "Voucher Ref", "Amount (ETB)", "Days Aged", "Specific Exception / Control Breach", "Status"],
        annex_rows=[["2026-10-04", "1045201", "System Suspense", "VCH-8841", "125000", "45", "Open Dr item aged 45 days", "Rectified"]],
    )

    # Deliverable 1: Working Paper (.docx) intact
    wp_bytes, wp_name = export_working_paper_docx([r_cash, r_susp], "@auditor")
    assert wp_name.endswith(".docx") and len(Document(io.BytesIO(wp_bytes)).tables) >= 2

    # Deliverable 2: 14-sheet Master Audit Workbook (.xlsx) with live formulas & hyperlinks
    master_bytes, master_name = export_master_audit_xlsx(
        [r_cash, r_susp],
        auditor_label="@auditor",
        metadata={"entity_name": "Bole Main Branch", "audit_period": "Q4 2026"},
    )
    assert master_name.endswith(".xlsx")
    wb = load_workbook(io.BytesIO(master_bytes), data_only=False)
    expected_sheets = [
        "01_Executive_Summary",
        "02_Master_Findings_Register",
        "03_MAP_Follow_Up_Tracker",
        *[s.annex_sheet for s in AUDIT_AREA_SPECS],
    ]
    assert wb.sheetnames == expected_sheets

    ws_exec = wb["01_Executive_Summary"]
    assert str(ws_exec["A8"].value).startswith("=COUNTA(")
    assert "COUNTIFS(" in str(ws_exec["C12"].value)
    assert "SUMIFS(" in str(ws_exec["I12"].value)
    assert len(ws_exec._charts) == 1

    ws_reg = wb["02_Master_Findings_Register"]
    assert ws_reg["A5"].value == "FND-001"
    assert ws_reg["B5"].value == "2. Cash Management"
    assert ws_reg["P5"].hyperlink is not None and "05_Annex_2_Cash_Management" in ws_reg["P5"].hyperlink.target

    ws_map = wb["03_MAP_Follow_Up_Tracker"]
    assert str(ws_map["J5"].value).startswith('=IF(I5="Rectified",0,MAX(0,TODAY()-H5))')

    ws_ax2 = wb["05_Annex_2_Cash_Management"]
    assert ws_ax2["A5"].value == "FND-001" and ws_ax2["F5"].value == 8500000 and ws_ax2["G5"].value == 3500000

    # Round-trip Excel edit -> parse_master_audit_xlsx -> Deliverable 3: Formal Management Report (.docx)
    parsed_findings, parsed_meta = parse_master_audit_xlsx(master_bytes)
    assert len(parsed_findings) == 2
    assert parsed_meta["entity_name"] == "Bole Main Branch"
    assert parsed_findings[0].exposure_etb == 3500000.0
    assert parsed_findings[1].status == "Rectified"

    mgmt_bytes, mgmt_name = export_management_report_docx(parsed_findings, "@auditor", metadata=parsed_meta)
    assert mgmt_name.endswith(".docx")
    mdoc = Document(io.BytesIO(mgmt_bytes))
    all_text = "\n".join(p.text for p in mdoc.paragraphs) + "\n" + "\n".join(
        c.text for t in mdoc.tables for r in t.rows for c in r.cells
    )
    assert "FORMAL INTERNAL AUDIT REPORT" in all_text
    assert "NEEDS IMPROVEMENT" in all_text
    assert "Bole Main Branch" in all_text
    assert "FND-001" in all_text and "FND-002" in all_text
    assert "ANNEX 2: CASH MANAGEMENT" in all_text

    # 3. Verify /api/export (master_xlsx & mgmt_docx) and /api/xlsx-to-report endpoints
    kb_dir = tmp_path / "kb_deliv"
    kb_dir.mkdir()
    store = KnowledgeBaseStore(db_path=tmp_path / "deliv.db", embedding_client=EmbeddingClient())
    engine = AuditEngine(store=store, llm=FakeGroundedLLM())
    logger = setup_logging(tmp_path / "deliv.log")
    settings = Settings(
        telegram_bot_token="123:TEST",
        allowed_user_ids={1001},
        admin_user_ids={1001},
        admin_upload_passcode="pass123",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "deliv.db",
        log_file=tmp_path / "deliv.log",
    )
    access = AccessController(allowed_user_ids={1001}, admin_user_ids={1001}, logger=logger)

    async def _run_api() -> None:
        app = tornado.web.Application(build_web_handlers(settings, store, logger, access=access, engine=engine))
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"
        try:
            def _post(path: str, payload: dict):
                req = urllib.request.Request(
                    f"{base}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    method="POST",
                    headers={"X-Admin-Passcode": "pass123", "Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return resp.status, resp.read()

            rep_dict = {
                "condition": r_cash.condition,
                "criteria": r_cash.criteria,
                "root_cause": r_cash.root_cause,
                "risk_type": r_cash.risk_type,
                "risk_severity": r_cash.risk_severity,
                "control_gap": r_cash.control_gap,
                "potential_impact": r_cash.potential_impact,
                "recommendation": r_cash.recommendation,
                "verification_evidence": r_cash.verification_evidence,
                "audit_area": r_cash.audit_area,
                "finding_title": r_cash.finding_title,
                "exposure_etb": r_cash.exposure_etb,
                "action_owner": r_cash.action_owner,
                "target_due_date": r_cash.target_due_date,
                "follow_up_status": r_cash.follow_up_status,
                "mgmt_response": r_cash.mgmt_response,
                "annex_title": r_cash.annex_title,
                "annex_columns": r_cash.annex_columns,
                "annex_rows": r_cash.annex_rows,
            }
            st1, body1 = await asyncio.to_thread(_post, "/api/export", {"format": "master_xlsx", "reports": [rep_dict]})
            assert st1 == 200 and len(load_workbook(io.BytesIO(body1)).sheetnames) == 14

            st2, body2 = await asyncio.to_thread(_post, "/api/export", {"format": "mgmt_docx", "reports": [rep_dict], "use_llm_summary": False})
            assert st2 == 200 and len(Document(io.BytesIO(body2)).tables) >= 6

            st3, body3 = await asyncio.to_thread(
                _post,
                "/api/xlsx-to-report",
                {"content_base64": base64.b64encode(master_bytes).decode("ascii"), "use_llm_summary": False},
            )
            assert st3 == 200 and len(Document(io.BytesIO(body3)).tables) >= 8
        finally:
            server.stop()

    asyncio.run(_run_api())


def test_persistent_batch_logs_across_restarts_and_organizational_roles(tmp_path: Path) -> None:
    import hashlib
    import hmac
    import time
    import urllib.error
    import urllib.request
    from urllib.parse import urlencode
    import tornado.httpserver
    import tornado.testing
    import tornado.web
    from src.audit_engine import AuditReport
    from src.bot import AuditTelegramBot
    from src.security import AUDIT_ROLES, AccessController, ChunkEncryptor
    from src.web_portal import build_web_handlers

    bot_token = "123456:PERSIST-RBAC-TOKEN"

    def _make_init(uid: int, uname: str) -> str:
        pairs = sorted([
            ("auth_date", str(int(time.time()))),
            ("query_id", "AAHdF6IQAAAAAN0XohDhrOrc"),
            ("user", json.dumps({"id": uid, "username": uname, "first_name": uname}, separators=(",", ":"))),
        ])
        check = "\n".join(f"{k}={v}" for k, v in pairs)
        sec = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        sig = hmac.new(sec, check.encode("utf-8"), hashlib.sha256).hexdigest()
        return urlencode(pairs + [("hash", sig)])

    db_path = tmp_path / "persist.db"
    enc = ChunkEncryptor("test-super-secret-key")
    store1 = KnowledgeBaseStore(db_path=db_path, embedding_client=EmbeddingClient(), encryptor=enc)
    engine1 = AuditEngine(store=store1, llm=FakeGroundedLLM())
    logger = setup_logging(tmp_path / "persist.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids=set(),
        admin_user_ids={9001},
        admin_upload_passcode="pass999",
        knowledge_base_dir=tmp_path,
        db_path=db_path,
        log_file=tmp_path / "persist.log",
    )
    access1 = AccessController(allowed_user_ids=set(), admin_user_ids={9001}, logger=logger)

    # 1. Verify all requested organizational roles exist & assign users with units
    expected_roles = {
        "branch_auditor", "district_auditor", "ho_corporate_auditor", "ho_kyc_auditor",
        "ho_finance_auditor", "audit_team_leader", "district_manager", "division_manager",
        "audit_director", "chief_audit_officer",
    }
    assert expected_roles.issubset({r["code"] for r in AUDIT_ROLES})

    access1.upsert_dynamic_user(2001, role="branch_auditor", label="Hana T.", unit="Bole Branch", added_by=9001)
    access1.upsert_dynamic_user(2002, role="ho_kyc_auditor", label="Dawit B.", unit="KYC / AML Unit", added_by=9001)
    access1.upsert_dynamic_user(2003, role="audit_team_leader", label="Kebede M.", unit="Central District", added_by=9001)
    access1.upsert_dynamic_user(2004, role="chief_audit_officer", label="Meron S.", unit="Internal Audit Dept", added_by=9001)
    store1.save_rbac_users(access1.export_dynamic_users())

    assert not access1.is_admin(2001) and not access1.is_admin(2003)
    assert access1.has_permission(2003, "view_all_logs") and not access1.has_permission(2001, "view_all_logs")
    assert access1.is_admin(2004)  # CIAO defaults to Admin-level

    # 2. Save batch + history + audit logs via Bot instance 1
    bot1 = AuditTelegramBot(settings, access1, store1, engine1, logger)
    rep = AuditReport(
        condition="Bole Branch vault held ETB 6,000,000 over limit.",
        criteria="Policy Sec 2.1",
        root_cause="Delayed CIT",
        risk_type="Operational Risk",
        risk_severity="High — Excess cash",
        control_gap="Operating Effectiveness Failure",
        potential_impact="Loss exposure",
        recommendation="Evacuate cash",
        verification_evidence="CIT slip",
        audit_area="2. Cash Management",
        finding_title="Excess Cash Over Limit",
        exposure_etb=1000000.0,
    )
    bot1._save_last_report(2001, rep, "Bole Branch vault excess")
    bot1._save_basket(2001, [rep])
    store1.append_audit_log(2001, "hana", "branch_auditor", "ANALYZE", "Bole Branch vault excess")
    store1.append_audit_log(2002, "dawit", "ho_kyc_auditor", "ANALYZE", "Corporate KYC missing UBO")

    # 3. Simulate Render restart: brand new Store, AccessController, and Bot instance!
    store2 = KnowledgeBaseStore(db_path=db_path, embedding_client=EmbeddingClient(), encryptor=enc)
    access2 = AccessController(allowed_user_ids=set(), admin_user_ids={9001}, logger=logger)
    access2.load_dynamic_users(store2.get_rbac_users())
    access2.load_role_permissions(store2.get_role_permissions())
    engine2 = AuditEngine(store=store2, llm=FakeGroundedLLM())
    bot2 = AuditTelegramBot(settings, access2, store2, engine2, logger)

    # Batch & latest finding survive Render restart!
    assert len(bot2._get_basket(2001)) == 1
    assert bot2._get_basket(2001)[0].finding_title == "Excess Cash Over Limit"
    assert bot2._get_last_report(2001) is not None
    assert bot2._get_last_report(2001).exposure_etb == 1000000.0

    # 4. Verify /api/batch, /api/logs (own vs department-wide), and /api/roles across HTTP
    branch_init = _make_init(2001, "hana")
    leader_init = _make_init(2003, "kebede")
    ciao_init = _make_init(2004, "meron")

    async def _run_http() -> None:
        app = tornado.web.Application(build_web_handlers(settings, store2, logger, access=access2, engine=engine2))
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"
        try:
            def _req(path: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None):
                r = urllib.request.Request(f"{base}{path}", data=body, method=method, headers=headers or {})
                with urllib.request.urlopen(r, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))

            st_b, d_b = await asyncio.to_thread(_req, "/api/batch", "GET", {"X-Telegram-Init-Data": branch_init})
            assert st_b == 200 and len(d_b["batch"]) == 1 and len(d_b["history"]) == 1

            # Branch auditor sees ONLY own logs; Team Leader sees department-wide logs
            _, d_l1 = await asyncio.to_thread(_req, "/api/logs", "GET", {"X-Telegram-Init-Data": branch_init})
            assert d_l1["scope"] == "own" and all(x["user_id"] == 2001 for x in d_l1["logs"])

            _, d_l2 = await asyncio.to_thread(_req, "/api/logs", "GET", {"X-Telegram-Init-Data": leader_init})
            assert d_l2["scope"] == "all" and any(x["user_id"] == 2002 for x in d_l2["logs"])

            # CIAO updates division_manager permission via /api/roles & persists across reload
            st_r, d_r = await asyncio.to_thread(
                _req, "/api/roles", "POST",
                {"X-Telegram-Init-Data": ciao_init, "Content-Type": "application/json"},
                json.dumps({"role": "division_manager", "permissions": {"review_findings": True, "approve_reports": False}}).encode(),
            )
            assert st_r == 200
            assert store2.get_role_permissions()["division_manager"]["approve_reports"] is False
        finally:
            server.stop()

    asyncio.run(_run_http())












