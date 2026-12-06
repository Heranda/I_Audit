"""Tests for artifact delivery: signed download links and chat delivery envelopes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from unittest import mock

import pytest
import tornado.testing
import tornado.web

from src.config import Settings
from src.delivery import (
    DeliveryError,
    normalise_spec,
    send_document,
    sign_download,
    verify_download,
)


def _settings() -> Settings:
    return Settings(kb_encryption_key="unit-key", admin_upload_passcode="unit-pass")


BOARD = "/api/board-pack?period=2026-Q4&format=docx"
CONSOLIDATED = "/api/consolidated?period=2026-Q4&scope=district&target=ADE&format=xlsx"


def test_spec_is_canonical_across_noise_and_parameter_order() -> None:
    assert normalise_spec("/api/board-pack?format=docx&period=2026-Q4&t=abc&deliver=both") == (
        "/api/board-pack?format=docx&period=2026-Q4"
    )
    assert normalise_spec("/api/consolidated/?scope=district&period=2026-Q4&target=ADE&format=xlsx&t=xyz") == (
        "/api/consolidated?format=xlsx&period=2026-Q4&scope=district&target=ADE"
    )


def test_only_downloadable_routes_can_be_signed() -> None:
    for bad in ["/api/findings?limit=5", "https://evil.example/x", "", "/api/export"]:
        with pytest.raises(DeliveryError):
            normalise_spec(bad)


def test_token_round_trip_is_bound_to_one_artifact() -> None:
    settings = _settings()
    token = sign_download(settings, 0, BOARD)
    assert verify_download(settings, token, BOARD)["u"] == 0

    # a different artifact, even on the same route, is refused
    with pytest.raises(DeliveryError):
        verify_download(settings, token, "/api/board-pack?period=2026-Q3&format=docx")
    # ...and so is a different format of the same period
    with pytest.raises(DeliveryError):
        verify_download(settings, token, "/api/board-pack?period=2026-Q4&format=json")


def test_token_is_bound_to_the_officer_and_the_deployment() -> None:
    settings = _settings()
    token = sign_download(settings, 5115194570, CONSOLIDATED)
    assert verify_download(settings, token, CONSOLIDATED)["u"] == 5115194570

    other_deployment = Settings(kb_encryption_key="another-key", admin_upload_passcode="x")
    with pytest.raises(DeliveryError):
        verify_download(other_deployment, token, CONSOLIDATED)


def test_tampered_and_expired_tokens_are_refused() -> None:
    settings = _settings()
    token = sign_download(settings, 0, BOARD)
    body, signature = token.split(".")
    with pytest.raises(DeliveryError):
        verify_download(settings, f"{body}.{signature[:-2]}AA", BOARD)

    token = sign_download(settings, 0, BOARD, ttl=60)
    with mock.patch("src.delivery.time.time", return_value=time.time() + 3600):
        with pytest.raises(DeliveryError, match="expired"):
            verify_download(settings, token, BOARD)


def test_chat_delivery_reports_a_reason_instead_of_raising() -> None:
    # no bot configured
    result = asyncio.run(send_document(None, 1, b"data", "x.docx"))
    assert result["sent"] is False and "not configured" in result["reason"]

    # bot present but no Telegram identity (desktop passcode session)
    class DummyBot:
        async def send_document(self, **kwargs):  # pragma: no cover - should not be called
            raise AssertionError("must not be called without a chat id")

    result = asyncio.run(send_document(DummyBot(), 0, b"data", "x.docx"))
    assert result["sent"] is False and "Telegram account" in result["reason"]

    # empty payload
    result = asyncio.run(send_document(DummyBot(), 42, b"", "x.docx"))
    assert result["sent"] is False and result["reason"]


def test_chat_delivery_survives_a_telegram_failure() -> None:
    class FailingBot:
        async def send_document(self, **kwargs):
            raise RuntimeError("Bad Request: chat not found")

    result = asyncio.run(send_document(FailingBot(), 42, b"payload", "x.docx", "caption"))
    assert result["sent"] is False
    assert "chat not found" in result["reason"]


def test_chat_delivery_success_envelope() -> None:
    class OkBot:
        def __init__(self) -> None:
            self.kwargs = None

        async def send_document(self, **kwargs):
            self.kwargs = kwargs

    bot = OkBot()
    result = asyncio.run(send_document(bot, 42, b"payload", "Board.docx", "caption"))
    assert result == {"sent": True, "filename": "Board.docx", "bytes": 7}
    assert bot.kwargs["chat_id"] == 42


def test_delivery_choice_parsing_for_exports() -> None:
    from src.web_portal import _parse_delivery_choice

    assert _parse_delivery_choice(False) == (False, True)
    assert _parse_delivery_choice("file") == (False, True)
    assert _parse_delivery_choice("chat") == (True, False)
    assert _parse_delivery_choice(True) == (True, True)
    assert _parse_delivery_choice("both") == (True, True)


# --------------------------------------------------------------------------- #
# HTTP level: the real handlers, with and without a signed download link
# --------------------------------------------------------------------------- #


class _DeliveryHttp(tornado.testing.AsyncHTTPTestCase):
    PASSCODE = "unit-pass"

    def get_app(self):  # noqa: D102 - tornado hook
        import tempfile
        from pathlib import Path

        from src.audit_repository import AuditRepository
        from src.embeddings import EmbeddingClient
        from src.enterprise_api import build_enterprise_handlers
        from src.security import AccessController, ChunkEncryptor
        from src.vector_store import KnowledgeBaseStore
        from src.web_portal import _authorize_portal

        tmp = Path(tempfile.mkdtemp(prefix="deliver-"))
        settings = Settings(
            kb_encryption_key="unit-key",
            admin_upload_passcode=self.PASSCODE,
        )
        store = KnowledgeBaseStore(
            db_path=tmp / "deliver.db",
            embedding_client=EmbeddingClient(),
            encryptor=ChunkEncryptor("unit-key"),
        )
        repo = AuditRepository(store)
        repo.ensure_seeded()
        access = AccessController(allowed_user_ids=set(), admin_user_ids=set())
        deps = {
            "settings": settings,
            "store": store,
            "logger": logging.getLogger("delivery-test"),
            "access": access,
            "engine": None,
            "bot": None,
            "audit_repo": repo,
            "authorize": _authorize_portal,
            "identity": None,
        }
        self.settings_obj = settings
        return tornado.web.Application(build_enterprise_handlers(deps))

    def _get(self, path, headers=None):
        return self.fetch(path, method="GET", headers=headers or {})

    def _mint(self, spec: str) -> dict:
        resp = self.fetch(
            "/api/download-link",
            method="POST",
            headers={"X-Admin-Passcode": self.PASSCODE, "Content-Type": "application/json"},
            body=json.dumps({"spec": spec, "filename": "x.docx"}),
        )
        assert resp.code == 200, resp.body[:300]
        return json.loads(resp.body)

    def test_artifact_requires_authentication(self) -> None:
        resp = self._get("/api/board-pack?period=2026-Q4&format=docx")
        assert resp.code == 401

    def test_passcode_download_returns_the_document(self) -> None:
        resp = self._get(
            "/api/board-pack?period=2026-Q4&format=docx",
            {"X-Admin-Passcode": self.PASSCODE},
        )
        assert resp.code == 200
        assert resp.body[:2] == b"PK"  # docx is a zip container
        assert "attachment" in resp.headers["Content-Disposition"]

    def test_signed_link_downloads_without_any_credentials(self) -> None:
        data = self._mint("/api/board-pack?period=2026-Q4&format=docx")
        resp = self._get(data["url"])
        assert resp.code == 200
        assert resp.body[:2] == b"PK"

    def test_signed_link_is_refused_for_another_artifact(self) -> None:
        data = self._mint("/api/board-pack?period=2026-Q4&format=docx")
        other = self._get("/api/qaip?period=2026-Q4&format=docx&t=" + data["token"])
        assert other.code == 403
        assert b"different file" in other.body

    def test_signed_link_is_refused_when_tampered_or_expired(self) -> None:
        data = self._mint("/api/board-pack?period=2026-Q4&format=docx")
        tampered = self._get(data["url"][:-3] + "AA")
        assert tampered.code == 403
        with mock.patch("src.delivery.time.time", return_value=time.time() + 3600):
            assert self._get(data["url"]).code == 403

    def test_tokens_only_mint_for_downloadable_routes(self) -> None:
        resp = self.fetch(
            "/api/download-link",
            method="POST",
            headers={"X-Admin-Passcode": self.PASSCODE, "Content-Type": "application/json"},
            body=json.dumps({"spec": "/api/findings?limit=5"}),
        )
        assert resp.code == 400

    def test_deliver_both_returns_bytes_and_records_the_chat_outcome(self) -> None:
        resp = self._get(
            "/api/board-pack?period=2026-Q4&format=docx&deliver=both",
            {"X-Admin-Passcode": self.PASSCODE},
        )
        assert resp.code == 200
        assert resp.body[:2] == b"PK"
        assert resp.headers["X-Sent-To-Chat"] == "0"

    def test_deliver_chat_explains_why_nothing_was_sent_on_desktop(self) -> None:
        resp = self._get(
            "/api/consolidated?period=2026-Q4&scope=enterprise&format=docx&deliver=chat",
            {"X-Admin-Passcode": self.PASSCODE},
        )
        assert resp.code == 200
        payload = json.loads(resp.body)
        assert payload["sent_to_chat"] is False
        assert "Telegram" in payload["reason"]

    def test_consolidated_and_qaip_are_downloadable_by_link(self) -> None:
        for spec in (
            "/api/consolidated?period=2026-Q4&scope=enterprise&format=xlsx",
            "/api/qaip?period=2026-Q4&format=docx",
        ):
            data = self._mint(spec)
            resp = self._get(data["url"])
            assert resp.code == 200, spec
            assert resp.body[:2] == b"PK"
