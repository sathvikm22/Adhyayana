"""app/rag/hybrid_rag.py — RAG #2: Hybrid RAG (Dense + Sparse RRF)"""
from __future__ import annotations
from typing import Optional
from loguru import logger
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, MatchValue,
    SparseVector, Prefetch, FusionQuery, Fusion,
)
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from app.core.config import settings
from app.ingestion.embedder import embed_query, has_sparse
from app.ingestion.indexer import get_qdrant_client
from app.rag.basic_rag import (
    RetrievedChunk, RAGResult, expand_to_parent,
    _format_context, EXAM_RAG_PROMPT, get_llm,
)


def hybrid_retrieve(
    query: str, exam: Optional[str] = None,
    subject: Optional[str] = None, chapter: Optional[str] = None,
    top_k: int = 10, client: Optional[QdrantClient] = None,
    query_type: Optional[str] = None,
    use_adaptive: Optional[bool] = None,
) -> list[RetrievedChunk]:
    # use_adaptive=False: lightweight path (no query rewrite, BM25, Gemini, rerank) — use for quiz to avoid hangs
    if use_adaptive is None:
        use_adaptive = getattr(settings, "use_adaptive_retrieval", True)
    if use_adaptive:
        try:
            from app.rag.adaptive_retrieval import hybrid_retrieve as adaptive_retrieve
            return adaptive_retrieve(
                query, exam=exam, subject=subject, chapter=chapter,
                top_k_per_collection=top_k,
                rerank_top_n=min(top_k, getattr(settings, "reranker_top_n", 5)),
                client=client,
                query_type=query_type,
            )
        except Exception as e:
            logger.warning("Adaptive retrieval failed, falling back to legacy: {}", str(e))
    if client is None:
        client = get_qdrant_client()
    emb = embed_query(query)
    if not emb.dense_vector:
        return []
    must = []
    if exam:    must.append(FieldCondition(key="exam",    match=MatchValue(value=exam)))
    if subject: must.append(FieldCondition(key="subject", match=MatchValue(value=subject)))
    if chapter: must.append(FieldCondition(key="chapter", match=MatchValue(value=chapter)))
    qfilter = Filter(must=must) if must else None
    if has_sparse() and emb.sparse_indices and not (len(emb.sparse_indices) == 1 and emb.sparse_indices[0] == 0):
        sparse_vec = SparseVector(indices=emb.sparse_indices, values=emb.sparse_values)
        results = client.query_points(
            collection_name=settings.qdrant_collection_chunks,
            prefetch=[
                Prefetch(query=emb.dense_vector, using="dense",  limit=top_k, filter=qfilter),
                Prefetch(query=sparse_vec,        using="sparse", limit=top_k, filter=qfilter),
            ],
            query=FusionQuery(fusion=Fusion.RRF),
            limit=top_k, with_payload=True,
        )
    else:
        # Dense-only (e.g. sentence-transformers fallback)
        search_results = client.search(
            collection_name=settings.qdrant_collection_chunks,
            query_vector=("dense", emb.dense_vector),
            query_filter=qfilter,
            limit=top_k,
            with_payload=True,
        )
        results = type("Result", (), {"points": search_results})()
    chunks = []
    for r in results.points:
        p = r.payload or {}
        chunks.append(RetrievedChunk(
            chunk_id=str(r.id), content=p.get("content",""), score=r.score,
            chapter=p.get("chapter",""), topic=p.get("topic",""),
            page_start=p.get("page_start",0), page_end=p.get("page_end",0),
            doc_name=p.get("doc_name",""), exam=p.get("exam",""), subject=p.get("subject",""),
        ))
    return chunks


def _is_rate_limit_error(e: Exception) -> bool:
    msg = str(e).lower()
    return "429" in msg or "rate limit" in msg or "rate_limit" in msg or "tokens per day" in msg


def _fallback_answer_from_context(context: str, question: str) -> str:
    """When LLM fails (e.g. 429), return a structured answer from context so user still sees content."""
    if not context or not context.strip():
        return "Relevant content was found but the answer service is temporarily limited. Please try again in a few minutes."
    return (
        "**Relevant excerpts from your materials:**\n\n"
        + context.strip()
        + "\n\n*Answer generation was limited; you can ask a follow-up for more detail.*"
    )


def hybrid_rag(question: str, exam: str = "NEET",
               subject: Optional[str] = None, top_k: int = 10,
               query_type: Optional[str] = None) -> RAGResult:
    client = get_qdrant_client()
    chunks = hybrid_retrieve(question, exam=exam, subject=subject, top_k=top_k, client=client, query_type=query_type)
    if not chunks:
        return RAGResult(question=question, answer="No relevant content found.",
                         sources=[], rag_strategy="hybrid_rag")
    chunks = expand_to_parent(chunks, client, top_n=3)[:5]
    context = _format_context(chunks)
    llm = get_llm()
    chain = ({"context": lambda _: context, "question": RunnablePassthrough(),
              "exam": lambda _: exam, "subject": lambda _: subject or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    try:
        answer = chain.invoke(question)
        return RAGResult(question=question, answer=answer, sources=chunks, rag_strategy="hybrid_rag")
    except Exception as e:
        if chunks:
            fallback = _fallback_answer_from_context(context, question)
            return RAGResult(
                question=question, answer=fallback, sources=chunks, rag_strategy="hybrid_rag",
                extra={"llm_failed": True, "error": str(e)[:200]}
            )
        raise


async def hybrid_rag_stream(question: str, exam: str = "NEET", subject: Optional[str] = None):
    client = get_qdrant_client()
    chunks = hybrid_retrieve(question, exam=exam, subject=subject, top_k=8, client=client)
    if not chunks:
        yield "No relevant content found."
        return
    chunks = expand_to_parent(chunks, client, top_n=3)
    context = _format_context(chunks[:5])
    llm = get_llm()
    messages = EXAM_RAG_PROMPT.format_messages(
        context=context, question=question, exam=exam, subject=subject or "General")
    async for chunk in llm.astream(messages):
        if chunk.content:
            yield chunk.content
