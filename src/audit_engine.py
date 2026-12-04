"""Core RAG & Banking Internal Audit Analysis Engine with strict 5-section enforcement."""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass

from .llm_client import LLMProvider
from .vector_store import KnowledgeBaseStore, RetrievedChunk

NO_POLICY_MESSAGE = "Policy reference not found in uploaded documents."

SYSTEM_PROMPT = """You are a Senior Banking Internal Audit Specialist assisting a bank's Internal Audit Department.
Your job is to analyze an auditor's field observation / finding against ONLY the bank policies, SOPs, and regulatory directives provided in <retrieved_sources>.

CRITICAL GROUNDING & ACCURACY RULES:
1. For the "criteria" field, you MUST rely STRICTLY and EXCLUSIVELY on the <retrieved_sources> provided in the prompt.
2. Every citation in "criteria" MUST include the exact Document Title, Section/Article, and Page Number as stated in the source metadata (for example: "Branch Cash Operations SOP — Section 4.2: Teller Cash Holding Limits, Page 3").
3. Do NOT cite, recall, or invent any external laws, central bank directives, Basel standards, limits, or internal rules that do not appear in <retrieved_sources>.
4. If <retrieved_sources> is empty OR none of the provided excerpts contain a rule/policy/directive applicable to the finding, set "criteria" strictly to:
   "Policy reference not found in uploaded documents."
5. Do NOT include customer PII or fabricate numbers/dates not present in the auditor's input or <retrieved_sources>.
6. Be concise, objective, factual, and audit-grade.

OUTPUT FORMAT RULES:
Respond with ONLY a single valid JSON object (no markdown fences, no commentary outside JSON) containing strictly these 5 string keys:
{
  "condition": "Clear, factual summary of the issue observed based solely on the auditor's input.",
  "criteria": "Exact citations of the violated policy, SOP, or directive from <retrieved_sources> (Document Title, Section/Article, Page Number, and the specific rule/limit), OR exactly 'Policy reference not found in uploaded documents.' if not covered.",
  "root_cause": "The underlying control weakness, supervision lapse, system gap, or process failure that allowed the issue to occur.",
  "risk_severity": "High | Medium | Low — followed by a brief justification covering financial, operational, and compliance/regulatory impact.",
  "recommendation": "Practical, actionable, time-bound remediation steps for management to fix the issue and prevent recurrence."
}
"""


@dataclass
class AuditReport:
    condition: str
    criteria: str
    root_cause: str
    risk_severity: str
    recommendation: str
    retrieved_chunks: list[RetrievedChunk]

    def to_telegram_html(self) -> str:
        """Render strictly the 5 required sections using safe Telegram HTML."""
        return (
            f"<b>1. Condition</b>\n{html.escape(self.condition)}\n\n"
            f"<b>2. Criteria</b>\n{html.escape(self.criteria)}\n\n"
            f"<b>3. Root Cause</b>\n{html.escape(self.root_cause)}\n\n"
            f"<b>4. Risk / Severity Level</b>\n{html.escape(self.risk_severity)}\n\n"
            f"<b>5. Recommendation</b>\n{html.escape(self.recommendation)}"
        )

    def to_plain_text(self) -> str:
        return (
            f"1. Condition\n{self.condition}\n\n"
            f"2. Criteria\n{self.criteria}\n\n"
            f"3. Root Cause\n{self.root_cause}\n\n"
            f"4. Risk / Severity Level\n{self.risk_severity}\n\n"
            f"5. Recommendation\n{self.recommendation}"
        )


def _format_retrieved_sources(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "<retrieved_sources>\nNONE (No matching policy excerpts were found in the uploaded documents.)\n</retrieved_sources>"

    blocks = ["<retrieved_sources>"]
    for idx, ch in enumerate(chunks, start=1):
        blocks.append(
            f'<source id="{idx}" document_title="{ch.doc_title}" filename="{ch.filename}" '
            f'section="{ch.section_heading}" page="{ch.page_number}" relevance="{ch.score:.3f}">\n'
            f"{ch.content}\n"
            f"</source>"
        )
    blocks.append("</retrieved_sources>")
    return "\n".join(blocks)


def _extract_json_payload(raw_text: str) -> dict[str, str] | None:
    cleaned = raw_text.strip()
    # Strip optional markdown code fences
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
    """Fallback parser if an LLM returns labeled headings instead of JSON."""
    patterns = {
        "condition": r"(?:^|\n)\s*(?:\d+\.\s*)?\*{0,2}Condition\*{0,2}\s*:?\s*(.*?)(?=(?:\n\s*(?:\d+\.\s*)?\*{0,2}Criteria\*{0,2}\s*:?)|\Z)",
        "criteria": r"(?:^|\n)\s*(?:\d+\.\s*)?\*{0,2}Criteria\*{0,2}\s*:?\s*(.*?)(?=(?:\n\s*(?:\d+\.\s*)?\*{0,2}Root\s*Cause\*{0,2}\s*:?)|\Z)",
        "root_cause": r"(?:^|\n)\s*(?:\d+\.\s*)?\*{0,2}Root\s*Cause\*{0,2}\s*:?\s*(.*?)(?=(?:\n\s*(?:\d+\.\s*)?\*{0,2}Risk\s*/?\s*Severity(?:\s*Level)?\*{0,2}\s*:?)|\Z)",
        "risk_severity": r"(?:^|\n)\s*(?:\d+\.\s*)?\*{0,2}Risk\s*/?\s*Severity(?:\s*Level)?\*{0,2}\s*:?\s*(.*?)(?=(?:\n\s*(?:\d+\.\s*)?\*{0,2}Recommendation\*{0,2}\s*:?)|\Z)",
        "recommendation": r"(?:^|\n)\s*(?:\d+\.\s*)?\*{0,2}Recommendation\*{0,2}\s*:?\s*(.*)\Z",
    }
    extracted: dict[str, str] = {}
    for key, pat in patterns.items():
        m = re.search(pat, raw_text, re.DOTALL | re.IGNORECASE)
        if m:
            extracted[key] = m.group(1).strip()
    return extracted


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
    """Orchestrates retrieval from banking PDFs and strict 5-section audit analysis."""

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
            "Produce the 5-section Internal Audit analysis JSON strictly following the grounding rules."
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
        risk_severity = _normalize_severity(parsed.get("risk_severity", ""))
        recommendation = parsed.get("recommendation") or "Management should investigate the root cause, remediate the control gap, and enforce compliance monitoring."

        # Hard programmatic safeguard: never allow cited criteria when retrieval returned nothing
        if not chunks:
            criteria = NO_POLICY_MESSAGE
        elif "policy reference not found" in criteria.lower():
            criteria = NO_POLICY_MESSAGE

        return AuditReport(
            condition=condition,
            criteria=criteria,
            root_cause=root_cause,
            risk_severity=risk_severity,
            recommendation=recommendation,
            retrieved_chunks=chunks,
        )
