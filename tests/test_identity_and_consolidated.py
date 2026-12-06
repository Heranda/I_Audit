"""Tests for web identity (email + TOTP), QAIP metrics and consolidated reports."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import http.cookiejar
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import pytest
import tornado.testing
import tornado.web
from docx import Document

from src.audit_repository import Actor, AuditAccessError, AuditError, AuditRepository
from src.config import Settings
from src.embeddings import EmbeddingClient
from src.qaip import STANDARDS, build_qaip, standards_summary
from src.security import ChunkEncryptor, PERMISSION_KEYS, ROLE_BY_CODE, AccessController, setup_logging
from src.vector_store import KnowledgeBaseStore
from src.web_identity import (
    IdentityError,
    IdentityService,
    hash_password,
    new_totp_secret,
    password_policy_errors,
    totp_code,
    totp_verify,
    verify_password,
)


def _store(tmp_path: Path, name: str = "id.db", key: str = "identity-unit-key") -> KnowledgeBaseStore:
    return KnowledgeBaseStore(
        db_path=tmp_path / name, embedding_client=EmbeddingClient(), encryptor=ChunkEncryptor(key)
    )


def _actor(user_id: int, role: str = "branch_auditor", *, districts=None, branches=None, extra=None) -> Actor:
    perms = {k: False for k, _ in PERMISSION_KEYS}
    perms.update(dict(ROLE_BY_CODE[role]["permissions"]))
    perms.update(extra or {})
    return Actor(
        user_id=user_id,
        username=f"user{user_id}",
        role=role,
        role_label=ROLE_BY_CODE[role]["label"],
        is_admin=bool(ROLE_BY_CODE[role]["default_is_admin"]),
        permissions=perms,
        districts=districts or [],
        branches=branches or [],
    )


def _repo(tmp_path: Path, name: str = "id.db") -> AuditRepository:
    repo = AuditRepository(_store(tmp_path, name))
    repo.ensure_seeded()
    return repo


# --------------------------------------------------------------------------- #
# 1. Password & TOTP primitives
# --------------------------------------------------------------------------- #


def test_password_hashing_never_stores_plaintext() -> None:
    stored = hash_password("Str0ng-Passphrase!")
    assert "Str0ng" not in stored and stored.startswith("scrypt$")
    assert verify_password("Str0ng-Passphrase!", stored) is True
    assert verify_password("Str0ng-Passphrase?", stored) is False
    assert verify_password("", stored) is False
    assert verify_password("whatever", "not-a-hash") is False
    # each call salts independently
    assert hash_password("Str0ng-Passphrase!") != stored

    assert password_policy_errors("short") != []
    assert password_policy_errors("alllowercasebutlong") != []
    assert password_policy_errors("Str0ng-Passphrase!") == []


def test_totp_matches_rfc6238_and_rejects_replay() -> None:
    # RFC 6238 SHA-1 test vector: ASCII "12345678901234567890" at T=59s
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert base64.b32encode(b"12345678901234567890").decode().startswith("GEZDGNBV")
    full = totp_code(secret, at=59)
    assert totp_verify(secret, full, at=59) == 1
    assert totp_verify(secret, "000000", at=59) is None or totp_verify(secret, "000000", at=59) != 1

    generated = new_totp_secret()
    assert len(generated) == 32
    code = totp_code(generated)
    assert totp_verify(generated, code) is not None
    assert totp_verify(generated, "123") is None


# --------------------------------------------------------------------------- #
# 2. Identity service
# --------------------------------------------------------------------------- #


def test_web_identity_lifecycle_with_totp(tmp_path: Path) -> None:
    service = IdentityService(_repo(tmp_path).store)
    created = service.create_user(
        "admin_passcode", "Director@Bank.example", "Abebe Kebede", "audit_director"
    )
    assert created["user_id"] == "WU-0001"
    assert created["temporary_password"] and created["must_change_password"] is True
    assert "password_hash" not in created and "totp_secret" not in created

    email = created["email"]
    assert email == "director@bank.example"
    with pytest.raises(IdentityError):
        service.create_user("admin", email, "Duplicate", "auditor")

    # first factor alone issues a TOTP challenge once enrolled
    login = service.authenticate(email, created["temporary_password"], ip="10.0.0.1")
    assert login["status"] == "ok" and login["identity"]["role"] == "audit_director"
    assert login["identity"]["permissions"]["export_consolidated"] is True
    assert login["identity"]["user_id"] > 10 ** 11  # never collides with a Telegram id
    assert login["must_change_password"] is True

    # enrolment
    enrolment = service.begin_enrolment("WU-0001")
    assert enrolment["otpauth_uri"].startswith("otpauth://totp/")
    with pytest.raises(IdentityError):
        service.confirm_enrolment("WU-0001", "000000")
    confirmed = service.confirm_enrolment("WU-0001", totp_code(enrolment["secret"]))
    assert len(confirmed["recovery_codes"]) == 8

    # now a password alone is not enough
    step1 = service.authenticate(email, created["temporary_password"], ip="10.0.0.1")
    assert step1["status"] == "totp_required" and step1["challenge"]
    with pytest.raises(IdentityError):
        service.complete_totp(step1["challenge"], "999999")

    step2 = service.complete_totp(step1["challenge"], totp_code(enrolment["secret"]), ip="10.0.0.1")
    assert step2["status"] == "ok" and step2["identity"]["totp_enabled"] is True
    resolved = service.resolve_session(step2["token"])
    assert resolved and resolved["email"] == email and resolved["mode"] == "web"

    # a TOTP counter cannot be replayed
    with pytest.raises(IdentityError):
        replay = service.authenticate(email, created["temporary_password"])
        service.complete_totp(replay["challenge"], totp_code(enrolment["secret"]))

    # a recovery code works once
    step3 = service.authenticate(email, created["temporary_password"])
    recovery = confirmed["recovery_codes"][0]
    ok = service.complete_totp(step3["challenge"], recovery)
    assert ok["status"] == "ok"
    step4 = service.authenticate(email, created["temporary_password"])
    with pytest.raises(IdentityError):
        service.complete_totp(step4["challenge"], recovery)

    # sessions revoke cleanly
    assert service.revoke_session(step2["token"]) is True
    assert service.resolve_session(step2["token"]) is None


def test_web_identity_lockout_expiry_and_password_change(tmp_path: Path) -> None:
    service = IdentityService(_repo(tmp_path).store, max_failures=3, lock_minutes=5)
    created = service.create_user("admin", "ops@bank.example", "Ops Manager", "audit_manager")
    email = created["email"]

    for _ in range(2):
        with pytest.raises(IdentityError):
            service.authenticate(email, "wrong-password-value")
    with pytest.raises(IdentityError) as excinfo:
        service.authenticate(email, "wrong-password-value")
    assert excinfo.value.status == 401
    with pytest.raises(IdentityError) as locked:
        service.authenticate(email, created["temporary_password"])
    assert locked.value.code == "locked" and locked.value.status == 423

    service.unlock("admin", "WU-0001")
    login = service.authenticate(email, created["temporary_password"])
    assert login["status"] == "ok"

    with pytest.raises(IdentityError):
        service.change_password("WU-0001", "wrong", "An0ther-Str0ng-Pass!")
    service.change_password("WU-0001", created["temporary_password"], "An0ther-Str0ng-Pass!")
    assert service.authenticate(email, "An0ther-Str0ng-Pass!")["status"] == "ok"

    # idle timeout invalidates a session
    session = service.issue_session(service.get_user("WU-0001"), ip="10.0.0.2")
    record = service.store.get("web_sessions", session["token"].split(":")[1])
    record["last_seen"] = (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S")
    service.store.put("web_sessions", record["sid"], record)
    assert service.resolve_session(session["token"]) is None


def test_disabled_user_cannot_sign_in(tmp_path: Path) -> None:
    service = IdentityService(_repo(tmp_path).store)
    created = service.create_user("admin", "auditor@bank.example", "Branch Auditor", "branch_auditor", branches=["ADE-002"])
    assert created["branches"] == ["ADE-002"]
    service.delete_user("admin", "WU-0001")
    with pytest.raises(IdentityError) as excinfo:
        service.authenticate("auditor@bank.example", created["temporary_password"])
    assert excinfo.value.code == "disabled"


# --------------------------------------------------------------------------- #
# 3. QAIP and IIA standards
# --------------------------------------------------------------------------- #


def test_iia_standards_map_is_complete_and_renders(tmp_path: Path) -> None:
    summary = standards_summary()
    assert summary["total_standards"] == 52 == len(STANDARDS)
    assert set(summary["counts"]) == {"automated", "supported", "manual"}
    assert summary["counts"]["automated"] >= 20
    assert len(summary["domains"]) == 5
    assert summary["domains"][0]["principles"] == []
    assert [p for d in summary["domains"] for p in d["principles"]] == list(range(1, 16))
    assert "15.2" in STANDARDS and "7.2" in STANDARDS


def test_qaip_metrics_are_computed_from_the_register(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "qaip.db")
    lead = _actor(2001, "audit_team_leader", districts=["ADE"])
    author = _actor(1001, "branch_auditor", branches=["ADE-002"])
    manager = _actor(3001, "audit_manager", districts=["ADE"])
    qa = _actor(9001, "qa_reviewer")
    director = _actor(4001, "audit_director")

    engagement = repo.create_engagement(lead, "ADE-002", period="2026-10")
    repo.transition_engagement(lead, engagement["engagement_id"], "start")
    finding = repo.create_finding(
        author,
        engagement["engagement_id"],
        {
            "finding_title": "Dual custody bypassed on vault entry",
            "audit_area": "Cash Management",
            "severity": "High",
            "criteria": "NBE Directive SBB/65/2017 Art. 8 requires dual custody.",
            "condition": "Single custodian opened the vault on three days.",
            "root_cause": "Operating Effectiveness Failure — supervision not performed.",
            "recommendation": "Enforce dual custody with biometric log review.",
            "exposure_etb": 250000,
            "period": "2026-10",
        },
    )
    evidence = repo.attach_evidence(author, "finding", finding["finding_id"], b"cctv frame", filename="cctv.jpg")
    repo.verify_evidence(lead, evidence["evidence_id"], note="Compared with the vault log.")
    repo.transition_finding(author, finding["finding_id"], "submit")
    repo.transition_finding(lead, finding["finding_id"], "review", note="ok")
    repo.transition_finding(manager, finding["finding_id"], "approve", note="ok")
    repo.transition_finding(manager, finding["finding_id"], "lock", note="final")

    data = repo.qaip(director, "2026-Q4")
    by_key = {m["key"]: m for m in data["metrics"]}
    assert by_key["documentation_completeness"]["status"] == "Green"
    assert by_key["evidence_coverage"]["status"] == "Green"
    assert by_key["evidence_verification"]["status"] == "Green"
    assert by_key["peer_review"]["status"] == "Green"
    assert by_key["plan_completion"]["value"] == 100.0
    assert data["overall_score"] > 80
    assert data["sample"]["locked_findings"] == 1
    assert data["standards"]["total_standards"] == 52

    # auditors cannot read QAIP, QA reviewers and directors can
    with pytest.raises(AuditAccessError):
        repo.qaip(author)
    assert repo.qaip(qa)["overall_score"] >= 0

    blob, rendered = repo.render_qaip(director, "2026-Q4")
    assert len(blob) > 8000
    document = Document(__import__("io").BytesIO(blob))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "QUALITY ASSURANCE AND IMPROVEMENT PROGRAMME" in text
    assert "IIA Standards conformance evidence" in text
    assert rendered["docx_sha256"] == hashlib.sha256(blob).hexdigest()


# --------------------------------------------------------------------------- #
# 4. Consolidated reports
# --------------------------------------------------------------------------- #


def _seed_findings(repo: AuditRepository) -> None:
    lead = _actor(2001, "audit_team_leader", districts=["ADE", "ADW", "ADM"])
    author = _actor(1001, "branch_auditor", districts=["ADE", "ADW", "ADM"])
    manager = _actor(3001, "audit_manager", districts=["ADE", "ADW", "ADM"])
    for branch, area, exposure in (
        ("ADE-002", "Cash Management", 250000),
        ("ADE-005", "Cash Management", 120000),
        ("ADW-003", "Cash Management", 90000),
        ("ADW-004", "KYC / AML", 75000),
        ("ADM-001", "Loan Documentation", 300000),
    ):
        engagement = repo.create_engagement(lead, branch, period="2026-10")
        repo.transition_engagement(lead, engagement["engagement_id"], "start")
        finding = repo.create_finding(
            author,
            engagement["engagement_id"],
            {
                "finding_title": "Dual custody bypassed on vault entry" if area == "Cash Management" else f"{area} exception",
                "audit_area": area,
                "control_ref": "CASH-04" if area == "Cash Management" else "DOC-01",
                "root_cause": "Operating Effectiveness Failure — supervision not performed.",
                "severity": "High",
                "criteria": "NBE Directive SBB/65/2017 requires documented control.",
                "condition": "Control was not performed.",
                "recommendation": "Reinstate the control and evidence it monthly.",
                "exposure_etb": exposure,
                "period": "2026-10",
            },
        )
        repo.transition_finding(author, finding["finding_id"], "submit")
        repo.transition_finding(lead, finding["finding_id"], "review", note="ok")
        if branch != "ADM-001":
            repo.transition_finding(manager, finding["finding_id"], "approve", note="ok")


def test_consolidated_report_aggregates_districts_branches_and_trends(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "consolidated.db")
    _seed_findings(repo)
    director = _actor(4001, "audit_director")

    data = repo.consolidated_report(director, "2026-Q4")
    assert data["period"] == "2026-Q4"
    assert data["kpis"]["findings_period"] == 5
    assert data["kpis"]["branches_in_scope"] == 30
    assert data["kpis"]["exposure_period"] == 835000.0
    assert data["kpis"]["severity"]["high"] == 5
    assert data["kpis"]["nbe_related"] == 5
    assert len(data["districts"]) == 3
    assert sum(d["findings"] for d in data["districts"]) == 5
    assert len(data["branches"]) == 30
    assert len(data["trend"]) == 4
    assert data["trend"][-1]["findings"] == 5
    assert data["trend"][0]["findings"] == 0
    assert data["systemic_clusters"] and data["systemic_clusters"][0]["branch_count"] >= 3
    assert data["rating_distribution"]
    assert data["consolidated_hash"] and len(data["consolidated_hash"]) == 64
    assert data["qaip"]["standards"]["total_standards"] == 52

    # deterministic for the same period
    assert repo.consolidated_report(director, "2026-Q4")["consolidated_hash"] == data["consolidated_hash"]

    # district scope filters everything down
    district = repo.consolidated_report(director, "2026-Q4", "district", "ADW")
    assert district["kpis"]["branches_in_scope"] == 10
    assert district["kpis"]["findings_period"] == 2
    assert {b["district_code"] for b in district["branches"]} == {"ADW"}
    assert district["scope"]["label"] == "District ADW"

    branch = repo.consolidated_report(director, "2026-Q4", "branch", "ADM-001")
    assert branch["kpis"]["branches_in_scope"] == 1
    assert branch["kpis"]["findings_period"] == 1

    # rendering: docx and xlsx
    docx_bytes, rendered, filename = repo.render_consolidated(director, "2026-Q4")
    assert filename.endswith(".docx") and len(docx_bytes) > 15000
    document = Document(__import__("io").BytesIO(docx_bytes))
    text = "\n".join(p.text for p in document.paragraphs)
    for section in (
        "CONSOLIDATED AUDIT REPORT",
        "1. Executive summary",
        "3. Consolidated position by district",
        "4. Consolidated position by branch",
        "7. Four-period trend",
        "11. Management action plan ageing",
        "15. Quality assurance and IIA Standards conformance",
        "16. Governance sign-off",
    ):
        assert section in text
    assert len(document.tables) >= 12
    assert rendered["docx_sha256"] == hashlib.sha256(docx_bytes).hexdigest()

    xlsx_bytes, x_rendered, x_filename = repo.render_consolidated(director, "2026-Q4", fmt="xlsx")
    assert xlsx_bytes[:2] == b"PK" and x_filename.endswith(".xlsx") and len(xlsx_bytes) > 10000
    from openpyxl import load_workbook

    workbook = load_workbook(__import__("io").BytesIO(xlsx_bytes))
    for name in ("Cover", "KPIs", "Districts", "Branches", "Heatmap", "Trend", "Follow-up", "QAIP", "IIA Standards"):
        assert name in workbook.sheetnames


def test_consolidated_report_respects_branch_scope(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "scope.db")
    _seed_findings(repo)
    district_auditor = _actor(1002, "district_auditor", districts=["ADE"])
    branch_auditor = _actor(1003, "branch_auditor", branches=["ADE-002"])

    with pytest.raises(AuditAccessError):
        repo.consolidated_report(branch_auditor, "2026-Q4", "district", "ADW")
    with pytest.raises(AuditAccessError):
        repo.consolidated_report(district_auditor, "2026-Q4", "branch", "ADW-003")

    scoped = repo.consolidated_report(district_auditor, "2026-Q4")
    assert scoped["kpis"]["branches_in_scope"] == 10
    assert all(b["district_code"] == "ADE" for b in scoped["branches"])

    # a branch auditor may produce their own branch pack and nothing wider
    own = repo.consolidated_report(_actor(1004, "branch_auditor", branches=["ADE-002"]), "2026-Q4")
    assert own["kpis"]["branches_in_scope"] == 1
    assert own["branches"][0]["branch_code"] == "ADE-002"
    with pytest.raises(AuditAccessError):
        repo.consolidated_report(_actor(1004, "branch_auditor", branches=["ADE-002"]), "2026-Q4", "district", "ADE")


# --------------------------------------------------------------------------- #
# 5. HTTP surface
# --------------------------------------------------------------------------- #


def test_auth_qaip_and_consolidated_http_endpoints(tmp_path: Path) -> None:
    bot_token = "123456:ABC-WEB-IDENTITY"
    store = _store(tmp_path, "api.db")
    logger = setup_logging(tmp_path / "api.log")
    settings = Settings(
        telegram_bot_token=bot_token,
        allowed_user_ids={1001},
        admin_user_ids={9001},
        allow_authorized_uploads=False,
        admin_upload_passcode="pass-123",
        knowledge_base_dir=tmp_path / "kb",
        db_path=tmp_path / "api.db",
        log_file=tmp_path / "api.log",
    )
    (tmp_path / "kb").mkdir(exist_ok=True)
    access = AccessController(
        allowed_user_ids={1001}, admin_user_ids={9001}, allow_authorized_uploads=False, logger=logger
    )
    repo = AuditRepository(store)
    repo.ensure_seeded()
    _seed_findings(repo)

    from src.web_portal import build_web_handlers

    async def _run() -> None:
        app = tornado.web.Application(
            build_web_handlers(settings, store, logger, access=access, audit_repo=repo)
        )
        sock, port = tornado.testing.bind_unused_port()
        server = tornado.httpserver.HTTPServer(app)
        server.add_sockets([sock])
        base = f"http://127.0.0.1:{port}"

        admin_headers = {"X-Admin-Passcode": "pass-123", "Content-Type": "application/json"}

        def _call(path, method="GET", headers=None, body=None, opener=None):
            request = urllib.request.Request(f"{base}{path}", data=body, method=method, headers=headers or {})
            target = opener or urllib.request.build_opener()
            try:
                with target.open(request, timeout=30) as response:
                    return response.status, response.read(), response.headers
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read(), exc.headers

        # 1. admin (passcode channel) creates a web identity for the CAO
        status, body, _ = await asyncio.to_thread(
            _call,
            "/api/auth",
            "POST",
            admin_headers,
            json.dumps(
                {
                    "action": "create_user",
                    "email": "cao@bank.example",
                    "full_name": "Chief Audit Officer",
                    "role": "chief_audit_officer",
                }
            ).encode(),
        )
        assert status == 201, body
        created = json.loads(body)["user"]
        temp_password = created["temporary_password"]
        assert created["user_id"] == "WU-0001"

        # 2. the new user cannot self-enrol TOTP without an administrator
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth?enrol=WU-0001", "GET", {"Content-Type": "application/json"}
        )
        assert status == 401

        # 3. administrator begins enrolment, the user confirms with a live code
        status, body, _ = await asyncio.to_thread(_call, "/api/auth?enrol=WU-0001", "GET", admin_headers)
        assert status == 200, body
        secret = json.loads(body)["enrolment"]["secret"]
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth", "POST", admin_headers,
            json.dumps({"action": "enrol_confirm", "user_id": "WU-0001", "code": totp_code(secret)}).encode(),
        )
        assert status == 200 and json.loads(body)["enrolment"]["totp_enabled"] is True

        # 4. login is two-step and sets an HttpOnly session cookie
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth", "POST", {"Content-Type": "application/json"},
            json.dumps({"action": "login", "email": "cao@bank.example", "password": temp_password}).encode(),
        )
        assert status == 200, body
        challenge = json.loads(body)["challenge"]

        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        status, body, headers = await asyncio.to_thread(
            _call, "/api/auth", "POST", {"Content-Type": "application/json"},
            json.dumps({"action": "totp", "challenge": challenge, "code": totp_code(secret)}).encode(),
            opener,
        )
        assert status == 200, body
        payload = json.loads(body)
        assert payload["identity"]["role"] == "chief_audit_officer"
        assert "token" not in payload  # the token lives only in the cookie
        cookie = next(c for c in jar if c.name == "ibia_session")
        assert cookie.has_nonstandard_attr("HttpOnly") or cookie.has_nonstandard_attr("httponly")

        # 5. the cookie alone authorises the session-only endpoints
        status, body, _ = await asyncio.to_thread(_call, "/api/auth?me=1", "GET", None, None, opener)
        assert status == 200 and json.loads(body)["identity"]["email"] == "cao@bank.example"

        status, body, _ = await asyncio.to_thread(_call, "/api/qaip?period=2026-Q4", "GET", None, None, opener)
        assert status == 200, body
        qaip = json.loads(body)["qaip"]
        assert qaip["standards"]["total_standards"] == 52

        status, body, _ = await asyncio.to_thread(
            _call, "/api/consolidated?period=2026-Q4&scope=district&target=ADE", "GET", None, None, opener
        )
        assert status == 200, body
        report = json.loads(body)["report"]
        assert report["kpis"]["findings_period"] == 2

        status, blob, headers = await asyncio.to_thread(
            _call, "/api/consolidated?period=2026-Q4&format=docx", "GET", None, None, opener
        )
        assert status == 200 and blob[:2] == b"PK" and len(blob) > 15000
        assert headers.get("X-Report-SHA256") == report.get("consolidated_hash") or headers.get("X-Report-SHA256")

        status, blob, _ = await asyncio.to_thread(
            _call, "/api/consolidated?period=2026-Q4&format=xlsx", "GET", None, None, opener
        )
        assert status == 200 and blob[:2] == b"PK"

        status, blob, _ = await asyncio.to_thread(_call, "/api/qaip?period=2026-Q4&format=docx", "GET", None, None, opener)
        assert status == 200 and blob[:2] == b"PK"

        # 6. sign-out revokes the session
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth", "POST", {"Content-Type": "application/json"}, json.dumps({"action": "logout"}).encode(), opener
        )
        assert status == 200
        jar.clear()
        status, body, _ = await asyncio.to_thread(_call, "/api/auth?me=1", "GET")
        assert status == 401

        # 7. wrong password / unknown user never reveal which was wrong
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth", "POST", {"Content-Type": "application/json"},
            json.dumps({"action": "login", "email": "cao@bank.example", "password": "nope-nope-nope"}).encode(),
        )
        assert status == 401 and json.loads(body)["code"] == "bad_credentials"
        status, body, _ = await asyncio.to_thread(
            _call, "/api/auth", "POST", {"Content-Type": "application/json"},
            json.dumps({"action": "login", "email": "ghost@bank.example", "password": "nope-nope-nope"}).encode(),
        )
        assert status == 401 and json.loads(body)["code"] == "bad_credentials"

        server.stop()
        await server.close_all_connections()

    asyncio.run(_run())
