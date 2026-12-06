"""Tornado API for the enterprise audit register (directory, workflow, MAP, analytics).

Every endpoint is authenticated through the same channel as the rest of the Mini
App (signed Telegram ``initData`` or the admin passcode), then authorised twice:
once for "may this role call this endpoint", and once inside the repository for
"may this role see this branch".  Failures are logged as ``ACCESS_DENIED`` rows in
the persistent audit log.
"""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from typing import Any, Callable

import tornado.web

from .audit_repository import (
    AuditAccessError,
    AuditError,
    AuditRepository,
    actor_from_identity,
    scope_label,
    scope_of,
)
from .org_directory import pilot_summary

_MAX_BODY = 2 * 1024 * 1024  # 2 MB is plenty for a finding + annex rows
_MAX_EVIDENCE_BODY = 9 * 1024 * 1024  # base64 of a 6 MB evidence object + envelope


class _EnterpriseBase(tornado.web.RequestHandler):
    """Shared plumbing: auth, JSON parsing, and consistent error envelopes."""

    def initialize(
        self,
        settings: Any = None,
        store: Any = None,
        logger: logging.Logger | None = None,
        access: Any = None,
        engine: Any = None,
        bot: Any = None,
        audit_repo: AuditRepository | None = None,
        authorize: Callable[..., Any] | None = None,
    ) -> None:
        self.settings_obj = settings
        self.store = store
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.access = access
        self.engine = engine
        self.bot = bot
        self.repo = audit_repo
        self._authorize = authorize

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Content-Type-Options", "nosniff")

    # -- auth ---------------------------------------------------------------
    def _identity(self, action: str) -> dict[str, Any] | None:
        if self.repo is None or self._authorize is None:
            self.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
            self.finish(json.dumps({"ok": False, "error": "Enterprise register is not initialised."}))
            return None
        return self._authorize(self, self.settings_obj, self.access, action, store=self.store)

    def _actor(self, action: str):
        identity = self._identity(action)
        if identity is None:
            return None
        return actor_from_identity(identity)

    # -- io -----------------------------------------------------------------
    def _body(self, max_bytes: int = _MAX_BODY) -> dict[str, Any]:
        raw = self.request.body or b""
        if len(raw) > max_bytes:
            raise AuditError("Request payload too large.", code="payload_too_large", status=413)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AuditError(f"Invalid JSON body: {exc}", code="bad_json") from exc
        return parsed if isinstance(parsed, dict) else {}

    def _send(self, payload: dict[str, Any], status: int = 200) -> None:
        self.set_status(status)
        self.finish(json.dumps({"ok": True, **payload}, ensure_ascii=False, default=str))

    def _fail(self, exc: Exception) -> None:
        if isinstance(exc, AuditError):
            status = exc.status
            code = exc.code
            message = exc.message
        else:
            self.logger.exception("enterprise API failure: %s", exc)
            status, code, message = 500, "server_error", "Unexpected server error."
        self.set_status(status)
        self.finish(json.dumps({"ok": False, "error": message, "code": code}, ensure_ascii=False))


class DirectoryApiHandler(_EnterpriseBase):
    """GET /api/directory — districts & branches in the caller's scope."""

    async def get(self) -> None:
        actor = self._actor("directory.read")
        if actor is None:
            return
        try:
            district = self.get_argument("district", "")
            search = self.get_argument("search", "")
            branches = self.repo.list_branches(actor, district_code=district, search=search)
            districts = self.repo.list_districts(actor)
            self._send(
                {
                    "scope": scope_of(actor),
                    "scope_label": scope_label(scope_of(actor)),
                    "districts": districts,
                    "branches": branches,
                    "summary": pilot_summary(),
                    "role": actor.role,
                    "role_label": actor.role_label,
                }
            )
        except Exception as exc:  # noqa: BLE001 - mapped to a JSON error envelope
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("directory.write")
        if actor is None:
            return
        try:
            body = self._body()
            action = str(body.get("action") or "upsert_branch")
            if action == "seed":
                self._send({"result": self.repo.ensure_seeded()})
                return
            if action != "upsert_branch":
                raise AuditError(f"Unknown directory action '{action}'.")
            record = self.repo.upsert_branch(actor, body.get("branch") or {})
            self._send({"branch": record})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class EngagementsApiHandler(_EnterpriseBase):
    """GET/POST /api/engagements — the branch audit lifecycle."""

    async def get(self) -> None:
        actor = self._actor("engagement.read")
        if actor is None:
            return
        try:
            status = self.get_argument("status", "")
            branch = self.get_argument("branch", "")
            mine = self.get_argument("mine", "") in {"1", "true", "yes"}
            engagements = self.repo.list_engagements(
                actor, status=status, branch_code=branch, mine=mine
            )
            engagement_id = self.get_argument("id", "")
            if engagement_id:
                self._send({"engagement": self.repo.get_engagement(actor, engagement_id)})
                return
            self._send({"engagements": engagements, "count": len(engagements)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("engagement.write")
        if actor is None:
            return
        try:
            body = self._body()
            action = str(body.get("action") or "create")
            if action == "create":
                record = self.repo.create_engagement(
                    actor,
                    str(body.get("branch_code") or ""),
                    period=str(body.get("period") or ""),
                    planned_start=str(body.get("planned_start") or ""),
                    planned_end=str(body.get("planned_end") or ""),
                    planned_hours=float(body.get("planned_hours") or 0),
                    team=body.get("team") or [],
                    scope_note=str(body.get("scope_note") or ""),
                    engagement_type=str(body.get("engagement_type") or "Branch Operations Audit"),
                )
                self._send({"engagement": record}, status=201)
                return
            if action == "transition":
                record = self.repo.transition_engagement(
                    actor,
                    str(body.get("engagement_id") or ""),
                    str(body.get("transition") or body.get("state") or ""),
                    note=str(body.get("note") or ""),
                    reason=str(body.get("reason") or ""),
                )
                self._send({"engagement": record})
                return
            raise AuditError(f"Unknown engagement action '{action}'.")
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class FindingsApiHandler(_EnterpriseBase):
    """GET/POST /api/findings — the finding register and maker-checker workflow."""

    async def get(self) -> None:
        actor = self._actor("finding.read")
        if actor is None:
            return
        try:
            finding_id = self.get_argument("id", "")
            if finding_id:
                self._send({"finding": self.repo.get_finding(actor, finding_id)})
                return
            findings = self.repo.list_findings(
                actor,
                branch_code=self.get_argument("branch", ""),
                district_code=self.get_argument("district", ""),
                engagement_id=self.get_argument("engagement", ""),
                status=self.get_argument("status", ""),
                severity=self.get_argument("severity", ""),
                search=self.get_argument("search", ""),
                mine=self.get_argument("mine", "") in {"1", "true", "yes"},
            )
            limit = min(int(self.get_argument("limit", "200") or 200), 500)
            self._send({"findings": findings[:limit], "count": len(findings)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("finding.write")
        if actor is None:
            return
        try:
            body = self._body()
            action = str(body.get("action") or "create")
            finding_id = str(body.get("finding_id") or "")
            if action == "create":
                record = self.repo.create_finding(
                    actor, str(body.get("engagement_id") or ""), body.get("finding") or body
                )
                self._send({"finding": record}, status=201)
                return
            if action == "update":
                record = self.repo.update_finding(actor, finding_id, body.get("patch") or body)
                self._send({"finding": record})
                return
            if action in {"submit", "review", "return", "approve", "lock", "reopen"}:
                record = self.repo.transition_finding(
                    actor,
                    finding_id,
                    action,
                    note=str(body.get("note") or ""),
                    reason=str(body.get("reason") or ""),
                )
                self._send({"finding": record})
                return
            raise AuditError(f"Unknown finding action '{action}'.")
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class ReviewQueueApiHandler(_EnterpriseBase):
    """GET /api/review-queue — what my role must act on right now."""

    async def get(self) -> None:
        actor = self._actor("queue.read")
        if actor is None:
            return
        try:
            self._send({"queue": self.repo.review_queue(actor)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class TicketsApiHandler(_EnterpriseBase):
    """GET/POST /api/tickets — Management Action Plan follow-up register."""

    async def get(self) -> None:
        actor = self._actor("ticket.read")
        if actor is None:
            return
        try:
            tickets = self.repo.list_tickets(
                actor,
                state=self.get_argument("state", ""),
                branch_code=self.get_argument("branch", ""),
                overdue=self.get_argument("overdue", "") in {"1", "true", "yes"},
            )
            self._send({"tickets": tickets, "count": len(tickets)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("ticket.write")
        if actor is None:
            return
        try:
            body = self._body()
            action = str(body.get("action") or "create")
            if action == "create":
                record = self.repo.create_ticket(
                    actor,
                    str(body.get("finding_id") or ""),
                    action_plan=str(body.get("action_plan") or ""),
                    owner_name=str(body.get("owner_name") or ""),
                    owner_user_id=int(body.get("owner_user_id") or 0),
                    target_date=str(body.get("target_date") or ""),
                )
                self._send({"ticket": record}, status=201)
                return
            if action == "update":
                record = self.repo.update_ticket(
                    actor,
                    str(body.get("ticket_id") or ""),
                    progress_note=str(body.get("progress_note") or ""),
                    state=str(body.get("state") or ""),
                    evidence=str(body.get("evidence") or ""),
                )
                self._send({"ticket": record})
                return
            if action == "verify":
                record = self.repo.verify_ticket(
                    actor,
                    str(body.get("ticket_id") or ""),
                    evidence=str(body.get("evidence") or ""),
                    note=str(body.get("note") or ""),
                )
                self._send({"ticket": record})
                return
            raise AuditError(f"Unknown ticket action '{action}'.")
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class DashboardApiHandler(_EnterpriseBase):
    """GET /api/dashboard — coverage, ratings, ageing, recurrence clusters."""

    async def get(self) -> None:
        actor = self._actor("dashboard.read")
        if actor is None:
            return
        try:
            self._send({"dashboard": self.repo.dashboard(actor)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class LineageApiHandler(_EnterpriseBase):
    """GET /api/lineage — append-only version chain with tamper verification."""

    async def get(self) -> None:
        actor = self._actor("lineage.read")
        if actor is None:
            return
        try:
            entity_type = self.get_argument("entity_type", "finding")
            entity_id = self.get_argument("entity_id", "")
            if not entity_id:
                raise AuditError("entity_id is required.")
            if entity_type == "finding":
                self.repo.get_finding(actor, entity_id)  # scope check
            elif entity_type == "engagement":
                self.repo.get_engagement(actor, entity_id)
            versions = self.repo.list_versions(entity_type, entity_id)
            payload: dict[str, Any] = {"entity_type": entity_type, "entity_id": entity_id, "versions": versions}
            if self.get_argument("verify", "") in {"1", "true", "yes"}:
                payload["integrity"] = self.repo.verify_lineage(entity_type, entity_id)
            self._send(payload)
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class SeedDemoApiHandler(_EnterpriseBase):
    """POST /api/seed-demo — load a clearly-labelled demonstration dataset once."""

    async def post(self) -> None:
        actor = self._actor("demo.seed")
        if actor is None:
            return
        try:
            self._send({"created": self.repo.seed_demo(actor)}, status=201)
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)




class EvidenceApiHandler(_EnterpriseBase):
    """GET/POST /api/evidence — immutable evidence objects with chain of custody."""

    async def get(self) -> None:
        actor = self._actor("evidence.read")
        if actor is None:
            return
        try:
            evidence_id = self.get_argument("id", "")
            if evidence_id:
                if self.get_argument("download", "") in {"1", "true", "yes"}:
                    blob, record = self.repo.read_evidence(actor, evidence_id)
                    self.set_header("Content-Type", str(record.get("content_type") or "application/octet-stream"))
                    self.set_header(
                        "Content-Disposition",
                        f'attachment; filename="{record.get("filename") or "evidence.bin"}"',
                    )
                    self.set_header("X-Evidence-SHA256", str(record.get("sha256") or ""))
                    self.finish(blob)
                    return
                self._send({"evidence": self.repo.get_evidence(actor, evidence_id)})
                return
            items = self.repo.list_evidence(
                actor,
                entity_type=self.get_argument("entity_type", ""),
                entity_id=self.get_argument("entity_id", ""),
            )
            self._send({"evidence": items, "count": len(items)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("evidence.write")
        if actor is None:
            return
        try:
            body = self._body(_MAX_EVIDENCE_BODY)
            action = str(body.get("action") or "upload")
            if action == "upload":
                from .evidence_store import EvidenceStore, EvidenceStoreError

                try:
                    blob = EvidenceStore.decode_upload(str(body.get("data_base64") or ""))
                except EvidenceStoreError as exc:
                    raise AuditError(str(exc)) from exc
                record = self.repo.attach_evidence(
                    actor,
                    str(body.get("entity_type") or "finding"),
                    str(body.get("entity_id") or ""),
                    blob,
                    filename=str(body.get("filename") or "evidence.bin"),
                    content_type=str(body.get("content_type") or "application/octet-stream"),
                    purpose=str(body.get("purpose") or "Working paper support"),
                    retention_class=str(body.get("retention_class") or "AUDIT_EVIDENCE_7Y"),
                    note=str(body.get("note") or ""),
                )
                self._send({"evidence": record}, status=201)
                return
            if action == "verify":
                record = self.repo.verify_evidence(
                    actor, str(body.get("evidence_id") or ""), note=str(body.get("note") or "")
                )
                self._send({"evidence": record})
                return
            raise AuditError(f"Unknown evidence action '{action}'.")
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class BoardPackApiHandler(_EnterpriseBase):
    """GET/POST /api/board-pack — Board/NBE pack generation and period locking."""

    async def get(self) -> None:
        actor = self._actor("board_pack.read")
        if actor is None:
            return
        try:
            if self.get_argument("periods", "") in {"1", "true", "yes"}:
                self._send({"periods": self.repo.list_periods(actor)})
                return
            period = self.get_argument("period", "")
            if self.get_argument("format", "json") == "docx":
                blob, data = self.repo.render_board_pack(actor, period)
                filename = f"Board_Audit_Committee_Report_{data.get('period', 'pack')}.docx"
                self.set_header(
                    "Content-Type",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
                self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.set_header("X-Pack-SHA256", str(data.get("pack_hash") or ""))
                self.finish(blob)
                return
            self._send({"pack": self.repo.board_pack(actor, period)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        actor = self._actor("board_pack.write")
        if actor is None:
            return
        try:
            body = self._body()
            action = str(body.get("action") or "lock")
            period = str(body.get("period") or "")
            if action == "lock":
                docx_sha = str(body.get("docx_sha256") or "")
                if not docx_sha:
                    try:
                        blob, data = self.repo.render_board_pack(actor, period)
                        docx_sha = __import__("hashlib").sha256(blob).hexdigest()
                    except Exception:  # rendering is optional for locking
                        docx_sha = ""
                record = self.repo.lock_period(
                    actor, period, note=str(body.get("note") or ""), docx_sha256=docx_sha
                )
                self._send({"period": record})
                return
            if action == "unlock":
                record = self.repo.unlock_period(actor, period, reason=str(body.get("reason") or ""))
                self._send({"period": record})
                return
            raise AuditError(f"Unknown board-pack action '{action}'.")
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

def build_enterprise_handlers(deps: dict[str, Any]) -> list[tuple[Any, ...]]:
    """Route table fragments merged into the main Tornado application."""
    return [
        (r"/api/directory/?", DirectoryApiHandler, deps),
        (r"/api/engagements/?", EngagementsApiHandler, deps),
        (r"/api/findings/?", FindingsApiHandler, deps),
        (r"/api/review-queue/?", ReviewQueueApiHandler, deps),
        (r"/api/tickets/?", TicketsApiHandler, deps),
        (r"/api/dashboard/?", DashboardApiHandler, deps),
        (r"/api/lineage/?", LineageApiHandler, deps),
        (r"/api/evidence/?", EvidenceApiHandler, deps),
        (r"/api/board-pack/?", BoardPackApiHandler, deps),
        (r"/api/seed-demo/?", SeedDemoApiHandler, deps),
    ]
