"""app/rag/crag.py — RAG #4: Corrective RAG (Cross-encoder + Web fallback)"""
from __future__ import annotations
from typing import Optional
from loguru import logger
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from app.core.config import settings
from app.rag.basic_rag import RetrievedChunk, RAGResult, _format_context, get_llm, EXAM_RAG_PROMPT
from app.rag.hybrid_rag import hybrid_retrieve
from app.ingestion.indexer import get_qdrant_client

_cross_encoder = None
def _get_cross_encoder():
    global _cross_encoder
    if _cross_encoder is None:
        from sentence_transformers import CrossEncoder
        _cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", max_length=512)
    return _cross_encoder

def rerank_with_cross_encoder(query: str, chunks: list[RetrievedChunk], top_k: int = 5) -> list[RetrievedChunk]:
    if not chunks:
        return []
    try:
        encoder = _get_cross_encoder()
        pairs   = [(query, c.content[:500]) for c in chunks]
        scores  = encoder.predict(pairs)
        for c, s in zip(chunks, scores):
            c.score = float(s)
        return sorted(chunks, key=lambda c: c.score, reverse=True)[:top_k]
    except Exception as e:
        logger.warning(f"Cross-encoder failed: {e}")
        return chunks[:top_k]

def web_search_fallback(query: str, exam: str = "NEET", n: int = 4) -> list[RetrievedChunk]:
    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=settings.tavily_api_key)
        resp   = client.search(query=f"{exam} {query} NCERT official", max_results=n, search_depth="basic")
        return [RetrievedChunk(
            chunk_id=f"web_{i}", content=r.get("content",""), score=r.get("score",0.5),
            chapter="Web Source", topic=query[:50], page_start=0, page_end=0,
            doc_name=r.get("url","web"), exam=exam,
        ) for i, r in enumerate(resp.get("results",[]))]
    except Exception as e:
        logger.error(f"Web search failed: {e}")
        return []

CRAG_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are ExamAI, an expert {exam} tutor. Some context is from [TEXTBOOK], some from [WEB]. Prefer textbook. Cite sources. Context:\n{context}"),
    ("human", "Question: {question}"),
])

def _fmt_crag(textbook: list[RetrievedChunk], web: list[RetrievedChunk]) -> str:
    parts = [f"[TEXTBOOK {i+1}: {c.chapter} p.{c.page_start}-{c.page_end}]\n{c.content}"
             for i, c in enumerate(textbook)]
    parts += [f"[WEB {i+1}: {c.doc_name}]\n{c.content[:500]}" for i, c in enumerate(web)]
    return "\n\n---\n\n".join(parts)

def crag(question: str, exam: str = "NEET",
         subject: Optional[str] = None, top_k: int = 10) -> RAGResult:
    client = get_qdrant_client()
    chunks = hybrid_retrieve(question, exam=exam, subject=subject, top_k=top_k, client=client)
    # If no chunks (e.g. strict subject filter), retry without subject so we still get textbook content
    if not chunks and subject:
        chunks = hybrid_retrieve(question, exam=exam, subject=None, top_k=top_k, client=client)
    reranked = rerank_with_cross_encoder(question, chunks, top_k=5)
    max_score = max((c.score for c in reranked), default=0.0)
    threshold = getattr(settings, "relevance_threshold", 0.35)
    used_web = False
    web_chunks: list[RetrievedChunk] = []
    # Prefer textbook: only trigger web when we have ZERO textbook chunks; if we have any, use them
    if not reranked:
        logger.warning("CRAG: no textbook chunks; trying web fallback")
        web_chunks = rerank_with_cross_encoder(question, web_search_fallback(question, exam), top_k=3)
        used_web = True
        tb = []
    elif max_score < threshold:
        # Low score but we have chunks: use textbook anyway (prefer over web)
        logger.debug(f"CRAG: textbook score {max_score:.3f} < {threshold}; using textbook chunks")
        tb = reranked[:5]
    else:
        tb = reranked[:5]
    wb = web_chunks[:3] if used_web else []
    ctx = _fmt_crag(tb, wb) if (tb or wb) else "No relevant content found in uploaded documents."
    if not (tb or wb):
        return RAGResult(question=question, answer="No relevant content found in uploaded documents.",
                         sources=[], rag_strategy="crag", extra={"used_web": False})
    llm = get_llm()
    chain = ({"context": lambda _: ctx, "question": RunnablePassthrough(), "exam": lambda _: exam}
             | CRAG_PROMPT | llm | StrOutputParser())
    try:
        answer = chain.invoke(question)
        return RAGResult(question=question, answer=answer, sources=tb + wb,
                         rag_strategy="crag",
                         extra={"used_web": used_web, "max_textbook_score": round(max_score, 3)})
    except Exception as e:
        fallback = (
            "**Relevant excerpts from your materials:**\n\n" + ctx.strip()
            + "\n\n*Answer generation was temporarily limited; you can ask a follow-up for more detail.*"
        )
        return RAGResult(question=question, answer=fallback, sources=tb + wb,
                         rag_strategy="crag",
                         extra={"used_web": used_web, "max_textbook_score": round(max_score, 3),
                                "llm_failed": True, "error": str(e)[:200]})
