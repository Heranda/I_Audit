"""Deterministic PII redaction / re-hydration for third-party LLM calls.

Bank secrecy and NBE outsourcing expectations require that customer-identifying
data never leaves the bank in cleartext when an external model provider (Groq /
Gemini) is used for drafting.  Redaction here is **deterministic and reversible**:

* the model only ever sees stable pseudonyms such as ``⟦ACCT-1⟧`` / ``⟦NAME-2⟧``;
* the token vault stays inside the bank (Supabase, Fernet-encrypted) and is used
  to re-hydrate the model output before an auditor sees or exports it;
* internal control identifiers that auditors genuinely need for the finding
  (GL / chart-of-accounts codes, voucher numbers, branch codes) are **preserved**.

The module is intentionally rule-based (no ML) so that its behaviour can be
reviewed by Compliance, unit-tested, and explained to an NBE examiner.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

TOKEN_PATTERN = r"⟦[A-Z_]+-\d+⟧"
_TOKEN_RE = re.compile(TOKEN_PATTERN)


# --------------------------------------------------------------------------- #
# Patterns
# --------------------------------------------------------------------------- #

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

# Ethiopian mobile numbers: +251 9xx xxx xxx / 09xxxxxxxx / 07xxxxxxxx
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?251[\s\-]?|0)(?:9|7)\d(?:[\s\-]?\d){7}(?!\d)"
)

# Payment-card like digit groups (16 digits, optionally spaced/dashed).
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[ \-]?){3}\d{4}(?!\d)")

# Customer account numbers are only masked when they are labelled as such.
# (Bare 7-digit GL codes must survive: auditors cite them in the finding.)
_ACCOUNT_RE = re.compile(
    r"(?i)(?P<label>\b(?:a/c|acc(?:t)?\.?\s*(?:no\.?|number|#)?|account\s*(?:no\.?|number|#)|"
    r"customer\s+account|beneficiary\s+account|card\s*(?:no\.?|number|#))\s*[:#]?\s*)"
    r"(?P<value>\d{6,20})"
)

_TIN_RE = re.compile(
    r"(?i)(?P<label>\b(?:tin|tax\s*(?:id|identification)\s*(?:no\.?|number|#)?)\s*[:#]?\s*)"
    r"(?P<value>\d{9,12})"
)

_NATIONAL_ID_RE = re.compile(
    r"(?i)(?P<label>\b(?:id\s*(?:no\.?|number|#)|national\s*id|passport\s*(?:no\.?|number|#)?|"
    r"kebele\s*id|resident\s*id)\s*[:#]?\s*)(?P<value>[A-Za-z0-9\-]{5,20})"
)

# Person names following an explicit customer/person label.
_NAME_RE = re.compile(
    r"(?i)(?P<label>\b(?:customer|client|account\s+holder|beneficiary|guarantor|"
    r"borrower|mr\.?|mrs\.?|ms\.?|dr\.?|engineer|ato|w/?ro|w/ro)\s+)"
    r"(?P<value>[A-Z][A-Za-z'\-]{1,20}(?:\s+(?:[A-Z][A-Za-z'\-]{1,20}|[A-Z]\.)){0,3})"
)

# Words that follow a person label but are not names (e.g. "Customer Account ...").
_NAME_STOPWORDS: frozenset[str] = frozenset(
    {
        "account", "accounts", "acc", "acct", "balance", "balances", "branch", "deposit",
        "deposits", "withdrawal", "withdrawals", "loan", "loans", "card", "cards", "cheque",
        "check", "transfer", "transfers", "statement", "name", "names", "number", "no",
        "signature", "signatures", "kyc", "id", "tin", "file", "files", "record", "records",
        "complaint", "request", "requests", "details", "information", "data", "history",
        "verification", "form", "forms", "document", "documents", "letter", "memo", "report",
        "cash", "teller", "transaction", "transactions", "note", "notes", "response",
    }
)


@dataclass
class RedactionResult:
    """Outcome of masking one block of text."""

    text: str
    tokens: dict[str, str] = field(default_factory=dict)
    replacements: int = 0

    @property
    def masked(self) -> bool:
        return self.replacements > 0


class PiiRedactor:
    """Deterministic, session-scoped PII masking with a reversible token vault.

    One :class:`PiiRedactor` should be used per analysis request so that the same
    real value always maps to the same token across the multi-call pipeline.
    """

    PROTECTED_PREFIXES: tuple[str, ...] = ("GL", "BR", "ENG", "FND", "TKT")

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = bool(enabled)
        # real value -> token, and token -> real value
        self._forward: dict[str, str] = {}
        self._reverse: dict[str, str] = {}
        self._counters: dict[str, int] = {}

    # -- public API ---------------------------------------------------------
    @property
    def token_count(self) -> int:
        return len(self._forward)

    def vault(self) -> dict[str, str]:
        """Token -> real value mapping (store encrypted, never send to a model)."""
        return dict(self._reverse)

    def load_vault(self, vault: dict[str, str] | None) -> None:
        for token, real in (vault or {}).items():
            if not isinstance(token, str) or not isinstance(real, str):
                continue
            if not _TOKEN_RE.fullmatch(token):
                continue
            self._reverse[token] = real
            self._forward[real] = token

    def mask(self, text: str) -> RedactionResult:
        """Return ``text`` with every detected PII span replaced by a token."""
        raw = str(text or "")
        if not self.enabled or not raw.strip():
            return RedactionResult(text=raw)

        before = self._snapshot()
        masked = raw
        masked = self._mask_emails(masked)
        masked = self._mask_phones(masked)
        masked = self._mask_cards(masked)
        masked = self._mask_labeled(masked, _ACCOUNT_RE, "ACCT")
        masked = self._mask_labeled(masked, _TIN_RE, "TIN")
        masked = self._mask_labeled(masked, _NATIONAL_ID_RE, "IDNO")
        masked = self._mask_labeled(masked, _NAME_RE, "NAME", keep_label=True)

        changed = sum(1 for tok, val in self._reverse.items() if self._forward.get(val) == tok)
        return RedactionResult(
            text=masked,
            tokens=dict(self._reverse) if changed >= before else {},
            replacements=max(0, changed - before),
        )

    def rehydrate(self, text: str) -> str:
        """Restore real values inside model output (local operation only)."""
        out = str(text or "")
        if not out or not self._reverse:
            return out
        return _TOKEN_RE.sub(lambda m: self._reverse.get(m.group(0), m.group(0)), out)

    def rehydrate_obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.rehydrate(value)
        if isinstance(value, list):
            return [self.rehydrate_obj(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self.rehydrate_obj(v) for v in value)
        if isinstance(value, dict):
            return {k: self.rehydrate_obj(v) for k, v in value.items()}
        return value

    # -- internals ----------------------------------------------------------
    def _snapshot(self) -> int:
        return len(self._reverse)

    def _token(self, kind: str, real: str) -> str:
        existing = self._forward.get(real)
        if existing:
            return existing
        idx = self._counters.get(kind, 0) + 1
        self._counters[kind] = idx
        token = f"⟦{kind}-{idx}⟧"
        self._forward[real] = token
        self._reverse[token] = real
        return token

    def _mask_emails(self, text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            return self._token("EMAIL", m.group(0))

        return _EMAIL_RE.sub(repl, text)

    def _mask_phones(self, text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            return self._token("PHONE", m.group(0))

        return _PHONE_RE.sub(repl, text)

    def _mask_cards(self, text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if len(digits) != 16:
                return m.group(0)
            return self._token("CARD", m.group(0))

        return _CARD_RE.sub(repl, text)

    def _mask_labeled(
        self,
        text: str,
        pattern: re.Pattern[str],
        kind: str,
        keep_label: bool = False,
    ) -> str:
        def repl(m: re.Match[str]) -> str:
            value = (m.group("value") or "").strip()
            if not value:
                return m.group(0)
            words = [w.strip(".,;:").lower() for w in value.split()]
            if words and all(w in _NAME_STOPWORDS for w in words):
                return m.group(0)
            if words and words[0] in _NAME_STOPWORDS:
                return m.group(0)
            label = m.group("label") or ""
            token = self._token(kind, value)
            return f"{label}{token}" if keep_label else f"{label}{token}"

        return pattern.sub(repl, text)


def redact_for_llm(
    payload: Any,
    enabled: bool = True,
    redactor: PiiRedactor | None = None,
) -> tuple[Any, PiiRedactor]:
    """Convenience helper: mask a string/list/dict and return the redactor used."""
    r = redactor or PiiRedactor(enabled=enabled)
    if not r.enabled:
        return payload, r
    if isinstance(payload, str):
        return r.mask(payload).text, r
    if isinstance(payload, list):
        return [redact_for_llm(v, enabled, r)[0] for v in payload], r
    if isinstance(payload, tuple):
        return tuple(redact_for_llm(v, enabled, r)[0] for v in payload), r
    if isinstance(payload, dict):
        return {k: redact_for_llm(v, enabled, r)[0] for k, v in payload.items()}, r
    return payload, r


def find_tokens(text: str) -> Iterable[str]:
    """List tokens present in a block of text (used by QA / audit-trail checks)."""
    return _TOKEN_RE.findall(str(text or ""))
