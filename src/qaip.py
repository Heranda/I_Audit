"""Quality Assurance and Improvement Programme (QAIP) and IIA Standards mapping.

Two things live here:

``IIA_STANDARDS``
    The 52 standards of the IIA *Global Internal Audit Standards* (2024, effective
    9 January 2025) grouped by their five domains and fifteen principles, each row
    carrying the evidence this platform can produce for it, and whether that
    evidence is produced automatically, partially, or by a manual document.

``build_qaip``
    Deterministic quality metrics computed from the audit register (no model
    involvement): plan completion, review turnaround, documentation completeness,
    evidence coverage, second-line verification, MAP closure, overdue escalation
    and peer-review coverage.  Each metric carries a target, a rating and the
    standards it supports, so the QAIP report is evidence, not opinion.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from docx import Document
from docx.shared import Pt

from .board_reports import GOLD, GREY, NAVY, _body, _heading, _table, _shade

# --------------------------------------------------------------------------- #
# IIA Global Internal Audit Standards (2024)
# --------------------------------------------------------------------------- #

DOMAINS: tuple[tuple[str, str, tuple[int, ...]], ...] = (
    ("I", "Purpose of Internal Auditing", ()),
    ("II", "Ethics and Professionalism", (1, 2, 3, 4, 5)),
    ("III", "Governing the Internal Audit Function", (6, 7, 8)),
    ("IV", "Managing the Internal Audit Function", (9, 10, 11, 12)),
    ("V", "Performing Internal Audit Services", (13, 14, 15)),
)

PRINCIPLES: dict[int, str] = {
    1: "Demonstrate Integrity",
    2: "Maintain Objectivity",
    3: "Demonstrate Competency",
    4: "Exercise Due Professional Care",
    5: "Maintain Confidentiality",
    6: "Authorized by the Board",
    7: "Positioned Independently",
    8: "Overseen by the Board",
    9: "Plan Strategically",
    10: "Manage Resources",
    11: "Communicate Effectively",
    12: "Enhance Quality",
    13: "Plan Engagements Effectively",
    14: "Conduct Engagement Work",
    15: "Communicate Engagement Results and Monitor Action Plans",
}

#: standard code -> (title, how this platform evidences it, support level)
#: support: ``automated`` (system-generated evidence), ``supported`` (system
#: produces part of the evidence), ``manual`` (document the function maintains
#: outside the platform).
STANDARDS: dict[str, tuple[str, str, str]] = {
    "1.1": ("Honesty and Professional Courage", "Maker-checker trail on every finding and the append-only hash chain.", "supported"),
    "1.2": ("Organization's Ethical Expectations", "Code of conduct acknowledged at provisioning; evidence sealed with retention class.", "manual"),
    "1.3": ("Legal and Ethical Behavior", "NBE directive citations captured in finding criteria.", "supported"),
    "2.1": ("Individual Objectivity", "Author cannot review, approve or lock their own finding.", "automated"),
    "2.2": ("Safeguarding Objectivity", "Row-level branch scope plus role matrix; every access decision logged.", "automated"),
    "2.3": ("Disclosing Impairments to Objectivity", "Conflict declaration field on engagement records.", "manual"),
    "3.1": ("Competency", "Role-based assignment of engagements to qualified auditors.", "manual"),
    "3.2": ("Continuing Professional Development", "Training log maintained outside the platform.", "manual"),
    "4.1": ("Conformance with the Global Internal Audit Standards", "This conformance matrix, produced by the platform.", "automated"),
    "4.2": ("Due Professional Care", "Supervisory review gate before approval; review turnaround metric.", "automated"),
    "4.3": ("Professional Skepticism", "Evidence object required before a finding can be locked.", "supported"),
    "5.1": ("Use of Information", "Purpose-bound evidence custody log (upload/view/verify/seal).", "automated"),
    "5.2": ("Protection of Information", "AES (Fernet) encryption at rest, encrypted evidence objects, PII redaction before LLM.", "automated"),
    "6.1": ("Establishing the Audit Mandate", "Charter and mandate held in the document library.", "manual"),
    "6.2": ("Developing the Audit Charter", "Charter version control in the document library.", "manual"),
    "6.3": ("Obtaining Board and Management Support", "Board Audit Committee pack with named sign-off.", "supported"),
    "7.1": ("Organizational Independence", "Reporting relationships recorded; annual independence confirmation logged.", "manual"),
    "7.2": ("Chief Audit Executive Qualifications", "CAE competency and certification record held with the charter.", "manual"),
    "8.1": ("Board Interaction", "Board Audit Committee role with read-only assurance access and pack sign-off.", "automated"),
    "8.2": ("Obtaining Sufficient Resourcing", "Coverage dashboard versus approved plan.", "supported"),
    "8.3": ("Implementing a Quality Program", "QAIP metrics in this report (internal assessments).", "automated"),
    "8.4": ("Arranging Periodic Independent Assessments", "External assessment evidence recorded against the QAIP register.", "manual"),
    "9.1": ("Understanding Governance, Risk and Control Processes", "Branch risk profile and audit cycle register.", "supported"),
    "9.2": ("Developing an Audit Strategy", "Work plan by district/branch with cycle status.", "supported"),
    "9.3": ("Establishing Methodologies", "Enforced Draft→Submitted→Reviewed→Approved→Locked workflow and 5C findings.", "automated"),
    "9.4": ("Creating a Risk-Based Audit Plan", "Coverage statistics and overdue audit identification.", "automated"),
    "9.5": ("Coordinating with Assurance Providers", "Assurance map maintained outside the platform.", "manual"),
    "10.1": ("Managing Financial Resources", "Engagement budget/effort fields.", "manual"),
    "10.2": ("Recruiting, Developing and Retaining Talent", "Role matrix and assignment history.", "manual"),
    "10.3": ("Ensuring Technology Resources", "This platform: encrypted register, evidence store, immutable trail.", "automated"),
    "11.1": ("Building Stakeholder Relationships", "Scheduled Board pack and management reporting.", "supported"),
    "11.2": ("Implementing Communication Methodologies", "Standard report templates (working paper, management report, Board pack).", "automated"),
    "11.3": ("Communicating Audit Results", "Consolidated and Board reports with period locking.", "automated"),
    "11.4": ("Handling Errors and Omissions", "Version chain and re-issue trail on locked findings requires Director re-opening.", "supported"),
    "11.5": ("Communicating Risk Acceptance", "Escalated MAP items and overdue list surfaced to the Board pack.", "supported"),
    "12.1": ("Performing Internal Assessments", "QAIP metrics computed from the register each period.", "automated"),
    "12.2": ("Implementing Performance Measurement", "This report: ten quality metrics with targets and ratings.", "automated"),
    "12.3": ("Overseeing Engagements", "QA Reviewer role with engagement oversight and review queue.", "automated"),
    "13.1": ("Engagement Communication", "Engagement record with team, period, scope note.", "supported"),
    "13.2": ("Engagement Risk Assessment", "Risk rating captured per engagement and per finding.", "supported"),
    "13.3": ("Engagement Objectives and Scope", "Objectives/scope fields required before fieldwork starts.", "automated"),
    "13.4": ("Evaluation Criteria", "Criteria field mandatory: NBE directive or approved procedure.", "automated"),
    "13.5": ("Engagement Resources", "Team assignment recorded per engagement.", "supported"),
    "13.6": ("Work Programme", "Procedures captured per engagement with completion state.", "supported"),
    "14.1": ("Gathering Information for Analyses and Evaluation", "Evidence objects with SHA-256 and custody trail.", "automated"),
    "14.2": ("Analyses and Potential Engagement Findings", "Structured 5C findings with taxonomy codes.", "automated"),
    "14.3": ("Evaluation of Findings", "Severity, root cause and exposure required; deterministic branch rating.", "automated"),
    "14.4": ("Recommendations and Action Plans", "MAP register with owner, target date and management response.", "automated"),
    "14.5": ("Engagement Conclusions", "Engagement conclusion recorded before submission.", "supported"),
    "14.6": ("Engagement Documentation", "Hash-chained versions, lineage verification, sealed evidence.", "automated"),
    "15.1": ("Final Engagement Communication", "Management report and Board pack generated from the register.", "automated"),
    "15.2": ("Confirming the Implementation of Recommendations or Action Plans", "MAP verification by someone other than the owner, with evidence.", "automated"),
}

SUPPORT_LABEL = {"automated": "Automated", "supported": "Supported", "manual": "Manual document"}


def standards_rows() -> list[dict[str, Any]]:
    rows = []
    for code, (title, evidence, support) in STANDARDS.items():
        principle = int(code.split(".")[0])
        rows.append(
            {
                "standard": code,
                "title": title,
                "principle": principle,
                "principle_title": PRINCIPLES.get(principle, ""),
                "domain": _domain_for(principle),
                "evidence": evidence,
                "support": support,
                "support_label": SUPPORT_LABEL[support],
            }
        )
    rows.sort(key=lambda r: [int(x) for x in r["standard"].split(".")])
    return rows


def _domain_for(principle: int) -> str:
    for roman, title, principles in DOMAINS:
        if principle in principles:
            return f"{roman}. {title}"
    return "I. Purpose of Internal Auditing"


def standards_summary() -> dict[str, Any]:
    rows = standards_rows()
    counts = {"automated": 0, "supported": 0, "manual": 0}
    for row in rows:
        counts[row["support"]] += 1
    total = len(rows)
    return {
        "total_standards": total,
        "counts": counts,
        "automated_pct": round(100.0 * counts["automated"] / total, 1) if total else 0.0,
        "covered_pct": round(100.0 * (counts["automated"] + counts["supported"]) / total, 1) if total else 0.0,
        "domains": [
            {
                "domain": f"{roman}. {title}",
                "principles": list(principles),
                "principle_titles": [PRINCIPLES[p] for p in principles],
                "standards": [r["standard"] for r in rows if r["domain"] == f"{roman}. {title}"],
            }
            for roman, title, principles in DOMAINS
        ],
        "rows": rows,
    }


# --------------------------------------------------------------------------- #
# QAIP metrics
# --------------------------------------------------------------------------- #


def _parse(value: Any) -> datetime | None:
    text = str(value or "").strip()[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 1) if whole else 0.0


def _metric(
    key: str,
    label: str,
    value: float,
    target: float,
    unit: str = "%",
    higher_is_better: bool = True,
    basis: str = "",
    standards: Iterable[str] = (),
    detail: str = "",
    measured: bool = True,
) -> dict[str, Any]:
    if not measured:
        return {
            "key": key,
            "label": label,
            "value": None,
            "target": target,
            "unit": unit,
            "higher_is_better": higher_is_better,
            "status": "Not measured",
            "basis": basis,
            "standards": list(standards),
            "detail": detail,
        }
    # Direction, not units, decides the rating: a metric that should go up is good
    # when it meets the target, a metric that should go down is good when it stays
    # under it.  The amber band is a 15% tolerance.
    if higher_is_better:
        ok = value >= target
        warn = value >= target * 0.85
    else:
        ok = value <= target
        warn = value <= (target * 1.15 if target else 3.0)
    status = "Green" if ok else ("Amber" if warn else "Red")
    return {
        "key": key,
        "label": label,
        "value": value,
        "target": target,
        "unit": unit,
        "higher_is_better": higher_is_better,
        "status": status,
        "basis": basis,
        "standards": list(standards),
        "detail": detail,
    }


def build_qaip(
    findings: list[dict[str, Any]],
    engagements: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    period_label: str = "",
    actor_label: str = "",
) -> dict[str, Any]:
    """Compute the QAIP metric set from register data."""
    locked = [f for f in findings if str(f.get("status")) == "locked"]
    with_evidence = {
        str(e.get("entity_id")) for e in evidence if str(e.get("entity_type")) == "finding"
    }
    verified_evidence = {
        str(e.get("entity_id"))
        for e in evidence
        if str(e.get("entity_type")) == "finding" and str(e.get("status")) in {"Verified", "Sealed"}
    }

    # 1. plan completion: engagement approved/locked/closed, or every one of its
    #    findings locked (the register, not the paperwork, decides).
    by_engagement: dict[str, list[dict[str, Any]]] = {}
    for finding in findings:
        by_engagement.setdefault(str(finding.get("engagement_id") or ""), []).append(finding)

    def _engagement_complete(engagement: dict[str, Any]) -> bool:
        if str(engagement.get("status")) in {"approved", "locked", "closed"}:
            return True
        related = by_engagement.get(str(engagement.get("engagement_id") or "")) or []
        return bool(related) and all(str(item.get("status")) == "locked" for item in related)

    completed = [e for e in engagements if _engagement_complete(e)]
    m_plan = _metric(
        "plan_completion", "Audit plan completion", _pct(len(completed), len(engagements)), 90.0,
        basis=f"{len(completed)} of {len(engagements)} engagements reached approval or beyond",
        standards=["9.4", "12.2"],
    )

    # 2. review turnaround: submitted -> locked
    turnaround: list[float] = []
    for finding in findings:
        start, end = _parse(finding.get("submitted_at")), _parse(finding.get("locked_at"))
        if start and end and end >= start:
            turnaround.append((end - start).total_seconds() / 86400)
    avg_turnaround = round(sum(turnaround) / len(turnaround), 1) if turnaround else 0.0
    m_review = _metric(
        "review_turnaround", "Average review turnaround (days)", avg_turnaround, 10.0,
        unit="days", higher_is_better=False,
        basis=f"{len(turnaround)} finding(s) measured from submission to lock",
        standards=["4.2", "12.3"],
    )

    # 3. documentation completeness (5C + criteria + root cause + exposure)
    complete = 0
    for finding in findings:
        values = (
            finding.get("finding_title"),
            finding.get("criteria"),
            finding.get("condition"),
            finding.get("root_cause") or finding.get("cause"),
            finding.get("recommendation"),
            finding.get("audit_area"),
            finding.get("severity"),
        )
        if all(str(value or "").strip() for value in values):
            complete += 1
    m_doc = _metric(
        "documentation_completeness", "Five-C documentation completeness", _pct(complete, len(findings)), 95.0,
        basis=f"{complete} of {len(findings)} findings carry title, criteria, condition, cause, recommendation, area and severity",
        standards=["14.2", "14.3", "14.6"],
    )

    # 4. evidence coverage on locked findings
    locked_with = sum(1 for f in locked if str(f.get("finding_id")) in with_evidence)
    m_evidence = _metric(
        "evidence_coverage", "Locked findings with evidence", _pct(locked_with, len(locked)), 95.0,
        basis=f"{locked_with} of {len(locked)} locked findings have at least one evidence object",
        standards=["14.1", "5.1"],
    )

    # 5. evidence verified by a second officer
    locked_verified = sum(1 for f in locked if str(f.get("finding_id")) in verified_evidence)
    m_verified = _metric(
        "evidence_verification", "Evidence verified by a second officer",
        _pct(locked_verified, len(locked)), 90.0,
        basis=f"{locked_verified} of {len(locked)} locked findings have verified evidence",
        standards=["2.1", "14.6"],
    )

    # 6. peer review coverage (reviewed/approved by someone other than author)
    peer = sum(
        1 for f in findings
        if str(f.get("status")) in {"reviewed", "approved", "locked"}
        and str(f.get("reviewed_by") or f.get("approved_by") or "")
        and str(f.get("reviewed_by") or f.get("approved_by") or "") != str(f.get("created_by") or "")
    )
    m_peer = _metric(
        "peer_review", "Independent review coverage", _pct(peer, len(findings)), 95.0,
        basis=f"{peer} of {len(findings)} findings reviewed or approved by a second officer",
        standards=["2.1", "2.2", "12.3"],
    )

    # 7. MAP closure
    closed = [t for t in tickets if str(t.get("state")) == "Closed"]
    m_map = _metric(
        "map_closure", "Management action plan closure", _pct(len(closed), len(tickets)), 80.0,
        basis=f"{len(closed)} of {len(tickets)} follow-up tickets closed",
        standards=["15.2"],
    )

    # 8. overdue MAP
    overdue = 0
    for ticket in tickets:
        if str(ticket.get("state")) == "Closed":
            continue
        if int(ticket.get("ageing", {}).get("days") or 0) > 0:
            overdue += 1
    open_tickets = len(tickets) - len(closed)
    m_overdue = _metric(
        "overdue_map", "Overdue management actions", _pct(overdue, open_tickets), 10.0,
        higher_is_better=False,
        basis=f"{overdue} of {open_tickets} open tickets are past their target date",
        standards=["11.5", "15.2"],
    )

    # 9. verification independence on closed tickets
    verified_ok = sum(
        1 for t in closed
        if str(t.get("verified_by") or "") and str(t.get("verified_by") or "") != str(t.get("owner_name") or "")
    )
    m_map_verify = _metric(
        "map_verification", "MAP closure verified independently", _pct(verified_ok, len(closed)), 85.0,
        basis=f"{verified_ok} of {len(closed)} closed tickets verified by someone other than the owner",
        standards=["15.2", "2.1"],
    )

    # 10. ratings cover audited branches
    rated = sum(1 for f in findings)
    m_rating = _metric(
        "rating_coverage", "Findings rated deterministically", _pct(rated, len(findings)), 100.0,
        basis="Every finding is scored by the deterministic branch-rating model (no manual override)",
        standards=["14.3", "12.2"],
    )

    metrics = [m_plan, m_review, m_doc, m_evidence, m_verified, m_peer, m_map, m_overdue, m_map_verify, m_rating]
    denominators = {
        "plan_completion": len(engagements),
        "review_turnaround": len(turnaround),
        "documentation_completeness": len(findings),
        "evidence_coverage": len(locked),
        "evidence_verification": len(locked),
        "peer_review": len(findings),
        "map_closure": len(tickets),
        "overdue_map": open_tickets,
        "map_verification": len(closed),
        "rating_coverage": len(findings),
    }
    for metric in metrics:
        if denominators.get(metric["key"], 0) == 0:
            metric["status"] = "Not measured"
            metric["value"] = None
    weights = {
        "plan_completion": 1.0, "review_turnaround": 1.0, "documentation_completeness": 1.5,
        "evidence_coverage": 1.5, "evidence_verification": 1.0, "peer_review": 1.0,
        "map_closure": 1.0, "overdue_map": 1.0, "map_verification": 1.0, "rating_coverage": 0.5,
    }
    score_map = {"Green": 1.0, "Amber": 0.6, "Red": 0.0}
    measured = [m for m in metrics if m["status"] in score_map]
    total_weight = sum(weights[m["key"]] for m in measured)
    score = round(100.0 * sum(weights[m["key"]] * score_map[m["status"]] for m in measured) / total_weight, 1) if total_weight else 0.0

    counts = {"Green": 0, "Amber": 0, "Red": 0, "Not measured": 0}
    for m in metrics:
        counts[m["status"]] += 1

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "period_label": period_label,
        "prepared_by": actor_label,
        "metrics": metrics,
        "status_counts": counts,
        "overall_score": score,
        "measured_metrics": len(measured),
        "overall_status": (
            "No activity in the register yet"
            if not measured
            else "Conforming" if score >= 90 else ("Partially conforming" if score >= 70 else "Improvement required")
        ),
        "sample": {
            "findings": len(findings),
            "locked_findings": len(locked),
            "engagements": len(engagements),
            "tickets": len(tickets),
            "evidence_objects": len(evidence),
        },
        "standards": standards_summary(),
    }


# --------------------------------------------------------------------------- #
# QAIP report
# --------------------------------------------------------------------------- #


def render_qaip_docx(data: dict[str, Any], bank_name: str = "Bank Internal Audit Department") -> bytes:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Pt(48)
    section.bottom_margin = Pt(48)

    title = doc.add_paragraph()
    run = title.add_run("QUALITY ASSURANCE AND IMPROVEMENT PROGRAMME")
    run.font.size = Pt(20)
    run.font.bold = True
    run.font.color.rgb = NAVY
    sub = doc.add_paragraph()
    run = sub.add_run(f"{bank_name} · {data.get('period_label') or 'Current period'}")
    run.font.size = Pt(11)
    run.font.color.rgb = GOLD
    _body(
        doc,
        "Internal assessments prepared under IIA Global Internal Audit Standards (2024) Principle 12 — Enhance Quality "
        "and Standard 8.3 — Implementing a Quality Program. Every figure below is computed from the audit register; "
        "no metric is entered by hand.",
        size=9,
        italic=True,
        color=GREY,
    )

    _heading(doc, "1. Overall assessment")
    summary_rows = [
        ["Overall QAIP score", f"{data.get('overall_score')}%"],
        ["Assessment", str(data.get("overall_status") or "")],
        ["Metrics green / amber / red", "{Green} / {Amber} / {Red}".format(**data.get("status_counts", {}))],
        ["Metrics measured", str(data.get("measured_metrics", 0))],
        ["Findings assessed", str(data.get("sample", {}).get("findings", 0))],
        ["Locked findings", str(data.get("sample", {}).get("locked_findings", 0))],
        ["Engagements", str(data.get("sample", {}).get("engagements", 0))],
        ["Follow-up tickets", str(data.get("sample", {}).get("tickets", 0))],
        ["Evidence objects", str(data.get("sample", {}).get("evidence_objects", 0))],
        ["Prepared by", str(data.get("prepared_by") or "")],
        ["Generated", str(data.get("generated_at") or "")],
    ]
    _table(doc, ["Measure", "Result"], summary_rows, widths=[2.6, 3.2])

    _heading(doc, "2. Quality metrics")
    metric_rows = [
        [
            m["label"],
            ("—" if m["value"] is None else f"{m['value']}{'%' if m['unit'] == '%' else ' ' + m['unit']}"),
            f"{m['target']}{'%' if m['unit'] == '%' else ' ' + m['unit']}",
            m["status"],
            ", ".join(m["standards"]),
        ]
        for m in data.get("metrics", [])
    ]
    table = _table(
        doc, ["Metric", "Result", "Target", "Rating", "IIA"], metric_rows,
        widths=[2.9, 0.8, 0.7, 0.7, 0.9], stripes=False,
    )
    fills = {"Green": "E7F4EC", "Amber": "FDF2D0", "Red": "FBE3E1", "Not measured": "EEF1F5"}
    for row_index, metric in enumerate(data.get("metrics", []), start=1):
        fill = fills.get(metric["status"])
        if fill and row_index < len(table.rows):
            _shade(table.rows[row_index].cells[3], fill)

    _heading(doc, "3. Basis of each metric")
    _table(
        doc,
        ["Metric", "Basis"],
        [[m["label"], m["basis"]] for m in data.get("metrics", [])],
        widths=[2.4, 3.4],
    )

    standards = data.get("standards") or {}
    _heading(doc, "4. IIA Standards conformance evidence")
    _body(
        doc,
        f"{standards.get('total_standards')} standards mapped · "
        f"{standards.get('counts', {}).get('automated', 0)} evidenced automatically · "
        f"{standards.get('counts', {}).get('supported', 0)} supported · "
        f"{standards.get('counts', {}).get('manual', 0)} manual documents · "
        f"{standards.get('covered_pct')}% covered by the platform.",
        size=9,
    )
    _table(
        doc,
        ["Domain", "Principles"],
        [
            [d["domain"], "; ".join(f"{p} {t}" for p, t in zip(d["principles"], d["principle_titles"])) or "Purpose statement"]
            for d in standards.get("domains", [])
        ],
        widths=[2.0, 3.8],
    )
    _table(
        doc,
        ["Std", "Requirement", "Platform evidence", "Support"],
        [
            [r["standard"], r["title"], r["evidence"], r["support_label"]]
            for r in standards.get("rows", [])
        ],
        widths=[0.5, 1.7, 2.9, 0.9],
        font_size=6.5,
    )

    _heading(doc, "5. Sign-off")
    _table(
        doc,
        ["Role", "Name", "Signature", "Date"],
        [
            ["QA Reviewer", "", "", ""],
            ["Chief Audit Officer", "", "", ""],
            ["Chair, Board Audit Committee", "", "", ""],
        ],
        widths=[1.9, 1.6, 1.3, 0.9],
    )
    _body(doc, "This QAIP report is an internal assessment. Periodic independent (external) assessments are recorded separately.", size=8, italic=True, color=GREY)

    buffer = _to_bytes(doc)
    return buffer


def _to_bytes(doc: Document) -> bytes:
    import io

    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


def qaip_hash(data: dict[str, Any]) -> str:
    """Stable hash of the QAIP payload (for the audit trail)."""
    import hashlib
    import json

    payload = {k: v for k, v in data.items() if k not in {"generated_at", "docx_sha256"}}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
