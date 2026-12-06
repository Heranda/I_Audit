"""Web identity for management and Board users: email + password + TOTP.

Telegram remains the auditor channel; this module gives the people who do not
live in Telegram (Directors, executive management, Board Audit Committee) a
first-class, auditable web login:

* passwords are stored as **scrypt** digests (never plaintext, never reversible);
* a second factor (**RFC 6238 TOTP**, 30-second step, ±1 window) is required as
  soon as it is enrolled, with 8 single-use recovery codes;
* sessions are server-side records with an idle timeout, an absolute lifetime,
  revocation, and an HMAC-signed cookie that cannot be forged;
* five failed attempts lock the account for fifteen minutes, every attempt is
  written to the persistent audit log;
* the role, district and branch scope come from the same 22-role matrix used by
  the rest of the platform, so row-level scoping is enforced identically.

No third-party dependency is used: only ``hashlib``, ``hmac``, ``secrets``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .security import (
    PERMISSION_KEYS,
    ROLE_BY_CODE,
    normalize_role_code,
)

COLLECTION_USERS = "web_users"
COLLECTION_SESSIONS = "web_sessions"
COLLECTION_META = "meta"

SESSION_COOKIE = "ibia_session"
SESSION_HOURS = 12
IDLE_MINUTES = 90
MAX_FAILURES = 5
LOCK_MINUTES = 15
TOTP_STEP = 30
TOTP_DIGITS = 6
RECOVERY_CODES = 8
MIN_PASSWORD_LENGTH = 12

_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class IdentityError(Exception):
    """Authentication / identity failure with an HTTP-friendly code."""

    def __init__(self, message: str, code: str = "identity_error", status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, hash_b64 = str(stored or "").split("$")
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except Exception:
        return False
    return hmac.compare_digest(actual, expected)


def password_policy_errors(password: str) -> list[str]:
    pw = password or ""
    errors: list[str] = []
    if len(pw) < MIN_PASSWORD_LENGTH:
        errors.append(f"at least {MIN_PASSWORD_LENGTH} characters")
    has_lower = any(ch.islower() for ch in pw)
    has_upper = any(ch.isupper() for ch in pw)
    has_digit = any(ch.isdigit() for ch in pw)
    has_symbol = any(ch in "!@#$%^&*()-_=+[]{};:,.<>?/|~`" for ch in pw)
    if sum([has_lower, has_upper, has_digit, has_symbol]) < 3:
        errors.append("at least three of: lowercase, uppercase, digit, symbol")
    if pw and pw.strip() != pw:
        errors.append("no leading or trailing spaces")
    return errors


def validate_password(password: str) -> None:
    errors = password_policy_errors(password)
    if errors:
        raise IdentityError("Password must have " + ", ".join(errors) + ".", code="weak_password", status=422)


# --------------------------------------------------------------------------- #
# TOTP (RFC 6238 / RFC 4226)
# --------------------------------------------------------------------------- #


def new_totp_secret(length: int = 32) -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")[:length]


def _hotp(secret: str, counter: int, digits: int = TOTP_DIGITS) -> str:
    padded = secret + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded.upper())
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def totp_code(secret: str, at: float | None = None) -> str:
    return _hotp(secret, int((at if at is not None else time.time()) // TOTP_STEP))


def totp_verify(secret: str, code: str, at: float | None = None, window: int = 1) -> int | None:
    """Return the matched counter (to forbid replay) or ``None``."""
    candidate = str(code or "").strip().replace(" ", "")
    if not candidate.isdigit() or len(candidate) != TOTP_DIGITS:
        return None
    now = at if at is not None else time.time()
    counter = int(now // TOTP_STEP)
    for offset in range(-window, window + 1):
        if hmac.compare_digest(_hotp(secret, counter + offset), candidate):
            return counter + offset
    return None


def otpauth_uri(secret: str, account: str, issuer: str = "Bank Internal Audit") -> str:
    from urllib.parse import quote

    label = quote(f"{issuer}:{account}", safe="")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer, safe='')}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP}"
    )


def new_recovery_codes(count: int = RECOVERY_CODES) -> list[str]:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(alphabet) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def _recovery_hash(code: str) -> str:
    normalised = re.sub(r"[^A-Z0-9]", "", str(code or "").upper())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #


def role_identity(role: str, districts: list[str], branches: list[str], overrides: dict[str, dict[str, bool]] | None = None) -> dict[str, Any]:
    """Build the identity block for a role, honouring per-role permission overrides."""
    code = normalize_role_code(role) or "auditor"
    spec = ROLE_BY_CODE.get(code) or ROLE_BY_CODE["auditor"]
    perms = dict(spec["permissions"])
    if overrides and code in overrides:
        perms.update({str(k): bool(v) for k, v in overrides[code].items()})
        conflicts = [k for k, v in overrides[code].items() if k in spec["permissions"] and not v and spec["permissions"][k]]
        perms.update({k: False for k in conflicts})
    is_admin = bool(spec["default_is_admin"]) or bool(perms.get("manage_users") and perms.get("upload_kb"))
    if is_admin:
        perms = {k: True for k, _ in PERMISSION_KEYS}
    return {
        "role": code,
        "role_label": spec["label"],
        "permissions": perms,
        "is_admin": is_admin,
        "districts": [str(d).strip().upper() for d in districts if str(d).strip()],
        "branches": [str(b).strip().upper() for b in branches if str(b).strip()],
    }


class IdentityService:
    """Email + password + TOTP identities and server-side sessions."""

    def __init__(
        self,
        record_store: Any,
        logger: logging.Logger | None = None,
        *,
        session_hours: int = SESSION_HOURS,
        idle_minutes: int = IDLE_MINUTES,
        max_failures: int = MAX_FAILURES,
        lock_minutes: int = LOCK_MINUTES,
        secure_cookies: bool = True,
    ) -> None:
        self.store = record_store
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.session_hours = session_hours
        self.idle_minutes = idle_minutes
        self.max_failures = max_failures
        self.lock_minutes = lock_minutes
        self.secure_cookies = secure_cookies
        self._sign_key = self._load_signing_key()

    # -- plumbing -----------------------------------------------------------
    def _load_signing_key(self) -> bytes:
        record = self.store.get(COLLECTION_META, "web_session_signing_key")
        if record and record.get("key"):
            return bytes.fromhex(str(record["key"]))
        key = secrets.token_bytes(32)
        self.store.put(COLLECTION_META, "web_session_signing_key", {"key": key.hex(), "created_at": _now()})
        return key

    def _sign(self, payload: str) -> str:
        return hmac.new(self._sign_key, payload.encode("utf-8"), hashlib.sha256).hexdigest()[:40]

    @staticmethod
    def _now_dt() -> datetime:
        return datetime.now(timezone.utc)

    def _audit(self, user_id: int, username: str, action: str, detail: str, status: str = "OK") -> None:
        try:
            self.store.vs.append_audit_log(user_id, username, "web", action, detail, status=status)
        except Exception as exc:  # pragma: no cover - logging must never break auth
            self.logger.warning("identity audit log failed: %s", exc)

    # -- users --------------------------------------------------------------
    @staticmethod
    def _email(value: str) -> str:
        email = str(value or "").strip().lower()
        if not _EMAIL_RE.match(email):
            raise IdentityError("Enter a valid email address.", code="invalid_email", status=422)
        return email

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        return self.store.get(COLLECTION_USERS, user_id)

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        target = str(email or "").strip().lower()
        if not target:
            return None
        for user in self.store.list(COLLECTION_USERS):
            if str(user.get("email")) == target:
                return user
        return None

    def list_users(self) -> list[dict[str, Any]]:
        users = []
        for user in self.store.list(COLLECTION_USERS):
            users.append(_public(user))
        users.sort(key=lambda u: (u["role_label"], u["email"]))
        return users

    def _next_id(self) -> str:
        ids = [str(u.get("user_id") or "") for u in self.store.list(COLLECTION_USERS)]
        numbers = [int(i.split("-")[-1]) for i in ids if i.startswith("WU-") and i.split("-")[-1].isdigit()]
        return f"WU-{(max(numbers) + 1) if numbers else 1:04d}"

    def create_user(
        self,
        actor_label: str,
        email: str,
        full_name: str,
        role: str,
        districts: list[str] | None = None,
        branches: list[str] | None = None,
        password: str | None = None,
        unit: str = "",
    ) -> dict[str, Any]:
        """Create a web identity. Returns the record plus a temporary password when generated."""
        clean_email = self._email(email)
        if self.get_user_by_email(clean_email):
            raise IdentityError("A user with that email already exists.", code="duplicate_email", status=409)
        code = normalize_role_code(role)
        if not code:
            raise IdentityError(f"Unknown role '{role}'.", code="invalid_role", status=422)
        name = str(full_name or "").strip()
        if not name:
            raise IdentityError("Full name is required.", code="invalid_name", status=422)
        temp_password = password or _temp_password()
        validate_password(temp_password)
        user = {
            "user_id": self._next_id(),
            "email": clean_email,
            "full_name": name,
            "role": code,
            "unit": str(unit or ""),
            "districts": [str(d).strip().upper() for d in (districts or []) if str(d).strip()],
            "branches": [str(b).strip().upper() for b in (branches or []) if str(b).strip()],
            "password_hash": hash_password(temp_password),
            "must_change_password": password is None,
            "password_updated_at": _now(),
            "totp_secret": "",
            "totp_pending_secret": "",
            "totp_enabled": False,
            "totp_confirmed_at": "",
            "totp_last_counter": 0,
            "recovery_hashes": [],
            "is_active": True,
            "failed_attempts": 0,
            "locked_until": "",
            "last_login_at": "",
            "created_at": _now(),
            "created_by": str(actor_label or "system"),
        }
        self.store.put(COLLECTION_USERS, user["user_id"], user)
        self._audit(0, actor_label, "WEB_USER_CREATED", f"{user['email']} role={code}", "OK")
        result = {**_public(user)}
        if password is None:
            result["temporary_password"] = temp_password
        return result

    def update_user(self, actor_label: str, user_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        changed: list[str] = []
        if "role" in patch and patch["role"]:
            code = normalize_role_code(str(patch["role"]))
            if not code:
                raise IdentityError(f"Unknown role '{patch['role']}'.", code="invalid_role", status=422)
            user["role"] = code
            changed.append(f"role={code}")
        if "full_name" in patch and str(patch["full_name"] or "").strip():
            user["full_name"] = str(patch["full_name"]).strip()
            changed.append("full_name")
        if "unit" in patch:
            user["unit"] = str(patch["unit"] or "")
        if "districts" in patch:
            user["districts"] = [str(d).strip().upper() for d in (patch["districts"] or []) if str(d).strip()]
            changed.append("districts")
        if "branches" in patch:
            user["branches"] = [str(b).strip().upper() for b in (patch["branches"] or []) if str(b).strip()]
            changed.append("branches")
        if "is_active" in patch:
            user["is_active"] = bool(patch["is_active"])
            changed.append(f"active={user['is_active']}")
            if not user["is_active"]:
                self.revoke_all(user_id, actor_label)
        self.store.put(COLLECTION_USERS, user_id, user)
        self._audit(0, actor_label, "WEB_USER_UPDATED", f"{user['email']} {', '.join(changed)}", "OK")
        return _public(user)

    def delete_user(self, actor_label: str, user_id: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        user["is_active"] = False
        user["deleted_at"] = _now()
        self.store.put(COLLECTION_USERS, user_id, user)
        self.revoke_all(user_id, actor_label)
        self._audit(0, actor_label, "WEB_USER_DISABLED", user["email"], "OK")
        return _public(user)

    def reset_password(self, actor_label: str, user_id: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        temp = _temp_password()
        user["password_hash"] = hash_password(temp)
        user["must_change_password"] = True
        user["failed_attempts"] = 0
        user["locked_until"] = ""
        user["password_updated_at"] = _now()
        self.store.put(COLLECTION_USERS, user_id, user)
        self.revoke_all(user_id, actor_label)
        self._audit(0, actor_label, "WEB_PASSWORD_RESET", user["email"], "OK")
        return {**_public(user), "temporary_password": temp}

    def change_password(self, user_id: str, current: str, new: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        if not verify_password(current or "", str(user.get("password_hash"))):
            self._audit(0, user.get("email", ""), "WEB_PASSWORD_CHANGE", "wrong current password", "DENIED")
            raise IdentityError("The current password is not correct.", code="bad_password", status=403)
        validate_password(new)
        if verify_password(new, str(user.get("password_hash"))):
            raise IdentityError("Choose a password you have not used here before.", code="reused_password", status=422)
        user["password_hash"] = hash_password(new)
        user["must_change_password"] = False
        user["password_updated_at"] = _now()
        self.store.put(COLLECTION_USERS, user_id, user)
        self.revoke_all(user_id, str(user.get("email")), keep_current=False)
        self._audit(0, user.get("email", ""), "WEB_PASSWORD_CHANGED", "", "OK")
        return _public(user)

    # -- TOTP enrolment -----------------------------------------------------
    def begin_enrolment(self, user_id: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        secret = new_totp_secret()
        user["totp_pending_secret"] = secret
        user["totp_pending_created_at"] = _now()
        self.store.put(COLLECTION_USERS, user_id, user)
        return {
            "user_id": user_id,
            "email": user["email"],
            "secret": secret,
            "otpauth_uri": otpauth_uri(secret, user["email"]),
            "issuer": "Bank Internal Audit",
            "step": TOTP_STEP,
            "digits": TOTP_DIGITS,
        }

    def confirm_enrolment(self, user_id: str, code: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        secret = str(user.get("totp_pending_secret") or "")
        if not secret:
            raise IdentityError("Start the enrolment first.", code="no_pending_secret", status=409)
        counter = totp_verify(secret, code)
        if counter is None:
            self._audit(0, user["email"], "WEB_TOTP_ENROL", "invalid code", "DENIED")
            raise IdentityError("That code is not valid. Check the time on your phone and try the next code.", code="bad_totp", status=403)
        codes = new_recovery_codes()
        user["totp_secret"] = secret
        user["totp_pending_secret"] = ""
        user["totp_enabled"] = True
        user["totp_confirmed_at"] = _now()
        # The enrolment code is deliberately *not* marked as consumed: a user who
        # enrols and then signs in inside the same 30-second window must not be
        # locked out.  From the first sign-in onwards every code is single-use.
        user["totp_last_counter"] = counter - 1
        user["recovery_hashes"] = [_recovery_hash(c) for c in codes]
        self.store.put(COLLECTION_USERS, user_id, user)
        self._audit(0, user["email"], "WEB_TOTP_ENROLLED", "", "OK")
        return {"email": user["email"], "totp_enabled": True, "recovery_codes": codes}

    def disable_totp(self, actor_label: str, user_id: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        user["totp_secret"] = ""
        user["totp_enabled"] = False
        user["recovery_hashes"] = []
        user["totp_last_counter"] = 0
        self.store.put(COLLECTION_USERS, user_id, user)
        self._audit(0, actor_label, "WEB_TOTP_DISABLED", user["email"], "OK")
        return _public(user)

    # -- login --------------------------------------------------------------
    def authenticate(self, email: str, password: str, ip: str = "") -> dict[str, Any]:
        """First factor. Returns either a TOTP challenge or a finished session."""
        user = self.get_user_by_email(email)
        if not user:
            self._audit(0, str(email)[:80], "WEB_LOGIN", "unknown email", "DENIED")
            raise IdentityError("Email or password is not correct.", code="bad_credentials", status=401)
        if not user.get("is_active", True):
            self._audit(0, user.get("email", ""), "WEB_LOGIN", "account disabled", "DENIED")
            raise IdentityError("This account is disabled. Contact the Chief Audit Officer.", code="disabled", status=403)

        locked_until = _parse_dt(user.get("locked_until"))
        if locked_until and locked_until > self._now_dt():
            minutes = max(1, int((locked_until - self._now_dt()).total_seconds() // 60) + 1)
            raise IdentityError(
                f"The account is locked after repeated failures. Try again in {minutes} minute(s).",
                code="locked",
                status=423,
            )

        if not verify_password(password or "", str(user.get("password_hash"))):
            self._register_failure(user, ip)
            raise IdentityError("Email or password is not correct.", code="bad_credentials", status=401)

        user["failed_attempts"] = 0
        self.store.put(COLLECTION_USERS, user["user_id"], user)
        self._audit(0, user["email"], "WEB_LOGIN", f"password ok ip={ip or '-'}", "OK")

        if user.get("totp_enabled"):
            challenge = self._challenge_token(user["user_id"])
            return {"status": "totp_required", "challenge": challenge, "email": user["email"]}
        return self.issue_session(user, ip=ip, ua="")

    def complete_totp(self, challenge: str, code: str, ip: str = "") -> dict[str, Any]:
        user_id = self._verify_challenge(challenge)
        user = self.get_user(user_id)
        if not user or not user.get("is_active", True):
            raise IdentityError("This sign-in attempt expired. Please start again.", code="bad_challenge", status=401)
        raw = str(code or "").strip().replace(" ", "")
        matched = None
        if raw.isdigit():
            matched = totp_verify(str(user.get("totp_secret") or ""), raw)
        if matched is not None:
            if matched <= int(user.get("totp_last_counter") or 0):
                self._audit(0, user["email"], "WEB_TOTP", "replayed code", "DENIED")
                raise IdentityError("That code was already used. Wait for the next one.", code="replayed_totp", status=403)
            user["totp_last_counter"] = matched
            user["failed_attempts"] = 0
            self.store.put(COLLECTION_USERS, user["user_id"], user)
        else:
            digest = _recovery_hash(raw)
            hashes = list(user.get("recovery_hashes") or [])
            if digest in hashes:
                hashes.remove(digest)
                user["recovery_hashes"] = hashes
                self.store.put(COLLECTION_USERS, user["user_id"], user)
                self._audit(0, user["email"], "WEB_TOTP", f"recovery code used, {len(hashes)} left", "OK")
            else:
                self._register_failure(user, ip)
                raise IdentityError("That code is not valid.", code="bad_totp", status=401)
        return self.issue_session(user, ip=ip, ua="")

    def _register_failure(self, user: dict[str, Any], ip: str) -> None:
        attempts = int(user.get("failed_attempts") or 0) + 1
        user["failed_attempts"] = attempts
        if attempts >= self.max_failures:
            until = self._now_dt() + timedelta(minutes=self.lock_minutes)
            user["locked_until"] = until.strftime("%Y-%m-%d %H:%M:%S")
            user["failed_attempts"] = 0
            self._audit(0, user.get("email", ""), "WEB_LOCKOUT", f"{attempts} failures ip={ip or '-'}", "DENIED")
        else:
            self._audit(0, user.get("email", ""), "WEB_LOGIN", f"bad credentials ip={ip or '-'}", "DENIED")
        self.store.put(COLLECTION_USERS, user["user_id"], user)

    def unlock(self, actor_label: str, user_id: str) -> dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            raise IdentityError("Unknown web user.", code="not_found", status=404)
        user["failed_attempts"] = 0
        user["locked_until"] = ""
        self.store.put(COLLECTION_USERS, user_id, user)
        self._audit(0, actor_label, "WEB_UNLOCKED", user["email"], "OK")
        return _public(user)

    # -- sessions -----------------------------------------------------------
    def _challenge_token(self, user_id: str) -> str:
        expires = int(time.time()) + 300
        payload = f"c:{user_id}:{expires}"
        return f"{payload}:{self._sign(payload)}"

    def _verify_challenge(self, token: str) -> str:
        try:
            kind, user_id, expires, signature = str(token or "").split(":")
        except ValueError:
            raise IdentityError("This sign-in attempt is not valid.", code="bad_challenge", status=401) from None
        payload = f"{kind}:{user_id}:{expires}"
        if kind != "c" or not hmac.compare_digest(self._sign(payload), signature) or int(expires) < time.time():
            raise IdentityError("This sign-in attempt expired. Please start again.", code="expired_challenge", status=401)
        return user_id

    def issue_session(self, user: dict[str, Any], ip: str = "", ua: str = "") -> dict[str, Any]:
        sid = secrets.token_urlsafe(24)
        now = self._now_dt()
        session = {
            "sid": sid,
            "user_id": user["user_id"],
            "email": user["email"],
            "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "last_seen": now.strftime("%Y-%m-%d %H:%M:%S"),
            "expires_at": (now + timedelta(hours=self.session_hours)).strftime("%Y-%m-%d %H:%M:%S"),
            "ip": ip or "",
            "ua": (ua or "")[:180],
            "revoked_at": "",
        }
        self.store.put(COLLECTION_SESSIONS, sid, session)
        user["last_login_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
        user["last_login_ip"] = ip or ""
        self.store.put(COLLECTION_USERS, user["user_id"], user)
        payload = f"s:{sid}:{int((now + timedelta(hours=self.session_hours)).timestamp())}"
        token = f"{payload}:{self._sign(payload)}"
        self._audit(0, user["email"], "WEB_SESSION", f"issued ip={ip or '-'}", "OK")
        return {
            "status": "ok",
            "token": token,
            "expires_at": session["expires_at"],
            "identity": self.identity_for(user),
            "must_change_password": bool(user.get("must_change_password")),
            "totp_enabled": bool(user.get("totp_enabled")),
        }

    def resolve_session(self, token: str) -> dict[str, Any] | None:
        try:
            kind, sid, expires, signature = str(token or "").split(":")
        except ValueError:
            return None
        if kind != "s":
            return None
        payload = f"{kind}:{sid}:{expires}"
        if not hmac.compare_digest(self._sign(payload), signature) or int(expires) < time.time():
            return None
        session = self.store.get(COLLECTION_SESSIONS, sid)
        if not session or session.get("revoked_at"):
            return None
        now = self._now_dt()
        last_seen = _parse_dt(session.get("last_seen")) or now
        hard_expiry = _parse_dt(session.get("expires_at")) or now
        if now > hard_expiry or (now - last_seen) > timedelta(minutes=self.idle_minutes):
            session["revoked_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
            session["revoked_reason"] = "timeout"
            self.store.put(COLLECTION_SESSIONS, sid, session)
            return None
        session["last_seen"] = now.strftime("%Y-%m-%d %H:%M:%S")
        self.store.put(COLLECTION_SESSIONS, sid, session)
        user = self.get_user(str(session.get("user_id")))
        if not user or not user.get("is_active", True):
            return None
        identity = self.identity_for(user)
        identity["session_id"] = sid
        identity["session_expires_at"] = session.get("expires_at")
        return identity

    def revoke_session(self, token: str, reason: str = "logout") -> bool:
        try:
            kind, sid, expires, signature = str(token or "").split(":")
        except ValueError:
            return False
        payload = f"{kind}:{sid}:{expires}"
        if kind != "s" or not hmac.compare_digest(self._sign(payload), signature):
            return False
        session = self.store.get(COLLECTION_SESSIONS, sid)
        if not session:
            return False
        session["revoked_at"] = self._now_dt().strftime("%Y-%m-%d %H:%M:%S")
        session["revoked_reason"] = reason
        self.store.put(COLLECTION_SESSIONS, sid, session)
        self._audit(0, session.get("email", ""), "WEB_LOGOUT", reason, "OK")
        return True

    def revoke_all(self, user_id: str, actor_label: str, keep_current: bool = False, keep_sid: str = "") -> int:
        count = 0
        for session in self.store.list(COLLECTION_SESSIONS):
            if session.get("user_id") != user_id or session.get("revoked_at"):
                continue
            if keep_current and keep_sid and session.get("sid") == keep_sid:
                continue
            session["revoked_at"] = self._now_dt().strftime("%Y-%m-%d %H:%M:%S")
            session["revoked_reason"] = f"revoked by {actor_label or 'system'}"
            self.store.put(COLLECTION_SESSIONS, str(session.get("sid")), session)
            count += 1
        return count

    def list_sessions(self, user_id: str = "") -> list[dict[str, Any]]:
        rows = []
        for session in self.store.list(COLLECTION_SESSIONS):
            if user_id and session.get("user_id") != user_id:
                continue
            rows.append(
                {
                    "session_id": session.get("sid"),
                    "email": session.get("email"),
                    "created_at": session.get("created_at"),
                    "last_seen": session.get("last_seen"),
                    "expires_at": session.get("expires_at"),
                    "revoked": bool(session.get("revoked_at")),
                    "ip": session.get("ip"),
                }
            )
        rows.sort(key=lambda r: str(r.get("created_at")), reverse=True)
        return rows[:100]

    # -- identity -----------------------------------------------------------
    def identity_for(self, user: dict[str, Any], overrides: dict[str, dict[str, bool]] | None = None) -> dict[str, Any]:
        info = role_identity(
            str(user.get("role")), list(user.get("districts") or []), list(user.get("branches") or []), overrides
        )
        return {
            "mode": "web",
            "user_id": web_user_numeric_id(str(user.get("user_id") or user.get("email") or "")),
            "username": str(user.get("email")),
            "display_name": str(user.get("full_name") or user.get("email")),
            "email": str(user.get("email")),
            "web_user_id": str(user.get("user_id")),
            "role": info["role"],
            "role_label": info["role_label"],
            "unit": str(user.get("unit") or ""),
            "districts": info["districts"],
            "branches": info["branches"],
            "is_admin": info["is_admin"],
            "can_upload": False,
            "permissions": info["permissions"],
            "totp_enabled": bool(user.get("totp_enabled")),
            "must_change_password": bool(user.get("must_change_password")),
        }

    def change_password_and_reenrol(self, user_id: str, current: str, new: str) -> dict[str, Any]:
        result = self.change_password(user_id, current, new)
        return result


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def web_user_numeric_id(key: str) -> int:
    """Stable numeric id for a web identity.

    The register stores ``user_id`` as an integer (Telegram ids are 10 digits), so
    web identities are mapped into a disjoint 12-digit space to guarantee that a
    web user can never collide with a Telegram account.
    """
    digest = hashlib.sha256(f"web:{key}".encode("utf-8")).hexdigest()
    return 900_000_000_000 + int(digest[:9], 16) % 99_999_999


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _temp_password() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    lower = "abcdefghijkmnopqrstuvwxyz"
    digits = "23456789"
    symbols = "!@#$%&*?"
    core = (
        [secrets.choice(alphabet), secrets.choice(lower), secrets.choice(digits), secrets.choice(symbols)]
        + [secrets.choice(alphabet + lower + digits) for _ in range(10)]
    )
    secrets.SystemRandom().shuffle(core)
    return "".join(core)


def _public(user: dict[str, Any]) -> dict[str, Any]:
    """Strip every secret before a record leaves the service."""
    info = role_identity(str(user.get("role")), list(user.get("districts") or []), list(user.get("branches") or []))
    return {
        "user_id": user.get("user_id"),
        "email": user.get("email"),
        "full_name": user.get("full_name"),
        "role": user.get("role"),
        "role_label": info["role_label"],
        "unit": user.get("unit", ""),
        "districts": list(user.get("districts") or []),
        "branches": list(user.get("branches") or []),
        "is_admin": info["is_admin"],
        "is_active": bool(user.get("is_active", True)),
        "totp_enabled": bool(user.get("totp_enabled")),
        "must_change_password": bool(user.get("must_change_password")),
        "failed_attempts": int(user.get("failed_attempts") or 0),
        "locked_until": user.get("locked_until", ""),
        "recovery_codes_left": len(user.get("recovery_hashes") or []),
        "last_login_at": user.get("last_login_at", ""),
        "created_at": user.get("created_at", ""),
        "created_by": user.get("created_by", ""),
    }
