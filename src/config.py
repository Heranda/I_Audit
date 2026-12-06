"""Centralized configuration loaded from environment variables (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _parse_id_set(raw: str | None) -> set[int]:
    """Parse comma-separated numeric Telegram user IDs into a set of ints."""
    if not raw:
        return set()
    ids: set[int] = set()
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        try:
            ids.add(int(cleaned))
        except ValueError:
            continue
    return ids


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_path(raw: str, default: str) -> Path:
    val = (raw or default).strip()
    p = Path(val)
    return p if p.is_absolute() else BASE_DIR / p


def _clean_secret(raw: str | None) -> str:
    val = (raw or "").strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        val = val[1:-1].strip()
    return val


def _normalize_supabase_rest_url(raw: str | None) -> str:
    url = (raw or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/rest/v1"):
        return url
    return f"{url}/rest/v1"


@dataclass
class Settings:
    telegram_bot_token: str = ""
    allowed_user_ids: set[int] = field(default_factory=set)
    admin_user_ids: set[int] = field(default_factory=set)
    uploader_user_ids: set[int] = field(default_factory=set)
    allow_authorized_uploads: bool = True

    # Confidentiality
    delete_raw_pdf_after_ingest: bool = True
    delete_uploaded_pdf_message: bool = True
    kb_encryption_key: str = ""
    admin_upload_passcode: str = ""

    llm_provider: str = "gemini"  # "gemini" | "groq" | "ollama"

    # Gemini Free Tier
    gemini_api_key: str = ""
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    gemini_embed_dim: int = 768

    # Groq Free Tier
    groq_api_key: str = ""
    groq_chat_model: str = "openai/gpt-oss-120b"

    # Ollama Local
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_chat_model: str = "llama3.1:8b"

    # OCR Settings
    ocr_provider: str = "auto"  # "auto" | "tesseract" | "gemini"
    ocr_dpi: int = 150
    ocr_language: str = "eng"

    # Retrieval & chunking
    top_k_chunks: int = 10
    chunk_size_chars: int = 1000
    chunk_overlap_chars: int = 150
    min_relevance_score: float = 0.04

    # Confidentiality guardrail: mask customer PII before any third-party LLM call
    redact_pii_before_llm: bool = True

    # Storage & Deployment
    knowledge_base_dir: Path = BASE_DIR / "knowledge_base"
    db_path: Path = BASE_DIR / "data" / "knowledge_base.db"
    database_url: str = ""
    supabase_api_url: str = ""
    supabase_secret_key: str = ""
    log_file: Path = BASE_DIR / "logs" / "audit_bot.log"

    # Render / Webhook / Health
    webhook_url: str = ""
    port: int = 10000
    health_port: int = 0

    @classmethod
    def from_env(cls, env_file: Path | str | None = None) -> "Settings":
        if env_file:
            load_dotenv(env_file, override=True)
        else:
            load_dotenv(BASE_DIR / ".env", override=False)

        admin_ids = _parse_id_set(os.getenv("ADMIN_USER_IDS")) | _parse_id_set(
            os.getenv("ADMIN_TELEGRAM_ID")
        )
        uploader_ids = _parse_id_set(os.getenv("UPLOADER_USER_IDS"))
        allowed_ids = _parse_id_set(os.getenv("ALLOWED_USER_IDS")) | admin_ids | uploader_ids

        kb_dir = _resolve_path(os.getenv("KNOWLEDGE_BASE_DIR", ""), "knowledge_base")
        db_path = _resolve_path(os.getenv("DB_PATH", ""), "data/knowledge_base.db")
        log_file = _resolve_path(os.getenv("LOG_FILE", ""), "logs/audit_bot.log")

        kb_dir.mkdir(parents=True, exist_ok=True)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        log_file.parent.mkdir(parents=True, exist_ok=True)

        port_raw = os.getenv("PORT", "").strip()
        health_raw = os.getenv("HEALTH_PORT", "").strip()

        return cls(
            telegram_bot_token=_clean_secret(os.getenv("TELEGRAM_BOT_TOKEN")),
            allowed_user_ids=allowed_ids,
            admin_user_ids=admin_ids,
            uploader_user_ids=uploader_ids,
            allow_authorized_uploads=_parse_bool(os.getenv("ALLOW_AUTHORIZED_UPLOADS"), True),
            delete_raw_pdf_after_ingest=_parse_bool(os.getenv("DELETE_RAW_PDF_AFTER_INGEST"), True),
            delete_uploaded_pdf_message=_parse_bool(os.getenv("DELETE_UPLOADED_PDF_MESSAGE"), True),
            kb_encryption_key=_clean_secret(os.getenv("KB_ENCRYPTION_KEY")),
            admin_upload_passcode=_clean_secret(os.getenv("ADMIN_UPLOAD_PASSCODE")),
            llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
            gemini_api_key=_clean_secret(os.getenv("GEMINI_API_KEY")),
            gemini_chat_model=os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite").strip(),
            gemini_embed_model=os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip(),
            gemini_embed_dim=int(os.getenv("GEMINI_EMBED_DIM", "768")),
            groq_api_key=_clean_secret(os.getenv("GROQ_API_KEY")),
            groq_chat_model=os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b").strip(),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip(),
            ollama_chat_model=os.getenv("OLLAMA_CHAT_MODEL", "llama3.1:8b").strip(),
            ocr_provider=os.getenv("OCR_PROVIDER", "auto").strip().lower(),
            ocr_dpi=int(os.getenv("OCR_DPI", "150")),
            ocr_language=os.getenv("OCR_LANGUAGE", "eng").strip() or "eng",
            top_k_chunks=int(os.getenv("TOP_K_CHUNKS", "6")),
            redact_pii_before_llm=_parse_bool(os.getenv("REDACT_PII_BEFORE_LLM"), True),
            chunk_size_chars=int(os.getenv("CHUNK_SIZE_CHARS", "1000")),
            chunk_overlap_chars=int(os.getenv("CHUNK_OVERLAP_CHARS", "150")),
            min_relevance_score=float(os.getenv("MIN_RELEVANCE_SCORE", "0.05")),
            knowledge_base_dir=kb_dir,
            db_path=db_path,
            database_url=os.getenv("DATABASE_URL", "").strip(),
            supabase_api_url=_normalize_supabase_rest_url(os.getenv("SUPABASE_API_URL")),
            supabase_secret_key=os.getenv("SUPABASE_SECRET_KEY", "").strip(),
            log_file=log_file,
            webhook_url=os.getenv("WEBHOOK_URL", "").strip().rstrip("/"),
            port=int(port_raw) if port_raw else 10000,
            health_port=int(health_raw) if health_raw else (int(port_raw) if port_raw else 0),
        )

    def validate_for_bot(self) -> list[str]:
        """Return a list of configuration errors preventing bot startup."""
        errors: list[str] = []
        if not self.telegram_bot_token or self.telegram_bot_token == "your_telegram_bot_token_here":
            errors.append("TELEGRAM_BOT_TOKEN is missing or still set to placeholder.")
        if self.llm_provider == "gemini" and (
            not self.gemini_api_key or self.gemini_api_key == "your_gemini_api_key_here"
        ):
            errors.append("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        elif self.llm_provider == "groq" and not self.groq_api_key:
            errors.append("GROQ_API_KEY is required when LLM_PROVIDER=groq.")
        elif self.llm_provider not in {"gemini", "groq", "ollama"}:
            errors.append(f"Unsupported LLM_PROVIDER={self.llm_provider!r}. Use 'gemini', 'groq', or 'ollama'.")
        return errors
