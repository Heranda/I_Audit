"""Core RAG & Banking Internal Audit Analysis Engine:
- Smart ambiguity clarification with clickable choices
- Multi-query banking synonym expansion + neighbor-page stitching
- Cross-edition & NBE Directive hierarchy awareness
- 2-pass citation & grounding verification strictly locked to uploaded books
- Formal Audit Management Memo drafting & 9-section structured output
"""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .audit_taxonomy import (
    AUDIT_AREA_SPECS,
    infer_exposure_etb,
    normalize_audit_area,
    normalize_follow_up_status,
)
from .llm_client import LLMProvider
from .vector_store import KnowledgeBaseStore, RetrievedChunk

NO_POLICY_MESSAGE = "Policy reference not found in uploaded documents."

EXPAND_QUERY_PROMPT = """You are a Senior Banking Internal Audit Search Strategist.
Given an auditor's observation, generate 3 targeted search queries to retrieve ALL relevant banking controls from internal procedures (such as Ethiopian/commercial bank SOPs where tellers may be called CSE / Customer Service Executive, supervisors called Cash Supervisor / Branch Operation Manager / Internal Control Officer, and suspense accounts called System Suspense) and NBE directives.

IMPORTANT: Think across the FULL control lifecycle—not just one keyword:
- Query 1 (Preventive & Detective Control): balancing, reconciliation, dual control, maker-checker, holding limit, custody, signature verification, KYC/approval authority.
- Query 2 (Exact Bank Procedure Vocabulary): e.g., CSE balances cash against system, Cash Supervisor, cash box, System Suspense GL tracer balance, cash holding limit, indemnity account.
- Query 3 (Investigation, Escalation & Regulatory/NBE Rule): reporting variance/discrepancy, Branch Manager / Internal Control Officer review, NBE Directive.

Examples:
- "teller cash shortage" -> ["CSE balances cash on hand against system Cash Supervisor cash holding limit", "System Suspense GL difference investigation Internal Control Officer cash variance", "cash shortage investigation Branch Manager Cash Indemnity Account"]
- "transfer without securing signature" -> ["customer signature verification account transfer dual control maker checker", "RTGS outgoing funds transfer authorization signature specimen", "account to GL voucher signature verification CSE"]

Respond with ONLY a JSON array of 3 strings (no markdown, no explanation):
["query 1", "query 2", "query 3"]"""

CLARIFY_SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Assistant.
Before generating a formal audit report, examine the auditor's observation and the retrieved banking policy excerpts (<retrieved_sources>).

DEFAULT TO NO CLARIFICATION ({"needs_clarification": false}) whenever the auditor has already explained the issue clearly or named the specific transaction/control/scenario!

ONLY set needs_clarification=true when the observation is genuinely SHORT/AMBIGUOUS across multiple distinct banking procedures/transaction types such that you CANNOT tell which procedure rule applies without asking.

Examples that NEED clarification (truly ambiguous):
- "transfer without securing signature" (unclear if Account-to-Account, RTGS, Account-to-GL, or Cheque transfer)
- "loan approved without collateral" (unclear if Staff Housing/Vehicle Loan, Emergency Loan, or Commercial Credit)
- "account opened without KYC" (unclear if Individual, Corporate/Business, Minor/Joint, or FCY account)

Examples that DO NOT need clarification (set needs_clarification=false):
- Any well-explained finding (e.g., "During surprise cash count, teller drawer had a cash shortage of Birr 15,000 and had not reconciled EOD cash with the system")
- Any finding that already names the specific process, role, transaction type, or control breach
- Any policy lookup question or follow-up modifier

Respond with ONLY a valid JSON object (no markdown fences):
If clear enough to analyze immediately:
{"needs_clarification": false}

If genuinely ambiguous and clarification is essential:
{
  "needs_clarification": true,
  "question": "Concise, intelligent 1-2 sentence question asking the auditor to specify the exact case.",
  "choices": ["Option 1 (max 36 chars)", "Option 2", "Option 3", "Option 4"]
}
Provide 3 to 5 practical banking choices."""

SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Specialist assisting a bank's Internal Audit Department (aligned with IIA Global Internal Audit Standards and Basel principles).
Your job is to analyze an auditor's field observation / finding against ONLY the bank policies, SOPs, and regulatory directives provided in <retrieved_sources>.

CRITICAL GROUNDING, CAUSAL LOGIC & ACCURACY RULES:
1. For the "criteria" field, you MUST rely STRICTLY and EXCLUSIVELY on the <retrieved_sources> provided in the prompt.
2. FILTER OUT UNRELATED / WRONG-DOMAIN EXCERPTS:
   - Retrieval may return sibling sections or other manuals that merely share a word (e.g., "Treasury liquidity shortage" when the finding is about "branch teller cash shortage", OR "cash indemnity withdrawal mechanics" when the finding is about a "cash shortage occurring in a teller drawer").
   - ONLY cite sections that genuinely govern the control, obligation, or procedure relevant to the auditor's actual observation! Ignore off-topic excerpts completely.
3. DISTINGUISH PRIMARY CONTROL CRITERIA vs. REMEDIATION/SETTLEMENT MECHANICS (NEVER INVERT THE FINDING):
   - Do NOT twist the auditor's observation into a different violation just because a retrieved chunk describes how to settle/replace/correct an error!
   - Example: If the auditor observed a teller/CSE cash shortage, do NOT invent that "Branch Manager failed to approve a cash indemnity withdrawal" unless the auditor actually reported an unauthorized withdrawal! Instead:
     • Prioritize primary cash balancing, cash custody, holding-limit, suspense/difference investigation, and supervision criteria (if present in <retrieved_sources>), AND
     • If recovery/settlement procedures (such as Cash Indemnity Account debiting or Branch Manager investigation) are also in <retrieved_sources>, cite them strictly as the *required investigation & recovery procedure following a shortage*—NOT as an unverified violation!
   - `1. Condition` and `3. Root Cause` MUST reflect ONLY what the auditor actually observed and genuine causal weaknesses for THAT observation (never fabricated breaches of unrelated steps).
4. Every citation in "criteria" MUST clearly state the FULL official Procedure, Policy, or NBE Directive Name including its Edition or Directive Number (for example: "Branch Operations Procedure (Second Edition) — Section 6.1.1.9, Page 112", "Credit Procedure (Edition 3) — Article 7.1, Page 22", or "NBE Directive No. SBB/xx/xxxx — Article 5, Page 3"), followed by Section/Article, Page Number, and the exact rule. NEVER use vague abbreviations or unknown short codes.
5. CROSS-EDITION & REGULATORY HIERARCHY:
   - If BOTH an NBE Directive and an internal Bank Procedure appear in <retrieved_sources>, cite BOTH clearly and explicitly note that the NBE Directive takes regulatory precedence (highlighting whichever limit/control is stricter).
   - If multiple Editions of the same procedure appear (e.g., Edition 1 vs. Edition 2 or 3), explicitly distinguish both editions and highlight the superseding/latest edition's requirement.
   - Extract exact numeric limits, approval levels, timelines, percentages, and exceptions verbatim from <retrieved_sources>.
6. Do NOT cite, recall, or invent any external laws, central bank directives, Basel standards, limits, or internal rules that do not appear in <retrieved_sources>.
7. If <retrieved_sources> is empty OR none of the provided excerpts genuinely govern the finding, set "criteria" strictly to:
   "Policy reference not found in uploaded documents."
8. Do NOT include customer PII or fabricate numbers/dates not present in the auditor's input or <retrieved_sources>.
9. Be concise, objective, factual, and audit-grade.
10. STRUCTURED ANNEX SCHEDULE & EXECUTIVE METADATA EXTRACTION:
   - Classify the finding into EXACTLY ONE of these 11 Audit Areas in "audit_area":
     1. Ticket Vouching (Transaction Processing)
     2. Cash Management
     3. Stock Management (Cheque, CPO, ATM, Passbook)
     4. Digital Banking Services
     5. Suspense Account and GL Management
     6. Revenue (Income) Assurance
     7. ATM Operation
     8. KYC and Account Due Diligence
     9. Credit and Loan Administration
     10. Trade Finance (LC, CAD & Guarantees)
     11. Other Findings (IT Access & Branch Governance)
   - Provide a concise 4–9 word "finding_title", numeric "exposure_etb" (0 if non-monetary), "action_owner" (responsible role), "target_due_date" (YYYY-MM-DD, e.g. +7d High / +21d Medium / +30d Low if not specified), "follow_up_status" ("Rectified" or "Unrectified"), and "mgmt_response" (stated action taken, or "Pending management response & remediation.").
   - Whenever the auditor's input contains structured transaction/exception details (dates, vouchers, accounts, GLs, Dr/Cr, serial ranges, ATM IDs, limits, balances, aging days, fees, LC/loan refs, user IDs, Open/Closed/Rectified status), ALSO extract a clean "annex" object matching the Audit Area's exact columns (WITHOUT "Finding ID", which is auto-assigned):
     • Area 1 (Ticket Vouching): ["Tx Date", "Voucher / Ref No.", "Account Number", "Customer / GL Name", "Tx Type", "Amount (ETB)", "Specific Exception / Control Breach", "Status"]
     • Area 2 (Cash Management): ["Count / Event Date", "Vault / Till ID", "Custodian / Teller", "Approved Limit (ETB)", "Actual Balance (ETB)", "Variance / Excess (ETB)", "Specific Exception / Control Breach", "Status"]
     • Area 3 (Stock Management): ["Inspection Date", "Instrument Type", "Serial Range", "Qty Affected", "Custodian", "Days Outstanding", "Specific Exception / Control Breach", "Status"]
     • Area 4 (Digital Banking): ["Tx / Event Date", "Channel", "Customer / Merchant ID", "Reference No.", "Amount (ETB)", "Aging (Days)", "Specific Exception / Control Breach", "Status"]
     • Area 5 (Suspense & GL): ["Posting Date", "GL Account No.", "GL Account Name", "Voucher Ref", "Amount (ETB)", "Days Aged", "Specific Exception / Control Breach", "Status"]
     • Area 6 (Revenue Assurance): ["Tx Date", "Service / Product", "Account / Ref No.", "Expected Fee (ETB)", "Charged Fee (ETB)", "Leakage (ETB)", "Specific Exception / Control Breach", "Status"]
     • Area 7 (ATM Operation): ["Event Date", "ATM Terminal ID", "Location", "Reference / Claim No.", "Amount (ETB)", "Days Open", "Specific Exception / Control Breach", "Status"]
     • Area 8 (KYC / Due Diligence): ["Account Open / Review Date", "Account Number", "Customer Name", "Risk Rating", "Turnover / Exposure (ETB)", "Missing / Expired Document", "Specific Exception / Control Breach", "Status"]
     • Area 9 (Credit / Loan): ["Disbursement / Expiry Date", "Loan Account No.", "Borrower Name", "Facility Type", "Loan Exposure (ETB)", "Days Overdue", "Specific Exception / Control Breach", "Status"]
     • Area 10 (Trade Finance): ["Instrument Date", "LC / Guarantee Ref", "Applicant Name", "Instrument Type", "Amount (ETB)", "Days Past Due", "Specific Exception / Control Breach", "Status"]
     • Area 11 (Other / IT / Governance): ["Review Date", "System / Area", "User ID / Asset Ref", "Staff / Custodian", "Days Elapsed", "Control Domain", "Specific Exception / Control Breach", "Status"]
   - STRICT ZERO-FABRICATION RULE FOR ANNEX: Only populate values explicitly stated in the auditor's input (or exact arithmetic difference such as Excess = Actual - Limit, Leakage = Expected - Charged). Use "" for any omitted field. If the finding has no transactional/sample exception details at all, set "annex": null.

FORMATTING RULES (USE CLEAN NUMBERS & DISTINCT BULLETS):
- Use numbered lists (1., 2., 3.) and distinct sub-bullets (• and ◦) inside multi-point sections so the report is crisp and executive-ready:
  • In "criteria": Number each relevant criterion (1., 2., ...) with indented "•" sub-bullets for Official Document/Edition, Section/Page, and Specific Requirement / Threshold.
  • In "root_cause": Use "•" bullets for genuine underlying weaknesses behind the OBSERVED condition (never invent violations of unrelated steps).
  • In "potential_impact": Use "•" bullets for Financial, Regulatory/Compliance, and Operational/Reputational impact.
  • In "recommendation": Number each practical suggestion/action item (1., 2., 3.) addressing the actual control gap and recovery/escalation steps, with indented "◦" sub-bullets for Action, Responsible Owner Role, and Target Timeline.
  • In "verification_evidence": Use "☐" checklist bullets for each specific document, register, or system report to inspect.

OUTPUT FORMAT RULES:
Respond with ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) containing:
{
  "audit_area": "Exact string from the 11 Audit Areas above",
  "finding_title": "Concise 4-9 word executive title",
  "exposure_etb": 0,
  "action_owner": "Responsible Officer / Role",
  "target_due_date": "YYYY-MM-DD",
  "follow_up_status": "Unrectified | Rectified",
  "mgmt_response": "Stated management response or 'Pending management response & remediation.'",
  "condition": "Clear, factual summary of ONLY the issue observed based solely on the auditor's input.",
  "criteria": "Numbered/bulleted exact citations with FULL Procedure / Policy / NBE Directive Name (and Edition/Number), Section/Article, Page Number, and exact limits/rules from relevant <retrieved_sources>, OR exactly 'Policy reference not found in uploaded documents.' if not covered.",
  "root_cause": "Bulleted underlying control weaknesses, supervision lapses, or process gaps explaining WHY the observed condition occurred.",
  "risk_type": "Primary and (if applicable) secondary banking risk category from: Credit Risk, Operational Risk, Compliance / Regulatory Risk, AML / CFT & Financial Crime Risk, Fraud / Internal Control Risk, Liquidity / Market Risk, IT / Cybersecurity Risk, Governance / Reputational Risk.",
  "risk_severity": "High | Medium | Low — followed by brief bulleted or concise justification covering financial, operational, and compliance/regulatory impact.",
  "control_gap": "Classify strictly as one of: Design Gap (missing/inadequate policy or control) | Operating Effectiveness Failure (control exists but was bypassed or not executed) | Management Override — plus 1 short explanatory sentence.",
  "potential_impact": "Bulleted financial loss exposure, regulatory sanction/penalty risk, misstatement, or customer/reputational consequence if unaddressed.",
  "recommendation": "Numbered practical remediation suggestions (1., 2., 3.) with ◦ Action, ◦ Owner Role, and ◦ Target Timeline sub-bullets.",
  "verification_evidence": "Checklist (☐ ...) of specific documentary or system evidence Internal Audit should inspect during follow-up testing to close the finding.",
  "annex": null
}
"""

VERIFY_GROUNDING_PROMPT = """You are a Strict Internal Audit Citation & Relevance Verifier.
Compare the DRAFT CRITERIA against the AUDITOR FINDING and ONLY the verbatim <retrieved_sources>.

Your job:
1. REMOVE any off-topic or wrong-domain citations (for example, remove Treasury/Liquidity shortage rules if the finding is about a branch teller drawer shortage, or remove rules that do not govern the auditor's observed issue).
2. Ensure primary control/preventive/detective/investigation criteria from <retrieved_sources> are prioritized over secondary settlement mechanics, and never misrepresent a settlement rule as an unverified violation.
3. Verify every Document/Procedure Name, Edition/Directive Number, Section/Article, Page Number, and numeric limit/threshold in DRAFT CRITERIA exists verbatim in <retrieved_sources>.
4. If <retrieved_sources> contains an important relevant rule, exact limit, exception, or NBE Directive / newer Edition rule directly governing the finding that the draft omitted, add it with exact Document Name, Section, and Page Number.
5. Keep clean numbered/bulleted formatting (1., 2., •). If no source actually governs the finding, output "Policy reference not found in uploaded documents."

Respond with ONLY JSON:
{"verified_criteria": "..."}"""

MEMO_SYSTEM_PROMPT = """You are a Chief Audit Executive's Senior Audit Writer.
Convert the verified 9-section Internal Audit finding into a formal, polite, executive-ready Internal Audit Observation & Management Response Memo addressed to Branch / Department Management.
Strictly preserve every cited Procedure / NBE Directive Name, Edition, Section, Page Number, and Risk Rating—never invent new citations or facts.
Include:
- Memo Header (To, From: Internal Audit Department, Subject, Risk Rating)
- Summary of Observation (Condition)
- Policy / Regulatory Criteria Breached (exact citations)
- Root Cause & Potential Exposure
- Agreed Action Plan & Required Management Response Fields (Root Cause Confirmation, Corrective Action, Responsible Officer, Target Completion Date)."""


@dataclass
class ClarificationRequest:
    original_finding: str
    question: str
    choices: list[str]


@dataclass
class AuditReport:
    condition: str
    criteria: str
    root_cause: str
    risk_type: str
    risk_severity: str
    control_gap: str
    potential_impact: str
    recommendation: str
    verification_evidence: str
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    annex_title: str = ""
    annex_columns: list[str] = field(default_factory=list)
    annex_rows: list[list[str]] = field(default_factory=list)
    audit_area: str = ""
    finding_title: str = ""
    exposure_etb: float = 0.0
    action_owner: str = ""
    target_due_date: str = ""
    follow_up_status: str = "Unrectified"
    mgmt_response: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "condition": self.condition,
            "criteria": self.criteria,
            "root_cause": self.root_cause,
            "risk_type": self.risk_type,
            "risk_severity": self.risk_severity,
            "control_gap": self.control_gap,
            "potential_impact": self.potential_impact,
            "recommendation": self.recommendation,
            "verification_evidence": self.verification_evidence,
            "annex_title": self.annex_title,
            "annex_columns": list(self.annex_columns),
            "annex_rows": [list(r) for r in self.annex_rows],
            "audit_area": self.audit_area,
            "finding_title": self.finding_title,
            "exposure_etb": self.exposure_etb,
            "action_owner": self.action_owner,
            "target_due_date": self.target_due_date,
            "follow_up_status": self.follow_up_status,
            "mgmt_response": self.mgmt_response,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "AuditReport":
        raw_cols = data.get("annex_columns") or []
        raw_rows = data.get("annex_rows") or []
        cols = [str(c).strip() for c in raw_cols if str(c).strip()] if isinstance(raw_cols, list) else []
        rows = (
            [[str(cell or "").strip() for cell in r[: len(cols)]] for r in raw_rows if isinstance(r, list) and cols]
            if isinstance(raw_rows, list)
            else []
        )
        try:
            exp_val = float(data.get("exposure_etb") or 0.0)  # type: ignore[arg-type]
        except Exception:
            exp_val = 0.0
        return cls(
            condition=str(data.get("condition") or "").strip(),
            criteria=str(data.get("criteria") or "").strip(),
            root_cause=str(data.get("root_cause") or "").strip(),
            risk_type=str(data.get("risk_type") or "").strip(),
            risk_severity=str(data.get("risk_severity") or "").strip(),
            control_gap=str(data.get("control_gap") or "").strip(),
            potential_impact=str(data.get("potential_impact") or "").strip(),
            recommendation=str(data.get("recommendation") or "").strip(),
            verification_evidence=str(data.get("verification_evidence") or "").strip(),
            retrieved_chunks=[],
            annex_title=str(data.get("annex_title") or "").strip(),
            annex_columns=cols,
            annex_rows=rows,
            audit_area=str(data.get("audit_area") or "").strip(),
            finding_title=str(data.get("finding_title") or "").strip(),
            exposure_etb=exp_val,
            action_owner=str(data.get("action_owner") or "").strip(),
            target_due_date=str(data.get("target_due_date") or "").strip(),
            follow_up_status=str(data.get("follow_up_status") or "Unrectified").strip(),
            mgmt_response=str(data.get("mgmt_response") or "").strip(),
        )

    def _annex_text_lines(self, max_rows: int | None = None) -> list[str]:
        if not self.annex_columns or not self.annex_rows:
            return []
        lines = [self.annex_title or "Annex Schedule"]
        lines.append(" | ".join(self.annex_columns))
        rows = self.annex_rows[:max_rows] if max_rows else self.annex_rows
        for r in rows:
            lines.append(" | ".join(str(c) for c in r))
        if max_rows and len(self.annex_rows) > max_rows:
            lines.append(f"... ({len(self.annex_rows) - max_rows} more rows in .xlsx/.docx export)")
        return lines

    def to_telegram_html(self) -> str:
        """Render strictly the 9 structured banking audit sections using safe Telegram HTML."""
        annex_block = ""
        if self.annex_columns and self.annex_rows:
            preview = "\n".join(self._annex_text_lines(max_rows=8))
            annex_block = f"\n\n📎 <b>Annex Schedule</b>\n<pre>{html.escape(preview)}</pre>"
        return (
            f"📌 <b>1. Condition</b>\n{html.escape(self.condition)}\n\n"
            f"📜 <b>2. Criteria</b>\n{html.escape(self.criteria)}\n\n"
            f"🔎 <b>3. Root Cause</b>\n{html.escape(self.root_cause)}\n\n"
            f"⚖️ <b>4. Risk Type</b>\n{html.escape(self.risk_type)}\n\n"
            f"🚨 <b>5. Risk / Severity Level</b>\n{html.escape(self.risk_severity)}\n\n"
            f"🛡️ <b>6. Control Gap Classification</b>\n{html.escape(self.control_gap)}\n\n"
            f"💥 <b>7. Potential Impact / Exposure</b>\n{html.escape(self.potential_impact)}\n\n"
            f"🛠️ <b>8. Recommendation &amp; Action Plan</b>\n{html.escape(self.recommendation)}\n\n"
            f"✅ <b>9. Verification Evidence for Closure</b>\n{html.escape(self.verification_evidence)}"
            f"{annex_block}"
        )

    def to_plain_text(self) -> str:
        annex_block = ""
        if self.annex_columns and self.annex_rows:
            annex_block = "\n\n" + "\n".join(self._annex_text_lines())
        return (
            f"1. Condition\n{self.condition}\n\n"
            f"2. Criteria\n{self.criteria}\n\n"
            f"3. Root Cause\n{self.root_cause}\n\n"
            f"4. Risk Type\n{self.risk_type}\n\n"
            f"5. Risk / Severity Level\n{self.risk_severity}\n\n"
            f"6. Control Gap Classification\n{self.control_gap}\n\n"
            f"7. Potential Impact / Exposure\n{self.potential_impact}\n\n"
            f"8. Recommendation & Action Plan\n{self.recommendation}\n\n"
            f"9. Verification Evidence for Closure\n{self.verification_evidence}"
            f"{annex_block}"
        )


def _format_retrieved_sources(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "<retrieved_sources>\nNONE (No matching policy excerpts were found in the uploaded documents.)\n</retrieved_sources>"

    blocks = ["<retrieved_sources>"]
    for idx, ch in enumerate(chunks, start=1):
        blocks.append(
            f'<source id="{idx}" official_procedure_name="{ch.doc_title}" filename="{ch.filename}" '
            f'section="{ch.section_heading}" page="{ch.page_number}" relevance="{ch.score:.3f}">\n'
            f"{ch.content}\n"
            f"</source>"
        )
    blocks.append("</retrieved_sources>")
    return "\n".join(blocks)


def _coerce_value_to_formatted_text(val: object, numbered: bool = False, bullet: str = "•") -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, list):
        lines: list[str] = []
        for idx, item in enumerate(val, start=1):
            if isinstance(item, dict):
                parts = [f"{k}: {v}" for k, v in item.items() if v is not None]
                prefix = f"{idx}. " if numbered else f"{bullet} "
                if parts:
                    lines.append(f"{prefix}{parts[0]}")
                    for p in parts[1:]:
                        lines.append(f"  ◦ {p}")
            else:
                text = str(item).strip()
                if text:
                    prefix = f"{idx}. " if numbered else f"{bullet} "
                    lines.append(f"{prefix}{text}")
        return "\n".join(lines).strip()
    if isinstance(val, dict):
        return "\n".join(f"{bullet} {k}: {v}" for k, v in val.items() if v is not None).strip()
    return str(val).strip()


def _extract_raw_json_dict(raw_text: str) -> dict | None:
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


def _extract_json_array(raw_text: str) -> list[str] | None:
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        return None
    return None


def _extract_json_payload(raw_text: str) -> dict[str, str] | None:
    parsed = _extract_raw_json_dict(raw_text)
    if not parsed:
        return None
    numbered_keys = {"criteria", "recommendation"}
    checklist_keys = {"verification_evidence"}
    out: dict[str, str] = {}
    for k, v in parsed.items():
        lk = str(k).lower()
        if v is None or lk == "annex":
            continue
        if lk in checklist_keys:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=False, bullet="☐")
        elif lk in numbered_keys:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=True, bullet="•")
        else:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=False, bullet="•")
    return out


def _extract_annex_payload(raw_text: str) -> tuple[str, list[str], list[list[str]]]:
    parsed = _extract_raw_json_dict(raw_text)
    if not parsed:
        return "", [], []
    annex = parsed.get("annex")
    if not isinstance(annex, dict):
        return "", [], []
    title = str(annex.get("title") or "Annex Schedule").strip()
    raw_cols = annex.get("columns")
    raw_rows = annex.get("rows")
    if not isinstance(raw_cols, list) or not isinstance(raw_rows, list) or not raw_cols or not raw_rows:
        return "", [], []
    cols = [str(c).strip() for c in raw_cols if str(c).strip()]
    if not cols:
        return "", [], []
    rows: list[list[str]] = []
    for r in raw_rows:
        if isinstance(r, list):
            vals = [str(x).strip() if x is not None else "" for x in r[: len(cols)]]
            while len(vals) < len(cols):
                vals.append("")
            if any(vals):
                rows.append(vals)
        elif isinstance(r, dict):
            vals = [str(r.get(c, "")).strip() for c in cols]
            if any(vals):
                rows.append(vals)
    if not rows:
        return "", [], []
    return title, cols, rows


def _extract_labeled_sections(raw_text: str) -> dict[str, str]:
    """Fallback line-by-line parser if an LLM returns labeled headings instead of JSON."""
    header_map = [
        ("condition", r"condition"),
        ("criteria", r"criteria"),
        ("root_cause", r"root\s*cause"),
        ("risk_type", r"risk\s*type"),
        ("risk_severity", r"risk\s*/?\s*severity(?:\s*level)?"),
        ("control_gap", r"control\s*gap(?:\s*classification)?"),
        ("potential_impact", r"potential\s*impact(?:\s*/?\s*exposure)?"),
        ("recommendation", r"recommendation(?:\s*(?:&|and)\s*action\s*plan)?"),
        ("verification_evidence", r"verification\s*evidence(?:\s*for\s*closure)?"),
    ]
    combined = "|".join(f"(?P<{k}>{pat})" for k, pat in header_map)
    header_re = re.compile(
        rf"^\s*(?:[^\w\s]\s*)?(?:\d+\.\s*)?\*{{0,2}}(?:{combined})\*{{0,2}}\s*(?::\s*(.*))?$",
        re.IGNORECASE,
    )

    extracted: dict[str, list[str]] = {}
    current_key: str | None = None
    for line in raw_text.splitlines():
        m = header_re.match(line)
        if m:
            for k, _ in header_map:
                if m.group(k) is not None:
                    current_key = k
                    extracted.setdefault(current_key, [])
                    inline = (m.group(m.lastindex) or "").strip() if m.lastindex else ""
                    if inline:
                        extracted[current_key].append(inline)
                    break
        elif current_key is not None:
            extracted[current_key].append(line)

    return {k: "\n".join(v).strip() for k, v in extracted.items() if "\n".join(v).strip()}


def _normalize_severity(raw_sev: str) -> str:
    s = raw_sev.strip()
    if not s:
        return "Medium — Impact requires management review."
    m = re.match(r"^(High|Medium|Low)\b(.*)$", s, re.IGNORECASE | re.DOTALL)
    if m:
        level = m.group(1).capitalize()
        rest = m.group(2).lstrip(" :-–—").strip()
        return f"{level} — {rest}" if rest else level
    return s


def _infer_finding_title(condition: str, area: str) -> str:
    txt = " ".join((condition or "").split()).strip()
    if not txt:
        return re.sub(r"^\d+\.\s*", "", area).strip()
    first_clause = re.split(r"[.;:\n]", txt)[0].strip()
    words = first_clause.split()
    if len(words) > 9:
        first_clause = " ".join(words[:9])
    return first_clause[:90]


def _infer_action_owner(recommendation: str, area: str) -> str:
    m = re.search(r"Owner(?:\s*Role)?\s*:\s*([^\n;•◦]+)", recommendation or "", re.IGNORECASE)
    if m:
        return m.group(1).strip()[:80]
    area_owners = {
        1: "Branch Operations Manager",
        2: "Branch Manager / Chief Cashier",
        3: "Branch Operations Manager",
        4: "Digital Channels Lead",
        5: "Branch Accountant / Finance",
        6: "Branch Operations Manager",
        7: "ATM Custodian Lead",
        8: "Compliance & KYC Officer",
        9: "Credit Administration Manager",
        10: "Trade Operations Manager",
        11: "IT Security & Branch Manager",
    }
    for spec in AUDIT_AREA_SPECS:
        if spec.name == area:
            return area_owners.get(spec.index, "Branch / Department Manager")
    return "Branch / Department Manager"


def _infer_due_date(raw_date: str, severity: str) -> str:
    cleaned = (raw_date or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return cleaned
    sev_low = (severity or "").lower()
    days = 7 if sev_low.startswith("high") else (30 if sev_low.startswith("low") else 21)
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")


class AuditEngine:
    """Orchestrates multi-query retrieval, smart clarification, 2-pass verification, and 9-section audit analysis."""

    def __init__(
        self,
        store: KnowledgeBaseStore,
        llm: LLMProvider,
        top_k: int = 8,
        min_relevance_score: float = 0.04,
        logger: logging.Logger | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.top_k = top_k
        self.min_relevance_score = min_relevance_score
        self.logger = logger or logging.getLogger("bank_audit_bot")

    def _rule_expand_banking_queries(self, finding: str) -> list[str]:
        """Instant 0ms deterministic banking synonym expansion before touching any LLM."""
        low = finding.lower()
        queries = [finding]
        rules: list[tuple[tuple[str, ...], str]] = [
            (("shortage", "surplus", "overage", "teller cash", "cse"), "teller cash shortage surplus CSE cash supervisor system suspense balancing"),
            (("cash limit", "holding limit", "overnight", "vault", "cash box"), "teller cash holding limit vault dual custody EOD cash box"),
            (("signature", "specimen", "mandate", "transfer", "withdrawal"), "customer signature verification specimen mandate authorization maker checker"),
            (("rtgs", "ats", "swift", "remittance"), "RTGS transfer authorization dual control signature NBE payment"),
            (("gl", "suspense", "reconcil", "outstanding"), "general ledger suspense account reconciliation aging clearance"),
            (("loan", "credit", "collateral", "disburse", "staff loan", "facility"), "credit facility approval collateral valuation disbursement NBE directive"),
            (("liquidity", "reserve", "nbe", "cash ratio"), "liquidity ratio reserve requirement NBE directive reporting"),
            (("atm", "card", "pos", "dispense"), "ATM cash loading reconciliation journal custodian dual control"),
        ]
        for triggers, expansion in rules:
            if any(t in low for t in triggers):
                queries.append(expansion)
        return queries[:4]

    def _expand_banking_queries(self, finding: str) -> list[str]:
        """Generate banking-terminology synonym queries to improve recall across procedures & NBE directives."""
        queries = self._rule_expand_banking_queries(finding)
        try:
            raw = self.llm.generate(
                system_prompt=EXPAND_QUERY_PROMPT,
                user_prompt=f"AUDITOR OBSERVATION:\n{finding}",
                temperature=0.0,
            )
            extras = _extract_json_array(raw)
            if extras:
                for q in extras[:3]:
                    if q.lower() not in {x.lower() for x in queries}:
                        queries.append(q)
        except Exception as exc:
            self.logger.debug("Query expansion skipped (%s)", exc)
        return queries[:5]

    def _verify_grounding_pass(
        self,
        finding: str,
        draft_criteria: str,
        chunks: list[RetrievedChunk],
    ) -> str:
        """2nd-pass citation verifier strictly checking cited procedures/pages/limits against retrieved chunks."""
        if not chunks or not draft_criteria or "policy reference not found" in draft_criteria.lower():
            return draft_criteria

        sources_xml = _format_retrieved_sources(chunks)
        prompt = (
            f"AUDITOR FINDING:\n{finding}\n\n"
            f"DRAFT CRITERIA:\n{draft_criteria}\n\n"
            f"{sources_xml}\n\n"
            "Verify and refine DRAFT CRITERIA strictly against <retrieved_sources>."
        )
        try:
            raw = self.llm.generate(
                system_prompt=VERIFY_GROUNDING_PROMPT,
                user_prompt=prompt,
                temperature=0.0,
            )
            data = _extract_raw_json_dict(raw)
            if data and isinstance(data.get("verified_criteria"), str) and data["verified_criteria"].strip():
                verified = data["verified_criteria"].strip()
                return NO_POLICY_MESSAGE if "policy reference not found" in verified.lower() else verified
        except Exception as exc:
            self.logger.debug("Citation verification fallback (%s)", exc)
        return draft_criteria

    def check_clarification(self, finding: str) -> ClarificationRequest | None:
        """Ask a smart multiple-choice clarification ONLY when an auditor's query is truly vague/ambiguous."""
        words = finding.split()
        # Skip clarification whenever the auditor has already provided a clear/detailed explanation
        if len(words) >= 14:
            return None

        # Also skip if the query already clearly names specific transaction/control context
        specific_signals = (
            "rtgs", "account to account", "account-to-account", "gl ", "to gl",
            "housing loan", "vehicle loan", "emergency loan", "staff loan",
            "teller drawer", "cse ", "vault", "atm", "corporate", "individual",
            "etb", "birr", "usd", "days", "edition", "directive", "section",
        )
        low = finding.lower()
        if len(words) >= 8 and any(sig in low for sig in specific_signals):
            return None

        preview_chunks = self.store.search(
            finding,
            top_k=min(8, max(self.top_k, 6)),
            min_score=self.min_relevance_score,
        )
        sources_xml = _format_retrieved_sources(preview_chunks)
        prompt = (
            f"AUDITOR INPUT:\n{finding}\n\n"
            f"{sources_xml}\n\n"
            "Should we ask the auditor a quick clickable multiple-choice clarification question first?"
        )
        try:
            raw = self.llm.generate(
                system_prompt=CLARIFY_SYSTEM_PROMPT,
                user_prompt=prompt,
                temperature=0.0,
            )
            data = _extract_raw_json_dict(raw)
            if not data or not data.get("needs_clarification"):
                return None

            question = str(data.get("question") or "").strip()
            raw_choices = data.get("choices") or []
            if not isinstance(raw_choices, list):
                return None
            choices = [str(c).strip()[:40] for c in raw_choices if str(c).strip()][:5]
            if not question or len(choices) < 2:
                return None
            return ClarificationRequest(
                original_finding=finding,
                question=question,
                choices=choices,
            )
        except Exception as exc:
            self.logger.warning("Clarification classifier skipped (%s)", exc)
            return None

    def analyze_or_clarify(
        self,
        auditor_input: str,
        allow_clarification: bool = True,
    ) -> ClarificationRequest | AuditReport:
        finding = auditor_input.strip()
        if not finding:
            raise ValueError("Audit finding description cannot be empty.")

        if allow_clarification:
            clar = self.check_clarification(finding)
            if clar is not None:
                return clar

        return self.analyze_finding(finding)

    def analyze_finding(
        self,
        auditor_input: str,
        deep_dive: bool = False,
    ) -> AuditReport:
        finding = auditor_input.strip()
        if not finding:
            raise ValueError("Audit finding description cannot be empty.")

        fast_queries = self._rule_expand_banking_queries(finding)
        k = max(self.top_k, 12) if deep_dive else self.top_k
        min_sc = 0.03 if deep_dive else self.min_relevance_score
        chunks = self.store.search_multi(
            fast_queries,
            top_k=k,
            min_score=min_sc,
            stitch_neighbors=True,
        )
        # Only pay an extra LLM query-expansion round-trip if deterministic expansion found sparse hits
        if len(chunks) < 3 or deep_dive:
            llm_queries = self._expand_banking_queries(finding)
            if len(llm_queries) > len(fast_queries):
                chunks = self.store.search_multi(
                    llm_queries,
                    top_k=k,
                    min_score=min_sc,
                    stitch_neighbors=True,
                )

        sources_xml = _format_retrieved_sources(chunks)
        user_prompt = (
            f"AUDITOR FINDING / OBSERVED CASE:\n{finding}\n\n"
            f"{sources_xml}\n\n"
            "Produce the 9-section Internal Audit analysis JSON strictly following the grounding, "
            "cross-edition/NBE hierarchy, and bullet/numbering rules."
        )

        raw_response = self.llm.generate(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
        )

        parsed = _extract_json_payload(raw_response) or _extract_labeled_sections(raw_response)
        annex_title, annex_cols, annex_rows = _extract_annex_payload(raw_response)

        condition = parsed.get("condition") or finding
        criteria = parsed.get("criteria") or NO_POLICY_MESSAGE
        root_cause = parsed.get("root_cause") or "• Control weakness or failure to enforce established operational procedures."
        risk_type = parsed.get("risk_type") or "Operational Risk & Compliance / Regulatory Risk"
        risk_severity = _normalize_severity(parsed.get("risk_severity", ""))
        control_gap = parsed.get("control_gap") or "Operating Effectiveness Failure — Existing control procedure was not consistently executed or verified."
        potential_impact = parsed.get("potential_impact") or "• Potential financial exposure, control breakdown, and regulatory non-compliance if unaddressed."
        recommendation = parsed.get("recommendation") or (
            "1. Investigate root cause and remediate the control gap.\n"
            "  ◦ Owner Role: Branch / Department Manager\n"
            "  ◦ Target Timeline: 30 days"
        )
        verification_evidence = parsed.get("verification_evidence") or (
            "☐ Signed management remediation memo\n"
            "☐ Updated control logs/registers and sample follow-up transaction testing"
        )

        if not chunks:
            criteria = NO_POLICY_MESSAGE
        elif "policy reference not found" in criteria.lower():
            criteria = NO_POLICY_MESSAGE
        else:
            criteria = self._verify_grounding_pass(finding, criteria, chunks)

        combined_hint = f"{finding}\n{condition}\n{criteria}"
        audit_area = normalize_audit_area(parsed.get("audit_area", ""), text_hint=combined_hint)
        finding_title = (parsed.get("finding_title") or "").strip() or _infer_finding_title(condition, audit_area)
        exposure_etb = infer_exposure_etb(
            parsed.get("exposure_etb"),
            text_hint=f"{finding}\n{condition}",
            annex_columns=annex_cols,
            annex_rows=annex_rows,
        )
        action_owner = (parsed.get("action_owner") or "").strip() or _infer_action_owner(recommendation, audit_area)
        target_due_date = _infer_due_date(parsed.get("target_due_date", ""), risk_severity)
        follow_up_status = normalize_follow_up_status(parsed.get("follow_up_status", ""), text_hint=finding)
        mgmt_response = (parsed.get("mgmt_response") or "").strip() or (
            "Remediated and verified during audit." if follow_up_status == "Rectified" else "Pending management response & remediation."
        )

        return AuditReport(
            condition=condition,
            criteria=criteria,
            root_cause=root_cause,
            risk_type=risk_type,
            risk_severity=risk_severity,
            control_gap=control_gap,
            potential_impact=potential_impact,
            recommendation=recommendation,
            verification_evidence=verification_evidence,
            retrieved_chunks=chunks,
            annex_title=annex_title,
            annex_columns=annex_cols,
            annex_rows=annex_rows,
            audit_area=audit_area,
            finding_title=finding_title,
            exposure_etb=exposure_etb,
            action_owner=action_owner,
            target_due_date=target_due_date,
            follow_up_status=follow_up_status,
            mgmt_response=mgmt_response,
        )

    def synthesize_executive_summary(
        self,
        findings_data: list[dict[str, object]],
        metadata: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """Generate grounded executive narrative, rating rationale, and conclusion for the Formal Management Report."""
        meta = metadata or {}
        if not findings_data:
            return {"executive_narrative": "", "conclusion_narrative": ""}
        compact_lines = []
        for idx, f in enumerate(findings_data[:40], 1):
            compact_lines.append(
                f"{idx}. [{f.get('id', f'FND-{idx:03d}')}] ({f.get('area', '')}) {f.get('title', '')} | "
                f"Severity={f.get('severity', '')} | Status={f.get('status', '')} | Exposure=ETB {f.get('exposure', 0):,} | "
                f"Condition={str(f.get('condition', ''))[:160]}"
            )
        prompt = (
            f"AUDITED ENTITY: {meta.get('entity_name', 'Head Office & Branch Operations')}\n"
            f"AUDIT PERIOD: {meta.get('audit_period', 'Current Audit Cycle')}\n"
            f"FINDINGS:\n" + "\n".join(compact_lines) + "\n\n"
            "Write a concise, objective C-suite Executive Summary narrative (identifying 3-4 systemic control themes citing exact FND IDs) "
            "and an Overall Conclusion paragraph strictly grounded in these findings.\n"
            "Respond ONLY with JSON: {\"executive_narrative\": \"...\", \"conclusion_narrative\": \"...\"}"
        )
        try:
            raw = self.llm.generate(
                system_prompt="You are a Chief Audit Executive writing an IIA GIAS 2024 Executive Summary strictly from the supplied findings. Never invent new numbers or findings.",
                user_prompt=prompt,
                temperature=0.1,
            )
            parsed = _extract_raw_json_dict(raw)
            if parsed:
                return {
                    "executive_narrative": str(parsed.get("executive_narrative") or "").strip(),
                    "conclusion_narrative": str(parsed.get("conclusion_narrative") or "").strip(),
                }
        except Exception as exc:
            self.logger.debug("Executive summary LLM synthesis skipped (%s)", exc)
        return {"executive_narrative": "", "conclusion_narrative": ""}

    def draft_management_memo(self, report: AuditReport) -> str:
        """Convert an AuditReport into a formal Management Audit Observation Memo strictly from verified citations."""
        prompt = (
            f"VERIFIED AUDIT REPORT:\n{report.to_plain_text()}\n\n"
            "Draft a concise, formal Internal Audit Observation & Management Response Memo in plain text with clean headings and bullets."
        )
        return self.llm.generate(
            system_prompt=MEMO_SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.1,
        ).strip()
