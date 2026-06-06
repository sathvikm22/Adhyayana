"""app/rag/self_rag.py — RAG #3: Self-RAG (Grade→Generate→Reflect loop)"""
from __future__ import annotations
import json
from typing import TypedDict, Literal, Optional, Annotated
import operator
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langgraph.graph import StateGraph, START, END
from loguru import logger
from app.rag.basic_rag import (
    RetrievedChunk, RAGResult, expand_to_parent,
    _format_context, EXAM_RAG_PROMPT, get_llm,
)
from app.rag.hybrid_rag import hybrid_retrieve
from app.ingestion.indexer import get_qdrant_client
from app.core.config import settings

GRADER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", 'Grade relevance. Respond ONLY with JSON: {"relevant": true/false, "reason": "..."}'),
    ("human", "Question: {question}\n\nChunk:\n{chunk}"),
])
REFLECT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", 'Rate answer quality 1-5. ONLY JSON: {"score": N, "reason": "..."}'),
    ("human", "Q: {question}\nContext: {context}\nAnswer: {answer}\nExam: {exam}"),
])
REWRITE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Rewrite this query for better document retrieval. Output ONLY the rewritten query."),
    ("human", "Original: {question}\nExam: {exam}\nReason: {reason}"),
])

class SelfRAGState(TypedDict):
    question:          str
    exam:              str
    subject:           Optional[str]
    retrieved_chunks:  list
    filtered_chunks:   list
    rewritten_query:   str
    generated_answer:  str
    reflection_score:  int
    iteration:         int
    is_supported:      bool
    grade_reasons:     Annotated[list[str], operator.add]

def _grade(state: SelfRAGState) -> SelfRAGState:
    llm = get_llm()
    filtered, reasons = [], []
    for c in state["retrieved_chunks"][:8]:
        try:
            raw = (GRADER_PROMPT | llm | StrOutputParser()).invoke(
                {"question": state["question"], "chunk": c.content[:800]})
            r = json.loads(raw.strip())
            if r.get("relevant"):
                filtered.append(c)
                reasons.append(f"✓ {c.chapter}: {r.get('reason','')}")
            else:
                reasons.append(f"✗ {c.chapter}: {r.get('reason','')}")
        except Exception:
            filtered.append(c)
    return {**state, "filtered_chunks": filtered, "grade_reasons": reasons}

def _rewrite(state: SelfRAGState) -> SelfRAGState:
    llm = get_llm()
    reason = "; ".join(state["grade_reasons"][-3:]) if state["grade_reasons"] else "poor relevance"
    new_q  = (REWRITE_PROMPT | llm | StrOutputParser()).invoke(
        {"question": state["question"], "exam": state["exam"], "reason": reason})
    return {**state, "rewritten_query": new_q.strip()}

def _retrieve(state: SelfRAGState) -> SelfRAGState:
    q = state.get("rewritten_query") or state["question"]
    chunks = hybrid_retrieve(q, exam=state["exam"], subject=state.get("subject"), top_k=10)
    return {**state, "retrieved_chunks": chunks}

def _generate(state: SelfRAGState) -> SelfRAGState:
    client = get_qdrant_client()
    chunks = expand_to_parent(state["filtered_chunks"] or state["retrieved_chunks"], client, top_n=3)[:5]
    context = _format_context(chunks)
    llm = get_llm()
    from langchain_core.runnables import RunnablePassthrough
    chain = ({"context": lambda _: context, "question": lambda _: state["question"],
              "exam": lambda _: state["exam"], "subject": lambda _: state.get("subject") or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    answer = chain.invoke(state["question"])
    return {**state, "generated_answer": answer, "filtered_chunks": chunks}

def _reflect(state: SelfRAGState) -> SelfRAGState:
    llm = get_llm()
    ctx = _format_context(state["filtered_chunks"][:3])
    try:
        raw = (REFLECT_PROMPT | llm | StrOutputParser()).invoke(
            {"question": state["question"], "context": ctx,
             "answer": state["generated_answer"], "exam": state["exam"]})
        result = json.loads(raw.strip())
        score  = int(result.get("score", 3))
    except Exception:
        score = 3
    return {**state, "reflection_score": score, "is_supported": score >= 3}

def _inc(state: SelfRAGState) -> SelfRAGState:
    return {**state, "iteration": state.get("iteration", 0) + 1}

def _should_rewrite(state: SelfRAGState) -> Literal["generate","rewrite"]:
    if state.get("iteration", 0) >= settings.max_rag_iterations:
        return "generate"
    return "generate" if len(state["filtered_chunks"]) >= 1 else "rewrite"

def _should_retry(state: SelfRAGState) -> Literal["done","retry"]:
    if state.get("is_supported") or state.get("iteration", 0) >= settings.max_rag_iterations:
        return "done"
    return "retry"

_self_rag_graph = None
def _get_graph():
    global _self_rag_graph
    if _self_rag_graph is None:
        g = StateGraph(SelfRAGState)
        g.add_node("retrieve", _retrieve); g.add_node("grade", _grade)
        g.add_node("rewrite", _rewrite); g.add_node("inc", _inc)
        g.add_node("generate", _generate); g.add_node("reflect", _reflect)
        g.add_edge(START, "retrieve"); g.add_edge("retrieve", "grade")
        g.add_conditional_edges("grade", _should_rewrite, {"generate":"generate","rewrite":"rewrite"})
        g.add_edge("rewrite", "inc"); g.add_edge("inc", "retrieve")
        g.add_edge("generate", "reflect")
        g.add_conditional_edges("reflect", _should_retry, {"done": END, "retry": "rewrite"})
        _self_rag_graph = g.compile()
    return _self_rag_graph

def self_rag(question: str, exam: str = "NEET", subject: Optional[str] = None) -> RAGResult:
    graph = _get_graph()
    init: SelfRAGState = {
        "question": question, "exam": exam, "subject": subject,
        "retrieved_chunks": [], "filtered_chunks": [], "rewritten_query": "",
        "generated_answer": "", "reflection_score": 0, "iteration": 0,
        "is_supported": False, "grade_reasons": [],
    }
    final = graph.invoke(init)
    return RAGResult(question=question, answer=final["generated_answer"],
                     sources=final["filtered_chunks"], rag_strategy="self_rag",
                     iteration_count=final["iteration"]+1,
                     extra={"reflection_score": final["reflection_score"],
                            "is_supported": final["is_supported"]})
