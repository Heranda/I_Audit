"""Bank organisational directory: districts and the 30-branch pilot register.

This is the new scoping backbone of the system.  Every engagement, finding,
follow-up ticket and log entry carries a ``district_code`` / ``branch_code`` so
that access can be enforced row-by-row (a Branch Operation Auditor sees the
branches they are assigned, a District Manager sees their district, a Director
sees the whole bank).

The pilot is deliberately limited to **30 branches in 3 districts**.  The schema
is identical for 500+ branches: the register is data, not code, so adding the
remaining branches is an import, not a refactor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Iterable

PILOT_BRANCH_LIMIT = 30


@dataclass(frozen=True)
class District:
    code: str
    name: str
    region: str
    director: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Branch:
    code: str
    name: str
    district_code: str
    region: str
    city: str
    risk_tier: int = 3  # 1 = highest risk, 5 = lowest
    staff_count: int = 0
    last_audited: str = ""
    next_audit_due: str = ""
    status: str = "active"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Pilot register (30 branches / 3 districts)
# --------------------------------------------------------------------------- #

DISTRICT_SEED: tuple[District, ...] = (
    District(code="ADE", name="Addis East District", region="Addis Ababa"),
    District(code="ADW", name="Addis West District", region="Addis Ababa"),
    District(code="ADM", name="Adama District", region="Oromia"),
)

BRANCH_SEED: tuple[Branch, ...] = (
    # --- Addis East District (10) -----------------------------------------
    Branch("ADE-001", "Bole Branch", "ADE", "Addis Ababa", "Addis Ababa", 2, 42, "2025-11-14", "2026-11-14"),
    Branch("ADE-002", "Kazanchis Branch", "ADE", "Addis Ababa", "Addis Ababa", 3, 35, "2026-02-09", "2027-02-09"),
    Branch("ADE-003", "Gerji Branch", "ADE", "Addis Ababa", "Addis Ababa", 4, 28, "2026-04-21", "2027-04-21"),
    Branch("ADE-004", "Megenagna Branch", "ADE", "Addis Ababa", "Addis Ababa", 1, 51, "2025-08-30", "2026-08-30"),
    Branch("ADE-005", "CMC Branch", "ADE", "Addis Ababa", "Addis Ababa", 3, 33, "2026-05-12", "2027-05-12"),
    Branch("ADE-006", "Summit Branch", "ADE", "Addis Ababa", "Addis Ababa", 4, 24, "2026-03-03", "2027-03-03"),
    Branch("ADE-007", "Ayat Branch", "ADE", "Addis Ababa", "Addis Ababa", 2, 37, "2025-12-01", "2026-12-01"),
    Branch("ADE-008", "Lebu Branch", "ADE", "Addis Ababa", "Addis Ababa", 3, 30, "2026-06-18", "2027-06-18"),
    Branch("ADE-009", "Bole Michael Branch", "ADE", "Addis Ababa", "Addis Ababa", 2, 39, "2026-01-27", "2027-01-27"),
    Branch("ADE-010", "Ferensay Branch", "ADE", "Addis Ababa", "Addis Ababa", 5, 21, "2026-07-08", "2027-07-08"),
    # --- Addis West District (10) ----------------------------------------
    Branch("ADW-001", "Piassa Branch", "ADW", "Addis Ababa", "Addis Ababa", 1, 48, "2025-09-19", "2026-09-19"),
    Branch("ADW-002", "Merkato Branch", "ADW", "Addis Ababa", "Addis Ababa", 1, 56, "2025-10-06", "2026-10-06"),
    Branch("ADW-003", "Arada Branch", "ADW", "Addis Ababa", "Addis Ababa", 3, 34, "2026-03-17", "2027-03-17"),
    Branch("ADW-004", "Shiromeda Branch", "ADW", "Addis Ababa", "Addis Ababa", 4, 26, "2026-05-29", "2027-05-29"),
    Branch("ADW-005", "Gofa Branch", "ADW", "Addis Ababa", "Addis Ababa", 3, 31, "2026-02-24", "2027-02-24"),
    Branch("ADW-006", "Saris Branch", "ADW", "Addis Ababa", "Addis Ababa", 2, 36, "2025-11-27", "2026-11-27"),
    Branch("ADW-007", "Wello Sefer Branch", "ADW", "Addis Ababa", "Addis Ababa", 2, 40, "2026-01-13", "2027-01-13"),
    Branch("ADW-008", "Kirkos Branch", "ADW", "Addis Ababa", "Addis Ababa", 4, 25, "2026-06-05", "2027-06-05"),
    Branch("ADW-009", "Kality Branch", "ADW", "Addis Ababa", "Addis Ababa", 3, 32, "2026-04-02", "2027-04-02"),
    Branch("ADW-010", "Akaki Branch", "ADW", "Addis Ababa", "Addis Ababa", 5, 19, "2026-08-14", "2027-08-14"),
    # --- Adama District (10) ---------------------------------------------
    Branch("ADM-001", "Adama Main Branch", "ADM", "Oromia", "Adama", 1, 53, "2025-08-12", "2026-08-12"),
    Branch("ADM-002", "Bishoftu Branch", "ADM", "Oromia", "Bishoftu", 2, 38, "2025-12-19", "2026-12-19"),
    Branch("ADM-003", "Mojo Branch", "ADM", "Oromia", "Mojo", 4, 22, "2026-05-21", "2027-05-21"),
    Branch("ADM-004", "Meki Branch", "ADM", "Oromia", "Meki", 3, 27, "2026-02-05", "2027-02-05"),
    Branch("ADM-005", "Batu (Ziway) Branch", "ADM", "Oromia", "Batu", 4, 23, "2026-06-30", "2027-06-30"),
    Branch("ADM-006", "Shashemene Branch", "ADM", "Oromia", "Shashemene", 2, 41, "2026-01-08", "2027-01-08"),
    Branch("ADM-007", "Hawassa Branch", "ADM", "Sidama", "Hawassa", 1, 49, "2025-10-23", "2026-10-23"),
    Branch("ADM-008", "Asella Branch", "ADM", "Oromia", "Asella", 3, 29, "2026-03-26", "2027-03-26"),
    Branch("ADM-009", "Robe Branch", "ADM", "Oromia", "Robe", 4, 20, "2026-07-16", "2027-07-16"),
    Branch("ADM-010", "Dukem Branch", "ADM", "Oromia", "Dukem", 2, 34, "2025-11-05", "2026-11-05"),
)


def pilot_districts() -> list[dict[str, Any]]:
    return [d.to_dict() for d in DISTRICT_SEED]


def pilot_branches() -> list[dict[str, Any]]:
    return [b.to_dict() for b in BRANCH_SEED]


def district_codes() -> list[str]:
    return [d.code for d in DISTRICT_SEED]


def branch_codes() -> list[str]:
    return [b.code for b in BRANCH_SEED]


def get_seed_branch(code: str) -> dict[str, Any] | None:
    key = str(code or "").strip().upper()
    for branch in BRANCH_SEED:
        if branch.code == key:
            return branch.to_dict()
    return None


def branches_of_district(district_code: str) -> list[dict[str, Any]]:
    key = str(district_code or "").strip().upper()
    return [b.to_dict() for b in BRANCH_SEED if b.district_code == key]


def branch_label(code: str) -> str:
    branch = get_seed_branch(code)
    return f"{branch['code']} · {branch['name']}" if branch else str(code or "")


def pilot_summary() -> dict[str, Any]:
    """Headline figures for the pilot dashboard / README."""
    branches = list(BRANCH_SEED)
    by_district: dict[str, int] = {}
    for b in branches:
        by_district[b.district_code] = by_district.get(b.district_code, 0) + 1
    return {
        "districts": len(DISTRICT_SEED),
        "branches": len(branches),
        "branches_by_district": by_district,
        "staff_covered": sum(b.staff_count for b in branches),
        "high_risk_branches": sum(1 for b in branches if b.risk_tier <= 2),
        "engine": "relational register · 500+ branch ready",
    }


# --------------------------------------------------------------------------- #
# Coverage helpers
# --------------------------------------------------------------------------- #


def parse_iso_date(raw: str) -> date | None:
    try:
        return datetime.strptime(str(raw or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def audit_cycle_status(branch: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Return coverage state for one branch: current / due soon / overdue."""
    ref = today or datetime.now(timezone.utc).date()
    due = parse_iso_date(branch.get("next_audit_due", ""))
    last = parse_iso_date(branch.get("last_audited", ""))
    if due is None:
        return {"state": "Not scheduled", "days_to_due": None, "last_audited": branch.get("last_audited", "")}
    days = (due - ref).days
    if days < 0:
        state = "Overdue"
    elif days <= 60:
        state = "Due within 60 days"
    else:
        state = "Scheduled"
    return {
        "state": state,
        "days_to_due": days,
        "last_audited": last.isoformat() if last else "",
    }


def coverage_stats(branches: Iterable[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    items = list(branches or [])
    states: dict[str, int] = {}
    for branch in items:
        state = audit_cycle_status(branch, today)["state"]
        states[state] = states.get(state, 0) + 1
    total = len(items)
    overdue = states.get("Overdue", 0)
    return {
        "branches_total": total,
        "coverage_states": states,
        "overdue_branches": overdue,
        "coverage_percent": round((total - overdue) / total * 100, 1) if total else 0.0,
    }
