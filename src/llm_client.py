"""Free-tier LLM client supporting Google Gemini, Groq, Local Ollama, and automatic Main+Fallback failover."""

from __future__ import annotations

import logging
import time
from typing import Protocol

from .config import Settings


class LLMProvider(Protocol):
    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        ...


class GeminiLLMClient:
    """Google Gemini Free Tier via the official google-genai SDK."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        logger: logging.Logger | None = None,
        max_retries: int = 2,
        timeout_ms: int = 20000,
    ) -> None:
        from google import genai

        self.client = genai.Client(api_key=api_key, http_options={"timeout": timeout_ms})
        self.model = model
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.max_retries = max_retries

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        from google.genai import types

        cfg_kwargs: dict[str, object] = {
            "system_instruction": system_prompt,
            "temperature": temperature,
            "max_output_tokens": 2048,
        }
        if self.model.startswith("gemini-3.") and "lite" not in self.model:
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="LOW")

        attempt = 0
        while True:
            attempt += 1
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(**cfg_kwargs),
                )
                text = (response.text or "").strip()
                if not text:
                    raise RuntimeError("Empty response received from Gemini model.")
                return text
            except Exception as exc:
                msg = str(exc).lower()
                is_transient = "429" in msg or "quota" in msg or "rate" in msg or "503" in msg or "resource_exhausted" in msg
                if is_transient and attempt <= self.max_retries:
                    wait_s = min(2 ** attempt, 6)
                    self.logger.warning(
                        "Gemini transient limit (attempt %d/%d), retrying in %ds: %s",
                        attempt,
                        self.max_retries,
                        wait_s,
                        exc,
                    )
                    time.sleep(wait_s)
                    continue
                raise


class OpenAICompatibleLLMClient:
    """OpenAI-compatible client for Groq Free Tier or Local Ollama."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        logger: logging.Logger | None = None,
        max_retries: int = 2,
    ) -> None:
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key or "ollama", base_url=base_url, timeout=20.0)
        self.model = model
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.max_retries = max_retries

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=temperature,
                    max_tokens=2048,
                )
                text = (resp.choices[0].message.content or "").strip()
                if not text:
                    raise RuntimeError(f"Empty response received from {self.model}.")
                return text
            except Exception as exc:
                msg = str(exc).lower()
                is_transient = "429" in msg or "rate" in msg or "503" in msg or "timeout" in msg
                if is_transient and attempt <= self.max_retries:
                    wait_s = min(2 ** attempt, 6)
                    self.logger.warning(
                        "LLM transient error (attempt %d/%d), retrying in %ds: %s",
                        attempt,
                        self.max_retries,
                        wait_s,
                        exc,
                    )
                    time.sleep(wait_s)
                    continue
                raise


class FallbackLLMClient:
    """Calls primary LLM first; automatically fails over to secondary LLM with a 60s outage circuit-breaker."""

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider,
        primary_name: str = "primary",
        fallback_name: str = "fallback",
        logger: logging.Logger | None = None,
        cooldown_seconds: float = 60.0,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.primary_name = primary_name
        self.fallback_name = fallback_name
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self.cooldown_seconds = cooldown_seconds
        self._primary_cooldown_until: float = 0.0

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        if time.monotonic() < self._primary_cooldown_until:
            return self.fallback.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
            )
        try:
            return self.primary.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
            )
        except Exception as exc:
            self._primary_cooldown_until = time.monotonic() + self.cooldown_seconds
            self.logger.warning(
                "Primary LLM (%s) failed/slow (%s); failing over to %s for %.0fs",
                self.primary_name,
                exc,
                self.fallback_name,
                self.cooldown_seconds,
            )
            return self.fallback.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
            )


def _has_real_key(val: str, placeholder: str) -> bool:
    v = (val or "").strip()
    return bool(v and v != placeholder)


def build_llm_client(settings: Settings, logger: logging.Logger | None = None) -> LLMProvider:
    log = logger or logging.getLogger("bank_audit_bot")
    provider = settings.llm_provider.lower()
    has_gemini = _has_real_key(settings.gemini_api_key, "your_gemini_api_key_here")
    has_groq = _has_real_key(settings.groq_api_key, "your_groq_api_key_here")

    if provider == "gemini":
        gem = GeminiLLMClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_chat_model,
            logger=log,
            max_retries=0 if has_groq else 2,
        )
        if has_groq:
            groq = OpenAICompatibleLLMClient(
                api_key=settings.groq_api_key,
                base_url="https://api.groq.com/openai/v1",
                model=settings.groq_chat_model,
                logger=log,
            )
            log.info("LLM configured: Gemini (%s) primary + Groq (%s) automatic fallback", settings.gemini_chat_model, settings.groq_chat_model)
            return FallbackLLMClient(gem, groq, "gemini", "groq", logger=log)
        return gem

    if provider == "groq":
        groq = OpenAICompatibleLLMClient(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
            model=settings.groq_chat_model,
            logger=log,
            max_retries=0 if has_gemini else 2,
        )
        if has_gemini:
            gem = GeminiLLMClient(
                api_key=settings.gemini_api_key,
                model=settings.gemini_chat_model,
                logger=log,
            )
            log.info("LLM configured: Groq (%s) primary + Gemini (%s) automatic fallback", settings.groq_chat_model, settings.gemini_chat_model)
            return FallbackLLMClient(groq, gem, "groq", "gemini", logger=log)
        return groq

    if provider == "ollama":
        return OpenAICompatibleLLMClient(
            api_key="ollama",
            base_url=settings.ollama_base_url,
            model=settings.ollama_chat_model,
            logger=log,
        )
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")
