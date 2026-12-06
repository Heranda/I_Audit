"""Enterprise audit repository: directory, engagements, findings, MAP, analytics.

This module converts the platform from "an analyzer that drafts documents" into
"an audit management system with evidentiary discipline".  Everything written
here is durable (Supabase / Postgres / SQLite via :class:`RecordStore`),
attributed to a named user, scoped to a district/branch, and version-chained.

Layers
------
``Actor``        – authenticated identity + role + permissions + org assignment
``scope``        – row-level access decision (all / district / branch / none)
``directory``    – districts & branches (30-branch pilot, 500+ ready)
``engagements``  – one branch audit, with a plan, team, and workflow state
``findings``     – 5C findings with maker-checker transitions and hash lineage
``tickets``      – Management Action Plan items / follow-up register (IIA 2500)
``analytics``    – deterministic ratings, coverage, recurrence, ageing
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from .audit_records import RecordStore
from .board_reports import _in_range, normalize_period, period_bounds
from .consolidated_reports import (
    build_consolidated_data,
    filename_for,
    render_consolidated_docx,
    render_consolidated_xlsx,
)
from .evidence_store import EvidenceStore, EvidenceStoreError
from .org_directory import (
    BRANCH_SEED,
    DISTRICT_SEED,
    audit_cycle_status,
    branch_label,
    coverage_stats,
    get_seed_branch,
)
from .qaip import build_qaip, qaip_hash, render_qaip_docx
from .workflow import (
    available_actions,
    canonical_hash,
    check_transition,
    due_bucket,
    finding_fingerprint,
    normalize_severity,
    rate_branch,
    utc_now,
)

# --------------------------------------------------------------------------- #
# Roles & scopes
# --------------------------------------------------------------------------- #

ALL_BRANCH_ROLES: frozenset[str] = frozenset(
    {
        "audit_director",
        "chief_audit_officer",
        "admin",
        "qa_reviewer",
        "executive_top_mgmt",
        "audit_committee_member",
    }
)

DISTRICT_SCOPED_ROLES: frozenset[str] = frozenset(
    {
        "district_auditor",
        "audit_team_leader",
        "district_manager",
        "audit_manager",
        "division_manager",
        "district_business_director",
    }
)

SEVERITY_ORDER: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "informational": 4,
}

# Any finding state that has left the auditor's hands is visible to reviewers.
REVIEW_VISIBLE_STATES: frozenset[str] = frozenset({"submitted", "reviewed", "approved", "locked"})


class AuditError(Exception):
    """Domain error carrying an HTTP-friendly code."""

    def __init__(self, message: str, code: str = "bad_request", status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class AuditAccessError(AuditError):
    def __init__(self, message: str = "You are not authorised to perform this action.") -> None:
        super().__init__(message, code="forbidden", status=403)


class AuditNotFound(AuditError):
    def __init__(self, message: str = "Record not found.") -> None:
        super().__init__(message, code="not_found", status=404)


# --------------------------------------------------------------------------- #
# Actor
# --------------------------------------------------------------------------- #


@dataclass
class Actor:
    user_id: int
    username: str
    role: str
    role_label: str = ""
    is_admin: bool = False
    permissions: dict[str, bool] = field(default_factory=dict)
    districts: list[str] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)
    unit: str = ""

    def can(self, permission: str) -> bool:
        return bool(self.permissions.get(permission)) or self.is_admin

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def actor_from_identity(identity: dict[str, Any] | None) -> Actor:
    ident = identity or {}
    perms = ident.get("permissions") or {}
    return Actor(
        user_id=int(ident.get("user_id") or 0),
        username=str(ident.get("username") or "unknown"),
        role=str(ident.get("role") or "guest"),
        role_label=str(ident.get("role_label") or ""),
        is_admin=bool(ident.get("is_admin")),
        permissions={str(k): bool(v) for k, v in perms.items()} if isinstance(perms, dict) else {},
        districts=[str(d).strip().upper() for d in (ident.get("districts") or []) if str(d).strip()],
        branches=[str(b).strip().upper() for b in (ident.get("branches") or []) if str(b).strip()],
        unit=str(ident.get("unit") or ""),
    )


def scope_of(actor: Actor) -> dict[str, Any]:
    """Row-level access decision for one actor."""
    if actor.is_admin or actor.role in ALL_BRANCH_ROLES or actor.permissions.get("view_all_branches"):
        return {"mode": "all", "districts": [], "branches": []}
    if actor.districts:
        return {"mode": "districts", "districts": list(actor.districts), "branches": []}
    if actor.branches:
        return {"mode": "branches", "districts": [], "branches": list(actor.branches)}
    return {"mode": "none", "districts": [], "branches": []}


def scope_label(scope: dict[str, Any]) -> str:
    mode = scope.get("mode")
    if mode == "all":
        return "All 30 pilot branches"
    if mode == "districts":
        return f"District(s): {', '.join(scope.get('districts') or []) or '—'}"
    if mode == "branches":
        return f"Branch(es): {', '.join(scope.get('branches') or []) or '—'}"
    return "No branch assigned — ask your administrator for a district/branch assignment"


# --------------------------------------------------------------------------- #
# Repository
# --------------------------------------------------------------------------- #


class AuditRepository:
    """Durable audit register with workflow, lineage, and analytics."""

    COLLECTIONS = (
        "districts",
        "branches",
        "engagements",
        "findings",
        "versions",
        "tickets",
        "evidence",
        "periods",
        "anchors",
        "meta",
    )

    def __init__(
        self,
        vector_store: Any,
        encryptor: Any = None,
        logger: logging.Logger | None = None,
        record_store: RecordStore | None = None,
    ) -> None:
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.store = record_store or RecordStore(vector_store, encryptor=encryptor, logger=self.logger)
        self.vs = self.store.vs
        self.encryptor = self.store.encryptor
        self.evidence = EvidenceStore(
            self.vs,
            encryptor=self.encryptor,
            bucket=str(getattr(vector_store, "evidence_bucket", "") or "audit-evidence"),
            logger=self.logger,
        )

    # ------------------------------------------------------------------ #
    # Logging
    # ------------------------------------------------------------------ #
    def _log(self, actor: Actor, action: str, target: str, detail: str = "", status: str = "OK") -> None:
        try:
            self.vs.append_audit_log(
                actor.user_id, actor.username, actor.role, action, f"{target} {detail}".strip(), status=status
            )
        except Exception as exc:  # pragma: no cover - logging must never break a write
            self.logger.warning("audit log write failed: %s", exc)

    def _deny(self, actor: Actor, action: str, detail: str) -> None:
        self._log(actor, "ACCESS_DENIED", action, detail, status="DENIED")

    def _require(self, actor: Actor, permission: str, action: str) -> None:
        if not actor.can(permission):
            self._deny(actor, action, f"missing permission {permission}")
            raise AuditAccessError(
                f"Your role ({actor.role_label or actor.role}) is not permitted to {action.replace('_', ' ')}."
            )

    # ------------------------------------------------------------------ #
    # Directory
    # ------------------------------------------------------------------ #
    def ensure_seeded(self) -> dict[str, Any]:
        """Idempotently load the 30-branch pilot register."""
        marker = self.store.get("meta", "directory_seed_v1")
        if marker and marker.get("branches") == len(BRANCH_SEED):
            return {"seeded": False, "branches": len(BRANCH_SEED), "districts": len(DISTRICT_SEED)}
        for district in DISTRICT_SEED:
            self.store.put("districts", district.code, {**district.to_dict(), "created_at": utc_now()})
        for branch in BRANCH_SEED:
            existing = self.store.get("branches", branch.code) or {}
            record = {
                **branch.to_dict(),
                "created_at": existing.get("created_at") or utc_now(),
                "updated_at": utc_now(),
            }
            self.store.put("branches", branch.code, record)
        self.store.put(
            "meta",
            "directory_seed_v1",
            {"branches": len(BRANCH_SEED), "districts": len(DISTRICT_SEED), "seeded_at": utc_now()},
        )
        self.logger.info("Audit directory seeded: %s branches / %s districts", len(BRANCH_SEED), len(DISTRICT_SEED))
        return {"seeded": True, "branches": len(BRANCH_SEED), "districts": len(DISTRICT_SEED)}

    def list_districts(self, actor: Actor) -> list[dict[str, Any]]:
        scope = scope_of(actor)
        districts = self.store.list("districts")
        branches = self.store.list("branches")
        if scope["mode"] == "districts":
            districts = [d for d in districts if d.get("code") in scope["districts"]]
        elif scope["mode"] == "branches":
            allowed = {b.get("district_code") for b in branches if b.get("code") in scope["branches"]}
            districts = [d for d in districts if d.get("code") in allowed]
        elif scope["mode"] == "none":
            districts = []
        for district in districts:
            district["branch_count"] = sum(
                1 for b in branches if b.get("district_code") == district.get("code")
            )
        return sorted(districts, key=lambda d: str(d.get("code")))

    def list_branches(
        self,
        actor: Actor,
        district_code: str = "",
        search: str = "",
        include_stats: bool = True,
    ) -> list[dict[str, Any]]:
        scope = scope_of(actor)
        branches = self.store.list("branches")
        if scope["mode"] == "districts":
            branches = [b for b in branches if b.get("district_code") in scope["districts"]]
        elif scope["mode"] == "branches":
            branches = [b for b in branches if b.get("code") in scope["branches"]]
        elif scope["mode"] == "none":
            branches = []
        if district_code:
            wanted = district_code.strip().upper()
            branches = [b for b in branches if b.get("district_code") == wanted]
        if search:
            needle = search.strip().lower()
            branches = [
                b
                for b in branches
                if needle in str(b.get("name", "")).lower()
                or needle in str(b.get("code", "")).lower()
                or needle in str(b.get("city", "")).lower()
            ]
        if include_stats:
            by_branch: dict[str, list[dict[str, Any]]] = {}
            for finding in self.store.list("findings"):
                by_branch.setdefault(str(finding.get("branch_code")), []).append(finding)
            engagement_counts: dict[str, int] = {}
            for engagement in self.store.list("engagements"):
                key = str(engagement.get("branch_code"))
                engagement_counts[key] = engagement_counts.get(key, 0) + 1
            for branch in branches:
                code = str(branch.get("code"))
                branch_findings = by_branch.get(code, [])
                open_findings = [
                    f
                    for f in branch_findings
                    if str(f.get("follow_up_status") or "").lower() not in {"rectified", "closed"}
                ]
                branch["stats"] = {
                    "findings": len(branch_findings),
                    "open_findings": len(open_findings),
                    "engagements": engagement_counts.get(code, 0),
                    "rating": rate_branch(branch_findings, code)["rating"] if branch_findings else "Not rated",
                    "exposure_etb": round(
                        sum(float(f.get("exposure_etb") or 0) for f in branch_findings), 2
                    ),
                }
                branch["cycle"] = audit_cycle_status(branch)
        return sorted(branches, key=lambda b: str(b.get("code")))

    def get_branch(self, actor: Actor, code: str) -> dict[str, Any]:
        branch = self.store.get("branches", code)
        if not branch:
            raise AuditNotFound(f"Branch {code} not found in the register.")
        if not self.can_access_branch(actor, code):
            self._deny(actor, "branch.read", code)
            raise AuditAccessError(f"Your scope does not include branch {code}.")
        branch["cycle"] = audit_cycle_status(branch)
        branch["rating"] = rate_branch(
            [f for f in self.store.list("findings") if f.get("branch_code") == code], code
        )
        return branch

    def upsert_branch(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        self._require(actor, "manage_audit_plan", "branch.upsert")
        code = str(payload.get("code") or "").strip().upper()
        if not code:
            raise AuditError("Branch code is required.")
        existing = self.store.get("branches", code) or {}
        record = {
            **existing,
            "code": code,
            "name": str(payload.get("name") or existing.get("name") or code)[:120],
            "district_code": str(payload.get("district_code") or existing.get("district_code") or "")[:12].upper(),
            "region": str(payload.get("region") or existing.get("region") or "")[:60],
            "city": str(payload.get("city") or existing.get("city") or "")[:60],
            "risk_tier": int(payload.get("risk_tier") or existing.get("risk_tier") or 3),
            "staff_count": int(payload.get("staff_count") or existing.get("staff_count") or 0),
            "last_audited": str(payload.get("last_audited") or existing.get("last_audited") or "")[:10],
            "next_audit_due": str(payload.get("next_audit_due") or existing.get("next_audit_due") or "")[:10],
            "status": str(payload.get("status") or existing.get("status") or "active")[:16],
            "updated_at": utc_now(),
            "created_at": existing.get("created_at") or utc_now(),
        }
        self.store.put("branches", code, record)
        self._log(actor, "BRANCH_UPSERT", code, record.get("name", ""))
        return record

    def can_access_branch(self, actor: Actor, branch_code: str) -> bool:
        scope = scope_of(actor)
        code = str(branch_code or "").strip().upper()
        if scope["mode"] == "all":
            return True
        if scope["mode"] == "branches":
            return code in scope["branches"]
        if scope["mode"] == "districts":
            branch = self.store.get("branches", code)
            return bool(branch) and branch.get("district_code") in scope["districts"]
        return False

    # ------------------------------------------------------------------ #
    # Lineage (append-only hash chain)
    # ------------------------------------------------------------------ #
    def _append_version(
        self,
        actor: Actor,
        entity_type: str,
        entity_id: str,
        action: str,
        snapshot: dict[str, Any],
        note: str = "",
        reason: str = "",
    ) -> dict[str, Any]:
        existing = self.list_versions(entity_type, entity_id)
        seq = (existing[-1]["seq"] + 1) if existing else 1
        prev_hash = existing[-1]["hash"] if existing else "GENESIS"
        payload_hash = canonical_hash(snapshot)
        record_hash = canonical_hash(
            {
                "prev": prev_hash,
                "seq": seq,
                "entity": f"{entity_type}:{entity_id}",
                "action": action,
                "payload": payload_hash,
                "actor": actor.user_id,
                "ts": utc_now(),
            }
        )
        version = {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "seq": seq,
            "action": action,
            "state": str(snapshot.get("status") or snapshot.get("state") or ""),
            "actor_id": actor.user_id,
            "actor_username": actor.username,
            "actor_role": actor.role,
            "note": str(note or "")[:1000],
            "reason": str(reason or "")[:1000],
            "prev_hash": prev_hash,
            "payload_hash": payload_hash,
            "hash": record_hash,
            "recorded_at": utc_now(),
            "snapshot": snapshot,
        }
        self.store.put("versions", f"{entity_type}:{entity_id}:{seq:04d}", version)
        self._update_anchor(record_hash)
        return version

    def _update_anchor(self, last_hash: str) -> None:
        """Daily tamper-evidence anchor (cheap alternative to a blockchain)."""
        today = datetime.now(timezone.utc).date().isoformat()
        anchor = self.store.get("anchors", today) or {"date": today, "versions": 0}
        anchor["versions"] = int(anchor.get("versions") or 0) + 1
        anchor["last_hash"] = last_hash
        anchor["updated_at"] = utc_now()
        self.store.put("anchors", today, anchor)

    def list_versions(self, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
        """Return the full hash chain for one entity via an indexed key-prefix scan."""
        versions = self.store.list_prefix("versions", f"{entity_type}:{entity_id}:")
        for version in versions:
            version.pop("snapshot", None)  # keep list payloads lean; snapshot lives on the record
        return sorted(versions, key=lambda v: int(v.get("seq") or 0))

    def get_version(self, entity_type: str, entity_id: str, seq: int) -> dict[str, Any]:
        record = self.store.get("versions", f"{entity_type}:{entity_id}:{int(seq):04d}")
        if not record:
            raise AuditNotFound(f"Version {seq} of {entity_type} {entity_id} not found.")
        return record

    def verify_lineage(self, entity_type: str, entity_id: str) -> dict[str, Any]:
        """Re-derive the whole chain from the stored snapshots.

        Detects (a) a link being broken, (b) a snapshot being edited after the
        fact, and (c) the payload hash not matching its recorded content.
        """
        versions = self.list_versions(entity_type, entity_id)
        if not versions:
            raise AuditNotFound(f"No version history for {entity_type} {entity_id}.")
        prev = "GENESIS"
        for summary in versions:
            seq = int(summary.get("seq") or 0)
            version = self.store.get("versions", f"{entity_type}:{entity_id}:{seq:04d}") or summary
            snapshot = version.get("snapshot")
            recomputed_payload = canonical_hash(snapshot) if snapshot is not None else version.get("payload_hash")
            expected = canonical_hash(
                {
                    "prev": prev,
                    "seq": seq,
                    "entity": f"{entity_type}:{entity_id}",
                    "action": version.get("action"),
                    "payload": version.get("payload_hash"),
                    "actor": version.get("actor_id"),
                    "ts": version.get("recorded_at"),
                }
            )
            if (
                version.get("prev_hash") != prev
                or version.get("hash") != expected
                or recomputed_payload != version.get("payload_hash")
            ):
                return {
                    "intact": False,
                    "broken_at_seq": seq,
                    "versions": len(versions),
                    "reason": "snapshot/content mismatch or broken link",
                }
            prev = str(version.get("hash"))
        return {"intact": True, "versions": len(versions), "head_hash": prev}

    def _effective_permissions(self, actor: Actor) -> dict[str, bool]:
        """Admin/executive sessions satisfy every workflow permission."""
        permissions = {str(k): bool(v) for k, v in (actor.permissions or {}).items()}
        if actor.is_admin:
            for key in (
                "create_findings", "submit_findings", "review_findings", "approve_reports",
                "lock_reports", "reopen_reports", "manage_engagements", "manage_maps",
                "verify_remediation", "view_all_branches", "manage_audit_plan",
            ):
                permissions[key] = True
        return permissions

    # ------------------------------------------------------------------ #
    # Engagements
    # ------------------------------------------------------------------ #
    def _next_id(self, prefix: str, collection: str) -> str:
        year = datetime.now(timezone.utc).year
        seq = self.store.next_sequence(f"{collection}_{year}")
        return f"{prefix}-{year}-{seq:04d}"

    def create_engagement(
        self,
        actor: Actor,
        branch_code: str,
        period: str = "",
        planned_start: str = "",
        planned_end: str = "",
        planned_hours: float = 0.0,
        team: Iterable[dict[str, Any]] | None = None,
        scope_note: str = "",
        engagement_type: str = "Branch Operations Audit",
    ) -> dict[str, Any]:
        self._require(actor, "manage_engagements", "engagement.create")
        code = str(branch_code or "").strip().upper()
        branch = self.store.get("branches", code)
        if not branch:
            raise AuditNotFound(f"Branch {code} is not in the audit register.")
        if not self.can_access_branch(actor, code):
            self._deny(actor, "engagement.create", code)
            raise AuditAccessError(f"Your scope does not include branch {code}.")
        for engagement in self.store.list("engagements"):
            if (
                engagement.get("branch_code") == code
                and engagement.get("period") == period
                and engagement.get("status") not in {"closed"}
                and engagement.get("engagement_type") == engagement_type
            ):
                raise AuditError(
                    f"An open {engagement_type} engagement already exists for {branch_label(code)} period {period}.",
                    code="duplicate",
                    status=409,
                )
        engagement_id = self._next_id("ENG", "engagements")
        record = {
            "engagement_id": engagement_id,
            "branch_code": code,
            "branch_name": branch.get("name", ""),
            "district_code": branch.get("district_code", ""),
            "region": branch.get("region", ""),
            "engagement_type": engagement_type,
            "period": period or datetime.now(timezone.utc).strftime("%Y-%m"),
            "status": "planned",
            "planned_start": planned_start,
            "planned_end": planned_end,
            "planned_hours": float(planned_hours or 0),
            "actual_hours": 0.0,
            "scope_note": str(scope_note or "")[:2000],
            "team": list(team or []),
            "lead_user_id": int(actor.user_id),
            "lead_username": actor.username,
            "created_by": int(actor.user_id),
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "locked_at": "",
            "rating": {},
        }
        self.store.put("engagements", engagement_id, record)
        self._append_version(actor, "engagement", engagement_id, "create", record)
        self._log(actor, "ENGAGEMENT_CREATE", engagement_id, f"{code} {record['period']}")
        return record

    def get_engagement(self, actor: Actor, engagement_id: str) -> dict[str, Any]:
        record = self.store.get("engagements", engagement_id)
        if not record:
            raise AuditNotFound(f"Engagement {engagement_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "engagement.read", engagement_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        findings = [f for f in self.store.list("findings") if f.get("engagement_id") == engagement_id]
        record["findings"] = sorted(findings, key=lambda f: -int(f.get("sequence") or 0))
        record["rating"] = rate_branch(findings, str(record.get("branch_code")))
        record["available_actions"] = available_actions("engagement", str(record.get("status")))
        return record

    def list_engagements(self, actor: Actor, **filters: Any) -> list[dict[str, Any]]:
        scope = scope_of(actor)
        items = self.store.list("engagements")
        branch_scope = self._branch_filter(actor)
        if branch_scope is not None:
            items = [e for e in items if e.get("branch_code") in branch_scope]
        if filters.get("branch_code"):
            items = [e for e in items if e.get("branch_code") == str(filters["branch_code"]).upper()]
        if filters.get("district_code"):
            items = [e for e in items if e.get("district_code") == str(filters["district_code"]).upper()]
        if filters.get("status"):
            items = [e for e in items if e.get("status") == filters["status"]]
        if filters.get("mine") and not scope["mode"] == "all":
            items = [
                e
                for e in items
                if int(e.get("lead_user_id") or 0) == actor.user_id
                or any(int(m.get("user_id") or 0) == actor.user_id for m in e.get("team") or [])
            ]
        findings = self.store.list("findings")
        for engagement in items:
            related = [f for f in findings if f.get("engagement_id") == engagement.get("engagement_id")]
            engagement["finding_count"] = len(related)
            engagement["open_findings"] = sum(
                1
                for f in related
                if str(f.get("follow_up_status") or "").lower() not in {"rectified", "closed"}
            )
        return sorted(items, key=lambda e: str(e.get("engagement_id")), reverse=True)

    def _branch_filter(self, actor: Actor) -> set[str] | None:
        scope = scope_of(actor)
        if scope["mode"] == "all":
            return None
        if scope["mode"] == "branches":
            return set(scope["branches"])
        if scope["mode"] == "districts":
            return {
                b.get("code")
                for b in self.store.list("branches")
                if b.get("district_code") in scope["districts"]
            }
        return set()

    def transition_engagement(
        self, actor: Actor, engagement_id: str, action: str, note: str = "", reason: str = ""
    ) -> dict[str, Any]:
        record = self.store.get("engagements", engagement_id)
        if not record:
            raise AuditNotFound(f"Engagement {engagement_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "engagement.transition", engagement_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")

        check = check_transition(
            "engagement",
            action,
            str(record.get("status")),
            actor.user_id,
            self._effective_permissions(actor),
            author_id=int(record.get("created_by") or 0),
            last_reviewer_id=int(record.get("last_reviewer_id") or 0) or None,
            reason=reason,
            note=note,
        )
        if not check.ok:
            raise AuditError(check.error, code="workflow_blocked", status=409)

        if action == "lock":
            open_children = [
                f
                for f in self.store.list("findings")
                if f.get("engagement_id") == engagement_id and f.get("status") != "locked"
            ]
            if open_children:
                raise AuditError(
                    f"{len(open_children)} finding(s) are not locked yet. Lock every finding before locking the branch report.",
                    code="workflow_blocked",
                    status=409,
                )

        record["status"] = check.target_state
        record["updated_at"] = utc_now()
        if action == "review":
            record["last_reviewer_id"] = actor.user_id
            record["last_reviewed_at"] = utc_now()
        if action == "approve":
            record["approved_by"] = actor.user_id
            record["approved_at"] = utc_now()
            record["rating"] = rate_branch(
                [f for f in self.store.list("findings") if f.get("engagement_id") == engagement_id],
                str(record.get("branch_code")),
            )
        if action == "lock":
            record["locked_at"] = utc_now()
            record["locked_by"] = actor.user_id
            self.seal_evidence(actor, "engagement", engagement_id, reason="Branch report locked — evidence set frozen")
            branch_code = str(record.get("branch_code"))
            branch = self.store.get("branches", branch_code) or {}
            branch["last_audited"] = datetime.now(timezone.utc).date().isoformat()
            branch["next_audit_due"] = (datetime.now(timezone.utc).date() + timedelta(days=365)).isoformat()
            branch["updated_at"] = utc_now()
            self.store.put("branches", branch_code, branch)
        self.store.put("engagements", engagement_id, record)
        self._append_version(
            actor, "engagement", engagement_id, action, record, note=note, reason=reason
        )
        self._log(actor, f"ENGAGEMENT_{action.upper()}", engagement_id, record["status"])
        return record

    # ------------------------------------------------------------------ #
    # Findings
    # ------------------------------------------------------------------ #
    def create_finding(self, actor: Actor, engagement_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self._require(actor, "create_findings", "finding.create")
        engagement = self.store.get("engagements", engagement_id)
        if not engagement:
            raise AuditNotFound(f"Engagement {engagement_id} not found.")
        if not self.can_access_branch(actor, str(engagement.get("branch_code"))):
            self._deny(actor, "finding.create", engagement_id)
            raise AuditAccessError(f"Your scope does not include {engagement.get('branch_code')}.")
        if str(engagement.get("status")) in {"locked", "closed", "approved"}:
            raise AuditError(
                f"Engagement {engagement_id} is {engagement.get('status')}; findings can no longer be added.",
                code="workflow_blocked",
                status=409,
            )

        severity = normalize_severity(str(payload.get("severity") or payload.get("risk_severity") or "medium"))
        area = str(payload.get("audit_area") or payload.get("area") or "")[:160]
        title = str(payload.get("finding_title") or payload.get("title") or "Untitled finding")[:200]
        fingerprint = finding_fingerprint(
            area=area,
            control_ref=str(payload.get("control_ref") or ""),
            root_cause=str(payload.get("root_cause") or payload.get("cause") or ""),
            title=title,
        )
        previous = [
            f
            for f in self.store.list("findings")
            if f.get("branch_code") == engagement.get("branch_code") and f.get("fingerprint") == fingerprint
        ]
        finding_id = self._next_id("FND", "findings")
        try:
            principal = float(payload.get("exposure_etb") or 0.0)
        except (TypeError, ValueError):
            principal = 0.0
        record = {
            "finding_id": finding_id,
            "engagement_id": engagement_id,
            "branch_code": engagement.get("branch_code"),
            "branch_name": engagement.get("branch_name"),
            "district_code": engagement.get("district_code"),
            "period": engagement.get("period"),
            "sequence": self.store.next_sequence(f"finding_seq_{engagement_id}"),
            "status": "draft",
            "finding_title": title,
            "audit_area": area,
            "control_ref": str(payload.get("control_ref") or "")[:160],
            "severity": severity,
            "risk_severity": str(payload.get("risk_severity") or severity.title())[:40],
            "criteria": str(payload.get("criteria") or "")[:4000],
            "condition": str(payload.get("condition") or "")[:4000],
            "cause": str(payload.get("root_cause") or payload.get("cause") or "")[:4000],
            "consequence": str(payload.get("consequence") or payload.get("potential_impact") or "")[:4000],
            "recommendation": str(payload.get("recommendation") or "")[:4000],
            "verification_evidence": str(payload.get("verification_evidence") or "")[:4000],
            "mgmt_response": str(payload.get("mgmt_response") or "")[:2000],
            "exposure_etb": round(principal, 2),
            "sample_size": payload.get("sample_size") or "",
            "exception_count": payload.get("exception_count") or "",
            "transaction_date": str(payload.get("transaction_date") or "")[:10],
            "target_due_date": str(payload.get("target_due_date") or "")[:10],
            "action_owner": str(payload.get("action_owner") or "")[:120],
            "is_demo": bool(payload.get("is_demo")),
            "follow_up_status": str(payload.get("follow_up_status") or "Unrectified")[:24],
            "annex_title": str(payload.get("annex_title") or "")[:200],
            "annex_columns": payload.get("annex_columns") or [],
            "annex_rows": payload.get("annex_rows") or [],
            "fingerprint": fingerprint,
            "recurrence_count": len(previous) + 1,
            "previous_findings": [f.get("finding_id") for f in previous][:10],
            "ai_metadata": {
                "model": str(payload.get("ai_model") or "")[:80],
                "prompt_version": str(payload.get("ai_prompt_version") or "")[:40],
                "chunk_ids": (payload.get("ai_chunk_ids") or [])[:20],
                "generated_at": utc_now(),
            },
            "redaction": {
                "pii_masked": bool(payload.get("pii_masked")),
                "tokens": int(payload.get("pii_token_count") or 0),
            },
            "evidence_hashes": payload.get("evidence_hashes") or [],
            "created_by": int(actor.user_id),
            "created_by_username": actor.username,
            "created_by_role": actor.role,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "submitted_at": "",
            "reviewed_at": "",
            "approved_at": "",
            "locked_at": "",
            "last_reviewer_id": 0,
            "review_note": "",
        }
        self.store.put("findings", finding_id, record)
        self._append_version(actor, "finding", finding_id, "create", record)
        self._log(actor, "FINDING_CREATE", finding_id, f"{record['severity']} · {title[:60]}")
        return record

    def get_finding(self, actor: Actor, finding_id: str) -> dict[str, Any]:
        record = self.store.get("findings", finding_id)
        if not record:
            raise AuditNotFound(f"Finding {finding_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "finding.read", finding_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        record["versions"] = self.list_versions("finding", finding_id)
        record["available_actions"] = available_actions("finding", str(record.get("status")))
        return record

    def update_finding(self, actor: Actor, finding_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        record = self.store.get("findings", finding_id)
        if not record:
            raise AuditNotFound(f"Finding {finding_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "finding.edit", finding_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        if str(record.get("status")) not in {"draft", "returned"}:
            raise AuditError(
                f"Finding {finding_id} is {record.get('status')} and is read-only. Use the review workflow to change it.",
                code="workflow_blocked",
                status=409,
            )
        if int(record.get("created_by") or 0) != actor.user_id and not (
            actor.can("review_findings") or actor.is_admin
        ):
            self._deny(actor, "finding.edit", finding_id)
            raise AuditAccessError("Only the author (or a reviewer/team lead) may edit a draft finding.")

        before = json.loads(json.dumps(record, default=str))
        editable = {
            "finding_title", "audit_area", "control_ref", "severity", "risk_severity", "criteria",
            "condition", "cause", "consequence", "recommendation", "verification_evidence",
            "mgmt_response", "exposure_etb", "sample_size", "exception_count", "transaction_date",
            "target_due_date", "action_owner", "annex_title", "annex_columns", "annex_rows",
        }
        for key in editable:
            if key in patch and patch[key] is not None:
                value = patch[key]
                if key == "severity":
                    value = normalize_severity(str(value))
                elif key == "exposure_etb":
                    try:
                        value = round(float(value or 0), 2)
                    except (TypeError, ValueError):
                        value = 0.0
                elif key in {"annex_columns", "annex_rows"}:
                    value = value if isinstance(value, list) else []
                else:
                    value = str(value)[:4000]
                record[key] = value
        record["updated_at"] = utc_now()
        record["last_edited_by"] = actor.user_id
        self.store.put("findings", finding_id, record)

        changed = sorted(k for k in editable if str(before.get(k)) != str(record.get(k)))
        version = self._append_version(
            actor, "finding", finding_id, "edit", record, note=f"changed: {', '.join(changed) or 'none'}"
        )
        self._log(actor, "FINDING_EDIT", finding_id, f"fields: {', '.join(changed)}")
        record["last_version"] = version
        return record

    def transition_finding(
        self, actor: Actor, finding_id: str, action: str, note: str = "", reason: str = ""
    ) -> dict[str, Any]:
        record = self.store.get("findings", finding_id)
        if not record:
            raise AuditNotFound(f"Finding {finding_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "finding.transition", finding_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")

        permissions = self._effective_permissions(actor)
        check = check_transition(
            "finding",
            action,
            str(record.get("status")),
            actor.user_id,
            permissions,
            author_id=int(record.get("created_by") or 0),
            last_reviewer_id=int(record.get("last_reviewer_id") or 0) or None,
            reason=reason,
            note=note,
        )
        if not check.ok:
            raise AuditError(check.error, code="workflow_blocked", status=409)

        record["status"] = check.target_state
        record["updated_at"] = utc_now()
        stamp = utc_now()
        if action == "submit":
            record["submitted_at"] = stamp
            record["review_note"] = ""
        elif action == "review":
            record["reviewed_at"] = stamp
            record["last_reviewer_id"] = actor.user_id
            record["review_note"] = note
        elif action == "return":
            record["returned_reason"] = reason
            record["returned_at"] = stamp
            record["review_note"] = reason
        elif action == "approve":
            record["approved_at"] = stamp
            record["approved_by"] = actor.user_id
            record["approval_note"] = note
        elif action == "lock":
            record["locked_at"] = stamp
            record["locked_by"] = actor.user_id
            self.seal_evidence(actor, "finding", finding_id, reason="Finding locked — evidence set frozen")
        elif action == "reopen":
            record["reopened_at"] = stamp
            record["reopened_by"] = actor.user_id
            record["reopen_reason"] = reason
        self.store.put("findings", finding_id, record)
        self._append_version(actor, "finding", finding_id, action, record, note=note, reason=reason)
        self._log(actor, f"FINDING_{action.upper()}", finding_id, f"→ {record['status']}")
        return record

    def list_findings(self, actor: Actor, **filters: Any) -> list[dict[str, Any]]:
        items = self.store.list("findings")
        allowed = self._branch_filter(actor)
        if allowed is not None:
            items = [f for f in items if f.get("branch_code") in allowed]
        if filters.get("branch_code"):
            items = [f for f in items if f.get("branch_code") == str(filters["branch_code"]).upper()]
        if filters.get("district_code"):
            items = [f for f in items if f.get("district_code") == str(filters["district_code"]).upper()]
        if filters.get("engagement_id"):
            items = [f for f in items if f.get("engagement_id") == filters["engagement_id"]]
        if filters.get("status"):
            wanted = {s.strip() for s in str(filters["status"]).split(",") if s.strip()}
            items = [f for f in items if f.get("status") in wanted]
        if filters.get("severity"):
            wanted = normalize_severity(str(filters["severity"]))
            items = [f for f in items if f.get("severity") == wanted]
        if filters.get("search"):
            needle = str(filters["search"]).lower()
            items = [
                f
                for f in items
                if needle in str(f.get("finding_title", "")).lower()
                or needle in str(f.get("condition", "")).lower()
                or needle in str(f.get("branch_name", "")).lower()
                or needle in str(f.get("finding_id", "")).lower()
            ]
        if filters.get("mine"):
            items = [f for f in items if int(f.get("created_by") or 0) == actor.user_id]
        items.sort(
            key=lambda f: (
                SEVERITY_ORDER.get(str(f.get("severity")), 5),
                -int(f.get("sequence") or 0),
            )
        )
        return items

    def review_queue(self, actor: Actor) -> dict[str, Any]:
        """Findings waiting on *this* role, split by the decision required."""
        queue = {
            "to_review": [],
            "to_approve": [],
            "to_lock": [],
            "returned_to_me": [],
            "self_authored_waiting": 0,
            "scope": scope_label(scope_of(actor)),
        }
        findings = self.list_findings(actor)
        for finding in findings:
            status = str(finding.get("status"))
            author = int(finding.get("created_by") or 0)
            is_author = author == actor.user_id
            if is_author and status in {"submitted", "reviewed", "approved"}:
                queue["self_authored_waiting"] += 1
            if status == "submitted" and actor.can("review_findings") and not is_author:
                queue["to_review"].append(finding)
            elif status == "reviewed" and actor.can("approve_reports") and not is_author:
                queue["to_approve"].append(finding)
            elif status == "approved" and actor.can("lock_reports"):
                queue["to_lock"].append(finding)
            elif status == "returned" and is_author:
                queue["returned_to_me"].append(finding)
        for key in ("to_review", "to_approve", "to_lock", "returned_to_me"):
            queue[key] = queue[key][:100]
            queue[f"{key}_count"] = len(queue[key])
        queue["self_authored_note"] = (
            f"{queue['self_authored_waiting']} of your own finding(s) are waiting on another officer — "
            "segregation of duties prevents you from reviewing or approving your own work."
            if queue["self_authored_waiting"]
            else ""
        )
        return queue


    # ------------------------------------------------------------------ #
    # Evidence custody (immutable, encrypted, hash-verified)
    # ------------------------------------------------------------------ #
    RETENTION_CLASSES: dict[str, tuple[str, int]] = {
        "AUDIT_EVIDENCE_7Y": ("Audit evidence — 7 years (NBE inspection)", 7),
        "AUDIT_EVIDENCE_10Y": ("Audit evidence — 10 years", 10),
        "WORKING_PAPER_5Y": ("Working paper — 5 years", 5),
        "TRANSIENT_90D": ("Transient working file — 90 days", 1),
    }

    def _entity_for_evidence(self, actor: Actor, entity_type: str, entity_id: str) -> dict[str, Any]:
        """Resolve and scope-check the record that evidence is being attached to."""
        kind = str(entity_type or "finding").strip().lower()
        if kind == "finding":
            record = self.store.get("findings", entity_id)
        elif kind == "engagement":
            record = self.store.get("engagements", entity_id)
        elif kind == "ticket":
            record = self.store.get("tickets", entity_id)
        else:
            raise AuditError(f"Unsupported evidence target '{entity_type}'.")
        if not record:
            raise AuditNotFound(f"{kind.title()} {entity_id} not found.")
        branch = str(record.get("branch_code") or "")
        if not self.can_access_branch(actor, branch):
            self._deny(actor, "evidence.access", f"{kind}:{entity_id}")
            raise AuditAccessError(f"Your scope does not include {branch}.")
        return record

    def attach_evidence(
        self,
        actor: Actor,
        entity_type: str,
        entity_id: str,
        data: bytes,
        filename: str = "evidence.bin",
        content_type: str = "application/octet-stream",
        purpose: str = "Working paper support",
        retention_class: str = "AUDIT_EVIDENCE_7Y",
        note: str = "",
    ) -> dict[str, Any]:
        """Store one evidence object and append it to the chain of custody."""
        self._require(actor, "create_findings", "evidence.upload")
        record = self._entity_for_evidence(actor, entity_type, entity_id)
        kind = str(entity_type or "finding").strip().lower()

        if kind == "finding" and str(record.get("status")) == "locked":
            raise AuditError(
                "This finding is locked; its evidence set is sealed. Upload evidence to the follow-up "
                "ticket or re-open the finding with Director authority.",
                code="workflow_blocked",
                status=409,
            )
        if kind == "ticket" and str(record.get("state")) == "Closed":
            raise AuditError("This ticket is closed and immutable.", code="workflow_blocked", status=409)

        rc = str(retention_class or "AUDIT_EVIDENCE_7Y").strip().upper()
        if rc not in self.RETENTION_CLASSES:
            raise AuditError(
                f"Unknown retention class '{retention_class}'. Allowed: {', '.join(sorted(self.RETENTION_CLASSES))}."
            )
        label, years = self.RETENTION_CLASSES[rc]

        try:
            stored = self.evidence.put(data, filename=filename)
        except EvidenceStoreError as exc:
            raise AuditError(str(exc), code="storage_error", status=503) from exc

        evidence_id = self._next_id("EVD", "evidence")
        safe_name = str(filename or "evidence.bin").replace(chr(92), "/").split("/")[-1][:120]
        retention_until = (datetime.now(timezone.utc) + timedelta(days=365 * years)).date().isoformat()
        entry = {
            "evidence_id": evidence_id,
            "entity_type": kind,
            "entity_id": entity_id,
            "branch_code": record.get("branch_code"),
            "district_code": record.get("district_code"),
            "finding_id": entity_id if kind == "finding" else record.get("finding_id", ""),
            "filename": safe_name,
            "content_type": str(content_type or "application/octet-stream")[:120],
            "size_bytes": stored["size"],
            "sha256": stored["sha256"],
            "storage_backend": stored["backend"],
            "storage_bucket": stored["bucket"],
            "storage_path": stored["path"],
            "encrypted": bool(stored["encrypted"]),
            "purpose": str(purpose or "Working paper support")[:160],
            "retention_class": rc,
            "retention_label": label,
            "retention_until": retention_until,
            "status": "Active",
            "sealed": False,
            "uploaded_by": int(actor.user_id),
            "uploaded_by_username": actor.username,
            "uploaded_by_role": actor.role,
            "uploaded_at": utc_now(),
            "verified_by": 0,
            "verified_at": "",
            "custody": [
                {
                    "ts": utc_now(),
                    "action": "UPLOADED",
                    "by": int(actor.user_id),
                    "username": actor.username,
                    "detail": f"{safe_name} · {stored['size']} bytes · sha256 {stored['sha256'][:16]}…",
                    "note": str(note or "")[:500],
                }
            ],
        }
        self.store.put("evidence", evidence_id, entry)
        self._append_version(actor, "evidence", evidence_id, "upload", entry)
        if kind == "finding":
            self._append_version(
                actor,
                "finding",
                entity_id,
                "evidence_attached",
                {**record, "evidence_id": evidence_id, "evidence_sha256": stored["sha256"]},
                note=f"{safe_name} ({stored['size']} bytes)",
            )
        self._log(actor, "EVIDENCE_UPLOAD", evidence_id, f"{safe_name} → {kind}:{entity_id}")
        return entry

    def list_evidence(self, actor: Actor, entity_type: str = "", entity_id: str = "") -> list[dict[str, Any]]:
        if entity_id:
            self._entity_for_evidence(actor, entity_type, entity_id)
        items = self.store.list("evidence")
        allowed = self._branch_filter(actor)
        if allowed is not None:
            items = [e for e in items if e.get("branch_code") in allowed]
        if entity_id:
            items = [e for e in items if e.get("entity_id") == entity_id and e.get("entity_type") == entity_type]
        return sorted(items, key=lambda e: str(e.get("uploaded_at")), reverse=True)

    def get_evidence(self, actor: Actor, evidence_id: str) -> dict[str, Any]:
        record = self.store.get("evidence", evidence_id)
        if not record:
            raise AuditNotFound(f"Evidence {evidence_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "evidence.read", evidence_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        record["versions"] = self.list_versions("evidence", evidence_id)
        return record

    def read_evidence(self, actor: Actor, evidence_id: str) -> tuple[bytes, dict[str, Any]]:
        """Fetch the object, re-verify its SHA-256, and record the access."""
        record = self.get_evidence(actor, evidence_id)
        try:
            blob = self.evidence.get(str(record.get("storage_path")), expected_sha=str(record.get("sha256")))
        except EvidenceStoreError as exc:
            self._log(actor, "EVIDENCE_INTEGRITY_FAIL", evidence_id, str(exc)[:200], status="CRITICAL")
            raise AuditError(str(exc), code="integrity_failure", status=409) from exc

        record.setdefault("custody", []).append(
            {
                "ts": utc_now(),
                "action": "VIEWED",
                "by": int(actor.user_id),
                "username": actor.username,
                "detail": f"sha256 re-verified {record.get('sha256', '')[:16]}…",
                "note": "",
            }
        )
        self.store.put("evidence", evidence_id, record)
        self._log(actor, "EVIDENCE_VIEW", evidence_id, str(record.get("filename")))
        return blob, record

    def verify_evidence(self, actor: Actor, evidence_id: str, note: str = "") -> dict[str, Any]:
        """Second-person verification of an evidence object (chain of custody)."""
        record = self.get_evidence(actor, evidence_id)
        self._require(actor, "verify_remediation", "evidence.verify")
        if int(record.get("uploaded_by") or 0) == actor.user_id:
            raise AuditError(
                "Segregation of duties: you cannot verify evidence you uploaded.",
                code="workflow_blocked",
                status=409,
            )
        if record.get("sealed"):
            raise AuditError("Evidence is sealed and its custody record is closed.", code="workflow_blocked", status=409)
        record["status"] = "Verified"
        record["verified_by"] = int(actor.user_id)
        record["verified_by_username"] = actor.username
        record["verified_at"] = utc_now()
        record.setdefault("custody", []).append(
            {
                "ts": utc_now(),
                "action": "VERIFIED",
                "by": int(actor.user_id),
                "username": actor.username,
                "detail": f"SHA-256 {record.get('sha256', '')[:16]}… independently confirmed",
                "note": str(note or "")[:500],
            }
        )
        self.store.put("evidence", evidence_id, record)
        self._append_version(actor, "evidence", evidence_id, "verify", record, note=note)
        self._log(actor, "EVIDENCE_VERIFY", evidence_id, f"by {actor.username}")
        return record

    def seal_evidence(self, actor: Actor, entity_type: str, entity_id: str, reason: str = "") -> int:
        """Freeze the evidence set of a locked finding/engagement."""
        sealed = 0
        for item in self.store.list("evidence"):
            if item.get("entity_id") != entity_id or item.get("entity_type") != entity_type:
                continue
            if item.get("sealed"):
                continue
            item["sealed"] = True
            item["status"] = "Sealed"
            item["sealed_at"] = utc_now()
            item["sealed_by"] = int(actor.user_id)
            item.setdefault("custody", []).append(
                {
                    "ts": utc_now(),
                    "action": "SEALED",
                    "by": int(actor.user_id),
                    "username": actor.username,
                    "detail": str(reason or "Record locked — evidence set frozen")[:200],
                    "note": "",
                }
            )
            self.store.put("evidence", str(item.get("evidence_id")), item)
            sealed += 1
        if sealed:
            self._log(actor, "EVIDENCE_SEAL", f"{entity_type}:{entity_id}", f"{sealed} object(s) sealed")
        return sealed

    # ------------------------------------------------------------------ #
    # Follow-up / Management Action Plan register (IIA 2500)
    # ------------------------------------------------------------------ #
    def create_ticket(
        self,
        actor: Actor,
        finding_id: str,
        action_plan: str = "",
        owner_name: str = "",
        owner_user_id: int = 0,
        target_date: str = "",
    ) -> dict[str, Any]:
        self._require(actor, "manage_maps", "ticket.create")
        finding = self.store.get("findings", finding_id)
        if not finding:
            raise AuditNotFound(f"Finding {finding_id} not found.")
        if not self.can_access_branch(actor, str(finding.get("branch_code"))):
            self._deny(actor, "ticket.create", finding_id)
            raise AuditAccessError(f"Your scope does not include {finding.get('branch_code')}.")
        if str(finding.get("status")) not in {"approved", "locked"}:
            raise AuditError(
                "Follow-up tickets can only be raised once the finding is approved by an Audit Manager.",
                code="workflow_blocked",
                status=409,
            )
        for ticket in self.store.list("tickets"):
            if ticket.get("finding_id") == finding_id and ticket.get("state") != "Closed":
                raise AuditError(
                    f"An open follow-up ticket already exists for {finding_id} ({ticket.get('ticket_id')}).",
                    code="duplicate",
                    status=409,
                )
        ticket_id = self._next_id("TKT", "tickets")
        record = {
            "ticket_id": ticket_id,
            "finding_id": finding_id,
            "engagement_id": finding.get("engagement_id"),
            "branch_code": finding.get("branch_code"),
            "branch_name": finding.get("branch_name"),
            "district_code": finding.get("district_code"),
            "severity": finding.get("severity"),
            "finding_title": finding.get("finding_title"),
            "action_plan": str(action_plan or finding.get("recommendation") or "")[:4000],
            "owner_name": str(owner_name or finding.get("action_owner") or "")[:120],
            "owner_user_id": int(owner_user_id or 0),
            "raised_by": int(actor.user_id),
            "raised_by_username": actor.username,
            "target_date": str(target_date or finding.get("target_due_date") or "")[:10],
            "state": "Open",
            "progress": [],
            "evidence": [],
            "closed_by": 0,
            "closed_at": "",
            "verified_by": 0,
            "verified_at": "",
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        self.store.put("tickets", ticket_id, record)
        self._append_version(actor, "ticket", ticket_id, "create", record)
        self._log(actor, "TICKET_CREATE", ticket_id, f"{ticket_id} ← {finding_id}")
        return record

    def list_tickets(self, actor: Actor, **filters: Any) -> list[dict[str, Any]]:
        items = self.store.list("tickets")
        allowed = self._branch_filter(actor)
        if allowed is not None:
            items = [t for t in items if t.get("branch_code") in allowed]
        if filters.get("state"):
            items = [t for t in items if t.get("state") == filters["state"]]
        if filters.get("branch_code"):
            items = [t for t in items if t.get("branch_code") == str(filters["branch_code"]).upper()]
        if filters.get("overdue"):
            items = [
                t for t in items if t.get("state") != "Closed" and due_bucket(str(t.get("target_date")))[1] > 0
            ]
        for ticket in items:
            bucket, days = due_bucket(str(ticket.get("target_date")))
            ticket["ageing"] = {"bucket": bucket, "days": days}
        return sorted(
            items,
            key=lambda t: (
                0 if t.get("state") != "Closed" else 1,
                -due_bucket(str(t.get("target_date")))[1],
            ),
        )

    def update_ticket(
        self,
        actor: Actor,
        ticket_id: str,
        progress_note: str = "",
        state: str = "",
        evidence: str = "",
    ) -> dict[str, Any]:
        record = self.store.get("tickets", ticket_id)
        if not record:
            raise AuditNotFound(f"Ticket {ticket_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "ticket.update", ticket_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        is_owner = int(record.get("owner_user_id") or 0) == actor.user_id
        if not (
            is_owner
            or actor.can("manage_maps")
            or actor.can("review_findings")
            or actor.can("verify_remediation")
        ):
            self._deny(actor, "ticket.update", ticket_id)
            raise AuditAccessError("Only the action owner or an audit reviewer may update this ticket.")
        if record.get("state") == "Closed":
            raise AuditError("Closed tickets are immutable; raise a new finding for a fresh exception.", code="workflow_blocked", status=409)
        if progress_note:
            record.setdefault("progress", []).append(
                {"ts": utc_now(), "by": actor.user_id, "username": actor.username, "note": progress_note[:2000]}
            )
        if evidence:
            record.setdefault("evidence", []).append(
                {"ts": utc_now(), "by": actor.user_id, "reference": evidence[:500]}
            )
        if state:
            allowed_states = {"Open", "In-Progress", "Overdue", "Ready for Verification"}
            if state not in allowed_states:
                raise AuditError(f"Invalid ticket state '{state}'. Allowed: {', '.join(sorted(allowed_states))}.")
            if state == "Ready for Verification" and int(record.get("raised_by") or 0) == actor.user_id:
                raise AuditError(
                    "Segregation of duties: the auditor who raised the finding cannot self-certify remediation.",
                    code="workflow_blocked",
                    status=409,
                )
            record["state"] = state
        record["updated_at"] = utc_now()
        self.store.put("tickets", ticket_id, record)
        self._append_version(actor, "ticket", ticket_id, "update", record, note=progress_note)
        self._log(actor, "TICKET_UPDATE", ticket_id, f"{record.get('state')}")
        return record

    def verify_ticket(self, actor: Actor, ticket_id: str, evidence: str = "", note: str = "") -> dict[str, Any]:
        self._require(actor, "verify_remediation", "ticket.verify")
        record = self.store.get("tickets", ticket_id)
        if not record:
            raise AuditNotFound(f"Ticket {ticket_id} not found.")
        if not self.can_access_branch(actor, str(record.get("branch_code"))):
            self._deny(actor, "ticket.verify", ticket_id)
            raise AuditAccessError(f"Your scope does not include {record.get('branch_code')}.")
        if record.get("state") == "Closed":
            raise AuditError(f"Ticket {ticket_id} is already closed.", code="workflow_blocked", status=409)
        if int(record.get("raised_by") or 0) == actor.user_id:
            raise AuditError(
                "Segregation of duties: the auditor who raised the finding cannot close it.",
                code="workflow_blocked",
                status=409,
            )
        if int(record.get("owner_user_id") or 0) == actor.user_id:
            raise AuditError(
                "Segregation of duties: an action owner cannot verify their own remediation.",
                code="workflow_blocked",
                status=409,
            )
        if not str(evidence or "").strip():
            raise AuditError("Verification requires a reference to the evidence inspected.")
        record["state"] = "Closed"
        record["verified_by"] = actor.user_id
        record["verified_by_username"] = actor.username
        record["verified_at"] = utc_now()
        record["closed_at"] = utc_now()
        record["closure_note"] = note[:2000]
        record.setdefault("evidence", []).append(
            {"ts": utc_now(), "by": actor.user_id, "reference": f"VERIFICATION: {evidence}"[:500]}
        )
        self.store.put("tickets", ticket_id, record)

        finding = self.store.get("findings", str(record.get("finding_id"))) or {}
        if finding:
            finding["follow_up_status"] = "Rectified"
            finding["rectified_at"] = utc_now()
            finding["mgmt_response"] = str(finding.get("mgmt_response") or "")[:1900]
            self.store.put("findings", str(record.get("finding_id")), finding)
            self._append_version(actor, "finding", str(record.get("finding_id")), "remediation_verified", finding, note=note)

        self._append_version(actor, "ticket", ticket_id, "verify_close", record, note=note)
        self._log(actor, "TICKET_VERIFY", ticket_id, f"closed by {actor.username}")
        return record

    # ------------------------------------------------------------------ #
    # Analytics
    # ------------------------------------------------------------------ #
    def branch_rating(self, actor: Actor, branch_code: str) -> dict[str, Any]:
        code = str(branch_code or "").strip().upper()
        if not self.can_access_branch(actor, code):
            self._deny(actor, "rating.read", code)
            raise AuditAccessError(f"Your scope does not include branch {code}.")
        findings = [f for f in self.store.list("findings") if f.get("branch_code") == code]
        rating = rate_branch(findings, code)
        rating["branch"] = self.store.get("branches", code) or {}
        return rating

    def dashboard(self, actor: Actor) -> dict[str, Any]:
        scope = scope_of(actor)
        queue = self.review_queue(actor)
        branches = self.list_branches(actor, include_stats=False)
        findings = self.list_findings(actor)
        tickets = self.list_tickets(actor)
        engagements = self.list_engagements(actor)

        by_severity: dict[str, int] = {}
        by_status: dict[str, int] = {}
        by_area: dict[str, int] = {}
        exposure = 0.0
        for finding in findings:
            by_severity[str(finding.get("severity"))] = by_severity.get(str(finding.get("severity")), 0) + 1
            by_status[str(finding.get("status"))] = by_status.get(str(finding.get("status")), 0) + 1
            area = str(finding.get("audit_area") or "Unclassified")
            by_area[area] = by_area.get(area, 0) + 1
            try:
                exposure += float(finding.get("exposure_etb") or 0)
            except (TypeError, ValueError):
                pass

        open_tickets = [t for t in tickets if t.get("state") != "Closed"]
        ageing: dict[str, int] = {}
        for ticket in open_tickets:
            bucket = str(ticket.get("ageing", {}).get("bucket") or "No target date")
            ageing[bucket] = ageing.get(bucket, 0) + 1

        ratings: dict[str, int] = {}
        for branch in branches:
            code = str(branch.get("code"))
            related = [f for f in findings if f.get("branch_code") == code]
            label = rate_branch(related, code)["rating"] if related else "Not rated"
            ratings[label] = ratings.get(label, 0) + 1

        # Cross-branch recurrence (k-anonymity: only clusters covering >= 3 branches)
        fingerprint_map: dict[str, dict[str, Any]] = {}
        for finding in findings:
            fp = str(finding.get("fingerprint") or "")
            if not fp:
                continue
            entry = fingerprint_map.setdefault(
                fp,
                {
                    "fingerprint": fp,
                    "title": finding.get("finding_title"),
                    "area": finding.get("audit_area"),
                    "branches": set(),
                    "severity": finding.get("severity"),
                },
            )
            entry["branches"].add(finding.get("branch_code"))
        clusters = [
            {
                "fingerprint": v["fingerprint"],
                "title": v["title"],
                "area": v["area"],
                "severity": v["severity"],
                "branch_count": len(v["branches"]),
                "branches": sorted(str(b) for b in v["branches"]),
            }
            for v in fingerprint_map.values()
            if len(v["branches"]) >= 3
        ]
        clusters.sort(key=lambda c: -c["branch_count"])

        cycle_times: list[float] = []
        for finding in findings:
            if finding.get("submitted_at") and finding.get("locked_at"):
                try:
                    start = datetime.strptime(str(finding["submitted_at"])[:19], "%Y-%m-%d %H:%M:%S")
                    end = datetime.strptime(str(finding["locked_at"])[:19], "%Y-%m-%d %H:%M:%S")
                    cycle_times.append((end - start).total_seconds() / 86400)
                except ValueError:
                    continue

        return {
            "generated_at": utc_now(),
            "scope": {**scope, "label": scope_label(scope)},
            "branch_count": len(branches),
            "coverage": coverage_stats(branches),
            "engagements": {
                "total": len(engagements),
                "by_status": dict(
                    sorted(
                        {
                            status: sum(1 for e in engagements if e.get("status") == status)
                            for status in {str(e.get("status")) for e in engagements}
                        }.items()
                    )
                ),
            },
            "findings": {
                "total": len(findings),
                "by_severity": by_severity,
                "by_status": by_status,
                "by_area": dict(sorted(by_area.items(), key=lambda kv: -kv[1])[:10]),
                "open": sum(
                    1 for f in findings if str(f.get("follow_up_status") or "").lower() not in {"rectified", "closed"}
                ),
                "rectified": sum(
                    1 for f in findings if str(f.get("follow_up_status") or "").lower() in {"rectified", "closed"}
                ),
                "exposure_etb": round(exposure, 2),
                "mean_days_to_lock": round(sum(cycle_times) / len(cycle_times), 1) if cycle_times else 0.0,
            },
            "tickets": {
                "total": len(tickets),
                "open": len(open_tickets),
                "overdue": sum(1 for t in open_tickets if int(t.get("ageing", {}).get("days") or 0) > 0),
                "closed": len(tickets) - len(open_tickets),
                "ageing": ageing,
            },
            "ratings": ratings,
            "recurrence_clusters": clusters[:10],
            "review_queue": {
                "to_review": len(queue["to_review"]),
                "to_approve": len(queue["to_approve"]),
                "to_lock": len(queue["to_lock"]),
                "returned_to_me": len(queue["returned_to_me"]),
            },
        }


    # ------------------------------------------------------------------ #
    # Board / NBE reporting pack with period locking
    # ------------------------------------------------------------------ #
    PERIOD_LOCK_ROLES: frozenset[str] = frozenset(
        {"audit_director", "chief_audit_officer", "admin"}
    )

    def board_pack(self, actor: Actor, period: str = "") -> dict[str, Any]:
        """Build (or return the locked snapshot of) the Board/NBE pack payload."""
        from .board_reports import build_pack_data, normalize_period, pack_hash

        try:
            key = normalize_period(period)
        except ValueError as exc:
            raise AuditError(str(exc)) from exc

        stored = self.store.get("periods", key) or {}
        if str(stored.get("status")) == "locked" and stored.get("snapshot"):
            snapshot = dict(stored["snapshot"])
            snapshot["locked"] = True
            snapshot["locked_at"] = stored.get("locked_at", "")
            snapshot["locked_by"] = stored.get("locked_by_username", "")
            snapshot["pack_hash"] = stored.get("pack_hash", "")
            snapshot["docx_sha256"] = stored.get("docx_sha256", "")
            snapshot["note"] = stored.get("note", "")
            snapshot["from_snapshot"] = True
            self._log(actor, "BOARD_PACK_VIEW", key, "locked snapshot")
            return snapshot

        scope = scope_of(actor)
        branches = self.list_branches(actor, include_stats=False)
        findings = self.list_findings(actor)
        tickets = self.list_tickets(actor)
        engagements = self.list_engagements(actor)
        data = build_pack_data(
            actor_label=f"{actor.username} ({actor.role_label or actor.role})",
            period_key=key,
            findings=findings,
            branches=branches,
            tickets=tickets,
            engagements=engagements,
            decision_owner="",
        )
        data["pack_hash"] = pack_hash(data)
        data["locked"] = False
        data["scope"] = {**scope, "label": scope_label(scope)}
        data["from_snapshot"] = False
        self._log(actor, "BOARD_PACK_BUILD", key, f"{data['current']['findings_total']} findings")
        return data

    def render_board_pack(self, actor: Actor, period: str = "") -> tuple[bytes, dict[str, Any]]:
        """Render the pack payload as .docx bytes and return it with its data."""
        from .board_reports import render_board_pack_docx

        data = self.board_pack(actor, period)
        docx_bytes = render_board_pack_docx(data)
        data["docx_sha256"] = hashlib.sha256(docx_bytes).hexdigest()
        return docx_bytes, data

    def lock_period(self, actor: Actor, period: str, note: str = "", docx_sha256: str = "") -> dict[str, Any]:
        """Freeze a period: the pack snapshot and its hash become immutable."""
        from .board_reports import normalize_period, pack_hash

        self._require(actor, "lock_reports", "period.lock")
        if not (actor.is_admin or actor.role in self.PERIOD_LOCK_ROLES):
            self._deny(actor, "period.lock", period)
            raise AuditAccessError(
                "Only the Internal Audit Director, the Chief Internal Audit Officer or a System Admin "
                "may lock a reporting period."
            )
        if not str(note or "").strip():
            raise AuditError("Locking a reporting period requires a written note (basis of preparation).")
        try:
            key = normalize_period(period)
        except ValueError as exc:
            raise AuditError(str(exc)) from exc

        existing = self.store.get("periods", key) or {}
        if str(existing.get("status")) == "locked":
            raise AuditError(
                f"Period {key} is already locked by {existing.get('locked_by_username')} at "
                f"{existing.get('locked_at')}.",
                code="duplicate",
                status=409,
            )

        data = self.board_pack(actor, key)
        if data.get("locked"):
            raise AuditError(f"Period {key} is already locked.", code="duplicate", status=409)
        snapshot = {k: v for k, v in data.items() if k not in {"scope", "from_snapshot"}}
        record = {
            "period": key,
            "period_label": snapshot.get("period_label", ""),
            "status": "locked",
            "pack_hash": snapshot.get("pack_hash") or pack_hash(snapshot),
            "docx_sha256": str(docx_sha256 or "")[:64],
            "snapshot": snapshot,
            "locked_by": int(actor.user_id),
            "locked_by_username": actor.username,
            "locked_by_role": actor.role,
            "locked_at": utc_now(),
            "note": str(note)[:1000],
            "unlock_history": existing.get("unlock_history") or [],
        }
        self.store.put("periods", key, record)
        self._append_version(actor, "period", key, "lock", record, note=note)
        self._log(actor, "PERIOD_LOCK", key, f"hash {record['pack_hash'][:16]}…")
        return {k: v for k, v in record.items() if k != "snapshot"}

    def unlock_period(self, actor: Actor, period: str, reason: str) -> dict[str, Any]:
        """Re-open a locked period (Director/CIAO only, reason mandatory)."""
        from .board_reports import normalize_period

        self._require(actor, "reopen_reports", "period.unlock")
        if not (actor.is_admin or actor.role in self.PERIOD_LOCK_ROLES):
            self._deny(actor, "period.unlock", period)
            raise AuditAccessError(
                "Only the Internal Audit Director, the Chief Internal Audit Officer or a System Admin "
                "may re-open a locked reporting period."
            )
        if not str(reason or "").strip():
            raise AuditError("Re-opening a locked period requires a written reason.")
        try:
            key = normalize_period(period)
        except ValueError as exc:
            raise AuditError(str(exc)) from exc
        record = self.store.get("periods", key) or {}
        if not record or str(record.get("status")) != "locked":
            raise AuditError(f"Period {key} is not locked.")
        record.setdefault("unlock_history", []).append(
            {
                "ts": utc_now(),
                "by": int(actor.user_id),
                "username": actor.username,
                "reason": str(reason)[:1000],
                "pack_hash": record.get("pack_hash"),
            }
        )
        record["status"] = "open"
        record["unlocked_at"] = utc_now()
        record["unlocked_by"] = int(actor.user_id)
        record["unlocked_by_username"] = actor.username
        record["unlock_reason"] = str(reason)[:1000]
        self.store.put("periods", key, record)
        self._append_version(actor, "period", key, "unlock", record, reason=reason)
        self._log(actor, "PERIOD_UNLOCK", key, str(reason)[:120])
        return {k: v for k, v in record.items() if k != "snapshot"}

    def list_periods(self, actor: Actor) -> list[dict[str, Any]]:
        items = []
        for record in self.store.list("periods"):
            items.append({k: v for k, v in record.items() if k not in {"snapshot", "unlock_history"}})
        return sorted(items, key=lambda r: str(r.get("period")), reverse=True)

    # ------------------------------------------------------------------ #
    # Demo data (explicitly requested only)
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # QAIP metrics and IIA Standards conformance
    # ------------------------------------------------------------------ #
    def qaip(self, actor: Actor, period: str = "") -> dict[str, Any]:
        """Quality metrics computed from everything this actor may see."""
        self._require(actor, "view_qaip", "qaip.view")
        try:
            period_key = normalize_period(period)
        except ValueError as exc:
            raise AuditError(str(exc), code="bad_period", status=422) from None
        label, _start, _end = period_bounds(period_key)
        data = build_qaip(
            self.list_findings(actor),
            self.list_engagements(actor),
            self.list_tickets(actor),
            self.list_evidence(actor),
            period_label=label,
            actor_label=f"{actor.username} ({actor.role_label or actor.role})",
        )
        data["period"] = period_key
        data["qaip_hash"] = qaip_hash(data)
        self._log(actor, "QAIP_VIEWED", period_key, f"score={data['overall_score']}")
        return data

    def render_qaip(self, actor: Actor, period: str = "") -> tuple[bytes, dict[str, Any]]:
        data = self.qaip(actor, period)
        content = render_qaip_docx(data)
        data["docx_sha256"] = hashlib.sha256(content).hexdigest()
        self._log(actor, "QAIP_DOCX", data.get("period", ""), f"sha256={data['docx_sha256'][:16]}")
        return content, data

    # ------------------------------------------------------------------ #
    # Consolidated audit report (enterprise / district / branch)
    # ------------------------------------------------------------------ #
    def consolidated_report(
        self,
        actor: Actor,
        period: str = "",
        scope_mode: str = "enterprise",
        scope_target: str = "",
    ) -> dict[str, Any]:
        self._require(actor, "export_consolidated", "report.consolidated")
        try:
            period_key = normalize_period(period)
        except ValueError as exc:
            raise AuditError(str(exc), code="bad_period", status=422) from None
        mode = str(scope_mode or "enterprise").strip().lower()
        if mode not in {"enterprise", "district", "branch"}:
            raise AuditError("Scope must be enterprise, district or branch.", code="bad_scope", status=422)
        target = str(scope_target or "").strip().upper()

        if mode == "district":
            if not target:
                raise AuditError("Choose a district for a district report.", code="bad_scope", status=422)
            if not self.can_access_branch(actor, f"{target}-001") and scope_of(actor)["mode"] != "all":
                self._deny(actor, "report.consolidated", f"district {target} outside scope")
                raise AuditAccessError(f"Your scope does not include district {target}.")
            label = f"District {target}"
        elif mode == "branch":
            if not target:
                raise AuditError("Choose a branch for a branch report.", code="bad_scope", status=422)
            if not self.can_access_branch(actor, target):
                self._deny(actor, "report.consolidated", f"branch {target} outside scope")
                raise AuditAccessError(f"Your scope does not include branch {target}.")
            label = f"Branch {branch_label(target)}"
        else:
            mode, target = "enterprise", ""
            scope = scope_of(actor)
            label = "Enterprise — " + scope_label(scope)

        qaip_data: dict[str, Any] = {}
        if actor.can("view_qaip"):
            try:
                qaip_data = self.qaip(actor, period_key)
            except (AuditError, AuditAccessError):  # pragma: no cover - defensive
                qaip_data = {}

        data = build_consolidated_data(
            actor_label=f"{actor.username} ({actor.role_label or actor.role})",
            period_key=period_key,
            findings=self.list_findings(actor),
            branches=self.list_branches(actor, include_stats=False),
            districts=self.list_districts(actor),
            tickets=self.list_tickets(actor),
            engagements=self.list_engagements(actor),
            evidence=self.list_evidence(actor),
            qaip=qaip_data,
            scope_label=label,
            scope_mode=mode,
            scope_target=target,
        )
        self._log(
            actor,
            "REPORT_CONSOLIDATED",
            f"{period_key} {mode}{(':' + target) if target else ''}",
            f"hash={data['consolidated_hash'][:16]}",
        )
        return data

    def render_consolidated(
        self,
        actor: Actor,
        period: str = "",
        scope_mode: str = "enterprise",
        scope_target: str = "",
        fmt: str = "docx",
    ) -> tuple[bytes, dict[str, Any], str]:
        data = self.consolidated_report(actor, period, scope_mode, scope_target)
        kind = str(fmt or "docx").lower()
        if kind == "xlsx":
            content = render_consolidated_xlsx(data)
            data["xlsx_sha256"] = hashlib.sha256(content).hexdigest()
        else:
            kind = "docx"
            content = render_consolidated_docx(data)
            data["docx_sha256"] = hashlib.sha256(content).hexdigest()
        filename = filename_for(data, kind)
        self._log(actor, f"REPORT_CONSOLIDATED_{kind.upper()}", filename, f"sha256={hashlib.sha256(content).hexdigest()[:16]}")
        return content, data, filename

    DEMO_AUTHOR_ID = -777
    DEMO_AUTHOR_NAME = "demo_seed"

    def seed_demo(self, actor: Actor) -> dict[str, Any]:
        """Create a small, clearly-labelled demo dataset for acceptance testing.

        The demo records are authored by a reserved pseudo-identity so that the
        officer who loads them is not their author: segregation of duties then
        allows that same officer to review, approve and lock them, which is what
        an acceptance test needs to exercise.
        """
        self._require(actor, "manage_audit_plan", "demo.seed")
        if self.store.get("meta", "demo_seed_v1"):
            raise AuditError("Demo dataset already exists; it is seeded only once.", code="duplicate", status=409)
        actor = Actor(
            user_id=self.DEMO_AUTHOR_ID,
            username=self.DEMO_AUTHOR_NAME,
            role="auditor",
            role_label="Demo dataset (automated)",
            is_admin=False,
            permissions=dict(actor.permissions),
            districts=list(actor.districts),
            branches=list(actor.branches),
            unit="Demo",
        )
        created = {"engagements": 0, "findings": 0, "tickets": 0}
        demo = [
            ("ADE-002", "2026-10", "Cash Management", "high", "Vault cash held above approved limit for 3 consecutive days", 250000),
            ("ADE-002", "2026-10", "KYC / Due Diligence", "medium", "Two account files missing refreshed customer identification", 0),
            ("ADW-002", "2026-10", "Ticket Vouching (Transaction Processing)", "critical", "Withdrawal paid without customer signature verification", 480000),
            ("ADM-001", "2026-09", "Suspense & GL Reconciliation", "high", "System suspense balance aged beyond 30 days without investigation", 320000),
        ]
        engagement_ids: dict[str, str] = {}
        for branch_code, period, area, severity, title, exposure in demo:
            key = f"{branch_code}:{period}"
            if key not in engagement_ids:
                engagement = self.create_engagement(
                    actor,
                    branch_code,
                    period=period,
                    planned_start=f"{period}-01",
                    planned_end=f"{period}-28",
                    planned_hours=40,
                    scope_note="DEMO dataset for acceptance testing — not a real audit engagement.",
                    engagement_type="Branch Operations Audit",
                )
                engagement_ids[key] = engagement["engagement_id"]
                created["engagements"] += 1
                self.transition_engagement(actor, engagement["engagement_id"], "start")
            finding = self.create_finding(
                actor,
                engagement_ids[key],
                {
                    "finding_title": title,
                    "audit_area": area,
                    "severity": severity,
                    "criteria": "Internal control procedure requires documented approval and immediate reconciliation.",
                    "condition": title,
                    "root_cause": "Operating Effectiveness Failure — control bypassed under workload pressure.",
                    "consequence": "Potential loss and regulatory criticism if the exception remains undetected.",
                    "recommendation": "1. Reinstate dual control. 2. Reconcile daily. 3. Report monthly to District Manager.",
                    "exposure_etb": exposure,
                    "target_due_date": (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat(),
                    "action_owner": "Branch Manager",
                    "is_demo": True,
                },
            )
            created["findings"] += 1
            try:
                self.transition_finding(actor, finding["finding_id"], "submit")
            except AuditError:
                pass
        self.store.put("meta", "demo_seed_v1", {"at": utc_now(), "by": actor.username})
        self._log(actor, "DEMO_SEED", "pilot", json.dumps(created))
        return created
