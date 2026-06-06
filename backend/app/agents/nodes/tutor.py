"""
backend/app/agents/nodes/tutor.py
───────────────────────────────────
Step 26 — Tutor Agent

The Tutor Agent is the most complex node in the Phase 5 graph.
It handles DOUBT resolution with multi-step reasoning:

  Step 1: Generate base answer from graded chunks
  Step 2: Detect if a diagram would help
  Step 3: If visual query AND images available → add visual explanation
  Step 4: Generate follow-up questions (Bloom's L1-L2)
  Step 5: Format final response with citations + related topics

This replaces the simple generation in the Phase 1-4 graph with a
proper multi-turn tutor that:
  - Always cites sources (chapter, page)
  - Adds follow-up questions to deepen understanding
  - Detects diagram-heavy topics and flags for frontend rendering
  - Maintains conversation context via MemorySaver checkpointer

All steps are logged in LangSmith — you can see the full reasoning chain.
"""
from __future__ import annotations
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.agents.state import ExamAIState
from app.rag.basic_rag import _format_context, expand_to_parent, get_llm


# ── Prompts ───────────────────────────────────────────────────────────────────

TUTOR_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are ExamAI, an expert {exam} tutor. You're having a 1-on-1 session with a student.

Your response structure:
1. **Direct Answer** — Answer the question clearly and completely
2. **Key Concepts** — Highlight 2-3 key concepts with bold formatting
3. **Source Citation** — Always end with: [Source: Chapter X, Pages Y-Z]

Rules:
- Answer ONLY from provided context. Say "not in uploaded content" if missing.
- For numericals: show step-by-step working with units
- For conceptual: use analogies where helpful
- Be thorough but not verbose (target 200-400 words)
- This is exam prep — mention if this is a frequently tested topic

Context:
{context}

{diagram_note}"""),
    ("human", "Student Question: {question}"),
])

FOLLOWUP_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an exam tutor. Generate 2 short follow-up questions "
               "that would deepen understanding of the answer just given. "
               "Make them progressively harder (L1 then L2 Bloom's). "
               "Output as JSON: [\"Q1?\", \"Q2?\"]"),
    ("human", "Question: {question}\nAnswer: {answer}\nExam: {exam}"),
])

DIAGRAM_DETECT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Does this exam question likely require a diagram to answer fully? "
               "Answer ONLY: yes or no"),
    ("human", "Question: {question}"),
])


# ── Tutor Node ────────────────────────────────────────────────────────────────

def tutor_node(state: ExamAIState) -> ExamAIState:
    """
    Full tutor agent with multi-step reasoning.
    
    Called when intent == DOUBT and chunks are graded.
    Uses graded_chunks (cross-encoder filtered) for generation.
    """
    from app.ingestion.indexer import get_qdrant_client
    client = get_qdrant_client()

    # Step 1: Get best chunks
    chunks = state.get("graded_chunks", []) or state.get("retrieved_chunks", [])

    # If we already have a generated answer (from Self-RAG, CAG, etc.), use it
    if state.get("generated_answer") and not chunks:
        return _finalize_answer(state, state["generated_answer"])

    if not chunks:
        return {
            **state,
            "generated_answer": (
                "I couldn't find relevant content in your uploaded documents. "
                "Please ensure the relevant textbook chapters are uploaded."
            ),
            "sources": [],
        }

    # Step 2: Expand to parent chunks for richer context
    chunks  = expand_to_parent(chunks, client, top_n=3)[:5]
    context = _format_context(chunks)

    # Step 3: Detect if diagram would help (fast LLM call)
    diagram_note = ""
    has_images   = state.get("has_images", False)

    try:
        quick_llm  = get_llm()
        needs_diag = (DIAGRAM_DETECT_PROMPT | quick_llm | StrOutputParser()).invoke(
            {"question": state["user_query"]}).strip().lower()
        if needs_diag == "yes" and has_images:
            diagram_note = "\n\n📊 *Diagram available — see the visual above*"
        elif needs_diag == "yes":
            diagram_note = "\n\n💡 *Tip: Upload the relevant textbook chapter to get diagram explanations*"
    except Exception:
        pass

    # Step 4: Generate main answer
    llm = get_llm()
    answer = (TUTOR_PROMPT | llm | StrOutputParser()).invoke({
        "context":      context,
        "question":     state["user_query"],
        "exam":         state.get("exam", "NEET"),
        "diagram_note": diagram_note,
    })

    # Step 5: Generate follow-up questions
    follow_ups = []
    try:
        raw_fu = (FOLLOWUP_PROMPT | get_llm() | StrOutputParser()).invoke({
            "question": state["user_query"],
            "answer":   answer[:200],
            "exam":     state.get("exam", "NEET"),
        })
        import json
        follow_ups = json.loads(raw_fu.strip())
    except Exception:
        pass

    logger.info(
        f"Tutor: answered '{state['user_query'][:50]}' | "
        f"chunks={len(chunks)} | follow_ups={len(follow_ups)}"
    )

    return _finalize_answer(state, answer, chunks, follow_ups)


def _finalize_answer(
    state:       ExamAIState,
    answer:      str,
    chunks:      list = None,
    follow_ups:  list = None,
) -> ExamAIState:
    """Format final answer and assemble sources list."""
    sources = []
    if chunks:
        sources = [{
            "content":    c.content[:400],
            "chapter":    c.chapter,
            "topic":      c.topic,
            "page_start": c.page_start,
            "page_end":   c.page_end,
            "score":      round(c.score, 3),
            "doc_name":   c.doc_name,
        } for c in chunks]

    # Append follow-up questions to answer
    if follow_ups:
        fu_text = "\n\n---\n**Follow-up Questions:**\n" + "\n".join(
            f"- {q}" for q in follow_ups)
        answer += fu_text

    return {
        **state,
        "generated_answer": answer,
        "sources":          sources,
        "related_topics":   follow_ups or [],
        "is_grounded":      True,
        "confidence":       round(state.get("max_grade_score", 0.5), 3),
    }
