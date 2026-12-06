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
from .delivery import DeliveryError, send_document, normalise_spec, sign_download, verify_download
from .org_directory import pilot_summary
from .web_identity import SESSION_COOKIE, IdentityError, IdentityService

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
        identity: Any = None,
    ) -> None:
        self.settings_obj = settings
        self.store = store
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.access = access
        self.engine = engine
        self.bot = bot
        self.repo = audit_repo
        self._authorize = authorize
        self.identity = identity

    def set_default_headers(self) -> None:
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Content-Type-Options", "nosniff")

    # -- auth ---------------------------------------------------------------
    def _passcode_identity(self) -> dict[str, Any]:
        """Full-permission identity for the configured admin passcode (single-operator deployments)."""

        return {
            "mode": "passcode",
            "user_id": 0,
            "username": "admin_passcode",
            "role": "admin",
            "role_label": "System Admin",
            "unit": "Head Office",
            "districts": [],
            "branches": [],
            "is_admin": True,
            "can_upload": True,
            "permissions": {"__all__": True},
        }

    def _telegram_identity(self, user_id: int) -> dict[str, Any] | None:
        """Rebuild the identity of a Telegram officer from the RBAC controller."""

        access = self.access
        if access is None or not access.is_authorized(user_id):
            return None
        info = access.get_user_role_info(user_id)
        return {
            "mode": "telegram",
            "user_id": int(user_id),
            "username": str(info.get("username") or f"user{user_id}"),
            "role": info["role"],
            "role_label": info["role_label"],
            "unit": info.get("unit") or "",
            "districts": list(info.get("districts") or []),
            "branches": list(info.get("branches") or []),
            "is_admin": bool(info.get("is_admin")),
            "can_upload": bool(access.can_upload(user_id)),
            "permissions": dict(info["permissions"]),
        }

    def _token_identity(self, action: str) -> dict[str, Any] | None:
        """Authorise a one-artifact download link (``?t=…``) minted by /api/download-link."""

        token = self.get_argument("t", "")
        if not token:
            return None
        spec = self._artifact_spec()
        if spec is None:
            self.set_status(HTTPStatus.FORBIDDEN)
            self.finish(json.dumps({"ok": False, "error": "This endpoint does not accept download links."}))
            return {"__denied__": True}
        try:
            payload = verify_download(self.settings_obj, token, spec)
        except DeliveryError as exc:
            self.set_status(HTTPStatus.FORBIDDEN)
            self.finish(json.dumps({"ok": False, "error": str(exc), "code": "bad_download_link"}))
            return {"__denied__": True}
        uid = int(payload.get("u") or 0)
        identity = self._passcode_identity() if uid == 0 else self._telegram_identity(uid)
        if identity is None:
            self.set_status(HTTPStatus.FORBIDDEN)
            self.finish(json.dumps({"ok": False, "error": "This download link is not valid any more."}))
            return {"__denied__": True}
        return identity

    def _artifact_spec(self) -> str | None:
        """Override in handlers whose output is downloadable by link token."""

        return None

    def _identity(self, action: str) -> dict[str, Any] | None:
        token_identity = self._token_identity(action)
        if token_identity is not None:
            if token_identity.get("__denied__"):
                return None
            return token_identity
        if self.repo is None or self._authorize is None:
            self.set_status(HTTPStatus.SERVICE_UNAVAILABLE)
            self.finish(json.dumps({"ok": False, "error": "Enterprise register is not initialised."}))
            return None
        return self._authorize(
            self, self.settings_obj, self.access, action, store=self.store, identity=self.identity
        )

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

    async def _maybe_deliver(
        self,
        identity: dict[str, Any],
        data: bytes,
        filename: str,
        caption: str,
        mime: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        """Honour ``deliver=chat|both`` for a rendered artifact.

        ``chat`` sends the file to the officer's Telegram chat and stops there;
        ``both`` sends it *and* returns the bytes so the WebView can also save it.
        """

        mode = str(self.get_argument("deliver", "") or "").strip().lower()
        if mode not in {"chat", "both"}:
            for key, value in (extra_headers or {}).items():
                self.set_header(key, value)
            self.set_header("Content-Type", mime)
            self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.finish(data)
            return
        uid = int(identity.get("user_id") or 0)
        result = await send_document(self.bot, uid, data, filename, caption)
        self.store_log(identity, "EXPORT_CHAT", f"{filename} ({len(data)} bytes)")
        if mode == "chat":
            self.set_header("Content-Type", "application/json; charset=utf-8")
            self.finish(
                json.dumps(
                    {
                        "ok": bool(result.get("sent")),
                        "sent_to_chat": bool(result.get("sent")),
                        "filename": filename,
                        "reason": result.get("reason", ""),
                        "error": result.get("reason", ""),
                    },
                    ensure_ascii=False,
                )
            )
            return
        for key, value in (extra_headers or {}).items():
            self.set_header(key, value)
        self.set_header("X-Sent-To-Chat", "1" if result.get("sent") else "0")
        if not result.get("sent") and result.get("reason"):
            self.set_header("X-Chat-Error", str(result["reason"])[:180])
        self.set_header("Content-Type", mime)
        self.set_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.finish(data)

    @staticmethod
    def _actor_identity(actor: Any) -> dict[str, Any]:
        payload = actor.to_dict() if hasattr(actor, "to_dict") else {}
        return {
            "user_id": int(payload.get("user_id") or 0),
            "username": str(payload.get("username") or ""),
            "role": str(payload.get("role") or ""),
        }

    def store_log(self, identity: dict[str, Any], action: str, detail: str) -> None:
        try:
            self.store.append_audit_log(
                int(identity.get("user_id") or 0),
                str(identity.get("username") or ""),
                str(identity.get("role") or ""),
                action,
                detail,
            )
        except Exception:  # noqa: BLE001 - logging must never block a download
            pass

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

    def _artifact_spec(self) -> str | None:
        evidence_id = self.get_argument("id", "")
        if not evidence_id or self.get_argument("download", "") not in {"1", "true", "yes"}:
            return None
        return f"/api/evidence?id={evidence_id}&download=1"

    async def get(self) -> None:
        actor = self._actor("evidence.read")
        if actor is None:
            return
        try:
            evidence_id = self.get_argument("id", "")
            if evidence_id:
                if self.get_argument("download", "") in {"1", "true", "yes"}:
                    blob, record = self.repo.read_evidence(actor, evidence_id)
                    filename = str(record.get("filename") or "evidence.bin")
                    await self._maybe_deliver(
                        self._actor_identity(actor),
                        blob,
                        filename,
                        f"📎 Evidence {evidence_id} — SHA-256 {str(record.get('sha256') or '')[:16]}…",
                        str(record.get("content_type") or "application/octet-stream"),
                        {"X-Evidence-SHA256": str(record.get("sha256") or "")},
                    )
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

    def _artifact_spec(self) -> str | None:
        period = self.get_argument("period", "")
        if not period:
            return None
        fmt = "docx" if self.get_argument("format", "json") == "docx" else "json"
        return f"/api/board-pack?period={period}&format={fmt}"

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
                await self._maybe_deliver(
                    self._actor_identity(actor),
                    blob,
                    filename,
                    f"📊 Board Audit Committee Report — {data.get('period', period)}",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    {"X-Pack-SHA256": str(data.get("pack_hash") or "")},
                )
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


class QaipApiHandler(_EnterpriseBase):
    """GET /api/qaip — quality metrics and IIA Standards conformance."""

    def _artifact_spec(self) -> str | None:
        period = self.get_argument("period", "")
        if not period or self.get_argument("format", "json") != "docx":
            return None
        return f"/api/qaip?period={period}&format=docx"

    async def get(self) -> None:
        actor = self._actor("qaip.read")
        if actor is None:
            return
        try:
            period = self.get_argument("period", "")
            if self.get_argument("format", "json") == "docx":
                blob, data = self.repo.render_qaip(actor, period)
                filename = f"QAIP_Report_{data.get('period', 'period')}.docx"
                await self._maybe_deliver(
                    self._actor_identity(actor),
                    blob,
                    filename,
                    f"✅ Quality Assurance & Improvement Programme — {data.get('period', period)}",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    {"X-Docx-SHA256": str(data.get("docx_sha256") or "")},
                )
                return
            self._send({"qaip": self.repo.qaip(actor, period)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class ConsolidatedApiHandler(_EnterpriseBase):
    """GET /api/consolidated — enterprise / district / branch consolidated report."""

    def _artifact_spec(self) -> str | None:
        period = self.get_argument("period", "")
        fmt = self.get_argument("format", "json").lower()
        if not period or fmt not in {"docx", "xlsx"}:
            return None
        scope = self.get_argument("scope", "enterprise")
        target = self.get_argument("target", "")
        spec = f"/api/consolidated?period={period}&scope={scope}&format={fmt}"
        return spec + (f"&target={target}" if target else "")

    async def get(self) -> None:
        actor = self._actor("report.consolidated")
        if actor is None:
            return
        try:
            period = self.get_argument("period", "")
            mode = self.get_argument("scope", "enterprise")
            target = self.get_argument("target", "")
            fmt = self.get_argument("format", "json").lower()
            if fmt in {"docx", "xlsx"}:
                blob, data, filename = self.repo.render_consolidated(actor, period, mode, target, fmt)
                mime = (
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    if fmt == "docx"
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                await self._maybe_deliver(
                    self._actor_identity(actor),
                    blob,
                    filename,
                    f"📑 Consolidated Audit Report — {data.get('scope', {}).get('label') or mode} "
                    f"· {data.get('period_label', period)}",
                    mime,
                    {"X-Report-SHA256": str(data.get("consolidated_hash") or "")},
                )
                return
            self._send({"report": self.repo.consolidated_report(actor, period, mode, target)})
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class IdentityApiHandler(_EnterpriseBase):
    """GET/POST /api/auth — web identities, TOTP enrolment and sessions."""

    _HITS: dict[str, list[float]] = {}
    _WINDOW = 300.0
    _LIMIT = 20

    def set_default_headers(self) -> None:
        super().set_default_headers()
        self.set_header("X-Frame-Options", "SAMEORIGIN")

    # -- helpers ------------------------------------------------------------
    def _service(self) -> IdentityService | None:
        if self.identity is None:
            raise IdentityError(
                "Web identity is not configured on this deployment.", code="identity_disabled", status=503
            )
        return self.identity

    def _cookie_token(self) -> str:
        return str(self.get_cookie(SESSION_COOKIE) or "")

    def _client_ip(self) -> str:
        forwarded = str(self.request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return forwarded or str(self.request.remote_ip or "")

    def _rate_limited(self) -> bool:
        import time

        key = self._client_ip()
        now = time.time()
        hits = [t for t in self._HITS.get(key, []) if now - t < self._WINDOW]
        self._HITS[key] = hits
        return len(hits) >= self._LIMIT

    def _note_attempt(self) -> None:
        import time

        self._HITS.setdefault(self._client_ip(), []).append(time.time())

    def _set_session_cookie(self, token: str) -> None:
        secure = "https" in str(self.request.protocol) or "https" in str(
            self.request.headers.get("X-Forwarded-Proto", "")
        )
        self.set_cookie(
            SESSION_COOKIE,
            token,
            expires_days=getattr(self.identity, "session_hours", 12) / 24.0,
            httponly=True,
            secure=secure,
            samesite="Lax",
            path="/",
        )

    def _clear_cookie(self) -> None:
        self.clear_cookie(SESSION_COOKIE, path="/")

    def _require_identity_permission(self, actor, permission: str) -> None:
        if not actor.can(permission):
            raise AuditAccessError("Your role is not permitted to manage web identities.")

    def _require_admin_channel(self) -> None:
        if self._authorize is None:
            return
        self._admin_actor()

    def _admin_actor(self):
        ident = self._authorize(
            self, self.settings_obj, self.access, "web_identity.admin", store=self.store, identity=self.identity
        )
        if ident is None:
            return None
        from .audit_repository import actor_from_identity

        return actor_from_identity(ident)

    # -- routing ------------------------------------------------------------
    async def get(self) -> None:
        try:
            service = self._service()
            if self.get_argument("me", "") in {"1", "true", "yes"}:
                ident = None
                if self._authorize is not None:
                    ident = self._authorize(
                        self, self.settings_obj, self.access, "auth.me", store=self.store, identity=self.identity
                    )
                if ident is None:
                    self.set_status(HTTPStatus.UNAUTHORIZED)
                    self.finish(json.dumps({"ok": False, "error": "Not signed in.", "code": "unauthenticated"}))
                    return
                self._send({"identity": ident, "web_users": service.list_users() if ident.get("is_admin") else []})
                return

            if self.get_argument("users", "") in {"1", "true", "yes"}:
                actor = self._actor("web_identity.users")
                if actor is None:
                    return
                self._require_identity_permission(actor, "manage_web_identity")
                self._send(
                    {"users": service.list_users(), "sessions": service.list_sessions(), "totp_required_policy": True}
                )
                return

            if self.get_argument("enrol", ""):
                actor = self._actor("web_identity.enrol")
                if actor is None:
                    return
                self._require_identity_permission(actor, "manage_web_identity")
                self._send({"enrolment": service.begin_enrolment(self.get_argument("enrol", ""))})
                return

            raise AuditError("Unknown identity query.")
        except IdentityError as exc:
            self.set_status(exc.status)
            self.finish(json.dumps({"ok": False, "error": str(exc), "code": exc.code}))
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)

    async def post(self) -> None:
        try:
            service = self._service()
            body = self._body()
            action = str(body.get("action") or "login").lower()

            if action == "login":
                if self._rate_limited():
                    self.set_status(HTTPStatus.TOO_MANY_REQUESTS)
                    self.finish(
                        json.dumps(
                            {"ok": False, "error": "Too many attempts. Wait a few minutes and try again.", "code": "rate_limited"}
                        )
                    )
                    return
                self._note_attempt()
                result = service.authenticate(
                    str(body.get("email") or ""), str(body.get("password") or ""), ip=self._client_ip()
                )
                if result.get("status") == "ok":
                    self._set_session_cookie(str(result["token"]))
                    result.pop("token", None)
                self._send(result)
                return

            if action == "totp":
                if self._rate_limited():
                    self.set_status(HTTPStatus.TOO_MANY_REQUESTS)
                    self.finish(json.dumps({"ok": False, "error": "Too many attempts. Try again shortly.", "code": "rate_limited"}))
                    return
                self._note_attempt()
                result = service.complete_totp(
                    str(body.get("challenge") or ""), str(body.get("code") or ""), ip=self._client_ip()
                )
                if result.get("status") == "ok":
                    self._set_session_cookie(str(result["token"]))
                    result.pop("token", None)
                self._send(result)
                return

            if action == "logout":
                token = self._cookie_token()
                if token:
                    service.revoke_session(token, reason="logout")
                self._clear_cookie()
                self._send({"signed_out": True})
                return

            if action == "change_password":
                ident = self._authorize(
                    self, self.settings_obj, self.access, "auth.password", store=self.store, identity=self.identity
                ) if self._authorize else None
                web_user_id = str((ident or {}).get("web_user_id") or "")
                if not web_user_id:
                    raise IdentityError("Sign in with your web account to change its password.", code="no_web_identity", status=403)
                service.change_password(
                    web_user_id, str(body.get("current_password") or ""), str(body.get("new_password") or "")
                )
                self._clear_cookie()
                self._send({"changed": True, "signed_out": True})
                return

            # ---- administration (manage_web_identity) ----------------------
            actor = self._actor("web_identity.write")
            if actor is None:
                return
            self._require_identity_permission(actor, "manage_web_identity")
            label = f"{actor.username} ({actor.role})"

            if action == "create_user":
                created = service.create_user(
                    label,
                    str(body.get("email") or ""),
                    str(body.get("full_name") or ""),
                    str(body.get("role") or "auditor"),
                    districts=list(body.get("districts") or []),
                    branches=list(body.get("branches") or []),
                    password=str(body.get("password") or "") or None,
                    unit=str(body.get("unit") or ""),
                )
                self._send({"user": created}, status=201)
                return
            if action == "update_user":
                patch = body.get("patch") if isinstance(body.get("patch"), dict) else body
                self._send({"user": service.update_user(label, str(body.get("user_id") or ""), patch)})
                return
            if action == "disable_user":
                self._send({"user": service.delete_user(label, str(body.get("user_id") or ""))})
                return
            if action == "reset_password":
                self._send({"user": service.reset_password(label, str(body.get("user_id") or ""))})
                return
            if action == "unlock":
                self._send({"user": service.unlock(label, str(body.get("user_id") or ""))})
                return
            if action == "enrol_begin":
                self._send({"enrolment": service.begin_enrolment(str(body.get("user_id") or ""))})
                return
            if action == "enrol_confirm":
                self._send(
                    {
                        "enrolment": service.confirm_enrolment(
                            str(body.get("user_id") or ""), str(body.get("code") or "")
                        )
                    }
                )
                return
            if action == "disable_totp":
                self._send({"user": service.disable_totp(label, str(body.get("user_id") or ""))})
                return
            if action == "revoke_sessions":
                count = service.revoke_all(str(body.get("user_id") or ""), label)
                self._send({"revoked": count})
                return
            raise AuditError(f"Unknown identity action '{action}'.")
        except IdentityError as exc:
            self.set_status(exc.status)
            self.finish(json.dumps({"ok": False, "error": str(exc), "code": exc.code}))
        except Exception as exc:  # noqa: BLE001
            self._fail(exc)


class DownloadLinkApiHandler(_EnterpriseBase):
    """POST /api/download-link — mint a short-lived, single-artifact download URL.

    The Mini App uses this so ``Telegram.WebApp.downloadFile`` (and any browser
    that receives the link) can fetch a file that normally needs a session header.
    """

    async def post(self) -> None:
        identity = self._identity("download.link")
        if identity is None:
            return
        try:
            body = self._body()
            spec = str(body.get("spec") or body.get("path") or "")
            canonical = normalise_spec(spec)
            token = sign_download(self.settings_obj, int(identity.get("user_id") or 0), canonical)
            filename = str(body.get("filename") or "").strip()
            if not filename:
                filename = canonical.split("?")[0].rsplit("/", 1)[-1].replace("-", "_") + ".bin"
            self._send(
                {
                    "spec": canonical,
                    "token": token,
                    "filename": filename,
                    "url": f"{canonical}{'&' if '?' in canonical else '?'}t={token}",
                    "expires_in": 900,
                }
            )
        except DeliveryError as exc:
            self.set_status(HTTPStatus.BAD_REQUEST)
            self.finish(json.dumps({"ok": False, "error": str(exc), "code": "bad_download_spec"}))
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
        (r"/api/qaip/?", QaipApiHandler, deps),
        (r"/api/consolidated/?", ConsolidatedApiHandler, deps),
        (r"/api/auth/?", IdentityApiHandler, deps),
        (r"/api/seed-demo/?", SeedDemoApiHandler, deps),
        (r"/api/download-link/?", DownloadLinkApiHandler, deps),
    ]
