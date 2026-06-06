"""app/rag/temporal_rag.py — Temporal RAG + VersionRAG"""
from __future__ import annotations
from typing import Optional
from datetime import datetime
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import RetrievedChunk, RAGResult, expand_to_parent, _format_context, EXAM_RAG_PROMPT, get_llm
from app.ingestion.indexer import get_qdrant_client
from app.ingestion.embedder import embed_query, has_sparse
from qdrant_client.models import Filter, FieldCondition, MatchValue, Range, SparseVector, Prefetch, FusionQuery, Fusion
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from langchain_core.prompts import ChatPromptTemplate

CURRENT_YEAR = datetime.now().year

def temporal_score(base: float, year: int, weight: float = 0.3) -> float:
    if year <= 0: return base
    boost = max(0, min(1, (year - 2015) / max(CURRENT_YEAR - 2015, 1)))
    return base * (1 + weight * boost)

def temporal_retrieve(query: str, exam: str, subject: Optional[str] = None,
                      top_k: int = 10, year_min: Optional[int] = None,
                      year_max: Optional[int] = None) -> list[RetrievedChunk]:
    client = get_qdrant_client()
    emb = embed_query(query)
    if not emb.dense_vector:
        return []
    must = [FieldCondition(key="exam", match=MatchValue(value=exam))]
    if subject:   must.append(FieldCondition(key="subject", match=MatchValue(value=subject)))
    if year_min:  must.append(FieldCondition(key="year", range=Range(gte=year_min)))
    if year_max:  must.append(FieldCondition(key="year", range=Range(lte=year_max)))
    qfilter = Filter(must=must)
    if has_sparse() and emb.sparse_indices and not (len(emb.sparse_indices) == 1 and emb.sparse_indices[0] == 0):
        sparse_vec = SparseVector(indices=emb.sparse_indices, values=emb.sparse_values)
        results = client.query_points(
            collection_name=settings.qdrant_collection_chunks,
            prefetch=[
                Prefetch(query=emb.dense_vector, using="dense", limit=top_k, filter=qfilter),
                Prefetch(query=sparse_vec, using="sparse", limit=top_k, filter=qfilter),
            ],
            query=FusionQuery(fusion=Fusion.RRF), limit=top_k, with_payload=True,
        )
    else:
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
        year = p.get("year", 0)
        chunks.append(RetrievedChunk(
            chunk_id=str(r.id), content=p.get("content",""),
            score=temporal_score(r.score, year),
            chapter=p.get("chapter",""), topic=p.get("topic",""),
            page_start=p.get("page_start",0), page_end=p.get("page_end",0),
            doc_name=p.get("doc_name",""), exam=p.get("exam",""), subject=p.get("subject",""),
        ))
    chunks.sort(key=lambda c: c.score, reverse=True)
    return chunks

def build_topic_heat_map(exam: str, subject: Optional[str] = None) -> list[dict]:
    from app.models.database import get_sync_db
    from sqlalchemy import text
    with get_sync_db() as db:
        q = "SELECT topic, year, COUNT(*) AS freq FROM chunks WHERE exam=:exam AND year>0"
        p: dict = {"exam": exam}
        if subject: q += " AND subject=:sub"; p["sub"] = subject
        q += " GROUP BY topic, year ORDER BY topic, year"
        rows = db.execute(text(q), p).fetchall()
    topic_year: dict[str, dict[int, int]] = {}
    for row in rows:
        if not row.topic: continue
        topic_year.setdefault(row.topic, {})[row.year] = row.freq
    result = []
    for topic, yf in topic_year.items():
        sy = sorted(yf.keys())
        for i, year in enumerate(sy):
            freq  = yf[year]
            trend = "stable"
            if i > 0:
                prev = yf[sy[i-1]]
                if freq > prev * 1.2: trend = "rising"
                elif freq < prev * 0.8: trend = "falling"
            result.append({"topic": topic, "year": year, "frequency": freq, "trend": trend})
    return result

VERSION_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert {exam} curriculum analyst. Compare the two syllabus versions. Identify: 1) ADDED topics 2) REMOVED topics 3) EMPHASIS changes 4) RECOMMENDATIONS."),
    ("human", "OLD ({old_year}):\n{old}\n\nNEW ({new_year}):\n{new}"),
])

def version_rag_compare(exam: str, old_year: int, new_year: int, subject: Optional[str] = None) -> RAGResult:
    old_chunks = temporal_retrieve("syllabus topics", exam, subject, year_min=old_year, year_max=old_year)
    new_chunks = temporal_retrieve("syllabus topics", exam, subject, year_min=new_year, year_max=new_year)
    old_text = _format_context(old_chunks[:8]) if old_chunks else "No data"
    new_text = _format_context(new_chunks[:8]) if new_chunks else "No data"
    llm   = get_llm()
    answer = (VERSION_PROMPT | llm | StrOutputParser()).invoke(
        {"exam": exam, "old_year": old_year, "new_year": new_year, "old": old_text, "new": new_text})
    return RAGResult(question=f"Compare {exam} {old_year} vs {new_year}", answer=answer,
                     sources=(old_chunks+new_chunks)[:8], rag_strategy="version_rag",
                     extra={"old_year": old_year, "new_year": new_year})

def temporal_rag(question: str, exam: str = "NEET", subject: Optional[str] = None,
                 year_min: Optional[int] = None, year_max: Optional[int] = None) -> RAGResult:
    client = get_qdrant_client()
    chunks = temporal_retrieve(question, exam, subject, year_min=year_min, year_max=year_max)
    if not chunks:
        from app.rag.hybrid_rag import hybrid_retrieve
        chunks = hybrid_retrieve(question, exam=exam, subject=subject, client=client)
    chunks = expand_to_parent(chunks, client, top_n=3)[:6]
    context = _format_context(chunks)
    llm = get_llm()
    chain = ({"context": lambda _: context, "question": RunnablePassthrough(),
              "exam": lambda _: exam, "subject": lambda _: subject or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    answer = chain.invoke(question)
    return RAGResult(question=question, answer=answer, sources=chunks, rag_strategy="temporal_rag",
                     extra={"year_range": f"{year_min or 'any'}-{year_max or 'any'}"})
