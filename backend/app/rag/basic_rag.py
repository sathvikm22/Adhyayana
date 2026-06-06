"""app/rag/basic_rag.py — Phase 1: Basic dense RAG baseline (RAG #1)"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional, Union
from loguru import logger

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings
from app.ingestion.embedder import embed_query
from app.ingestion.indexer import get_qdrant_client
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue


# ── Data Classes ──────────────────────────────────────────────────────────────

@dataclass
class RetrievedChunk:
    chunk_id:   str
    content:    str
    score:      float
    chapter:    str = ""
    topic:      str = ""
    page_start: int = 0
    page_end:   int = 0
    doc_name:   str = ""
    exam:       str = ""
    subject:    str = ""


@dataclass
class RAGResult:
    question:        str
    answer:          str
    sources:         list[RetrievedChunk]
    rag_strategy:    str = "basic_rag"
    iteration_count: int = 1
    extra:           dict = field(default_factory=dict)
    query_type:      str = ""


# ── LLM: Primary Groq → Fallback Gemini → Fallback Ollama (no OpenAI by default) ─

_llm: Optional[BaseChatModel] = None
_hyde_llm: Optional[BaseChatModel] = None


def _try_groq() -> Optional[BaseChatModel]:
    if not getattr(settings, "groq_api_key", None) or not str(settings.groq_api_key).strip():
        return None
    try:
        from langchain_groq import ChatGroq
        model = getattr(settings, "groq_model", "llama-3.3-70b-versatile")
        return ChatGroq(
            model=model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            api_key=settings.groq_api_key.strip(),
        )
    except Exception as e:
        logger.debug("Groq LLM init failed: {}", str(e))
        return None


def _try_gemini() -> Optional[BaseChatModel]:
    if not getattr(settings, "gemini_api_key", None) or not str(settings.gemini_api_key).strip():
        return None
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model="gemini-1.5-flash",
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_tokens,
            google_api_key=settings.gemini_api_key.strip(),
        )
    except Exception as e:
        logger.debug("Gemini LLM init failed: {}", str(e))
        return None


def _try_ollama(base_url_key: str = "ollama_base_url", model_key: str = "ollama_tutor_model") -> Optional[BaseChatModel]:
    base_url = getattr(settings, base_url_key, "http://localhost:11434") or "http://localhost:11434"
    model = getattr(settings, model_key, "mistral") or "mistral"
    try:
        try:
            from langchain_ollama import ChatOllama
        except ImportError:
            from langchain_community.chat_models import ChatOllama
        return ChatOllama(base_url=base_url, model=model, temperature=settings.llm_temperature)
    except Exception as e:
        logger.debug("Ollama LLM init failed: {}", str(e))
        return None


def get_llm() -> BaseChatModel:
    """
    LLM priority (OpenAI disabled to avoid quota drain):
    1) Groq (if client lib + GROQ_API_KEY)
    2) Gemini (if client lib + GEMINI_API_KEY)
    """
    global _llm
    if _llm is None:
        # 1) Groq
        _llm = _try_groq()
        if _llm is not None:
            logger.info("Using Groq for LLM")
        # 2) Gemini
        if _llm is None:
            _llm = _try_gemini()
            if _llm is not None:
                logger.info("Using Gemini for LLM")
        # Final safety
        if _llm is None:
            raise RuntimeError(
                "No LLM available. Set GROQ_API_KEY or GEMINI_API_KEY in backend/.env "
                "and install langchain-groq / langchain-google-genai."
            )
    return _llm


def get_hyde_llm() -> BaseChatModel:
    """HyDE LLM priority (reuses main LLM; OpenAI disabled)."""
    global _hyde_llm
    if _hyde_llm is None:
        # Reuse main LLM if possible
        try:
            _hyde_llm = get_llm()
            return _hyde_llm
        except Exception:
            _hyde_llm = None
        _hyde_llm = _try_groq()
        if _hyde_llm is not None:
            logger.info("Using Groq for HyDE")
        if _hyde_llm is None:
            _hyde_llm = _try_gemini()
            if _hyde_llm is not None:
                logger.info("Using Gemini for HyDE")
        if _hyde_llm is None:
            _hyde_llm = get_llm()
    return _hyde_llm


# ── Prompts ───────────────────────────────────────────────────────────────────

EXAM_RAG_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are ExamAI, an expert {exam} tutor.
Answer the student's question using ONLY the context provided below.
Rules:
1. If the answer is not in context, say "This topic is not covered in the uploaded content."
2. Always cite the source: [Chapter: X, Pages Y-Z]
3. Be thorough and exam-focused. Use clear formatting.
4. For numericals, show step-by-step working.

Context:
{context}
"""),
    ("human", "Subject: {subject}\nQuestion: {question}"),
])


# ── Retrieval Helpers ─────────────────────────────────────────────────────────

def retrieve_chunks(
    query:   str,
    exam:    Optional[str] = None,
    subject: Optional[str] = None,
    chapter: Optional[str] = None,
    top_k:   int = 10,
    client:  Optional[QdrantClient] = None,
) -> list[RetrievedChunk]:
    """
    Retrieval: if use_adaptive_retrieval, run hybrid (Gemini + BGE-M3 collections, merge, rerank);
    else single-collection dense retrieval from exam_chunks.
    """
    use_adaptive = getattr(settings, "use_adaptive_retrieval", True)
    if use_adaptive:
        try:
            from app.rag.adaptive_retrieval import hybrid_retrieve
            chunks = hybrid_retrieve(
                query, exam=exam, subject=subject, chapter=chapter,
                top_k_per_collection=top_k,
                rerank_top_n=getattr(settings, "reranker_top_n", 5),
                client=client,
            )
            if chunks:
                return chunks
        except Exception as e:
            logger.warning(f"Adaptive hybrid retrieval failed, falling back to single collection: {e}")

    if client is None:
        client = get_qdrant_client()
    emb = embed_query(query)
    if not emb.dense_vector:
        logger.error("Empty embedding returned")
        return []

    must = []
    if exam:    must.append(FieldCondition(key="exam",    match=MatchValue(value=exam)))
    if subject: must.append(FieldCondition(key="subject", match=MatchValue(value=subject)))
    if chapter: must.append(FieldCondition(key="chapter", match=MatchValue(value=chapter)))
    qfilter = Filter(must=must) if must else None

    results = client.search(
        collection_name=settings.qdrant_collection_chunks,
        query_vector=("dense", emb.dense_vector),
        query_filter=qfilter,
        limit=top_k,
        with_payload=True,
    )

    return [
        RetrievedChunk(
            chunk_id=str(r.id),
            content=r.payload.get("content", ""),
            score=r.score,
            chapter=r.payload.get("chapter", ""),
            topic=r.payload.get("topic", ""),
            page_start=r.payload.get("page_start", 0),
            page_end=r.payload.get("page_end", 0),
            doc_name=r.payload.get("doc_name", ""),
            exam=r.payload.get("exam", ""),
            subject=r.payload.get("subject", ""),
        )
        for r in results
    ]


def expand_to_parent(
    chunks:  list[RetrievedChunk],
    client:  QdrantClient,
    top_n:   int = 3,
) -> list[RetrievedChunk]:
    """
    Parent document retrieval: fetch the larger parent chunk for top-n children.
    Returns children with top-n replaced by their parent text.
    """
    if not chunks:
        return chunks
    top = chunks[:top_n]
    rest = chunks[top_n:]

    expanded = []
    for chunk in top:
        # Try to find parent via payload lookup
        try:
            results = client.scroll(
                collection_name=settings.qdrant_collection_parent,
                scroll_filter=Filter(must=[
                    FieldCondition(key="chapter", match=MatchValue(value=chunk.chapter))
                ]),
                limit=1,
                with_payload=True,
            )
            if results[0]:
                p = results[0][0].payload
                chunk = RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    content=p.get("content", chunk.content),
                    score=chunk.score,
                    chapter=p.get("chapter", chunk.chapter),
                    topic=p.get("topic", chunk.topic),
                    page_start=p.get("page_start", chunk.page_start),
                    page_end=p.get("page_end", chunk.page_end),
                    doc_name=p.get("doc_name", chunk.doc_name),
                    exam=chunk.exam, subject=chunk.subject,
                )
        except Exception:
            pass
        expanded.append(chunk)

    return expanded + rest


def _format_context(chunks: list[RetrievedChunk]) -> str:
    parts = []
    for i, c in enumerate(chunks, 1):
        parts.append(
            f"[Source {i}: {c.chapter} | Pages {c.page_start}-{c.page_end} | "
            f"Relevance: {c.score:.2f}]\n{c.content}"
        )
    return "\n\n---\n\n".join(parts)


def _chunks_to_sources(chunks: list[RetrievedChunk]) -> list[dict]:
    return [
        {
            "content":    c.content[:400],
            "chapter":    c.chapter,
            "topic":      c.topic,
            "page_start": c.page_start,
            "page_end":   c.page_end,
            "score":      round(c.score, 3),
            "doc_name":   c.doc_name,
        }
        for c in chunks
    ]


# ── Main Basic RAG ────────────────────────────────────────────────────────────

def basic_rag(
    question: str,
    exam:     str = "NEET",
    subject:  Optional[str] = None,
    chapter:  Optional[str] = None,
    top_k:    int = 10,
) -> RAGResult:
    """RAG #1: Basic dense retrieval → GPT-4o-mini generation."""
    client = get_qdrant_client()
    chunks = retrieve_chunks(question, exam=exam, subject=subject,
                             chapter=chapter, top_k=top_k, client=client)

    if not chunks:
        return RAGResult(question=question,
                         answer="No relevant content found in uploaded documents.",
                         sources=[], rag_strategy="basic_rag")

    chunks  = expand_to_parent(chunks, client, top_n=3)[:5]
    context = _format_context(chunks)
    llm     = get_llm()
    chain   = (
        {"context": lambda _: context,
         "question": RunnablePassthrough(),
         "exam": lambda _: exam,
         "subject": lambda _: subject or "General"}
        | EXAM_RAG_PROMPT | llm | StrOutputParser()
    )
    answer = chain.invoke(question)
    logger.info(f"Basic RAG | chunks={len(chunks)} | q='{question[:50]}'")
    return RAGResult(question=question, answer=answer,
                     sources=chunks, rag_strategy="basic_rag")
