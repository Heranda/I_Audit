"""Tests for immutable evidence custody and the Board/NBE pack with period locking."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest
import tornado.testing
import tornado.web
from docx import Document

from src.audit_repository import Actor, AuditAccessError, AuditError, AuditRepository
from src.board_reports import normalize_period, pack_hash, period_bounds, previous_period
from src.config import Settings
from src.embeddings import EmbeddingClient
from src.security import AccessController, ChunkEncryptor, PERMISSION_KEYS, ROLE_BY_CODE, setup_logging
from src.vector_store import KnowledgeBaseStore


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _store(tmp_path: Path, name: str = "ev.db", key: str = "evidence-unit-key") -> KnowledgeBaseStore:
    return KnowledgeBaseStore(
        db_path=tmp_path / name,
        embedding_client=EmbeddingClient(),
        encryptor=ChunkEncryptor(key),
    )


def _actor(user_id: int, role: str = "branch_auditor", *, is_admin: bool = False,
           districts=None, branches=None, extra=None) -> Actor:
    perms = {k: False for k, _ in PERMISSION_KEYS}
    perms.update(dict(ROLE_BY_CODE[role]["permissions"]))
    perms.update(extra or {})
    return Actor(
        user_id=user_id,
        username=f"user{user_id}",
        role=role,
        role_label=ROLE_BY_CODE[role]["label"],
        is_admin=is_admin,
        permissions=perms,
        districts=districts or [],
        branches=branches or [],
    )


def _repo(tmp_path: Path, name: str = "ev.db") -> AuditRepository:
    repo = AuditRepository(_store(tmp_path, name))
    repo.ensure_seeded()
    return repo


def _finding_in_fieldwork(repo: AuditRepository):
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-10")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    finding = repo.create_finding(
        author,
        engagement["engagement_id"],
        {
            "finding_title": "Vault register not reconciled daily",
            "audit_area": "Cash Management",
            "severity": "High",
            "criteria": "Cash Operations SOP Sec. 4.2.1 requires daily dual-custody reconciliation.",
            "condition": "Vault register shows 4 days without reconciliation.",
            "root_cause": "Operating Effectiveness Failure — supervisory check not performed.",
            "exposure_etb": 150000,
            "period": "2026-10",
        },
    )
    return author, lead, engagement, finding


# --------------------------------------------------------------------------- #
# 1. Evidence custody
# --------------------------------------------------------------------------- #


def test_evidence_upload_is_encrypted_content_addressed_and_verified(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, engagement, finding = _finding_in_fieldwork(repo)
    payload = b"%PDF-1.4 fake vault register extract for testing"

    record = repo.attach_evidence(
        author,
        "finding",
        finding["finding_id"],
        payload,
        filename="Vault_Register_Oct2026.pdf",
        content_type="application/pdf",
        purpose="Working paper support",
        retention_class="AUDIT_EVIDENCE_7Y",
        note="Extract covering 2026-10-01 to 2026-10-31",
    )
    assert record["evidence_id"].startswith("EVD-")
    assert record["sha256"] == hashlib.sha256(payload).hexdigest()
    assert record["size_bytes"] == len(payload)
    assert record["encrypted"] is True
    assert record["status"] == "Active" and record["sealed"] is False
    assert record["retention_class"] == "AUDIT_EVIDENCE_7Y"
    assert record["retention_until"] > "2032-01-01"
    assert record["custody"][0]["action"] == "UPLOADED"

    # At rest the blob is ciphertext, keyed to the content hash.
    conn = sqlite3.connect(tmp_path / "ev.db")
    stored = conn.execute("SELECT path, payload FROM evidence_blobs").fetchall()
    conn.close()
    assert stored and stored[0][0].startswith("objects/")
    assert stored[0][0].endswith(record["sha256"] + ".pdf")
    assert "Vault_Register" not in stored[0][1]

    # Reading re-verifies the hash and records the access.
    blob, refreshed = repo.read_evidence(lead, record["evidence_id"])
    assert blob == payload
    assert any(c["action"] == "VIEWED" for c in refreshed["custody"])

    # Evidence is chained to the finding's own audit trail.
    versions = repo.list_versions("finding", finding["finding_id"])
    assert any(v["action"] == "evidence_attached" for v in versions)
    assert repo.list_evidence(lead, "finding", finding["finding_id"])[0]["evidence_id"] == record["evidence_id"]


def test_evidence_verify_enforces_segregation_of_duties(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, engagement, finding = _finding_in_fieldwork(repo)
    record = repo.attach_evidence(author, "finding", finding["finding_id"], b"evidence-bytes", filename="kyc.pdf")

    with pytest.raises(AuditError):
        repo.verify_evidence(author, record["evidence_id"], note="self verify")

    verified = repo.verify_evidence(lead, record["evidence_id"], note="Compared against the register.")
    assert verified["status"] == "Verified"
    assert verified["verified_by"] == lead.user_id
    assert any(c["action"] == "VERIFIED" for c in verified["custody"])

    # Retention classes are validated, not free text.
    with pytest.raises(AuditError):
        repo.attach_evidence(author, "finding", finding["finding_id"], b"x", retention_class="FOREVER")


def test_evidence_is_scope_protected_and_sealed_on_lock(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, engagement, finding = _finding_in_fieldwork(repo)
    manager = _actor(3001, "audit_manager", districts=["ADE"])
    outsider = _actor(1002, "branch_auditor", branches=["ADW-001"])

    record = repo.attach_evidence(author, "finding", finding["finding_id"], b"secret evidence", filename="cctv.jpg")

    with pytest.raises(AuditAccessError):
        repo.get_evidence(outsider, record["evidence_id"])
    with pytest.raises(AuditAccessError):
        repo.attach_evidence(outsider, "finding", finding["finding_id"], b"x")

    # Drive the finding to locked, which must seal its evidence set.
    repo.transition_finding(author, finding["finding_id"], "submit")
    repo.transition_finding(lead, finding["finding_id"], "review", note="ok")
    repo.transition_finding(manager, finding["finding_id"], "approve", note="ok")
    repo.transition_finding(manager, finding["finding_id"], "lock", note="Final for the period")

    sealed = repo.get_evidence(manager, record["evidence_id"])
    assert sealed["sealed"] is True and sealed["status"] == "Sealed"
    assert any(c["action"] == "SEALED" for c in sealed["custody"])
    # No further evidence may be added to a locked finding.
    with pytest.raises(AuditError):
        repo.attach_evidence(author, "finding", finding["finding_id"], b"late evidence")
    # Tampering with the stored object is detected on read.
    conn = sqlite3.connect(tmp_path / "ev.db")
    conn.execute("UPDATE evidence_blobs SET payload = ? WHERE path = ?", ("enc:v1:ZmFrZQ==", record["storage_path"]))
    conn.commit()
    conn.close()
    with pytest.raises(AuditError) as excinfo:
        repo.read_evidence(manager, record["evidence_id"])
    assert "integrity" in str(excinfo.value).lower() or "ciphertext" in str(excinfo.value).lower()


# --------------------------------------------------------------------------- #
# 2. Board pack
# --------------------------------------------------------------------------- #


def test_board_pack_contains_register_numbers_and_systemic_clusters(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    lead = _actor(2001, "audit_team_leader", districts=["ADE", "ADW", "ADM"])
    author = _actor(1001, "branch_auditor", districts=["ADE", "ADW", "ADM"])
    manager = _actor(3001, "audit_manager", districts=["ADE", "ADW", "ADM"])
    director = _actor(4001, "audit_director")

    # Same control failure in three branches → a systemic pattern for the Board.
    for branch in ("ADE-002", "ADE-005", "ADW-003"):
        engagement = repo.create_engagement(lead, branch, period="2026-10")
        repo.transition_engagement(lead, engagement["engagement_id"], "start")
        finding = repo.create_finding(
            author,
            engagement["engagement_id"],
            {
                "finding_title": "Dual control bypassed on vault entry",
                "audit_area": "Cash Management",
                "control_ref": "CASH-04",
                "root_cause": "Operating Effectiveness Failure — dual custody bypassed.",
                "severity": "High",
                "exposure_etb": 120000,
                "criteria": "NBE Directive SBB/65/2017 Art. 8 requires dual custody.",
                "period": "2026-10",
            },
        )
        repo.transition_finding(author, finding["finding_id"], "submit")
        repo.transition_finding(lead, finding["finding_id"], "review", note="ok")
        repo.transition_finding(manager, finding["finding_id"], "approve", note="ok")

    pack = repo.board_pack(director, "2026-Q4")
    assert pack["period"] == "2026-Q4"
    assert pack["current"]["findings_total"] == 3
    assert pack["current"]["branches_audited"] == 3
    assert pack["current"]["exposure_etb"] == 360000.0
    assert pack["current"]["nbe_related"] == 3
    assert len(pack["systemic_clusters"]) == 1
    assert pack["systemic_clusters"][0]["branch_count"] == 3
    assert pack["pack_hash"] and len(pack["pack_hash"]) == 64
    assert pack["locked"] is False

    # A period with no activity must not borrow other periods' findings.
    empty = repo.board_pack(director, "2026-Q1")
    assert empty["current"]["findings_total"] == 0

    docx_bytes, data = repo.render_board_pack(director, "2026-Q4")
    assert len(docx_bytes) > 5000
    document = Document(io.BytesIO(docx_bytes))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "BOARD AUDIT COMMITTEE REPORT" in text
    assert "Systemic Control Patterns" in text
    assert "Regulatory (NBE) Compliance Summary" in text
    assert "Governance Sign-Off" in text
    assert len(document.tables) >= 8
    assert data["docx_sha256"] == hashlib.sha256(docx_bytes).hexdigest()


def test_period_locking_freezes_the_pack_and_requires_director_to_reopen(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    director = _actor(4001, "audit_director")
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-10")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    repo.create_finding(
        author, engagement["engagement_id"],
        {"finding_title": "Cash limit breach", "severity": "High", "period": "2026-10", "exposure_etb": 90000},
    )

    with pytest.raises(AuditError):  # note required
        repo.lock_period(director, "2026-Q4", note="")
    with pytest.raises(AuditAccessError):  # auditors cannot lock a period
        repo.lock_period(_actor(1001, "branch_auditor", branches=["ADE-002"]), "2026-Q4", note="x")

    docx_bytes, data = repo.render_board_pack(director, "2026-Q4")
    locked = repo.lock_period(
        director, "2026-Q4", note="Presented to the Board Audit Committee on 2026-12-20",
        docx_sha256=hashlib.sha256(docx_bytes).hexdigest(),
    )
    assert locked["status"] == "locked"
    assert locked["pack_hash"] == data["pack_hash"]

    # A second lock is refused, and the pack is now the frozen snapshot.
    with pytest.raises(AuditError):
        repo.lock_period(director, "2026-Q4", note="again")

    snapshot = repo.board_pack(director, "2026-Q4")
    assert snapshot["locked"] is True and snapshot["from_snapshot"] is True
    assert snapshot["current"]["findings_total"] == 1

    # New activity does not change the locked snapshot…
    repo.create_finding(
        author, engagement["engagement_id"],
        {"finding_title": "Late finding", "severity": "Critical", "period": "2026-10", "exposure_etb": 500000},
    )
    assert repo.board_pack(director, "2026-Q4")["current"]["findings_total"] == 1

    # …until the period is re-opened with a written reason by the Director.
    with pytest.raises(AuditError):
        repo.unlock_period(director, "2026-Q4", reason="")
    reopened = repo.unlock_period(director, "2026-Q4", reason="Late evidence received from the branch")
    assert reopened["status"] == "open" and reopened["unlock_history"][0]["reason"].startswith("Late evidence")

    refreshed = repo.board_pack(director, "2026-Q4")
    assert refreshed["locked"] is False and refreshed["current"]["findings_total"] == 2

    periods = repo.list_periods(director)
    assert periods and periods[0]["period"] == "2026-Q4"
    assert "snapshot" not in periods[0]


def test_period_helpers_handle_quarters_and_boundaries() -> None:
    assert normalize_period("2026-Q4") == "2026-Q4"
    assert normalize_period("2026-10") == "2026-Q4"
    assert normalize_period("2026-01") == "2026-Q1"
    assert previous_period("2026-Q1") == "2025-Q4"
    label, start, end = period_bounds("2026-Q3")
    assert start.isoformat() == "2026-07-01" and end.isoformat() == "2026-09-30"
    with pytest.raises(ValueError):
        normalize_period("Q4")


def test_pack_hash_is_stable_and_detects_content_change() -> None:
    base = {"period": "2026-Q4", "current": {"findings_total": 3}, "generated_at": "one"}
    again = {"period": "2026-Q4", "current": {"findings_total": 3}, "generated_at": "two"}
    changed = {"period": "2026-Q4", "current": {"findings_total": 4}, "generated_at": "one"}
    assert pack_hash(base) == pack_hash(again)  # generated_at is excluded
    assert pack_hash(base) != pack_hash(changed)


# --------------------------------------------------------------------------- #
# 3. HTTP surface
# --------------------------------------------------------------------------- #


def test_evidence_and_board_pack_http_endpoints(tmp_path: Path) -> None:
    bot_token = "123456:ABC-EVIDENCE-API"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    store = _store(tmp_path, name="api_ev.db")
    logger = setup_logging(tmp_path / "api_ev.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001, 2001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="pass-123",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "api_ev.db",
        log_file=tmp_path / "api_ev.log",
    )
    access = AccessController(
        allowed_user_ids={1001, 2001}, admin_user_ids={9001}, allow_authorized_uploads=False, logger=logger
    )
    access.upsert_dynamic_user(1001, role="branch_auditor", branches=["ADE-002"])
    access.upsert_dynamic_user(2001, role="audit_team_leader", districts=["ADE"])
    access.upsert_dynamic_user(9001, role="audit_director")

    repo = AuditRepository(store)
    repo.ensure_seeded()
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-10")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    finding = repo.create_finding(
        author, engagement["engagement_id"],
        {"finding_title": "Signature missing", "severity": "High", "period": "2026-10", "exposure_etb": 20000},
    )

    from src.web_portal import build_web_handlers

    def _init_data(uid: int, username: str) -> str:
        auth_date = int(time.time())
        user_json = json.dumps({"id": uid, "username": username}, separators=(",", ":"))
        pairs = sorted([("auth_date", str(auth_date)), ("query_id", "AAH"), ("user", user_json)])
        check_string = "\n".join(f"{k}={v}" for k, v in pairs)
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        sig = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        return urlencode(pairs + [("hash", sig)])

    async def _run() -> None:
        app = tornado.web.Application(
            build_web_handlers(settings, store, logger, access=access, audit_repo=repo)
        )
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"

        def _req(path: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None):
            import urllib.error
            import urllib.request

            req = urllib.request.Request(f"{base}{path}", data=body, method=method, headers=headers or {})
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read()

        auditor_h = {"X-Telegram-Init-Data": _init_data(1001, "auditor"), "Content-Type": "application/json"}
        lead_h = {"X-Telegram-Init-Data": _init_data(2001, "lead"), "Content-Type": "application/json"}
        director_h = {"X-Admin-Passcode": "pass-123", "Content-Type": "application/json"}

        raw = b"withdrawal ticket scan for signature testing"
        status, body = await asyncio.to_thread(
            _req,
            "/api/evidence",
            "POST",
            auditor_h,
            json.dumps(
                {
                    "action": "upload",
                    "entity_type": "finding",
                    "entity_id": finding["finding_id"],
                    "filename": "WD_Ticket_9941.pdf",
                    "content_type": "application/pdf",
                    "data_base64": base64.b64encode(raw).decode(),
                    "retention_class": "AUDIT_EVIDENCE_7Y",
                }
            ).encode(),
        )
        assert status == 201, body
        evidence_id = json.loads(body)["evidence"]["evidence_id"]

        status, body = await asyncio.to_thread(
            _req, f"/api/evidence?entity_type=finding&entity_id={finding['finding_id']}", "GET", lead_h
        )
        assert status == 200 and json.loads(body)["count"] == 1

        status, blob = await asyncio.to_thread(
            _req, f"/api/evidence?id={evidence_id}&download=1", "GET", lead_h
        )
        assert status == 200 and blob == raw

        status, body = await asyncio.to_thread(
            _req, "/api/evidence", "POST", lead_h,
            json.dumps({"action": "verify", "evidence_id": evidence_id, "note": "Checked"}).encode(),
        )
        assert status == 200 and json.loads(body)["evidence"]["status"] == "Verified"

        # Board pack JSON + DOCX
        status, body = await asyncio.to_thread(_req, "/api/board-pack?period=2026-Q4", "GET", director_h)
        assert status == 200
        pack = json.loads(body)["pack"]
        assert pack["current"]["findings_total"] == 1

        status, docx_bytes = await asyncio.to_thread(
            _req, "/api/board-pack?period=2026-Q4&format=docx", "GET", director_h
        )
        assert status == 200 and docx_bytes[:2] == b"PK"

        # Auditor cannot lock a period; the Director can.
        status, body = await asyncio.to_thread(
            _req, "/api/board-pack", "POST", lead_h,
            json.dumps({"action": "lock", "period": "2026-Q4", "note": "attempt"}).encode(),
        )
        assert status == 403
        status, body = await asyncio.to_thread(
            _req, "/api/board-pack", "POST", director_h,
            json.dumps({"action": "lock", "period": "2026-Q4", "note": "Board meeting 2026-12-20"}).encode(),
        )
        assert status == 200 and json.loads(body)["period"]["status"] == "locked"

        status, body = await asyncio.to_thread(_req, "/api/board-pack?periods=1", "GET", director_h)
        assert status == 200 and json.loads(body)["periods"][0]["period"] == "2026-Q4"

        server.stop()
        await server.close_all_connections()

    asyncio.run(_run())
