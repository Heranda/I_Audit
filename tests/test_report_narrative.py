"""Tests for the deterministic narrative layer used by the Board and management reports."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from docx import Document

from src.audit_repository import Actor, AuditRepository
from src.board_reports import build_pack_data, render_board_pack_docx
from src.consolidated_reports import build_consolidated_data, render_consolidated_docx
from src.embeddings import EmbeddingClient
from src.report_builder import export_management_report_docx
from src.audit_engine import AuditReport
from src.report_narrative import (
    AGEING_EXPLANATION,
    METHOD_STEPS,
    _severity_phrase,
    RATING_EXPLANATION,
    SEVERITY_EXPLANATION,
    ageing_commentary,
    board_asks,
    board_key_messages,
    branch_commentary,
    district_commentary,
    glossary,
    movement,
    recurrence_commentary,
    severity_summary,
    trend_commentary,
)
from src.security import ChunkEncryptor, PERMISSION_KEYS, ROLE_BY_CODE
from src.vector_store import KnowledgeBaseStore


def _docx_text(blob: bytes) -> str:
    document = Document(io.BytesIO(blob))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# Narrative primitives
# --------------------------------------------------------------------------- #


def test_movement_explains_direction_and_handles_edge_cases() -> None:
    rising = movement(12, 8, "findings")
    assert "increased by 4" in rising and "50%" in rising
    falling = movement(4, 10, "findings")
    assert "decreased by 6" in falling and "60%" in falling
    assert "unchanged" in movement(5, 5, "findings")
    first = movement(7, 0, "findings")
    assert "against none in the prior period" in first
    none = movement(0, 0, "findings")
    assert "were recorded in either period" in none
    exposure = movement(250000, 100000, "quantified exposure", plural=False)
    assert "increased by 150,000" in exposure and "150%" in exposure
    assert movement("n/a", "n/a") .startswith("No comparable")


def test_severity_summary_and_reference_tables_are_consistent() -> None:
    text = severity_summary({"by_severity": {"critical": 1, "high": 2, "medium": 3, "low": 0, "informational": 0}})
    assert "1 critical" in text and "2 high" in text and "3 medium" in text
    assert "3 of them (50.0%)" in text
    assert severity_summary({"by_severity": {}}).startswith("No findings")
    assert {band for band, _, _ in SEVERITY_EXPLANATION} == {
        "Critical", "High", "Medium", "Low", "Informational"
    }
    assert {band for band, _ in RATING_EXPLANATION} == {
        "Strong", "Satisfactory", "Needs Improvement", "Unsatisfactory", "Critical", "Not rated"
    }
    assert {"1-30 days overdue", "Over 90 days overdue", "No target date"} <= {b for b, _ in AGEING_EXPLANATION}
    terms = dict(glossary())
    assert "Management Action Plan (MAP)" in terms and "Systemic pattern" in terms
    assert len(METHOD_STEPS) >= 6


def test_board_messages_reflect_the_data() -> None:
    empty = board_key_messages({"current": {"findings_total": 0}, "follow_up": {}, "coverage": {}})
    assert empty[0]["headline"].startswith("No findings")

    pack = {
        "period": "2026-Q4",
        "current": {
            "findings_total": 6,
            "branches_audited": 5,
            "open_findings": 4,
            "exposure_etb": 900000,
            "by_severity": {"critical": 1, "high": 2, "medium": 3},
        },
        "follow_up": {
            "open": 5,
            "overdue": 3,
            "overdue_items": [{"ticket_id": "TKT-2026-0007", "branch_code": "ADE-002", "target_date": "2026-09-01"}],
        },
        "coverage": {"overdue_branches": 2, "overdue_branch_codes": ["ADW-009", "ADM-004"]},
        "ratings": {"Unsatisfactory": 2, "Critical": 1},
        "systemic_clusters": [
            {"title": "Dual custody bypassed", "area": "Cash Management", "branch_count": 4, "severity": "High"}
        ],
        "top_exposure": [{"finding_id": "FND-2026-0002", "branch_code": "ADE-002", "exposure_etb": 400000}],
        "nbe": {"findings_citing_nbe_or_directive": 2},
    }
    messages = board_key_messages(pack)
    assert 3 <= len(messages) <= 5
    joined = " ".join(m["headline"] + " " + m["body"] for m in messages)
    assert "1 critical, 2 high and 3 medium findings" in joined
    assert "Dual custody bypassed" in joined
    assert "3 management action(s) are past their agreed target date" in joined
    assert "TKT-2026-0007" in joined
    assert all(m["ask"] for m in messages)

    asks = board_asks(pack)
    assert any("Note the 6 finding(s)" in a for a in asks)
    assert any("Approve escalation of the 3 overdue" in a for a in asks)
    assert any("critical finding(s) individually" in a for a in asks)
    assert asks[-1].startswith("Confirm that this pack may be locked")


def test_severity_phrase_only_names_populated_bands() -> None:
    assert _severity_phrase({"critical": 0, "high": 3, "medium": 9}) == "3 high and 9 medium findings"
    assert _severity_phrase({"critical": 1, "high": 0, "medium": 0}) == "1 critical finding"
    assert _severity_phrase({"critical": 0, "high": 1, "medium": 0}) == "1 high finding"
    assert (
        _severity_phrase({"critical": 10, "high": 25, "medium": 12})
        == "10 critical, 25 high and 12 medium findings"
    )
    assert _severity_phrase({}) == "no critical, high or medium findings"


def test_section_commentary_is_data_driven() -> None:
    rows = [
        {"district_code": "ADE", "district_name": "", "branches": 10, "audited": 8, "coverage_percent": 80.0,
         "findings": 9, "critical_high": 4, "exposure_etb": 500000, "open_findings": 6, "tickets_open": 5,
         "tickets_overdue": 2, "avg_score": 68.4},
        {"district_code": "ADW", "district_name": "", "branches": 10, "audited": 4, "coverage_percent": 40.0,
         "findings": 3, "critical_high": 1, "exposure_etb": 900000, "open_findings": 2, "tickets_open": 3,
         "tickets_overdue": 1, "avg_score": 81.0},
    ]
    text = district_commentary(rows)
    assert "ADE carries the largest finding count (9)" in text
    assert "ADW the largest quantified exposure" in text
    assert "81.0" in text
    assert "3 action(s) are overdue" in text

    branches = [
        {"branch_code": "ADE-001", "rating": "Critical", "score": 28.0, "findings_period": 5},
        {"branch_code": "ADE-002", "rating": "Satisfactory", "score": 78.0, "findings_period": 2},
        {"branch_code": "ADE-003", "rating": "Strong", "score": 91.0, "findings_period": 1},
    ]
    text = branch_commentary(branches)
    assert "ADE-001 (Critical, score 28.0, 5 finding(s))" in text
    assert "2 of 3 rated branch(es)" in text
    assert "no branch has been rated" in branch_commentary([{"branch_code": "A", "rating": "Not rated"}]).lower()

    trend = [
        {"period": "2026-Q1", "findings": 4, "exposure_etb": 100000, "tickets_overdue": 1},
        {"period": "2026-Q2", "findings": 7, "exposure_etb": 400000, "tickets_overdue": 3},
    ]
    text = trend_commentary(trend)
    assert "finding count is rising" in text and "2026-Q2" in text
    assert "Overdue actions have increased" in text
    assert "A trend needs at least two" in trend_commentary([{"period": "2026-Q1"}])

    ageing = ageing_commentary(
        {
            "open": 6,
            "overdue": 4,
            "buckets": {"1-30 days overdue": 2, "Over 90 days overdue": 2},
            "items": [
                {"owner": "Branch Manager ADE-001", "days": 120},
                {"owner": "Branch Manager ADE-001", "days": 30},
                {"owner": "Ops Manager", "days": 45},
            ],
        }
    )
    assert "4 of 6 open action(s) are past target" in ageing
    assert "more than 90 days overdue" in ageing
    assert "Branch Manager ADE-001 (2 action(s))" in ageing

    assert recurrence_commentary([]).startswith("No control failure has recurred")
    recurring = recurrence_commentary(
        [{"title": "Vault dual custody bypassed", "area": "Cash", "period_count": 3, "branch_count": 5}]
    )
    assert "1 control failure(s) have reappeared" in recurring
    assert "did not change the underlying behaviour" in recurring


# --------------------------------------------------------------------------- #
# Rendered documents carry the explanation
# --------------------------------------------------------------------------- #


def _repo(tmp_path: Path) -> AuditRepository:
    store = KnowledgeBaseStore(
        db_path=tmp_path / "narr.db",
        embedding_client=EmbeddingClient(),
        encryptor=ChunkEncryptor("narrative-test-key"),
    )
    repo = AuditRepository(store)
    repo.ensure_seeded()
    return repo


def _actor(user_id: int, role: str, districts=None, branches=None) -> Actor:
    perms = {k: False for k, _ in PERMISSION_KEYS}
    perms.update(dict(ROLE_BY_CODE[role]["permissions"]))
    return Actor(
        user_id=user_id,
        username=f"u{user_id}",
        role=role,
        role_label=ROLE_BY_CODE[role]["label"],
        is_admin=bool(ROLE_BY_CODE[role]["default_is_admin"]),
        permissions=perms,
        districts=districts or [],
        branches=branches or [],
    )


def _seed(repo: AuditRepository) -> None:
    lead = _actor(2001, "audit_team_leader", districts=["ADE", "ADW"])
    author = _actor(1001, "branch_auditor", districts=["ADE", "ADW"])
    manager = _actor(3001, "audit_manager", districts=["ADE", "ADW"])
    for branch, exposure in (("ADE-002", 250000), ("ADE-005", 120000), ("ADW-003", 90000)):
        engagement = repo.create_engagement(lead, branch, period="2026-10")
        repo.transition_engagement(lead, engagement["engagement_id"], "start")
        finding = repo.create_finding(
            author,
            engagement["engagement_id"],
            {
                "finding_title": "Dual custody bypassed on vault entry",
                "audit_area": "Cash Management",
                "control_ref": "CASH-04",
                "root_cause": "Operating Effectiveness Failure — supervision not performed.",
                "severity": "High",
                "criteria": "NBE Directive SBB/65/2017 requires dual custody.",
                "condition": "A single custodian opened the vault.",
                "recommendation": "Enforce dual custody and review the log monthly.",
                "exposure_etb": exposure,
                "period": "2026-10",
                "action_owner": f"Branch Manager {branch}",
                "target_due_date": "2026-11-15",
            },
        )
        repo.transition_finding(author, finding["finding_id"], "submit")
        repo.transition_finding(lead, finding["finding_id"], "review", note="ok")
        repo.transition_finding(manager, finding["finding_id"], "approve", note="ok")


def test_board_pack_contains_explanation_and_appendices(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _seed(repo)
    director = _actor(4001, "audit_director")
    blob, data = repo.render_board_pack(director, "2026-Q4")
    text = _docx_text(blob)

    for expected in (
        "How to read this pack",
        "Basis of preparation and methodology",
        "1.1 Key messages",
        "1.2 What the Committee is asked to note and approve",
        "Appendix A — Findings Register for the Period",
        "Appendix B — Severity, Rating and Definition Reference",
        "Appendix C — Data Quality and Limitations",
        "Escalation protocol applied to management actions",
        "Governance Sign-Off",
    ):
        assert expected in text, expected

    # the narrative is part of the payload (and therefore of the sealed hash)
    narrative = data["narrative"]
    assert narrative["key_messages"] and narrative["asks"]
    assert narrative["reading"]["heatmap"]
    assert len(narrative["methodology"]) >= 5
    assert data["period_findings"] and data["period_findings"][0]["finding_id"]


def test_consolidated_report_contains_explanation_and_appendices(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _seed(repo)
    director = _actor(4001, "audit_director")
    data = repo.consolidated_report(director, "2026-Q4")
    blob, _, _ = repo.render_consolidated(director, "2026-Q4")
    text = _docx_text(blob)

    for expected in (
        "How to read this report",
        "Basis of preparation and methodology",
        "1.1 Key messages for management and the Board",
        "1.2 What the Board Audit Committee is asked to note and approve",
        "17. Management actions requested",
        "Appendix A — Findings register for the period",
        "Appendix B — Severity, rating and definition reference",
        "Appendix C — Basis of preparation, data quality and limitations",
        "Document control",
    ):
        assert expected in text, expected

    narrative = data["narrative"]
    assert len(narrative["overview"]) >= 4
    assert narrative["management_actions"]
    assert narrative["commentary"]["districts"] and narrative["commentary"]["ageing"]
    # the narrative must not contradict the figures it explains
    assert str(data["kpis"]["findings_period"]) in narrative["overview"][0]
    assert data["period_findings"]


def test_management_report_contains_explanation(tmp_path: Path) -> None:
    report = AuditReport(
        condition="Vault register not reconciled daily at Kazanchis Branch.",
        criteria="Cash Operations SOP 4.2.1 requires daily dual-custody reconciliation.",
        root_cause="Operating Effectiveness Failure — supervisory check not performed.",
        risk_type="Operational",
        risk_severity="High",
        control_gap="Monitoring control not operating",
        potential_impact="Undetected cash shortage and NBE finding.",
        recommendation="Reconcile daily with dual signatures and review monthly.",
        verification_evidence="Signed daily register and monthly review memo.",
        retrieved_chunks=[],
        annex_title="",
        annex_columns=[],
        annex_rows=[],
        audit_area="Cash Management",
        finding_title="Daily vault reconciliation not performed",
        exposure_etb=250000.0,
        action_owner="Branch Manager",
        target_due_date="2026-12-31",
        follow_up_status="Unrectified",
        mgmt_response="Agreed; register to be reconciled daily.",
    )
    blob, name = export_management_report_docx([report], auditor_label="Sample Auditor")
    assert name.endswith(".docx")
    text = _docx_text(blob)
    for expected in (
        "How to read this report",
        "1.0 What management is asked to do",
        "2.1 Basis of preparation, evidence and documentation",
        "4.1 Definitions, rating basis and limitations",
        "Limitations of this report",
        "Management Action Plan (MAP)",
    ):
        assert expected in text, expected
