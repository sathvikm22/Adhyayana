"""app/api/routes/analytics.py — Student performance analytics"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.models.database import get_db
from loguru import logger

router = APIRouter(prefix="/api", tags=["Analytics"])

@router.get("/analytics/{student_id}")
async def get_performance(student_id: str, exam: str = "NEET",
                           db: AsyncSession = Depends(get_db)):
    """Full performance report: accuracy by chapter, bloom level, IRT theta."""
    try:
        # Overall stats
        overall = (await db.execute(text("""
            SELECT COUNT(*) AS total, SUM(CASE WHEN correct THEN 1 ELSE 0 END) AS correct_count
            FROM quiz_attempts WHERE student_id=:sid AND exam=:exam
        """), {"sid": student_id, "exam": exam})).fetchone()
        total   = overall.total or 0
        correct = overall.correct_count or 0
        # IRT theta (may be NULL)
        student = (await db.execute(text(
            "SELECT ability_theta FROM students WHERE id=:id"), {"id": student_id})).fetchone()
        theta   = (student.ability_theta if student else None) or 0.0
        # By chapter
        chapter_rows = (await db.execute(text("""
            SELECT chapter, COUNT(*) AS total, SUM(CASE WHEN correct THEN 1 ELSE 0 END) AS correct
            FROM quiz_attempts WHERE student_id=:sid AND exam=:exam AND chapter IS NOT NULL
            GROUP BY chapter ORDER BY total DESC LIMIT 20
        """), {"sid": student_id, "exam": exam})).fetchall()
        by_chapter = {r.chapter: round((r.correct or 0) / max(r.total or 1, 1), 2) for r in chapter_rows}
        # By bloom level
        bloom_rows = (await db.execute(text("""
            SELECT bloom_level, COUNT(*) AS total, SUM(CASE WHEN correct THEN 1 ELSE 0 END) AS correct
            FROM quiz_attempts WHERE student_id=:sid AND exam=:exam AND bloom_level IS NOT NULL
            GROUP BY bloom_level
        """), {"sid": student_id, "exam": exam})).fetchall()
        by_bloom = {f"L{r.bloom_level}": round((r.correct or 0) / max(r.total or 1, 1), 2) for r in bloom_rows}
        # Recent accuracy (last 20)
        recent = (await db.execute(text("""
            SELECT CAST(SUM(CASE WHEN correct THEN 1 ELSE 0 END) AS FLOAT)/NULLIF(COUNT(*),0) AS acc
            FROM (SELECT correct FROM quiz_attempts WHERE student_id=:sid AND exam=:exam
                  ORDER BY created_at DESC LIMIT 20) sub
        """), {"sid": student_id, "exam": exam})).scalar()
        recent = float(recent) if recent is not None else 0.0
        # Weak / strong by chapter accuracy (same as Chapter Performance chart).
        # "Below 5" = accuracy < 50% (5/10) → WEAK; >= 50% → STRONG. Min 2 attempts to qualify.
        chapter_acc_rows = (await db.execute(text("""
            SELECT chapter, COUNT(*) AS total, SUM(CASE WHEN correct THEN 1 ELSE 0 END) AS correct
            FROM quiz_attempts
            WHERE student_id=:sid AND exam=:exam AND chapter IS NOT NULL AND chapter != ''
            GROUP BY chapter
        """), {"sid": student_id, "exam": exam})).fetchall()
        weak_topics = []
        strong_topics = []
        ACCURACY_WEAK_THRESHOLD = 0.5  # below 50% = weak (marks below 5/10)
        MIN_ATTEMPTS = 2
        for r in chapter_acc_rows:
            total = r.total or 0
            correct_count = r.correct or 0
            if total < MIN_ATTEMPTS:
                continue
            accuracy = correct_count / total
            if accuracy < ACCURACY_WEAK_THRESHOLD:
                weak_topics.append(r.chapter)
            else:
                strong_topics.append(r.chapter)
        return {
            "student_id": student_id, "exam": exam,
            "total_attempts": total, "overall_accuracy": round(correct / max(total, 1), 3),
            "ability_theta": round(float(theta), 3), "recent_accuracy": round(recent, 3),
            "weak_topics": weak_topics[:5], "strong_topics": strong_topics[:5],
            "by_chapter": by_chapter, "by_bloom_level": by_bloom,
        }
    except Exception as e:
        logger.error("Analytics error: %s", e)
        raise HTTPException(500, str(e))

@router.get("/analytics/{student_id}/mastery")
async def get_mastery(student_id: str, exam: str = "NEET",
                       db: AsyncSession = Depends(get_db)):
    """Return mastery map for radar chart visualization."""
    rows = (await db.execute(text("""
        SELECT concept_id, mastery_prob FROM mastery_scores
        WHERE student_id=:sid AND exam=:exam ORDER BY mastery_prob DESC
    """), {"sid": student_id, "exam": exam})).fetchall()
    return {"student_id": student_id, "exam": exam,
            "mastery": {r.concept_id: round(r.mastery_prob,3) for r in rows}}

@router.get("/analytics/{student_id}/review-queue")
async def get_review_queue(student_id: str, exam: str = "NEET",
                             db: AsyncSession = Depends(get_db)):
    """SM-2 review queue: what to study today."""
    from app.ml.sm2 import get_due_cards
    due   = await get_due_cards(student_id, exam, db)
    # New items (not yet started)
    new_rows = (await db.execute(text("""
        SELECT DISTINCT topic FROM quiz_attempts
        WHERE student_id=:sid AND exam=:exam AND topic IS NOT NULL
        AND topic NOT IN (SELECT concept_id FROM spaced_repetition WHERE student_id=:sid AND exam=:exam)
        LIMIT 10
    """), {"sid": student_id, "exam": exam})).fetchall()
    return {"student_id": student_id, "due_today": due, "due_count": len(due),
            "new_topics": [r.topic for r in new_rows], "new_count": len(new_rows)}
