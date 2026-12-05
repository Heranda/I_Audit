"""Free-tier embedding client (Google Gemini Embeddings with query cache, quota circuit-breaker, and lexical fallback)."""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from typing import Sequence
import numpy as np


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        return vec.astype(np.float32)
    return (vec / norm).astype(np.float32)


class EmbeddingClient:
    """Generates normalized float32 embeddings via Gemini Free Tier with automatic quota protection."""

    def __init__(
        self,
        gemini_api_key: str = "",
        embed_model: str = "gemini-embedding-001",
        output_dim: int = 768,
        logger: logging.Logger | None = None,
    ) -> None:
        self.gemini_api_key = gemini_api_key.strip()
        self.embed_model = embed_model.strip() or "gemini-embedding-001"
        self.output_dim = output_dim
        self.logger = logger or logging.getLogger("bank_audit_bot")
        self._client = None
        self._lock = threading.RLock()
        self._query_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._cooldown_until: float = 0.0

        if self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here":
            try:
                from google import genai
                self._client = genai.Client(api_key=self.gemini_api_key)
            except Exception as exc:
                self.logger.warning("Could not initialize Gemini embedding client: %s", exc)
                self._client = None

    @property
    def is_semantic_enabled(self) -> bool:
        return self._client is not None

    @property
    def active_model_label(self) -> str:
        return f"gemini:{self.embed_model}:{self.output_dim}" if self.is_semantic_enabled else "local:bm25-tfidf"

    def _in_cooldown(self) -> bool:
        with self._lock:
            return time.monotonic() < self._cooldown_until

    def _trip_cooldown(self, seconds: float = 60.0) -> None:
        with self._lock:
            self._cooldown_until = time.monotonic() + seconds

    def embed_documents(self, texts: Sequence[str], batch_size: int = 64) -> list[np.ndarray] | None:
        """Embed document chunks in large batches. Returns None cleanly on quota limit so ingestion never fails."""
        if not self._client or not texts or self._in_cooldown():
            return None
        return self._embed_batch(texts, task_type="RETRIEVAL_DOCUMENT", batch_size=batch_size, max_retries=2)

    def embed_query(self, query: str) -> np.ndarray | None:
        """Embed a single search query with in-memory LRU caching & quota circuit-breaker."""
        cleaned = query.strip()
        if not self._client or not cleaned:
            return None

        cache_key = cleaned.lower()
        with self._lock:
            if cache_key in self._query_cache:
                self._query_cache.move_to_end(cache_key)
                return self._query_cache[cache_key]

        if self._in_cooldown():
            return None

        res = self._embed_batch([cleaned], task_type="RETRIEVAL_QUERY", batch_size=1, max_retries=1)
        if not res:
            return None

        vec = res[0]
        with self._lock:
            self._query_cache[cache_key] = vec
            if len(self._query_cache) > 256:
                self._query_cache.popitem(last=False)
        return vec

    def _embed_batch(
        self,
        texts: Sequence[str],
        task_type: str,
        batch_size: int = 64,
        max_retries: int = 2,
    ) -> list[np.ndarray] | None:
        from google.genai import types

        vectors: list[np.ndarray] = []
        total = len(texts)

        for start in range(0, total, batch_size):
            batch = list(texts[start : start + batch_size])
            attempt = 0
            while True:
                attempt += 1
                try:
                    resp = self._client.models.embed_content(
                        model=self.embed_model,
                        contents=batch,
                        config=types.EmbedContentConfig(
                            task_type=task_type,
                            output_dimensionality=self.output_dim,
                        ),
                    )
                    if not resp.embeddings or len(resp.embeddings) != len(batch):
                        raise RuntimeError("Unexpected embedding response count")
                    for emb in resp.embeddings:
                        arr = np.asarray(emb.values, dtype=np.float32)
                        vectors.append(_l2_normalize(arr))
                    break
                except Exception as exc:
                    msg = str(exc).lower()
                    is_rate_limit = "429" in msg or "quota" in msg or "rate" in msg or "resource_exhausted" in msg
                    if is_rate_limit and attempt <= max_retries:
                        wait_s = min(2 ** attempt, 4)
                        self.logger.warning(
                            "Embedding rate limit hit (attempt %d/%d); retrying in %ds...",
                            attempt,
                            max_retries,
                            wait_s,
                        )
                        time.sleep(wait_s)
                        continue
                    if is_rate_limit:
                        self.logger.warning(
                            "Gemini embedding free-tier limit reached; falling back to BM25+TF-IDF for 60s (%s)",
                            exc,
                        )
                        self._trip_cooldown(60.0)
                    else:
                        self.logger.error("Embedding API error (falling back to lexical retrieval): %s", exc)
                    return None

            if start + batch_size < total:
                time.sleep(0.35)

        return vectors
