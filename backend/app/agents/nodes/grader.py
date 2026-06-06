"""
backend/app/agents/nodes/grader.py
────────────────────────────────────
Step 25 — Grader + Rewriter nodes

The Grader node is the quality gate in the retrieval loop:
  1. Cross-encoder scores all retrieved chunks
  2. Filters out irrelevant chunks (score < threshold * 0.4)
  3. If too few pass → triggers query rewrite

The Rewriter node rewrites the query when grading fails:
  - Uses GPT-4o-mini to create a more specific retrieval query
  - Escalates to fallback strategy if primary strategy failed
  - Respects max_iterations to prevent infinite loops

Both nodes write to ExamAIState and feed back into the retriever node.
This implements Step 25 of the build plan: Grader Node + Rewriter Node.
"""
from __future__ import annotations
import json
from typing import Literal
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.agents.state import ExamAIState
from app.core.config import settings
from app.rag.basic_rag import get_llm

# ── Cross-encoder Grader ──────────────────────────────────────────────────────

def grade_node(state: ExamAIState) -> ExamAIState:
    """
    Grade retrieved chunks with cross-encoder for relevance.
    
    Uses ms-marco-MiniLM-L-6-v2 (90MB model, ~5ms/chunk on CPU).
    Much more accurate than cosine similarity for passage relevance.
    
    LangSmith will show you: how many chunks passed, max score, threshold.
    """
    from app.rag.crag import rerank_with_cross_encoder

    chunks = state.get("retrieved_chunks", [])
    if not chunks:
        logger.debug("Grader: no chunks to grade")
        return {**state, "graded_chunks": [], "max_grade_score": 0.0}

    reranked  = rerank_with_cross_encoder(state["user_query"], chunks, top_k=6)
    max_score = max((c.score for c in reranked), default=0.0)
    threshold = settings.relevance_threshold * 0.4   # Lenient threshold after reranking

    good_chunks = [c for c in reranked if c.score > threshold]
    logger.info(
        f"Grader: {len(chunks)}→{len(good_chunks)} chunks passed | "
        f"max={max_score:.3f} | threshold={threshold:.3f}"
    )
    return {
        **state,
        "graded_chunks":   good_chunks,
        "max_grade_score": round(max_score, 3),
    }


# ── Query Rewriter ────────────────────────────────────────────────────────────

REWRITE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are a retrieval query optimizer for {exam} exam content.
The current query retrieved poor results (low relevance scores).

Rewrite the query to retrieve better content:
- Use MORE specific technical terminology for {exam}
- Add the subject/topic context
- Rephrase from the perspective of what the answer would contain
- Keep it as ONE clear sentence

Output ONLY the rewritten query, nothing else."""),
    ("human", 
     "Original: {question}\nQuery type: {query_type}\nExam: {exam}\nSubject: {subject}"),
])


def rewrite_node(state: ExamAIState) -> ExamAIState:
    """
    Rewrite the query for better retrieval when grading fails.
    
    Also escalates to fallback strategy on 2nd+ rewrite.
    
    Strategy escalation:
      Iteration 0: primary strategy + rewrite query
      Iteration 1: fallback strategy + rewrite query
      Iteration 2: CRAG (web search fallback)
      Iteration 3+: give up (return best available answer)
    """
    FALLBACK_MAP = {
        "hyde_hybrid":   "hybrid_rag",
        "self_rag":      "fusion_rag",
        "graph_rag":     "self_rag",
        "multimodal_rag":"hybrid_rag",
        "cag":           "hybrid_rag",
        "fusion_rag":    "crag",
        "hybrid_rag":    "crag",
    }

    llm = get_llm()
    new_q = (REWRITE_PROMPT | llm | StrOutputParser()).invoke({
        "question":   state["user_query"],
        "query_type": state.get("query_type", "factual"),
        "exam":       state.get("exam", "NEET"),
        "subject":    state.get("subject") or "General",
    }).strip()

    iteration = state.get("iteration_count", 0) + 1

    # Decide next strategy
    current  = state.get("rag_strategy_used", "hybrid_rag")
    fallback = FALLBACK_MAP.get(current, "crag")
    if iteration >= 2:
        fallback = "crag"   # Hard escalation to web search

    logger.info(
        f"Rewrite [{iteration}]: '{state['user_query'][:40]}' → '{new_q[:40]}' | "
        f"next strategy: {fallback}"
    )

    return {
        **state,
        "user_query":        new_q,
        "rag_strategy_used": fallback,
        "iteration_count":   iteration,
    }


# ── Routing Conditions ────────────────────────────────────────────────────────

def after_grade(state: ExamAIState) -> Literal["generate", "rewrite"]:
    """
    After grading: decide whether to generate or rewrite + re-retrieve.
    
    Generate if:
      - At least 1 chunk passed grading
      - OR max_iterations reached (prevent infinite loop)
      - OR we already have a generated_answer (from strategy like Self-RAG)
    
    Rewrite if:
      - 0 chunks passed grading
      - AND we haven't hit max iterations
    """
    n_good    = len(state.get("graded_chunks", []))
    max_score = state.get("max_grade_score", 0.0)
    iteration = state.get("iteration_count", 0)
    has_ans   = bool(state.get("generated_answer", ""))

    if iteration >= settings.max_rag_iterations:
        logger.warning(f"Max iterations ({settings.max_rag_iterations}) reached → generate anyway")
        return "generate"

    if has_ans:
        return "generate"    # Strategy already generated (e.g. CAG, Self-RAG)

    if n_good >= 1 or max_score > 0.3:
        return "generate"

    return "rewrite"
