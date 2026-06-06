"""app/ingestion/token_chunker.py — Token-aware chunking with BGE-M3 tokenizer.

Uses token-based chunk size and overlap, with best-effort sentence-boundary
splits to avoid mid-sentence cuts. Produces child chunks only; parent grouping
can be applied by the caller.
"""
from __future__ import annotations
import re
import uuid
from typing import Optional

from loguru import logger

from app.core.config import settings

_tokenizer = None


def _get_tokenizer():
    """Lazy-load and cache BGE-M3 tokenizer (avoids ~10–15s reload per doc)."""
    global _tokenizer
    if _tokenizer is not None:
        return _tokenizer
    try:
        from transformers import AutoTokenizer
        _tokenizer = AutoTokenizer.from_pretrained(settings.embedding_model)
        return _tokenizer
    except Exception as e:
        logger.warning(f"BGE tokenizer not available ({e}), using word-based fallback")
        return None


def _split_into_sentences(text: str) -> list[str]:
    """Split text into sentences for boundary-aware chunking."""
    # Split on sentence-ending punctuation followed by space or newline
    parts = re.split(r'(?<=[.!?])\s+|\n+', text)
    return [p.strip() for p in parts if p.strip()]


def _word_fallback_chunk(
    text: str,
    chunk_tokens: int,
    overlap_tokens: int,
) -> list[str]:
    """Fallback when tokenizer unavailable: approximate by words (~1.3 tokens/word)."""
    words = text.split()
    approx_tokens_per_word = 1.3
    chunk_words = max(1, int(chunk_tokens / approx_tokens_per_word))
    overlap_words = max(0, int(overlap_tokens / approx_tokens_per_word))
    out = []
    start = 0
    while start < len(words):
        end = min(start + chunk_words, len(words))
        out.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start = end - overlap_words
    return out


def token_aware_split(
    text: str,
    chunk_size: Optional[int] = None,
    overlap: Optional[int] = None,
    try_sentence_boundaries: bool = True,
) -> list[str]:
    """
    Split text into chunks by token count with overlap.
    Prefers splitting at sentence boundaries when possible.
    """
    chunk_size = chunk_size or settings.token_chunk_size
    overlap = overlap or settings.token_chunk_overlap
    tokenizer = _get_tokenizer()

    if not text or not text.strip():
        return []

    if tokenizer is None:
        return _word_fallback_chunk(text, chunk_size, overlap)

    if try_sentence_boundaries:
        sentences = _split_into_sentences(text)
        if len(sentences) <= 1:
            # Single block; chunk by tokens
            pass
        else:
            # Build chunks from sentences without splitting mid-sentence
            chunks = []
            current = []
            current_tokens = 0
            for sent in sentences:
                sent_tokens = tokenizer.encode(sent, add_special_tokens=False)
                n = len(sent_tokens)
                if current_tokens + n > chunk_size and current:
                    chunk_text = " ".join(current)
                    chunks.append(chunk_text)
                    # Start new chunk with overlap: keep last sentences that fit in overlap
                    overlap_remaining = overlap
                    new_current = []
                    new_tokens = 0
                    for s in reversed(current):
                        t = tokenizer.encode(s, add_special_tokens=False)
                        if new_tokens + len(t) <= overlap_remaining:
                            new_current.insert(0, s)
                            new_tokens += len(t)
                        else:
                            break
                    current = new_current
                    current_tokens = new_tokens
                current.append(sent)
                current_tokens += n
            if current:
                chunks.append(" ".join(current))
            return [c for c in chunks if len(c.strip()) > 50]

    # Token-based chunking without sentence awareness
    tokens = tokenizer.encode(text, add_special_tokens=False)
    chunks = []
    start = 0
    while start < len(tokens):
        end = min(start + chunk_size, len(tokens))
        chunk_tokens = tokens[start:end]
        chunk_text = tokenizer.decode(chunk_tokens, skip_special_tokens=True)
        if chunk_text.strip():
            chunks.append(chunk_text.strip())
        start = end - overlap
        if start >= len(tokens):
            break
    return chunks


def chunk_pages_token_aware(
    pages: list[dict],
    exam: str,
    subject: str,
    chapter: str = "",
    year: Optional[int] = None,
    doc_id: str = "",
    doc_name: str = "",
) -> tuple[list[dict], list[dict]]:
    """
    Chunk parsed pages using token-aware splitting.
    Returns (child_chunks, parent_chunks) with same schema as chunker.chunk_pages.
    """
    all_text = "\n\n".join(
        f"[Page {p['page']}]\n{p['content']}" for p in pages
    )
    child_texts = token_aware_split(all_text, try_sentence_boundaries=True)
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
        f"Token-aware chunking | {len(child_chunks)} children | "
        f"{len(parent_chunks)} parents | chapter={chapter}"
    )
    return child_chunks, parent_chunks


def _extract_topic(text: str) -> str:
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped and len(stripped) < 100:
            return stripped[:80]
    return ""


def _estimate_pages(text: str, pages: list[dict]) -> tuple[int, int]:
    import re
    nums = re.findall(r"\[Page (\d+)\]", text)
    if nums:
        ns = [int(n) for n in nums]
        return min(ns), max(ns)
    return 0, 0


def deduplicate_chunks_by_hash(chunks: list[dict]) -> list[dict]:
    """
    Deduplicate chunks by SHA256 of content. Keeps first occurrence.
    Use before embedding to avoid repeated work for identical sections.
    """
    import hashlib
    seen = set()
    out = []
    for c in chunks:
        h = hashlib.sha256(c["content"].strip().encode("utf-8")).hexdigest()
        if h in seen:
            continue
        seen.add(h)
        out.append(c)
    if len(out) < len(chunks):
        logger.info(f"Chunk deduplication: {len(chunks)} -> {len(out)} (dropped {len(chunks) - len(out)} duplicates)")
    return out
