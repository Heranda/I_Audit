"""Main entry point for the Bank Internal Audit Assistant Telegram Bot."""

from __future__ import annotations

import sys

from src.audit_engine import AuditEngine
from src.bot import run_telegram_bot
from src.config import Settings
from src.embeddings import EmbeddingClient
from src.llm_client import build_llm_client
from src.pdf_processor import PdfOcrEngine
from src.security import ChunkEncryptor, setup_logging
from src.vector_store import KnowledgeBaseStore


def main() -> int:
    settings = Settings.from_env()
    logger = setup_logging(settings.log_file)

    errors = settings.validate_for_bot()
    if errors:
        for err in errors:
            logger.error("Config error: %s", err)
        print("\nConfiguration incomplete. Please check your .env / environment variables:")
        for err in errors:
            print(f"  - {err}")
        return 1

    emb_client = EmbeddingClient(
        gemini_api_key=settings.gemini_api_key,
        embed_model=settings.gemini_embed_model,
        output_dim=settings.gemini_embed_dim,
        logger=logger,
    )
    encryptor = ChunkEncryptor(settings.kb_encryption_key)
    ocr_engine = PdfOcrEngine(
        provider=settings.ocr_provider,
        dpi=settings.ocr_dpi,
        language=settings.ocr_language,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_chat_model,
        logger=logger,
    )
    store = KnowledgeBaseStore(
        db_path=settings.db_path,
        embedding_client=emb_client,
        database_url=settings.database_url,
        supabase_api_url=settings.supabase_api_url,
        supabase_secret_key=settings.supabase_secret_key,
        encryptor=encryptor,
        logger=logger,
    )

    logger.info("Syncing knowledge base directory: %s", settings.knowledge_base_dir)
    report = store.sync_directory(
        settings.knowledge_base_dir,
        chunk_size_chars=settings.chunk_size_chars,
        chunk_overlap_chars=settings.chunk_overlap_chars,
        ocr_engine=ocr_engine,
    )
    logger.info(
        "KB Sync | added=%d updated=%d skipped=%d removed=%d",
        len(report.added),
        len(report.updated),
        len(report.skipped),
        len(report.removed),
    )
    for w in report.warnings:
        logger.warning("KB Warning: %s", w)

    llm = build_llm_client(settings, logger=logger)
    engine = AuditEngine(
        store=store,
        llm=llm,
        top_k=settings.top_k_chunks,
        min_relevance_score=settings.min_relevance_score,
        logger=logger,
    )

    run_telegram_bot(settings, store, engine, logger, ocr_engine=ocr_engine)
    return 0


if __name__ == "__main__":
    sys.exit(main())
