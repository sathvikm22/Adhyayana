"""app/ml/irt.py — Item Response Theory (Rasch 1PL + CAT)"""
from __future__ import annotations
import numpy as np
from scipy.optimize import minimize_scalar
from typing import Optional
from loguru import logger

def rasch_prob(theta: float, b: float) -> float:
    """P(correct | student ability θ, item difficulty b)."""
    return 1.0 / (1.0 + np.exp(-(theta - b)))

def update_theta_mle(theta: float, responses: list[int], difficulties: list[float]) -> float:
    """MLE update of student ability after new responses."""
    def neg_ll(th: float) -> float:
        ll = 0.0
        for r, b in zip(responses, difficulties):
            p   = rasch_prob(th, b)
            ll += r * np.log(p + 1e-9) + (1 - r) * np.log(1 - p + 1e-9)
        return -ll
    result = minimize_scalar(neg_ll, bounds=(-4, 4), method="bounded")
    return float(result.x)

def fisher_info(theta: float, b: float) -> float:
    """Fisher information at θ for item with difficulty b."""
    p = rasch_prob(theta, b)
    return p * (1 - p)

def select_next_question(theta: float, question_bank: list[dict]) -> Optional[dict]:
    """CAT: select question with difficulty closest to current ability."""
    if not question_bank:
        return None
    return min(question_bank, key=lambda q: abs(q.get("irt_difficulty", 0.0) - theta))

def estimate_difficulty(correct_rate: float) -> float:
    """Rough difficulty estimate from observed correct rate."""
    rate = max(0.01, min(0.99, correct_rate))
    return -np.log(rate / (1 - rate))

async def update_student_theta(student_id: str, correct: bool, difficulty: float, db) -> float:
    """Update student IRT ability in PostgreSQL and return new theta."""
    from sqlalchemy import text
    row = await db.execute(
        text("SELECT ability_theta FROM students WHERE id = :id"), {"id": student_id})
    row = row.fetchone()
    old_theta = row.ability_theta if row else 0.0
    new_theta = update_theta_mle(old_theta, [int(correct)], [difficulty])
    await db.execute(
        text("UPDATE students SET ability_theta = :t, updated_at = NOW() WHERE id = :id"),
        {"t": round(new_theta, 4), "id": student_id})
    await db.commit()
    return new_theta
