"""app/ml/sm2.py — SM-2 Spaced Repetition Algorithm"""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Optional
from loguru import logger

def sm2_update(interval: int, easiness: float, repetitions: int, quality: int):
    """
    SM-2 update step.
    quality: 0-5 (0=blackout, 3=correct with effort, 5=perfect)
    Returns: (new_interval_days, new_easiness, new_repetitions)
    """
    if quality < 3:
        return 1, max(1.3, easiness - 0.8), 0
    new_ef = easiness + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    new_ef = max(1.3, new_ef)
    if repetitions == 0:
        new_interval = 1
    elif repetitions == 1:
        new_interval = 6
    else:
        new_interval = round(interval * new_ef)
    return new_interval, round(new_ef, 2), repetitions + 1

def quality_from_attempt(correct: bool, time_taken: float, expected_time: float = 60.0) -> int:
    """Convert correctness + speed to quality score 0-5."""
    if not correct:
        return 1 if time_taken < expected_time * 0.5 else 0
    ratio = time_taken / max(expected_time, 1)
    if ratio < 0.5:   return 5
    if ratio < 0.75:  return 4
    if ratio < 1.25:  return 3
    return 3

async def update_sr_card(student_id: str, concept_id: str, exam: str,
                          quality: int, db) -> dict:
    """Update spaced repetition card in PostgreSQL."""
    from sqlalchemy import text
    row = await db.execute(
        text("SELECT interval, easiness, repetitions FROM spaced_repetition "
             "WHERE student_id=:sid AND concept_id=:cid AND exam=:exam"),
        {"sid": student_id, "cid": concept_id, "exam": exam})
    row = row.fetchone()
    if row:
        interval, ef, reps = row.interval, row.easiness, row.repetitions
    else:
        interval, ef, reps = 1, 2.5, 0
    new_int, new_ef, new_reps = sm2_update(interval, ef, reps, quality)
    next_review = datetime.utcnow() + timedelta(days=new_int)
    await db.execute(text("""
        INSERT INTO spaced_repetition (id, student_id, concept_id, exam, interval, easiness, repetitions, next_review, last_quality)
        VALUES (gen_random_uuid(), :sid, :cid, :exam, :i, :ef, :r, :nr, :q)
        ON CONFLICT (student_id, concept_id, exam)
        DO UPDATE SET interval=:i, easiness=:ef, repetitions=:r, next_review=:nr, last_quality=:q
    """), {"sid": student_id, "cid": concept_id, "exam": exam,
           "i": new_int, "ef": new_ef, "r": new_reps, "nr": next_review, "q": quality})
    await db.commit()
    return {"interval_days": new_int, "next_review": next_review.isoformat()}

async def get_due_cards(student_id: str, exam: str, db) -> list[dict]:
    """Get concepts due for review today."""
    from sqlalchemy import text
    rows = await db.execute(text("""
        SELECT concept_id, interval, easiness, repetitions, next_review
        FROM spaced_repetition
        WHERE student_id=:sid AND exam=:exam AND next_review <= NOW()
        ORDER BY next_review ASC LIMIT 30
    """), {"sid": student_id, "exam": exam})
    return [{"concept_id": r.concept_id, "interval": r.interval,
             "next_review": str(r.next_review)} for r in rows.fetchall()]
