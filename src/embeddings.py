"""Free-tier embedding client (Google Gemini Embeddings with clean local fallback)."""

from __future__ import annotations

import logging
import time
from typing import Sequence
import numpy as np


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        return vec.astype(np.float32)
    return (vec / norm).astype(np.float32)


class EmbeddingClient:
    """Generates normalized float32 embeddings via Gemini Free Tier when configured."""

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

    def embed_documents(self, texts: Sequence[str], batch_size: int = 32) -> list[np.ndarray] | None:
        """Embed document chunks in batches. Returns None if semantic embeddings are disabled."""
        if not self._client or not texts:
            return None
        return self._embed_batch(texts, task_type="RETRIEVAL_DOCUMENT", batch_size=batch_size)

    def embed_query(self, query: str) -> np.ndarray | None:
        """Embed a single search query. Returns None if semantic embeddings are disabled."""
        if not self._client or not query.strip():
            return None
        res = self._embed_batch([query], task_type="RETRIEVAL_QUERY", batch_size=1)
        return res[0] if res else None

    def _embed_batch(
        self,
        texts: Sequence[str],
        task_type: str,
        batch_size: int = 32,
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
                    if is_rate_limit and attempt <= 4:
                        wait_s = min(2 ** attempt, 16)
                        self.logger.warning(
                            "Embedding rate limit hit (attempt %d/4); retrying in %ds...",
                            attempt,
                            wait_s,
                        )
                        time.sleep(wait_s)
                        continue
                    self.logger.error("Embedding API error (falling back to lexical retrieval): %s", exc)
                    return None

            # Gentle pacing for free-tier RPM limits during large PDF ingestion
            if start + batch_size < total:
                time.sleep(0.25)

        return vectors
