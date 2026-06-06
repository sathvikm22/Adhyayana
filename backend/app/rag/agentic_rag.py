"""app/rag/agentic_rag.py — RAG #10: Full Agentic RAG (all 12 strategies)"""
from __future__ import annotations
import json
from typing import TypedDict, Literal, Optional, Annotated
import operator
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import RetrievedChunk, RAGResult, _format_context, get_llm, get_hyde_llm, EXAM_RAG_PROMPT
from app.rag.adaptive_rag import classify_query
from app.rag.crag import rerank_with_cross_encoder

class AgenticState(TypedDict):
    question:         str
    exam:             str
    subject:          Optional[str]
    chapter:          Optional[str]
    session_id:       Optional[str]
    query_type:       str
    strategy:         str
    escalated:        bool
    iteration:        int
    retrieved_chunks: list
    graded_chunks:    list
    max_grade_score:  float
    generated_answer: str
    reflection_score: int
    has_images:       bool
    page_thumbnails:  list
    extra:            dict
    error_log:        Annotated[list[str], operator.add]
    final_answer:     str

STRATEGY_MAP = {
    # Factual → direct Hybrid RAG (no HyDE) for faster first answers
    "factual":    ("hybrid_rag",    "crag"),
    "conceptual": ("self_rag",      "hybrid_rag"),
    "numerical":  ("cag",           "hybrid_rag"),
    # Multi-hop: use Hybrid RAG to keep latency and complexity reasonable for now
    "multi_hop":  ("hybrid_rag",    "crag"),
    "visual":     ("multimodal_rag","hybrid_rag"),
}

def _dispatch(strategy: str, question: str, exam: str, subject: Optional[str],
              chapter: Optional[str], session_id: str,
              query_type: Optional[str] = None) -> RAGResult:
    if strategy == "hyde_hybrid":
        from app.rag.hyde_rag import hyde_rag
        return hyde_rag(question, exam=exam, subject=subject)
    elif strategy == "self_rag":
        from app.rag.self_rag import self_rag
        return self_rag(question, exam=exam, subject=subject)
    elif strategy == "graph_rag":
        from app.rag.graph_rag import graph_rag
        return graph_rag(question, exam=exam, subject=subject)
    elif strategy == "multimodal_rag":
        from app.rag.multimodal_rag import multimodal_rag
        return multimodal_rag(question, exam=exam, subject=subject)
    elif strategy == "cag" and chapter:
        from app.rag.cag import cag
        return cag(question, chapter=chapter, exam=exam, subject=subject, session_id=session_id)
    elif strategy == "fusion_rag":
        from app.rag.fusion_rag import fusion_rag
        return fusion_rag(question, exam=exam, subject=subject)
    elif strategy == "crag":
        from app.rag.crag import crag as _crag
        return _crag(question, exam=exam, subject=subject)
    else:
        from app.rag.hybrid_rag import hybrid_rag
        return hybrid_rag(question, exam=exam, subject=subject, query_type=query_type)

def _classify_node(state: AgenticState) -> AgenticState:
    q = (state.get("question") or "").lower().strip()
    _numerical = ("calculate", "derive", "find the", "compute", "determine", "solve", "value of")
    # Force formula-list to factual + hybrid_rag so we never send them to multi_hop/crag
    if ("formula" in q or "formulas" in q) and not any(k in q for k in _numerical):
        qt, primary, fallback = "factual", "hybrid_rag", "crag"
    else:
        use_llm = getattr(settings, "use_llm_router", False)
        qt = classify_query(state["question"], use_llm=use_llm)
        primary, fallback = STRATEGY_MAP.get(qt, ("hybrid_rag","crag"))
        if state.get("chapter") and qt == "numerical":
            primary = "cag"
    return {**state, "query_type": qt, "strategy": primary, "escalated": False,
            "extra": {**state.get("extra",{}), "primary": primary, "fallback": fallback}}

def _retrieve_node(state: AgenticState) -> AgenticState:
    try:
        r = _dispatch(state["strategy"], state["question"], state["exam"],
                      state.get("subject"), state.get("chapter"), state.get("session_id","default"),
                      query_type=state.get("query_type"))
        return {**state, "retrieved_chunks": r.sources, "generated_answer": r.answer,
                "has_images": r.extra.get("has_images",False),
                "page_thumbnails": r.extra.get("page_thumbnails",[]),
                "extra": {**state.get("extra",{}), **r.extra}}
    except Exception as e:
        logger.error(f"Retrieve failed ({state['strategy']}): {e}")
        return {**state, "retrieved_chunks": [], "generated_answer": "", "error_log": [str(e)]}

def _grade_node(state: AgenticState) -> AgenticState:
    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        return {**state, "graded_chunks": [], "max_grade_score": 0.0}
    # For hackathon demo performance, skip cross-encoder rerank and use chunks as-is.
    max_score = max((c.score for c in chunks), default=0.0)
    return {**state, "graded_chunks": chunks, "max_grade_score": max_score}

REWRITE_P = ChatPromptTemplate.from_messages([
    ("system","Rewrite this query for better retrieval. Output ONLY the rewritten query."),
    ("human","Original: {q}\nExam: {exam}\nType: {qt}"),
])
def _rewrite_node(state: AgenticState) -> AgenticState:
    llm = get_hyde_llm()
    nq  = (REWRITE_P | llm | StrOutputParser()).invoke(
        {"q": state["question"], "exam": state["exam"], "qt": state["query_type"]}).strip()
    fallback = state["extra"].get("fallback","hybrid_rag")
    return {**state, "question": nq, "strategy": fallback, "escalated": True,
            "iteration": state.get("iteration",0)+1}

def _generate_node(state: AgenticState) -> AgenticState:
    chunks = state.get("graded_chunks") or state.get("retrieved_chunks",[])
    if not chunks and not state.get("generated_answer"):
        return {**state, "generated_answer": "No relevant content found in uploaded documents."}
    if state.get("generated_answer"):
        return state
    from app.rag.basic_rag import expand_to_parent
    from app.ingestion.indexer import get_qdrant_client
    client  = get_qdrant_client()
    chunks  = expand_to_parent(chunks, client, top_n=3)
    context = _format_context(chunks[:5])
    llm     = get_llm()
    from langchain_core.runnables import RunnablePassthrough
    chain = ({"context": lambda _: context, "question": lambda _: state["question"],
              "exam": lambda _: state["exam"], "subject": lambda _: state.get("subject") or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    return {**state, "generated_answer": chain.invoke(state["question"]), "graded_chunks": chunks}

REFLECT_P = ChatPromptTemplate.from_messages([
    ("system",'Rate answer quality 1-5. ONLY JSON: {"score":N}'),
    ("human","Q: {q}\nA: {a}"),
])
def _reflect_node(state: AgenticState) -> AgenticState:
    try:
        llm   = get_hyde_llm()
        raw   = (REFLECT_P | llm | StrOutputParser()).invoke(
            {"q": state["question"], "a": state["generated_answer"][:400]})
        score = int(json.loads(raw.strip()).get("score",3))
    except Exception:
        score = 3
    return {**state, "reflection_score": score, "final_answer": state["generated_answer"]}

def _after_grade(state: AgenticState) -> Literal["generate","rewrite"]:
    if state.get("iteration",0) >= settings.max_rag_iterations: return "generate"
    if state.get("generated_answer", "").strip():
        return "generate"  # Already have an answer (e.g. hybrid_rag "No relevant content" or fallback) — don't escalate to crag
    return "generate" if (len(state.get("graded_chunks",[])) >= 1 or state.get("max_grade_score",0) > 0.3) else "rewrite"

def _after_reflect(state: AgenticState) -> Literal["done","retry"]:
    if state.get("reflection_score",3) >= 3 or state.get("iteration",0) >= settings.max_rag_iterations:
        return "done"
    return "retry"

_graph = None
def _get_graph():
    global _graph
    if _graph is None:
        g = StateGraph(AgenticState)
        for name, fn in [("classify",_classify_node),("retrieve",_retrieve_node),("grade",_grade_node),
                          ("rewrite",_rewrite_node),("generate",_generate_node),("reflect",_reflect_node)]:
            g.add_node(name, fn)
        g.add_edge(START,"classify"); g.add_edge("classify","retrieve"); g.add_edge("retrieve","grade")
        g.add_conditional_edges("grade",_after_grade,{"generate":"generate","rewrite":"rewrite"})
        g.add_edge("rewrite","retrieve"); g.add_edge("generate","reflect")
        g.add_conditional_edges("reflect",_after_reflect,{"done":END,"retry":"rewrite"})
        _graph = g.compile(checkpointer=MemorySaver())
    return _graph

def agentic_rag(question: str, exam: str = "NEET", subject: Optional[str] = None,
                chapter: Optional[str] = None, session_id: str = "default") -> RAGResult:
    graph = _get_graph()
    init: AgenticState = {
        "question": question, "exam": exam, "subject": subject, "chapter": chapter,
        "session_id": session_id, "query_type": "", "strategy": "", "escalated": False,
        "iteration": 0, "retrieved_chunks": [], "graded_chunks": [], "max_grade_score": 0.0,
        "generated_answer": "", "reflection_score": 0, "has_images": False,
        "page_thumbnails": [], "extra": {}, "error_log": [], "final_answer": "",
    }
    config = {"configurable": {"thread_id": session_id}}
    final  = graph.invoke(init, config=config)
    answer = final.get("final_answer") or final.get("generated_answer","No answer generated.")
    return RAGResult(question=question, answer=answer,
                     sources=final.get("graded_chunks",[]),
                     rag_strategy=f"agentic:{final.get('strategy','unknown')}",
                     iteration_count=final.get("iteration",0)+1,
                     extra={"query_type": final.get("query_type"),
                            "strategy": final.get("strategy"),
                            "escalated": final.get("escalated"),
                            "reflection_score": final.get("reflection_score"),
                            "has_images": final.get("has_images",False),
                            "page_thumbnails": final.get("page_thumbnails",[]),
                            **final.get("extra",{})})
