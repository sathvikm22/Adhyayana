"""app/rag/fusion_rag.py — RAG #9: Multi-Query RAG Fusion with RRF"""
from __future__ import annotations
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from loguru import logger
from app.rag.basic_rag import (
    RetrievedChunk, RAGResult, expand_to_parent, _format_context, EXAM_RAG_PROMPT, get_llm, get_hyde_llm,
)
from app.rag.hybrid_rag import hybrid_retrieve
from app.ingestion.indexer import get_qdrant_client

REWRITE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Generate {n} different phrasings of this query for document retrieval. Output ONLY the queries, one per line, no numbering."),
    ("human", "Original: {question}\nExam: {exam}"),
])

def rewrite_query(question: str, exam: str = "NEET", n: int = 3) -> list[str]:
    llm  = get_hyde_llm()
    raw  = (REWRITE_PROMPT | llm | StrOutputParser()).invoke({"question": question, "exam": exam, "n": n})
    variants = [l.strip() for l in raw.strip().split("\n") if l.strip()]
    return ([question] + variants[:n-1])[:n]

def rrf(result_sets: list[list[RetrievedChunk]], k: int = 60) -> list[RetrievedChunk]:
    scores: dict[str, float] = {}
    chunks: dict[str, RetrievedChunk] = {}
    for rs in result_sets:
        for rank, c in enumerate(rs, 1):
            rrf_score = 1.0 / (k + rank)
            if c.chunk_id in scores:
                scores[c.chunk_id] += rrf_score
            else:
                scores[c.chunk_id] = rrf_score
                chunks[c.chunk_id] = c
    for cid in scores:
        chunks[cid].score = round(scores[cid], 4)
    return sorted(chunks.values(), key=lambda c: c.score, reverse=True)

def fusion_retrieve(
    question: str,
    exam: Optional[str] = None,
    subject: Optional[str] = None,
    chapter: Optional[str] = None,
    n_queries: int = 3,
    top_k: int = 8,
) -> list[RetrievedChunk]:
    """
    Synchronous multi-query fusion retrieval.
    Avoids asyncio.run inside existing event loops by running sequential hybrid_retrieve calls.
    """
    queries = rewrite_query(question, exam=exam or "NEET", n=n_queries)
    result_sets = [
        hybrid_retrieve(q, exam=exam, subject=subject, chapter=chapter, top_k=top_k)
        for q in queries
    ]
    return rrf(result_sets)

def fusion_rag(question: str, exam: str = "NEET",
               subject: Optional[str] = None, n_queries: int = 3) -> RAGResult:
    client = get_qdrant_client()
    chunks = fusion_retrieve(question, exam=exam, subject=subject, n_queries=n_queries)
    if not chunks:
        return RAGResult(question=question, answer="No relevant content found.",
                         sources=[], rag_strategy="fusion_rag")
    chunks = expand_to_parent(chunks, client, top_n=3)[:6]
    context = _format_context(chunks)
    llm = get_llm()
    chain = ({"context": lambda _: context, "question": RunnablePassthrough(),
              "exam": lambda _: exam, "subject": lambda _: subject or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    answer = chain.invoke(question)
    return RAGResult(question=question, answer=answer, sources=chunks,
                     rag_strategy="fusion_rag", extra={"n_queries": n_queries})
