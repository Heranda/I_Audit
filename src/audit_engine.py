"""Core RAG & Banking Internal Audit Analysis Engine with strict 9-section audit structure."""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass

from .llm_client import LLMProvider
from .vector_store import KnowledgeBaseStore, RetrievedChunk

NO_POLICY_MESSAGE = "Policy reference not found in uploaded documents."

SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Specialist assisting a bank's Internal Audit Department (aligned with IIA Global Internal Audit Standards and Basel principles).
Your job is to analyze an auditor's field observation / finding against ONLY the bank policies, SOPs, and regulatory directives provided in <retrieved_sources>.

CRITICAL GROUNDING & ACCURACY RULES:
1. For the "criteria" field, you MUST rely STRICTLY and EXCLUSIVELY on the <retrieved_sources> provided in the prompt.
2. Every citation in "criteria" MUST clearly state the FULL official Procedure, Policy, or NBE Directive Name including its Edition or Directive Number (for example: "Branch Operations Procedure (Second Edition) — Section 4.2: Teller Cash Holding Limits, Page 15", "Credit Procedure (Edition 3) — Article 7.1, Page 22", or "NBE Directive No. SBB/xx/xxxx — Article 5, Page 3"), followed by Section/Article, Page Number, and the exact rule. NEVER use vague abbreviations or unknown short codes.
3. Do NOT cite, recall, or invent any external laws, central bank directives, Basel standards, limits, or internal rules that do not appear in <retrieved_sources>.
4. If <retrieved_sources> is empty OR none of the provided excerpts contain a rule/policy/directive applicable to the finding, set "criteria" strictly to:
   "Policy reference not found in uploaded documents."
5. Do NOT include customer PII or fabricate numbers/dates not present in the auditor's input or <retrieved_sources>.
6. Be concise, objective, factual, and audit-grade.

OUTPUT FORMAT RULES:
Respond with ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) containing strictly these 9 string keys:
{
  "condition": "Clear, factual summary of the issue observed based solely on the auditor's input.",
  "criteria": "Exact citations with FULL Procedure / Policy / NBE Directive Name (and Edition/Number), Section/Article, Page Number, and the specific rule from <retrieved_sources>, OR exactly 'Policy reference not found in uploaded documents.' if not covered.",
  "root_cause": "The underlying control weakness, supervision lapse, system gap, or process failure that allowed the issue to occur.",
  "risk_type": "Primary and (if applicable) secondary banking risk category from: Credit Risk, Operational Risk, Compliance / Regulatory Risk, AML / CFT & Financial Crime Risk, Fraud / Internal Control Risk, Liquidity / Market Risk, IT / Cybersecurity Risk, Governance / Reputational Risk.",
  "risk_severity": "High | Medium | Low — followed by a brief justification covering financial, operational, and compliance/regulatory impact.",
  "control_gap": "Classify strictly as one of: Design Gap (missing/inadequate policy or control) | Operating Effectiveness Failure (control exists but was bypassed or not executed) | Management Override — plus 1 short explanatory sentence.",
  "potential_impact": "Specific financial loss exposure, regulatory sanction/penalty risk, misstatement, or customer/reputational consequence if unaddressed.",
  "recommendation": "Practical, actionable remediation steps for management to fix the issue and prevent recurrence, including suggested Responsible Owner Role (e.g., Branch Manager, Head of Credit) and Target Timeline (e.g., Immediate 0-7 days, Short-term 30 days).",
  "verification_evidence": "Specific documentary or system evidence Internal Audit should inspect during follow-up testing to confirm remediation and close the finding."
}
"""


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
    retrieved_chunks: list[RetrievedChunk]

    def to_telegram_html(self) -> str:
        """Render strictly the 9 structured banking audit sections using safe Telegram HTML."""
        return (
            f"<b>1. Condition</b>\n{html.escape(self.condition)}\n\n"
            f"<b>2. Criteria</b>\n{html.escape(self.criteria)}\n\n"
            f"<b>3. Root Cause</b>\n{html.escape(self.root_cause)}\n\n"
            f"<b>4. Risk Type</b>\n{html.escape(self.risk_type)}\n\n"
            f"<b>5. Risk / Severity Level</b>\n{html.escape(self.risk_severity)}\n\n"
            f"<b>6. Control Gap Classification</b>\n{html.escape(self.control_gap)}\n\n"
            f"<b>7. Potential Impact / Exposure</b>\n{html.escape(self.potential_impact)}\n\n"
            f"<b>8. Recommendation &amp; Action Plan</b>\n{html.escape(self.recommendation)}\n\n"
            f"<b>9. Verification Evidence for Closure</b>\n{html.escape(self.verification_evidence)}"
        )

    def to_plain_text(self) -> str:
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


def _extract_json_payload(raw_text: str) -> dict[str, str] | None:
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
            return {str(k).lower(): str(v).strip() for k, v in parsed.items() if v is not None}
    except Exception:
        return None
    return None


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
        rf"^\s*(?:\d+\.\s*)?\*{{0,2}}(?:{combined})\*{{0,2}}\s*(?::\s*(.*))?$",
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


class AuditEngine:
    """Orchestrates retrieval from banking PDFs and strict 9-section audit analysis."""

    def __init__(
        self,
        store: KnowledgeBaseStore,
        llm: LLMProvider,
        top_k: int = 6,
        min_relevance_score: float = 0.05,
        logger: logging.Logger | None = None,
    ) -> None:
        self.store = store
        self.llm = llm
        self.top_k = top_k
        self.min_relevance_score = min_relevance_score
        self.logger = logger or logging.getLogger("bank_audit_bot")

    def analyze_finding(self, auditor_input: str) -> AuditReport:
        finding = auditor_input.strip()
        if not finding:
            raise ValueError("Audit finding description cannot be empty.")

        chunks = self.store.search(
            finding,
            top_k=self.top_k,
            min_score=self.min_relevance_score,
        )

        sources_xml = _format_retrieved_sources(chunks)
        user_prompt = (
            f"AUDITOR FINDING / OBSERVED CASE:\n{finding}\n\n"
            f"{sources_xml}\n\n"
            "Produce the 9-section Internal Audit analysis JSON strictly following the grounding rules."
        )

        raw_response = self.llm.generate(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
        )

        parsed = _extract_json_payload(raw_response) or _extract_labeled_sections(raw_response)

        condition = parsed.get("condition") or finding
        criteria = parsed.get("criteria") or NO_POLICY_MESSAGE
        root_cause = parsed.get("root_cause") or "Control weakness or failure to enforce established operational procedures."
        risk_type = parsed.get("risk_type") or "Operational Risk & Compliance / Regulatory Risk"
        risk_severity = _normalize_severity(parsed.get("risk_severity", ""))
        control_gap = parsed.get("control_gap") or "Operating Effectiveness Failure — Existing control procedure was not consistently executed or verified."
        potential_impact = parsed.get("potential_impact") or "Potential financial exposure, control breakdown, and regulatory non-compliance if unaddressed."
        recommendation = parsed.get("recommendation") or "Management should investigate the root cause, assign an Action Owner, remediate the control gap within 30 days, and enforce monitoring."
        verification_evidence = parsed.get("verification_evidence") or "Signed management remediation memo, updated control logs/registers, and sample follow-up transaction testing."

        if not chunks:
            criteria = NO_POLICY_MESSAGE
        elif "policy reference not found" in criteria.lower():
            criteria = NO_POLICY_MESSAGE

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
        )
