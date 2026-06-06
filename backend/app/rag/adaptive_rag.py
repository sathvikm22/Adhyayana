"""app/rag/adaptive_rag.py — RAG #5: Adaptive Query Router"""
from __future__ import annotations
from typing import Optional, Literal
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.rag.basic_rag import RAGResult, get_llm
from app.core.config import settings

QueryType = Literal["factual","conceptual","numerical","multi_hop","visual"]

ROUTER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """Classify the question into EXACTLY ONE category:
  factual    = direct recall: who/what/when/name/list
  conceptual = explanation: explain/describe/define/why/how
  numerical  = calculation/derivation/formula
  multi_hop  = compare/relate/connect across topics
  visual     = diagram/label/identify/structure
Output ONLY one word from the list above."""),
    ("human", "Question: {question}"),
])

_FACTUAL    = {"what is","who is","when was","name the","list","state","which is","formula","formulas","give me","give "}
_CONCEPTUAL = {"explain","describe","why does","how does","discuss","differentiate"}
_NUMERICAL  = {"calculate","derive","find the","compute","determine","solve","value of"}
_MULTIHOP   = {"compare","contrast","relate","difference between","similarity"}
_VISUAL     = {"diagram","label","identify the structure","figure","image","arrow","indicate"}

def _keyword_classify(question: str) -> QueryType:
    q = question.lower()
    if any(k in q for k in _NUMERICAL):  return "numerical"
    if any(k in q for k in _VISUAL):     return "visual"
    # Formula-list questions ("formulas from/related to X") → factual so they use hybrid_rag first
    if ("formula" in q or "formulas" in q) and not any(k in q for k in _NUMERICAL):
        return "factual"
    if any(k in q for k in _MULTIHOP):   return "multi_hop"
    if any(k in q for k in _CONCEPTUAL): return "conceptual"
    if any(k in q for k in _FACTUAL):    return "factual"
    return "factual"

def classify_query(question: str, use_llm: bool = True) -> QueryType:
    q = question.lower().strip()
    # Force formula-list questions to factual so they use hybrid_rag first (before LLM router)
    if ("formula" in q or "formulas" in q) and not any(k in q for k in _NUMERICAL):
        return "factual"
    if not use_llm:
        return _keyword_classify(question)
    try:
        llm  = get_llm()
        raw  = (ROUTER_PROMPT | llm | StrOutputParser()).invoke({"question": question}).strip().lower()
        if raw in {"factual","conceptual","numerical","multi_hop","visual"}:
            logger.debug("Router: '%s' → %s", question[:40], raw)
            return raw  # type: ignore
        return _keyword_classify(question)
    except Exception as e:
        logger.warning("Router LLM failed: {}", str(e))
        return _keyword_classify(question)

def adaptive_rag(question: str, exam: str = "NEET",
                 subject: Optional[str] = None,
                 force_strategy: Optional[str] = None) -> RAGResult:
    """Route to the best RAG strategy based on query type."""
    from app.rag.hyde_rag import hyde_rag
    from app.rag.self_rag import self_rag
    from app.rag.hybrid_rag import hybrid_rag
    from app.rag.fusion_rag import fusion_rag
    from app.rag.crag import crag
    from app.rag.multimodal_rag import multimodal_rag

    qt = force_strategy or classify_query(question)
    logger.info(f"Adaptive Router → {qt}")

    if qt == "factual":
        # For speed and simplicity in the demo, use direct Hybrid RAG
        # instead of HyDE for factual questions.
        result = hybrid_rag(question=question, exam=exam, subject=subject)
    elif qt == "conceptual":
        result = self_rag(question=question, exam=exam, subject=subject)
    elif qt == "numerical":
        result = hybrid_rag(question=question, exam=exam, subject=subject)
    elif qt == "multi_hop":
        # Use Fusion/Hybrid RAG instead of Neo4j Graph RAG to keep latency low.
        result = fusion_rag(question=question, exam=exam, subject=subject)
    elif qt == "visual":
        result = multimodal_rag(question=question, exam=exam, subject=subject)
    else:
        result = hybrid_rag(question=question, exam=exam, subject=subject)

    # Safety net: CRAG if score very low
    if result.sources:
        max_score = max((s.score for s in result.sources), default=0.0)
        if max_score < settings.relevance_threshold * 0.6:
            logger.warning(f"Escalating to CRAG (max_score={max_score:.3f})")
            result = crag(question=question, exam=exam, subject=subject)

    result.query_type = qt
    return result

async def adaptive_rag_stream(question: str, exam: str = "NEET", subject: Optional[str] = None):
    from app.rag.hybrid_rag import hybrid_rag_stream
    from app.rag.hyde_rag import hyde_retrieve
    from app.rag.basic_rag import expand_to_parent, _format_context, EXAM_RAG_PROMPT, get_llm
    from app.ingestion.indexer import get_qdrant_client

    qt = classify_query(question)
    if qt == "factual":
        client = get_qdrant_client()
        chunks, _ = hyde_retrieve(question, exam=exam, subject=subject, top_k=8)
        chunks = expand_to_parent(chunks, client, top_n=3)
        context = _format_context(chunks[:5])
        llm = get_llm()
        messages = EXAM_RAG_PROMPT.format_messages(
            context=context, question=question, exam=exam, subject=subject or "General")
        async for chunk in llm.astream(messages):
            if chunk.content:
                yield chunk.content
    else:
        async for token in hybrid_rag_stream(question, exam=exam, subject=subject):
            yield token
