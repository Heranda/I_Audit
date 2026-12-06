"""Deterministic narrative for the Board and management reports.

The reports are not a spreadsheet dump: every table is accompanied by an
explanation of what it shows, why it moved, what it means for the reader and what
they are being asked to do about it.  All of that prose is generated here from the
same register data as the figures — no model writes a number, no sentence can drift
away from the table it explains, and the wording is identical on every re-run of a
locked period.

Nothing in this module raises or blocks: if a data block is missing the narrative
degrades to a short factual sentence rather than failing the report.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

# --------------------------------------------------------------------------- #
# Reference tables used by the narrative and the report appendices
# --------------------------------------------------------------------------- #

SEVERITY_EXPLANATION: tuple[tuple[str, str, str], ...] = (
    (
        "Critical",
        "A control failure that could cause immediate and material loss, regulatory breach or reputational "
        "damage, or that has already done so.",
        "24 hours to the Chief Internal Audit Officer; immediate escalation to the Board Audit Committee.",
    ),
    (
        "High",
        "A significant control weakness with a credible path to material loss or a breach of NBE directives if "
        "not corrected.",
        "Reported in the current period pack; management action plan required with a dated owner.",
    ),
    (
        "Medium",
        "A control weakness that weakens assurance but is contained by compensating controls.",
        "Tracked in the follow-up register; verified at the next audit cycle.",
    ),
    (
        "Low",
        "A procedural or housekeeping weakness with limited financial consequence.",
        "Corrected by line management; recorded for trend analysis.",
    ),
    (
        "Informational",
        "An observation that improves efficiency or documentation without a control failure.",
        "Shared with management for consideration; no action plan mandatory.",
    ),
)

RATING_EXPLANATION: tuple[tuple[str, str], ...] = (
    ("Strong", "Score 85–100. Controls operate as designed; at most minor observations."),
    ("Satisfactory", "Score 70–84. Controls largely effective with isolated weaknesses that are being corrected."),
    ("Needs Improvement", "Score 55–69. Repeated or open weaknesses require a formal action plan."),
    ("Unsatisfactory", "Score 35–54. Material control weaknesses; management attention is required in the period."),
    ("Critical", "Score below 35. Pervasive failure or a critical finding; escalation to the Committee."),
    ("Not rated", "No finding has been evaluated for the branch in the reporting period."),
)

AGEING_EXPLANATION: tuple[tuple[str, str], ...] = (
    ("Not due", "Target date is still in the future — the action is on track."),
    ("1-30 days overdue", "Within the grace period; the action owner is reminded by the follow-up register."),
    ("31-60 days overdue", "Escalated to the District Manager in this report."),
    ("61-90 days overdue", "Escalated to the Audit Manager; a revised, dated plan is required."),
    ("Over 90 days overdue", "Reported to the Board Audit Committee as a risk-acceptance decision point."),
    ("No target date", "The action plan is incomplete — a dated target must be agreed with the owner."),
)

METHOD_STEPS: tuple[str, ...] = (
    "Findings are recorded by the assigned auditor in the audit register against a branch, an engagement "
    "period and an audit area, and carry the five elements (criteria, condition, root cause, effect and "
    "recommendation) required by the IIA Standards (Standard 14.2–14.4).",
    "Each finding moves through Draft → Submitted → Reviewed → Approved → Locked. The auditor who raised a "
    "finding cannot review, approve or lock it; the approver must not be the reviewer; and a locked finding "
    "cannot be altered without a documented re-open by the Internal Audit Director or the Chief Internal "
    "Auditor (Standard 2.1, 2.2).",
    "Every change writes an append-only version with a hash chained to the previous version, so any "
    "alteration after the fact is detectable (Standard 14.6). Supporting evidence is encrypted, stored "
    "content-addressed by SHA-256, verified by a second officer and sealed when the finding is locked "
    "(Standard 14.1, 5.1, 5.2).",
    "Quantified exposure is the amount stated by the auditor in the finding's effect section, in Ethiopian "
    "Birr. It is not a statistical estimate of expected loss; where a finding has no reliable quantification "
    "the field stays at zero and the finding is presented through its severity band instead.",
    "Branch ratings are computed deterministically from the register: each open finding adds its severity "
    "weight (critical 22, high 12, medium 6, low 2.5, informational 0.5) to a penalty, a rectified finding "
    "adds 30% of its weight, and a recurrent finding adds a further 25%. The penalty is deducted from 100 and "
    "the result is banded. No one can override a rating by hand.",
    "A finding belongs to the period of the engagement it was raised in, so a quarter never borrows another "
    "quarter's findings. Comparative figures are recomputed from the same register on the same basis, which "
    "means a restated finding changes both periods consistently.",
    "Follow-up items (management action plans) carry an owner, a target date and verification evidence. "
    "Closure requires a verifier who is not the person who raised the finding, and the age of every open item "
    "is measured from its target date at the report cut-off (Standard 15.2).",
    "Periods presented to the Board are locked: the pack payload, its SHA-256 and the .docx hash are frozen "
    "in the immutable trail, and re-opening requires the Director or Chief Audit Auditor and a written "
    "reason (Standard 11.3, 11.4).",
)

DATA_QUALITY_NOTES: tuple[str, ...] = (
    "Figures are point-in-time as at the generation timestamp on the cover and are not restated after the "
    "period is locked.",
    "Exposure is a management-facing quantification supplied by the auditor; it is not a provision, a "
    "regulatory capital figure or an audited financial amount.",
    "Branch ratings depend on the completeness of the register — a branch with no engagement in the period is "
    "shown as 'Not rated', not as satisfactory.",
    "Counts of branches 'audited' reflect findings activity, not the full scope of procedures performed; an "
    "engagement that produced no findings still counts as coverage in the audit plan but not in this table.",
    "Where an aggregation would identify fewer than three branches it is withheld, so small groups cannot be "
    "re-identified from the report.",
    "This report is internal audit work product. It is not a regulatory return and does not substitute for "
    "the bank's own reporting to the National Bank of Ethiopia.",
)


def glossary() -> list[tuple[str, str]]:
    """Terms used across the Board and management reports."""
    return [
        ("Audit engagement", "One audit of one branch for one reporting period, from planning to closure."),
        ("Branch rating", "A 0–100 score derived from finding severity, rectification and recurrence, banded into five grades."),
        ("Control failure", "The control designed for a risk did not operate, or was not designed adequately."),
        ("Exposure (ETB)", "The quantified monetary effect stated by the auditor in the finding's effect section."),
        ("Finding", "A documented difference between the criteria (what should happen) and the condition (what does)."),
        ("Fingerprint", "A deterministic key built from audit area, control reference, root cause and title, used to detect the same failure in several branches or periods."),
        ("Management Action Plan (MAP)", "The dated, owned actions management has committed to in order to remediate a finding."),
        ("Period", "The reporting quarter to which findings are attributed (YYYY-Qn)."),
        ("QAIP", "Quality Assurance and Improvement Programme — the internal assessment of the audit function itself (IIA Principle 12)."),
        ("Recurrence", "The same fingerprint appearing again after a prior remediation, indicating the fix did not hold."),
        ("Systemic pattern", "The same control failure present in three or more branches; individually small, collectively an enterprise exposure."),
        ("Verification", "Independent confirmation, by someone other than the finding's author, that remediation evidence is adequate."),
    ]


# --------------------------------------------------------------------------- #
# Small formatting helpers
# --------------------------------------------------------------------------- #


def money(value: Any, symbol: str = "ETB") -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    return f"{symbol} {amount:,.0f}"


def pct(part: Any, whole: Any, digits: int = 1) -> str:
    try:
        p, w = float(part or 0), float(whole or 0)
    except (TypeError, ValueError):
        return "0.0%"
    return f"{(100.0 * p / w) if w else 0.0:.{digits}f}%"


def _plural(count: Any, singular: str, plural: str | None = None) -> str:
    try:
        number = float(count or 0)
    except (TypeError, ValueError):
        number = 0
    return singular if number == 1 else (plural or singular + "s")


def _listing(items: Iterable[str], limit: int = 3) -> str:
    """Oxford-comma list, truncated with a count when it would run too long."""
    values = [str(i) for i in items if str(i).strip()]
    total = len(values)
    if total == 0:
        return ""
    if total == 1:
        return values[0]
    if total == 2:
        return f"{values[0]} and {values[1]}"
    if total <= limit:
        return ", ".join(values[:-1]) + f" and {values[-1]}"
    return ", ".join(values[:limit]) + f" and {total - limit} further item(s)"


def movement(
    current: Any,
    prior: Any,
    noun: str = "findings",
    plural: bool | None = None,
    explain: bool = True,
    prefix: str = "",
) -> str:
    """Explain a change between two periods in words as well as numbers."""
    def _fmt(value: float) -> str:
        return f"{prefix}{value:,.0f}" if prefix else f"{value:,.0f}"

    if plural is None:
        plural = str(noun).endswith("s")
    verb = "were" if plural else "was"
    try:
        now, before = float(current or 0), float(prior or 0)
    except (TypeError, ValueError):
        return f"No comparable prior figure is available for {noun}."
    if before == 0 and now == 0:
        return f"No {noun} {verb} recorded in either period."
    if before == 0:
        return (
            f"{now:,.0f} {noun} {verb} recorded this period against none in the prior period, so a percentage "
            "change is not meaningful; the comparison should be read as the first period of activity."
        )
    change = now - before
    share = abs(change) / before * 100.0
    if change == 0:
        return f"{noun.capitalize()} are unchanged at {_fmt(now)} against the prior period."
    direction = "increased" if change > 0 else "decreased"
    sentence = (
        f"{noun.capitalize()} {direction} by {_fmt(abs(change))} ({share:.0f}%) from {_fmt(before)} "
        f"to {_fmt(now)}."
    )
    if not explain:
        return sentence
    if change > 0:
        sentence += (
            " An increase can reflect either weaker controls or more thorough testing, and the audit area "
            "breakdown below shows which it is."
        )
    else:
        sentence += (
            " A decrease should be read together with the closure rate: findings can fall because controls "
            "improved or because coverage fell."
        )
    return sentence


def _today() -> date:
    return datetime.now(timezone.utc).date()


# --------------------------------------------------------------------------- #
# Board pack narrative
# --------------------------------------------------------------------------- #


def _severity_phrase(sev: dict[str, Any], bands: tuple[str, ...] = ("critical", "high", "medium")) -> str:
    """'8 critical, 25 high and 12 medium findings' — only the bands that are populated."""
    parts = [f"{int(sev.get(band) or 0)} {band}" for band in bands if int(sev.get(band) or 0)]
    if not parts:
        return "no critical, high or medium findings"
    if len(parts) == 1:
        return f"{parts[0]} finding{'s' if not parts[0].startswith('1 ') else ''}"
    return _listing(parts, limit=3) + f" finding{'s' if sum(int(sev.get(b) or 0) for b in bands) != 1 else ''}"


def board_key_messages(pack: dict[str, Any]) -> list[dict[str, str]]:
    """The three to five messages the Committee should leave the room with."""
    cur = pack.get("current", {}) or {}
    sev = cur.get("by_severity", {}) or {}
    follow = pack.get("follow_up", {}) or {}
    coverage = pack.get("coverage", {}) or {}
    messages: list[dict[str, str]] = []

    top = pack.get("top_exposure") or []
    if (sev.get("critical", 0) or sev.get("high", 0)) or top:
        headline = (
            f"{_severity_phrase(sev)} carry {money(cur.get('exposure_etb'))} of quantified exposure"
        )
        if top:
            leaders = "; ".join(
                f"{f.get('finding_id')} at {f.get('branch_code')} ({money(f.get('exposure_etb'))})"
                for f in top[:3]
            )
            body = (
                "The largest single exposures are " + leaders + ". Those amounts are the auditor's "
                "quantification of the effect recorded in each finding, not an estimate of expected loss; "
                "they are the figures management must answer for at the next follow-up review."
            )
        else:
            body = (
                "Severity rather than monetary effect should drive the response: findings in the critical and "
                "high bands are the ones that can become losses or regulatory findings if left open."
            )
        messages.append(
            {
                "headline": headline,
                "body": body,
                "ask": "Note the severity profile and require a dated management response for every critical and high finding.",
            }
        )

    clusters = pack.get("systemic_clusters") or []
    if clusters:
        leader = clusters[0]
        messages.append(
            {
                "headline": (
                    f"{len(clusters)} control failure(s) recur across three or more branches — "
                    f"the largest affects {leader.get('branch_count')} branches"
                ),
                "body": (
                    f"'{leader.get('title')}' in {leader.get('area')} was found in {leader.get('branch_count')} "
                    "branches. When the same failure appears in several branches the root cause is normally "
                    "enterprise-level — a procedure, a system control or a training gap — rather than branch "
                    "misconduct, and fixing it branch by branch will not stop it recurring."
                ),
                "ask": "Approve an enterprise-level corrective action with a single accountable executive owner.",
            }
        )

    if follow.get("overdue"):
        oldest = (follow.get("overdue_items") or [{}])[0]
        messages.append(
            {
                "headline": f"{follow.get('overdue')} management action(s) are past their agreed target date",
                "body": (
                    f"Of {follow.get('open', 0)} open actions, {follow.get('overdue', 0)} have passed the date "
                    "management set for themselves"
                    + (
                        f", the oldest being {oldest.get('ticket_id')} at {oldest.get('branch_code')} "
                        f"targeted for {oldest.get('target_date')}"
                        if oldest.get("ticket_id")
                        else ""
                    )
                    + ". Overdue actions are the clearest evidence that a risk is being accepted in practice "
                    "even though it has been identified."
                ),
                "ask": "Require the responsible executives to either deliver or formally re-date each overdue action.",
            }
        )

    if coverage.get("overdue_branches"):
        messages.append(
            {
                "headline": f"{coverage.get('overdue_branches')} branch(es) are past their scheduled audit date",
                "body": (
                    "Coverage is a leading indicator of risk: a branch that has not been audited within its "
                    "cycle has no current assurance. "
                    + (
                        "The branches concerned are "
                        + _listing([str(c) for c in coverage.get("overdue_branch_codes", [])[:6]], limit=6)
                        + "."
                        if coverage.get("overdue_branch_codes")
                        else ""
                    )
                ),
                "ask": "Approve the re-sequencing of the audit plan, or accept the coverage risk explicitly.",
            }
        )

    ratings = pack.get("ratings") or {}
    weak = (ratings.get("Unsatisfactory", 0) or 0) + (ratings.get("Critical", 0) or 0)
    if weak:
        messages.append(
            {
                "headline": f"{weak} branch(es) are rated Unsatisfactory or Critical",
                "body": (
                    "Ratings are computed from the register, so they move only when findings are recorded or "
                    "remediated. A cluster of weak ratings in one district usually points to district-level "
                    "supervision rather than to individual branch failures."
                ),
                "ask": "Ask the District Manager concerned to present a remediation plan at the next meeting.",
            }
        )

    if not messages:
        messages.append(
            {
                "headline": "No findings were recorded in the period",
                "body": (
                    "The register contains no finding for this period. That is either a period of clean audits "
                    "or an absence of audit activity; the coverage figures in section 9 distinguish the two."
                ),
                "ask": "Note the coverage position and confirm the plan for the next period.",
            }
        )
    return messages[:5]


def board_asks(pack: dict[str, Any]) -> list[str]:
    """The explicit decisions and notations requested of the Committee."""
    cur = pack.get("current", {}) or {}
    follow = pack.get("follow_up", {}) or {}
    asks = [
        f"Note the {cur.get('findings_total', 0)} finding(s) recorded in {pack.get('period', 'the period')} "
        f"across {cur.get('branches_audited', 0)} branch(es), and the quantified exposure of "
        f"{money(cur.get('exposure_etb'))}.",
        f"Note {cur.get('open_findings', 0)} finding(s) still open at the cut-off date.",
    ]
    if follow.get("overdue"):
        asks.append(
            f"Approve escalation of the {follow.get('overdue')} overdue management action(s) to the responsible "
            "executives, with a written response required before the next Committee meeting."
        )
    if (cur.get("by_severity", {}) or {}).get("critical"):
        asks.append(
            f"Require the Chief Internal Audit Officer to report the "
            f"{(cur.get('by_severity', {}) or {}).get('critical')} critical finding(s) individually, with the "
            "management response and the residual risk accepted."
        )
    if pack.get("systemic_clusters"):
        asks.append(
            "Approve a single enterprise-level owner for each systemic pattern rather than branch-by-branch "
            "remediation."
        )
    if (pack.get("coverage", {}) or {}).get("overdue_branches"):
        asks.append(
            "Note the branches past their audit due date and either approve re-sequencing or record the "
            "coverage risk as accepted."
        )
    asks.append(
        "Confirm that this pack may be locked as the audited record of the period."
    )
    return asks


def board_reading(pack: dict[str, Any]) -> dict[str, str]:
    """Short interpretive paragraphs, one per Board pack section."""
    cur = pack.get("current", {}) or {}
    sev = cur.get("by_severity", {}) or {}
    follow = pack.get("follow_up", {}) or {}
    matrix = pack.get("heat_matrix", {}) or {}
    cells = matrix.get("cells", {}) or {}
    areas = matrix.get("areas", []) or []
    districts = matrix.get("districts", []) or []

    hot_area = max(areas, key=lambda a: sum(int(cells.get(f"{a}||{d}", 0)) for d in districts), default="")
    hot_total = sum(int(cells.get(f"{hot_area}||{d}", 0)) for d in districts) if hot_area else 0
    heat_text = (
        f"The heatmap concentrates weakness in {hot_area} ({hot_total} finding(s)), which is where a single "
        "control improvement would remove the largest number of findings next period. Reading across a row "
        "shows whether a weakness is enterprise-wide; reading down a column shows whether a district has a "
        "supervision problem."
        if hot_area and hot_total
        else "No findings are available to map for this period."
    )

    clusters = pack.get("systemic_clusters", []) or []
    systemic_text = (
        f"{len(clusters)} pattern(s) meet the three-branch threshold. Because they repeat across different "
        "teams and branches, they should be treated as design problems in the procedure or the system rather "
        "than as individual performance issues."
        if clusters
        else "No control failure reached the three-branch threshold, so there is no enterprise-wide pattern to "
        "escalate this period."
    )

    total_exposure = float(cur.get("exposure_etb") or 0)
    top = pack.get("top_exposure", []) or []
    top_share = (sum(float(f.get("exposure_etb") or 0) for f in top) / total_exposure * 100.0) if total_exposure else 0.0
    exposure_text = (
        f"The ten largest findings account for {top_share:.0f}% of quantified exposure, so a handful of "
        "management responses determine most of the financial risk in this period. Exposure is only recorded "
        "where the auditor could quantify it; the absence of an amount is not evidence that no loss is possible."
        if top
        else "No finding in this period carries a quantified monetary exposure."
    )

    open_actions = follow.get("open", 0) or 0
    overdue = follow.get("overdue", 0) or 0
    ageing_text = (
        f"{overdue} of {open_actions} open action(s) are past target "
        f"({pct(overdue, open_actions)}). The ageing table is the single best predictor of whether last "
        "period's findings will still be open at the next report: actions that pass 90 days without "
        "verification are rarely closed without renewed escalation."
        if open_actions
        else "No management action plans are open, so there is no follow-up exposure to report."
    )

    ratings = pack.get("ratings", {}) or {}
    weak = (ratings.get("Unsatisfactory", 0) or 0) + (ratings.get("Critical", 0) or 0)
    ratings_text = (
        f"{weak} branch(es) sit in the two weakest bands. Ratings are derived from the register, so a branch "
        "moves up a band only when its findings are remediated and verified — not when a report is issued."
        if ratings
        else "No branch ratings were computed for the period."
    )

    nbe = pack.get("nbe", {}) or {}
    nbe_text = (
        f"{nbe.get('findings_citing_nbe_or_directive', 0)} finding(s) cite an NBE directive or an approved "
        "procedure in their criteria. Those criteria are the ones a supervisor would test, which is why they "
        "are separated here: they are the findings most likely to be re-performed during an NBE examination."
    )

    coverage = pack.get("coverage", {}) or {}
    coverage_text = (
        f"{coverage.get('engagements_in_period', 0)} engagement(s) had activity in the period and "
        f"{coverage.get('overdue_branches', 0)} branch(es) are past their due date. Coverage below plan is a "
        "risk in its own right and is reported here rather than being netted against findings recorded."
    )
    return {
        "heatmap": heat_text,
        "systemic": systemic_text,
        "exposure": exposure_text,
        "ageing": ageing_text,
        "ratings": ratings_text,
        "regulatory": nbe_text,
        "coverage": coverage_text,
        "severity": severity_summary(cur),
    }


def severity_summary(current: dict[str, Any]) -> str:
    sev = current.get("by_severity", {}) or {}
    total = sum(int(v or 0) for v in sev.values())
    if not total:
        return "No findings were recorded, so there is no severity profile to describe."
    parts = [
        f"{sev.get(key, 0)} {label.lower()}"
        for key, label in (
            ("critical", "Critical"),
            ("high", "High"),
            ("medium", "Medium"),
            ("low", "Low"),
            ("informational", "Informational"),
        )
        if sev.get(key)
    ]
    serious = (sev.get("critical", 0) or 0) + (sev.get("high", 0) or 0)
    return (
        f"Of {total} finding(s), {_listing(parts, limit=4)}. {serious} of them "
        f"({pct(serious, total)}) are in the critical or high bands, which is the share that determines how "
        "much of the audit committee's agenda this period should take."
    )


def board_methodology(pack: dict[str, Any]) -> list[str]:
    label = pack.get("period_label") or pack.get("period") or ""
    opening = (
        f"This pack covers {label} and is prepared for the Board Audit Committee from the audit register on "
        f"{pack.get('generated_at', 'the generation date')}. It is not a narrative written by an individual: "
        "every figure is produced by the register at generation time, and locking the period freezes the pack "
        "and its hash."
    )
    return [opening, *METHOD_STEPS]


# --------------------------------------------------------------------------- #
# Consolidated / management report narrative
# --------------------------------------------------------------------------- #


def consolidated_overview(data: dict[str, Any]) -> list[str]:
    kpis = data.get("kpis", {}) or {}
    scope = data.get("scope", {}) or {}
    coverage = data.get("coverage", {}) or {}
    qaip = data.get("qaip", {}) or {}
    paragraphs = [
        (
            f"This consolidated report presents the position of the internal audit function for "
            f"{data.get('period_label') or data.get('period')} across {kpis.get('branches_in_scope', 0)} "
            f"branches ({scope.get('label', '')}). Its purpose is to let management and the Board Audit "
            "Committee see the same numbers the branch auditors work with, at the level of detail each reader "
            "needs: enterprise totals first, then district, then branch."
        ),
        movement(kpis.get("findings_period"), kpis.get("findings_prior"), "findings")
        + " "
        + movement(
            kpis.get("exposure_period"),
            kpis.get("exposure_prior"),
            "quantified exposure",
            plural=False,
            explain=False,
            prefix="ETB ",
        ),
        (
            f"Remediation is the constraint on this period: {kpis.get('tickets_open', 0)} management action(s) "
            f"are open and {kpis.get('tickets_overdue', 0)} of them are past their target date "
            f"({kpis.get('overdue_rate', 0)}%), while {kpis.get('closure_rate', 0)}% of all actions raised "
            "have been verified and closed. Findings only reduce risk when the action is implemented and "
            "verified, so the follow-up position in section 11 carries as much weight as the findings "
            "themselves."
        ),
        (
            f"Coverage for the period is {coverage.get('coverage_percent', 0)}% of branches in scope "
            f"({coverage.get('branches_audited_period', 0)} of {coverage.get('branches_in_scope', 0)}); "
            f"{coverage.get('overdue_audits', 0)} branch(es) are past their scheduled audit date. Coverage is "
            "reported alongside findings so that a quiet period cannot be mistaken for a clean one."
        ),
    ]
    if qaip:
        paragraphs.append(
            f"The quality assurance position of the function itself is {qaip.get('overall_score')}% "
            f"({qaip.get('overall_status')}) on {qaip.get('measured_metrics', 0)} measured metrics, with "
            f"{(qaip.get('standards') or {}).get('covered_pct', 0)}% of the IIA Standards evidenced by the "
            "platform. Section 15 sets out each metric, its basis and the standard it supports."
        )
    return paragraphs


def district_commentary(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No district activity was recorded in the period."
    ranked = sorted(rows, key=lambda r: (-float(r.get("findings") or 0), str(r.get("district_code"))))
    lead = ranked[0]
    worst = max(rows, key=lambda r: (float(r.get("exposure_etb") or 0), str(r.get("district_code"))))
    best = max(rows, key=lambda r: (float(r.get("avg_score") or 0), str(r.get("district_code"))))
    parts = [
        f"{lead.get('district_code')} carries the largest finding count ({lead.get('findings')}) and "
        f"{worst.get('district_code')} the largest quantified exposure ({money(worst.get('exposure_etb'))})."
    ]
    if best.get("avg_score") is not None:
        parts.append(
            f"The strongest average branch score is {best.get('avg_score')} in {best.get('district_code')}; the "
            "spread between districts is a supervision signal rather than evidence that one district has better "
            "banking conditions."
        )
    if any(int(r.get("tickets_overdue") or 0) for r in rows):
        overdue = sum(int(r.get("tickets_overdue") or 0) for r in rows)
        parts.append(
            f"{overdue} action(s) are overdue across the districts, so the district table should be read with "
            "the ageing analysis in section 11."
        )
    return " ".join(parts)


def branch_commentary(rows: list[dict[str, Any]], limit: int = 5) -> str:
    if not rows:
        return "No branches were in scope for this report."
    rated = [r for r in rows if r.get("rating") not in {"Not rated", "", None}]
    if not rated:
        return (
            "No branch has been rated in this scope, because no finding has been evaluated for any branch in "
            "the period. The rating column is intentionally not defaulted to a satisfactory grade."
        )
    weakest = sorted(rated, key=lambda r: float(r.get("score") or 0))[:limit]
    naming = "; ".join(
        f"{r.get('branch_code')} ({r.get('rating')}, score {r.get('score')}, {r.get('findings_period')} finding(s))"
        for r in weakest
    )
    strong = [r for r in rated if str(r.get("rating")) in {"Strong", "Satisfactory"}]
    return (
        f"The weakest branches this period are {naming}. {len(strong)} of {len(rated)} rated branch(es) sit in "
        "the Satisfactory or Strong bands. A branch score falls when findings are recorded open and rises only "
        "after remediation is verified, so the table doubles as a remediation progress tracker."
    )


def trend_commentary(trend: list[dict[str, Any]]) -> str:
    rows = [t for t in trend if t]
    if len(rows) < 2:
        return "A trend needs at least two reporting periods; this is the first period with data."
    first, last = rows[0], rows[-1]
    findings_change = (last.get("findings") or 0) - (first.get("findings") or 0)
    exposure_change = float(last.get("exposure_etb") or 0) - float(first.get("exposure_etb") or 0)
    direction = "rising" if findings_change > 0 else ("falling" if findings_change < 0 else "flat")
    peaks = max(rows, key=lambda r: float(r.get("exposure_etb") or 0))
    text = (
        f"Across {len(rows)} periods the finding count is {direction} ({first.get('findings', 0)} → "
        f"{last.get('findings', 0)}) and quantified exposure has moved by {money(exposure_change)}. The peak "
        f"exposure period is {peaks.get('period')} at {money(peaks.get('exposure_etb'))}. Trend direction "
        "matters more than any single quarter: a falling count with a rising overdue count means the function "
        "is reporting less but remediating more slowly."
    )
    if (last.get("tickets_overdue") or 0) > (first.get("tickets_overdue") or 0):
        text += (
            " Overdue actions have increased across the window, which offsets the improvement in the finding "
            "count."
        )
    return text


def recurrence_commentary(clusters: list[dict[str, Any]]) -> str:
    if not clusters:
        return (
            "No control failure has recurred after a prior report in this scope, which means last period's "
            "agreed actions have held so far."
        )
    leader = max(clusters, key=lambda c: int(c.get("period_count") or 0))
    return (
        f"{len(clusters)} control failure(s) have reappeared after being reported before; the most persistent "
        f"is '{leader.get('title')}' in {leader.get('area')}, seen in {leader.get('period_count')} periods across "
        f"{leader.get('branch_count')} branches. Recurrence means the earlier corrective action did not change "
        "the underlying behaviour, and the appropriate response is a design change or a system control rather "
        "than a repeat instruction."
    )


def exposure_commentary(rows: list[dict[str, Any]], total: Any) -> str:
    if not rows:
        return "No finding in this period carries a quantified monetary exposure."
    top = rows[0]
    total_float = float(total or 0)
    share = (float(top.get("exposure_etb") or 0) / total_float * 100.0) if total_float else 0.0
    return (
        f"The largest single exposure is {money(top.get('exposure_etb'))} at {top.get('branch_code')} "
        f"({top.get('area')}, {str(top.get('severity') or '').title()}), which is {share:.0f}% of total "
        "quantified exposure. The table is ordered by amount, not by severity, so it should be read with "
        "section 5: a medium finding with a large exposure still needs a dated management response."
    )


def ageing_commentary(ageing: dict[str, Any]) -> str:
    buckets = ageing.get("buckets") or {}
    items = ageing.get("items") or []
    open_count = ageing.get("open", 0) or 0
    overdue = ageing.get("overdue", 0) or 0
    if not open_count:
        return "No management action is open, so there is no follow-up exposure in this scope."
    severe = [i for i in items if int(i.get("days") or 0) > 90]
    owners: dict[str, int] = {}
    for item in items:
        if int(item.get("days") or 0) > 0:
            owner = str(item.get("owner") or "Unassigned")
            owners[owner] = owners.get(owner, 0) + 1
    top_owner = max(owners.items(), key=lambda kv: kv[1]) if owners else ("", 0)
    text = (
        f"{overdue} of {open_count} open action(s) are past target ({pct(overdue, open_count)}). "
        f"Buckets: {_listing([f'{k} ({v})' for k, v in sorted(buckets.items())], limit=5) or 'no open actions'}. "
    )
    if severe:
        text += (
            f"{len(severe)} action(s) are more than 90 days overdue and therefore require an explicit "
            "risk-acceptance decision by the Committee rather than another reminder. "
        )
    if top_owner[0]:
        text += (
            f"The owner with the largest overdue load is {top_owner[0]} ({top_owner[1]} action(s)), which is "
            "usually a capacity question for that executive rather than a control question for the branch."
        )
    return text.strip()


def coverage_commentary(coverage: dict[str, Any], branches_total: int) -> str:
    pct_value = coverage.get("coverage_percent", 0)
    codes = coverage.get("overdue_branch_codes") or []
    text = (
        f"Coverage for the period is {pct_value}% of the {branches_total} branch(es) in scope, with "
        f"{coverage.get('overdue_audits', 0)} branch(es) past their scheduled audit date"
    )
    if codes:
        text += f" ({_listing([str(c) for c in codes[:6]], limit=6)})"
    text += (
        ". Coverage is calculated from findings activity; a branch audited with no findings counts as covered "
        "in the audit plan but does not appear in the branch table as rated."
    )
    return text


def regulatory_commentary(nbe: dict[str, Any], kpis: dict[str, Any]) -> str:
    count = nbe.get("findings_citing_nbe", 0)
    if not count:
        return (
            "No finding in this period cites a National Bank of Ethiopia directive in its criteria. That is not "
            "by itself a conclusion of regulatory compliance: the criteria used in each finding determine what "
            "can be said, and this report does not replace the bank's regulatory reporting."
        )
    return (
        f"{count} finding(s) ({pct(count, kpis.get('findings_period', 0))} of the period) cite an NBE directive "
        "or an approved procedure that implements one. These are the findings a supervisory examination is most "
        "likely to re-perform, and each should have a management response that names the directive article and "
        "the evidence of correction."
    )


def evidence_commentary(evidence: dict[str, Any]) -> str:
    objects = evidence.get("objects", 0) or 0
    if not objects:
        return (
            "No evidence object has been attached in this scope yet. Evidence is optional for a draft finding "
            "but is required in practice before a finding is locked, because the lock seals the evidence set."
        )
    sealed = evidence.get("sealed", 0) or 0
    verified = evidence.get("verified", 0) or 0
    text = (
        f"{objects} evidence object(s) are held ({sealed} sealed with a locked finding, {verified} verified by a "
        "second officer). Each object is encrypted before storage, addressed by its SHA-256 and re-verified on "
        "every read, so an alteration after the fact is detectable rather than arguable."
    )
    if verified < objects:
        text += (
            f" {objects - verified} object(s) have not yet been verified by a second officer; verification is "
            "what converts an attachment into assurance."
        )
    return text


def qaip_commentary(qaip: dict[str, Any]) -> str:
    if not qaip:
        return "Quality assurance metrics were not included in this run."
    metrics = qaip.get("metrics") or []
    weak = [m for m in metrics if m.get("status") == "Red"]
    strong = [m for m in metrics if m.get("status") == "Green"]
    text = (
        f"The function scores {qaip.get('overall_score')}% on the quality programme "
        f"({qaip.get('overall_status')}), with {len(strong)} metric(s) at target and {len(weak)} off target. "
    )
    if weak:
        text += "The metrics off target are " + _listing([str(m.get("label")) for m in weak], limit=4) + ". "
    text += (
        "These are internal assessments computed from the register itself, which means they measure what the "
        "function actually did rather than what it reported about itself."
    )
    standards = qaip.get("standards") or {}
    if standards:
        text += (
            f" {(standards.get('counts') or {}).get('automated', 0)} of {standards.get('total_standards', 0)} "
            "IIA Standards are evidenced automatically by the platform, "
            f"{(standards.get('counts') or {}).get('supported', 0)} are supported and "
            f"{(standards.get('counts') or {}).get('manual', 0)} are maintained as manual documents."
        )
    return text


def management_actions_requested(data: dict[str, Any]) -> list[str]:
    """Concrete actions requested of executive management (not the Board)."""
    kpis = data.get("kpis", {}) or {}
    ageing = data.get("ageing", {}) or {}
    actions: list[str] = []
    if kpis.get("tickets_overdue"):
        actions.append(
            f"Deliver or formally re-date the {kpis.get('tickets_overdue')} overdue management action(s) listed "
            "in section 11, with evidence attached in the register."
        )
    severe = [i for i in (ageing.get("items") or []) if int(i.get("days") or 0) > 90]
    if severe:
        actions.append(
            f"Escalate the {len(severe)} action(s) more than 90 days overdue to the responsible executive and "
            "record the residual risk accepted if the action will not be completed."
        )
    if kpis.get("severity", {}).get("critical") or kpis.get("severity", {}).get("high"):
        actions.append(
            "Confirm a dated owner and a completion date for every critical and high finding, and upload the "
            "supporting evidence to the finding before the next follow-up review."
        )
    if data.get("systemic_clusters"):
        actions.append(
            "Assign one accountable enterprise owner for each systemic control pattern, so the fix is a "
            "procedure or system change rather than thirty branch-level instructions."
        )
    unverified = (data.get("evidence") or {}).get("objects", 0) - (data.get("evidence") or {}).get("verified", 0)
    if unverified and unverified > 0:
        actions.append(
            f"Arrange second-officer verification of the {unverified} evidence object(s) not yet verified."
        )
    if (data.get("coverage") or {}).get("overdue_audits"):
        actions.append(
            "Agree the re-sequencing of the audit plan for branches past their due date, or record the coverage "
            "risk as accepted."
        )
    if not actions:
        actions.append("No corrective management action is required by this report; the position should be noted.")
    return actions


def finding_register_rows(findings: list[dict[str, Any]], limit: int = 120) -> list[list[str]]:
    """Appendix rows: one line per finding, ordered by severity then amount."""
    weights = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
    ordered = sorted(
        findings,
        key=lambda f: (
            weights.get(str(f.get("severity") or "medium").lower(), 5),
            -float(f.get("exposure_etb") or 0),
            str(f.get("branch_code")),
        ),
    )[:limit]
    rows = []
    for finding in ordered:
        rows.append(
            [
                str(finding.get("finding_id") or ""),
                str(finding.get("branch_code") or ""),
                str(finding.get("audit_area") or "")[:26],
                str(finding.get("finding_title") or "")[:46],
                str(finding.get("severity") or "").title(),
                money(finding.get("exposure_etb")) if float(finding.get("exposure_etb") or 0) else "—",
                str(finding.get("status") or "").title(),
                str(finding.get("action_owner") or "—")[:22],
                str(finding.get("target_due_date") or "—")[:10],
            ]
        )
    return rows


def document_control(data: dict[str, Any], audience: str, distribution: str) -> list[list[str]]:
    return [
        ["Document", f"{audience} — consolidated audit report"],
        ["Reference", str(data.get("consolidated_hash") or data.get("pack_hash") or "")[:32]],
        ["Reporting period", f"{data.get('period')} ({data.get('period_start')} → {data.get('period_end')})"],
        ["Scope", str((data.get("scope") or {}).get("label") or "")],
        ["Prepared by", str(data.get("prepared_by") or "")],
        ["Generated", str(data.get("generated_at") or "")],
        ["Distribution", distribution],
        ["Classification", "STRICTLY CONFIDENTIAL — internal audit work product"],
        ["Version", "1.0 (generated from the register; no manual edits)"],
        ["Period lock", "Locked pack — re-opening requires the Director or CIAO with a written reason"],
    ]


def how_to_read(audience: str = "board") -> list[str]:
    if audience == "board":
        return [
            "Sections 1 and 2 give the position in words and in one table: read them first, and treat the "
            "message list as the agenda for the meeting.",
            "Sections 3 to 6 answer 'where is the risk?': by control area and district, by branch, and by the "
            "patterns that repeat across branches.",
            "Sections 7 and 8 answer 'is it getting better or worse?': the trend over four periods and the "
            "findings that have recurred after being reported before.",
            "Sections 9 to 12 answer 'who is going to do what?': exposures, ageing, overdue actions and the "
            "regulatory findings that carry supervisory risk.",
            "Sections 13 to 15 answer 'can we rely on this?': coverage, evidence custody, and the quality "
            "programme that tests the audit function itself.",
            "Section 16 is the sign-off. Nothing in this pack is a substitute for a decision: each section ends "
            "with what it implies and what is being asked of the reader.",
        ]
    return [
        "Section 1 is the executive summary. Section 2 is the enterprise scorecard with the movement against "
        "the prior period.",
        "Sections 3 to 5 give the district view, the branch view and the heatmap, so the same position can and "
        "should be discussed with the district heads concerned.",
        "Sections 6 to 8 cover rating distribution, the four-period trend and the patterns that repeat across "
        "branches or periods — the fastest route to reducing recurring findings.",
        "Sections 9 to 12 cover exposures, follow-up ageing, the regulatory position and audit coverage: these "
        "are the sections that generate the action list in section 17.",
        "Sections 13 to 15 cover evidence custody, quality assurance and IIA conformance. Section 16 is the "
        "sign-off, section 17 lists the actions asked of management, and the appendices give the full finding "
        "register, the definitions used throughout and the limitations of the data.",
    ]


def sign_off_statement(audience: str = "board") -> str:
    if audience == "board":
        return (
            "This pack is issued for the Board Audit Committee. It is a summary of the audit register and does "
            "not replace the underlying working papers, which remain available to the Committee and to the "
            "external auditor. Named sign-off is required before circulation, and the content hash on the cover "
            "binds the signed copy to the register. Locking the period freezes the snapshot; re-opening it "
            "requires the Internal Audit Director or the Chief Internal Auditor and a written reason, which is "
            "recorded in the immutable trail."
        )
    return (
        "This report is issued to executive management and the Board Audit Committee. Findings, ratings and "
        "exposures are computed from the audit register at generation time; the report hash on the cover "
        "identifies this exact content. Named sign-off is required before circulation. Management responses "
        "recorded after this date are tracked in the follow-up register and reported in the next period."
    )
