"""Artifact delivery: signed one-time download links and Telegram chat delivery.

Every download the Mini App offers has to work in three places: a normal desktop
browser, the Telegram in-app WebView (where an ``<a download>`` click is often
silently dropped, especially on iOS), and the Telegram chat itself.  This module
provides the two pieces that make that possible:

* :func:`sign_download` / :func:`verify_download` — a short-lived HMAC token bound
  to *one* artifact spec, so a URL can be handed to ``Telegram.WebApp.downloadFile``
  (or pasted in a browser) without exposing a session or a passcode.
* :func:`send_document` — pushes a rendered artifact into the officer's Telegram
  chat through the running bot, which works on every Telegram client.

The token is signed with a key derived from the deployment's own secrets, so it
is only valid for this instance and dies with it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

# Artifact routes a download token may be minted for.  Anything else is refused,
# so a token can never be turned into a general-purpose authenticated URL.
ALLOWED_ROUTE_PREFIXES: tuple[str, ...] = (
    "/api/board-pack",
    "/api/consolidated",
    "/api/qaip",
    "/api/evidence",
)

# Only these query parameters may take part in a spec, so both the minting call and
# the verifying call canonicalise to the same string no matter what else is on the URL.
ROUTE_SPEC_KEYS: dict[str, tuple[str, ...]] = {
    "/api/board-pack": ("period", "format"),
    "/api/consolidated": ("period", "scope", "format", "target"),
    "/api/qaip": ("period", "format"),
    "/api/evidence": ("id", "download"),
}

DEFAULT_TTL_SECONDS = 900


class DeliveryError(Exception):
    """Raised when a token is malformed, expired, tampered with or mis-scoped."""


def _secret(settings: Any) -> bytes:
    parts = [
        str(getattr(settings, "kb_encryption_key", "") or ""),
        str(getattr(settings, "admin_upload_passcode", "") or ""),
        str(getattr(settings, "telegram_bot_token", "") or ""),
    ]
    material = "|".join(p for p in parts if p) or "bank-audit-local-delivery"
    return hashlib.sha256(material.encode("utf-8")).digest()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def route_spec_keys(route: str) -> tuple[str, ...]:
    cleaned = str(route or "").split("?", 1)[0].rstrip("/")
    return ROUTE_SPEC_KEYS.get(cleaned, ())


def normalise_spec(spec: str) -> str:
    """Canonical form of an artifact spec (route + the parameters that define the file)."""

    text = str(spec or "").strip()
    if not text:
        raise DeliveryError("A download spec is required.")
    route, _, query = text.partition("?")
    if not route.startswith("/"):
        raise DeliveryError("A download spec must start with '/'.")
    cleaned_route = route.rstrip("/")
    if cleaned_route not in ROUTE_SPEC_KEYS:
        raise DeliveryError("That artifact cannot be downloaded with a link token.")
    allowed = ROUTE_SPEC_KEYS[cleaned_route]
    pairs: list[tuple[str, str]] = []
    for piece in query.split("&"):
        if not piece or "=" not in piece:
            continue
        key, value = piece.split("=", 1)
        if key in allowed and value != "":
            pairs.append((key, value))
    pairs.sort()
    rebuilt = "&".join(f"{k}={v}" for k, v in pairs)
    return f"{cleaned_route}?{rebuilt}" if rebuilt else cleaned_route


def sign_download(settings: Any, user_id: int, spec: str, ttl: int = DEFAULT_TTL_SECONDS) -> str:
    """Return a token good for one artifact spec for ``ttl`` seconds."""

    canonical = normalise_spec(spec)
    payload = {
        "u": int(user_id),
        "s": canonical,
        "e": int(time.time()) + max(int(ttl), 30),
    }
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    mac = hmac.new(_secret(settings), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64(mac)}"


def verify_download(settings: Any, token: str, spec: str | None = None) -> dict[str, Any]:
    """Validate a token and return its payload; raise :class:`DeliveryError` if it is not usable."""

    raw = str(token or "").strip()
    if not raw or raw.count(".") != 1:
        raise DeliveryError("This download link is not valid.")
    body, signature = raw.split(".", 1)
    expected = _b64(hmac.new(_secret(settings), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise DeliveryError("This download link has been altered.")
    try:
        payload = json.loads(_unb64(body).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - any decode failure means a bad token
        raise DeliveryError("This download link is not valid.") from exc
    if not isinstance(payload, dict) or "e" not in payload or "s" not in payload:
        raise DeliveryError("This download link is not valid.")
    if int(payload["e"]) < int(time.time()):
        raise DeliveryError("This download link has expired. Generate the file again.")
    if spec is not None:
        try:
            wanted = normalise_spec(spec)
        except DeliveryError:
            raise
        if str(payload["s"]) != wanted:
            raise DeliveryError("This download link is for a different file.")
    return payload


async def send_document(
    bot: Any,
    chat_id: int,
    data: bytes,
    filename: str,
    caption: str = "",
) -> dict[str, Any]:
    """Send ``data`` to ``chat_id`` as a Telegram document; return a result envelope."""

    if bot is None:
        return {"sent": False, "reason": "Telegram delivery is not configured on this deployment."}
    if int(chat_id or 0) <= 0:
        return {"sent": False, "reason": "Chat delivery needs a Telegram account; use the download button instead."}
    if not data:
        return {"sent": False, "reason": "Nothing was generated to send."}
    from telegram import InputFile  # imported lazily: the bot is optional in tests

    payload = data
    stream = None
    try:
        import io

        stream = io.BytesIO(payload)
        stream.name = filename
        await bot.send_document(
            chat_id=int(chat_id),
            document=InputFile(stream, filename=filename),
            caption=caption[:1000] if caption else "",
        )
    except Exception as exc:  # noqa: BLE001 - surfaced to the officer as a friendly message
        return {"sent": False, "reason": f"Telegram refused the upload: {exc}"}
    finally:
        if stream is not None:
            try:
                stream.close()
            except Exception:  # pragma: no cover - closing must never fail a send
                pass
    return {"sent": True, "filename": filename, "bytes": len(data)}
