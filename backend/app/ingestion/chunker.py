"""app/ingestion/chunker.py — Semantic + hierarchical chunking"""
from __future__ import annotations
import uuid
from typing import Optional

from loguru import logger

from app.core.config import settings


def chunk_pages_fast(
    pages: list[dict],
    exam: str,
    subject: str,
    chapter: str = "",
    year: Optional[int] = None,
    doc_id: str = "",
    doc_name: str = "",
) -> tuple[list[dict], list[dict]]:
    """
    Fast chunking using only RecursiveCharacterTextSplitter (no tokenizer, no API).
    Use for small/medium docs so 30-page PDFs chunk in < 1s instead of ~20s.
    Same (child_chunks, parent_chunks) schema as chunk_pages / chunk_pages_token_aware.
    """
    from langchain.text_splitter import RecursiveCharacterTextSplitter

    all_text = "\n\n".join(f"[Page {p['page']}]\n{p['content']}" for p in pages)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.child_chunk_size * 4,
        chunk_overlap=200,
    )
    child_texts = splitter.split_text(all_text)
    child_texts = [t for t in child_texts if len(t.strip()) > 100]

    CHILDREN_PER_PARENT = 4
    parent_chunks = []
    child_chunks = []
    for parent_idx in range(0, len(child_texts), CHILDREN_PER_PARENT):
        parent_id = str(uuid.uuid4())
        children = child_texts[parent_idx : parent_idx + CHILDREN_PER_PARENT]
        parent_text = "\n\n".join(children)
        page_start, page_end = _estimate_pages(parent_text, pages)
        parent_chunks.append({
            "id": parent_id,
            "content": parent_text,
            "exam": exam,
            "subject": subject,
            "chapter": chapter,
            "topic": _extract_topic(parent_text),
            "page_start": page_start,
            "page_end": page_end,
            "doc_id": doc_id,
            "doc_name": doc_name,
            "year": year or 0,
            "chunk_type": "parent",
            "parent_id": None,
            "token_count": len(parent_text.split()),
        })
        for child_text in children:
            p_start, p_end = _estimate_pages(child_text, pages)
            child_chunks.append({
                "id": str(uuid.uuid4()),
                "content": child_text,
                "exam": exam,
                "subject": subject,
                "chapter": chapter,
                "topic": _extract_topic(child_text),
                "page_start": p_start,
                "page_end": p_end,
                "doc_id": doc_id,
                "doc_name": doc_name,
                "year": year or 0,
                "chunk_type": "child",
                "parent_id": parent_id,
                "token_count": len(child_text.split()),
            })
    logger.info(
        f"Fast chunking | {len(child_chunks)} children | {len(parent_chunks)} parents | chapter={chapter}"
    )
    return child_chunks, parent_chunks


def chunk_pages(
    pages:   list[dict],
    exam:    str,
    subject: str,
    chapter: str = "",
    year:    Optional[int] = None,
    doc_id:  str = "",
    doc_name: str = "",
) -> tuple[list[dict], list[dict]]:
    """
    Chunk pages into child + parent chunks.
    Uses SemanticChunker for boundary detection.

    Returns: (child_chunks, parent_chunks)
    Each chunk: {content, exam, subject, chapter, topic, page_start, page_end,
                 doc_id, doc_name, year, chunk_type, parent_id}
    """
    from langchain_experimental.text_splitter import SemanticChunker
    from langchain_openai import OpenAIEmbeddings
    from langchain.text_splitter import RecursiveCharacterTextSplitter

    all_text = "\n\n".join(
        f"[Page {p['page']}]\n{p['content']}" for p in pages
    )

    # Try SemanticChunker (splits at semantic boundaries)
    try:
        embedder = OpenAIEmbeddings(
            model="text-embedding-3-small",
            openai_api_key=settings.openai_api_key,
        )
        splitter = SemanticChunker(embedder, breakpoint_threshold_type="percentile")
        child_docs = splitter.create_documents([all_text])
        child_texts = [d.page_content for d in child_docs
                       if len(d.page_content.strip()) > 100]
    except Exception as e:
        logger.warning(f"SemanticChunker failed ({e}), using recursive splitter")
        splitter   = RecursiveCharacterTextSplitter(
            chunk_size=settings.child_chunk_size * 4,
            chunk_overlap=200,
        )
        child_texts = splitter.split_text(all_text)
        child_texts = [t for t in child_texts if len(t.strip()) > 100]

    # Build parent chunks (2048 token groups of child chunks)
    CHILDREN_PER_PARENT = 4
    parent_chunks = []
    child_chunks  = []

    for parent_idx in range(0, len(child_texts), CHILDREN_PER_PARENT):
        parent_id   = str(uuid.uuid4())
        children    = child_texts[parent_idx : parent_idx + CHILDREN_PER_PARENT]
        parent_text = "\n\n".join(children)

        # Estimate page range from content markers
        page_start, page_end = _estimate_pages(parent_text, pages)

        parent_chunks.append({
            "id":          parent_id,
            "content":     parent_text,
            "exam":        exam,
            "subject":     subject,
            "chapter":     chapter,
            "topic":       _extract_topic(parent_text),
            "page_start":  page_start,
            "page_end":    page_end,
            "doc_id":      doc_id,
            "doc_name":    doc_name,
            "year":        year or 0,
            "chunk_type":  "parent",
            "parent_id":   None,
            "token_count": len(parent_text.split()),
        })

        for child_text in children:
            p_start, p_end = _estimate_pages(child_text, pages)
            child_chunks.append({
                "id":          str(uuid.uuid4()),
                "content":     child_text,
                "exam":        exam,
                "subject":     subject,
                "chapter":     chapter,
                "topic":       _extract_topic(child_text),
                "page_start":  p_start,
                "page_end":    p_end,
                "doc_id":      doc_id,
                "doc_name":    doc_name,
                "year":        year or 0,
                "chunk_type":  "child",
                "parent_id":   parent_id,
                "token_count": len(child_text.split()),
            })

    logger.info(
        f"Chunking complete | {len(child_chunks)} children | "
        f"{len(parent_chunks)} parents | chapter={chapter}"
    )
    return child_chunks, parent_chunks


def _extract_topic(text: str) -> str:
    """Heuristic: use first non-empty line as topic."""
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped and len(stripped) < 100:
            return stripped[:80]
    return ""


def _estimate_pages(text: str, pages: list[dict]) -> tuple[int, int]:
    """Estimate page range by looking for [Page N] markers."""
    import re
    nums = re.findall(r"\[Page (\d+)\]", text)
    if nums:
        ns = [int(n) for n in nums]
        return min(ns), max(ns)
    return 0, 0
