"""app/rag/bm25_retrieval.py — Keyword/BM25-style first pass via PostgreSQL full-text search."""
from __future__ import annotations
from typing import List, Optional

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine

from app.core.config import settings


def _get_session():
    """Sync session for FTS (same pattern as Celery)."""
    engine = create_engine(settings.database_url_sync)
    Session = sessionmaker(bind=engine)
    return Session()


def keyword_search_chunk_ids(
    query: str,
    exam: Optional[str] = None,
    subject: Optional[str] = None,
    limit: int = 50,
) -> List[str]:
    """
    PostgreSQL full-text search on chunks.content. Returns list of chunk UUIDs
    to use as filter for vector search (so embeddings run on relevant subset only).
    Requires: CREATE INDEX IF NOT EXISTS idx_chunks_content_fts ON chunks USING GIN(to_tsvector('english', content));
    """
    if not query or not query.strip():
        return []
    limit = min(limit, getattr(settings, "bm25_candidate_limit", 50))
    try:
        db = _get_session()
        try:
            # Build SQL dynamically to avoid driver-specific casting issues (:exam::text, etc.).
            base_sql = """
                SELECT id FROM chunks
                WHERE to_tsvector('english', content) @@ plainto_tsquery('english', :q)
            """
            params: dict = {"q": query.strip(), "lim": limit}

            if exam:
                base_sql += " AND exam = :exam"
                params["exam"] = exam

            if subject:
                base_sql += " AND subject = :sub"
                params["sub"] = subject

            base_sql += """
                ORDER BY ts_rank(to_tsvector('english', content), plainto_tsquery('english', :q)) DESC
                LIMIT :lim
            """

            sql = text(base_sql)
            result = db.execute(sql, params)
            rows = result.fetchall()
            ids = [str(r[0]) for r in rows]
            if ids:
                logger.debug("BM25/FTS candidate chunk ids: {}", len(ids))
            return ids
        finally:
            db.close()
    except Exception as e:
        # FTS index may not exist yet
        logger.debug("Keyword search (PG FTS) failed: {}", str(e))
        return []
