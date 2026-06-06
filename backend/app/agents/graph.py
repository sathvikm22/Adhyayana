"""
Full 8-Agent LangGraph State Machine (Phase 5)
Supervisor, Router, Retriever, Grader, Rewriter, Tutor, QGen, Analytics, Planner, MockPaper
"""
from __future__ import annotations
from typing import Literal, Optional
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from loguru import logger
from app.core.config import settings
from app.agents.state import ExamAIState
from app.agents.nodes.grader import grade_node, rewrite_node, after_grade
from app.agents.nodes.tutor import tutor_node
from app.agents.nodes.question_gen import question_gen_node
from app.agents.nodes.analytics_agent import analytics_node
from app.agents.nodes.planner import planner_node


def supervisor_node(state: ExamAIState) -> ExamAIState:
    q = state.get("user_query", "").lower()
    if any(w in q for w in ["generate paper", "mock test", "full test", "90 question", "60 question", "create paper"]):
        intent = "MOCK_PAPER"
    elif any(w in q for w in ["generate quiz", "make quiz", "practice questions", "mcq set", "create questions"]):
        intent = "QUIZ"
    elif any(w in q for w in ["study plan", "schedule", "days to exam", "plan for", "countdown"]):
        intent = "PLAN"
    elif any(w in q for w in ["my performance", "analytics", "how am i", "weak topics", "my score", "mastery", "progress"]):
        intent = "ANALYTICS"
    else:
        intent = "DOUBT"
    logger.info(f"Supervisor → intent={intent} | '{q[:50]}'")
    return {**state, "intent": intent}


def router_node(state: ExamAIState) -> ExamAIState:
    from app.rag.adaptive_rag import classify_query
    q = (state.get("user_query") or "").lower().strip()
    # Force formula-list questions to factual so tutor uses hybrid_rag (was wrongly multi_hop)
    if ("formula" in q or "formulas" in q) and not any(k in q for k in ("calculate", "derive", "find the", "compute", "determine", "solve", "value of")):
        qt = "factual"
    else:
        use_llm = getattr(settings, "use_llm_router", False)
        qt = classify_query(state["user_query"], use_llm=use_llm)
    logger.info(f"Router → query_type={qt}")
    return {**state, "query_type": qt}


def retriever_node(state: ExamAIState) -> ExamAIState:
    from app.rag.agentic_rag import agentic_rag
    try:
        r = agentic_rag(
            question=state["user_query"],
            exam=state.get("exam", "NEET"),
            subject=state.get("subject"),
            chapter=state.get("chapter"),
            session_id=state.get("session_id", "default"),
        )
        max_score = max((s.score for s in r.sources), default=0.0)
        return {
            **state,
            "retrieved_chunks": r.sources,
            "rag_strategy_used": r.rag_strategy,
            "query_type": r.extra.get("query_type", state.get("query_type", "")),
            "iteration_count": r.iteration_count,
            "generated_answer": r.answer,
            "has_images": r.extra.get("has_images", False),
            "page_thumbnails": r.extra.get("page_thumbnails", []),
            "confidence": round(max_score, 3),
        }
    except Exception as e:
        logger.error("Retriever failed: {}", str(e))
        return {**state, "retrieved_chunks": [], "generated_answer": "", "error_log": [str(e)]}


def mock_paper_node(state: ExamAIState) -> ExamAIState:
    from app.rag.long_context_rag import long_context_rag
    import re
    n_qs = 90
    nm = re.search(r"\b(\d+)\s*(?:ques|question|q)\b", state["user_query"].lower())
    if nm:
        n_qs = min(200, max(10, int(nm.group(1))))
    try:
        r = long_context_rag(
            task=state["user_query"], task_type="mock_paper",
            exam=state.get("exam", "NEET"), subject=state.get("subject"), n_questions=n_qs,
        )
        return {**state, "generated_answer": r.answer, "sources": [], "rag_strategy_used": r.rag_strategy}
    except Exception as e:
        logger.error(f"Mock paper failed: {e}")
        return {**state, "generated_answer": f"Paper generation failed: {e}", "error_log": [str(e)]}


def route_intent(state: ExamAIState) -> Literal["router", "quiz", "mock_paper", "analytics", "planner"]:
    return {
        "DOUBT": "router",
        "QUIZ": "quiz",
        "MOCK_PAPER": "mock_paper",
        "ANALYTICS": "analytics",
        "PLAN": "planner",
    }.get(state.get("intent", "DOUBT"), "router")


def after_reflect(state: ExamAIState) -> Literal["done", "retry"]:
    score = state.get("reflection_score", 3)
    if score >= 3 or state.get("iteration_count", 0) >= settings.max_rag_iterations:
        return "done"
    return "retry"


def _reflect_node(state: ExamAIState) -> ExamAIState:
    import json
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.output_parsers import StrOutputParser
    from app.rag.basic_rag import get_llm
    if not state.get("generated_answer"):
        return {**state, "reflection_score": 0}
    try:
        llm = get_llm()
        prompt = ChatPromptTemplate.from_messages([
            ("system", 'Rate answer quality 1-5. ONLY JSON: {"score":N}'),
            ("human", "Q: {q}\nA: {a}"),
        ])
        raw = (prompt | llm | StrOutputParser()).invoke({
            "q": state["user_query"], "a": state["generated_answer"][:400]})
        score = int(json.loads(raw.strip()).get("score", 3))
    except Exception:
        score = 3
    return {**state, "reflection_score": score}


def build_graph():
    g = StateGraph(ExamAIState)
    g.add_node("supervisor", supervisor_node)
    g.add_node("router", router_node)
    g.add_node("retriever", retriever_node)
    g.add_node("grade", grade_node)
    g.add_node("rewrite", rewrite_node)
    g.add_node("tutor", tutor_node)
    g.add_node("reflect", _reflect_node)
    g.add_node("quiz_gen", question_gen_node)
    g.add_node("mock_paper", mock_paper_node)
    g.add_node("analytics", analytics_node)
    g.add_node("planner", planner_node)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route_intent, {
        "router": "router",
        "quiz": "quiz_gen",
        "mock_paper": "mock_paper",
        "analytics": "analytics",
        "planner": "planner",
    })
    g.add_edge("router", "retriever")
    g.add_edge("retriever", "grade")
    g.add_conditional_edges("grade", after_grade, {"generate": "tutor", "rewrite": "rewrite"})
    g.add_edge("rewrite", "retriever")
    g.add_edge("tutor", "reflect")
    g.add_conditional_edges("reflect", after_reflect, {"done": END, "retry": "rewrite"})
    for node in ["quiz_gen", "mock_paper", "analytics", "planner"]:
        g.add_edge(node, END)
    return g.compile(checkpointer=MemorySaver())


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
        logger.info("ExamAI Phase 5 — 8-agent LangGraph compiled and ready")
    return _graph


def run_graph(
    question: str,
    exam: str = "NEET",
    subject: Optional[str] = None,
    chapter: Optional[str] = None,
    student_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> ExamAIState:
    graph = get_graph()
    init: ExamAIState = {
        "user_query": question,
        "student_id": student_id,
        "exam": exam,
        "subject": subject,
        "chapter": chapter,
        "session_id": session_id,
        "intent": "",
        "query_type": "",
        "retrieved_chunks": [],
        "relevance_scores": [],
        "rag_strategy_used": "",
        "iteration_count": 0,
        "generated_answer": "",
        "sources": [],
        "reflection_score": 0,
        "is_grounded": True,
        "confidence": 0.0,
        "has_images": False,
        "page_thumbnails": [],
        "question_set": [],
        "mastery_map": {},
        "study_plan": {},
        "error_log": [],
        "fallback_used": False,
        "graded_chunks": [],
        "max_grade_score": 0.0,
        "related_topics": [],
    }
    config = {"configurable": {"thread_id": session_id or student_id or "default"}}
    return graph.invoke(init, config=config)
