"""Tests for the enterprise governance layer: RBAC scope, maker-checker workflow,
hash-chained lineage, PII redaction, MAP follow-up, and the 30-branch register.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest
import tornado.testing
import tornado.web

from src.audit_repository import (
    Actor,
    AuditAccessError,
    AuditError,
    AuditRepository,
    scope_of,
)
from src.config import Settings
from src.embeddings import EmbeddingClient
from src.org_directory import BRANCH_SEED, DISTRICT_SEED, coverage_stats, pilot_summary
from src.redaction import PiiRedactor, redact_for_llm
from src.security import AccessController, ChunkEncryptor, setup_logging
from src.vector_store import KnowledgeBaseStore
from src.workflow import due_bucket, finding_fingerprint, rate_branch


# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #


def _store(tmp_path: Path, name: str = "gov.db", key: str = "unit-test-key") -> KnowledgeBaseStore:
    return KnowledgeBaseStore(
        db_path=tmp_path / name,
        embedding_client=EmbeddingClient(),
        encryptor=ChunkEncryptor(key),
    )


def _actor(
    user_id: int,
    role: str = "branch_auditor",
    *,
    is_admin: bool = False,
    districts: list[str] | None = None,
    branches: list[str] | None = None,
    extra_perms: dict[str, bool] | None = None,
) -> Actor:
    from src.security import PERMISSION_KEYS, ROLE_BY_CODE

    perms = {k: False for k, _ in PERMISSION_KEYS}
    perms.update(dict(ROLE_BY_CODE[role]["permissions"]))
    perms.update(extra_perms or {})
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


def _repo(tmp_path: Path, name: str = "gov.db") -> AuditRepository:
    repo = AuditRepository(_store(tmp_path, name))
    repo.ensure_seeded()
    return repo


def _approved_finding(repo: AuditRepository):
    """Drive one finding all the way to 'approved' with distinct actors."""
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    manager = _actor(3001, "audit_manager", districts=["ADE"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-12", planned_hours=8)
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    finding = repo.create_finding(
        author,
        engagement["engagement_id"],
        {
            "finding_title": "Vault cash above approved limit",
            "audit_area": "Cash Management",
            "severity": "High",
            "condition": "Vault held ETB 900,000 against a ETB 500,000 limit.",
            "root_cause": "Operating Effectiveness Failure — limit monitoring not performed.",
            "exposure_etb": 400000,
            "control_ref": "CASH-04",
        },
    )
    repo.transition_finding(author, finding["finding_id"], "submit")
    repo.transition_finding(lead, finding["finding_id"], "review", note="Evidence sufficient.")
    repo.transition_finding(manager, finding["finding_id"], "approve", note="Approved for exit conference.")
    return author, lead, manager, engagement, finding


# --------------------------------------------------------------------------- #
# 1. PII redaction
# --------------------------------------------------------------------------- #


def test_pii_redaction_roundtrip_keeps_audit_context_intact() -> None:
    redactor = PiiRedactor()
    raw = (
        "Customer A/C 1002345678 at Bole Branch, Mr. Abebe Kebede, phone 0911234567, "
        "TIN 1234567890, email abebe.k@example.com transferred ETB 1,250,000 from GL 1045201."
    )
    result = redactor.mask(raw)
    masked = result.text

    assert "1002345678" not in masked
    assert "0911234567" not in masked
    assert "Abebe Kebede" not in masked
    assert "abebe.k@example.com" not in masked
    assert "1234567890" not in masked
    # Audit-critical context survives: amounts, GL codes, branch names.
    assert "1,250,000" in masked
    assert "GL 1045201" in masked
    assert "Bole Branch" in masked

    restored = redactor.rehydrate(masked)
    assert restored == raw

    # Stable tokens across a multi-call pipeline (same value → same token).
    again = redactor.mask("Re-check A/C 1002345678 and 0911234567.")
    assert "⟦ACCT-1⟧" in again.text and "⟦PHONE-1⟧" in again.text


def test_redaction_never_masks_non_person_labels() -> None:
    redactor = PiiRedactor()
    text = "Customer Account balance ETB 5,000 was debited; customer signature missing on the withdrawal."
    masked = redactor.mask(text).text
    assert masked == text  # nothing to mask, no false positives


def test_redaction_can_be_disabled_and_helper_handles_structures() -> None:
    payload = {"note": "A/C 1002345678", "rows": [["0911234567"]]}
    masked, redactor = redact_for_llm(payload, enabled=True)
    assert "1002345678" not in json.dumps(masked)
    assert redactor.token_count >= 2

    plain, _ = redact_for_llm(payload, enabled=False)
    assert plain == payload


# --------------------------------------------------------------------------- #
# 2. 30-branch pilot register
# --------------------------------------------------------------------------- #


def test_thirty_branch_pilot_register_is_complete_and_idempotent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = AuditRepository(store)
    first = repo.ensure_seeded()
    second = repo.ensure_seeded()

    assert first["seeded"] is True
    assert second["seeded"] is False  # idempotent: no duplicate writes

    assert len(BRANCH_SEED) == 30
    assert len(DISTRICT_SEED) == 3
    assert len({b.code for b in BRANCH_SEED}) == 30
    district_codes = {d.code for d in DISTRICT_SEED}
    assert all(b.district_code in district_codes for b in BRANCH_SEED)

    summary = pilot_summary()
    assert summary["branches"] == 30
    assert sum(summary["branches_by_district"].values()) == 30

    branches = repo.list_branches(_actor(9001, "audit_director", is_admin=True))
    assert len(branches) == 30
    assert all("cycle" in b and "stats" in b for b in branches)

    coverage = coverage_stats([b for b in branches])
    assert coverage["branches_total"] == 30
    assert 0.0 <= coverage["coverage_percent"] <= 100.0


# --------------------------------------------------------------------------- #
# 3. Row-level scope
# --------------------------------------------------------------------------- #


def test_row_level_scope_isolates_branches_and_districts(tmp_path: Path) -> None:
    repo = _repo(tmp_path)

    branch_auditor = _actor(1001, "branch_auditor", branches=["ADE-002"])
    district_auditor = _actor(1002, "district_auditor", districts=["ADW"])
    director = _actor(9001, "audit_director")
    unassigned = _actor(1003, "branch_auditor")

    assert scope_of(branch_auditor)["mode"] == "branches"
    assert [b["code"] for b in repo.list_branches(branch_auditor)] == ["ADE-002"]

    adw = repo.list_branches(district_auditor)
    assert len(adw) == 10 and all(b["district_code"] == "ADW" for b in adw)

    assert len(repo.list_branches(director)) == 30
    assert repo.list_branches(unassigned) == []  # fail-closed, not fail-open

    with pytest.raises(AuditAccessError):
        repo.get_branch(branch_auditor, "ADW-001")
    assert repo.get_branch(branch_auditor, "ADE-002")["district_code"] == "ADE"


def test_scope_prevents_cross_branch_engagement_creation(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    branch_auditor = _actor(
        1001, "branch_auditor", branches=["ADE-002"], extra_perms={"manage_engagements": True}
    )
    with pytest.raises(AuditAccessError):
        repo.create_engagement(branch_auditor, "ADW-002", period="2026-12")

    engagement = repo.create_engagement(branch_auditor, "ADE-002", period="2026-12")
    assert engagement["status"] == "planned"
    assert engagement["branch_code"] == "ADE-002"


# --------------------------------------------------------------------------- #
# 4. Maker-checker
# --------------------------------------------------------------------------- #


def test_maker_checker_blocks_self_approval_and_skipped_steps(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, manager, engagement, finding = _approved_finding(repo)
    finding_id = finding["finding_id"]

    # Author cannot approve their own finding.
    with pytest.raises(AuditError) as excinfo:
        repo.transition_finding(author, finding_id, "approve", note="self approve")
    assert "segregation" in str(excinfo.value).lower() or "state" in str(excinfo.value).lower()

    # Team lead cannot lock (no lock permission) and cannot approve+lock in one step.
    with pytest.raises(AuditError):
        repo.transition_finding(lead, finding_id, "lock", note="try lock")

    # Reviewer cannot also be the approver (maker-checker separation).
    lead_with_approve = _actor(
        2001, "audit_team_leader", districts=["ADE"], extra_perms={"approve_reports": True}
    )
    fresh = repo.create_finding(
        author, engagement["engagement_id"], {"finding_title": "Second", "severity": "Medium"}
    )
    repo.transition_finding(author, fresh["finding_id"], "submit")
    repo.transition_finding(lead, fresh["finding_id"], "review", note="ok")
    with pytest.raises(AuditError) as excinfo:
        repo.transition_finding(lead_with_approve, fresh["finding_id"], "approve", note="same person")
    assert "reviewer" in str(excinfo.value).lower()

    # Return requires a written reason and goes back into an editable state.
    with pytest.raises(AuditError):
        repo.transition_finding(lead, fresh["finding_id"], "return", reason="")
    returned = repo.transition_finding(
        lead, fresh["finding_id"], "return", reason="Attach the vault register extract."
    )
    assert returned["status"] == "returned"
    assert returned["returned_reason"].startswith("Attach")

    # Approved finding carries the state and audit fields.
    approved = repo.get_finding(manager, finding_id)
    assert approved["status"] == "approved"
    assert approved["approved_at"] and approved["reviewed_at"] and approved["submitted_at"]


def test_permission_denied_for_read_only_roles(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _, _, _, engagement, _ = _approved_finding(repo)
    branch_manager = _actor(5001, "branch_manager", branches=["ADE-002"])
    with pytest.raises(AuditAccessError):
        repo.create_finding(branch_manager, engagement["engagement_id"], {"finding_title": "x"})

    committee = _actor(6001, "audit_committee_member")
    with pytest.raises(AuditAccessError):
        repo.create_engagement(committee, "ADE-001", period="2026-12")


# --------------------------------------------------------------------------- #
# 5. Lock immutability + reopen authority
# --------------------------------------------------------------------------- #


def test_locked_finding_is_immutable_and_reopen_requires_director(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    manager = _actor(3001, "audit_manager", districts=["ADE"])
    director = _actor(4001, "audit_director")

    _, _, _, engagement, finding = _approved_finding(repo)
    locked = repo.transition_finding(manager, finding["finding_id"], "lock", note="Final.")
    assert locked["status"] == "locked"

    with pytest.raises(AuditError):
        repo.update_finding(author, finding["finding_id"], {"condition": "rewritten"})

    with pytest.raises(AuditError):
        repo.transition_finding(lead, finding["finding_id"], "reopen", reason="late change")

    with pytest.raises(AuditError):
        repo.transition_finding(director, finding["finding_id"], "reopen", reason="")

    reopened = repo.transition_finding(
        director, finding["finding_id"], "reopen", reason="NBE examiner requested clarification."
    )
    assert reopened["status"] == "reviewed"
    assert reopened["reopen_reason"].startswith("NBE examiner")

    # Locking the branch report is blocked while a finding is still open.
    repo.transition_engagement(lead, engagement["engagement_id"], "submit")
    repo.transition_engagement(manager, engagement["engagement_id"], "review", note="ok")
    repo.transition_engagement(director, engagement["engagement_id"], "approve", note="ok")
    with pytest.raises(AuditError) as excinfo:
        repo.transition_engagement(manager, engagement["engagement_id"], "lock", note="lock now")
    assert "finding" in str(excinfo.value).lower()


# --------------------------------------------------------------------------- #
# 6. Lineage / tamper evidence
# --------------------------------------------------------------------------- #


def test_hash_chain_is_verifiable_and_detects_tampering(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-12")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    finding = repo.create_finding(
        author, engagement["engagement_id"], {"finding_title": "Original", "severity": "High"}
    )
    repo.update_finding(author, finding["finding_id"], {"finding_title": "Revised title"})
    repo.transition_finding(author, finding["finding_id"], "submit")
    repo.transition_finding(lead, finding["finding_id"], "review", note="Accepted")

    versions = repo.list_versions("finding", finding["finding_id"])
    assert len(versions) == 4
    assert [v["seq"] for v in versions] == [1, 2, 3, 4]
    assert versions[0]["prev_hash"] == "GENESIS"
    assert versions[1]["prev_hash"] == versions[0]["hash"]
    assert all("snapshot" not in v for v in versions)  # lean list payloads

    integrity = repo.verify_lineage("finding", finding["finding_id"])
    assert integrity["intact"] is True and integrity["versions"] == 4

    # Tamper with a stored snapshot: the chain must notice.
    key = f"finding:{finding['finding_id']}:0002"
    record = repo.store.get("versions", key)
    record["snapshot"]["finding_title"] = "Falsified title"
    repo.store.put("versions", key, record)

    broken = repo.verify_lineage("finding", finding["finding_id"])
    assert broken["intact"] is False
    assert broken["broken_at_seq"] == 2

    # The daily anchor records every appended version (tamper-evidence outside the chain).
    anchors = repo.store.list("anchors")
    assert anchors and anchors[0]["versions"] >= 4


def test_stored_findings_are_encrypted_at_rest(tmp_path: Path) -> None:
    store = _store(tmp_path, key="strong-passphrase")
    repo = AuditRepository(store)
    repo.ensure_seeded()
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-12")
    repo.create_finding(
        author, engagement["engagement_id"], {"finding_title": "Confidential cash shortage"}
    )
    import sqlite3

    conn = sqlite3.connect(tmp_path / "gov.db")
    rows = conn.execute("SELECT payload FROM audit_records WHERE collection='findings'").fetchall()
    conn.close()
    assert rows and rows[0][0].startswith("enc:v1:")
    assert "Confidential cash shortage" not in rows[0][0]


# --------------------------------------------------------------------------- #
# 7. Follow-up / MAP register
# --------------------------------------------------------------------------- #


def test_followup_ticket_segregation_of_duties(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, manager, engagement, finding = _approved_finding(repo)
    finding_id = finding["finding_id"]

    # Tickets only exist after manager approval.
    draft = repo.create_finding(author, engagement["engagement_id"], {"finding_title": "draft only"})
    with pytest.raises(AuditError):
        repo.create_ticket(lead, draft["finding_id"])

    ticket = repo.create_ticket(
        lead,
        finding_id,
        action_plan="Reconcile vault daily.",
        owner_name="Branch Manager",
        owner_user_id=5001,
        target_date="2026-01-15",
    )
    assert ticket["state"] == "Open"

    with pytest.raises(AuditError):
        repo.create_ticket(lead, finding_id)  # duplicate open ticket

    # Branch manager (owner) can post progress, but not self-verify.
    owner = _actor(
        5001, "branch_manager", branches=["ADE-002"], extra_perms={"verify_remediation": True}
    )
    updated = repo.update_ticket(
        owner, ticket["ticket_id"], progress_note="Vault register now dual-signed.",
        state="Ready for Verification",
    )
    assert updated["state"] == "Ready for Verification"
    assert len(updated["progress"]) == 1

    # The auditor who raised it cannot close it either.
    with pytest.raises(AuditError):
        repo.verify_ticket(lead, ticket["ticket_id"], evidence="register")
    # The action owner cannot verify their own remediation.
    with pytest.raises(AuditError):
        repo.verify_ticket(owner, ticket["ticket_id"], evidence="register")
    # Evidence is mandatory for closure.
    with pytest.raises(AuditError):
        repo.verify_ticket(author, ticket["ticket_id"], evidence="")

    closed = repo.verify_ticket(author, ticket["ticket_id"], evidence="Vault register Jan-2026")
    assert closed["state"] == "Closed"
    assert closed["verified_by"] == author.user_id
    assert repo.get_finding(manager, finding_id)["follow_up_status"] == "Rectified"
    assert repo.list_tickets(author, overdue=True) == []


def test_followup_ageing_buckets() -> None:
    from datetime import date

    ref = date(2026, 12, 4)
    assert due_bucket("2026-12-20", ref)[0] == "Current"
    assert due_bucket("2026-11-20", ref)[0] == "1–30 days overdue"
    assert due_bucket("2026-11-01", ref)[0] == "31–60 days overdue"
    assert due_bucket("2026-10-01", ref)[0] == "61–90 days overdue"
    assert due_bucket("2026-06-01", ref)[0] == "Over 90 days overdue"
    assert due_bucket("", ref)[0] == "No target date"


# --------------------------------------------------------------------------- #
# 8. Deterministic ratings
# --------------------------------------------------------------------------- #


def test_branch_rating_is_deterministic_and_severity_sensitive() -> None:
    findings = [
        {"severity": "critical", "follow_up_status": "Unrectified", "exposure_etb": 500000},
        {"severity": "high", "follow_up_status": "Unrectified", "exposure_etb": 100000},
        {"severity": "low", "follow_up_status": "Rectified", "exposure_etb": 0},
    ]
    first = rate_branch(findings, "ADE-001")
    second = rate_branch(findings, "ADE-001")
    assert first["score"] == second["score"]
    assert first["rating"] == second["rating"]
    assert first["severity_counts"]["critical"] == 1
    assert first["open_findings"] == 2
    assert first["exposure_etb"] == 600000
    assert first["rating"] in {"Strong", "Satisfactory", "Needs Improvement", "Unsatisfactory", "Critical"}

    clean = rate_branch([{"severity": "low", "follow_up_status": "Rectified"}], "ADE-001")
    assert clean["score"] > first["score"]

    # Draft findings are excluded from the rating until they enter the workflow.
    assert rate_branch([{"severity": "critical", "status": "draft"}], "ADE-001")["score"] == 100.0


def test_finding_fingerprint_is_stable_for_recurrence_detection() -> None:
    a = finding_fingerprint("Cash Management", "CASH-04", "Operating Effectiveness Failure")
    b = finding_fingerprint("cash management", "cash-04", "operating effectiveness failure")
    c = finding_fingerprint("KYC", "KYC-01", "Design Gap")
    assert a == b and a != c


# --------------------------------------------------------------------------- #
# 9. Durability + cross-cutting analytics
# --------------------------------------------------------------------------- #


def test_register_survives_restart_and_reports_dashboard(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    author, lead, manager, engagement, finding = _approved_finding(repo)
    repo.create_ticket(lead, finding["finding_id"], owner_name="Branch Manager", target_date="2026-01-01")

    restarted = AuditRepository(_store(tmp_path))
    reloaded = restarted.get_finding(manager, finding["finding_id"])
    assert reloaded["status"] == "approved"
    assert restarted.list_engagements(manager)[0]["engagement_id"] == engagement["engagement_id"]
    assert len(restarted.list_tickets(manager)) == 1

    dashboard = restarted.dashboard(manager)
    assert dashboard["branch_count"] == 10  # ADE district only
    assert dashboard["findings"]["total"] == 1
    assert dashboard["tickets"]["open"] == 1
    assert dashboard["findings"]["exposure_etb"] == 400000
    assert dashboard["scope"]["mode"] == "districts"


def test_recurrence_clusters_respect_k_anonymity(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    director = _actor(9001, "audit_director", is_admin=True)
    author = _actor(1001, "branch_auditor", districts=["ADE", "ADW", "ADM"])
    lead = _actor(2001, "audit_team_leader", districts=["ADE", "ADW", "ADM"])
    manager = _actor(3001, "audit_manager", districts=["ADE", "ADW", "ADM"])

    def make(branch: str) -> None:
        eng = repo.create_engagement(lead, branch, period="2026-12")
        repo.transition_engagement(lead, eng["engagement_id"], "start")
        f = repo.create_finding(
            author,
            eng["engagement_id"],
            {
                "finding_title": "Dual control override on vault entry",
                "audit_area": "Cash Management",
                "control_ref": "CASH-04",
                "root_cause": "Operating Effectiveness Failure — dual custody bypassed.",
                "severity": "High",
            },
        )
        repo.transition_finding(author, f["finding_id"], "submit")
        repo.transition_finding(lead, f["finding_id"], "review", note="ok")
        repo.transition_finding(manager, f["finding_id"], "approve", note="ok")

    for branch in ("ADE-002", "ADE-005", "ADW-003"):
        make(branch)

    clusters = repo.dashboard(director)["recurrence_clusters"]
    assert len(clusters) == 1
    assert clusters[0]["branch_count"] == 3

    # A cluster covering fewer than 3 branches must not be exposed.
    make_for_two = repo.create_engagement(lead, "ADM-004", period="2026-12")
    repo.transition_engagement(lead, make_for_two["engagement_id"], "start")
    repo.create_finding(
        author,
        make_for_two["engagement_id"],
        {
            "finding_title": "KYC file missing",
            "audit_area": "KYC / Due Diligence",
            "control_ref": "KYC-01",
            "severity": "Medium",
        },
    )
    clusters_after = repo.dashboard(director)["recurrence_clusters"]
    assert all(c["branch_count"] >= 3 for c in clusters_after)


# --------------------------------------------------------------------------- #
# 10. HTTP API (auth + scope + workflow over the wire)
# --------------------------------------------------------------------------- #


def test_enterprise_http_api_scope_permissions_and_workflow(tmp_path: Path) -> None:
    bot_token = "123456:ABC-DEF-GOVERNANCE"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    store = _store(tmp_path, name="api.db")
    logger = setup_logging(tmp_path / "api.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001, 2001, 6001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="pass-123",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "api.db",
        log_file=tmp_path / "api.log",
    )
    access = AccessController(
        allowed_user_ids={1001, 2001, 6001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        logger=logger,
    )
    access.upsert_dynamic_user(1001, role="branch_auditor", districts=[], branches=["ADE-002"])
    access.upsert_dynamic_user(2001, role="audit_team_leader", districts=["ADE"])
    access.upsert_dynamic_user(6001, role="audit_committee_member")

    repo = AuditRepository(store)
    repo.ensure_seeded()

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
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read()

        auditor_h = {"X-Telegram-Init-Data": _init_data(1001, "branch_auditor")}
        lead_h = {"X-Telegram-Init-Data": _init_data(2001, "team_leader")}
        committee_h = {"X-Telegram-Init-Data": _init_data(6001, "committee")}
        json_h = {"Content-Type": "application/json"}

        # Unauthenticated call is rejected.
        status, _ = await asyncio.to_thread(_req, "/api/directory")
        assert status in (401, 403)

        # Branch auditor sees exactly their branch.
        status, raw = await asyncio.to_thread(_req, "/api/directory", "GET", auditor_h)
        assert status == 200
        body = json.loads(raw)
        assert body["ok"] is True
        assert [b["code"] for b in body["branches"]] == ["ADE-002"]
        assert body["scope"]["mode"] == "branches"

        # Team leader sees the whole ADE district.
        status, raw = await asyncio.to_thread(_req, "/api/directory", "GET", lead_h)
        ade = json.loads(raw)["branches"]
        assert len(ade) == 10 and {b["district_code"] for b in ade} == {"ADE"}

        # Read-only committee member cannot create engagements.
        status, raw = await asyncio.to_thread(
            _req,
            "/api/engagements",
            "POST",
            {**committee_h, **json_h},
            json.dumps({"action": "create", "branch_code": "ADE-002", "period": "2026-12"}).encode(),
        )
        assert status == 403 and json.loads(raw)["ok"] is False

        # Auditor with no engagement permission cannot create one either.
        status, _ = await asyncio.to_thread(
            _req,
            "/api/engagements",
            "POST",
            {**auditor_h, **json_h},
            json.dumps({"action": "create", "branch_code": "ADE-002", "period": "2026-12"}).encode(),
        )
        assert status == 403

        # Team leader creates and starts the engagement.
        status, raw = await asyncio.to_thread(
            _req,
            "/api/engagements",
            "POST",
            {**lead_h, **json_h},
            json.dumps({"action": "create", "branch_code": "ADE-002", "period": "2026-12"}).encode(),
        )
        assert status == 201, raw
        engagement_id = json.loads(raw)["engagement"]["engagement_id"]
        await asyncio.to_thread(
            _req,
            "/api/engagements",
            "POST",
            {**lead_h, **json_h},
            json.dumps({"action": "transition", "engagement_id": engagement_id, "transition": "start"}).encode(),
        )

        # Auditor files a finding into the register.
        status, raw = await asyncio.to_thread(
            _req,
            "/api/findings",
            "POST",
            {**auditor_h, **json_h},
            json.dumps(
                {
                    "action": "create",
                    "engagement_id": engagement_id,
                    "finding": {"finding_title": "Cash limit breach", "severity": "High", "exposure_etb": 120000},
                }
            ).encode(),
        )
        assert status == 201, raw
        finding_id = json.loads(raw)["finding"]["finding_id"]

        # The auditor cannot approve their own finding.
        await asyncio.to_thread(
            _req,
            "/api/findings",
            "POST",
            {**auditor_h, **json_h},
            json.dumps({"action": "submit", "finding_id": finding_id}).encode(),
        )
        status, raw = await asyncio.to_thread(
            _req,
            "/api/findings",
            "POST",
            {**auditor_h, **json_h},
            json.dumps({"action": "approve", "finding_id": finding_id, "note": "self"}).encode(),
        )
        assert status in (403, 409) and json.loads(raw)["ok"] is False

        # Lineage is exposed and verifiable over HTTP.
        status, raw = await asyncio.to_thread(
            _req, f"/api/lineage?entity_type=finding&entity_id={finding_id}&verify=1", "GET", lead_h
        )
        assert status == 200
        payload = json.loads(raw)
        assert payload["integrity"]["intact"] is True
        assert len(payload["versions"]) >= 2

        # Dashboard is scoped, not global.
        status, raw = await asyncio.to_thread(_req, "/api/dashboard", "GET", auditor_h)
        dash = json.loads(raw)["dashboard"]
        assert dash["scope"]["mode"] == "branches" and dash["branch_count"] == 1

        # Review queue reflects the reviewer's pending work.
        status, raw = await asyncio.to_thread(_req, "/api/review-queue", "GET", lead_h)
        assert status == 200
        queue = json.loads(raw)["queue"]
        assert queue["to_review_count"] == 1
        assert queue["self_authored_waiting"] == 0  # the lead did not author this finding

        server.stop()
        await server.close_all_connections()

    asyncio.run(_run())


# --------------------------------------------------------------------------- #
# 11. Confidentiality guardrail on the live analyze endpoint
# --------------------------------------------------------------------------- #


def test_analyze_endpoint_masks_pii_before_model_and_rehydrates_output(tmp_path: Path) -> None:
    """The model must never see a customer account number, yet the auditor must."""
    from src.audit_engine import AuditReport

    bot_token = "123456:ABC-DEF-REDACTION"
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    store = _store(tmp_path, name="redact.db")
    logger = setup_logging(tmp_path / "redact.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="pass-123",
        knowledge_base_dir=kb_dir,
        db_path=tmp_path / "redact.db",
        log_file=tmp_path / "redact.log",
    )
    access = AccessController(
        allowed_user_ids={1001}, admin_user_ids={9001}, allow_authorized_uploads=False, logger=logger
    )

    seen_inputs: list[str] = []

    class _EchoEngine:
        def analyze_or_clarify(self, text: str, allow: bool = True) -> AuditReport:
            seen_inputs.append(text)
            return AuditReport(
                condition=f"Teller paid {text}",
                criteria="Cash Operations SOP Sec. 4.2",
                root_cause="Operating Effectiveness Failure",
                risk_type="Operational Risk",
                risk_severity="High — cash paid without signature",
                control_gap="Operating Effectiveness Failure — signature not verified",
                potential_impact="Loss exposure",
                recommendation="1. Enforce signature verification.",
                verification_evidence="☐ Signed withdrawal ticket",
            )

    def _init_data(uid: int) -> str:
        auth_date = int(time.time())
        user_json = json.dumps({"id": uid, "username": "auditor"}, separators=(",", ":"))
        pairs = sorted([("auth_date", str(auth_date)), ("query_id", "AAH"), ("user", user_json)])
        check_string = "\n".join(f"{k}={v}" for k, v in pairs)
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        sig = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        return urlencode(pairs + [("hash", sig)])

    from src.web_portal import build_web_handlers

    async def _run() -> None:
        app = tornado.web.Application(
            build_web_handlers(settings, store, logger, access=access, engine=_EchoEngine())
        )
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"

        def _post(path: str, payload: dict, headers: dict):
            import urllib.request

            req = urllib.request.Request(
                f"{base}{path}",
                data=json.dumps(payload).encode(),
                method="POST",
                headers={**headers, "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read())

        raw_text = "Customer A/C 1002345678 withdrawn ETB 250,000 without signature, phone 0911234567."
        status, body = await asyncio.to_thread(
            _post, "/api/analyze", {"finding": raw_text}, {"X-Telegram-Init-Data": _init_data(1001)}
        )
        assert status == 200 and body["type"] == "report"

        # 1) The model input contained pseudonyms only.
        assert seen_inputs, "engine was not called"
        assert "1002345678" not in seen_inputs[0]
        assert "0911234567" not in seen_inputs[0]
        assert "⟦ACCT-1⟧" in seen_inputs[0] and "⟦PHONE-1⟧" in seen_inputs[0]

        # 2) The auditor still receives the real identifiers, locally re-hydrated.
        assert "1002345678" in body["report"]["condition"]
        assert "0911234567" in body["report"]["condition"]
        assert body["pii_masked"] is True and body["pii_tokens"] >= 2

        server.stop()
        await server.close_all_connections()

    asyncio.run(_run())


# --------------------------------------------------------------------------- #
# 9. Demo dataset: usable for acceptance testing without breaking segregation
# --------------------------------------------------------------------------- #


def test_demo_dataset_is_authored_by_a_pseudo_identity(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "demo.db")
    officer = _actor(0, "admin", is_admin=True)

    created = repo.seed_demo(officer)
    assert created == {"engagements": 3, "findings": 4, "tickets": 0}

    findings = repo.list_findings(officer)
    assert len(findings) == 4
    # The officer who loaded the demo is not its author, so maker-checker is intact.
    assert {int(f["created_by"]) for f in findings} == {AuditRepository.DEMO_AUTHOR_ID}
    assert all(f["is_demo"] for f in findings)
    assert all(f["status"] == "submitted" for f in findings)

    # ...which means the same officer can review and approve them.
    queue = repo.review_queue(officer)
    assert queue["to_review_count"] == 4
    first = findings[0]["finding_id"]
    repo.transition_finding(officer, first, "review", note="Demo review.")
    repo.transition_finding(officer, first, "approve", note="Demo approval.")
    assert repo.get_finding(officer, first)["status"] == "approved"

    # It is a one-shot dataset.
    with pytest.raises(Exception):
        repo.seed_demo(officer)


def test_demo_dataset_cannot_be_seeded_outside_the_officer_scope(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "demo2.db")
    district_only = _actor(
        4001, "district_manager", districts=["ADW"], extra_perms={"manage_audit_plan": True}
    )
    # The demo dataset spans three districts, so a single-district officer must be refused
    # rather than silently given cross-district records.
    with pytest.raises(AuditAccessError):
        repo.seed_demo(district_only)
    assert repo.list_findings(district_only) == []


# --------------------------------------------------------------------------- #
# 10. Adding a Branch Operation Auditor with a real branch scope
# --------------------------------------------------------------------------- #


def test_scope_parser_reads_units_districts_and_branches() -> None:
    from src.security import parse_user_scope

    assert parse_user_scope("Bole Branch | ADE-002") == ("Bole Branch", [], ["ADE-002"])
    assert parse_user_scope("Bole Branch | ADE-002, ADE-005") == (
        "Bole Branch",
        [],
        ["ADE-002", "ADE-005"],
    )
    assert parse_user_scope("District Office | ADE,ADW") == ("District Office", ["ADE", "ADW"], [])
    assert parse_user_scope("Head Office") == ("Head Office", [], [])
    assert parse_user_scope("") == ("", [], [])
    # garbage tokens are ignored rather than stored
    assert parse_user_scope("Unit | , ,ADE-002 , ???") == ("Unit", [], ["ADE-002"])


def test_branch_auditor_sees_only_the_branches_they_are_given(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "scope.db")
    access = AccessController(allowed_user_ids={7001}, admin_user_ids=set())
    access.upsert_dynamic_user(
        7001,
        role="branch_auditor",
        label="Abebe Kebede",
        unit="Bole Branch",
        branches=["ADE-002"],
    )
    access.load_role_permissions({})
    info = access.get_user_role_info(7001)
    admin = _actor(9001, "admin", is_admin=True)

    scoped = Actor(
        user_id=7001,
        username="abebe",
        role=info["role"],
        role_label=info["role_label"],
        is_admin=bool(info["is_admin"]),
        permissions=dict(info["permissions"]),
        districts=list(info["districts"]),
        branches=list(info["branches"]),
    )
    assert scope_of(scoped)["mode"] == "branches"

    visible = repo.list_branches(scoped)
    assert [b["code"] for b in visible] == ["ADE-002"]
    assert len(repo.list_branches(admin)) == 30

    # and the finding register is scoped the same way
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    engagement = repo.create_engagement(lead, "ADE-002", period="2026-10")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    repo.create_finding(
        scoped,
        engagement["engagement_id"],
        {"finding_title": "Vault limit exceeded", "audit_area": "Cash Management", "severity": "High"},
    )
    assert len(repo.list_findings(scoped)) == 1
    other = Actor(
        user_id=7002,
        username="other",
        role="branch_auditor",
        permissions=dict(info["permissions"]),
        branches=["ADE-003"],
    )
    assert repo.list_findings(other) == []
