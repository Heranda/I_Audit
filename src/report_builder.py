"""Automated 14-Sheet Master Audit Workbook (.xlsx), Workbook Parser, and Formal Consolidated Management Audit Report (.docx)."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Sequence

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .audit_engine import AuditReport
from .report_narrative import (
    METHOD_STEPS,
    RATING_EXPLANATION,
    SEVERITY_EXPLANATION,
    glossary,
)
from .audit_taxonomy import (
    AREA_BY_NAME,
    AUDIT_AREA_SPECS,
    AuditAreaSpec,
    get_area_spec,
    infer_exposure_etb,
    normalize_audit_area,
    normalize_follow_up_status,
    parse_numeric_amount,
)

# Palette (Oxford Navy / Audit Gold / Compliance Emerald / Risk accents)
NAVY_HEX = "0F2744"
NAVY_MID_HEX = "1B365D"
GOLD_HEX = "B4832C"
SLATE_BG_HEX = "F1F5F9"
ALT_ROW_HEX = "F8FAFC"
BORDER_HEX = "CBD5E1"
WHITE_HEX = "FFFFFF"

HIGH_BG_HEX = "FEE2E2"
HIGH_FG_HEX = "991B1B"
MED_BG_HEX = "FEF3C7"
MED_FG_HEX = "92400E"
LOW_BG_HEX = "DCFCE7"
LOW_FG_HEX = "166534"
RECT_BG_HEX = "D1FAE5"
RECT_FG_HEX = "065F46"
UNRECT_BG_HEX = "FFE4E6"
UNRECT_FG_HEX = "9F1239"

NAVY_RGB = RGBColor(0x0F, 0x27, 0x44)
GOLD_RGB = RGBColor(0xB4, 0x83, 0x2C)
MUTED_RGB = RGBColor(0x47, 0x55, 0x69)
HIGH_RGB = RGBColor(0x99, 0x1B, 0x1B)
MED_RGB = RGBColor(0x92, 0x40, 0x0E)
LOW_RGB = RGBColor(0x16, 0x65, 0x34)


@dataclass
class StructuredFinding:
    finding_id: str
    audit_area: str
    area_spec: AuditAreaSpec
    title: str
    severity: str  # High | Medium | Low
    control_gap: str
    condition: str
    criteria: str
    root_cause: str
    potential_impact: str
    exposure_etb: float
    recommendation: str
    mgmt_response: str
    action_owner: str
    target_due_date: date
    status: str  # Rectified | Unrectified
    verification_evidence: str = ""
    annex_rows: list[list[Any]] = field(default_factory=list)


def _extract_sev(raw: str) -> str:
    m = re.match(r"^(High|Medium|Low)\b", str(raw or "").strip(), re.IGNORECASE)
    return m.group(1).capitalize() if m else "Medium"


def _parse_date_value(raw: Any, fallback_days: int = 21) -> date:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    txt = str(raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(txt[:16], fmt).date()
        except Exception:
            pass
    now = datetime.now(timezone.utc).date()
    from datetime import timedelta
    return now + timedelta(days=fallback_days)


def _first_line_title(condition: str, area_name: str) -> str:
    txt = " ".join(str(condition or "").split()).strip()
    if not txt:
        return re.sub(r"^\d+\.\s*", "", area_name)
    clause = re.split(r"[.;:\n]", txt)[0].strip()
    words = clause.split()
    return (" ".join(words[:9]) if len(words) > 9 else clause)[:90]


def _align_annex_rows_to_spec(
    fnd_id: str,
    spec: AuditAreaSpec,
    rep: AuditReport,
    finding_title: str,
    exposure_etb: float,
    status: str,
    today_str: str,
) -> list[list[Any]]:
    """Map AuditReport.annex_rows cleanly into the canonical 9-column Annex schema for `spec`."""
    target_cols = spec.annex_columns  # 9 columns: Finding ID, ..., Specific Exception / Control Breach, Status
    src_cols = [c.strip().lower() for c in (rep.annex_columns or [])]
    src_rows = rep.annex_rows or []

    if not src_rows:
        row = [""] * len(target_cols)
        row[0] = fnd_id
        row[1] = today_str
        for ci, cname in enumerate(target_cols):
            cl = cname.lower()
            if ci in (0, 1):
                continue
            if any(k in cl for k in ("variance", "excess", "leakage", "exposure", "amount")) and exposure_etb > 0:
                row[ci] = round(exposure_etb, 2)
                break
        row[-2] = finding_title
        row[-1] = status
        return [row]

    mapped_rows: list[list[Any]] = []
    # If LLM already output the 8 domain columns (without Finding ID) or all 9 columns (with Finding ID)
    has_fnd_id = bool(src_cols and "finding" in src_cols[0] and "id" in src_cols[0])
    if len(src_cols) == len(target_cols) and has_fnd_id:
        for r in src_rows:
            vals = list(r[: len(target_cols)])
            while len(vals) < len(target_cols):
                vals.append("")
            vals[0] = fnd_id
            if not str(vals[-1]).strip():
                vals[-1] = status
            mapped_rows.append(_coerce_annex_row_types(target_cols, vals))
        return mapped_rows

    if len(src_cols) == len(target_cols) - 1 and not has_fnd_id:
        for r in src_rows:
            vals = [fnd_id, *r[: len(target_cols) - 1]]
            while len(vals) < len(target_cols):
                vals.append("")
            if not str(vals[-1]).strip():
                vals[-1] = status
            mapped_rows.append(_coerce_annex_row_types(target_cols, vals))
        return mapped_rows

    # Semantic fuzzy column alignment for generic/legacy annex tables
    for r in src_rows:
        row_map = {src_cols[i]: (r[i] if i < len(r) else "") for i in range(len(src_cols))}
        out = [""] * len(target_cols)
        out[0] = fnd_id
        for ti, tname in enumerate(target_cols[1:], start=1):
            tl = tname.lower()
            matched = ""
            if tl == "status":
                matched = row_map.get("follow-up status") or row_map.get("status") or status
                matched = normalize_follow_up_status(str(matched), str(matched))
            elif "specific exception" in tl:
                matched = (
                    row_map.get("specific exception / control breach")
                    or row_map.get("remarks")
                    or row_map.get("exception")
                    or finding_title
                )
            else:
                for sc, sv in row_map.items():
                    if not sv:
                        continue
                    if sc == tl or any(tok in sc and tok in tl for tok in (
                        "date", "branch", "gl", "account", "amount", "limit", "actual",
                        "excess", "variance", "leakage", "aging", "days", "serial",
                        "ref", "voucher", "custodian", "teller", "borrower", "customer",
                        "atm", "channel", "instrument", "currency", "user", "system",
                    )):
                        matched = sv
                        break
            out[ti] = matched
        if not str(out[-2]).strip():
            out[-2] = finding_title
        if not str(out[-1]).strip():
            out[-1] = status
        mapped_rows.append(_coerce_annex_row_types(target_cols, out))

    return mapped_rows


def _coerce_annex_row_types(cols: Sequence[str], row: list[Any]) -> list[Any]:
    out = list(row)
    for idx, cname in enumerate(cols):
        if idx >= len(out):
            continue
        cl = cname.lower()
        val = out[idx]
        if isinstance(val, (int, float)):
            continue
        sval = str(val or "").strip()
        if any(k in cl for k in ("(etb)", "qty", "days", "aging")):
            if sval and re.fullmatch(r"[+-]?[0-9,]+(?:\.[0-9]+)?", sval.replace("ETB", "").replace("Birr", "").strip()):
                num = parse_numeric_amount(sval)
                out[idx] = int(num) if num.is_integer() else round(num, 2)
    return out


def reports_to_structured_findings(
    report_or_reports: AuditReport | Sequence[AuditReport],
) -> list[StructuredFinding]:
    """Convert one or more AuditReport objects into structured 11-Area findings."""
    reports = [report_or_reports] if isinstance(report_or_reports, AuditReport) else list(report_or_reports)
    if not reports:
        raise ValueError("At least one AuditReport is required.")

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    structured: list[StructuredFinding] = []
    for idx, rep in enumerate(reports, start=1):
        fnd_id = f"FND-{idx:03d}"
        hint = f"{rep.condition}\n{rep.criteria}\n{rep.annex_title}"
        spec = get_area_spec(rep.audit_area, text_hint=hint)
        sev = _extract_sev(rep.risk_severity)
        status = normalize_follow_up_status(rep.follow_up_status, text_hint=rep.condition)
        title = (rep.finding_title or "").strip() or _first_line_title(rep.condition, spec.name)
        exposure = (
            float(rep.exposure_etb)
            if rep.exposure_etb and float(rep.exposure_etb) > 0
            else infer_exposure_etb(0, text_hint=f"{rep.condition}\n{rep.potential_impact}", annex_columns=rep.annex_columns, annex_rows=rep.annex_rows)
        )
        fallback_days = 7 if sev == "High" else (30 if sev == "Low" else 21)
        due = _parse_date_value(rep.target_due_date, fallback_days=fallback_days)
        owner = (rep.action_owner or "").strip() or "Branch / Department Manager"
        mgmt_resp = (rep.mgmt_response or "").strip() or (
            "Remediated and verified during audit." if status == "Rectified" else "Pending management response & remediation."
        )
        annex_rows = _align_annex_rows_to_spec(fnd_id, spec, rep, title, exposure, status, today_str)

        structured.append(
            StructuredFinding(
                finding_id=fnd_id,
                audit_area=spec.name,
                area_spec=spec,
                title=title,
                severity=sev,
                control_gap=rep.control_gap,
                condition=rep.condition,
                criteria=rep.criteria,
                root_cause=rep.root_cause,
                potential_impact=rep.potential_impact,
                exposure_etb=exposure,
                recommendation=rep.recommendation,
                mgmt_response=mgmt_resp,
                action_owner=owner,
                target_due_date=due,
                status=status,
                verification_evidence=rep.verification_evidence,
                annex_rows=annex_rows,
            )
        )

    # Sort deterministically by Audit Area index, then High -> Medium -> Low, then ID
    sev_rank = {"High": 0, "Medium": 1, "Low": 2}
    structured.sort(key=lambda f: (f.area_spec.index, sev_rank.get(f.severity, 1), f.finding_id))
    return structured


def compute_overall_rating(findings: Sequence[StructuredFinding]) -> str:
    if not findings:
        return "SATISFACTORY"
    high_unrect = sum(1 for f in findings if f.severity == "High" and f.status != "Rectified")
    total_high = sum(1 for f in findings if f.severity == "High")
    rect_pct = sum(1 for f in findings if f.status == "Rectified") / max(1, len(findings))
    if high_unrect >= 4 or (total_high >= 5 and rect_pct < 0.35):
        return "UNSATISFACTORY"
    if high_unrect >= 1 or rect_pct < 0.75:
        return "NEEDS IMPROVEMENT"
    return "SATISFACTORY"


# ---------------------------------------------------------------------------
# 14-SHEET MASTER AUDIT FINDINGS & ANNEXES WORKBOOK (.xlsx)
# ---------------------------------------------------------------------------

def export_master_audit_xlsx(
    report_or_reports: AuditReport | Sequence[AuditReport] | Sequence[StructuredFinding],
    auditor_label: str = "Internal Auditor",
    wp_ref: str = "IA-WP",
    metadata: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Generate the exact 14-sheet Master Audit Findings & Annexes Workbook (.xlsx)."""
    items = list(report_or_reports) if not isinstance(report_or_reports, AuditReport) else [report_or_reports]
    if items and isinstance(items[0], StructuredFinding):
        findings: list[StructuredFinding] = items  # type: ignore[assignment]
    else:
        findings = reports_to_structured_findings(items)  # type: ignore[arg-type]

    meta = metadata or {}
    now = datetime.now(timezone.utc)
    bank_name = meta.get("bank_name") or "Commercial Bank — Internal Audit Department"
    entity_name = meta.get("entity_name") or "Branch & Head Office Operations"
    audit_period = meta.get("audit_period") or now.strftime("%B %Y")
    report_ref = meta.get("report_ref") or wp_ref
    rating = meta.get("overall_rating") or compute_overall_rating(findings)

    wb = Workbook()
    ws_exec = wb.active
    ws_exec.title = "01_Executive_Summary"
    ws_reg = wb.create_sheet("02_Master_Findings_Register")
    ws_map = wb.create_sheet("03_MAP_Follow_Up_Tracker")
    annex_sheets: dict[str, Any] = {}
    for spec in AUDIT_AREA_SPECS:
        annex_sheets[spec.annex_sheet] = wb.create_sheet(spec.annex_sheet)

    # Shared styles
    thin = Side(style="thin", color=BORDER_HEX)
    med_navy = Side(style="medium", color=NAVY_HEX)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill(start_color=NAVY_HEX, end_color=NAVY_HEX, fill_type="solid")
    sub_fill = PatternFill(start_color=NAVY_MID_HEX, end_color=NAVY_MID_HEX, fill_type="solid")
    gold_fill = PatternFill(start_color=GOLD_HEX, end_color=GOLD_HEX, fill_type="solid")
    slate_fill = PatternFill(start_color=SLATE_BG_HEX, end_color=SLATE_BG_HEX, fill_type="solid")
    alt_fill = PatternFill(start_color=ALT_ROW_HEX, end_color=ALT_ROW_HEX, fill_type="solid")

    hdr_font = Font(name="Calibri", size=10.5, bold=True, color=WHITE_HEX)
    title_font = Font(name="Calibri", size=15, bold=True, color=WHITE_HEX)
    sec_font = Font(name="Calibri", size=11.5, bold=True, color=NAVY_HEX)
    body_font = Font(name="Calibri", size=10, color="0F172A")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    link_font = Font(name="Calibri", size=10, bold=True, color="1D4ED8", underline="single")

    sev_fills = {
        "High": PatternFill(start_color=HIGH_BG_HEX, end_color=HIGH_BG_HEX, fill_type="solid"),
        "Medium": PatternFill(start_color=MED_BG_HEX, end_color=MED_BG_HEX, fill_type="solid"),
        "Low": PatternFill(start_color=LOW_BG_HEX, end_color=LOW_BG_HEX, fill_type="solid"),
    }
    sev_fonts = {
        "High": Font(name="Calibri", size=10, bold=True, color=HIGH_FG_HEX),
        "Medium": Font(name="Calibri", size=10, bold=True, color=MED_FG_HEX),
        "Low": Font(name="Calibri", size=10, bold=True, color=LOW_FG_HEX),
    }
    stat_fills = {
        "Rectified": PatternFill(start_color=RECT_BG_HEX, end_color=RECT_BG_HEX, fill_type="solid"),
        "Unrectified": PatternFill(start_color=UNRECT_BG_HEX, end_color=UNRECT_BG_HEX, fill_type="solid"),
    }
    stat_fonts = {
        "Rectified": Font(name="Calibri", size=10, bold=True, color=RECT_FG_HEX),
        "Unrectified": Font(name="Calibri", size=10, bold=True, color=UNRECT_FG_HEX),
    }

    # ------------------------------------------------------------------
    # First build Sheets 4–14 (Annexes) so we know exact row numbers for hyperlinks!
    # ------------------------------------------------------------------
    annex_first_row_by_fnd: dict[str, tuple[str, int]] = {}
    for spec in AUDIT_AREA_SPECS:
        ws_ax = annex_sheets[spec.annex_sheet]
        ws_ax.views.sheetView[0].showGridLines = True
        ws_ax.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)
        tcell = ws_ax.cell(row=1, column=1, value=spec.annex_title)
        tcell.fill = hdr_fill
        tcell.font = Font(name="Calibri", size=12, bold=True, color=WHITE_HEX)
        tcell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws_ax.row_dimensions[1].height = 28

        back_exec = ws_ax.cell(row=2, column=1, value="← Back to Summary")
        back_exec.hyperlink = "#'01_Executive_Summary'!A1"
        back_exec.font = link_font
        back_reg = ws_ax.cell(row=2, column=3, value="← Back to Master Register")
        back_reg.hyperlink = "#'02_Master_Findings_Register'!A4"
        back_reg.font = link_font
        ws_ax.row_dimensions[2].height = 20

        for ci, col_name in enumerate(spec.annex_columns, start=1):
            c = ws_ax.cell(row=4, column=ci, value=col_name)
            c.fill = gold_fill if ci == 1 else sub_fill
            c.font = hdr_font
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = border
        ws_ax.row_dimensions[4].height = 26
        ws_ax.freeze_panes = "B5"

        area_rows: list[list[Any]] = []
        for f in findings:
            if f.area_spec.annex_sheet == spec.annex_sheet:
                for r in f.annex_rows:
                    area_rows.append(r)

        cur_row = 5
        if not area_rows:
            ws_ax.merge_cells(start_row=5, start_column=1, end_row=5, end_column=9)
            empty_c = ws_ax.cell(row=5, column=1, value="No exceptions noted for this audit area in the current engagement.")
            empty_c.font = Font(name="Calibri", size=10, italic=True, color="64748B")
            empty_c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            ws_ax.row_dimensions[5].height = 22
        else:
            for idx_r, r_vals in enumerate(area_rows):
                fnd_id_val = str(r_vals[0])
                if fnd_id_val and fnd_id_val not in annex_first_row_by_fnd:
                    annex_first_row_by_fnd[fnd_id_val] = (spec.annex_sheet, cur_row)
                for ci in range(1, 10):
                    val = r_vals[ci - 1] if ci - 1 < len(r_vals) else ""
                    c = ws_ax.cell(row=cur_row, column=ci, value=val)
                    c.font = bold_font if ci == 1 else body_font
                    c.border = border
                    if idx_r % 2 == 1:
                        c.fill = alt_fill
                    col_hdr = spec.annex_columns[ci - 1].lower()
                    if "(etb)" in col_hdr and isinstance(val, (int, float)):
                        c.number_format = "#,##0"
                        c.alignment = Alignment(horizontal="right", vertical="top")
                    elif ci == 9:
                        st_norm = normalize_follow_up_status(str(val))
                        c.value = st_norm
                        c.fill = stat_fills.get(st_norm, stat_fills["Unrectified"])
                        c.font = stat_fonts.get(st_norm, stat_fonts["Unrectified"])
                        c.alignment = Alignment(horizontal="center", vertical="top")
                    else:
                        c.alignment = Alignment(vertical="top", wrap_text=True)
                ws_ax.row_dimensions[cur_row].height = 28
                cur_row += 1
            ws_ax.auto_filter.ref = f"A4:I{cur_row - 1}"

        widths = [13, 16, 22, 24, 22, 18, 16, 44, 15]
        for ci, w in enumerate(widths, start=1):
            ws_ax.column_dimensions[get_column_letter(ci)].width = w
        ws_ax.page_setup.orientation = ws_ax.ORIENTATION_LANDSCAPE
        ws_ax.page_setup.fitToWidth = 1
        ws_ax.page_setup.fitToHeight = 0
        ws_ax.sheet_properties.pageSetUpPr.fitToPage = True

    # ------------------------------------------------------------------
    # Sheet 2: 02_Master_Audit_Findings_Register
    # ------------------------------------------------------------------
    ws_reg.views.sheetView[0].showGridLines = True
    ws_reg.merge_cells("A1:P1")
    reg_title = ws_reg["A1"]
    reg_title.value = f"{bank_name.upper()} — MASTER AUDIT FINDINGS REGISTER ({report_ref})"
    reg_title.fill = hdr_fill
    reg_title.font = title_font
    reg_title.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_reg.row_dimensions[1].height = 30

    reg_back = ws_reg.cell(row=2, column=1, value="← Back to Summary")
    reg_back.hyperlink = "#'01_Executive_Summary'!A1"
    reg_back.font = link_font
    ws_reg.cell(row=2, column=2, value=f"Entity: {entity_name} | Period: {audit_period} | Auditor: {auditor_label}").font = Font(
        name="Calibri", size=9.5, italic=True, color="475569"
    )
    ws_reg.row_dimensions[2].height = 20

    reg_headers = [
        "Finding ID",
        "Audit Area",
        "Finding Title",
        "Risk Rating",
        "Control Gap Type",
        "Condition (What Was Found)",
        "Criteria (Policy / NBE Directive)",
        "Root Cause",
        "Potential Impact",
        "Financial Exposure (ETB)",
        "Recommendation",
        "Management Response",
        "Action Owner",
        "Target Due Date",
        "Follow-Up Status",
        "Annex Link",
    ]
    for ci, h in enumerate(reg_headers, start=1):
        c = ws_reg.cell(row=4, column=ci, value=h)
        c.fill = sub_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws_reg.row_dimensions[4].height = 30
    ws_reg.freeze_panes = "D5"

    reg_row_by_fnd: dict[str, int] = {}
    cur_reg_row = 5
    for idx_f, f in enumerate(findings):
        reg_row_by_fnd[f.finding_id] = cur_reg_row
        row_vals = [
            f.finding_id,
            f.audit_area,
            f.title,
            f.severity,
            f.control_gap,
            f.condition,
            f.criteria,
            f.root_cause,
            f.potential_impact,
            round(f.exposure_etb, 2) if f.exposure_etb > 0 else 0,
            f.recommendation,
            f.mgmt_response,
            f.action_owner,
            f.target_due_date,
            f.status,
            "Go to Annex →",
        ]
        max_lines = 4
        for ci, val in enumerate(row_vals, start=1):
            c = ws_reg.cell(row=cur_reg_row, column=ci, value=val)
            c.font = bold_font if ci in (1, 3) else body_font
            c.border = border
            if idx_f % 2 == 1:
                c.fill = alt_fill
            if ci == 4:
                c.fill = sev_fills.get(f.severity, sev_fills["Medium"])
                c.font = sev_fonts.get(f.severity, sev_fonts["Medium"])
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 10:
                c.number_format = "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="top")
            elif ci == 14:
                c.number_format = "yyyy-mm-dd"
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 15:
                c.fill = stat_fills.get(f.status, stat_fills["Unrectified"])
                c.font = stat_fonts.get(f.status, stat_fonts["Unrectified"])
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 16:
                target_sheet, target_row = annex_first_row_by_fnd.get(f.finding_id, (f.area_spec.annex_sheet, 5))
                c.hyperlink = f"#'{target_sheet}'!A{target_row}"
                c.font = link_font
                c.alignment = Alignment(horizontal="center", vertical="top")
            else:
                c.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(val, str):
                    est = val.count("\n") + max(1, len(val) // 38)
                    max_lines = max(max_lines, est)

        ws_reg.row_dimensions[cur_reg_row].height = min(220, max(54, max_lines * 14))
        cur_reg_row += 1

    last_reg_row = max(5, cur_reg_row - 1)
    ws_reg.auto_filter.ref = f"A4:P{last_reg_row}"
    reg_widths = [12, 30, 30, 12, 24, 42, 42, 34, 34, 18, 42, 32, 24, 14, 14, 15]
    for ci, w in enumerate(reg_widths, start=1):
        ws_reg.column_dimensions[get_column_letter(ci)].width = w
    ws_reg.page_setup.orientation = ws_reg.ORIENTATION_LANDSCAPE
    ws_reg.page_setup.fitToWidth = 1
    ws_reg.page_setup.fitToHeight = 0
    ws_reg.sheet_properties.pageSetUpPr.fitToPage = True

    # ------------------------------------------------------------------
    # Sheet 3: 03_MAP_Follow_Up_Tracker (Formula cross-linked to Sheet 2)
    # ------------------------------------------------------------------
    ws_map.views.sheetView[0].showGridLines = True
    ws_map.merge_cells("A1:J1")
    map_title = ws_map["A1"]
    map_title.value = f"{bank_name.upper()} — MANAGEMENT ACTION PLAN (MAP) FOLLOW-UP TRACKER"
    map_title.fill = hdr_fill
    map_title.font = title_font
    map_title.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_map.row_dimensions[1].height = 30

    map_back = ws_map.cell(row=2, column=1, value="← Back to Summary")
    map_back.hyperlink = "#'01_Executive_Summary'!A1"
    map_back.font = link_font
    ws_map.row_dimensions[2].height = 20

    map_headers = [
        "Finding ID",
        "Audit Area",
        "Finding Summary",
        "Risk Rating",
        "Recommendation",
        "Management Action Plan",
        "Responsible Owner",
        "Target Due Date",
        "Status",
        "Days Overdue",
    ]
    for ci, h in enumerate(map_headers, start=1):
        c = ws_map.cell(row=4, column=ci, value=h)
        c.fill = sub_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws_map.row_dimensions[4].height = 28
    ws_map.freeze_panes = "D5"

    for idx_f, f in enumerate(findings):
        mr = 5 + idx_f
        rr = reg_row_by_fnd[f.finding_id]
        reg_ref = "'02_Master_Findings_Register'"
        formulas = [
            f"={reg_ref}!A{rr}",
            f"={reg_ref}!B{rr}",
            f"={reg_ref}!C{rr}",
            f"={reg_ref}!D{rr}",
            f"={reg_ref}!K{rr}",
            f"={reg_ref}!L{rr}",
            f"={reg_ref}!M{rr}",
            f"={reg_ref}!N{rr}",
            f"={reg_ref}!O{rr}",
            f'=IF(I{mr}="Rectified",0,MAX(0,TODAY()-H{mr}))',
        ]
        for ci, formula in enumerate(formulas, start=1):
            c = ws_map.cell(row=mr, column=ci, value=formula)
            c.font = bold_font if ci in (1, 10) else body_font
            c.border = border
            if idx_f % 2 == 1:
                c.fill = alt_fill
            if ci == 4:
                c.fill = sev_fills.get(f.severity, sev_fills["Medium"])
                c.font = sev_fonts.get(f.severity, sev_fonts["Medium"])
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 8:
                c.number_format = "yyyy-mm-dd"
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 9:
                c.fill = stat_fills.get(f.status, stat_fills["Unrectified"])
                c.font = stat_fonts.get(f.status, stat_fonts["Unrectified"])
                c.alignment = Alignment(horizontal="center", vertical="top")
            elif ci == 10:
                c.number_format = "0"
                c.alignment = Alignment(horizontal="center", vertical="top")
            else:
                c.alignment = Alignment(vertical="top", wrap_text=True)
        ws_map.row_dimensions[mr].height = 46

    ws_map.auto_filter.ref = f"A4:J{4 + len(findings)}"
    map_widths = [12, 28, 30, 12, 42, 34, 24, 14, 14, 14]
    for ci, w in enumerate(map_widths, start=1):
        ws_map.column_dimensions[get_column_letter(ci)].width = w
    ws_map.page_setup.orientation = ws_map.ORIENTATION_LANDSCAPE
    ws_map.page_setup.fitToWidth = 1
    ws_map.page_setup.fitToHeight = 0
    ws_map.sheet_properties.pageSetUpPr.fitToPage = True

    # ------------------------------------------------------------------
    # Sheet 1: 01_Executive_Summary (Live COUNTIFS/SUMIFS + Embedded Chart)
    # ------------------------------------------------------------------
    ws_exec.views.sheetView[0].showGridLines = True
    ws_exec.merge_cells("A1:J1")
    ex_title = ws_exec["A1"]
    ex_title.value = f"{bank_name.upper()} — INTERNAL AUDIT EXECUTIVE SUMMARY"
    ex_title.fill = hdr_fill
    ex_title.font = title_font
    ex_title.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws_exec.row_dimensions[1].height = 34

    # Metadata block (rows 3-5)
    meta_pairs = [
        (3, "Audited Entity:", entity_name, "Audit Period:", audit_period),
        (4, "Lead Auditor:", auditor_label, "Report Ref / Date:", f"{report_ref} | {now.strftime('%Y-%m-%d')}"),
        (5, "Overall Audit Rating:", rating, "Master Register:", "Open Master Register →"),
    ]
    for r_no, l1, v1, l2, v2 in meta_pairs:
        c_l1 = ws_exec.cell(row=r_no, column=1, value=l1)
        c_l1.font = bold_font
        c_l1.fill = slate_fill
        c_l1.border = border
        ws_exec.merge_cells(start_row=r_no, start_column=2, end_row=r_no, end_column=4)
        c_v1 = ws_exec.cell(row=r_no, column=2, value=v1)
        c_v1.font = Font(name="Calibri", size=10.5, bold=(r_no == 5), color=MED_FG_HEX if rating == "NEEDS IMPROVEMENT" else (HIGH_FG_HEX if rating == "UNSATISFACTORY" else LOW_FG_HEX) if r_no == 5 else "0F172A")
        if r_no == 5:
            c_v1.fill = MED_BG_HEX and PatternFill(start_color=MED_BG_HEX if rating == "NEEDS IMPROVEMENT" else (HIGH_BG_HEX if rating == "UNSATISFACTORY" else LOW_BG_HEX), end_color=MED_BG_HEX if rating == "NEEDS IMPROVEMENT" else (HIGH_BG_HEX if rating == "UNSATISFACTORY" else LOW_BG_HEX), fill_type="solid")
        for cc in range(2, 5):
            ws_exec.cell(row=r_no, column=cc).border = border

        c_l2 = ws_exec.cell(row=r_no, column=5, value=l2)
        c_l2.font = bold_font
        c_l2.fill = slate_fill
        c_l2.border = border
        ws_exec.merge_cells(start_row=r_no, start_column=6, end_row=r_no, end_column=10)
        c_v2 = ws_exec.cell(row=r_no, column=6, value=v2)
        if r_no == 5:
            c_v2.hyperlink = "#'02_Master_Findings_Register'!A4"
            c_v2.font = link_font
        else:
            c_v2.font = body_font
        for cc in range(6, 11):
            ws_exec.cell(row=r_no, column=cc).border = border
        ws_exec.row_dimensions[r_no].height = 22

    # KPI Dashboard Row (rows 7-8)
    reg_range_id = f"'02_Master_Findings_Register'!$A$5:$A${last_reg_row}"
    reg_range_area = f"'02_Master_Findings_Register'!$B$5:$B${last_reg_row}"
    reg_range_sev = f"'02_Master_Findings_Register'!$D$5:$D${last_reg_row}"
    reg_range_exp = f"'02_Master_Findings_Register'!$J$5:$J${last_reg_row}"
    reg_range_stat = f"'02_Master_Findings_Register'!$O$5:$O${last_reg_row}"

    kpi_cards = [
        ("Total Findings", f"=COUNTA({reg_range_id})", "0", NAVY_HEX, WHITE_HEX),
        ("High Risk", f'=COUNTIF({reg_range_sev},"High")', "0", HIGH_BG_HEX, HIGH_FG_HEX),
        ("Medium Risk", f'=COUNTIF({reg_range_sev},"Medium")', "0", MED_BG_HEX, MED_FG_HEX),
        ("Low Risk", f'=COUNTIF({reg_range_sev},"Low")', "0", LOW_BG_HEX, LOW_FG_HEX),
        ("Unrectified", f'=COUNTIF({reg_range_stat},"Unrectified")', "0", UNRECT_BG_HEX, UNRECT_FG_HEX),
        ("Rectified", f'=COUNTIF({reg_range_stat},"Rectified")', "0", RECT_BG_HEX, RECT_FG_HEX),
        ("Rectification %", "=IF(A8=0,0,F8/A8)", "0.0%", SLATE_BG_HEX, NAVY_HEX),
        ("Total Exposure (ETB)", f"=SUM({reg_range_exp})", "#,##0", GOLD_HEX, WHITE_HEX),
    ]
    ws_exec.row_dimensions[7].height = 20
    ws_exec.row_dimensions[8].height = 28
    for ci, (k_label, k_formula, k_fmt, bg_hex, fg_hex) in enumerate(kpi_cards, start=1):
        lbl_c = ws_exec.cell(row=7, column=ci, value=k_label)
        lbl_c.font = Font(name="Calibri", size=9.5, bold=True, color=WHITE_HEX)
        lbl_c.fill = sub_fill
        lbl_c.alignment = Alignment(horizontal="center", vertical="center")
        lbl_c.border = border

        val_c = ws_exec.cell(row=8, column=ci, value=k_formula)
        val_c.font = Font(name="Calibri", size=13, bold=True, color=fg_hex)
        val_c.fill = PatternFill(start_color=bg_hex, end_color=bg_hex, fill_type="solid")
        val_c.alignment = Alignment(horizontal="center", vertical="center")
        val_c.number_format = k_fmt
        val_c.border = border

    # 11-Area Functional Summary Matrix (rows 10-22)
    ws_exec.cell(row=10, column=1, value="FUNCTIONAL AUDIT AREA SUMMARY MATRIX (LIVE FORMULAS)").font = sec_font
    ws_exec.row_dimensions[10].height = 22

    matrix_headers = [
        "Audit Area",
        "Total Findings",
        "High",
        "Medium",
        "Low",
        "Unrectified",
        "Rectified",
        "Rectification %",
        "Financial Exposure (ETB)",
        "Supporting Annex",
    ]
    for ci, h in enumerate(matrix_headers, start=1):
        c = ws_exec.cell(row=11, column=ci, value=h)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border
    ws_exec.row_dimensions[11].height = 26

    for idx_a, spec in enumerate(AUDIT_AREA_SPECS):
        r = 12 + idx_a
        row_formulas = [
            spec.name,
            f"=COUNTIF({reg_range_area},A{r})",
            f'=COUNTIFS({reg_range_area},A{r},{reg_range_sev},"High")',
            f'=COUNTIFS({reg_range_area},A{r},{reg_range_sev},"Medium")',
            f'=COUNTIFS({reg_range_area},A{r},{reg_range_sev},"Low")',
            f'=COUNTIFS({reg_range_area},A{r},{reg_range_stat},"Unrectified")',
            f'=COUNTIFS({reg_range_area},A{r},{reg_range_stat},"Rectified")',
            f"=IF(B{r}=0,1,G{r}/B{r})",
            f"=SUMIFS({reg_range_exp},{reg_range_area},A{r})",
            f"Annex {spec.annex_num} →",
        ]
        for ci, val in enumerate(row_formulas, start=1):
            c = ws_exec.cell(row=r, column=ci, value=val)
            c.border = border
            if idx_a % 2 == 1:
                c.fill = alt_fill
            if ci == 1:
                c.font = bold_font
                c.alignment = Alignment(horizontal="left", vertical="center")
            elif ci == 8:
                c.font = body_font
                c.number_format = "0.0%"
                c.alignment = Alignment(horizontal="center", vertical="center")
            elif ci == 9:
                c.font = body_font
                c.number_format = "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="center")
            elif ci == 10:
                c.hyperlink = f"#'{spec.annex_sheet}'!A1"
                c.font = link_font
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.font = body_font
                c.number_format = "0"
                c.alignment = Alignment(horizontal="center", vertical="center")
        ws_exec.row_dimensions[r].height = 22

    # Total Row (row 23)
    tot_r = 12 + len(AUDIT_AREA_SPECS)  # 23
    tot_vals = [
        "TOTAL / OVERALL",
        f"=SUM(B12:B{tot_r - 1})",
        f"=SUM(C12:C{tot_r - 1})",
        f"=SUM(D12:D{tot_r - 1})",
        f"=SUM(E12:E{tot_r - 1})",
        f"=SUM(F12:F{tot_r - 1})",
        f"=SUM(G12:G{tot_r - 1})",
        f"=IF(B{tot_r}=0,0,G{tot_r}/B{tot_r})",
        f"=SUM(I12:I{tot_r - 1})",
        "All 11 Annexes",
    ]
    top_bottom = Border(left=thin, right=thin, top=med_navy, bottom=med_navy)
    for ci, val in enumerate(tot_vals, start=1):
        c = ws_exec.cell(row=tot_r, column=ci, value=val)
        c.fill = slate_fill
        c.font = Font(name="Calibri", size=10.5, bold=True, color=NAVY_HEX)
        c.border = top_bottom
        if ci == 1:
            c.alignment = Alignment(horizontal="left", vertical="center")
        elif ci == 8:
            c.number_format = "0.0%"
            c.alignment = Alignment(horizontal="center", vertical="center")
        elif ci == 9:
            c.number_format = "#,##0"
            c.alignment = Alignment(horizontal="right", vertical="center")
        else:
            c.alignment = Alignment(horizontal="center", vertical="center")
    ws_exec.row_dimensions[tot_r].height = 24

    # Embedded Bar Chart below matrix (rows 25+)
    chart = BarChart()
    chart.type = "bar"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = "Findings by Audit Area & Risk Rating"
    chart.y_axis.title = "Audit Area"
    chart.x_axis.title = "Findings Count"
    chart.height = 11
    chart.width = 22
    data_ref = Reference(ws_exec, min_col=3, min_row=11, max_col=5, max_row=tot_r - 1)
    cats_ref = Reference(ws_exec, min_col=1, min_row=12, max_row=tot_r - 1)
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats_ref)
    if len(chart.series) >= 3:
        chart.series[0].graphicalProperties.solidFill = "DC2626"
        chart.series[1].graphicalProperties.solidFill = "D97706"
        chart.series[2].graphicalProperties.solidFill = "16A34A"
    ws_exec.add_chart(chart, "A25")

    exec_widths = [42, 15, 12, 12, 12, 14, 13, 15, 22, 18]
    for ci, w in enumerate(exec_widths, start=1):
        ws_exec.column_dimensions[get_column_letter(ci)].width = w
    ws_exec.page_setup.orientation = ws_exec.ORIENTATION_LANDSCAPE
    ws_exec.page_setup.fitToWidth = 1
    ws_exec.page_setup.fitToHeight = 1
    ws_exec.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    is_batch = len(findings) > 1
    filename = f"{wp_ref}_Master_Audit_Report_{len(findings)}_Findings.xlsx" if is_batch else f"{wp_ref}_Master_Audit_Report.xlsx"
    return buf.getvalue(), filename


# ---------------------------------------------------------------------------
# EXCEL -> PARSED STRUCTURED PAYLOAD (for /api/xlsx-to-report)
# ---------------------------------------------------------------------------

def parse_master_audit_xlsx(xlsx_bytes: bytes) -> tuple[list[StructuredFinding], dict[str, str]]:
    """Parse an uploaded or edited 14-sheet Master Audit .xlsx back into StructuredFinding + metadata."""
    wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    metadata: dict[str, str] = {}

    if "01_Executive_Summary" in wb.sheetnames:
        ws_ex = wb["01_Executive_Summary"]
        # Read metadata pairs cleanly (skip any formula strings)
        for r in range(2, 7):
            for col_lbl, col_val in ((1, 2), (5, 6)):
                lbl = str(ws_ex.cell(row=r, column=col_lbl).value or "").lower()
                val = ws_ex.cell(row=r, column=col_val).value
                if val is None or str(val).startswith("="):
                    continue
                sval = str(val).strip()
                if "entity" in lbl:
                    metadata["entity_name"] = sval
                elif "period" in lbl:
                    metadata["audit_period"] = sval
                elif "auditor" in lbl:
                    metadata["auditor_label"] = sval
                elif "rating" in lbl:
                    metadata["overall_rating"] = sval

    # Collect Annex rows per Finding ID across all Annex sheets
    annex_by_fnd: dict[str, list[list[Any]]] = {}
    for sname in wb.sheetnames:
        if "annex" not in sname.lower():
            continue
        ws_ax = wb[sname]
        # Locate header row containing "Finding ID"
        hdr_row = None
        for r in range(1, min(10, ws_ax.max_row + 1)):
            v0 = str(ws_ax.cell(row=r, column=1).value or "").strip().lower()
            if "finding" in v0 and "id" in v0:
                hdr_row = r
                break
        if hdr_row is None:
            continue
        for r in range(hdr_row + 1, ws_ax.max_row + 1):
            vals = [ws_ax.cell(row=r, column=c).value for c in range(1, 10)]
            fid = str(vals[0] or "").strip()
            if not fid or not fid.upper().startswith("FND"):
                continue
            cleaned = [("" if v is None else v) for v in vals]
            annex_by_fnd.setdefault(fid, []).append(cleaned)

    # Parse Master Register Sheet
    reg_sheet_name = (
        "02_Master_Findings_Register"
        if "02_Master_Findings_Register" in wb.sheetnames
        else (
            "02_Master_Audit_Findings_Register"
            if "02_Master_Audit_Findings_Register" in wb.sheetnames
            else next((s for s in wb.sheetnames if "register" in s.lower()), None)
        )
    )
    if not reg_sheet_name:
        raise ValueError("Workbook is missing the '02_Master_Audit_Findings_Register' sheet.")

    ws_reg = wb[reg_sheet_name]
    hdr_row = None
    col_map: dict[str, int] = {}
    for r in range(1, min(10, ws_reg.max_row + 1)):
        row_txts = [str(ws_reg.cell(row=r, column=c).value or "").strip() for c in range(1, ws_reg.max_column + 1)]
        if any("finding id" in t.lower() for t in row_txts):
            hdr_row = r
            for ci, txt in enumerate(row_txts, start=1):
                if txt:
                    col_map[txt.lower()] = ci
            break
    if hdr_row is None:
        raise ValueError("Could not locate 'Finding ID' header row in Master Register sheet.")

    def _get(r_idx: int, *prefixes: str) -> Any:
        for pref in prefixes:
            for k, ci in col_map.items():
                if pref in k:
                    return ws_reg.cell(row=r_idx, column=ci).value
        return None

    findings: list[StructuredFinding] = []
    for r in range(hdr_row + 1, ws_reg.max_row + 1):
        fid = str(_get(r, "finding id") or "").strip()
        if not fid or not re.match(r"^FND[-_]?\d+", fid, re.IGNORECASE):
            continue
        raw_area = str(_get(r, "audit area") or "").strip()
        title = str(_get(r, "finding title", "title") or "").strip()
        cond = str(_get(r, "condition") or "").strip()
        crit = str(_get(r, "criteria") or "").strip()
        spec = get_area_spec(raw_area, text_hint=f"{title}\n{cond}\n{crit}")
        sev = _extract_sev(str(_get(r, "risk rating", "severity") or "Medium"))
        cgap = str(_get(r, "control gap") or "Operating Effectiveness Failure").strip()
        rcause = str(_get(r, "root cause") or "").strip()
        impact = str(_get(r, "potential impact", "impact") or "").strip()
        exposure = parse_numeric_amount(_get(r, "financial exposure", "exposure"))
        rec = str(_get(r, "recommendation") or "").strip()
        mresp = str(_get(r, "management response", "action plan") or "").strip()
        owner = str(_get(r, "action owner", "owner") or "Branch / Department Manager").strip()
        due = _parse_date_value(_get(r, "target due date", "due date"), fallback_days=21)
        status = normalize_follow_up_status(str(_get(r, "follow-up status", "status") or "Unrectified"), text_hint=mresp)

        rows = annex_by_fnd.get(fid, [])
        if not rows:
            # Synthesize minimal pointer row from register so annex link stays consistent
            rows = [[fid, "", "", "", "", exposure if exposure > 0 else "", "", title or cond[:80], status]]

        findings.append(
            StructuredFinding(
                finding_id=fid,
                audit_area=spec.name,
                area_spec=spec,
                title=title or _first_line_title(cond, spec.name),
                severity=sev,
                control_gap=cgap,
                condition=cond,
                criteria=crit,
                root_cause=rcause,
                potential_impact=impact,
                exposure_etb=exposure,
                recommendation=rec,
                mgmt_response=mresp,
                action_owner=owner,
                target_due_date=due,
                status=status,
                annex_rows=rows,
            )
        )

    if not findings:
        raise ValueError("No valid finding rows (FND-001, ...) were found in the Master Register sheet.")

    sev_rank = {"High": 0, "Medium": 1, "Low": 2}
    findings.sort(key=lambda f: (f.area_spec.index, sev_rank.get(f.severity, 1), f.finding_id))
    return findings, metadata


# ---------------------------------------------------------------------------
# FORMAL CONSOLIDATED MANAGEMENT AUDIT REPORT (.docx) — GIAS 2024
# ---------------------------------------------------------------------------

def _docx_shade(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _docx_margins(cell, top=80, bottom=80, left=110, right=110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tc_pr.append(mar)


def _docx_keep_row_together(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:cantSplit"))


def _docx_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))


def _docx_add_field(run, field_name: str) -> None:
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def _docx_section_banner(doc: Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bot = OxmlElement("w:bottom")
    bot.set(qn("w:val"), "single")
    bot.set(qn("w:sz"), "12")
    bot.set(qn("w:space"), "3")
    bot.set(qn("w:color"), GOLD_HEX)
    pBdr.append(bot)
    pPr.append(pBdr)
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(14)
    r.font.color.rgb = NAVY_RGB
    if subtitle:
        sub = doc.add_paragraph()
        sub.paragraph_format.space_after = Pt(6)
        sr = sub.add_run(subtitle)
        sr.italic = True
        sr.font.size = Pt(9.5)
        sr.font.color.rgb = MUTED_RGB


def export_management_report_docx(
    report_or_reports: AuditReport | Sequence[AuditReport] | Sequence[StructuredFinding],
    auditor_label: str = "Internal Auditor",
    wp_ref: str = "IA-RPT",
    metadata: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Generate the Formal Consolidated Management Audit Report (.docx) aligned with GIAS 2024."""
    items = list(report_or_reports) if not isinstance(report_or_reports, AuditReport) else [report_or_reports]
    if items and isinstance(items[0], StructuredFinding):
        findings: list[StructuredFinding] = items  # type: ignore[assignment]
    else:
        findings = reports_to_structured_findings(items)  # type: ignore[arg-type]

    meta = metadata or {}
    now = datetime.now(timezone.utc)
    bank_name = meta.get("bank_name") or "Commercial Bank — Internal Audit Department"
    entity_name = meta.get("entity_name") or "Head Office & Branch Operations"
    audit_period = meta.get("audit_period") or now.strftime("%B %Y")
    report_ref = meta.get("report_ref") or wp_ref
    lead_auditor = meta.get("auditor_label") or auditor_label
    rating = meta.get("overall_rating") or compute_overall_rating(findings)

    total = len(findings)
    high_cnt = sum(1 for f in findings if f.severity == "High")
    med_cnt = sum(1 for f in findings if f.severity == "Medium")
    low_cnt = sum(1 for f in findings if f.severity == "Low")
    unrect_cnt = sum(1 for f in findings if f.status == "Unrectified")
    rect_cnt = sum(1 for f in findings if f.status == "Rectified")
    rect_pct = (rect_cnt / total * 100.0) if total else 0.0
    total_exp = sum(f.exposure_etb for f in findings)
    high_unrect = [f for f in findings if f.severity == "High" and f.status == "Unrectified"]

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)

    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)
        section.different_first_page_header_footer = True

        hdr_p = section.header.paragraphs[0]
        hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hr = hdr_p.add_run(f"CONFIDENTIAL — INTERNAL AUDIT REPORT  |  {entity_name} ({report_ref})")
        hr.font.size = Pt(8.5)
        hr.font.color.rgb = MUTED_RGB

        ftr_p = section.footer.paragraphs[0]
        ftr_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        fr1 = ftr_p.add_run(f"{bank_name}   |   Page ")
        fr1.font.size = Pt(8.5)
        fr1.font.color.rgb = MUTED_RGB
        fr_pg = ftr_p.add_run()
        fr_pg.font.size = Pt(8.5)
        fr_pg.font.color.rgb = MUTED_RGB
        _docx_add_field(fr_pg, "PAGE")
        fr2 = ftr_p.add_run(" of ")
        fr2.font.size = Pt(8.5)
        fr2.font.color.rgb = MUTED_RGB
        fr_num = ftr_p.add_run()
        fr_num.font.size = Pt(8.5)
        fr_num.font.color.rgb = MUTED_RGB
        _docx_add_field(fr_num, "NUMPAGES")

    # ------------------------------------------------------------------
    # COVER / TITLE PAGE
    # ------------------------------------------------------------------
    cover_banner = doc.add_table(rows=1, cols=1)
    cover_banner.alignment = WD_TABLE_ALIGNMENT.CENTER
    cb_cell = cover_banner.rows[0].cells[0]
    _docx_shade(cb_cell, NAVY_HEX)
    _docx_margins(cb_cell, top=220, bottom=220, left=200, right=200)
    cp1 = cb_cell.paragraphs[0]
    cr1 = cp1.add_run(bank_name.upper())
    cr1.bold = True
    cr1.font.size = Pt(11)
    cr1.font.color.rgb = RGBColor(0xF5, 0xD0, 0x7A)
    cp2 = cb_cell.add_paragraph()
    cp2.paragraph_format.space_before = Pt(8)
    cr2 = cp2.add_run("FORMAL INTERNAL AUDIT REPORT\n& MANAGEMENT ACTION PLAN")
    cr2.bold = True
    cr2.font.size = Pt(22)
    cr2.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    cp3 = cb_cell.add_paragraph()
    cp3.paragraph_format.space_before = Pt(6)
    cr3 = cp3.add_run(f"Audited Entity: {entity_name}   |   Audit Period: {audit_period}")
    cr3.font.size = Pt(11)
    cr3.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)

    doc.add_paragraph().paragraph_format.space_after = Pt(10)

    # Overall Rating Callout Box
    rating_bg = HIGH_BG_HEX if rating == "UNSATISFACTORY" else (MED_BG_HEX if rating == "NEEDS IMPROVEMENT" else LOW_BG_HEX)
    rating_rgb = HIGH_RGB if rating == "UNSATISFACTORY" else (MED_RGB if rating == "NEEDS IMPROVEMENT" else LOW_RGB)
    rate_tbl = doc.add_table(rows=1, cols=2)
    rate_tbl.style = "Table Grid"
    rate_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    rc0, rc1 = rate_tbl.rows[0].cells
    _docx_shade(rc0, SLATE_BG_HEX)
    _docx_shade(rc1, rating_bg)
    _docx_margins(rc0, top=110, bottom=110, left=140, right=140)
    _docx_margins(rc1, top=110, bottom=110, left=140, right=140)
    rr0 = rc0.paragraphs[0].add_run("OVERALL CONTROL ENVIRONMENT RATING")
    rr0.bold = True
    rr0.font.size = Pt(11)
    rr0.font.color.rgb = NAVY_RGB
    rc1.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    rr1 = rc1.paragraphs[0].add_run(rating)
    rr1.bold = True
    rr1.font.size = Pt(13)
    rr1.font.color.rgb = rating_rgb

    doc.add_paragraph().paragraph_format.space_after = Pt(8)

    # Engagement Metadata Grid
    cov_meta = doc.add_table(rows=4, cols=2)
    cov_meta.style = "Table Grid"
    cov_meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_rows = [
        ("Report Reference:", report_ref),
        ("Lead Internal Auditor:", lead_auditor),
        ("Report Issue Date (UTC):", now.strftime("%Y-%m-%d")),
        ("Professional Framework:", "IIA Global Internal Audit Standards (GIAS 2024) & NBE Directives"),
        # ("Classification:", "Strictly Confidential — Audit Committee & Senior Management"),
    ]
    for idx_m, (mk, mv) in enumerate(meta_rows):
        c0, c1 = cov_meta.rows[idx_m].cells
        _docx_shade(c0, SLATE_BG_HEX)
        _docx_margins(c0, top=75, bottom=75, left=120, right=120)
        _docx_margins(c1, top=75, bottom=75, left=120, right=120)
        rk = c0.paragraphs[0].add_run(mk)
        rk.bold = True
        rk.font.color.rgb = NAVY_RGB
        c1.paragraphs[0].add_run(mv)

    p_conf = doc.add_paragraph()
    p_conf.paragraph_format.space_before = Pt(14)
    rc_note = p_conf.add_run(
        "STRICTLY CONFIDENTIAL: Prepared solely for the Audit Committee, Executive Management, and "
        "Internal Audit follow-up governance. Do not distribute externally without written CAE authorization."
    )
    rc_note.italic = True
    rc_note.font.size = Pt(9)
    rc_note.font.color.rgb = MUTED_RGB

    doc.add_page_break()

    # ------------------------------------------------------------------
    # SECTION 1: EXECUTIVE SUMMARY & KPI SCORECARD
    # ------------------------------------------------------------------
    _docx_section_banner(
        doc,
        "1. EXECUTIVE SUMMARY & CONTROL RATING",
        "High-level assurance assessment, quantitative exposure profile, and urgent high-risk escalations.",
    )
    exec_text = meta.get("executive_narrative") or (
        f"Internal Audit evaluated key banking operations across {entity_name} for {audit_period}. "
        f"A total of {total} control observations were raised ({high_cnt} High, {med_cnt} Medium, {low_cnt} Low), "
        f"with quantified financial/control exposure of ETB {total_exp:,.0f}. Currently {rect_cnt} finding(s) ({rect_pct:.1f}%) "
        f"have been rectified, while {unrect_cnt} remain unrectified (including {len(high_unrect)} High-risk observation(s)) "
        f"requiring urgent management remediation."
    )
    p_ex = doc.add_paragraph(exec_text)
    p_ex.paragraph_format.space_after = Pt(8)

    # The most severe band actually present, so the commentary never talks about an empty band.
    band_label = "High" if high_cnt else ("Medium" if med_cnt else ("Low" if low_cnt else "Medium"))
    band_raised = high_cnt if high_cnt else (med_cnt if med_cnt else low_cnt)
    band_unrect = sum(
        1 for f in findings if f.severity == band_label and f.status != "Rectified"
    )

    h_read = doc.add_paragraph()
    h_read.paragraph_format.space_before = Pt(10)
    h_read.paragraph_format.keep_with_next = True
    r_read = h_read.add_run("How to read this report")
    r_read.bold = True
    r_read.font.size = Pt(11.5)
    r_read.font.color.rgb = NAVY_RGB

    interpretation = [
        (
            f"The summary above is deliberately factual: {total} observation(s), the severity split, the "
            f"rectification rate and the quantified exposure. What matters is the combination. {band_unrect} "
            f"{band_label}-risk observation(s) remain unrectified out of {band_raised} raised, and those are the "
            "items that can convert into loss, a regulatory finding or a fraud in the next cycle if the action "
            "plan slips."
        ),
        (
            f"The rectification rate of {rect_pct:.1f}% measures findings closed against evidence, not "
            "management intent. A finding is only counted as rectified when the corrective action has been "
            "implemented and verified; an undertaking to act is reported as unrectified. A rate below 75% at "
            "report date normally means the action plan is under-resourced rather than that the findings were "
            "unimportant."
        ),
        (
            f"Quantified exposure of ETB {total_exp:,.0f} is the auditor's measure of the effect recorded in "
            "each finding: the amount at risk, misstated or unaccounted for as at the testing date. It is not a "
            "provision and it is not an estimate of expected loss; it is the number management must be able to "
            "explain when the finding is re-tested."
        ),
    ]
    for text in interpretation:
        para = doc.add_paragraph(text)
        para.paragraph_format.space_after = Pt(6)
        for run in para.runs:
            run.font.size = Pt(9.5)

    h_act = doc.add_paragraph()
    h_act.paragraph_format.space_before = Pt(8)
    h_act.paragraph_format.keep_with_next = True
    r_act = h_act.add_run("1.0 What management is asked to do")
    r_act.bold = True
    r_act.font.size = Pt(11.5)
    r_act.font.color.rgb = NAVY_RGB

    requested_actions: list[str] = []
    if high_unrect:
        requested_actions.append(
            f"Remediate or formally risk-accept the {len(high_unrect)} unrectified High-risk observation(s) "
            "listed in section 3, with a named owner and a completion date, before the next follow-up review."
        )
    if unrect_cnt:
        requested_actions.append(
            f"Provide evidence of implementation for the {unrect_cnt} open observation(s); an action is only "
            "closed when the evidence has been verified by Internal Audit."
        )
    if total_exp:
        requested_actions.append(
            f"Confirm the recovery, adjustment or write-off position for the ETB {total_exp:,.0f} of quantified "
            "exposure, so the amount is either recovered or reflected in the books."
        )
    if rect_pct < 75.0:
        requested_actions.append(
            "Agree a revised, resourced remediation timetable, because the current closure rate will not clear "
            "the register before the next audit cycle."
        )
    requested_actions.append(
        "Implement the control described in each recommendation at process level (a maker-checker, a "
        "reconciliation or a system control), so the finding cannot recur through staff turnover."
    )
    for index, action in enumerate(requested_actions, start=1):
        para = doc.add_paragraph(style="List Number")
        para.paragraph_format.space_after = Pt(3)
        run = para.add_run(action)
        run.font.size = Pt(9.5)

    # KPI Scorecard Table (2 rows x 4 cols)
    kpi_tbl = doc.add_table(rows=2, cols=4)
    kpi_tbl.style = "Table Grid"
    kpi_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    kpi_cells = [
        ("Total Findings", str(total), SLATE_BG_HEX, NAVY_RGB),
        ("High / Med / Low", f"{high_cnt} / {med_cnt} / {low_cnt}", HIGH_BG_HEX if high_cnt else SLATE_BG_HEX, HIGH_RGB if high_cnt else NAVY_RGB),
        ("Rectification Rate", f"{rect_pct:.1f}% ({rect_cnt}/{total})", RECT_BG_HEX if rect_pct >= 75 else MED_BG_HEX, LOW_RGB if rect_pct >= 75 else MED_RGB),
        ("Quantified Exposure", f"ETB {total_exp:,.0f}", SLATE_BG_HEX, NAVY_RGB),
    ]
    for ci, (kl, kv, bg, fg) in enumerate(kpi_cells):
        top_c = kpi_tbl.rows[0].cells[ci]
        bot_c = kpi_tbl.rows[1].cells[ci]
        _docx_shade(top_c, NAVY_HEX)
        _docx_shade(bot_c, bg)
        _docx_margins(top_c, top=70, bottom=70, left=80, right=80)
        _docx_margins(bot_c, top=90, bottom=90, left=80, right=80)
        top_c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        bot_c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        rt = top_c.paragraphs[0].add_run(kl)
        rt.bold = True
        rt.font.size = Pt(9.5)
        rt.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        rb = bot_c.paragraphs[0].add_run(kv)
        rb.bold = True
        rb.font.size = Pt(11.5)
        rb.font.color.rgb = fg

    # 1.1 Functional Area Summary Matrix
    h11 = doc.add_paragraph()
    h11.paragraph_format.space_before = Pt(10)
    h11.paragraph_format.keep_with_next = True
    r11 = h11.add_run("1.1 Functional Audit Area Summary Matrix")
    r11.bold = True
    r11.font.size = Pt(11.5)
    r11.font.color.rgb = NAVY_RGB

    active_specs = [sp for sp in AUDIT_AREA_SPECS if any(f.area_spec.index == sp.index for f in findings)]
    mat_tbl = doc.add_table(rows=len(active_specs) + 2, cols=8)
    mat_tbl.style = "Table Grid"
    mat_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    mat_hdrs = ["Audit Area", "Total", "High", "Med", "Low", "Unrect.", "Rect. %", "Exposure (ETB)"]
    _docx_repeat_header(mat_tbl.rows[0])
    _docx_keep_row_together(mat_tbl.rows[0])
    for ci, mh in enumerate(mat_hdrs):
        c = mat_tbl.rows[0].cells[ci]
        _docx_shade(c, NAVY_MID_HEX)
        _docx_margins(c, top=60, bottom=60, left=60, right=60)
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else WD_ALIGN_PARAGRAPH.CENTER
        run = c.paragraphs[0].add_run(mh)
        run.bold = True
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for idx_s, sp in enumerate(active_specs, start=1):
        af = [f for f in findings if f.area_spec.index == sp.index]
        a_tot = len(af)
        a_h = sum(1 for f in af if f.severity == "High")
        a_m = sum(1 for f in af if f.severity == "Medium")
        a_l = sum(1 for f in af if f.severity == "Low")
        a_u = sum(1 for f in af if f.status == "Unrectified")
        a_r = a_tot - a_u
        a_pct = f"{(a_r / a_tot * 100):.0f}%" if a_tot else "100%"
        a_exp = sum(f.exposure_etb for f in af)
        vals = [sp.name, str(a_tot), str(a_h), str(a_m), str(a_l), str(a_u), a_pct, f"{a_exp:,.0f}"]
        row_obj = mat_tbl.rows[idx_s]
        _docx_keep_row_together(row_obj)
        for ci, v in enumerate(vals):
            c = row_obj.cells[ci]
            if idx_s % 2 == 0:
                _docx_shade(c, ALT_ROW_HEX)
            _docx_margins(c, top=55, bottom=55, left=60, right=60)
            c.paragraphs[0].alignment = (
                WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else (WD_ALIGN_PARAGRAPH.RIGHT if ci == 7 else WD_ALIGN_PARAGRAPH.CENTER)
            )
            run = c.paragraphs[0].add_run(v)
            run.font.size = Pt(9)
            if ci == 0:
                run.bold = True

    tot_row = mat_tbl.rows[len(active_specs) + 1]
    _docx_keep_row_together(tot_row)
    tot_vals = ["TOTAL", str(total), str(high_cnt), str(med_cnt), str(low_cnt), str(unrect_cnt), f"{rect_pct:.1f}%", f"{total_exp:,.0f}"]
    for ci, v in enumerate(tot_vals):
        c = tot_row.cells[ci]
        _docx_shade(c, SLATE_BG_HEX)
        _docx_margins(c, top=65, bottom=65, left=60, right=60)
        c.paragraphs[0].alignment = (
            WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else (WD_ALIGN_PARAGRAPH.RIGHT if ci == 7 else WD_ALIGN_PARAGRAPH.CENTER)
        )
        run = c.paragraphs[0].add_run(v)
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.color.rgb = NAVY_RGB

    # 1.2 Urgent Unrectified High-Risk Escalation
    if high_unrect:
        h12 = doc.add_paragraph()
        h12.paragraph_format.space_before = Pt(10)
        h12.paragraph_format.keep_with_next = True
        r12 = h12.add_run("1.2 Urgent Unrectified High-Risk Escalations")
        r12.bold = True
        r12.font.size = Pt(11.5)
        r12.font.color.rgb = HIGH_RGB

        esc_tbl = doc.add_table(rows=len(high_unrect) + 1, cols=5)
        esc_tbl.style = "Table Grid"
        esc_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _docx_repeat_header(esc_tbl.rows[0])
        for ci, eh in enumerate(["ID", "Audit Area", "Observation Summary", "Exposure (ETB)", "Owner & Due Date"]):
            c = esc_tbl.rows[0].cells[ci]
            _docx_shade(c, HIGH_FG_HEX)
            _docx_margins(c, top=60, bottom=60, left=70, right=70)
            run = c.paragraphs[0].add_run(eh)
            run.bold = True
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        for idx_u, uf in enumerate(high_unrect, start=1):
            row_obj = esc_tbl.rows[idx_u]
            _docx_keep_row_together(row_obj)
            u_vals = [
                uf.finding_id,
                uf.audit_area,
                uf.title,
                f"{uf.exposure_etb:,.0f}" if uf.exposure_etb > 0 else "Control / Compliance",
                f"{uf.action_owner} ({uf.target_due_date.strftime('%Y-%m-%d')})",
            ]
            for ci, v in enumerate(u_vals):
                c = row_obj.cells[ci]
                if idx_u % 2 == 1:
                    _docx_shade(c, "FFF1F2")
                _docx_margins(c, top=55, bottom=55, left=70, right=70)
                run = c.paragraphs[0].add_run(v)
                run.font.size = Pt(9)
                if ci == 0:
                    run.bold = True
                    run.font.color.rgb = HIGH_RGB

    # ------------------------------------------------------------------
    # SECTION 2: OBJECTIVES, SCOPE & METHODOLOGY
    # ------------------------------------------------------------------
    _docx_section_banner(
        doc,
        "2. AUDIT OBJECTIVES, SCOPE & METHODOLOGY",
        "Conducted in accordance with IIA Global Internal Audit Standards (GIAS 2024) and applicable NBE Directives.",
    )
    scope_bullets = [
        ("Audit Objectives: ", "Assess the design adequacy and operating effectiveness of internal controls, compliance with NBE Directives and Bank SOPs, financial accuracy, and safeguarding of bank & customer assets."),
        ("Audit Scope: ", f"Covers {len(active_specs)} functional banking area(s) within {entity_name} for {audit_period}, including transaction vouching, cash & stock custody, GL/suspense reconciliation, digital channels, credit/trade finance, and governance."),
        ("Methodology: ", "Risk-based sample testing, physical vault/stock counts, GL & suspense aging analysis, core-banking access review, and criteria verification against Bank Procedures and NBE Directives."),
        ("Risk Rating Scale: ", "High = Immediate remediation required (severe financial/regulatory/fraud exposure); Medium = Prompt remediation within 21 days; Low = Housekeeping/process improvement within 30 days."),
    ]
    for b_lbl, b_txt in scope_bullets:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(3)
        rb = p.add_run(b_lbl)
        rb.bold = True
        rb.font.color.rgb = NAVY_RGB
        p.add_run(b_txt)

    h_meth = doc.add_paragraph()
    h_meth.paragraph_format.space_before = Pt(10)
    h_meth.paragraph_format.keep_with_next = True
    r_meth = h_meth.add_run("2.1 Basis of preparation, evidence and documentation")
    r_meth.bold = True
    r_meth.font.size = Pt(11.5)
    r_meth.font.color.rgb = NAVY_RGB

    _body_text = (
        "This report is prepared from the audit file. The explanation below tells the reader what standard each "
        "statement in the report is held to, so that a reviewer — internal, external or supervisory — can test "
        "the report against the file rather than against its own expectations."
    )
    para = doc.add_paragraph(_body_text)
    para.paragraph_format.space_after = Pt(6)
    for run in para.runs:
        run.font.size = Pt(9.5)
    for step in METHOD_STEPS:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(step)
        run.font.size = Pt(9)

    doc.add_page_break()

    # ------------------------------------------------------------------
    # SECTION 3: RISK-PRIORITIZED DETAILED AUDIT OBSERVATIONS
    # ------------------------------------------------------------------
    _docx_section_banner(
        doc,
        "3. DETAILED AUDIT OBSERVATIONS & MANAGEMENT ACTION PLANS",
        "Prioritized High → Medium → Low within each functional audit area.",
    )

    sev_rank = {"High": 0, "Medium": 1, "Low": 2}
    ordered_findings = sorted(findings, key=lambda f: (sev_rank.get(f.severity, 1), f.area_spec.index, f.finding_id))

    for f in ordered_findings:
        # Finding Banner Header
        fb = doc.add_table(rows=1, cols=2)
        fb.style = "Table Grid"
        fb.alignment = WD_TABLE_ALIGNMENT.CENTER
        _docx_keep_row_together(fb.rows[0])
        c_left, c_right = fb.rows[0].cells
        _docx_shade(c_left, NAVY_HEX)
        sev_bg = HIGH_BG_HEX if f.severity == "High" else (MED_BG_HEX if f.severity == "Medium" else LOW_BG_HEX)
        sev_fg = HIGH_RGB if f.severity == "High" else (MED_RGB if f.severity == "Medium" else LOW_RGB)
        _docx_shade(c_right, sev_bg)
        _docx_margins(c_left, top=80, bottom=80, left=100, right=100)
        _docx_margins(c_right, top=80, bottom=80, left=90, right=90)
        rl = c_left.paragraphs[0].add_run(f"{f.finding_id} — {f.title}\n")
        rl.bold = True
        rl.font.size = Pt(10.5)
        rl.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        rl_sub = c_left.paragraphs[0].add_run(f"Audit Area: {f.audit_area}  |  Control Gap: {f.control_gap.split('—')[0].strip()}")
        rl_sub.font.size = Pt(8.5)
        rl_sub.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)

        c_right.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        rr = c_right.paragraphs[0].add_run(f"{f.severity.upper()} RISK\n[{f.status.upper()}]")
        rr.bold = True
        rr.font.size = Pt(9.5)
        rr.font.color.rgb = sev_fg

        # Finding Details Table
        detail_rows = [
            ("Condition", f.condition),
            ("Criteria", f.criteria),
            ("Root Cause", f.root_cause),
            ("Potential Impact", f"{f.potential_impact}\n(Quantified Exposure: ETB {f.exposure_etb:,.0f})" if f.exposure_etb > 0 else f.potential_impact),
            ("Recommendation", f.recommendation),
            ("Management Response & Owner", f"{f.mgmt_response}\nAction Owner: {f.action_owner}  |  Target Due Date: {f.target_due_date.strftime('%Y-%m-%d')}"),
        ]
        if f.verification_evidence:
            detail_rows.append(("Verification Evidence", f.verification_evidence))

        dtbl = doc.add_table(rows=len(detail_rows), cols=2)
        dtbl.style = "Table Grid"
        dtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for idx_d, (d_lbl, d_txt) in enumerate(detail_rows):
            row_obj = dtbl.rows[idx_d]
            _docx_keep_row_together(row_obj)
            dc0, dc1 = row_obj.cells
            dc0.width = Inches(1.85)
            dc1.width = Inches(5.25)
            _docx_shade(dc0, SLATE_BG_HEX)
            _docx_margins(dc0, top=65, bottom=65, left=90, right=90)
            _docx_margins(dc1, top=65, bottom=65, left=100, right=100)
            rk = dc0.paragraphs[0].add_run(d_lbl)
            rk.bold = True
            rk.font.size = Pt(9.5)
            rk.font.color.rgb = NAVY_RGB
            rv = dc1.paragraphs[0].add_run(d_txt)
            rv.font.size = Pt(9.5)

        doc.add_paragraph().paragraph_format.space_after = Pt(6)

    # ------------------------------------------------------------------
    # SECTION 4: CONCLUSION & SIGN-OFF
    # ------------------------------------------------------------------
    _docx_section_banner(doc, "4. OVERALL AUDIT CONCLUSION & SIGN-OFF")
    conc_text = meta.get("conclusion_narrative") or (
        f"Based on the audit procedures performed, the internal control environment of {entity_name} is rated "
        f"{rating}. Management must prioritize immediate closure of all {len(high_unrect)} unrectified High-risk "
        f"finding(s) and establish recurring maker-checker and reconciliation oversight to prevent recurrence. "
        f"Internal Audit will conduct formal follow-up verification against the Management Action Plan tracker."
    )
    p_conc = doc.add_paragraph(conc_text)
    p_conc.paragraph_format.space_after = Pt(10)

    sign_tbl = doc.add_table(rows=2, cols=3)
    sign_tbl.style = "Table Grid"
    sign_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sign_hdrs = ["Prepared By (Lead Internal Auditor)", "Reviewed By (Head of Internal Audit / CAE)", "Acknowledged By (Management Representative)"]
    for ci, sh in enumerate(sign_hdrs):
        c0 = sign_tbl.rows[0].cells[ci]
        _docx_shade(c0, SLATE_BG_HEX)
        _docx_margins(c0, top=65, bottom=65, left=80, right=80)
        r = c0.paragraphs[0].add_run(sh)
        r.bold = True
        r.font.size = Pt(9)
        r.font.color.rgb = NAVY_RGB

        c1 = sign_tbl.rows[1].cells[ci]
        _docx_margins(c1, top=160, bottom=80, left=80, right=80)
        name_line = lead_auditor if ci == 0 else "_________________________"
        c1.paragraphs[0].add_run(f"Name: {name_line}\nSignature: ___________________\nDate: _______________________").font.size = Pt(9)

    # ------------------------------------------------------------------
    # SECTION 4.1: DEFINITIONS, RATING BASIS AND LIMITATIONS
    # ------------------------------------------------------------------
    h_def = doc.add_paragraph()
    h_def.paragraph_format.space_before = Pt(12)
    h_def.paragraph_format.keep_with_next = True
    r_def = h_def.add_run("4.1 Definitions, rating basis and limitations")
    r_def.bold = True
    r_def.font.size = Pt(11.5)
    r_def.font.color.rgb = NAVY_RGB

    def_tbl = doc.add_table(rows=1, cols=3)
    def_tbl.style = "Table Grid"
    def_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for ci, head in enumerate(["Severity", "What it means", "Response expected from management"]):
        c = def_tbl.rows[0].cells[ci]
        _docx_shade(c, NAVY_HEX)
        _docx_margins(c, top=60, bottom=60, left=70, right=70)
        run = c.paragraphs[0].add_run(head)
        run.bold = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for band, meaning, response in SEVERITY_EXPLANATION:
        cells = def_tbl.add_row().cells
        for ci, value in enumerate((band, meaning, response)):
            _docx_margins(cells[ci], top=55, bottom=55, left=70, right=70)
            run = cells[ci].paragraphs[0].add_run(str(value))
            run.font.size = Pt(8)

    rate_tbl = doc.add_table(rows=1, cols=2)
    rate_tbl.style = "Table Grid"
    rate_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for ci, head in enumerate(["Overall control rating", "Basis of the rating"]):
        c = rate_tbl.rows[0].cells[ci]
        _docx_shade(c, NAVY_HEX)
        _docx_margins(c, top=60, bottom=60, left=70, right=70)
        run = c.paragraphs[0].add_run(head)
        run.bold = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for band, meaning in RATING_EXPLANATION:
        cells = rate_tbl.add_row().cells
        for ci, value in enumerate((band, meaning)):
            _docx_margins(cells[ci], top=55, bottom=55, left=70, right=70)
            run = cells[ci].paragraphs[0].add_run(str(value))
            run.font.size = Pt(8)

    gl_tbl = doc.add_table(rows=1, cols=2)
    gl_tbl.style = "Table Grid"
    gl_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for ci, head in enumerate(["Term", "Definition used in this report"]):
        c = gl_tbl.rows[0].cells[ci]
        _docx_shade(c, NAVY_HEX)
        _docx_margins(c, top=60, bottom=60, left=70, right=70)
        run = c.paragraphs[0].add_run(head)
        run.bold = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for term, definition in glossary():
        cells = gl_tbl.add_row().cells
        for ci, value in enumerate((term, definition)):
            _docx_margins(cells[ci], top=55, bottom=55, left=70, right=70)
            run = cells[ci].paragraphs[0].add_run(str(value))
            run.font.size = Pt(8)

    lim_head = doc.add_paragraph()
    lim_head.paragraph_format.space_before = Pt(10)
    lim_head.paragraph_format.keep_with_next = True
    r_lim = lim_head.add_run("Limitations of this report")
    r_lim.bold = True
    r_lim.font.size = Pt(10)
    r_lim.font.color.rgb = NAVY_RGB
    for note in (
        "The report reflects the position at the testing date; controls can deteriorate after the audit and "
        "this report does not provide continuing assurance beyond that date.",
        "Testing is risk-based and sample-based. The absence of a finding in an area is not a statement that "
        "no error exists there.",
        "Quantified exposure is the auditor's measurement of the effect recorded in the finding, not a "
        "provision or an estimate of expected loss.",
        "This report is internal audit work product prepared for the Audit Committee and executive management. "
        "It is not a regulatory return and does not substitute for the bank's own reporting to the National "
        "Bank of Ethiopia.",
    ):
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(note)
        run.font.size = Pt(8.5)

    # ------------------------------------------------------------------
    # SECTION 5: SUPPORTING ANNEXURES (POPULATED ANNEXES ONLY)
    # ------------------------------------------------------------------
    populated_specs = [
        sp for sp in AUDIT_AREA_SPECS
        if any(f.area_spec.index == sp.index and f.annex_rows for f in findings)
    ]
    if populated_specs:
        doc.add_page_break()
        _docx_section_banner(
            doc,
            "5. SUPPORTING ANNEXURE SCHEDULES",
            "Granular transaction, cash count, stock, suspense, KYC, credit, trade finance, and IT access exception schedules.",
        )
        for sp in populated_specs:
            rows = []
            for f in findings:
                if f.area_spec.index == sp.index:
                    rows.extend(f.annex_rows)
            if not rows:
                continue

            ah = doc.add_paragraph()
            ah.paragraph_format.space_before = Pt(8)
            ah.paragraph_format.keep_with_next = True
            ar = ah.add_run(sp.annex_title)
            ar.bold = True
            ar.font.size = Pt(10.5)
            ar.font.color.rgb = NAVY_RGB

            atbl = doc.add_table(rows=len(rows) + 1, cols=len(sp.annex_columns))
            atbl.style = "Table Grid"
            atbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _docx_repeat_header(atbl.rows[0])
            _docx_keep_row_together(atbl.rows[0])
            for ci, cname in enumerate(sp.annex_columns):
                c = atbl.rows[0].cells[ci]
                _docx_shade(c, GOLD_HEX if ci == 0 else NAVY_MID_HEX)
                _docx_margins(c, top=55, bottom=55, left=50, right=50)
                r = c.paragraphs[0].add_run(cname)
                r.bold = True
                r.font.size = Pt(8)
                r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

            for ri, rvals in enumerate(rows, start=1):
                row_obj = atbl.rows[ri]
                _docx_keep_row_together(row_obj)
                for ci in range(len(sp.annex_columns)):
                    c = row_obj.cells[ci]
                    if ri % 2 == 0:
                        _docx_shade(c, ALT_ROW_HEX)
                    _docx_margins(c, top=45, bottom=45, left=50, right=50)
                    val = rvals[ci] if ci < len(rvals) else ""
                    if isinstance(val, (int, float)) and "(etb)" in sp.annex_columns[ci].lower():
                        txt = f"{val:,.0f}"
                    else:
                        txt = str(val)
                    run = c.paragraphs[0].add_run(txt)
                    run.font.size = Pt(8)
                    if ci == 0:
                        run.bold = True

            doc.add_paragraph().paragraph_format.space_after = Pt(4)

    buf = io.BytesIO()
    doc.save(buf)
    is_batch = len(findings) > 1
    filename = f"{wp_ref}_Management_Audit_Report_{len(findings)}_Findings.docx" if is_batch else f"{wp_ref}_Management_Audit_Report.docx"
    return buf.getvalue(), filename
