"""Free-tier LLM client supporting Google Gemini, Groq, and local Ollama."""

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
        model: str = "gemini-3.8-flash",
        logger: logging.Logger | None = None,
    ) -> None:
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.logger = logger or logging.getLogger("bank_audit_bot")

    def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        from google.genai import types

        attempt = 0
        while True:
            attempt += 1
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=temperature,
                        max_output_tokens=2048,
                    ),
                )
                text = (response.text or "").strip()
                if not text:
                    raise RuntimeError("Empty response received from Gemini model.")
                return text
            except Exception as exc:
                msg = str(exc).lower()
                is_transient = "429" in msg or "quota" in msg or "rate" in msg or "503" in msg or "resource_exhausted" in msg
                if is_transient and attempt <= 3:
                    wait_s = min(2 ** attempt, 12)
                    self.logger.warning("Gemini transient limit (attempt %d/3), retrying in %ds: %s", attempt, wait_s, exc)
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
    ) -> None:
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key or "ollama", base_url=base_url)
        self.model = model
        self.logger = logger or logging.getLogger("bank_audit_bot")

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
                if is_transient and attempt <= 3:
                    wait_s = min(2 ** attempt, 12)
                    self.logger.warning("LLM transient error (attempt %d/3), retrying in %ds: %s", attempt, wait_s, exc)
                    time.sleep(wait_s)
                    continue
                raise


def build_llm_client(settings: Settings, logger: logging.Logger | None = None) -> LLMProvider:
    provider = settings.llm_provider.lower()
    if provider == "gemini":
        return GeminiLLMClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_chat_model,
            logger=logger,
        )
    if provider == "groq":
        return OpenAICompatibleLLMClient(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
            model=settings.groq_chat_model,
            logger=logger,
        )
    if provider == "ollama":
        return OpenAICompatibleLLMClient(
            api_key="ollama",
            base_url=settings.ollama_base_url,
            model=settings.ollama_chat_model,
            logger=logger,
        )
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")
