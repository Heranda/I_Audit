"""Canonical 11-Area Bank Internal Audit Taxonomy & Domain-Specific Annex Schemas."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AuditAreaSpec:
    index: int
    name: str
    annex_num: int
    annex_sheet: str
    annex_title: str
    annex_columns: tuple[str, ...]
    keywords: tuple[str, ...]


AUDIT_AREA_SPECS: tuple[AuditAreaSpec, ...] = (
    AuditAreaSpec(
        index=1,
        name="1. Ticket Vouching (Transaction Processing)",
        annex_num=1,
        annex_sheet="04_Annex_1_Ticket_Vouching",
        annex_title="ANNEX 1: TICKET VOUCHING (TRANSACTION PROCESSING) — SAMPLE EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Tx Date",
            "Voucher / Ref No.",
            "Account Number",
            "Customer / GL Name",
            "Tx Type",
            "Amount (ETB)",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "ticket", "vouch", "voucher", "withdrawal", "deposit", "debit ticket",
            "signature", "specimen", "mandate", "dual authorization", "teller override",
            "internal transfer", "rtgs", "cheque clearing", "posting",
        ),
    ),
    AuditAreaSpec(
        index=2,
        name="2. Cash Management",
        annex_num=2,
        annex_sheet="05_Annex_2_Cash_Management",
        annex_title="ANNEX 2: CASH MANAGEMENT — VAULT & TELLER EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Count / Event Date",
            "Vault / Till ID",
            "Custodian / Teller",
            "Approved Limit (ETB)",
            "Actual Balance (ETB)",
            "Variance / Excess (ETB)",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "vault", "cash holding", "insured limit", "excess cash", "cash-in-transit",
            "cit", "teller till", "teller shortage", "cash overage", "cash count",
            "overnight cash", "chief cashier", "petty cash", "till limit",
        ),
    ),
    AuditAreaSpec(
        index=3,
        name="3. Stock Management (Cheque, CPO, ATM, Passbook)",
        annex_num=3,
        annex_sheet="06_Annex_3_Stock_Management",
        annex_title="ANNEX 3: STOCK MANAGEMENT (CHEQUE, CPO, ATM, PASSBOOK) — CUSTODY EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Inspection Date",
            "Instrument Type",
            "Serial Range",
            "Qty Affected",
            "Custodian",
            "Days Outstanding",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "cpo", "cheque book", "cheque leaf", "cheque leaves", "passbook",
            "security stationery", "uncollected atm card", "blank instrument",
            "stock register", "serial range", "missing leaf", "stationery",
        ),
    ),
    AuditAreaSpec(
        index=4,
        name="4. Digital Banking Services",
        annex_num=4,
        annex_sheet="07_Annex_4_Digital_Banking",
        annex_title="ANNEX 4: DIGITAL BANKING SERVICES — CHANNEL & SETTLEMENT EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Tx / Event Date",
            "Channel",
            "Customer / Merchant ID",
            "Reference No.",
            "Amount (ETB)",
            "Aging (Days)",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "mobile banking", "internet banking", "sim-swap", "sim swap", "merchant qr",
            "pos", "ussd", "digital", "wallet", "e-payment", "telebirr", "mpesa",
            "agent banking", "limit upgrade", "otp",
        ),
    ),
    AuditAreaSpec(
        index=5,
        name="5. Suspense Account and GL Management",
        annex_num=5,
        annex_sheet="08_Annex_5_Suspense_GL",
        annex_title="ANNEX 5: SUSPENSE ACCOUNT & GL MANAGEMENT — AGED OPEN ITEMS",
        annex_columns=(
            "Finding ID",
            "Posting Date",
            "GL Account No.",
            "GL Account Name",
            "Voucher Ref",
            "Amount (ETB)",
            "Days Aged",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "suspense", "sundry", "gl ", "general ledger", "inter-branch", "interbranch",
            "clearing account", "unreconciled", "aged open", "receivable", "payable gl",
            "nostro", "vostro", "chart of accounts",
        ),
    ),
    AuditAreaSpec(
        index=6,
        name="6. Revenue (Income) Assurance",
        annex_num=6,
        annex_sheet="09_Annex_6_Revenue_Assurance",
        annex_title="ANNEX 6: REVENUE (INCOME) ASSURANCE — FEE & COMMISSION LEAKAGE",
        annex_columns=(
            "Finding ID",
            "Tx Date",
            "Service / Product",
            "Account / Ref No.",
            "Expected Fee (ETB)",
            "Charged Fee (ETB)",
            "Leakage (ETB)",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "fee", "commission", "leakage", "undercharged", "uncollected",
            "zero-fee", "waiver", "tariff", "interest income", "revenue assurance",
            "service charge", "under-billed",
        ),
    ),
    AuditAreaSpec(
        index=7,
        name="7. ATM Operation",
        annex_num=7,
        annex_sheet="10_Annex_7_ATM_Operation",
        annex_title="ANNEX 7: ATM OPERATION — REPLENISHMENT & DISPUTE EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Event Date",
            "ATM Terminal ID",
            "Location",
            "Reference / Claim No.",
            "Amount (ETB)",
            "Days Open",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "atm", "replenishment", "ej log", "electronic journal", "dispense error",
            "dispute claim", "cassette", "off-site atm", "captured card",
        ),
    ),
    AuditAreaSpec(
        index=8,
        name="8. KYC and Account Due Diligence",
        annex_num=8,
        annex_sheet="11_Annex_8_KYC_Due_Diligence",
        annex_title="ANNEX 8: KYC & ACCOUNT DUE DILIGENCE — COMPLIANCE EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Account Open / Review Date",
            "Account Number",
            "Customer Name",
            "Risk Rating",
            "Turnover / Exposure (ETB)",
            "Missing / Expired Document",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "kyc", "cdd", "edd", "due diligence", "beneficial owner", "ubo",
            "pep", "politically exposed", "tin", "trade license", "expired id",
            "aml", "sanction", "str", "ctr", "account opening",
        ),
    ),
    AuditAreaSpec(
        index=9,
        name="9. Credit and Loan Administration",
        annex_num=9,
        annex_sheet="12_Annex_9_Credit_Loan_Admin",
        annex_title="ANNEX 9: CREDIT & LOAN ADMINISTRATION — DISBURSEMENT & COLLATERAL EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Disbursement / Expiry Date",
            "Loan Account No.",
            "Borrower Name",
            "Facility Type",
            "Loan Exposure (ETB)",
            "Days Overdue",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "loan", "credit", "disbursement", "collateral", "mortgage", "borrower",
            "overdraft", "term loan", "vehicle loan", "insurance policy", "npl",
            "arrears", "covenant", "appraisal", "perfection",
        ),
    ),
    AuditAreaSpec(
        index=10,
        name="10. Trade Finance (LC, CAD & Guarantees)",
        annex_num=10,
        annex_sheet="13_Annex_10_Trade_Finance",
        annex_title="ANNEX 10: TRADE FINANCE (LC, CAD & GUARANTEES) — INSTRUMENT EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Instrument Date",
            "LC / Guarantee Ref",
            "Applicant Name",
            "Instrument Type",
            "Amount (ETB)",
            "Days Past Due",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "trade finance", "letter of credit", "lc ", "lc#", "cad ", "cash against document",
            "letter of guarantee", "lg ", "performance bond", "ucp 600", "bill of lading",
            "import lc", "swift", "margin", "discrepant", "fx allocation", "forex",
        ),
    ),
    AuditAreaSpec(
        index=11,
        name="11. Other Findings (IT Access & Branch Governance)",
        annex_num=11,
        annex_sheet="14_Annex_11_Other_Findings",
        annex_title="ANNEX 11: OTHER FINDINGS (IT ACCESS & BRANCH GOVERNANCE) — EXCEPTIONS",
        annex_columns=(
            "Finding ID",
            "Review Date",
            "System / Area",
            "User ID / Asset Ref",
            "Staff / Custodian",
            "Days Elapsed",
            "Control Domain",
            "Specific Exception / Control Breach",
            "Status",
        ),
        keywords=(
            "dormant user", "user id", "access control", "password", "core banking",
            "t24", "hr exit", "resigned", "transferred", "physical security",
            "fire extinguisher", "duplicate key", "vault key", "cctv", "governance",
            "it access", "bcp", "disaster recovery",
        ),
    ),
)

AREA_BY_NAME: dict[str, AuditAreaSpec] = {spec.name: spec for spec in AUDIT_AREA_SPECS}
AREA_BY_ANNEX_SHEET: dict[str, AuditAreaSpec] = {spec.annex_sheet: spec for spec in AUDIT_AREA_SPECS}


def get_area_spec(area_name: str, text_hint: str = "") -> AuditAreaSpec:
    """Resolve any raw area string or finding text cleanly to one of the 11 AuditAreaSpec entries."""
    norm = normalize_audit_area(area_name, text_hint=text_hint)
    return AREA_BY_NAME[norm]


def normalize_audit_area(raw_area: str, text_hint: str = "") -> str:
    """Map an explicit or fuzzy area name (or finding text) into the exact 11-area taxonomy."""
    cand = " ".join((raw_area or "").split()).strip()
    if cand in AREA_BY_NAME:
        return cand

    low = cand.lower()
    if low:
        # Match leading number like "5." or "5 -" or substring match against official names
        m_num = re.match(r"^(\d{1,2})\b", low)
        if m_num:
            num = int(m_num.group(1))
            if 1 <= num <= len(AUDIT_AREA_SPECS):
                return AUDIT_AREA_SPECS[num - 1].name
        for spec in AUDIT_AREA_SPECS:
            base_name = re.sub(r"^\d+\.\s*", "", spec.name).lower()
            if low in spec.name.lower() or base_name in low:
                return spec.name

    # Deterministic keyword scoring on combined raw_area + text_hint
    haystack = f" {cand} {text_hint} ".lower()
    best_spec = AUDIT_AREA_SPECS[-1]
    best_score = 0
    for spec in AUDIT_AREA_SPECS:
        score = sum(1 for kw in spec.keywords if kw in haystack)
        # Disambiguate "ATM card stock" -> Stock Management vs "ATM cash/dispense" -> ATM Operation
        if spec.index == 3 and ("uncollected atm" in haystack or "atm card" in haystack):
            score += 2
        if spec.index == 7 and ("replenishment" in haystack or "dispense" in haystack or "atm-" in haystack):
            score += 2
        if spec.index == 5 and ("suspense" in haystack or "gl " in haystack or "sundry" in haystack):
            score += 2
        if score > best_score:
            best_score = score
            best_spec = spec

    return best_spec.name


def normalize_follow_up_status(raw_status: str, text_hint: str = "") -> str:
    """Normalize follow-up status strictly to 'Rectified' or 'Unrectified'."""
    val = (raw_status or "").strip().lower()
    if val in ("rectified", "closed", "resolved", "remediated", "completed"):
        return "Rectified"
    if val in ("unrectified", "open", "pending", "in progress", "overdue"):
        return "Unrectified"
    low = (text_hint or "").lower()
    if any(w in low for w in ("status: closed", "status: rectified", "(closed)", "(rectified)", "already rectified", "fully resolved")):
        return "Rectified"
    return "Unrectified"


_ETB_NUM_RE = re.compile(
    r"(?:ETB|Birr)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(M|million|K|thousand)?",
    re.IGNORECASE,
)


def parse_numeric_amount(raw: Any) -> float:
    if isinstance(raw, (int, float)):
        return float(raw) if raw >= 0 else 0.0
    s = str(raw or "").strip().replace(",", "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(M|million|K|thousand)?", s, re.IGNORECASE)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit in ("m", "million"):
        val *= 1_000_000.0
    elif unit in ("k", "thousand"):
        val *= 1_000.0
    return val


def infer_exposure_etb(
    raw_exposure: Any,
    text_hint: str = "",
    annex_columns: list[str] | None = None,
    annex_rows: list[list[str]] | None = None,
) -> float:
    """Determine numeric financial exposure (ETB) without inventing figures."""
    explicit = parse_numeric_amount(raw_exposure)
    if explicit > 0:
        return explicit

    # Prefer explicit Variance / Excess / Leakage / Exposure / Amount columns from annex rows
    if annex_columns and annex_rows:
        preferred_idx = None
        for prio in ("variance", "excess", "leakage", "exposure", "amount"):
            for ci, cname in enumerate(annex_columns):
                if prio in cname.lower():
                    preferred_idx = ci
                    break
            if preferred_idx is not None:
                break
        if preferred_idx is not None:
            total = 0.0
            for row in annex_rows:
                if preferred_idx < len(row):
                    total += parse_numeric_amount(row[preferred_idx])
            if total > 0:
                return total

    # Fallback: largest ETB amount explicitly mentioned in condition/input
    matches = _ETB_NUM_RE.findall(text_hint or "")
    if matches:
        vals = []
        for num_s, unit in matches:
            v = float(num_s.replace(",", ""))
            u = (unit or "").lower()
            if u in ("m", "million"):
                v *= 1_000_000.0
            elif u in ("k", "thousand"):
                v *= 1_000.0
            vals.append(v)
        if vals:
            return max(vals)
    return 0.0
