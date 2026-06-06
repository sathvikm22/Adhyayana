"""app/rag/query_rewriting.py — Normalize/rewrite query before cache lookup and retrieval."""
from __future__ import annotations
import re
from typing import Optional

from loguru import logger

from app.core.config import settings


def rewrite_query(query: str, use_llm: bool = False) -> str:
    """
    Rewrite query for better cache hits and retrieval: normalize, collapse whitespace,
    optional LLM expansion. Default is lightweight (no LLM).
    """
    if not query or not query.strip():
        return query
    q = query.strip()
    # Normalize: lowercase for cache key consistency, collapse spaces
    q = " ".join(q.split()).lower()
    # Remove trailing punctuation for cache key
    q = re.sub(r"[.?!,;:]+$", "", q).strip()
    if not getattr(settings, "use_query_rewriting", True):
        return q
    if use_llm and getattr(settings, "openai_api_key", ""):
        try:
            from langchain_core.prompts import ChatPromptTemplate
            from langchain_core.output_parsers import StrOutputParser
            from app.rag.basic_rag import get_llm
            prompt = ChatPromptTemplate.from_messages([
                ("system", "Rewrite the following search query to be clear and concise for document retrieval. Output only the rewritten query, no explanation."),
                ("human", "{query}"),
            ])
            rewritten = (prompt | get_llm() | StrOutputParser()).invoke({"query": q})
            if rewritten and rewritten.strip():
                return " ".join(rewritten.strip().split()).lower()
        except Exception as e:
            logger.debug("Query rewrite LLM failed: {}", str(e))
    return q
