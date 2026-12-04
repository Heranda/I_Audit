"""CLI tool to ingest, update, rebuild, list, and test-search banking PDFs (including scanned PDFs)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import Settings
from src.embeddings import EmbeddingClient
from src.pdf_processor import PdfOcrEngine
from src.security import ChunkEncryptor, setup_logging
from src.vector_store import KnowledgeBaseStore


def main() -> int:
    parser = argparse.ArgumentParser(description="Bank Audit Knowledge Base Ingestion CLI")
    parser.add_argument("--rebuild", action="store_true", help="Drop existing index and re-index all PDFs.")
    parser.add_argument("--list", action="store_true", help="List all currently indexed PDF documents.")
    parser.add_argument("--search", type=str, default="", help="Run a test retrieval query against the index.")
    args = parser.parse_args()

    settings = Settings.from_env()
    logger = setup_logging(settings.log_file)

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

    if args.list:
        docs = store.list_documents()
        if not docs:
            print("No documents indexed yet.")
            return 0
        for d in docs:
            print(
                f"- {d.doc_title} ({d.filename}) | source={d.source_type} "
                f"| pages={d.total_pages} | chunks={d.chunk_count} | indexed={d.indexed_at}"
            )
        return 0

    if args.search:
        hits = store.search(args.search, top_k=settings.top_k_chunks, min_score=settings.min_relevance_score)
        if not hits:
            print("Policy reference not found in uploaded documents.")
            return 0
        for i, h in enumerate(hits, start=1):
            print(f"\n[{i}] score={h.score:.3f} | {h.doc_title} | {h.section_heading} | Page {h.page_number}")
            print(h.content[:500])
        return 0

    print(f"Database backend: {store.backend_name}")
    print(f"Embedding mode:   {emb_client.active_model_label}")
    print(f"Chunk encryption: {'ENABLED' if encryptor.enabled else 'disabled'}")
    print(f"Scanning folder:  {settings.knowledge_base_dir}")

    report = store.sync_directory(
        settings.knowledge_base_dir,
        chunk_size_chars=settings.chunk_size_chars,
        chunk_overlap_chars=settings.chunk_overlap_chars,
        rebuild=args.rebuild,
        ocr_engine=ocr_engine,
    )
    print(f"Added:     {report.added}")
    print(f"Updated:   {report.updated}")
    print(f"Skipped:   {report.skipped}")
    print(f"Removed:   {report.removed}")
    if report.warnings:
        print("Warnings:")
        for w in report.warnings:
            print(f"  ! {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
