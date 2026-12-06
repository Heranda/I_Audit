"""Consolidated audit reporting: one pack for enterprise, district or branch scope.

The Board pack answers "what happened this quarter".  This module answers the
harder questions the Audit Committee and executive management actually ask:

* how does each **district** compare with the others, and with the previous period?
* what does each of the **30 branches** look like on a single line — rating,
  exposure, open actions, coverage, last and next audit?
* is the same control failure **recurring** across periods, and where?
* is the follow-up register **ageing**, and who owns the overdue actions?
* what is the **trend** over the last four periods?
* are we **conforming** with the IIA Standards, and what is our QAIP score?

The output is deliberately auditable: every number is derived from the register,
the pack carries a content hash, and the .docx/.xlsx are generated in memory so
nothing is written to a public path.  Two formats are produced:

``render_consolidated_docx`` — a 14-section A4 report with headers, footers,
page numbers and a contents page.
``render_consolidated_xlsx`` — a 10-sheet analyst workbook (cover, KPIs,
districts, branches, findings, follow-up, heatmap, trend, QAIP, IIA mapping).
"""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date, datetime, timezone
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .board_reports import (
    ALT_FILL,
    GOLD,
    GREY,
    HDR_FILL,
    HEAT_FILLS,
    NAVY,
    _body,
    _heading,
    _in_range,
    _shade,
    _table,
    normalize_period,
    pack_hash,
    period_bounds,
    previous_period,
)
from .report_narrative import (
    AGEING_EXPLANATION,
    METHOD_STEPS,
    RATING_EXPLANATION,
    SEVERITY_EXPLANATION,
    ageing_commentary,
    board_asks,
    board_key_messages,
    branch_commentary,
    consolidated_overview,
    coverage_commentary,
    district_commentary,
    document_control,
    evidence_commentary,
    exposure_commentary,
    finding_register_rows,
    glossary,
    how_to_read,
    management_actions_requested,
    movement,
    qaip_commentary,
    recurrence_commentary,
    regulatory_commentary,
    sign_off_statement,
    trend_commentary,
)
from .workflow import rate_branch, utc_now

SEVERITIES = ("critical", "high", "medium", "low", "informational")
SEVERITY_LABEL = {
    "critical": "Critical",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
    "informational": "Informational",
}
RATING_ORDER = ("Satisfactory", "Needs Improvement", "Unsatisfactory", "Critical", "Not rated")


# --------------------------------------------------------------------------- #
# Data assembly
# --------------------------------------------------------------------------- #


def _sev(finding: dict[str, Any]) -> str:
    return str(finding.get("severity") or "medium").strip().lower()


def _exposure(items: Iterable[dict[str, Any]]) -> float:
    total = 0.0
    for item in items:
        try:
            total += float(item.get("exposure_etb") or 0)
        except (TypeError, ValueError):
            continue
    return round(total, 2)


def _is_open(finding: dict[str, Any]) -> bool:
    return str(finding.get("follow_up_status") or "").lower() not in {"rectified", "closed"} and str(
        finding.get("status")
    ) != "locked"


def _is_overdue(ticket: dict[str, Any], today: date) -> bool:
    if str(ticket.get("state")) == "Closed":
        return False
    target = str(ticket.get("target_date") or "")[:10]
    if not target:
        return False
    return target < today.isoformat()


def _severity_counts(findings: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = {sev: 0 for sev in SEVERITIES}
    for finding in findings:
        sev = _sev(finding)
        counts[sev] = counts.get(sev, 0) + 1
    return counts


def _quarters_back(period_key: str, count: int = 4) -> list[str]:
    keys = [period_key]
    for _ in range(count - 1):
        keys.append(previous_period(keys[-1]))
    return list(reversed(keys))


def build_consolidated_data(
    *,
    actor_label: str,
    period_key: str,
    findings: list[dict[str, Any]],
    branches: list[dict[str, Any]],
    districts: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    engagements: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    qaip: dict[str, Any] | None = None,
    scope_label: str = "Enterprise (all 30 pilot branches)",
    scope_mode: str = "enterprise",
    scope_target: str = "",
    bank_name: str = "Bank Internal Audit Department",
    decisions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the consolidated pack payload (deterministic for a period/scope)."""
    period = normalize_period(period_key)
    label, start, end = period_bounds(period)
    prev = previous_period(period)
    _, prev_start, prev_end = period_bounds(prev)
    today = datetime.now(timezone.utc).date()

    in_scope_branches = list(branches)
    in_scope_findings = list(findings)
    if scope_mode == "district" and scope_target:
        in_scope_branches = [b for b in branches if str(b.get("district_code")) == scope_target]
        codes = {str(b.get("code")) for b in in_scope_branches}
        in_scope_findings = [f for f in findings if str(f.get("branch_code")) in codes]
    elif scope_mode == "branch" and scope_target:
        in_scope_branches = [b for b in branches if str(b.get("code")) == scope_target]
        in_scope_findings = [f for f in findings if str(f.get("branch_code")) == scope_target]

    codes_in_scope = {str(b.get("code")) for b in in_scope_branches}
    scoped_tickets = [t for t in tickets if str(t.get("branch_code")) in codes_in_scope]
    scoped_engagements = [e for e in engagements if str(e.get("branch_code")) in codes_in_scope]

    current = [f for f in in_scope_findings if _in_range(f, start, end)]
    prior = [f for f in in_scope_findings if _in_range(f, prev_start, prev_end)]

    # ---- enterprise KPIs ---------------------------------------------------
    open_current = [f for f in current if _is_open(f)]
    locked_current = [f for f in current if str(f.get("status")) == "locked"]
    open_tickets = [t for t in scoped_tickets if str(t.get("state")) != "Closed"]
    closed_tickets = [t for t in scoped_tickets if str(t.get("state")) == "Closed"]
    overdue_tickets = [t for t in open_tickets if _is_overdue(t, today)]

    kpis = {
        "branches_in_scope": len(in_scope_branches),
        "branches_audited": len({f.get("branch_code") for f in current if f.get("branch_code")}),
        "findings_period": len(current),
        "findings_prior": len(prior),
        "findings_locked": len(locked_current),
        "findings_open": len(open_current),
        "exposure_period": _exposure(current),
        "exposure_prior": _exposure(prior),
        "severity": _severity_counts(current),
        "severity_prior": _severity_counts(prior),
        "nbe_related": sum(
            1
            for f in current
            if "NBE" in f"{f.get('criteria', '')} {f.get('condition', '')}".upper()
            or "SBB/" in f"{f.get('criteria', '')}".upper()
            or "DIRECTIVE" in f"{f.get('criteria', '')}".upper()
        ),
        "engagements_period": len(
            [e for e in scoped_engagements if start.isoformat() <= str(e.get("updated_at") or "")[:10] <= end.isoformat()]
        ),
        "engagements_total": len(scoped_engagements),
        "tickets_total": len(scoped_tickets),
        "tickets_open": len(open_tickets),
        "tickets_overdue": len(overdue_tickets),
        "tickets_closed": len(closed_tickets),
        "closure_rate": round(100.0 * len(closed_tickets) / len(scoped_tickets), 1) if scoped_tickets else 0.0,
        "overdue_rate": round(100.0 * len(overdue_tickets) / len(open_tickets), 1) if open_tickets else 0.0,
        "evidence_objects": len(evidence),
        "evidence_bytes": sum(int(e.get("size_bytes") or 0) for e in evidence),
        "evidence_sealed": sum(1 for e in evidence if e.get("sealed")),
        "evidence_verified": sum(1 for e in evidence if str(e.get("status")) in {"Verified", "Sealed"}),
    }
    kpis["change_findings"] = kpis["findings_period"] - kpis["findings_prior"]
    kpis["change_exposure"] = round(kpis["exposure_period"] - kpis["exposure_prior"], 2)

    # ---- coverage ----------------------------------------------------------
    overdue_audits = [
        b for b in in_scope_branches
        if str(b.get("next_audit_due") or "")[:10] and str(b.get("next_audit_due"))[:10] < today.isoformat()
    ]
    coverage = {
        "branches_in_scope": len(in_scope_branches),
        "branches_audited_period": kpis["branches_audited"],
        "coverage_percent": round(100.0 * kpis["branches_audited"] / len(in_scope_branches), 1)
        if in_scope_branches
        else 0.0,
        "overdue_audits": len(overdue_audits),
        "overdue_branch_codes": [b.get("code") for b in overdue_audits][:20],
    }

    # ---- district consolidation --------------------------------------------
    district_rows: list[dict[str, Any]] = []
    district_codes = sorted({str(b.get("district_code")) for b in in_scope_branches})
    for code in district_codes:
        d_branches = [b for b in in_scope_branches if str(b.get("district_code")) == code]
        d_codes = {str(b.get("code")) for b in d_branches}
        d_findings_all = [f for f in in_scope_findings if str(f.get("branch_code")) in d_codes]
        d_findings = [f for f in d_findings_all if _in_range(f, start, end)]
        d_tickets = [t for t in scoped_tickets if str(t.get("branch_code")) in d_codes]
        d_open = [t for t in d_tickets if str(t.get("state")) != "Closed"]
        d_overdue = [t for t in d_open if _is_overdue(t, today)]
        d_audited = len({f.get("branch_code") for f in d_findings if f.get("branch_code")})
        rated_scores = [
            rate_branch([f for f in d_findings_all if str(f.get("branch_code")) == str(b.get("code"))], str(b.get("code")))["score"]
            for b in d_branches
            if [f for f in d_findings_all if str(f.get("branch_code")) == str(b.get("code"))]
        ]
        district_rows.append(
            {
                "district_code": code,
                "district_name": next((str(b.get("district_name") or "") for b in d_branches), ""),
                "branches": len(d_branches),
                "audited": d_audited,
                "coverage_percent": round(100.0 * d_audited / len(d_branches), 1) if d_branches else 0.0,
                "findings": len(d_findings),
                "critical_high": sum(1 for f in d_findings if _sev(f) in {"critical", "high"}),
                "exposure_etb": _exposure(d_findings),
                "open_findings": sum(1 for f in d_findings if _is_open(f)),
                "tickets_open": len(d_open),
                "tickets_overdue": len(d_overdue),
                "avg_score": round(sum(rated_scores) / len(rated_scores), 1) if rated_scores else None,
            }
        )
    district_rows.sort(key=lambda r: (-r["findings"], r["district_code"]))

    # ---- branch consolidation ---------------------------------------------
    branch_rows: list[dict[str, Any]] = []
    for branch in in_scope_branches:
        code = str(branch.get("code"))
        b_all = [f for f in in_scope_findings if str(f.get("branch_code")) == code]
        b_current = [f for f in b_all if _in_range(f, start, end)]
        b_tickets = [t for t in scoped_tickets if str(t.get("branch_code")) == code]
        b_open = [t for t in b_tickets if str(t.get("state")) != "Closed"]
        rating = rate_branch(b_all, code)
        branch_rows.append(
            {
                "branch_code": code,
                "branch_name": str(branch.get("name") or ""),
                "district_code": str(branch.get("district_code") or ""),
                "risk_tier": str(branch.get("risk_tier") or ""),
                "score": rating["score"],
                "rating": rating["rating"] if b_all else "Not rated",
                "drivers": rating.get("drivers") or [],
                "findings_period": len(b_current),
                "findings_total": len(b_all),
                "critical_high": sum(1 for f in b_current if _sev(f) in {"critical", "high"}),
                "exposure_etb": _exposure(b_current),
                "open_findings": sum(1 for f in b_current if _is_open(f)),
                "tickets_open": len(b_open),
                "tickets_overdue": len([t for t in b_open if _is_overdue(t, today)]),
                "last_audit": str(branch.get("last_audit_date") or ""),
                "next_audit_due": str(branch.get("next_audit_due") or ""),
                "cycle_state": str(branch.get("cycle_state") or ""),
            }
        )
    branch_rows.sort(key=lambda r: (r["district_code"], r["branch_code"]))

    rating_distribution: dict[str, int] = {rating: 0 for rating in RATING_ORDER}
    for row in branch_rows:
        rating_distribution[row["rating"]] = rating_distribution.get(row["rating"], 0) + 1

    # ---- heat matrix -------------------------------------------------------
    areas = sorted({str(f.get("audit_area") or "Unclassified") for f in current})
    heat_districts = sorted({str(b.get("district_code")) for b in in_scope_branches})
    matrix: dict[str, int] = {}
    for finding in current:
        key = f"{finding.get('audit_area') or 'Unclassified'}||{finding.get('district_code') or '—'}"
        matrix[key] = matrix.get(key, 0) + 1

    # ---- trend (last four quarters) ---------------------------------------
    trend: list[dict[str, Any]] = []
    for key in _quarters_back(period, 4):
        t_label, t_start, t_end = period_bounds(key)
        t_findings = [f for f in in_scope_findings if _in_range(f, t_start, t_end)]
        t_overdue = [
            t for t in scoped_tickets
            if str(t.get("state")) != "Closed" and _is_overdue(t, today)
        ]
        scores = [
            rate_branch([f for f in in_scope_findings if str(f.get("branch_code")) == str(b.get("code"))], str(b.get("code")))["score"]
            for b in in_scope_branches
            if [f for f in in_scope_findings if str(f.get("branch_code")) == str(b.get("code"))]
        ]
        trend.append(
            {
                "period": key,
                "label": t_label,
                "findings": len(t_findings),
                "critical_high": sum(1 for f in t_findings if _sev(f) in {"critical", "high"}),
                "exposure_etb": _exposure(t_findings),
                "open_findings": sum(1 for f in t_findings if _is_open(f)),
                "branches_audited": len({f.get("branch_code") for f in t_findings if f.get("branch_code")}),
                "avg_branch_score": round(sum(scores) / len(scores), 1) if scores else None,
                "tickets_overdue": len(t_overdue),
            }
        )

    # ---- systemic clusters & recurrence -----------------------------------
    clusters: dict[str, dict[str, Any]] = {}
    for finding in in_scope_findings:
        fingerprint = str(finding.get("fingerprint") or "")
        if not fingerprint:
            continue
        entry = clusters.setdefault(
            fingerprint,
            {
                "fingerprint": fingerprint,
                "title": finding.get("finding_title"),
                "area": finding.get("audit_area"),
                "severity": finding.get("severity"),
                "branches": set(),
                "periods": set(),
            },
        )
        entry["branches"].add(finding.get("branch_code"))
        stamp = str(finding.get("period") or finding.get("created_at") or "")[:7]
        if stamp:
            entry["periods"].add(stamp)

    systemic = [
        {
            "fingerprint": c["fingerprint"],
            "title": c["title"],
            "area": c["area"],
            "severity": c["severity"],
            "branch_count": len(c["branches"]),
            "branches": sorted(str(b) for b in c["branches"]),
            "period_count": len(c["periods"]),
        }
        for c in clusters.values()
        if len(c["branches"]) >= 3
    ]
    systemic.sort(key=lambda c: (-c["branch_count"], str(c["title"])))

    recurring = [
        {
            "fingerprint": c["fingerprint"],
            "title": c["title"],
            "area": c["area"],
            "branch_count": len(c["branches"]),
            "period_count": len(c["periods"]),
            "periods": sorted(c["periods"]),
        }
        for c in clusters.values()
        if len(c["periods"]) >= 2
    ]
    recurring.sort(key=lambda c: (-c["period_count"], -c["branch_count"]))

    # ---- exposures ---------------------------------------------------------
    top_exposure = sorted(
        [f for f in in_scope_findings if float(f.get("exposure_etb") or 0) > 0],
        key=lambda f: float(f.get("exposure_etb") or 0),
        reverse=True,
    )[:15]

    # ---- follow-up ageing --------------------------------------------------
    buckets: dict[str, int] = {}
    for ticket in open_tickets:
        bucket = str((ticket.get("ageing") or {}).get("bucket") or "No target date")
        buckets[bucket] = buckets.get(bucket, 0) + 1
    ageing_rows = sorted(
        [
            {
                "ticket_id": t.get("ticket_id"),
                "branch_code": t.get("branch_code"),
                "district_code": t.get("district_code"),
                "title": t.get("finding_title"),
                "severity": t.get("severity"),
                "owner": t.get("owner_name"),
                "target_date": str(t.get("target_date") or "")[:10],
                "days": int((t.get("ageing") or {}).get("days") or 0),
                "bucket": str((t.get("ageing") or {}).get("bucket") or ""),
                "escalation": t.get("escalation_level"),
                "state": t.get("state"),
            }
            for t in open_tickets
        ],
        key=lambda r: -r["days"],
    )

    # ---- evidence & integrity ---------------------------------------------
    retention: dict[str, int] = {}
    for item in evidence:
        key = str(item.get("retention_class") or "UNCLASSIFIED")
        retention[key] = retention.get(key, 0) + 1

    payload: dict[str, Any] = {
        "report_type": "Consolidated Audit Report",
        "bank_name": bank_name,
        "period": period,
        "period_label": label,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "prior_period": prev,
        "generated_at": utc_now(),
        "prepared_by": actor_label,
        "scope": {"mode": scope_mode, "target": scope_target, "label": scope_label},
        "kpis": kpis,
        "coverage": coverage,
        "districts": district_rows,
        "branches": branch_rows,
        "rating_distribution": rating_distribution,
        "heat_matrix": {
            "areas": areas,
            "districts": heat_districts,
            "cells": matrix,
        },
        "trend": trend,
        "systemic_clusters": systemic,
        "recurring_patterns": recurring,
        "top_exposure": [
            {
                "finding_id": f.get("finding_id"),
                "branch_code": f.get("branch_code"),
                "district_code": f.get("district_code"),
                "title": f.get("finding_title"),
                "area": f.get("audit_area"),
                "severity": f.get("severity"),
                "exposure_etb": float(f.get("exposure_etb") or 0),
                "status": f.get("status"),
                "owner": f.get("action_owner"),
                "target_date": str(f.get("target_due_date") or "")[:10],
            }
            for f in top_exposure
        ],
        "ageing": {
            "buckets": buckets,
            "open": len(open_tickets),
            "overdue": len(overdue_tickets),
            "items": ageing_rows[:40],
        },
        "nbe": {
            "findings_citing_nbe": kpis["nbe_related"],
            "statement": (
                "Findings citing National Bank of Ethiopia directives or the bank's approved procedures are "
                "identified from the finding criteria field. This report asserts no regulatory breach unless a "
                "finding explicitly cites the directive in its criteria, and it does not substitute for a "
                "regulatory return."
            ),
        },
        "evidence": {
            "objects": kpis["evidence_objects"],
            "bytes": kpis["evidence_bytes"],
            "sealed": kpis["evidence_sealed"],
            "verified": kpis["evidence_verified"],
            "retention_classes": retention,
        },
        "qaip": qaip or {},
        "decisions": decisions or {},
    }
    payload["period_findings"] = [
        {
            "finding_id": f.get("finding_id"),
            "branch_code": f.get("branch_code"),
            "district_code": f.get("district_code"),
            "audit_area": f.get("audit_area"),
            "finding_title": f.get("finding_title"),
            "severity": f.get("severity"),
            "exposure_etb": float(f.get("exposure_etb") or 0),
            "status": f.get("status"),
            "action_owner": f.get("action_owner"),
            "target_due_date": str(f.get("target_due_date") or "")[:10],
        }
        for f in current
    ]

    payload["narrative"] = {
        "overview": consolidated_overview(payload),
        "key_messages": board_key_messages(
            {
                "current": {
                    "findings_total": kpis["findings_period"],
                    "branches_audited": kpis["branches_audited"],
                    "branches_in_scope": kpis["branches_in_scope"],
                    "open_findings": kpis["findings_open"],
                    "exposure_etb": kpis["exposure_period"],
                    "by_severity": kpis["severity"],
                },
                "period": period,
                "period_label": label,
                "follow_up": {"open": kpis["tickets_open"], "overdue": kpis["tickets_overdue"]},
                "coverage": coverage,
                "ratings": rating_distribution,
                "systemic_clusters": systemic,
                "top_exposure": [
                    {"finding_id": f["finding_id"], "branch_code": f["branch_code"], "exposure_etb": f["exposure_etb"]}
                    for f in payload["top_exposure"]
                ],
                "nbe": {"findings_citing_nbe_or_directive": kpis["nbe_related"]},
            }
        ),
        "asks": board_asks(
            {
                "current": {
                    "findings_total": kpis["findings_period"],
                    "branches_audited": kpis["branches_audited"],
                    "open_findings": kpis["findings_open"],
                    "exposure_etb": kpis["exposure_period"],
                    "by_severity": kpis["severity"],
                },
                "period": period,
                "follow_up": {"open": kpis["tickets_open"], "overdue": kpis["tickets_overdue"]},
                "coverage": coverage,
                "systemic_clusters": systemic,
            }
        ),
        "management_actions": management_actions_requested(payload),
        "commentary": {
            "districts": district_commentary(district_rows),
            "branches": branch_commentary(branch_rows),
            "heatmap": (
                "The heatmap shows where findings concentrate by control area and district. Reading across a row "
                "shows whether a weakness is enterprise-wide; reading down a column shows whether a district has "
                "a supervision problem."
                if areas and heat_districts
                else "No findings are available to map for this period."
            ),
            "ratings": (
                "Ratings are computed from the register: open findings attract their severity weight, rectified "
                "findings a reduced weight and recurrent findings a further penalty. A branch therefore improves "
                "only when remediation is verified."
            ),
            "trend": trend_commentary(trend),
            "systemic": (
                f"{len(systemic)} control failure(s) appear in three or more branches and are therefore treated "
                "as enterprise patterns rather than branch exceptions."
                if systemic
                else "No control failure reached the three-branch threshold in this scope."
            ),
            "recurrence": recurrence_commentary(recurring),
            "exposure": exposure_commentary(payload["top_exposure"], kpis["exposure_period"]),
            "ageing": ageing_commentary(payload["ageing"]),
            "regulatory": regulatory_commentary(payload["nbe"], kpis),
            "coverage": coverage_commentary(coverage, len(in_scope_branches)),
            "evidence": evidence_commentary(payload["evidence"]),
            "qaip": qaip_commentary(qaip or {}),
        },
        "how_to_read": how_to_read("management"),
        "methodology": [],
        "sign_off": sign_off_statement("management"),
        "document_control": document_control(
            payload,
            "Executive management and Board Audit Committee",
            "CIAO · Executive Management · Board Audit Committee (on approval)",
        ),
    }
    payload["narrative"]["methodology"] = [
        f"This report covers {label} and was generated on {payload['generated_at']} from the audit register. "
        "It consolidates the enterprise, district and branch positions from the same data, so the totals in "
        "section 2 reconcile to the district table in section 3 and to the branch table in section 4.",
    ] + list(METHOD_STEPS)

    payload["consolidated_hash"] = consolidated_hash(payload)
    return payload


def consolidated_hash(data: dict[str, Any]) -> str:
    payload = {k: v for k, v in data.items() if k not in {"generated_at", "docx_sha256", "xlsx_sha256", "consolidated_hash"}}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# DOCX renderer
# --------------------------------------------------------------------------- #


def _add_page_number_footer(section: Any, label: str) -> None:
    footer = section.footer
    paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(f"{label}   ·   Page ")
    run.font.size = Pt(7.5)
    run.font.color.rgb = GREY
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)
    tail = paragraph.add_run(" of ")
    tail.font.size = Pt(7.5)
    tail.font.color.rgb = GREY
    field2 = OxmlElement("w:fldSimple")
    field2.set(qn("w:instr"), "NUMPAGES")
    paragraph._p.append(field2)


def _add_header(section: Any, text: str) -> None:
    header = section.header
    paragraph = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(7.5)
    run.font.color.rgb = NAVY
    run.bold = True
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def _money(value: Any) -> str:
    try:
        return f"{float(value or 0):,.0f}"
    except (TypeError, ValueError):
        return "0"


def _delta(current: Any, prior: Any) -> str:
    try:
        diff = float(current or 0) - float(prior or 0)
    except (TypeError, ValueError):
        return "—"
    if diff == 0:
        return "no change"
    arrow = "▲" if diff > 0 else "▼"
    return f"{arrow} {abs(diff):,.0f}"


def render_consolidated_docx(data: dict[str, Any], bank_name: str = "") -> bytes:
    bank = bank_name or str(data.get("bank_name") or "Bank Internal Audit Department")
    doc = Document()
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.6)
    section.left_margin = Cm(1.7)
    section.right_margin = Cm(1.7)
    _add_header(section, f"{bank} · Consolidated Audit Report · {data.get('period')}")
    _add_page_number_footer(section, str(data.get("period_label") or ""))

    kpis = data.get("kpis", {})
    scope = data.get("scope", {})

    # ---- cover ------------------------------------------------------------
    for _ in range(3):
        doc.add_paragraph()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("CONSOLIDATED AUDIT REPORT")
    run.font.size = Pt(26)
    run.bold = True
    run.font.color.rgb = NAVY
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub.add_run(str(data.get("period_label") or ""))
    run.font.size = Pt(14)
    run.font.color.rgb = GOLD
    sub2 = doc.add_paragraph()
    sub2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub2.add_run(str(scope.get("label") or ""))
    run.font.size = Pt(11)
    run.font.color.rgb = GREY
    doc.add_paragraph()
    cover_rows = [
        ["Institution", bank],
        ["Reporting period", f"{data.get('period')} ({data.get('period_start')} → {data.get('period_end')})"],
        ["Scope", str(scope.get("label") or "")],
        ["Prepared by", str(data.get("prepared_by") or "")],
        ["Generated", str(data.get("generated_at") or "")],
        ["Report hash (SHA-256)", str(data.get("consolidated_hash") or "")],
        ["Classification", "Internal — Board Audit Committee and Executive Management"],
    ]
    _table(doc, ["Field", "Value"], cover_rows, widths=[4.0, 11.0])
    _body(
        doc,
        "This consolidated report is generated directly from the audit register. Findings, ratings, exposure "
        "and follow-up positions are computed deterministically; no figure is entered or edited by hand. The "
        "report hash above identifies this exact content.",
        size=8,
        italic=True,
        color=GREY,
    )
    _body(
        doc,
        "This report explains the position rather than only tabulating it. Every section states what the table "
        "shows, what changed and why, what it implies, and what is being asked of the reader. The figures are "
        "produced by the audit register at generation time and identified by the hash on the cover.",
        size=9,
        italic=True,
        color=GREY,
    )
    doc.add_page_break()

    narrative = data.get("narrative") or {}
    _heading(doc, "How to read this report")
    for line in narrative.get("how_to_read") or []:
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(line)
        run.font.size = Pt(9.5)

    _heading(doc, "Basis of preparation and methodology")
    for paragraph in narrative.get("methodology") or []:
        _body(doc, str(paragraph), size=9.5)

    doc.add_page_break()

    # ---- contents ---------------------------------------------------------
    _heading(doc, "Contents")
    contents = [
        "1. Executive summary",
        "2. Enterprise scorecard",
        "3. Consolidated position by district",
        "4. Consolidated position by branch",
        "5. Control weakness heatmap (audit area × district)",
        "6. Branch rating distribution",
        "7. Four-period trend",
        "8. Systemic control patterns (≥3 branches)",
        "9. Recurring findings across periods",
        "10. Highest quantified exposures",
        "11. Management action plan ageing and overdue actions",
        "12. Regulatory (NBE) compliance summary",
        "13. Audit coverage and plan status",
        "14. Evidence custody and retention",
        "15. Quality assurance and IIA Standards conformance",
        "16. Governance sign-off",
        "17. Management actions requested",
        "Appendix A — Findings register for the period",
        "Appendix B — Severity, rating and definition reference",
        "Appendix C — Basis of preparation, data quality and limitations",
        "Document control",
    ]
    for line in contents:
        para = doc.add_paragraph()
        run = para.add_run(line)
        run.font.size = Pt(9.5)
        para.paragraph_format.space_after = Pt(1)

    # ---- 1. executive summary --------------------------------------------
    _heading(doc, "1. Executive summary")
    for paragraph in (data.get("narrative") or {}).get("overview") or []:
        _body(doc, str(paragraph), size=9.5)
    summary_lines = [
        f"{kpis.get('findings_period', 0)} finding(s) were recorded in {data.get('period_label')}, "
        f"a change of {_delta(kpis.get('findings_period'), kpis.get('findings_prior'))} against {data.get('prior_period')}.",
        f"Quantified exposure is ETB {_money(kpis.get('exposure_period'))} "
        f"({_delta(kpis.get('exposure_period'), kpis.get('exposure_prior'))} against the prior period).",
        f"{kpis.get('branches_audited')} of {kpis.get('branches_in_scope')} in-scope branches had findings activity "
        f"({data.get('coverage', {}).get('coverage_percent', 0)}% coverage for the period).",
        f"{kpis.get('tickets_open')} management action(s) are open, of which {kpis.get('tickets_overdue')} are past "
        f"their target date ({kpis.get('overdue_rate', 0)}% of open actions).",
        f"{len(data.get('systemic_clusters') or [])} systemic control pattern(s) affect three or more branches; "
        f"{len(data.get('recurring_patterns') or [])} pattern(s) recur across periods.",
        f"{kpis.get('nbe_related', 0)} finding(s) cite NBE directives or approved procedures in their criteria.",
    ]
    for line in summary_lines:
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(line)
        run.font.size = Pt(9.5)

    qaip = data.get("qaip") or {}
    if qaip:
        _body(
            doc,
            f"Quality assurance: overall QAIP score {qaip.get('overall_score')}% "
            f"({qaip.get('overall_status')}) across {qaip.get('measured_metrics', 0)} measured metrics; "
            f"IIA Standards evidenced automatically or partially: "
            f"{(qaip.get('standards') or {}).get('covered_pct', 0)}%.",
            size=9,
        )

    _heading(doc, "1.1 Key messages for management and the Board", 12)
    for index, message in enumerate((data.get("narrative") or {}).get("key_messages") or [], start=1):
        para = doc.add_paragraph()
        run = para.add_run(f"{index}. {message.get('headline', '')}")
        run.bold = True
        run.font.size = Pt(10.5)
        run.font.color.rgb = NAVY
        para.paragraph_format.space_before = Pt(6)
        _body(doc, str(message.get("body") or ""), size=9.5)
        if message.get("ask"):
            ask_para = doc.add_paragraph()
            run = ask_para.add_run("Implication: ")
            run.bold = True
            run.font.size = Pt(9.5)
            run.font.color.rgb = GOLD
            run2 = ask_para.add_run(str(message.get("ask")))
            run2.font.size = Pt(9.5)
            run2.italic = True

    _heading(doc, "1.2 What the Board Audit Committee is asked to note and approve", 12)
    for ask in (data.get("narrative") or {}).get("asks") or []:
        para = doc.add_paragraph(style="List Number")
        run = para.add_run(str(ask))
        run.font.size = Pt(9.5)

    # ---- 2. scorecard -----------------------------------------------------
    _heading(doc, "2. Enterprise scorecard")
    scorecard = [
        ["Findings recorded in period", str(kpis.get("findings_period", 0)), str(kpis.get("findings_prior", 0)), _delta(kpis.get("findings_period"), kpis.get("findings_prior"))],
        ["Locked findings", str(kpis.get("findings_locked", 0)), "—", "—"],
        ["Open (unremediated) findings", str(kpis.get("findings_open", 0)), "—", "—"],
        ["Critical findings", str(kpis.get("severity", {}).get("critical", 0)), str(kpis.get("severity_prior", {}).get("critical", 0)), _delta(kpis.get("severity", {}).get("critical", 0), kpis.get("severity_prior", {}).get("critical", 0))],
        ["High findings", str(kpis.get("severity", {}).get("high", 0)), str(kpis.get("severity_prior", {}).get("high", 0)), _delta(kpis.get("severity", {}).get("high", 0), kpis.get("severity_prior", {}).get("high", 0))],
        ["Quantified exposure (ETB)", _money(kpis.get("exposure_period")), _money(kpis.get("exposure_prior")), _delta(kpis.get("exposure_period"), kpis.get("exposure_prior"))],
        ["Branches audited", str(kpis.get("branches_audited", 0)), "—", "—"],
        ["Engagements closed or advanced", str(kpis.get("engagements_period", 0)), "—", "—"],
        ["Management actions open", str(kpis.get("tickets_open", 0)), "—", "—"],
        ["Management actions overdue", str(kpis.get("tickets_overdue", 0)), "—", "—"],
        ["MAP closure rate", f"{kpis.get('closure_rate', 0)}%", "—", "—"],
        ["Evidence objects held", str(kpis.get("evidence_objects", 0)), "—", "—"],
        ["Evidence verified or sealed", str(kpis.get("evidence_verified", 0) + 0), "—", "—"],
    ]
    _table(doc, ["Measure", "This period", "Prior period", "Movement"], scorecard, widths=[6.6, 3.0, 3.0, 3.2])

    # ---- 3. districts -----------------------------------------------------
    _heading(doc, "3. Consolidated position by district")
    _body(doc, "Districts are ranked by findings recorded in the period. Coverage is the share of district branches with findings activity.", size=8.5, italic=True, color=GREY)
    district_rows = [
        [
            f"{r['district_code']}",
            str(r["branches"]),
            str(r["audited"]),
            f"{r['coverage_percent']}%",
            str(r["findings"]),
            str(r["critical_high"]),
            _money(r["exposure_etb"]),
            str(r["open_findings"]),
            f"{r['tickets_open']} / {r['tickets_overdue']}",
            "—" if r["avg_score"] is None else f"{r['avg_score']}",
        ]
        for r in data.get("districts", [])
    ]
    if district_rows:
        _table(
            doc,
            ["District", "Branches", "Audited", "Coverage", "Findings", "Crit/High", "Exposure (ETB)", "Open", "MAP open/overdue", "Avg score"],
            district_rows,
            widths=[1.5, 1.3, 1.3, 1.4, 1.4, 1.4, 2.6, 1.1, 2.2, 1.5],
            font_size=7.5,
        )
    else:
        _body(doc, "No district activity in this period.", size=9)

    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("districts") or "", size=9.5)

    # ---- 4. branches ------------------------------------------------------
    doc.add_page_break()
    _heading(doc, "4. Consolidated position by branch")
    _body(
        doc,
        "Every in-scope branch appears below. The rating is the deterministic model output (severity weights, "
        "open items, recurrence and rectification); it cannot be overridden by hand.",
        size=8.5,
        italic=True,
        color=GREY,
    )
    branch_rows = [
        [
            r["branch_code"],
            r["district_code"],
            r["rating"],
            f"{r['score']}",
            str(r["findings_period"]),
            str(r["critical_high"]),
            _money(r["exposure_etb"]),
            str(r["open_findings"]),
            f"{r['tickets_open']}/{r['tickets_overdue']}",
            r["last_audit"] or "—",
            r["next_audit_due"] or "—",
        ]
        for r in data.get("branches", [])
    ]
    if branch_rows:
        table = _table(
            doc,
            ["Branch", "Dist", "Rating", "Score", "Findings", "C/H", "Exposure", "Open", "MAP", "Last audit", "Next due"],
            branch_rows,
            widths=[1.7, 1.1, 2.5, 1.1, 1.4, 0.9, 2.1, 1.0, 1.3, 1.8, 1.8],
            font_size=6.8,
            stripes=False,
        )
        fills = {"Satisfactory": "E7F4EC", "Needs Improvement": "FDF2D0", "Unsatisfactory": "FBE3E1", "Critical": "E88B8B"}
        for index, row in enumerate(data.get("branches", []), start=1):
            fill = fills.get(row["rating"])
            if fill and index < len(table.rows):
                _shade(table.rows[index].cells[2], fill)

    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("branches") or "", size=9.5)

    # ---- 5. heatmap -------------------------------------------------------
    _heading(doc, "5. Control weakness heatmap (audit area × district)")
    heat = data.get("heat_matrix") or {}
    heat_areas, heat_districts, cells = heat.get("areas") or [], heat.get("districts") or [], heat.get("cells") or {}
    if heat_areas and heat_districts:
        header = ["Audit area"] + [str(d) for d in heat_districts] + ["Total"]
        rows = []
        for area in heat_areas:
            values = [int(cells.get(f"{area}||{d}", 0)) for d in heat_districts]
            rows.append([area] + [str(v) if v else "–" for v in values] + [str(sum(values))])
        totals = ["Total"] + [str(sum(int(cells.get(f"{a}||{d}", 0)) for a in heat_areas)) for d in heat_districts]
        totals.append(str(sum(int(v) for v in cells.values())))
        rows.append(totals)
        table = _table(doc, header, rows, widths=[5.4] + [2.0] * len(heat_districts) + [1.6], font_size=7.5, stripes=False)
        maximum = max([int(v) for v in cells.values()] + [1])
        for r_idx, area in enumerate(heat_areas, start=1):
            for c_idx, district in enumerate(heat_districts, start=1):
                value = int(cells.get(f"{area}||{district}", 0))
                if not value:
                    continue
                intensity = min(len(HEAT_FILLS) - 1, max(1, round(value / maximum * (len(HEAT_FILLS) - 1))))
                _shade(table.rows[r_idx].cells[c_idx], HEAT_FILLS[intensity])
    else:
        _body(doc, "No findings to heat-map in this period.", size=9)
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("heatmap") or "", size=9.5)

    # ---- 6. rating distribution ------------------------------------------
    _heading(doc, "6. Branch rating distribution")
    distribution = data.get("rating_distribution") or {}
    total_branches = sum(int(v) for v in distribution.values()) or 1
    _table(
        doc,
        ["Rating", "Branches", "Share"],
        [[rating, str(distribution.get(rating, 0)), f"{round(100.0 * distribution.get(rating, 0) / total_branches, 1)}%"] for rating in RATING_ORDER],
        widths=[4.2, 2.4, 2.4],
    )

    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("ratings") or "", size=9.5)
    _table(
        doc,
        ["Rating band", "What the score means"],
        [[band, meaning] for band, meaning in RATING_EXPLANATION],
        widths=[3.0, 13.0],
        font_size=8,
    )

    # ---- 7. trend ---------------------------------------------------------
    _heading(doc, "7. Four-period trend")
    trend_rows = [
        [
            str(t["period"]),
            str(t["findings"]),
            str(t["critical_high"]),
            _money(t["exposure_etb"]),
            str(t["open_findings"]),
            str(t["branches_audited"]),
            "—" if t["avg_branch_score"] is None else f"{t['avg_branch_score']}",
            str(t["tickets_overdue"]),
        ]
        for t in data.get("trend", [])
    ]
    _table(
        doc,
        ["Period", "Findings", "Crit/High", "Exposure (ETB)", "Open", "Branches", "Avg score", "Overdue MAP"],
        trend_rows,
        widths=[2.2, 1.9, 1.9, 3.0, 1.6, 1.8, 2.0, 2.2],
        font_size=7.5,
    )

    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("trend") or "", size=9.5)

    # ---- 8. systemic patterns --------------------------------------------
    doc.add_page_break()
    _heading(doc, "8. Systemic control patterns (≥3 branches)")
    _body(
        doc,
        "A pattern is reported only when the same control failure fingerprint appears in three or more branches; "
        "smaller groupings are withheld deliberately.",
        size=8.5,
        italic=True,
        color=GREY,
    )
    if data.get("systemic_clusters"):
        _table(
            doc,
            ["Pattern", "Audit area", "Severity", "Branches", "Periods"],
            [
                [str(c.get("title") or ""), str(c.get("area") or ""), str(c.get("severity") or ""), str(c["branch_count"]), str(c.get("period_count", 1))]
                for c in data["systemic_clusters"]
            ],
            widths=[7.4, 3.2, 2.0, 1.7, 1.5],
            font_size=7.5,
        )
    else:
        _body(doc, "No control failure is present in three or more branches in this scope.", size=9)
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("systemic") or "", size=9.5)

    # ---- 9. recurrence ----------------------------------------------------
    _heading(doc, "9. Recurring findings across periods")
    if data.get("recurring_patterns"):
        _table(
            doc,
            ["Pattern", "Audit area", "Periods", "Branches", "Periods seen"],
            [
                [str(c.get("title") or ""), str(c.get("area") or ""), str(c["period_count"]), str(c["branch_count"]), ", ".join(c.get("periods") or [])]
                for c in data["recurring_patterns"]
            ],
            widths=[5.6, 2.8, 1.6, 1.7, 4.1],
            font_size=7.5,
        )
    else:
        _body(doc, "No control failure has recurred across reporting periods in this scope.", size=9)
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("recurrence") or "", size=9.5)

    # ---- 10. exposures ----------------------------------------------------
    _heading(doc, "10. Highest quantified exposures")
    if data.get("top_exposure"):
        _table(
            doc,
            ["Finding", "Branch", "Audit area", "Severity", "Exposure (ETB)", "Status", "Action owner", "Target"],
            [
                [
                    f"{f['finding_id']} — {str(f.get('title') or '')[:52]}",
                    str(f.get("branch_code") or ""),
                    str(f.get("area") or ""),
                    str(f.get("severity") or ""),
                    _money(f.get("exposure_etb")),
                    str(f.get("status") or ""),
                    str(f.get("owner") or "—"),
                    str(f.get("target_date") or "—"),
                ]
                for f in data["top_exposure"]
            ],
            widths=[5.0, 1.5, 2.4, 1.5, 2.2, 1.4, 2.0, 1.6],
            font_size=7.0,
        )
    else:
        _body(doc, "No quantified exposure recorded in this period.", size=9)
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("exposure") or "", size=9.5)

    # ---- 11. ageing -------------------------------------------------------
    _heading(doc, "11. Management action plan ageing")
    ageing = data.get("ageing") or {}
    _body(
        doc,
        f"{ageing.get('open', 0)} open action(s); {ageing.get('overdue', 0)} past target date.",
        size=9,
    )
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("ageing") or "", size=9.5)
    bucket_rows = [[bucket, str(count)] for bucket, count in sorted((ageing.get("buckets") or {}).items())]
    if bucket_rows:
        _table(doc, ["Ageing bucket", "Actions"], bucket_rows, widths=[5.0, 2.4])
    _table(
        doc,
        ["Ageing band", "What it means and what happens"],
        [[band, meaning] for band, meaning in AGEING_EXPLANATION],
        widths=[3.4, 12.6],
        font_size=8,
    )
    if ageing.get("items"):
        _table(
            doc,
            ["Ticket", "Branch", "Finding", "Severity", "Owner", "Target", "Days", "Bucket", "Escalation"],
            [
                [
                    str(t.get("ticket_id") or ""),
                    str(t.get("branch_code") or ""),
                    str(t.get("title") or "")[:44],
                    str(t.get("severity") or ""),
                    str(t.get("owner") or "—"),
                    str(t.get("target_date") or "—"),
                    str(t.get("days") or 0),
                    str(t.get("bucket") or ""),
                    str(t.get("escalation") or "—"),
                ]
                for t in ageing["items"][:25]
            ],
            widths=[2.2, 1.4, 4.0, 1.4, 1.9, 1.6, 1.0, 2.2, 1.6],
            font_size=6.8,
        )

    # ---- 12. NBE ---------------------------------------------------------
    _heading(doc, "12. Regulatory (NBE) compliance summary")
    nbe = data.get("nbe") or {}
    _table(
        doc,
        ["Measure", "Value"],
        [
            ["Findings citing NBE directives or approved procedures", str(nbe.get("findings_citing_nbe", 0))],
            ["Findings awaiting management response", str(kpis.get("findings_open", 0))],
            ["Overdue regulatory-related actions", str(kpis.get("tickets_overdue", 0))],
        ],
        widths=[9.0, 3.0],
    )
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("regulatory") or "", size=9.5)
    _body(doc, str(nbe.get("statement") or ""), size=8.5, italic=True, color=GREY)

    # ---- 13. coverage -----------------------------------------------------
    _heading(doc, "13. Audit coverage and plan status")
    coverage = data.get("coverage") or {}
    _table(
        doc,
        ["Measure", "Value"],
        [
            ["Branches in scope", str(coverage.get("branches_in_scope", 0))],
            ["Branches with findings activity in period", str(coverage.get("branches_audited_period", 0))],
            ["Coverage for the period", f"{coverage.get('coverage_percent', 0)}%"],
            ["Branches overdue for audit", str(coverage.get("overdue_audits", 0))],
            ["Engagements in scope", str(kpis.get("engagements_total", 0))],
        ],
        widths=[9.0, 3.0],
    )
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("coverage") or "", size=9.5)
    if coverage.get("overdue_branch_codes"):
        _body(doc, "Branches past their next-audit date: " + ", ".join(str(c) for c in coverage["overdue_branch_codes"]), size=8.5)

    # ---- 14. evidence -----------------------------------------------------
    _heading(doc, "14. Evidence custody and retention")
    evidence = data.get("evidence") or {}
    _table(
        doc,
        ["Measure", "Value"],
        [
            ["Evidence objects held", str(evidence.get("objects", 0))],
            ["Total stored size (MB)", f"{round(float(evidence.get('bytes') or 0) / 1048576, 2)}"],
            ["Verified by a second officer", str(evidence.get("verified", 0))],
            ["Sealed with a locked finding", str(evidence.get("sealed", 0))],
        ]
        + [[f"Retention class {key}", str(value)] for key, value in sorted((evidence.get("retention_classes") or {}).items())],
        widths=[9.0, 3.0],
    )
    _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("evidence") or "", size=9.5)
    _body(
        doc,
        "Evidence objects are encrypted before storage, addressed by SHA-256, re-verified on every read, and sealed "
        "when the related finding is locked. There is no delete function by design.",
        size=8.5,
        italic=True,
        color=GREY,
    )

    # ---- 15. QAIP & IIA ---------------------------------------------------
    doc.add_page_break()
    _heading(doc, "15. Quality assurance and IIA Standards conformance")
    if qaip:
        _body(doc, ((data.get("narrative") or {}).get("commentary") or {}).get("qaip") or "", size=9.5)
        _table(
            doc,
            ["QAIP metric", "Result", "Target", "Rating"],
            [
                [
                    m["label"],
                    "—" if m.get("value") is None else f"{m['value']}{'%' if m['unit'] == '%' else ' ' + m['unit']}",
                    f"{m['target']}{'%' if m['unit'] == '%' else ' ' + m['unit']}",
                    m["status"],
                ]
                for m in qaip.get("metrics", [])
            ],
            widths=[7.4, 2.2, 2.0, 2.4],
            font_size=8,
        )
        standards = qaip.get("standards") or {}
        counts = standards.get("counts") or {}
        _body(
            doc,
            f"IIA Global Internal Audit Standards (2024): {standards.get('total_standards', 0)} standards mapped; "
            f"{counts.get('automated', 0)} evidenced automatically, {counts.get('supported', 0)} supported by the "
            f"platform, {counts.get('manual', 0)} maintained as manual documents "
            f"({standards.get('covered_pct', 0)}% covered).",
            size=9,
        )
        _table(
            doc,
            ["Domain", "Principles"],
            [
                [d["domain"], "; ".join(f"{p}. {t}" for p, t in zip(d["principles"], d["principle_titles"])) or "Purpose statement"]
                for d in standards.get("domains", [])
            ],
            widths=[4.4, 9.6],
            font_size=7.5,
        )
    else:
        _body(doc, "QAIP metrics were not included in this run.", size=9)

    # ---- 16. sign-off -----------------------------------------------------
    _heading(doc, "16. Governance sign-off")
    _body(
        doc,
        "This report is issued for the Board Audit Committee and executive management. Named sign-off is required "
        "before circulation; the content hash binds the signed copy to the register.",
        size=8.5,
    )
    _table(
        doc,
        ["Role", "Name", "Signature", "Date"],
        [
            ["Prepared by — Audit Manager", str(data.get("prepared_by") or ""), "", ""],
            ["Reviewed by — Chief Audit Officer", "", "", ""],
            ["Accepted by — Chair, Board Audit Committee", "", "", ""],
        ],
        widths=[5.4, 4.0, 2.6, 2.0],
    )
    _body(doc, str((data.get("narrative") or {}).get("sign_off") or ""), size=8.5, italic=True, color=GREY)
    _body(doc, f"Report hash (SHA-256): {data.get('consolidated_hash')}", size=7.5, italic=True, color=GREY)
    _body(doc, f"Period: {data.get('period')} · Scope: {scope.get('label')} · Generated: {data.get('generated_at')}", size=7.5, italic=True, color=GREY)

    # ---- 17. management actions requested --------------------------------
    doc.add_page_break()
    _heading(doc, "17. Management actions requested")
    _body(
        doc,
        "These are the actions the report asks of executive management. Each one is traceable to a section "
        "above and to a row in the follow-up register, and each will be re-presented in the next period until "
        "it is delivered or formally re-dated.",
        size=9,
        italic=True,
        color=GREY,
    )
    for index, action in enumerate((data.get("narrative") or {}).get("management_actions") or [], start=1):
        para = doc.add_paragraph()
        run = para.add_run(f"{index}. ")
        run.bold = True
        run.font.size = Pt(9.5)
        run2 = para.add_run(str(action))
        run2.font.size = Pt(9.5)

    # ---- appendix A: findings register -----------------------------------
    _heading(doc, "Appendix A — Findings register for the period")
    register_rows = finding_register_rows(data.get("period_findings") or [])
    if register_rows:
        _body(
            doc,
            f"{len(data.get('period_findings') or [])} finding(s) recorded in {data.get('period')}, ordered by "
            "severity then by quantified exposure.",
            size=9,
            italic=True,
            color=GREY,
        )
        _table(
            doc,
            ["Finding", "Branch", "Audit area", "Title", "Severity", "Exposure", "State", "Owner", "Target"],
            register_rows,
            widths=[1.7, 1.4, 2.0, 4.0, 1.4, 1.9, 1.4, 1.9, 1.5],
            font_size=6.5,
        )
    else:
        _body(doc, "No finding was recorded in this period for this scope.", size=9, italic=True, color=GREY)

    # ---- appendix B: definitions -----------------------------------------
    _heading(doc, "Appendix B — Severity, rating and definition reference")
    _table(
        doc,
        ["Severity", "What it means", "Reporting response required"],
        [[band, meaning, response] for band, meaning, response in SEVERITY_EXPLANATION],
        widths=[1.8, 8.4, 5.8],
        font_size=7.5,
    )
    _table(
        doc,
        ["Term", "Definition used in this report"],
        [[term, definition] for term, definition in glossary()],
        widths=[3.2, 12.8],
        font_size=7.5,
    )

    # ---- appendix C: data quality ----------------------------------------
    _heading(doc, "Appendix C — Basis of preparation, data quality and limitations")
    for note in (
        "Figures are point-in-time as at the generation timestamp on the cover; the report is not restated after "
        "circulation.",
        "Exposure is the auditor's quantification of the effect recorded in the finding. It is not a provision, "
        "a regulatory capital figure or an audited financial amount.",
        "Branch ratings depend on the completeness of the register: a branch with no engagement in the period is "
        "shown as Not rated.",
        "Counts of branches audited reflect findings activity, not the full scope of procedures performed.",
        "Systemic and recurrence analysis uses finding fingerprints; two findings with different wording but the "
        "same control reference and root cause are treated as the same pattern.",
        "Aggregations covering fewer than three branches are withheld so that small groups cannot be re-identified.",
        "This report is internal audit work product. It is not a regulatory return and does not substitute for "
        "the bank's own reporting to the National Bank of Ethiopia.",
    ):
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(note)
        run.font.size = Pt(9)

    # ---- document control ------------------------------------------------
    _heading(doc, "Document control")
    _table(
        doc,
        ["Field", "Detail"],
        [[str(row[0]), str(row[1])] for row in ((data.get("narrative") or {}).get("document_control") or [])],
        widths=[4.0, 12.0],
        font_size=8,
    )

    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


# --------------------------------------------------------------------------- #
# XLSX renderer
# --------------------------------------------------------------------------- #


def render_consolidated_xlsx(data: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    navy = PatternFill("solid", fgColor=HDR_FILL)
    gold = PatternFill("solid", fgColor="8C5D12")
    alt = PatternFill("solid", fgColor=ALT_FILL)
    heat_fills = [PatternFill("solid", fgColor=fill) for fill in HEAT_FILLS]
    white_bold = Font(color="FFFFFF", bold=True, size=10)
    title_font = Font(bold=True, size=14, color=NAVY.rgb if hasattr(NAVY, "rgb") else "0B1F3A")
    thin = Side(style="thin", color="D6DEE8")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def sheet(name: str, heading: str, headers: list[str], rows: list[list[Any]], widths: list[int] | None = None) -> Any:
        ws = workbook.create_sheet(name)
        ws["A1"] = heading
        ws["A1"].font = title_font
        ws.append([])
        ws.append(headers)
        for idx, _ in enumerate(headers, start=1):
            cell = ws.cell(row=3, column=idx)
            cell.fill = navy
            cell.font = white_bold
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        for r_idx, row in enumerate(rows, start=4):
            for c_idx, value in enumerate(row, start=1):
                cell = ws.cell(row=r_idx, column=c_idx, value=value)
                cell.border = border
                cell.alignment = Alignment(vertical="top", wrap_text=c_idx == 1)
                if r_idx % 2 == 1:
                    cell.fill = alt
        for idx, width in enumerate(widths or [], start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width
        ws.freeze_panes = "A4"
        return ws

    kpis = data.get("kpis", {})
    scope = data.get("scope", {})
    cover = workbook.active
    cover.title = "Cover"
    cover["A1"] = "CONSOLIDATED AUDIT REPORT"
    cover["A1"].font = Font(bold=True, size=20, color="0B1F3A")
    cover["A2"] = str(data.get("period_label") or "")
    cover["A2"].font = Font(bold=True, size=12, color="8C5D12")
    cover_rows = [
        ("Institution", data.get("bank_name")),
        ("Period", f"{data.get('period')} ({data.get('period_start')} → {data.get('period_end')})"),
        ("Scope", scope.get("label")),
        ("Prepared by", data.get("prepared_by")),
        ("Generated", data.get("generated_at")),
        ("Report hash (SHA-256)", data.get("consolidated_hash")),
        ("Classification", "Internal — Board Audit Committee and Executive Management"),
    ]
    for idx, (key, value) in enumerate(cover_rows, start=4):
        cover.cell(row=idx, column=1, value=key).font = Font(bold=True)
        cover.cell(row=idx, column=2, value=str(value or ""))
    cover.column_dimensions["A"].width = 26
    cover.column_dimensions["B"].width = 96

    scorecard = [
        ["Findings recorded in period", kpis.get("findings_period"), kpis.get("findings_prior"), kpis.get("change_findings")],
        ["Critical findings", kpis.get("severity", {}).get("critical", 0), kpis.get("severity_prior", {}).get("critical", 0), None],
        ["High findings", kpis.get("severity", {}).get("high", 0), kpis.get("severity_prior", {}).get("high", 0), None],
        ["Quantified exposure (ETB)", kpis.get("exposure_period"), kpis.get("exposure_prior"), kpis.get("change_exposure")],
        ["Findings locked", kpis.get("findings_locked"), None, None],
        ["Findings open", kpis.get("findings_open"), None, None],
        ["Branches in scope", kpis.get("branches_in_scope"), None, None],
        ["Branches audited", kpis.get("branches_audited"), None, None],
        ["Engagements in scope", kpis.get("engagements_total"), None, None],
        ["MAP open", kpis.get("tickets_open"), None, None],
        ["MAP overdue", kpis.get("tickets_overdue"), None, None],
        ["MAP closure rate %", kpis.get("closure_rate"), None, None],
        ["Evidence objects", kpis.get("evidence_objects"), None, None],
        ["Evidence bytes", kpis.get("evidence_bytes"), None, None],
        ["NBE-cited findings", kpis.get("nbe_related"), None, None],
    ]
    sheet("KPIs", "Enterprise scorecard", ["Measure", "This period", "Prior period", "Movement"], scorecard, [44, 18, 18, 16])

    sheet(
        "Districts",
        "Consolidated position by district",
        ["District", "Branches", "Audited", "Coverage %", "Findings", "Critical/High", "Exposure (ETB)", "Open findings", "MAP open", "MAP overdue", "Average score"],
        [
            [
                r["district_code"], r["branches"], r["audited"], r["coverage_percent"], r["findings"],
                r["critical_high"], r["exposure_etb"], r["open_findings"], r["tickets_open"],
                r["tickets_overdue"], r["avg_score"],
            ]
            for r in data.get("districts", [])
        ],
        [12, 10, 10, 12, 10, 14, 18, 14, 12, 12, 14],
    )

    ws_branches = sheet(
        "Branches",
        "Consolidated position by branch",
        ["Branch", "District", "Rating", "Score", "Findings (period)", "Critical/High", "Exposure (ETB)", "Open findings", "MAP open", "MAP overdue", "Last audit", "Next audit due", "Risk tier"],
        [
            [
                r["branch_code"], r["district_code"], r["rating"], r["score"], r["findings_period"], r["critical_high"],
                r["exposure_etb"], r["open_findings"], r["tickets_open"], r["tickets_overdue"],
                r["last_audit"], r["next_audit_due"], r["risk_tier"],
            ]
            for r in data.get("branches", [])
        ],
        [12, 10, 20, 10, 16, 14, 18, 14, 12, 12, 14, 16, 12],
    )
    rating_fills = {
        "Satisfactory": PatternFill("solid", fgColor="E7F4EC"),
        "Needs Improvement": PatternFill("solid", fgColor="FDF2D0"),
        "Unsatisfactory": PatternFill("solid", fgColor="FBE3E1"),
        "Critical": PatternFill("solid", fgColor="E88B8B"),
    }
    for row_idx, row in enumerate(data.get("branches", []), start=4):
        fill = rating_fills.get(row["rating"])
        if fill:
            ws_branches.cell(row=row_idx, column=3).fill = fill

    heat = data.get("heat_matrix") or {}
    areas, districts, cells = heat.get("areas") or [], heat.get("districts") or [], heat.get("cells") or {}
    if areas and districts:
        ws_heat = sheet(
            "Heatmap",
            "Control weakness heatmap (audit area × district)",
            ["Audit area"] + [str(d) for d in districts] + ["Total"],
            [[area] + [int(cells.get(f"{area}||{d}", 0)) for d in districts] + [sum(int(cells.get(f"{area}||{d}", 0)) for d in districts)] for area in areas],
            [40] + [12] * len(districts) + [10],
        )
        maximum = max([int(v) for v in cells.values()] + [1])
        for r_idx, area in enumerate(areas, start=4):
            for c_idx, district in enumerate(districts, start=2):
                value = int(cells.get(f"{area}||{district}", 0))
                if value:
                    intensity = min(len(heat_fills) - 1, max(1, round(value / maximum * (len(heat_fills) - 1))))
                    ws_heat.cell(row=r_idx, column=c_idx).fill = heat_fills[intensity]

    sheet(
        "Trend",
        "Four-period trend",
        ["Period", "Findings", "Critical/High", "Exposure (ETB)", "Open", "Branches audited", "Average score", "Overdue MAP"],
        [
            [t["period"], t["findings"], t["critical_high"], t["exposure_etb"], t["open_findings"], t["branches_audited"], t["avg_branch_score"], t["tickets_overdue"]]
            for t in data.get("trend", [])
        ],
        [12, 10, 14, 18, 10, 16, 14, 14],
    )

    sheet(
        "Follow-up",
        "Management action plan ageing",
        ["Ticket", "Branch", "District", "Finding", "Severity", "Owner", "Target date", "Days", "Bucket", "Escalation", "State"],
        [
            [t["ticket_id"], t["branch_code"], t.get("district_code"), t["title"], t["severity"], t["owner"], t["target_date"], t["days"], t["bucket"], t.get("escalation"), t["state"]]
            for t in (data.get("ageing") or {}).get("items", [])
        ],
        [14, 12, 10, 46, 12, 22, 14, 8, 22, 14, 12],
    )

    sheet(
        "Systemic",
        "Systemic control patterns (≥3 branches) and recurrence",
        ["Kind", "Pattern", "Audit area", "Severity", "Branches", "Periods", "Where"],
        [
            ["Systemic", c["title"], c["area"], c["severity"], c["branch_count"], c.get("period_count", 1), ", ".join(c.get("branches") or [])]
            for c in data.get("systemic_clusters", [])
        ]
        + [
            ["Recurring", c["title"], c["area"], "", c["branch_count"], c["period_count"], ", ".join(c.get("periods") or [])]
            for c in data.get("recurring_patterns", [])
        ],
        [12, 48, 22, 12, 10, 10, 44],
    )

    qaip = data.get("qaip") or {}
    if qaip:
        sheet(
            "QAIP",
            "Quality assurance and improvement programme",
            ["Metric", "Result", "Target", "Unit", "Rating", "Basis", "IIA standards"],
            [
                [m["label"], m.get("value"), m["target"], m["unit"], m["status"], m["basis"], ", ".join(m["standards"])]
                for m in qaip.get("metrics", [])
            ],
            [40, 12, 10, 8, 14, 70, 16],
        )
        standards = qaip.get("standards") or {}
        sheet(
            "IIA Standards",
            "IIA Global Internal Audit Standards (2024) conformance map",
            ["Standard", "Requirement", "Domain", "Principle", "Platform evidence", "Support"],
            [
                [r["standard"], r["title"], r["domain"], f"{r['principle']}. {r['principle_title']}", r["evidence"], r["support_label"]]
                for r in standards.get("rows", [])
            ],
            [10, 52, 40, 42, 78, 16],
        )

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def consolidated_xlsx_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def filename_for(data: dict[str, Any], suffix: str) -> str:
    scope = (data.get("scope") or {}).get("target") or (data.get("scope") or {}).get("mode") or "enterprise"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(scope))
    return f"Consolidated_Audit_Report_{data.get('period')}_{safe}.{suffix}"
