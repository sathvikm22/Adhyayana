"""app/rag/reranker.py — BGE reranker for post-retrieval scoring (e.g. bge-reranker-v2-m3 / bge-reranker-large)."""
from __future__ import annotations
from typing import List, Optional, Tuple

from loguru import logger

from app.core.config import settings

_reranker = None


def _get_reranker():
    global _reranker
    if _reranker is None:
        model_name = getattr(settings, "reranker_model", "BAAI/bge-reranker-v2-m3")
        try:
            from sentence_transformers import CrossEncoder
            _reranker = CrossEncoder(model_name)
            logger.info(f"Reranker loaded: {model_name}")
        except Exception as e:
            logger.warning(f"Reranker not available ({e}); retrieval will skip reranking")
    return _reranker


def rerank(
    query: str,
    passages: List[str],
    top_n: Optional[int] = None,
) -> List[Tuple[int, float]]:
    """
    Score (query, passage) pairs and return indices and scores sorted by score descending.
    Returns list of (original_index, score) for top_n passages.
    """
    reranker = _get_reranker()
    if not reranker or not passages:
        return [(i, 0.0) for i in range(min(len(passages), top_n or len(passages)))]

    top_n = top_n or getattr(settings, "reranker_top_n", 5)
    max_chars = getattr(settings, "reranker_max_passage_chars", 2000)
    truncated = [p[:max_chars] if len(p) > max_chars else p for p in passages]
    pairs = [(query, p) for p in truncated]
    try:
        scores = reranker.predict(pairs)
        if hasattr(scores, "tolist"):
            scores = scores.tolist()
        indexed = list(enumerate(scores))
        indexed.sort(key=lambda x: x[1], reverse=True)
        return indexed[:top_n]
    except Exception as e:
        logger.warning(f"Rerank failed: {e}")
        return [(i, 0.0) for i in range(min(len(passages), top_n))]
