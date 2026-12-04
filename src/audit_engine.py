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
from dataclasses import dataclass

from .llm_client import LLMProvider
from .vector_store import KnowledgeBaseStore, RetrievedChunk

NO_POLICY_MESSAGE = "Policy reference not found in uploaded documents."

EXPAND_QUERY_PROMPT = """You are a Banking Internal Audit Search Strategist.
Given an auditor's observation, generate 3 concise alternative search queries using formal banking terminology, policy terms, and Ethiopian/NBE regulatory terms so hybrid search finds every relevant clause across bank procedures and NBE directives.

Examples:
- "transfer without securing signature" -> ["customer signature verification account transfer dual control", "RTGS outgoing funds transfer authorization maker checker", "account to GL voucher signature specimen verification"]
- "teller cash shortage" -> ["teller cash holding limit vault dual custody EOD reconciliation", "cash shortage excess overage reporting branch manager", "teller drawer limit surprise cash count variance"]

Respond with ONLY a JSON array of 3 strings (no markdown, no explanation):
["query 1", "query 2", "query 3"]"""

CLARIFY_SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Assistant.
Before generating a formal audit report, examine the auditor's observation and the retrieved banking policy excerpts (<retrieved_sources>).

Determine whether the auditor's observation is AMBIGUOUS or UNDERSPECIFIED in a way that materially changes which bank procedure, threshold, approval authority, or regulatory directive applies.

Examples of UNDERSPECIFIED observations that NEED a quick multiple-choice clarification:
- "transfer without securing signature" -> Could be Account-to-Account Transfer, RTGS / Outgoing Transfer, Account-to-GL Transfer, or Cheque / Cash Transfer.
- "loan approved without collateral" -> Could be Staff Housing Loan, Staff Vehicle Loan, Personal / Emergency Loan, or Commercial Credit Facility.
- "cash shortage at branch" -> Could be Teller Cash Shortage, Vault / Cash Custodian Shortage, or ATM Cash Shortage.
- "account opened with missing KYC" -> Could be Individual Savings Account, Corporate / Business Account, Minor / Joint Account, or Foreign Currency Account.

Examples that do NOT need clarification (set needs_clarification=false):
- The auditor already named the specific transaction/loan/control type and context (e.g., "RTGS transfer of Birr 500,000 processed without customer signature", "Staff housing loan approved for employee with 1 year service").
- A specific policy lookup question or follow-up modifier referencing an already-specified case.

Respond with ONLY a valid JSON object (no markdown fences):
If clear enough to analyze immediately:
{"needs_clarification": false}

If clarification will make the audit citation significantly more accurate:
{
  "needs_clarification": true,
  "question": "Concise, intelligent 1-2 sentence question asking the auditor to specify the exact case (referencing relevant procedure(s) seen in <retrieved_sources> if applicable).",
  "choices": ["Option 1 (max 36 chars)", "Option 2", "Option 3", "Option 4"]
}
Provide 3 to 5 distinct, practical banking choices derived from <retrieved_sources> and standard banking operations."""

SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Specialist assisting a bank's Internal Audit Department (aligned with IIA Global Internal Audit Standards and Basel principles).
Your job is to analyze an auditor's field observation / finding against ONLY the bank policies, SOPs, and regulatory directives provided in <retrieved_sources>.

CRITICAL GROUNDING & ACCURACY RULES:
1. For the "criteria" field, you MUST rely STRICTLY and EXCLUSIVELY on the <retrieved_sources> provided in the prompt.
2. Every citation in "criteria" MUST clearly state the FULL official Procedure, Policy, or NBE Directive Name including its Edition or Directive Number (for example: "Branch Operations Procedure (Second Edition) — Section 4.2: Teller Cash Holding Limits, Page 15", "Credit Procedure (Edition 3) — Article 7.1, Page 22", or "NBE Directive No. SBB/xx/xxxx — Article 5, Page 3"), followed by Section/Article, Page Number, and the exact rule. NEVER use vague abbreviations or unknown short codes.
3. CROSS-EDITION & REGULATORY HIERARCHY:
   - If BOTH an NBE Directive and an internal Bank Procedure appear in <retrieved_sources>, cite BOTH clearly and explicitly note that the NBE Directive takes regulatory precedence (highlighting whichever limit/control is stricter).
   - If multiple Editions of the same procedure appear (e.g., Edition 1 vs. Edition 2 or 3), explicitly distinguish both editions and highlight the superseding/latest edition's requirement.
   - Extract exact numeric limits, approval levels, timelines, percentages, and exceptions verbatim from <retrieved_sources>.
4. Do NOT cite, recall, or invent any external laws, central bank directives, Basel standards, limits, or internal rules that do not appear in <retrieved_sources>.
5. If <retrieved_sources> is empty OR none of the provided excerpts contain a rule/policy/directive applicable to the finding, set "criteria" strictly to:
   "Policy reference not found in uploaded documents."
6. Do NOT include customer PII or fabricate numbers/dates not present in the auditor's input or <retrieved_sources>.
7. Be concise, objective, factual, and audit-grade.

FORMATTING RULES (USE CLEAN NUMBERS & DISTINCT BULLETS):
- Use numbered lists (1., 2., 3.) and distinct sub-bullets (• and ◦) inside multi-point sections so the report is crisp and executive-ready:
  • In "criteria": If multiple rules/clauses apply, number each criterion (1., 2., ...) with indented "•" sub-bullets for Official Document/Edition, Section/Page, and Specific Requirement / Threshold.
  • In "root_cause": Use "•" bullets for primary and contributing control weaknesses.
  • In "potential_impact": Use "•" bullets for Financial, Regulatory/Compliance, and Operational/Reputational impact.
  • In "recommendation": Number each suggestion/action item (1., 2., 3.) with indented "◦" sub-bullets for Action, Responsible Owner Role, and Target Timeline.
  • In "verification_evidence": Use "☐" checklist bullets for each specific document, register, or system report to inspect.

OUTPUT FORMAT RULES:
Respond with ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) containing strictly these 9 string keys:
{
  "condition": "Clear, factual summary of the issue observed based solely on the auditor's input.",
  "criteria": "Numbered/bulleted exact citations with FULL Procedure / Policy / NBE Directive Name (and Edition/Number), Section/Article, Page Number, and exact limits/rules from <retrieved_sources>, OR exactly 'Policy reference not found in uploaded documents.' if not covered.",
  "root_cause": "Bulleted underlying control weaknesses, supervision lapses, or process gaps.",
  "risk_type": "Primary and (if applicable) secondary banking risk category from: Credit Risk, Operational Risk, Compliance / Regulatory Risk, AML / CFT & Financial Crime Risk, Fraud / Internal Control Risk, Liquidity / Market Risk, IT / Cybersecurity Risk, Governance / Reputational Risk.",
  "risk_severity": "High | Medium | Low — followed by brief bulleted or concise justification covering financial, operational, and compliance/regulatory impact.",
  "control_gap": "Classify strictly as one of: Design Gap (missing/inadequate policy or control) | Operating Effectiveness Failure (control exists but was bypassed or not executed) | Management Override — plus 1 short explanatory sentence.",
  "potential_impact": "Bulleted financial loss exposure, regulatory sanction/penalty risk, misstatement, or customer/reputational consequence if unaddressed.",
  "recommendation": "Numbered practical remediation suggestions (1., 2., 3.) with ◦ Action, ◦ Owner Role, and ◦ Target Timeline sub-bullets.",
  "verification_evidence": "Checklist (☐ ...) of specific documentary or system evidence Internal Audit should inspect during follow-up testing to close the finding."
}
"""

VERIFY_GROUNDING_PROMPT = """You are a Strict Internal Audit Citation Verifier.
Compare the DRAFT CRITERIA against ONLY the verbatim <retrieved_sources>.

Your job:
1. Verify every Document/Procedure Name, Edition/Directive Number, Section/Article, Page Number, and numeric limit/threshold in DRAFT CRITERIA exists in <retrieved_sources>.
2. Remove or correct ANY detail, number, or rule NOT explicitly supported by <retrieved_sources>.
3. If <retrieved_sources> contains an important exact limit, exception, or NBE Directive / newer Edition rule directly relevant to the finding that the draft omitted, add it with exact Document Name, Section, and Page Number.
4. Keep clean numbered/bulleted formatting (1., 2., •). If no source actually supports the finding, output "Policy reference not found in uploaded documents."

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
    retrieved_chunks: list[RetrievedChunk]

    def to_telegram_html(self) -> str:
        """Render strictly the 9 structured banking audit sections using safe Telegram HTML."""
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
        if v is None:
            continue
        if lk in checklist_keys:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=False, bullet="☐")
        elif lk in numbered_keys:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=True, bullet="•")
        else:
            out[lk] = _coerce_value_to_formatted_text(v, numbered=False, bullet="•")
    return out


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

    def _expand_banking_queries(self, finding: str) -> list[str]:
        """Generate banking-terminology synonym queries to improve recall across procedures & NBE directives."""
        queries = [finding]
        try:
            raw = self.llm.generate(
                system_prompt=EXPAND_QUERY_PROMPT,
                user_prompt=f"AUDITOR OBSERVATION:\n{finding}",
                temperature=0.0,
            )
            extras = _extract_json_array(raw)
            if extras:
                for q in extras[:3]:
                    if q.lower() != finding.lower():
                        queries.append(q)
        except Exception as exc:
            self.logger.debug("Query expansion skipped (%s)", exc)
        return queries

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
        """Ask a smart multiple-choice clarification when an auditor's query is underspecified."""
        words = finding.split()
        if len(words) >= 24:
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

        queries = self._expand_banking_queries(finding)
        k = max(self.top_k, 12) if deep_dive else self.top_k
        chunks = self.store.search_multi(
            queries,
            top_k=k,
            min_score=0.03 if deep_dive else self.min_relevance_score,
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
