"""In-memory Audit Working Paper exporters (.docx Word memo & .xlsx row-level Issue Tracker)."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Sequence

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


def _normalize_reports(report_or_reports: AuditReport | Sequence[AuditReport]) -> list[AuditReport]:
    if isinstance(report_or_reports, AuditReport):
        return [report_or_reports]
    reports = list(report_or_reports)
    if not reports:
        raise ValueError("At least one AuditReport is required for export.")
    return reports


def _append_single_finding_to_doc(
    doc: Document,
    report: AuditReport,
    auditor_label: str,
    item_ref: str,
    now: datetime,
    finding_num: int | None = None,
    total_findings: int = 1,
) -> None:
    severity = _extract_severity_word(report.risk_severity)

    if finding_num is not None and total_findings > 1:
        fh = doc.add_paragraph()
        fh.paragraph_format.space_before = Pt(8)
        f_run = fh.add_run(f"FINDING {finding_num} OF {total_findings}  —  {item_ref}")
        f_run.bold = True
        f_run.font.size = Pt(12)
        f_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    # Metadata grid
    meta_tbl = doc.add_table(rows=3, cols=4)
    meta_tbl.style = "Table Grid"
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_data = [
        ("Working Paper Ref:", item_ref, "Date (UTC):", now.strftime("%Y-%m-%d %H:%M")),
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

    doc.add_paragraph().paragraph_format.space_after = Pt(4)

    # Management Sign-Off Table (IIA Standard Working Paper completion)
    mgmt_heading = doc.add_paragraph()
    mh_run = mgmt_heading.add_run("Management Response & Remediation Tracking")
    mh_run.bold = True
    mh_run.font.size = Pt(10.5)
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

    # Structured Annex Schedule Table (Dr/Cr, Suspense Aging, Cash Management Excess, etc.)
    if report.annex_columns and report.annex_rows:
        doc.add_paragraph().paragraph_format.space_after = Pt(4)
        ax_heading = doc.add_paragraph()
        ax_run = ax_heading.add_run(report.annex_title or "Annex Schedule")
        ax_run.bold = True
        ax_run.font.size = Pt(10.5)
        ax_run.font.color.rgb = RGBColor(0x0B, 0x1F, 0x3A)

        n_cols = len(report.annex_columns)
        ax_tbl = doc.add_table(rows=1 + len(report.annex_rows), cols=n_cols)
        ax_tbl.style = "Table Grid"
        ax_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

        for c_idx, col_name in enumerate(report.annex_columns):
            cell = ax_tbl.rows[0].cells[c_idx]
            _set_cell_shading(cell, "0B1F3A")
            r = cell.paragraphs[0].add_run(str(col_name))
            r.bold = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        for r_idx, row_vals in enumerate(report.annex_rows, start=1):
            for c_idx in range(n_cols):
                val = str(row_vals[c_idx]) if c_idx < len(row_vals) else ""
                cell = ax_tbl.rows[r_idx].cells[c_idx]
                if r_idx % 2 == 0:
                    _set_cell_shading(cell, "F8FAFC")
                r = cell.paragraphs[0].add_run(val)
                r.font.size = Pt(8.5)


def export_working_paper_docx(
    report: AuditReport | Sequence[AuditReport],
    auditor_label: str = "Internal Auditor",
    ref_id: str | None = None,
) -> tuple[bytes, str]:
    """Generate a formatted Bank Internal Audit Working Paper (.docx) for 1 or N findings."""
    reports = _normalize_reports(report)
    now = datetime.now(timezone.utc)
    wp_ref = ref_id or f"IA-WP-{now.strftime('%Y%m%d-%H%M%S')}"
    is_batch = len(reports) > 1

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.65)
        sec.bottom_margin = Inches(0.65)
        sec.left_margin = Inches(0.75)
        sec.right_margin = Inches(0.75)

    title_p = doc.add_paragraph()
    title_run = title_p.add_run(
        "INTERNAL AUDIT WORKING PAPER — CONSOLIDATED REPORT"
        if is_batch
        else "INTERNAL AUDIT WORKING PAPER"
    )
    title_run.bold = True
    title_run.font.size = Pt(16)
    title_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    sub_p = doc.add_paragraph()
    sub_run = sub_p.add_run(
        f"Observation, Risk Assessment, Policy Criteria & Management Action Memo "
        f"({len(reports)} Findings — Confidential)"
        if is_batch
        else "Observation, Risk Assessment, Policy Criteria & Management Action Memo (Confidential)"
    )
    sub_run.italic = True
    sub_run.font.size = Pt(10)
    sub_run.font.color.rgb = RGBColor(0x55, 0x60, 0x70)

    if is_batch:
        # Executive Summary Table across all findings
        sum_h = doc.add_paragraph()
        sh_run = sum_h.add_run("Executive Summary of Audit Observations")
        sh_run.bold = True
        sh_run.font.size = Pt(11.5)
        sh_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

        sum_tbl = doc.add_table(rows=len(reports) + 1, cols=5)
        sum_tbl.style = "Table Grid"
        sum_headers = ["Ref", "Severity", "Risk Type", "Condition Summary", "Control Gap"]
        for c_idx, h_text in enumerate(sum_headers):
            cell = sum_tbl.rows[0].cells[c_idx]
            _set_cell_shading(cell, "1B365D")
            hr = cell.paragraphs[0].add_run(h_text)
            hr.bold = True
            hr.font.size = Pt(9)
            hr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        sev_bg = {"High": "FEE2E2", "Medium": "FEF3C7", "Low": "DCFCE7"}
        for idx, rep in enumerate(reports, start=1):
            row = sum_tbl.rows[idx]
            sev = _extract_severity_word(rep.risk_severity)
            cond_short = rep.condition[:140] + ("..." if len(rep.condition) > 140 else "")
            gap_short = rep.control_gap.split("—")[0].strip()
            vals = [f"{wp_ref}-{idx:02d}", sev.upper(), rep.risk_type, cond_short, gap_short]
            for c_idx, val in enumerate(vals):
                cell = row.cells[c_idx]
                r = cell.paragraphs[0].add_run(val)
                r.font.size = Pt(9)
                if c_idx == 1:
                    r.bold = True
                    _set_cell_shading(cell, sev_bg.get(sev, "FEF3C7"))

        doc.add_paragraph().paragraph_format.space_after = Pt(6)

    for idx, rep in enumerate(reports, start=1):
        item_ref = f"{wp_ref}-{idx:02d}" if is_batch else wp_ref
        if idx > 1:
            doc.add_page_break()
        _append_single_finding_to_doc(
            doc,
            rep,
            auditor_label=auditor_label,
            item_ref=item_ref,
            now=now,
            finding_num=idx,
            total_findings=len(reports),
        )

    # Consolidated Citation Index across all findings
    seen = set()
    unique_refs = []
    for rep in reports:
        for ch in rep.retrieved_chunks:
            key = (ch.doc_title, ch.section_heading, ch.page_number)
            if key not in seen:
                seen.add(key)
                unique_refs.append(key)

    if unique_refs:
        doc.add_paragraph().paragraph_format.space_after = Pt(4)
        cit_h = doc.add_paragraph()
        ch_run = cit_h.add_run("Referenced Policy & Directive Sources")
        ch_run.bold = True
        ch_run.font.size = Pt(11)
        ch_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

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
    filename = f"{wp_ref}_{len(reports)}_Findings.docx" if is_batch else f"{wp_ref}.docx"
    return buf.getvalue(), filename


def export_issue_tracker_xlsx(
    report: AuditReport | Sequence[AuditReport],
    auditor_label: str = "Internal Auditor",
    ref_id: str | None = None,
) -> tuple[bytes, str]:
    """Generate a styled row-level Audit Issue Tracker (.xlsx) for 1 or N findings."""
    reports = _normalize_reports(report)
    now = datetime.now(timezone.utc)
    wp_ref = ref_id or f"IA-WP-{now.strftime('%Y%m%d-%H%M%S')}"
    is_batch = len(reports) > 1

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

    sev_counts = {"High": 0, "Medium": 0, "Low": 0}
    for idx, rep in enumerate(reports, start=1):
        item_ref = f"{wp_ref}-{idx:02d}" if is_batch else wp_ref
        severity = _extract_severity_word(rep.risk_severity)
        sev_counts[severity] = sev_counts.get(severity, 0) + 1

        row_vals = [
            item_ref,
            now.strftime("%Y-%m-%d %H:%M"),
            auditor_label,
            rep.risk_type,
            severity,
            rep.control_gap,
            rep.condition,
            rep.criteria,
            rep.root_cause,
            rep.risk_severity,
            rep.potential_impact,
            rep.recommendation,
            rep.verification_evidence,
            "",
            "",
            "Open",
        ]
        ws.append(row_vals)
        excel_row = idx + 1

        max_lines = 4
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=excel_row, column=col_idx)
            cell.font = Font(name="Calibri", size=10)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border
            if isinstance(val, str):
                est_lines = val.count("\n") + max(1, len(val) // 36)
                max_lines = max(max_lines, est_lines)
            if col_idx == 5:
                cell.fill = sev_fills.get(severity, sev_fills["Medium"])
                cell.font = sev_fonts.get(severity, sev_fonts["Medium"])
                cell.alignment = Alignment(horizontal="center", vertical="top")

        ws.row_dimensions[excel_row].height = min(240, max(100, max_lines * 15))

    col_widths = [20, 18, 16, 24, 12, 26, 36, 40, 34, 34, 34, 40, 34, 18, 14, 12]
    for idx, width in enumerate(col_widths, start=1):
        col_letter = ws.cell(row=1, column=idx).column_letter
        ws.column_dimensions[col_letter].width = width

    # Summary & Citations sheet
    ws_sum = wb.create_sheet("Summary & Citations")
    ws_sum.append(["Audit Engagement Summary", ""])
    ws_sum["A1"].font = Font(name="Calibri", size=13, bold=True, color="1B365D")
    ws_sum.append(["Reference Prefix", wp_ref])
    ws_sum.append(["Auditor", auditor_label])
    ws_sum.append(["Generated (UTC)", now.strftime("%Y-%m-%d %H:%M")])
    ws_sum.append(["Total Findings", len(reports)])
    ws_sum.append(["High Severity", sev_counts["High"]])
    ws_sum.append(["Medium Severity", sev_counts["Medium"]])
    ws_sum.append(["Low Severity", sev_counts["Low"]])
    ws_sum.append([])
    ws_sum.append(["Referenced Document Title", "Section / Article", "Page"])
    for c_idx in range(1, 4):
        c = ws_sum.cell(row=10, column=c_idx)
        c.fill = header_fill
        c.font = header_font

    seen = set()
    for rep in reports:
        for ch in rep.retrieved_chunks:
            key = (ch.doc_title, ch.section_heading, ch.page_number)
            if key not in seen:
                seen.add(key)
                ws_sum.append([ch.doc_title, ch.section_heading, ch.page_number])

    ws_sum.column_dimensions["A"].width = 48
    ws_sum.column_dimensions["B"].width = 44
    ws_sum.column_dimensions["C"].width = 12

    # Dedicated Annex Schedules sheet when any finding contains structured Dr/Cr, Aging, or Cash Excess rows
    annex_reports = [
        (f"{wp_ref}-{idx:02d}" if is_batch else wp_ref, rep)
        for idx, rep in enumerate(reports, start=1)
        if rep.annex_columns and rep.annex_rows
    ]
    if annex_reports:
        ws_ax = wb.create_sheet("Annex Schedules")
        gold_fill = PatternFill(start_color="B4832C", end_color="B4832C", fill_type="solid")
        cur_row = 1
        max_cols = 1
        for item_ref, rep in annex_reports:
            title_cell = ws_ax.cell(row=cur_row, column=1, value=f"{item_ref} — {rep.annex_title or 'Annex Schedule'}")
            title_cell.font = Font(name="Calibri", size=11, bold=True, color="0B1F3A")
            cur_row += 1

            cols = ["Finding Ref", *rep.annex_columns]
            max_cols = max(max_cols, len(cols))
            for c_idx, col_name in enumerate(cols, start=1):
                c = ws_ax.cell(row=cur_row, column=c_idx, value=col_name)
                c.fill = header_fill if c_idx > 1 else gold_fill
                c.font = header_font
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                c.border = border
            ws_ax.row_dimensions[cur_row].height = 24
            cur_row += 1

            for r_vals in rep.annex_rows:
                row_out = [item_ref, *[str(v) for v in r_vals[: len(rep.annex_columns)]]]
                for c_idx, val in enumerate(row_out, start=1):
                    c = ws_ax.cell(row=cur_row, column=c_idx, value=val)
                    c.font = Font(name="Calibri", size=10)
                    c.alignment = Alignment(vertical="top", wrap_text=True)
                    c.border = border
                ws_ax.row_dimensions[cur_row].height = 22
                cur_row += 1

            cur_row += 1

        for c_idx in range(1, max_cols + 1):
            col_letter = ws_ax.cell(row=1, column=c_idx).column_letter
            ws_ax.column_dimensions[col_letter].width = 20 if c_idx == 1 else 22

    buf = io.BytesIO()
    wb.save(buf)
    filename = f"{wp_ref}_Tracker_{len(reports)}_Findings.xlsx" if is_batch else f"{wp_ref}_Tracker.xlsx"
    return buf.getvalue(), filename


from .report_builder import (  # noqa: E402,F401
    export_management_report_docx,
    export_master_audit_xlsx,
    parse_master_audit_xlsx,
    reports_to_structured_findings,
)

