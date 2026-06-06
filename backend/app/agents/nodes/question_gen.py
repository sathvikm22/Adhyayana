"""
backend/app/agents/nodes/question_gen.py
──────────────────────────────────────────
Step 26 — Question Generation Agent

Generates exam-calibrated questions using:
  1. RAG Fusion — retrieves maximum context coverage across the topic
  2. Bloom's Taxonomy templates — one per cognitive level (L1-L6)
  3. IRT scoring — estimates difficulty for each generated question
  4. Past-paper alignment — matches topic distribution from real exams

Supported question types:
  MCQ            — 4 options (A-D), one correct, with ✓ marker
  Short Answer   — 2-3 sentence response required
  Numerical      — calculation with step-by-step solution
  Assertion-Reason — NEET-style A/R format
  Diagram Label  — "Identify structure X in the diagram" (Phase 3 images)

Output: structured QuestionSet saved to PostgreSQL `questions` table
        Also returned as text for immediate display in frontend

Usage:
  - Triggered when intent == "QUIZ" in supervisor node
  - Called by /api/quiz/generate-questions endpoint
  - Used by Mock Paper node for individual question generation
"""
from __future__ import annotations
import json
import uuid
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.agents.state import ExamAIState
from app.rag.basic_rag import get_llm
from app.models.database import get_sync_db
from sqlalchemy import text as sql_text
from app.ml.bloom_classifier import generate_questions, classify_bloom_level


# ── Bloom-level question prompts ──────────────────────────────────────────────

BLOOM_INSTRUCTIONS = {
    1: "Generate {n} MCQs testing DIRECT RECALL. Each must have 4 options (A-D) with ONE correct answer marked ✓. Tag: [BLOOM:L1][DIFFICULTY:{diff}]",
    2: "Generate {n} questions asking students to EXPLAIN or DESCRIBE concepts. Tag: [BLOOM:L2][DIFFICULTY:{diff}]",
    3: "Generate {n} questions requiring FORMULA APPLICATION or PROBLEM SOLVING. Show expected solution outline. Tag: [BLOOM:L3][DIFFICULTY:{diff}]",
    4: "Generate {n} ANALYSIS questions asking to compare, contrast, or classify. Tag: [BLOOM:L4][DIFFICULTY:{diff}]",
    5: "Generate {n} EVALUATION questions asking to judge validity, rate evidence, or critique. Tag: [BLOOM:L5][DIFFICULTY:{diff}]",
    6: "Generate {n} CREATION questions asking to design, propose, or construct. Tag: [BLOOM:L6][DIFFICULTY:{diff}]",
}

PARSE_QS_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """Parse the generated questions into structured JSON array.
Each item: {{"id":"uuid","text":"...","type":"mcq|short|numerical","options":{{"A":"...","B":"...","C":"...","D":"..."}},"correct":"A|B|C|D","bloom_level":N,"difficulty":"easy|medium|hard","chapter":"...","explanation":"..."}}
For non-MCQ: options=null, correct=null.
Output ONLY the JSON array, no preamble."""),
    ("human", "Questions text:\n{text}\n\nChapter: {chapter}\nExam: {exam}"),
])


# ── IRT Difficulty Estimator ──────────────────────────────────────────────────

def estimate_irt_difficulty(question_text: str, bloom_level: int, difficulty_label: str) -> float:
    """
    Estimate IRT b-parameter from question characteristics.
    
    Formula: b = base_by_bloom + difficulty_offset + length_penalty
    
    This is a heuristic until enough student responses are collected
    to fit proper IRT parameters (Phase 6: py-irt MLE fitting).
    """
    base = {1: -1.5, 2: -0.5, 3: 0.5, 4: 1.0, 5: 1.5, 6: 2.0}.get(bloom_level, 0.0)
    offset = {"easy": -0.5, "medium": 0.0, "hard": 0.75, "very_hard": 1.5}.get(difficulty_label, 0.0)
    length_bonus = min(0.3, len(question_text.split()) / 200)   # Longer Qs slightly harder
    return round(base + offset + length_bonus, 2)


# ── Question Gen Agent Node ───────────────────────────────────────────────────

def question_gen_node(state: ExamAIState) -> ExamAIState:
    """
    Phase 5 Question Generation Agent node.
    
    Uses RAG Fusion for maximum context coverage, then generates
    at the requested Bloom's level with IRT calibration.
    
    State inputs:  user_query (specifies topic/chapter), exam, subject, chapter
    State outputs: generated_answer (formatted questions), question_set (structured)
    """
    exam    = state.get("exam", "NEET")
    subject = state.get("subject")
    chapter = state.get("chapter")

    # Parse intent from query
    query   = state["user_query"].lower()
    n_qs    = 5    # default
    bloom   = 1    # default Remember
    diff    = "medium"

    if any(w in query for w in ["hard","difficult","advanced"]): diff = "hard"
    elif any(w in query for w in ["easy","simple","basic"]):     diff = "easy"
    if any(w in query for w in ["apply","numerical","calculate"]): bloom = 3
    elif any(w in query for w in ["analyse","compare","contrast"]): bloom = 4
    elif any(w in query for w in ["explain","describe","define"]): bloom = 2
    import re
    num_match = re.search(r"\b(\d+)\s*(?:ques|question|mcq|q)\b", query)
    if num_match:
        n_qs = min(20, max(1, int(num_match.group(1))))

    # Step 1: Retrieve context — lightweight and reliable (avoid fusion/adaptive loops that hang).
    # Prefer Postgres; then single hybrid_retrieve if needed. No multi-query fusion in quiz path.
    chapter = (chapter or "").strip()
    norm_subject = (subject or "").strip().lower() or None
    norm_chapter = chapter.lower() if chapter else None
    subject_for_vector = (subject or "").strip().title() or None
    context = ""
    chunks: list = []

    def _db_content(where_clause: str, params: dict, limit: int = 12) -> str:
        try:
            with get_sync_db() as db:
                rows = db.execute(
                    sql_text(
                        f"SELECT content FROM chunks WHERE {where_clause} ORDER BY page_start LIMIT :lim"
                    ),
                    {**params, "lim": limit},
                ).fetchall()
            if rows:
                return "\n\n---\n\n".join(
                    getattr(r, "content", "") for r in rows if getattr(r, "content", "")
                )
        except Exception as e:
            logger.warning(f"DB lookup failed: {e}")
        return ""

    def _db_content_with_chapter_preference(where_clause: str, params: dict, limit: int = 20, chapter_hint: Optional[str] = None) -> str:
        """Fetch chunks from DB, then prefer ones that contain chapter_hint (e.g. 'kinematics') so we get topic-relevant content without heavy RAG."""
        try:
            with get_sync_db() as db:
                rows = db.execute(
                    sql_text(
                        f"SELECT content FROM chunks WHERE {where_clause} ORDER BY page_start LIMIT :lim"
                    ),
                    {**params, "lim": limit},
                ).fetchall()
            if not rows:
                return ""
            contents = [getattr(r, "content", "") for r in rows if getattr(r, "content", "")]
            if chapter_hint and len(chapter_hint) > 1:
                chapter_lower = chapter_hint.lower()
                with_hint = [c for c in contents if chapter_lower in c.lower()]
                if with_hint:
                    return "\n\n---\n\n".join(with_hint[:10])
            return "\n\n---\n\n".join(contents[:10])
        except Exception as e:
            logger.warning(f"DB lookup failed: {e}")
        return ""

    # 1a) Strict: exam + chapter + subject (when chapter given and metadata exists in chunks)
    if norm_chapter:
        context = _db_content(
            "exam = :exam AND LOWER(TRIM(COALESCE(chapter,''))) = :chapter AND (:subject IS NULL OR LOWER(TRIM(COALESCE(subject,''))) = :subject)",
            {"exam": exam, "chapter": norm_chapter, "subject": norm_subject},
            limit=8,
        )

    # 1b) When user asked for a specific chapter/topic: use semantic retrieval first so we get TOPIC-WISE content (not always first N pages)
    if not context and norm_chapter:
        from app.rag.hybrid_rag import hybrid_retrieve
        from app.rag.basic_rag import _format_context
        query = f"{chapter} {exam} {subject or ''} concepts questions numericals. {state['user_query']}"
        chunks = hybrid_retrieve(
            query,
            exam=exam,
            subject=subject_for_vector or subject,
            chapter=None,
            top_k=12,
        )
        if not chunks and (subject_for_vector or subject):
            chunks = hybrid_retrieve(query, exam=exam, subject=None, chapter=None, top_k=12)
        if chunks:
            context = _format_context(chunks[:6])

    # 1c) No chapter or hybrid had no match: get chunks by exam+subject, prefer chunks containing chapter name
    if not context and norm_subject:
        context = _db_content_with_chapter_preference(
            "exam = :exam AND LOWER(TRIM(COALESCE(subject,''))) = :subject",
            {"exam": exam, "subject": norm_subject},
            limit=20,
            chapter_hint=chapter or None,
        )

    # 1d) Last resort from Postgres: exam only
    if not context:
        context = _db_content("exam = :exam", {"exam": exam}, limit=12)

    # 2) Only if still no context: single hybrid retrieval
    if not context:
        from app.rag.hybrid_rag import hybrid_retrieve
        from app.rag.basic_rag import _format_context
        query = f"{chapter or ''} {exam} {subject or ''} {state['user_query']}"
        chunks = hybrid_retrieve(
            query,
            exam=exam,
            subject=subject_for_vector or subject,
            chapter=None,
            top_k=10,
        )
        if not chunks:
            chunks = hybrid_retrieve(query, exam=exam, subject=None, chapter=None, top_k=10)
        if chunks:
            context = _format_context(chunks[:5])
        else:
            return {
                **state,
                "generated_answer": "No content found. Please upload the relevant textbook chapters first.",
                "question_set": [],
            }

    # Step 2: Generate questions at Bloom's level
    instruction = BLOOM_INSTRUCTIONS.get(bloom, BLOOM_INSTRUCTIONS[1]).format(n=n_qs, diff=diff)
    try:
        questions_text = generate_questions(
            content=context, exam=exam, bloom_level=bloom,
            n=n_qs, difficulty=diff, chapter=chapter or "",
        )
    except Exception as e:
        err = str(e)
        logger.error("QGen LLM failed: %s", err)
        if "429" in err or "rate limit" in err.lower():
            raise RuntimeError(
                "Question generation is temporarily limited (rate limit). Please try again in a few minutes."
            ) from e
        raise

    # Step 3: Parse into structured JSON (best effort)
    question_set = []
    try:
        llm = get_llm()
        raw = (PARSE_QS_PROMPT | llm | StrOutputParser()).invoke({
            "text": questions_text[:3000], "chapter": chapter or "", "exam": exam,
        })
        import re as _re
        clean   = _re.sub(r"```(?:json)?|```", "", raw).strip()
        parsed  = json.loads(clean)
        for q in parsed:
            q["id"]             = str(uuid.uuid4())
            q["exam"]           = exam
            q["irt_difficulty"] = estimate_irt_difficulty(
                q.get("text",""), q.get("bloom_level", bloom), q.get("difficulty", diff))
            question_set.append(q)
    except Exception as e:
        logger.warning(f"Question JSON parse failed: {e}")

    # Step 4: Store to PostgreSQL (async via background or sync)
    _save_questions_to_db(question_set, exam, subject, chapter)

    logger.info(
        f"QGen: {len(question_set)} questions | bloom=L{bloom} | diff={diff} | "
        f"exam={exam} chapter={chapter}"
    )

    return {
        **state,
        "generated_answer": questions_text,
        "question_set":     question_set,
        "sources":          [{
            "content":    getattr(c, "content", "")[:300],
            "chapter":    getattr(c, "chapter", ""),
            "topic":      getattr(c, "topic", ""),
            "page_start": getattr(c, "page_start", 0),
            "page_end":   getattr(c, "page_end", 0),
            "score":      round(getattr(c, "score", 0), 3),
            "doc_name":   getattr(c, "doc_name", ""),
        } for c in chunks[:3]],
    }


def _save_questions_to_db(questions: list[dict], exam: str, subject: Optional[str], chapter: Optional[str]):
    """Save generated questions to PostgreSQL questions table (sync, best effort)."""
    if not questions:
        return
    try:
        from app.models.database import get_sync_db
        from sqlalchemy import text
        with get_sync_db() as db:
            for q in questions:
                db.execute(text("""
                    INSERT INTO questions (id, exam, subject, chapter, topic, question_text,
                        question_type, options, correct_answer, explanation,
                        bloom_level, difficulty, irt_difficulty, created_by)
                    VALUES (:id, :exam, :sub, :ch, :topic, :qt, :qtype,
                            :opts, :correct, :expl, :bloom, :diff, :irt, 'ai')
                    ON CONFLICT (id) DO NOTHING
                """), {
                    "id":      q.get("id", str(uuid.uuid4())),
                    "exam":    exam,
                    "sub":     subject or "",
                    "ch":      chapter or q.get("chapter",""),
                    "topic":   q.get("topic",""),
                    "qt":      q.get("text","")[:2000],
                    "qtype":   q.get("type","mcq"),
                    "opts":    json.dumps(q.get("options")) if q.get("options") else None,
                    "correct": q.get("correct",""),
                    "expl":    q.get("explanation",""),
                    "bloom":   q.get("bloom_level", 1),
                    "diff":    q.get("difficulty","medium"),
                    "irt":     q.get("irt_difficulty", 0.0),
                })
            db.commit()
    except Exception as e:
        logger.warning(f"DB save questions failed: {e}")
