"""Generate populated sample reports (no side effects on production).

Creates a throw-away SQLite register, seeds a realistic pilot dataset through the
normal repository API (so every hash chain, rating and follow-up figure is genuine),
then writes the consolidated report (.docx and .xlsx) and the QAIP report.

Usage::

    python -m tools.sample_reports [output_dir]
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.audit_engine import AuditReport  # noqa: E402
from src.audit_repository import Actor, AuditRepository  # noqa: E402
from src.embeddings import EmbeddingClient  # noqa: E402
from src.security import (  # noqa: E402
    PERMISSION_KEYS,
    ROLE_BY_CODE,
    ChunkEncryptor,
)
from src.report_builder import export_management_report_docx  # noqa: E402
from src.vector_store import KnowledgeBaseStore  # noqa: E402

AREAS = (
    "Cash Management",
    "KYC / AML",
    "Loan Documentation",
    "Trade Finance",
    "Fixed Assets",
    "Digital Banking",
    "IFB Operations",
    "Expense & GL",
)
TITLES = {
    "Cash Management": "Vault dual custody bypassed on cash movement",
    "KYC / AML": "Customer due diligence file incomplete at onboarding",
    "Loan Documentation": "Collateral valuation report older than 12 months",
    "Trade Finance": "Import LC documents released before margin collection",
    "Fixed Assets": "Asset tagging not performed after branch relocation",
    "Digital Banking": "Mobile banking agent limit override without approval",
    "IFB Operations": "Profit distribution schedule not approved by the committee",
    "Expense & GL": "Suspense account aged beyond the 30-day limit",
}
ROOT_CAUSES = (
    "Operating Effectiveness Failure — supervisory check not performed.",
    "Design Deficiency — procedure does not require a second signature.",
    "Operating Effectiveness Failure — checklist not evidenced.",
    "Design Deficiency — system enforces no mandatory field.",
)


def actor(user_id: int, role: str, districts=None, branches=None) -> Actor:
    perms = {k: False for k, _ in PERMISSION_KEYS}
    perms.update(dict(ROLE_BY_CODE[role]["permissions"]))
    return Actor(
        user_id=user_id,
        username=f"sample{user_id}",
        role=role,
        role_label=ROLE_BY_CODE[role]["label"],
        is_admin=bool(ROLE_BY_CODE[role]["default_is_admin"]),
        permissions=perms,
        districts=districts or [],
        branches=branches or [],
    )


def build_repository(db_path: Path) -> AuditRepository:
    store = KnowledgeBaseStore(
        db_path=db_path, embedding_client=EmbeddingClient(), encryptor=ChunkEncryptor("sample-key-not-secret")
    )
    repo = AuditRepository(store)
    repo.ensure_seeded()
    return repo


def seed(repo: AuditRepository) -> None:
    lead = actor(2001, "audit_team_leader", districts=["ADE", "ADW", "ADM"])
    author = actor(1001, "branch_auditor", districts=["ADE", "ADW", "ADM"])
    manager = actor(3001, "audit_manager", districts=["ADE", "ADW", "ADM"])
    verifier = actor(5001, "district_manager", districts=["ADE", "ADW", "ADM"])

    branches = repo.list_branches(manager, include_stats=False)
    periods = ["2026-01", "2026-04", "2026-07", "2026-10"]
    current_period = periods[-1]
    today = date.today()

    for index, branch in enumerate(branches):
        code = str(branch["code"])
        district = str(branch["district_code"])
        # every branch is audited at least once; risk tier drives the volume
        tier = int(branch.get("risk_tier") or 3)
        audited_periods = periods[1:] if tier <= 2 else ([periods[2:]] [0] if tier == 3 else [periods[-1]])
        for period in audited_periods:
            try:
                engagement = repo.create_engagement(lead, code, period=period)
                repo.transition_engagement(lead, engagement["engagement_id"], "start")
            except Exception:
                continue
            finding_count = 1 + (index + len(period)) % 4
            for number in range(finding_count):
                area = AREAS[(index + number) % len(AREAS)]
                severity = ("Critical", "High", "High", "Medium", "Medium", "Low")[(index + number) % 6]
                exposure = 25_000 + ((index * 37 + number * 91) % 30) * 12_500
                payload = {
                    "finding_title": TITLES[area],
                    "audit_area": area,
                    "control_ref": f"{area[:4].upper()}-{(number % 6) + 1:02d}",
                    "root_cause": ROOT_CAUSES[(index + number) % len(ROOT_CAUSES)],
                    "severity": severity,
                    "criteria": "NBE Directive SBB/65/2017 and the bank's approved procedure require the control to operate.",
                    "condition": "Testing of the sample population showed the control did not operate as designed.",
                    "recommendation": "Reinstate the control, evidence it monthly and report exceptions to the District Manager.",
                    "exposure_etb": exposure,
                    "period": period,
                    "action_owner": f"Branch Manager {code}",
                    "target_due_date": (today + timedelta(days=30 + (index % 5) * 30)).isoformat()
                    if index % 4
                    else (today - timedelta(days=10 + index % 40)).isoformat(),
                }
                finding = repo.create_finding(author, engagement["engagement_id"], payload)
                if number % 3 != 1:
                    evidence = repo.attach_evidence(
                        author, "finding", finding["finding_id"], b"sample evidence object", filename="sample.pdf"
                    )
                    if index % 3 != 2:
                        repo.verify_evidence(lead, evidence["evidence_id"], note="Sample verification")
                repo.transition_finding(author, finding["finding_id"], "submit")
                if index % 7 == 3 and number == 0:
                    repo.transition_finding(
                        manager, finding["finding_id"], "return", note="Clarify the sample", reason="Sample population unclear"
                    )
                    continue
                repo.transition_finding(lead, finding["finding_id"], "review", note="Reviewed")
                # earlier periods are closed out; the current period is in flight
                closed_out = period != current_period
                if closed_out or index % 5 != 0:
                    repo.transition_finding(manager, finding["finding_id"], "approve", note="Approved")
                if closed_out or (index % 3 == 0 and index % 5 != 0):
                    repo.transition_finding(manager, finding["finding_id"], "lock", note="Final for the period")
                if number % 2 == 0:
                    try:
                        ticket = repo.create_ticket(
                            manager,
                            finding["finding_id"],
                            owner_name=f"Branch Manager {code}",
                            target_date=payload["target_due_date"],
                        )
                        if closed_out or index % 6 == 0:
                            owner = actor(6000 + index, "branch_manager", branches=[code])
                            repo.update_ticket(
                                owner,
                                ticket["ticket_id"],
                                progress_note="Corrective action implemented and evidenced.",
                                state="Ready for Verification",
                                evidence="Branch checklist and monthly reconciliation attached.",
                            )
                            repo.verify_ticket(
                                verifier, ticket["ticket_id"], evidence="Monthly reconciliation reviewed", note="Verified"
                            )
                    except Exception:
                        pass




def _management_reports(repo: AuditRepository, director: Actor) -> list[AuditReport]:
    """Turn the strongest findings of the period into management-report objects."""
    findings = repo.list_findings(director)
    ranked = sorted(
        findings,
        key=lambda f: ({"critical": 0, "high": 1, "medium": 2, "low": 3}.get(str(f.get("severity")), 4),
                       -float(f.get("exposure_etb") or 0)),
    )[:6]
    reports: list[AuditReport] = []
    for finding in ranked:
        reports.append(
            AuditReport(
                condition=str(finding.get("condition") or finding.get("finding_title") or ""),
                criteria=str(finding.get("criteria") or ""),
                root_cause=str(finding.get("cause") or finding.get("root_cause") or ""),
                risk_type="Operational",
                risk_severity=str(finding.get("severity") or "medium").title(),
                control_gap="Operating effectiveness of the control",
                potential_impact=str(finding.get("recommendation") or ""),
                recommendation=str(finding.get("recommendation") or ""),
                verification_evidence="Signed monthly checklist and reconciliation reviewed by Internal Audit.",
                retrieved_chunks=[],
                annex_title="",
                annex_columns=[],
                annex_rows=[],
                audit_area=str(finding.get("audit_area") or ""),
                finding_title=str(finding.get("finding_title") or ""),
                exposure_etb=float(finding.get("exposure_etb") or 0),
                action_owner=str(finding.get("action_owner") or "Branch Manager"),
                target_due_date=str(finding.get("target_due_date") or ""),
                follow_up_status="Rectified" if str(finding.get("follow_up_status")).lower() in {"rectified", "closed"} else "Unrectified",
                mgmt_response="Accepted; corrective action assigned with a dated owner.",
            )
        )
    return reports

def main(argv: list[str]) -> int:
    out_dir = Path(argv[1]) if len(argv) > 1 else Path("samples")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        repo = build_repository(Path(tmp) / "sample.db")
        seed(repo)
        director = actor(4001, "audit_director")

        data = repo.consolidated_report(director, "2026-Q4")
        docx_bytes, _, docx_name = repo.render_consolidated(director, "2026-Q4", fmt="docx")
        xlsx_bytes, _, xlsx_name = repo.render_consolidated(director, "2026-Q4", fmt="xlsx")
        qaip_bytes, _ = repo.render_qaip(director, "2026-Q4")
        board_bytes, _board = repo.render_board_pack(director, "2026-Q4")
        management_bytes, management_name = export_management_report_docx(
            _management_reports(repo, director),
            auditor_label="Sample Lead Auditor",
            metadata={
                "bank_name": "Bank Internal Audit Department",
                "entity_name": "30-Branch Pilot (ADE · ADW · ADM)",
                "audit_period": "Q4 2026",
                "report_ref": "IA-CONS-2026-Q4",
            },
        )

        (out_dir / f"SAMPLE_{docx_name}").write_bytes(docx_bytes)
        (out_dir / f"SAMPLE_{xlsx_name}").write_bytes(xlsx_bytes)
        (out_dir / "SAMPLE_QAIP_Report_2026-Q4.docx").write_bytes(qaip_bytes)
        (out_dir / "SAMPLE_Board_Audit_Committee_Report_2026-Q4.docx").write_bytes(board_bytes)
        (out_dir / f"SAMPLE_{management_name}").write_bytes(management_bytes)

        print(
            f"findings={data['kpis']['findings_period']} branches={len(data['branches'])} "
            f"exposure={data['kpis']['exposure_period']:,.0f} "
            f"districts={len(data['districts'])} trends={len(data['trend'])} "
            f"qaip={data['qaip']['overall_score']}%"
        )
        for name in (docx_name, xlsx_name):
            print("wrote", out_dir / f"SAMPLE_{name}")
        print("wrote", out_dir / "SAMPLE_QAIP_Report_2026-Q4.docx")
        print("wrote", out_dir / "SAMPLE_Board_Audit_Committee_Report_2026-Q4.docx")
        print("wrote", out_dir / f"SAMPLE_{management_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
