"""
backend/app/agents/state.py — Phase 5: Shared LangGraph state (with graded_chunks, etc.)
"""
from __future__ import annotations
from typing import TypedDict, Optional, Annotated, List
import operator


class ExamAIState(TypedDict):
    # ── Input ────────────────────────────────────────────────────────────────
    user_query:        str
    student_id:        Optional[str]
    exam:              str
    subject:           Optional[str]
    chapter:           Optional[str]
    session_id:        Optional[str]

    # ── Routing ───────────────────────────────────────────────────────────────
    intent:            str       # DOUBT | QUIZ | MOCK_PAPER | ANALYTICS | PLAN
    query_type:        str       # factual | conceptual | numerical | multi_hop | visual

    # ── Retrieval ─────────────────────────────────────────────────────────────
    retrieved_chunks:  list      # Raw retrieved chunks (pre-grading)
    graded_chunks:     list      # Cross-encoder filtered chunks (post-grading)
    max_grade_score:   float     # Max cross-encoder score after grading
    relevance_scores:  list      # All relevance scores
    rag_strategy_used: str       # Which RAG strategy was used
    iteration_count:   int       # Number of retrieve-grade-rewrite loops

    # ── Generation ────────────────────────────────────────────────────────────
    generated_answer:  str
    sources:           list      # Formatted source list for frontend
    related_topics:    list      # Follow-up questions from Tutor agent

    # ── Quality ───────────────────────────────────────────────────────────────
    reflection_score:  int       # 1-5 from reflection node
    is_grounded:       bool      # True if answer grounded in textbook
    confidence:        float     # Max retrieval score

    # ── Phase 3 visuals ───────────────────────────────────────────────────────
    has_images:        bool
    page_thumbnails:   list

    # ── Phase 4 ML ────────────────────────────────────────────────────────────
    question_set:      list      # Generated questions (structured)
    mastery_map:       dict      # concept_id → mastery_prob
    study_plan:        dict      # Generated plan JSON

    # ── Error handling ────────────────────────────────────────────────────────
    error_log:         Annotated[list[str], operator.add]
    fallback_used:     bool
