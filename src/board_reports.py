"""Board Audit Committee / NBE reporting pack with period locking.

The pack is built from the audit register only — no free-text LLM output — so the
numbers a Board member reads can be re-derived by an examiner from the same data.
Once a pack is **locked** for a period, the register stores the exact snapshot and
its SHA-256; later regenerations return that sealed snapshot, and unlocking needs
Director/CIAO authority plus a written reason.
"""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

NAVY = RGBColor(0x0B, 0x1F, 0x3A)
GOLD = RGBColor(0x8C, 0x5D, 0x12)
GREY = RGBColor(0x47, 0x55, 0x69)
HDR_FILL = "0B1F3A"
ALT_FILL = "F1F5F9"
from .report_narrative import (  # noqa: E402  (no cycle: narrative imports nothing local)
    AGEING_EXPLANATION,
    RATING_EXPLANATION,
    SEVERITY_EXPLANATION,
    board_asks,
    board_key_messages,
    board_methodology,
    board_reading,
    glossary,
    severity_summary,
)

HEAT_FILLS = ("F8FAFC", "FDE8E8", "F9C6C6", "E88B8B", "C0504D")


# --------------------------------------------------------------------------- #
# Periods
# --------------------------------------------------------------------------- #


def normalize_period(raw: str, today: date | None = None) -> str:
    """Accept ``2026-Q4`` / ``2026-10`` and normalise to a canonical key."""
    ref = today or datetime.now(timezone.utc).date()
    text = str(raw or "").strip().upper().replace(" ", "")
    if not text:
        quarter = (ref.month - 1) // 3 + 1
        return f"{ref.year}-Q{quarter}"
    if "-Q" in text:
        year_part, q_part = text.split("-Q", 1)
        if year_part.isdigit() and q_part.isdigit() and 1 <= int(q_part) <= 4:
            return f"{int(year_part)}-Q{int(q_part)}"
        raise ValueError("Invalid quarter; use the form 2026-Q4.")
    if len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit():
        month = int(text[5:])
        if 1 <= month <= 12:
            return f"{text[:4]}-Q{(month - 1) // 3 + 1}"
        raise ValueError("Invalid month; use 1–12.")
    if len(text) == 4 and text.isdigit():
        return f"{text}-Q{(ref.month - 1) // 3 + 1}"
    raise ValueError("Invalid period. Use 2026-Q4 or 2026-10.")


def period_bounds(period_key: str) -> tuple[str, date, date]:
    """Return (label, start, end) for a canonical period key."""
    year_part, q_part = period_key.split("-Q", 1)
    year, quarter = int(year_part), int(q_part)
    start_month = (quarter - 1) * 3 + 1
    start = date(year, start_month, 1)
    end_year = year if quarter < 4 else year + 1
    end_month = start_month + 3 if quarter < 4 else 1
    end = date(end_year, end_month, 1) - timedelta(days=1)
    return f"Q{quarter} {year} ({start.isoformat()} → {end.isoformat()})", start, end


def previous_period(period_key: str) -> str:
    year_part, q_part = period_key.split("-Q", 1)
    year, quarter = int(year_part), int(q_part)
    return f"{year}-Q{quarter - 1}" if quarter > 1 else f"{year - 1}-Q4"


# --------------------------------------------------------------------------- #
# Data collection
# --------------------------------------------------------------------------- #


def _finding_date(finding: dict[str, Any]) -> date | None:
    period = str(finding.get("period") or "")
    if len(period) == 7 and period[4] == "-" and period.replace("-", "").isdigit():
        try:
            return date(int(period[:4]), int(period[5:7]), 1)
        except ValueError:
            pass
    created = str(finding.get("created_at") or "")[:10]
    try:
        return datetime.strptime(created, "%Y-%m-%d").date()
    except ValueError:
        return None


def _in_range(finding: dict[str, Any], start: date, end: date) -> bool:
    """A finding belongs to the month its engagement period covers (else its creation date)."""
    stamp = _finding_date(finding)
    if stamp is None:
        return False
    return start <= stamp <= end


def _aggregate(findings: Iterable[dict[str, Any]], branches: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [f for f in findings]
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_area: dict[str, int] = {}
    by_district: dict[str, int] = {}
    exposure = 0.0
    nbe = 0
    for f in rows:
        sev = str(f.get("severity") or "medium")
        by_severity[sev] = by_severity.get(sev, 0) + 1
        status = str(f.get("status") or "draft")
        by_status[status] = by_status.get(status, 0) + 1
        area = str(f.get("audit_area") or "Unclassified")
        by_area[area] = by_area.get(area, 0) + 1
        district = str(f.get("district_code") or "—")
        by_district[district] = by_district.get(district, 0) + 1
        try:
            exposure += float(f.get("exposure_etb") or 0)
        except (TypeError, ValueError):
            pass
        blob = f"{f.get('criteria', '')} {f.get('condition', '')}".upper()
        if "NBE" in blob or "SBB/" in blob or "DIRECTIVE" in blob:
            nbe += 1
    branch_rows = list(branches)
    return {
        "findings_total": len(rows),
        "by_severity": by_severity,
        "by_status": by_status,
        "by_area": by_area,
        "by_district": by_district,
        "exposure_etb": round(exposure, 2),
        "nbe_related": nbe,
        "open_findings": sum(
            1 for f in rows if str(f.get("follow_up_status") or "").lower() not in {"rectified", "closed"}
        ),
        "branches_in_scope": len(branch_rows),
        "branches_audited": len({f.get("branch_code") for f in rows if f.get("branch_code")}),
    }


def _heat_matrix(
    findings: Iterable[dict[str, Any]], branches: Iterable[dict[str, Any]]
) -> tuple[list[str], list[str], dict[tuple[str, str], int]]:
    areas = sorted({str(f.get("audit_area") or "Unclassified") for f in findings})
    districts = sorted({str(b.get("district_code")) for b in branches})
    matrix: dict[tuple[str, str], int] = {}
    for f in findings:
        key = (str(f.get("audit_area") or "Unclassified"), str(f.get("district_code") or "—"))
        matrix[key] = matrix.get(key, 0) + 1
    return areas, districts, matrix


def build_pack_data(
    actor_label: str,
    period_key: str,
    findings: list[dict[str, Any]],
    branches: list[dict[str, Any]],
    tickets: list[dict[str, Any]],
    engagements: list[dict[str, Any]],
    decision_owner: str = "",
) -> dict[str, Any]:
    """Assemble the pack payload (deterministic for a given period)."""
    label, start, end = period_bounds(period_key)
    scoped_findings = [f for f in findings if _in_range(f, start, end)]
    prev_key = previous_period(period_key)
    _, prev_start, prev_end = period_bounds(prev_key)
    prev_findings = [f for f in findings if _in_range(f, prev_start, prev_end)]

    current = _aggregate(scoped_findings, branches)
    previous = _aggregate(prev_findings, branches)
    areas, districts, matrix = _heat_matrix(scoped_findings, branches)

    clusters: dict[str, dict[str, Any]] = {}
    for f in scoped_findings:
        fp = str(f.get("fingerprint") or "")
        if not fp:
            continue
        entry = clusters.setdefault(
            fp,
            {
                "fingerprint": fp,
                "title": f.get("finding_title"),
                "area": f.get("audit_area"),
                "severity": f.get("severity"),
                "branches": set(),
            },
        )
        entry["branches"].add(f.get("branch_code"))
    systemic = [
        {**{k: v for k, v in c.items() if k != "branches"}, "branch_count": len(c["branches"]),
         "branches": sorted(str(b) for b in c["branches"])}
        for c in clusters.values()
        if len(c["branches"]) >= 3
    ]
    systemic.sort(key=lambda c: -c["branch_count"])

    top_exposure = sorted(
        scoped_findings, key=lambda f: float(f.get("exposure_etb") or 0), reverse=True
    )[:10]
    open_tickets = [t for t in tickets if str(t.get("state")) != "Closed"]
    overdue = [
        t for t in open_tickets
        if str(t.get("target_date") or "")[:10] and str(t.get("target_date"))[:10] < datetime.now(timezone.utc).date().isoformat()
    ]
    ratings: dict[str, int] = {}
    for branch in branches:
        code = str(branch.get("code"))
        related = [f for f in findings if f.get("branch_code") == code]
        from .workflow import rate_branch

        label_rating = rate_branch(related, code)["rating"] if related else "Not rated"
        ratings[label_rating] = ratings.get(label_rating, 0) + 1

    overdue_branches = [
        b for b in branches
        if str(b.get("next_audit_due") or "")[:10] and str(b.get("next_audit_due"))[:10] < datetime.now(timezone.utc).date().isoformat()
    ]

    pack: dict[str, Any] = {
        "period": period_key,
        "period_label": label,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "prepared_by": actor_label,
        "decision_owner": decision_owner,
        "current": current,
        "previous": {
            "period": prev_key,
            "findings_total": previous["findings_total"],
            "exposure_etb": previous["exposure_etb"],
            "open_findings": previous["open_findings"],
        },
        "heat_matrix": {
            "areas": areas,
            "districts": districts,
            "cells": {f"{a}||{d}": n for (a, d), n in matrix.items()},
        },
        "systemic_clusters": systemic[:10],
        "top_exposure": [
            {
                "finding_id": f.get("finding_id"),
                "branch_code": f.get("branch_code"),
                "title": f.get("finding_title"),
                "area": f.get("audit_area"),
                "severity": f.get("severity"),
                "exposure_etb": float(f.get("exposure_etb") or 0),
                "status": f.get("status"),
            }
            for f in top_exposure
            if float(f.get("exposure_etb") or 0) > 0
        ],
        "ratings": ratings,
        "follow_up": {
            "tickets_total": len(tickets),
            "open": len(open_tickets),
            "overdue": len(overdue),
            "closed": len(tickets) - len(open_tickets),
            "overdue_items": [
                {
                    "ticket_id": t.get("ticket_id"),
                    "branch_code": t.get("branch_code"),
                    "title": t.get("finding_title"),
                    "owner": t.get("owner_name"),
                    "target_date": t.get("target_date"),
                }
                for t in overdue[:10]
            ],
        },
        "coverage": {
            "engagements_in_period": len(
                [
                    e for e in engagements
                    if start.isoformat() <= str(e.get("updated_at") or "")[:10] <= end.isoformat()
                ]
            ),
            "overdue_branches": len(overdue_branches),
            "overdue_branch_codes": [b.get("code") for b in overdue_branches][:15],
        },
        "nbe": {
            "findings_citing_nbe_or_directive": current["nbe_related"],
            "statement": (
                "Findings citing the National Bank of Ethiopia directives or the bank's approved "
                "procedures are listed in the finding register. No regulatory breach is asserted by "
                "this report unless a finding explicitly cites the directive in its criteria."
            ),
        },
        "period_findings": [
            {
                "finding_id": f.get("finding_id"),
                "branch_code": f.get("branch_code"),
                "audit_area": f.get("audit_area"),
                "finding_title": f.get("finding_title"),
                "severity": f.get("severity"),
                "exposure_etb": float(f.get("exposure_etb") or 0),
                "status": f.get("status"),
                "action_owner": f.get("action_owner"),
                "target_due_date": str(f.get("target_due_date") or "")[:10],
            }
            for f in sorted(
                scoped_findings,
                key=lambda item: (
                    {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}.get(
                        str(item.get("severity") or "medium").lower(), 5
                    ),
                    -float(item.get("exposure_etb") or 0),
                ),
            )[:120]
        ],
    }
    pack["narrative"] = {
        "key_messages": board_key_messages(pack),
        "asks": board_asks(pack),
        "reading": board_reading(pack),
        "methodology": board_methodology(pack),
        "severity_summary": severity_summary(pack.get("current", {})),
    }
    return pack


def pack_hash(data: dict[str, Any]) -> str:
    """Stable hash of the pack payload (period snapshot identity)."""
    payload = {k: v for k, v in data.items() if k not in {"generated_at", "docx_sha256"}}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# DOCX rendering
# --------------------------------------------------------------------------- #


def _shade(cell: Any, fill: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def _heading(doc: Document, text: str, size: int = 13) -> None:
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(size)
    run.font.color.rgb = NAVY
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)


def _body(doc: Document, text: str, size: int = 10, italic: bool = False, color: RGBColor | None = None) -> None:
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.italic = italic
    if color:
        run.font.color.rgb = color
    p.paragraph_format.space_after = Pt(3)


def _table(
    doc: Document,
    headers: list[str],
    rows: list[list[str]],
    widths: list[float] | None = None,
    font_size: float = 8.5,
    stripes: bool = True,
) -> Any:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0].cells
    for idx, text in enumerate(headers):
        hdr[idx].text = ""
        run = hdr[idx].paragraphs[0].add_run(str(text))
        run.bold = True
        run.font.size = Pt(font_size)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        _shade(hdr[idx], HDR_FILL)
    for r_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for c_idx, value in enumerate(row):
            cells[c_idx].text = ""
            run = cells[c_idx].paragraphs[0].add_run(str(value))
            run.font.size = Pt(font_size)
            if stripes and r_idx % 2 == 1:
                _shade(cells[c_idx], ALT_FILL)
    if widths:
        for row in table.rows:
            for idx, width in enumerate(widths[: len(row.cells)]):
                row.cells[idx].width = Cm(width)
    return table


def render_board_pack_docx(data: dict[str, Any], bank_name: str = "Bank Internal Audit Department") -> bytes:
    """Render the Board Audit Committee / NBE pack as a .docx (in memory)."""
    cur = data.get("current", {})
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    section.left_margin = section.right_margin = Cm(1.8)
    section.top_margin = section.bottom_margin = Cm(1.6)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)

    # ---- cover -----------------------------------------------------------
    for _ in range(4):
        doc.add_paragraph()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("BOARD AUDIT COMMITTEE REPORT")
    run.bold = True
    run.font.size = Pt(24)
    run.font.color.rgb = NAVY
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub.add_run("Internal Audit — Enterprise Assurance Pack")
    run.font.size = Pt(13)
    run.font.color.rgb = GOLD
    sub2 = doc.add_paragraph()
    sub2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub2.add_run(data.get("period_label", ""))
    run.font.size = Pt(12)
    run.bold = True
    run.font.color.rgb = GREY

    doc.add_paragraph()
    meta_rows = [
        ["Institution", bank_name],
        ["Reporting period", data.get("period_label", "")],
        ["Pack generated", data.get("generated_at", "")],
        ["Prepared by", data.get("prepared_by", "")],
        ["Distribution", "Board Audit Committee · CIAO · Chief Executive (on approval)"],
        ["Classification", "STRICTLY CONFIDENTIAL — internal audit work product"],
    ]
    _table(doc, ["Field", "Detail"], meta_rows, [4.5, 11.5])

    narrative = data.get("narrative") or {}
    _body(
        doc,
        "This pack explains the position, not only the numbers. Each section states what the table shows, what "
        "has changed and why, and what the Committee is being asked to do about it. Locking the period freezes "
        "the content and its SHA-256 in the immutable audit trail.",
        size=9,
        italic=True,
        color=GREY,
    )

    doc.add_page_break()

    # ---- how to read ------------------------------------------------------
    _heading(doc, "How to read this pack")
    reading_guide = [
        "Section 1 is the message. Sections 2 to 4 establish the size and shape of the position: totals, "
        "control areas and district concentrations, then branch ratings.",
        "Sections 5 to 6 move from individual findings to the two things that matter at Board level: patterns "
        "that repeat across branches, and the findings carrying the largest quantified exposure.",
        "Section 7 is the accountability section: management action plans, their age and what happens when they "
        "fall overdue.",
        "Sections 8 to 9 set the position against the regulatory criteria and against the audit plan, so that a "
        "quiet period cannot be mistaken for a clean one.",
        "Appendices A to C give the underlying finding list, the definitions used in every table, and the basis "
        "of preparation including the limitations of the data.",
        "Section 13 identifies who prepared, reviewed and approved this pack. Nothing in the pack is final until "
        "it is signed and the period is locked.",
    ]
    for line in reading_guide:
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(line)
        run.font.size = Pt(9.5)

    # ---- basis of preparation --------------------------------------------
    _heading(doc, "Basis of preparation and methodology")
    for paragraph in (narrative.get("methodology") or []):
        _body(doc, paragraph, size=9.5)

    doc.add_page_break()

    # ---- executive summary ----------------------------------------------
    _heading(doc, "1. Executive Summary", 14)
    delta = cur.get("findings_total", 0) - data.get("previous", {}).get("findings_total", 0)
    trend = "increase" if delta > 0 else ("decrease" if delta < 0 else "no change")
    summary_lines = [
        f"Internal Audit executed {data.get('coverage', {}).get('engagements_in_period', 0)} branch "
        f"engagement(s) in {data.get('period', '')} across {cur.get('branches_in_scope', 0)} branches in scope.",
        f"{cur.get('findings_total', 0)} finding(s) were recorded in the period "
        f"({trend} of {abs(delta)} versus {data.get('previous', {}).get('period', 'the prior period')}), "
        f"with quantified exposure of ETB {cur.get('exposure_etb', 0):,.0f}.",
        f"{cur.get('open_findings', 0)} finding(s) remain unremediated at period end; "
        f"{data.get('follow_up', {}).get('overdue', 0)} management action plan item(s) are overdue.",
        f"{len(data.get('systemic_clusters', []))} systemic control pattern(s) were detected across three or "
        "more branches and are set out in section 5.",
        f"{cur.get('nbe_related', 0)} finding(s) cite National Bank of Ethiopia directives or approved "
        "procedures in their criteria (section 8).",
    ]
    _body(
        doc,
        "The summary below is written for the Committee rather than for the auditor: it states the position, "
        "the direction of travel and the consequence of inaction, in that order.",
        size=9,
        italic=True,
        color=GREY,
    )
    for line in summary_lines:
        p = doc.add_paragraph(style="List Bullet")
        run = p.add_run(line)
        run.font.size = Pt(10)

    _heading(doc, "1.1 Key messages", 12)
    for index, message in enumerate(narrative.get("key_messages") or [], start=1):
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

    _heading(doc, "1.2 What the Committee is asked to note and approve", 12)
    for ask in narrative.get("asks") or []:
        para = doc.add_paragraph(style="List Number")
        run = para.add_run(str(ask))
        run.font.size = Pt(9.5)

    # ---- enterprise KPIs -------------------------------------------------
    _heading(doc, "2. Enterprise Audit KPIs")
    sev = cur.get("by_severity", {})
    kpi_rows = [
        ["Branches in scope", str(cur.get("branches_in_scope", 0))],
        ["Branches with findings in period", str(cur.get("branches_audited", 0))],
        ["Findings recorded", str(cur.get("findings_total", 0))],
        ["Critical / High", f"{sev.get('critical', 0)} / {sev.get('high', 0)}"],
        ["Medium / Low", f"{sev.get('medium', 0)} / {sev.get('low', 0)}"],
        ["Open findings at period end", str(cur.get("open_findings", 0))],
        ["Quantified exposure (ETB)", f"{cur.get('exposure_etb', 0):,.0f}"],
        ["Follow-up items open / overdue", f"{data.get('follow_up', {}).get('open', 0)} / "
                                          f"{data.get('follow_up', {}).get('overdue', 0)}"],
        ["Branches past audit due date", str(data.get("coverage", {}).get("overdue_branches", 0))],
    ]
    _table(doc, ["Indicator", "Value"], kpi_rows, [9.0, 7.0])
    _body(doc, narrative.get("reading", {}).get("severity") or "", size=9.5)
    _body(
        doc,
        "The severity profile is the Committee's primary filter. A period with many medium findings and no "
        "critical findings is a different conversation from one with a single critical finding carrying a large "
        "exposure, even where the totals look similar.",
        size=9,
        italic=True,
        color=GREY,
    )

    # ---- heatmap ---------------------------------------------------------
    _heading(doc, "3. Control Weakness Heatmap (findings by audit area × district)")
    matrix = data.get("heat_matrix", {})
    areas = matrix.get("areas", [])
    districts = matrix.get("districts", [])
    if areas and districts:
        rows: list[list[str]] = []
        for area in areas:
            row = [area]
            for district in districts:
                row.append(str(matrix.get("cells", {}).get(f"{area}||{district}", 0)))
            row.append(str(sum(int(r) for r in row[1:])))
            rows.append(row)
        totals = ["TOTAL"] + [str(sum(1 for a in areas if matrix.get("cells", {}).get(f"{a}||{d}")))
                              for d in districts]
        totals[-1] = ""  # placeholder replaced below
        total_row = ["TOTAL"]
        for district in districts:
            total_row.append(str(sum(matrix.get("cells", {}).get(f"{a}||{district}", 0) for a in areas)))
        total_row.append(str(cur.get("findings_total", 0)))
        rows.append(total_row)
        table = _table(doc, ["Audit area"] + districts + ["Total"], rows)
        # shade the heat cells
        for r_idx in range(1, len(table.rows)):
            for c_idx in range(1, len(districts) + 1):
                cell = table.rows[r_idx].cells[c_idx]
                try:
                    value = int(cell.text or "0")
                except ValueError:
                    value = 0
                fill = HEAT_FILLS[min(value, len(HEAT_FILLS) - 1)]
                _shade(cell, fill)
    else:
        _body(doc, "No findings were recorded in this period.", italic=True, color=GREY)
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("heatmap") or "", size=9.5)

    # ---- ratings ---------------------------------------------------------
    _heading(doc, "4. Branch Rating Distribution")
    ratings = data.get("ratings", {})
    order = ["Strong", "Satisfactory", "Needs Improvement", "Unsatisfactory", "Critical", "Not rated"]
    rating_rows = [[label, str(ratings.get(label, 0))] for label in order if ratings.get(label)]
    if rating_rows:
        _table(doc, ["Branch rating", "Branches"], rating_rows, [9.0, 7.0])
    else:
        _body(doc, "No branch ratings computed for this period.", italic=True, color=GREY)
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("ratings") or "", size=9.5)
    _body(
        doc,
        "The bands are fixed and cannot be edited: 85–100 Strong, 70–84 Satisfactory, 55–69 Needs Improvement, "
        "35–54 Unsatisfactory, below 35 Critical. A branch with no evaluated finding is shown as Not rated "
        "rather than being assumed satisfactory.",
        size=9,
        italic=True,
        color=GREY,
    )

    # ---- systemic --------------------------------------------------------
    _heading(doc, "5. Systemic Control Patterns (detected across ≥3 branches)")
    clusters = data.get("systemic_clusters", [])
    if clusters:
        _body(
            doc,
            "Clusters are computed deterministically from the finding fingerprint (audit area + control "
            "reference + root cause). Single-branch exceptions are excluded so that the Board sees patterns, "
            "not noise.",
            italic=True,
            color=GREY,
        )
        _table(
            doc,
            ["Control pattern", "Audit area", "Severity", "Branches"],
            [[str(c.get("title") or "")[:70], str(c.get("area") or ""), str(c.get("severity") or "").title(),
              str(c.get("branch_count"))] for c in clusters],
            [8.5, 4.0, 2.0, 2.0],
        )
    else:
        _body(doc, "No control failure was detected in three or more branches in this period.", italic=True, color=GREY)
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("systemic") or "", size=9.5)

    # ---- top exposures ---------------------------------------------------
    _heading(doc, "6. Highest Quantified Exposures")
    top = data.get("top_exposure", [])
    if top:
        _table(
            doc,
            ["Finding", "Branch", "Severity", "Exposure (ETB)", "State"],
            [[str(f.get("finding_id")), str(f.get("branch_code")), str(f.get("severity") or "").title(),
              f"{float(f.get('exposure_etb') or 0):,.0f}", str(f.get("status") or "").title()] for f in top],
            [3.2, 2.2, 2.0, 3.2, 2.4],
        )
    else:
        _body(doc, "No findings with a quantified monetary exposure in this period.", italic=True, color=GREY)
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("exposure") or "", size=9.5)

    # ---- follow-up -------------------------------------------------------
    _heading(doc, "7. Management Action Plan — Follow-Up Status")
    fu = data.get("follow_up", {})
    _table(
        doc,
        ["Follow-up measure", "Count"],
        [
            ["Action plan items total", str(fu.get("tickets_total", 0))],
            ["Open", str(fu.get("open", 0))],
            ["Overdue against target date", str(fu.get("overdue", 0))],
            ["Verified and closed", str(fu.get("closed", 0))],
        ],
        [9.0, 7.0],
    )
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("ageing") or "", size=9.5)
    _body(doc, "Escalation protocol applied to management actions:", size=9)
    _table(doc, ["Ageing band", "What it means and what happens"], [[band, meaning] for band, meaning in AGEING_EXPLANATION], [3.4, 12.6], font_size=8)
    if fu.get("overdue_items"):
        _body(doc, "Overdue items requiring executive attention:", size=9.5)
        _table(
            doc,
            ["Ticket", "Branch", "Finding", "Owner", "Target date"],
            [[str(i.get("ticket_id")), str(i.get("branch_code")), str(i.get("title") or "")[:48],
              str(i.get("owner") or "—"), str(i.get("target_date") or "—")] for i in fu["overdue_items"]],
            [2.6, 2.0, 6.0, 3.0, 2.4],
        )

    # ---- NBE -------------------------------------------------------------
    _heading(doc, "8. Regulatory (NBE) Compliance Summary")
    nbe = data.get("nbe", {})
    _body(doc, nbe.get("statement", ""), size=9.5)
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("regulatory") or "", size=9.5)
    _table(
        doc,
        ["Regulatory measure", "Value"],
        [
            ["Findings citing NBE directives / approved procedures",
             str(nbe.get("findings_citing_nbe_or_directive", 0))],
            ["Directive ingestion approved by", "Chief Internal Audit Officer (knowledge-base gate)"],
            ["Citation standard", "Document title · article/section · page · effective edition"],
        ],
        [9.0, 7.0],
    )

    # ---- coverage --------------------------------------------------------
    _heading(doc, "9. Audit Coverage and Plan Status")
    cov = data.get("coverage", {})
    _table(
        doc,
        ["Coverage measure", "Value"],
        [
            ["Engagements with activity in period", str(cov.get("engagements_in_period", 0))],
            ["Branches past their audit due date", str(cov.get("overdue_branches", 0))],
            ["Overdue branch codes", ", ".join(str(c) for c in cov.get("overdue_branch_codes", [])) or "—"],
        ],
        [9.0, 7.0],
    )
    _body(doc, (data.get("narrative") or {}).get("reading", {}).get("coverage") or "", size=9.5)

    # ---- appendix A: findings register -----------------------------------
    doc.add_page_break()
    _heading(doc, "Appendix A — Findings Register for the Period")
    period_findings = data.get("period_findings") or []
    if period_findings:
        _body(
            doc,
            "Every finding recorded in the period, ordered by severity then by exposure, so the Committee can "
            "trace any total in sections 1 to 6 back to the individual findings.",
            size=9,
            italic=True,
            color=GREY,
        )
        _table(
            doc,
            ["Finding", "Branch", "Audit area", "Title", "Severity", "Exposure", "State", "Owner", "Target"],
            [
                [
                    str(f.get("finding_id") or ""),
                    str(f.get("branch_code") or ""),
                    str(f.get("audit_area") or "")[:20],
                    str(f.get("finding_title") or "")[:44],
                    str(f.get("severity") or "").title(),
                    f"{float(f.get('exposure_etb') or 0):,.0f}" if float(f.get("exposure_etb") or 0) else "—",
                    str(f.get("status") or "").title(),
                    str(f.get("action_owner") or "—")[:18],
                    str(f.get("target_due_date") or "—"),
                ]
                for f in period_findings
            ],
            widths=[1.7, 1.4, 2.0, 4.0, 1.4, 1.9, 1.4, 1.9, 1.5],
            font_size=6.5,
        )
    else:
        _body(doc, "No finding was recorded in this period, so the register appendix is empty.", size=9, italic=True, color=GREY)

    # ---- appendix B: definitions -----------------------------------------
    _heading(doc, "Appendix B — Severity, Rating and Definition Reference")
    _table(
        doc,
        ["Severity", "What it means", "Reporting response required"],
        [[band, meaning, response] for band, meaning, response in SEVERITY_EXPLANATION],
        widths=[1.8, 8.4, 5.8],
        font_size=7.5,
    )
    _table(
        doc,
        ["Branch rating", "Basis"],
        [[band, meaning] for band, meaning in RATING_EXPLANATION],
        widths=[3.0, 13.0],
        font_size=8,
    )
    _table(
        doc,
        ["Term", "Definition used in this pack"],
        [[term, definition] for term, definition in glossary()],
        widths=[3.2, 12.8],
        font_size=7.5,
    )

    # ---- appendix C: limitations -----------------------------------------
    _heading(doc, "Appendix C — Data Quality and Limitations")
    for note in (
        "Figures are point-in-time as at the generation timestamp on the cover and are not restated after the "
        "period is locked.",
        "Exposure is the auditor's quantification of the effect recorded in the finding. It is not a provision, "
        "a regulatory capital figure or an audited financial amount.",
        "Branch ratings depend on the completeness of the register; a branch with no engagement in the period "
        "is shown as Not rated rather than satisfactory.",
        "Counts of branches audited reflect findings activity, not the full scope of procedures performed.",
        "Patterns affecting fewer than three branches are withheld so that small groups cannot be re-identified.",
        "This pack is internal audit work product. It is not a regulatory return and does not substitute for "
        "the bank's own reporting to the National Bank of Ethiopia.",
    ):
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(note)
        run.font.size = Pt(9)


    # ---- sign-off --------------------------------------------------------
    doc.add_page_break()
    _heading(doc, "10. Governance Sign-Off", 14)
    _body(
        doc,
        "This pack is generated from the audit register. Locking the period freezes the underlying "
        "snapshot and its SHA-256 in the immutable audit trail; any later change requires a documented "
        "re-open authorised by the Internal Audit Director or the Chief Internal Audit Officer.",
        size=9.5,
        color=GREY,
    )
    _body(
        doc,
        "By signing below, the reviewer confirms that the figures reconcile to the register, that every "
        "critical and high finding has been discussed with the responsible management, and that the matters "
        "requiring a Committee decision are those listed in section 1.2.",
        size=9,
        italic=True,
        color=GREY,
    )
    _table(
        doc,
        ["Role", "Name", "Signature", "Date"],
        [
            ["Prepared — Internal Audit", data.get("prepared_by", ""), "", ""],
            ["Reviewed — Internal Audit Director", data.get("decision_owner", ""), "", ""],
            ["Approved — Chief Internal Audit Officer", "", "", ""],
            ["Acknowledged — Board Audit Committee Chair", "", "", ""],
        ],
        [5.2, 4.6, 4.0, 2.6],
    )
    _body(doc, f"Pack reference (SHA-256): {data.get('pack_hash', '')}", size=8.5, color=GREY)
    _body(doc, f"Period snapshot: {data.get('period_label', '')}", size=8.5, color=GREY)

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
