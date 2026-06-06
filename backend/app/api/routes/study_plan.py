"""app/api/routes/study_plan.py — Adaptive study plan generation"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.models.database import get_db
from loguru import logger

router = APIRouter(prefix="/api", tags=["Study Plan"])

@router.post("/study-plan/generate")
async def generate_study_plan(
    student_id: str, exam: str = "NEET",
    exam_date: Optional[str] = None, hours_per_day: float = 4.0,
    db: AsyncSession = Depends(get_db),
):
    """Generate adaptive study plan using mastery map + SM-2 + knowledge graph."""
    from langchain_openai import ChatOpenAI
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.output_parsers import StrOutputParser
    from app.core.config import settings
    import json

    # Fetch mastery data
    mastery_rows = (await db.execute(text("""
        SELECT concept_id, mastery_prob FROM mastery_scores
        WHERE student_id=:sid AND exam=:exam ORDER BY mastery_prob ASC LIMIT 20
    """), {"sid": student_id, "exam": exam})).fetchall()
    mastery_text = "\n".join(f"  {r.concept_id}: {r.mastery_prob:.2f}" for r in mastery_rows) or "  No data yet"

    # Fetch SM-2 due topics
    due_rows = (await db.execute(text("""
        SELECT concept_id, next_review FROM spaced_repetition
        WHERE student_id=:sid AND exam=:exam AND next_review<=NOW() LIMIT 10
    """), {"sid": student_id, "exam": exam})).fetchall()
    due_text = ", ".join(r.concept_id for r in due_rows) or "None due"

    PLAN_PROMPT = ChatPromptTemplate.from_messages([
        ("system", """You are an expert adaptive study planner for {exam}.
Generate a structured 2-week study plan as JSON with this format:
{{"weeks": [{{"week": 1, "days": [{{"day": 1, "date": "...", "topics": ["..."], "hours": X, "focus": "..."}}]}}],
  "priority_topics": [...], "mock_test_days": [...]}}
Output ONLY the JSON."""),
        ("human", "Exam: {exam}\nExam date: {ed}\nHours/day: {h}\n\nWeak topics (low mastery):\n{mastery}\n\nDue for review: {due}"),
    ])
    try:
        llm   = ChatOpenAI(model="gpt-4o-mini", temperature=0.2, max_tokens=1500,
                           openai_api_key=settings.openai_api_key)
        raw   = (PLAN_PROMPT | llm | StrOutputParser()).invoke({
            "exam": exam, "ed": exam_date or "TBD", "h": hours_per_day,
            "mastery": mastery_text, "due": due_text,
        })
        import re
        clean = re.sub(r"```(?:json)?|```","",raw).strip()
        plan  = json.loads(clean)
    except Exception as e:
        logger.warning(f"Plan JSON parse failed: {e}")
        plan = {"weeks": [], "priority_topics": [], "error": str(e)}

    # Store plan
    import uuid as _uuid
    await db.execute(text("""
        INSERT INTO study_plans (id, student_id, exam, plan_json)
        VALUES (:id, :sid, :exam, :plan)
        ON CONFLICT DO NOTHING
    """), {"id": str(_uuid.uuid4()), "sid": student_id, "exam": exam,
           "plan": json.dumps(plan)})
    await db.commit()
    return {"student_id": student_id, "exam": exam, "plan": plan}

@router.get("/study-plan/{student_id}")
async def get_study_plan(student_id: str, exam: str = "NEET",
                          db: AsyncSession = Depends(get_db)):
    """Retrieve most recent study plan."""
    import json
    row = (await db.execute(text("""
        SELECT plan_json, created_at FROM study_plans
        WHERE student_id=:sid AND exam=:exam ORDER BY created_at DESC LIMIT 1
    """), {"sid": student_id, "exam": exam})).fetchone()
    if not row:
        return {"message": "No plan found. Generate one first.", "plan": None}
    return {"student_id": student_id, "exam": exam,
            "plan": json.loads(row.plan_json) if isinstance(row.plan_json, str) else row.plan_json,
            "created_at": str(row.created_at)}
