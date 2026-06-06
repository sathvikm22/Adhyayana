"""app/rag/adaptive_retrieval.py — Tiered retrieval: Redis cache → BM25 (keyword) → hybrid KNN + rerank."""
from __future__ import annotations
from typing import List, Optional

from loguru import logger
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue, MatchAny

from app.core.config import settings
from app.ingestion.embedder import embed_query as embed_query_bge
from app.ingestion.gemini_embedder import embed_query_gemini
from app.ingestion.indexer import get_qdrant_client

from app.rag.basic_rag import RetrievedChunk
from app.rag.reranker import rerank


def _search_collection(
    client: QdrantClient,
    collection: str,
    query_vector: List[float],
    exam: Optional[str],
    subject: Optional[str],
    chapter: Optional[str],
    top_k: int,
    candidate_chunk_ids: Optional[List[str]] = None,
) -> List[tuple[RetrievedChunk, float]]:
    """Search one collection; optionally filter by candidate_chunk_ids (from BM25) so vector runs on subset."""
    must = []
    if exam:
        must.append(FieldCondition(key="exam", match=MatchValue(value=exam)))
    if subject:
        must.append(FieldCondition(key="subject", match=MatchValue(value=subject)))
    if chapter:
        must.append(FieldCondition(key="chapter", match=MatchValue(value=chapter)))
    if candidate_chunk_ids:
        must.append(FieldCondition(key="id", match=MatchAny(any=candidate_chunk_ids)))
    qfilter = Filter(must=must) if must else None
    try:
        results = client.search(
            collection_name=collection,
            query_vector=("dense", query_vector),
            query_filter=qfilter,
            limit=top_k,
            with_payload=True,
        )
        return [
            (
                RetrievedChunk(
                    chunk_id=str(r.payload.get("id", r.id)),
                    content=r.payload.get("content", ""),
                    score=r.score or 0.0,
                    chapter=r.payload.get("chapter", ""),
                    topic=r.payload.get("topic", ""),
                    page_start=r.payload.get("page_start", 0),
                    page_end=r.payload.get("page_end", 0),
                    doc_name=r.payload.get("doc_name", ""),
                    exam=r.payload.get("exam", ""),
                    subject=r.payload.get("subject", ""),
                ),
                r.score or 0.0,
            )
            for r in results
        ]
    except Exception as e:
        logger.warning("Search {} failed: {}", collection, str(e))
        return []


def _adaptive_top_k(query_type: Optional[str]) -> int:
    """Larger K for multi_hop/conceptual so we don't miss relevant context."""
    if not query_type:
        return 10
    q = query_type.lower()
    if "multi_hop" in q or "conceptual" in q or "reasoning" in q:
        return getattr(settings, "adaptive_k_multi_hop", 16)
    return 10


def hybrid_retrieve(
    query: str,
    exam: Optional[str] = None,
    subject: Optional[str] = None,
    chapter: Optional[str] = None,
    top_k_per_collection: int = 10,
    rerank_top_n: int = 5,
    client: Optional[QdrantClient] = None,
    query_type: Optional[str] = None,
) -> List[RetrievedChunk]:
    """
    Tiered retrieval: Query rewriting → Redis (exact then semantic) → BM25 → hybrid KNN (adaptive K) → rerank → cache.
    """
    from app.rag.query_rewriting import rewrite_query
    from app.rag.retrieval_cache import get_cached_chunks, get_cached_chunks_semantic, set_cached_chunks

    # Query rewriting for consistent cache keys and better retrieval
    rewritten = rewrite_query(query) if getattr(settings, "use_query_rewriting", True) else query.strip().lower()
    if not rewritten:
        rewritten = query.strip()

    # Tier 3: exact cache
    cached = get_cached_chunks(rewritten, exam=exam, subject=subject)
    if cached is not None:
        return cached

    if client is None:
        client = get_qdrant_client()

    # Adaptive K: more chunks for multi_hop/conceptual
    effective_k = _adaptive_top_k(query_type) if query_type else top_k_per_collection
    if effective_k != top_k_per_collection:
        top_k_per_collection = effective_k

    # Semantic cache: compute embedding once (used for semantic lookup + vector search)
    query_embedding_bge: Optional[List[float]] = None
    if getattr(settings, "use_semantic_cache", True):
        try:
            bge_emb = embed_query_bge(rewritten)
            if bge_emb and getattr(bge_emb, "dense_vector", None):
                query_embedding_bge = bge_emb.dense_vector
                cached_sem = get_cached_chunks_semantic(query_embedding_bge, exam=exam, subject=subject)
                if cached_sem is not None:
                    return cached_sem
        except Exception as e:
            logger.debug("Semantic cache lookup skipped: {}", str(e))

    # BM25/keyword first pass → restrict vector search to relevant subset
    candidate_chunk_ids: Optional[List[str]] = None
    if getattr(settings, "use_bm25_first", True):
        try:
            from app.rag.bm25_retrieval import keyword_search_chunk_ids
            candidate_chunk_ids = keyword_search_chunk_ids(
                rewritten, exam=exam, subject=subject,
                limit=getattr(settings, "bm25_candidate_limit", 50),
            )
            if not candidate_chunk_ids:
                candidate_chunk_ids = None
        except Exception as e:
            logger.debug("BM25 first pass skipped: {}", str(e))

    # Reuse BGE embedding if we have it from semantic cache path
    if query_embedding_bge is None:
        try:
            bge_emb = embed_query_bge(rewritten)
            if bge_emb and getattr(bge_emb, "dense_vector", None):
                query_embedding_bge = bge_emb.dense_vector
        except Exception:
            pass

    small_coll = getattr(settings, "qdrant_collection_small_docs", "exam_chunks_small")
    large_coll = getattr(settings, "qdrant_collection_large_docs", "exam_chunks_large")

    candidates: List[tuple[RetrievedChunk, float]] = []
    seen_ids: set[str] = set()

    # Gemini → small_docs (optionally filtered by candidate_chunk_ids)
    if settings.gemini_api_key and settings.gemini_api_key.strip():
        try:
            gemini_vec = embed_query_gemini(rewritten)
            if gemini_vec:
                hits = _search_collection(
                    client, small_coll, gemini_vec, exam, subject, chapter, top_k_per_collection,
                    candidate_chunk_ids=candidate_chunk_ids,
                )
                for c, s in hits:
                    if c.chunk_id not in seen_ids:
                        seen_ids.add(c.chunk_id)
                        candidates.append((c, s))
        except Exception as e:
            logger.warning("Gemini/small_docs retrieval failed: {}", str(e))

    # BGE-M3 → large_docs (optionally filtered by candidate_chunk_ids)
    try:
        if not query_embedding_bge:
            bge_emb = embed_query_bge(rewritten)
            query_embedding_bge = bge_emb.dense_vector if bge_emb else None
        if query_embedding_bge:
            hits = _search_collection(
                client, large_coll, query_embedding_bge, exam, subject, chapter, top_k_per_collection,
                candidate_chunk_ids=candidate_chunk_ids,
            )
            for c, s in hits:
                if c.chunk_id not in seen_ids:
                    seen_ids.add(c.chunk_id)
                    candidates.append((c, s))
    except Exception as e:
        logger.warning("BGE-M3/large_docs retrieval failed: {}", str(e))

    # If BM25 filter was used but no candidates (e.g. old points lack payload.id), retry without filter
    if not candidates and candidate_chunk_ids:
        logger.debug("No hits with BM25 filter; retrying without filter")
        candidate_chunk_ids = None
        if settings.gemini_api_key and settings.gemini_api_key.strip():
            try:
                gemini_vec = embed_query_gemini(rewritten)
                if gemini_vec:
                    for c, s in _search_collection(
                        client, small_coll, gemini_vec, exam, subject, chapter, top_k_per_collection,
                    ):
                        if c.chunk_id not in seen_ids:
                            seen_ids.add(c.chunk_id)
                            candidates.append((c, s))
            except Exception:
                pass
        try:
            bge_vec = query_embedding_bge
            if not bge_vec:
                bge_emb = embed_query_bge(rewritten)
                bge_vec = bge_emb.dense_vector if bge_emb else None
            if bge_vec:
                for c, s in _search_collection(
                    client, large_coll, bge_vec, exam, subject, chapter, top_k_per_collection,
                ):
                    if c.chunk_id not in seen_ids:
                        seen_ids.add(c.chunk_id)
                        candidates.append((c, s))
        except Exception:
            pass

    if not candidates:
        return []

    # Rerank (passages truncated in reranker to avoid buffer errors), then cache and return
    chunks = [c for c, _ in candidates]
    passages = [c.content for c in chunks]
    reranked = rerank(rewritten, passages, top_n=rerank_top_n)
    out = [chunks[i] for i, _ in reranked]
    set_cached_chunks(rewritten, out, exam=exam, subject=subject, query_embedding=query_embedding_bge)
    return out
