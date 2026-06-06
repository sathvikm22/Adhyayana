"""app/ingestion/embedder.py — BGE-M3 dense + sparse embeddings (FlagEmbedding or sentence-transformers fallback)"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Tuple
from loguru import logger

from app.core.config import settings

_model = None
_using_fallback = False


def get_model():
    global _model, _using_fallback
    if _model is None:
        try:
            from FlagEmbedding import BGEM3FlagModel
            logger.info(f"Loading BGE-M3 (FlagEmbedding): {settings.embedding_model}")
            _model = ("flag", BGEM3FlagModel(settings.embedding_model, use_fp16=True))
            logger.info("BGE-M3 (FlagEmbedding) ready")
        except ImportError as e:
            logger.warning(f"FlagEmbedding not available ({e}), using sentence-transformers (dense only)")
            from sentence_transformers import SentenceTransformer
            import sys
            # On macOS, Arctic (and some models) can SIGABRT with MPS; use CPU for stability
            device = None
            if sys.platform == "darwin" and "arctic" in (settings.embedding_model or "").lower():
                device = "cpu"
                logger.info("Using CPU for embedding (Arctic on macOS to avoid MPS crash)")
            _model = ("st", SentenceTransformer(settings.embedding_model, device=device))
            _using_fallback = True
            logger.info("sentence-transformers ready | batch_size=%s", settings.embedding_batch_size)
    return _model


@dataclass
class EmbeddingResult:
    dense_vector:   List[float]
    sparse_indices: List[int]   = field(default_factory=list)
    sparse_values:  List[float] = field(default_factory=list)


def embed_texts(texts: List[str], show_progress: bool = True) -> List[EmbeddingResult]:
    if not texts:
        return []
    kind, model = get_model()
    try:
        if kind == "flag":
            out = model.encode(
                texts,
                return_dense=True,
                return_sparse=True,
                return_colbert_vecs=False,
                batch_size=settings.embedding_batch_size,
                show_progress_bar=show_progress,
            )
            results = []
            for i in range(len(texts)):
                dense = out["dense_vecs"][i].tolist()
                sw = out["lexical_weights"][i]
                indices = [int(k) for k in sw.keys()]
                values = [float(v) for v in sw.values()]
                results.append(EmbeddingResult(dense, indices, values))
            return results
        else:
            # sentence-transformers: dense only; use dummy sparse so Qdrant schema is satisfied
            import numpy as np
            batch_size = settings.embedding_batch_size
            vecs = model.encode(texts, batch_size=batch_size, show_progress_bar=show_progress)
            if isinstance(vecs, np.ndarray) and vecs.ndim == 1:
                vecs = [vecs]
            return [
                EmbeddingResult(dense_vector=v.tolist(), sparse_indices=[0], sparse_values=[0.0])
                for v in vecs
            ]
    except Exception as e:
        logger.error(f"Embedding failed: {e}")
        return []


def embed_query(query: str) -> EmbeddingResult:
    results = embed_texts([query], show_progress=False)
    if results:
        return results[0]
    return EmbeddingResult(dense_vector=[], sparse_indices=[], sparse_values=[])


def stream_embed_batches(
    texts: List[str],
    batch_size: Optional[int] = None,
    show_progress: bool = False,
) -> Iterator[Tuple[List[str], List[EmbeddingResult]]]:
    """
    Yield batches of embeddings for large text lists. Reduces memory use and
    allows continuous GPU utilization without loading all vectors in memory.
    """
    batch_size = batch_size or settings.embedding_batch_size
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        if not batch:
            continue
        results = embed_texts(batch, show_progress=show_progress)
        yield batch, results


def has_sparse() -> bool:
    """True if the current model provides real sparse vectors (FlagEmbedding)."""
    get_model()
    return not _using_fallback
