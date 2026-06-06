"""app/api/routes/quiz.py — Quiz generation, paper creation, graph build"""
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.models.database import get_db
from app.models.schemas import (
    QuestionGenerateRequest,
    QuestionSchema,
    MockPaperRequest,
    VersionCompareRequest,
    GraphBuildResponse,
)
from app.agents.nodes.question_gen import question_gen_node
from loguru import logger

router = APIRouter(prefix="/api", tags=["Quiz"])

def _normalize_subject(s: Optional[str]) -> Optional[str]:
    """Normalize subject for matching: strip and title-case so 'physics' matches stored 'Physics'."""
    if not s or not (s := s.strip()):
        return None
    return s.title()


@router.post("/quiz/generate-questions")
async def generate_questions(request: QuestionGenerateRequest, db: AsyncSession = Depends(get_db)):
    """
    Generate questions at a specific Bloom's level using the Question Gen Agent:
    - RAG Fusion over uploaded exam content (past papers + textbooks)
    - Filters by exam, subject, and chapter so questions match uploaded docs.
    """
    try:
        subject = _normalize_subject(request.subject)
        chapter = (request.chapter or "").strip() or None
        user_query = (
            f"Generate {request.n_questions} {request.difficulty} Bloom L{request.bloom_level} exam questions "
            f"for {request.exam} on subject '{subject or ''}' chapter '{chapter or ''}'. "
            f"Use uploaded textbooks and past papers to create new but syllabus-aligned questions."
        )

        state_in = {
            "user_query": user_query,
            "exam": request.exam,
            "subject": subject,
            "chapter": chapter,
        }

        state_out = question_gen_node(state_in)

        questions_text = state_out.get("generated_answer", "")
        raw_question_set = state_out.get("question_set", []) or []

        # Normalize question objects for frontend:
        # - ensure `question` field (Frontend expects q.question)
        # - convert options dict {"A": "...", "B": "..."} → ordered list ["...", "...", ...]
        normalized_questions = []
        for q in raw_question_set:
            if not isinstance(q, dict):
                continue
            q_copy = dict(q)
            # Ensure question text field
            if "question" not in q_copy:
                q_copy["question"] = q_copy.get("text", "")
            # Normalize options to array of strings (for (q.options || []).map)
            opts = q_copy.get("options")
            if isinstance(opts, dict):
                ordered = []
                for key in ["A", "B", "C", "D"]:
                    if key in opts:
                        ordered.append(opts[key])
                # Fallback: any remaining keys in stable order
                if not ordered:
                    ordered = [v for _, v in sorted(opts.items())]
                q_copy["options"] = ordered
            elif opts is None:
                q_copy["options"] = []
            normalized_questions.append(q_copy)

        return {
            "questions_text": questions_text,
            "questions": normalized_questions,
            "exam": request.exam,
            "bloom_level": request.bloom_level,
            "n_questions": request.n_questions,
            "difficulty": request.difficulty,
            "subject": subject,
            "chapter": chapter,
        }
    except Exception as e:
        err_msg = str(e)
        logger.exception("Quiz generate-questions failed: %s", err_msg)
        # Rate limit (e.g. Groq 429) → 503 so client can show "try again later"
        if "429" in err_msg or "rate limit" in err_msg.lower() or "rate_limit" in err_msg.lower():
            raise HTTPException(
                503,
                "Question generation is temporarily limited. Please try again in a few minutes.",
            )
        raise HTTPException(500, err_msg)

@router.post("/quiz/generate-paper")
async def generate_mock_paper(request: MockPaperRequest):
    """Generate subject-wise mock paper using Long-Context RAG. Only uses docs for the given subject."""
    from app.rag.long_context_rag import long_context_rag
    subject = _normalize_subject(request.subject)
    if not subject:
        raise HTTPException(
            400,
            "Subject is required. Enter the subject (e.g. Physics, Chemistry, Mathematics) so the mock paper uses only documents you uploaded for that subject.",
        )
    try:
        r = long_context_rag(task=f"Generate {request.n_questions}-question {request.exam} {subject} paper",
                              task_type=request.task_type, exam=request.exam,
                              subject=subject, n_questions=request.n_questions)
        return {"paper": r.answer, "chapters_processed": r.extra.get("chapters", 0),
                "strategy": r.rag_strategy, "subject": subject}
    except Exception as e:
        raise HTTPException(500, str(e))

@router.post("/quiz/submit", summary="Submit quiz answers and update IRT + SM-2")
async def submit_quiz(
    student_id: str,
    exam: str,
    payload: dict,
    db: AsyncSession = Depends(get_db),
):
    """Process quiz submission: store attempts, update IRT theta, update SM-2 cards."""
    from app.ml.irt import update_student_theta
    from app.ml.sm2 import quality_from_attempt, update_sr_card
    # Frontend sends JSON body as {"responses": [...]}.
    # Accept that shape and default safely if key is missing/wrong type.
    raw_responses = payload.get("responses", [])
    if not isinstance(raw_responses, list):
        raise HTTPException(422, "Field 'responses' must be a list")

    total = len(raw_responses)
    correct_count = 0
    for resp in raw_responses:
        correct   = bool(resp.get("correct", False))
        time_taken = float(resp.get("time_taken", 60))
        difficulty = float(resp.get("irt_difficulty", 0.0))
        chapter    = resp.get("chapter","")
        topic      = resp.get("topic","")
        if correct: correct_count += 1
        await db.execute(text("""
            INSERT INTO quiz_attempts (id, student_id, exam, correct, time_taken,
                irt_difficulty, chapter, topic)
            VALUES (:id, :sid, :exam, :c, :t, :d, :ch, :to)
        """), {"id": str(uuid.uuid4()), "sid": student_id, "exam": exam,
               "c": correct, "t": time_taken, "d": difficulty, "ch": chapter, "to": topic})
        # Update IRT theta
        new_theta = await update_student_theta(student_id, correct, difficulty, db)
        # Update SM-2 for the topic
        if topic:
            q = quality_from_attempt(correct, time_taken)
            await update_sr_card(student_id, topic, exam, q, db)
    await db.commit()
    return {"score": correct_count, "total": total,
            "percentage": round(correct_count/max(total,1)*100, 1)}

@router.post("/quiz/build-graph", response_model=GraphBuildResponse)
async def build_knowledge_graph(
    exam: str = "NEET", subject: Optional[str] = None, limit: int = 500,
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    """Trigger Neo4j knowledge graph construction."""
    from app.ingestion.graph_builder import build_full_graph
    def _run():
        try: build_full_graph(exam=exam, subject=subject, limit=limit)
        except Exception as e: logger.error(f"Graph build failed: {e}")
    background_tasks.add_task(_run)
    return GraphBuildResponse(entities=0, chapters=0, communities=0, exam=exam)

@router.get("/quiz/topic-heatmap")
async def topic_heatmap(exam: str = "NEET", subject: Optional[str] = None):
    """Return topic frequency heatmap for frontend visualization."""
    from app.rag.temporal_rag import build_topic_heat_map
    try:
        return {"data": build_topic_heat_map(exam, subject), "exam": exam}
    except Exception as e:
        raise HTTPException(500, str(e))

@router.post("/quiz/version-compare")
async def version_compare(request: VersionCompareRequest):
    """Compare two syllabus years with VersionRAG."""
    from app.rag.temporal_rag import version_rag_compare
    try:
        r = version_rag_compare(request.exam, request.old_year, request.new_year, request.subject)
        return {"analysis": r.answer, "strategy": r.rag_strategy}
    except Exception as e:
        raise HTTPException(500, str(e))

@router.get("/quiz/concept-map/{concept_name}")
async def concept_map(concept_name: str, exam: str = "NEET"):
    """Return concept map for D3.js visualization."""
    from app.rag.graph_rag import get_concept_map
    try:
        return get_concept_map(concept_name, exam)
    except Exception as e:
        raise HTTPException(500, str(e))
