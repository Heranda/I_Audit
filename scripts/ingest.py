"""CLI tool for single- or multi-core parallel ingestion of banking PDFs (including scanned OCR)."""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import Settings
from src.embeddings import EmbeddingClient
from src.pdf_processor import PdfOcrEngine, ProcessedPdf, compute_file_hash, process_pdf
from src.security import ChunkEncryptor, setup_logging
from src.vector_store import KnowledgeBaseStore


def _worker_parse_pdf(task: tuple[Path, int, int, str, int, str, str, str]) -> ProcessedPdf:
    pdf_path, chunk_size, overlap, ocr_prov, ocr_dpi, ocr_lang, gem_key, gem_model = task
    ocr = PdfOcrEngine(
        provider=ocr_prov,
        dpi=ocr_dpi,
        language=ocr_lang,
        gemini_api_key=gem_key,
        gemini_model=gem_model,
    )
    return process_pdf(
        pdf_path,
        chunk_size_chars=chunk_size,
        chunk_overlap_chars=overlap,
        ocr_engine=ocr,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Bank Audit Knowledge Base Multi-Core Ingestion CLI")
    parser.add_argument("--rebuild", action="store_true", help="Drop existing index and re-index all PDFs.")
    parser.add_argument("--list", action="store_true", help="List all currently indexed PDF documents.")
    parser.add_argument("--search", type=str, default="", help="Run a test retrieval query against the index.")
    parser.add_argument(
        "--workers",
        type=int,
        default=min(4, os.cpu_count() or 1),
        help="Number of parallel CPU workers for scanned PDF OCR (default: up to 4).",
    )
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

    if args.workers <= 1:
        report = store.sync_directory(
            settings.knowledge_base_dir,
            chunk_size_chars=settings.chunk_size_chars,
            chunk_overlap_chars=settings.chunk_overlap_chars,
            rebuild=args.rebuild,
            ocr_engine=ocr_engine,
        )
        print(f"Added: {report.added} | Updated: {report.updated} | Skipped: {report.skipped} | Removed: {report.removed}")
        return 0

    # Multi-core parallel OCR & parsing
    settings.knowledge_base_dir.mkdir(parents=True, exist_ok=True)
    pdf_files = sorted(settings.knowledge_base_dir.glob("*.pdf"), key=lambda p: p.name.lower())
    if args.rebuild:
        store.clear_all()

    existing = {d.filename: d for d in store.list_documents()}
    disk_names = {p.name for p in pdf_files}
    removed = []
    for name, rec in existing.items():
        if rec.source_type == "folder" and name not in disk_names:
            if store.delete_document(name):
                removed.append(name)

    to_process = []
    skipped = []
    for p in pdf_files:
        fhash = compute_file_hash(p)
        if not args.rebuild and p.name in existing and existing[p.name].file_hash == fhash:
            skipped.append(p.name)
        else:
            to_process.append(p)

    print(f"Pending PDFs: {len(to_process)} | Skipped unchanged: {len(skipped)} | Workers: {args.workers}")
    added, updated = [], []
    if to_process:
        tasks = [
            (
                p,
                settings.chunk_size_chars,
                settings.chunk_overlap_chars,
                settings.ocr_provider,
                settings.ocr_dpi,
                settings.ocr_language,
                settings.gemini_api_key,
                settings.gemini_chat_model,
            )
            for p in to_process
        ]
        with ProcessPoolExecutor(max_workers=min(args.workers, len(tasks))) as pool:
            futures = {pool.submit(_worker_parse_pdf, t): t[0] for t in tasks}
            for fut in as_completed(futures):
                pdf_path = futures[fut]
                parsed = fut.result()
                is_upd = pdf_path.name in existing
                store.ingest_processed_pdf(parsed, source_type="folder")
                (updated if is_upd else added).append(pdf_path.name)
                print(
                    f"  [OK] {parsed.filename}: pages={parsed.total_pages}, "
                    f"chunks={len(parsed.chunks)}, ocr_pages={len(parsed.ocr_pages)}"
                )

    print(f"Summary -> Added: {len(added)} | Updated: {len(updated)} | Skipped: {len(skipped)} | Removed: {len(removed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
