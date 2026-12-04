"""In-memory Audit Working Paper exporters (.docx Word memo & .xlsx Issue Tracker)."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from .audit_engine import AuditReport


def _extract_severity_word(risk_text: str) -> str:
    m = re.match(r"^(High|Medium|Low)\b", risk_text.strip(), re.IGNORECASE)
    return m.group(1).capitalize() if m else "Medium"


def _set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def export_working_paper_docx(
    report: AuditReport,
    auditor_label: str = "Internal Auditor",
    ref_id: str | None = None,
) -> tuple[bytes, str]:
    """Generate a formatted Bank Internal Audit Working Paper (.docx) in memory."""
    now = datetime.now(timezone.utc)
    wp_ref = ref_id or f"IA-WP-{now.strftime('%Y%m%d-%H%M%S')}"
    severity = _extract_severity_word(report.risk_severity)

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.65)
        sec.bottom_margin = Inches(0.65)
        sec.left_margin = Inches(0.75)
        sec.right_margin = Inches(0.75)

    title_p = doc.add_paragraph()
    title_run = title_p.add_run("INTERNAL AUDIT WORKING PAPER")
    title_run.bold = True
    title_run.font.size = Pt(16)
    title_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    sub_p = doc.add_paragraph()
    sub_run = sub_p.add_run("Observation, Risk Assessment, Policy Criteria & Management Action Memo (Confidential)")
    sub_run.italic = True
    sub_run.font.size = Pt(10)
    sub_run.font.color.rgb = RGBColor(0x55, 0x60, 0x70)

    # Metadata grid
    meta_tbl = doc.add_table(rows=3, cols=4)
    meta_tbl.style = "Table Grid"
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_data = [
        ("Working Paper Ref:", wp_ref, "Date (UTC):", now.strftime("%Y-%m-%d %H:%M")),
        ("Prepared By:", auditor_label, "Risk Rating:", severity.upper()),
        ("Risk Type:", report.risk_type, "Control Gap:", report.control_gap.split("—")[0].strip()),
    ]
    for r_idx, row_vals in enumerate(meta_data):
        for c_idx, val in enumerate(row_vals):
            cell = meta_tbl.rows[r_idx].cells[c_idx]
            p = cell.paragraphs[0]
            run = p.add_run(val)
            run.font.size = Pt(9.5)
            if c_idx in (0, 2):
                run.bold = True
                _set_cell_shading(cell, "EEF2F7")

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    # Nine-section Finding Table
    sections = [
        ("1. Condition", report.condition),
        ("2. Criteria", report.criteria),
        ("3. Root Cause", report.root_cause),
        ("4. Risk Type", report.risk_type),
        ("5. Risk / Severity Level", report.risk_severity),
        ("6. Control Gap Classification", report.control_gap),
        ("7. Potential Impact / Exposure", report.potential_impact),
        ("8. Recommendation & Action Plan", report.recommendation),
        ("9. Verification Evidence for Closure", report.verification_evidence),
    ]

    finding_tbl = doc.add_table(rows=len(sections), cols=2)
    finding_tbl.style = "Table Grid"
    finding_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    for idx, (label, body) in enumerate(sections):
        row = finding_tbl.rows[idx]
        c0, c1 = row.cells[0], row.cells[1]
        c0.width = Inches(1.95)
        c1.width = Inches(5.05)

        _set_cell_shading(c0, "1B365D")
        p0 = c0.paragraphs[0]
        r0 = p0.add_run(label)
        r0.bold = True
        r0.font.size = Pt(9.5)
        r0.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        p1 = c1.paragraphs[0]
        r1 = p1.add_run(body)
        r1.font.size = Pt(9.5)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # Management Sign-Off Table (IIA Standard Working Paper completion)
    mgmt_heading = doc.add_paragraph()
    mh_run = mgmt_heading.add_run("Management Response & Remediation Tracking")
    mh_run.bold = True
    mh_run.font.size = Pt(11)
    mh_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    mgmt_tbl = doc.add_table(rows=3, cols=2)
    mgmt_tbl.style = "Table Grid"
    mgmt_rows = [
        ("Management Action Plan:", "[To be completed by Branch / Department Management]"),
        ("Action Owner (Name & Title):", "[Pending assignment]"),
        ("Target Remediation Date & Status:", "[YYYY-MM-DD]  |  Status: Open"),
    ]
    for idx, (k, v) in enumerate(mgmt_rows):
        row = mgmt_tbl.rows[idx]
        row.cells[0].width = Inches(2.2)
        row.cells[1].width = Inches(4.8)
        _set_cell_shading(row.cells[0], "EEF2F7")
        rk = row.cells[0].paragraphs[0].add_run(k)
        rk.bold = True
        rk.font.size = Pt(9.5)
        rv = row.cells[1].paragraphs[0].add_run(v)
        rv.font.size = Pt(9.5)

    # Citation Index (titles, sections, pages only - keeps raw document text confidential)
    if report.retrieved_chunks:
        doc.add_paragraph().paragraph_format.space_after = Pt(4)
        cit_h = doc.add_paragraph()
        ch_run = cit_h.add_run("Referenced Policy & Directive Sources")
        ch_run.bold = True
        ch_run.font.size = Pt(11)
        ch_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

        seen = set()
        unique_refs = []
        for ch in report.retrieved_chunks:
            key = (ch.doc_title, ch.section_heading, ch.page_number)
            if key not in seen:
                seen.add(key)
                unique_refs.append(key)

        ref_tbl = doc.add_table(rows=len(unique_refs) + 1, cols=3)
        ref_tbl.style = "Table Grid"
        headers = ["Document Title", "Section / Article", "Page"]
        for c_idx, h_text in enumerate(headers):
            cell = ref_tbl.rows[0].cells[c_idx]
            _set_cell_shading(cell, "1B365D")
            hr = cell.paragraphs[0].add_run(h_text)
            hr.bold = True
            hr.font.size = Pt(9)
            hr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        for r_idx, (doc_title, sec, pg) in enumerate(unique_refs, start=1):
            ref_tbl.rows[r_idx].cells[0].paragraphs[0].add_run(doc_title).font.size = Pt(9)
            ref_tbl.rows[r_idx].cells[1].paragraphs[0].add_run(sec).font.size = Pt(9)
            ref_tbl.rows[r_idx].cells[2].paragraphs[0].add_run(str(pg)).font.size = Pt(9)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), f"{wp_ref}.docx"


def export_issue_tracker_xlsx(
    report: AuditReport,
    auditor_label: str = "Internal Auditor",
    ref_id: str | None = None,
) -> tuple[bytes, str]:
    """Generate a styled Audit Issue Tracker (.xlsx) in memory."""
    now = datetime.now(timezone.utc)
    wp_ref = ref_id or f"IA-WP-{now.strftime('%Y%m%d-%H%M%S')}"
    severity = _extract_severity_word(report.risk_severity)

    wb = Workbook()
    ws = wb.active
    ws.title = "Audit Issue Tracker"
    ws.freeze_panes = "A2"

    headers = [
        "Ref ID",
        "Date (UTC)",
        "Auditor",
        "Risk Type",
        "Severity",
        "Control Gap",
        "1. Condition",
        "2. Criteria",
        "3. Root Cause",
        "5. Risk Justification",
        "7. Potential Impact",
        "8. Recommendation & Action Plan",
        "9. Verification Evidence",
        "Action Owner",
        "Target Date",
        "Status",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[1].height = 30

    row_vals = [
        wp_ref,
        now.strftime("%Y-%m-%d %H:%M"),
        auditor_label,
        report.risk_type,
        severity,
        report.control_gap,
        report.condition,
        report.criteria,
        report.root_cause,
        report.risk_severity,
        report.potential_impact,
        report.recommendation,
        report.verification_evidence,
        "",
        "",
        "Open",
    ]
    ws.append(row_vals)

    sev_fills = {
        "High": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        "Medium": PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
        "Low": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
    }
    sev_fonts = {
        "High": Font(name="Calibri", size=10, bold=True, color="991B1B"),
        "Medium": Font(name="Calibri", size=10, bold=True, color="92400E"),
        "Low": Font(name="Calibri", size=10, bold=True, color="166534"),
    }

    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.font = Font(name="Calibri", size=10)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        cell.border = border
        if col_idx == 5:
            cell.fill = sev_fills.get(severity, sev_fills["Medium"])
            cell.font = sev_fonts.get(severity, sev_fonts["Medium"])
            cell.alignment = Alignment(horizontal="center", vertical="top")

    ws.row_dimensions[2].height = 120
    col_widths = [20, 18, 16, 24, 12, 26, 36, 40, 34, 34, 34, 40, 34, 18, 14, 12]
    for idx, width in enumerate(col_widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"{wp_ref}_Tracker.xlsx"
