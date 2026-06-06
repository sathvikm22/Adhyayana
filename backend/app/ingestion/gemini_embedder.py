"""app/ingestion/gemini_embedder.py — Google Gemini embeddings for small-doc collection."""
from __future__ import annotations
from typing import List

from loguru import logger

from app.core.config import settings


def embed_texts_gemini(texts: List[str], task_type: str = "retrieval_document") -> List[List[float]]:
    """
    Embed texts using Gemini (models/gemini-embedding-001 for v1beta). Returns list of dense vectors.
    Used for small docs (< small_doc_page_threshold) → collection_small_docs.
    """
    if not texts:
        return []
    if not settings.gemini_api_key or not settings.gemini_api_key.strip():
        logger.warning("GEMINI_API_KEY not set; cannot embed with Gemini")
        return []

    try:
        import google.generativeai as genai

        genai.configure(api_key=settings.gemini_api_key)
        model = getattr(settings, "gemini_embedding_model", "models/gemini-embedding-001")
        dim = getattr(settings, "gemini_embedding_dim", 3072)
        tt = "retrieval_document" if task_type == "retrieval_document" else "retrieval_query"

        batch_size = min(100, len(texts))  # API limit
        all_vectors = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            # gemini-embedding-001 supports task_type; gemini-embedding-2-preview supports output_dimensionality
            kwargs = {"model": model, "content": batch, "task_type": tt}
            if "gemini-embedding-2" in model and dim:
                kwargs["output_dimensionality"] = dim
            out = genai.embed_content(**kwargs)
            if isinstance(out, dict) and "embedding" in out:
                emb = out["embedding"]
                if isinstance(emb, list) and emb and isinstance(emb[0], (list, tuple)):
                    all_vectors.extend(emb)
                else:
                    all_vectors.append(emb)
            else:
                all_vectors.append(getattr(out, "embedding", out))
        return all_vectors
    except Exception as e:
        logger.error(f"Gemini embedding failed: {e}")
        return []


def embed_query_gemini(query: str) -> List[float]:
    """Embed a single query for search over collection_small_docs."""
    try:
        import google.generativeai as genai

        genai.configure(api_key=settings.gemini_api_key)
        model = getattr(settings, "gemini_embedding_model", "models/gemini-embedding-001")
        dim = getattr(settings, "gemini_embedding_dim", 3072)
        kwargs = {"model": model, "content": query, "task_type": "retrieval_query"}
        if "gemini-embedding-2" in model and dim:
            kwargs["output_dimensionality"] = dim
        out = genai.embed_content(**kwargs)
        if isinstance(out, dict) and "embedding" in out:
            return out["embedding"]
        if hasattr(out, "embedding"):
            return out.embedding
        return []
    except Exception as e:
        logger.error(f"Gemini query embedding failed: {e}")
        return []
