"""app/rag/retrieval_cache.py — Tier 3: exact + semantic cache for hottest queries (fast path)."""
from __future__ import annotations
import hashlib
import json
from typing import List, Optional

from loguru import logger

from app.core.config import settings
from app.rag.basic_rag import RetrievedChunk

_PREFIX = "examai:retrieval:"
_redis: Optional[object] = None


def _get_redis():
    global _redis
    if _redis is not None:
        return _redis
    if not getattr(settings, "use_retrieval_cache", True):
        return None
    try:
        import redis
        url = getattr(settings, "redis_url", "redis://localhost:6379/0")
        _redis = redis.from_url(url, decode_responses=True)
        _redis.ping()
        return _redis
    except Exception as e:
        logger.warning("Redis retrieval cache unavailable: {}", str(e))
        return None


def _cache_key(query: str, exam: Optional[str], subject: Optional[str]) -> str:
    raw = f"{query.strip().lower()}|{exam or ''}|{subject or ''}"
    h = hashlib.sha256(raw.encode()).hexdigest()[:32]
    return f"{_PREFIX}{h}"


def _chunk_to_dict(c: RetrievedChunk) -> dict:
    return {
        "chunk_id": c.chunk_id,
        "content": c.content,
        "score": c.score,
        "chapter": c.chapter,
        "topic": c.topic,
        "page_start": c.page_start,
        "page_end": c.page_end,
        "doc_name": c.doc_name,
        "exam": c.exam,
        "subject": c.subject,
    }


def _dict_to_chunk(d: dict) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=d.get("chunk_id", ""),
        content=d.get("content", ""),
        score=float(d.get("score", 0)),
        chapter=d.get("chapter", ""),
        topic=d.get("topic", ""),
        page_start=int(d.get("page_start", 0)),
        page_end=int(d.get("page_end", 0)),
        doc_name=d.get("doc_name", ""),
        exam=d.get("exam", ""),
        subject=d.get("subject", ""),
    )


def get_cached_chunks(
    query: str,
    exam: Optional[str] = None,
    subject: Optional[str] = None,
) -> Optional[List[RetrievedChunk]]:
    """Return cached chunks if present and cache is enabled."""
    if not getattr(settings, "use_retrieval_cache", True):
        return None
    r = _get_redis()
    if not r:
        return None
    try:
        key = _cache_key(query, exam, subject)
        data = r.get(key)
        if not data:
            return None
        obj = json.loads(data)
        items = obj.get("chunks", obj) if isinstance(obj, dict) else obj
        chunks = [_dict_to_chunk(d) for d in items]
        logger.debug("Retrieval cache hit: {} chunks", len(chunks))
        return chunks
    except Exception as e:
        logger.debug("Retrieval cache get failed: {}", str(e))
        return None


def set_cached_chunks(
    query: str,
    chunks: List[RetrievedChunk],
    exam: Optional[str] = None,
    subject: Optional[str] = None,
    query_embedding: Optional[List[float]] = None,
) -> None:
    """Store chunks in Redis; optional query_embedding for semantic cache lookup."""
    if not getattr(settings, "use_retrieval_cache", True) or not chunks:
        return
    r = _get_redis()
    if not r:
        return
    try:
        key = _cache_key(query, exam, subject)
        ttl = getattr(settings, "retrieval_cache_ttl", 3600)
        payload = {"chunks": [_chunk_to_dict(c) for c in chunks]}
        if query_embedding is not None and getattr(settings, "use_semantic_cache", True):
            payload["embedding"] = query_embedding
        data = json.dumps(payload)
        r.setex(key, ttl, data)
    except Exception as e:
        logger.debug("Retrieval cache set failed: {}", str(e))


def get_cached_chunks_semantic(
    query_embedding: List[float],
    exam: Optional[str] = None,
    subject: Optional[str] = None,
) -> Optional[List[RetrievedChunk]]:
    """
    Semantic cache: scan cache entries and return chunks from closest matching query if similarity > threshold.
    Uses cosine similarity over stored embeddings; scan limited to semantic_cache_max_scan keys.
    """
    if not getattr(settings, "use_semantic_cache", True) or not query_embedding:
        return None
    r = _get_redis()
    if not r:
        return None
    try:
        max_scan = getattr(settings, "semantic_cache_max_scan", 200)
        threshold = getattr(settings, "semantic_cache_similarity_threshold", 0.92)
        keys = []
        for key in r.scan_iter(match=f"{_PREFIX}*", count=100):
            keys.append(key)
            if len(keys) >= max_scan:
                break
        if not keys:
            return None
        best_score = -1.0
        best_chunks: Optional[List[dict]] = None
        for key in keys:
            data = r.get(key)
            if not data:
                continue
            try:
                obj = json.loads(data)
                emb = obj.get("embedding")
                if not emb or len(emb) != len(query_embedding):
                    continue
                # cosine similarity
                import math
                a, b = query_embedding, emb
                dot = sum(x * y for x, y in zip(a, b))
                na = math.sqrt(sum(x * x for x in a)) or 1e-9
                nb = math.sqrt(sum(x * x for x in b)) or 1e-9
                sim = dot / (na * nb)
                if sim > best_score and sim >= threshold:
                    best_score = sim
                    best_chunks = obj.get("chunks", [])
            except (json.JSONDecodeError, TypeError):
                continue
        if best_chunks is not None:
            chunks = [_dict_to_chunk(d) for d in best_chunks]
            logger.debug("Semantic cache hit (sim={:.3f}): {} chunks", best_score, len(chunks))
            return chunks
    except Exception as e:
        logger.debug("Semantic cache get failed: {}", str(e))
    return None
