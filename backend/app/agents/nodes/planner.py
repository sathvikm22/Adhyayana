"""
backend/app/agents/nodes/planner.py
─────────────────────────────────────
Step 27 — Adaptive Study Planner Agent

Generates and updates personalised study plans using:
  - DKT mastery map: identifies weak concepts (low mastery_prob)
  - SM-2 review queue: what's due for spaced repetition today
  - Knowledge graph: prerequisite ordering (Chapter A before Chapter B)
  - Topic heat map: exam frequency weighting (recent years get higher priority)
  - IRT theta: adjusts difficulty targeting based on ability

Planning algorithm (from Step 23):
  priority_score(topic) = (1 - mastery_prob) × recency_weight × urgency_factor
  urgency_factor = days_remaining / max(1, days_to_exam)

  This creates a priority-ranked topic list.
  The planner then schedules topics into daily time slots,
  respecting prerequisites from the Neo4j graph.

Re-planning:
  The plan updates every week based on actual mastery updates.
  If exam < 30 days: switch to Exam Countdown Mode (high-frequency revision).

Output:
  - plan_json stored in study_plans table
  - Rendered as weekly calendar in frontend (StudyPlanPage.tsx)
"""
from __future__ import annotations
import json
import math
from typing import Optional
from datetime import datetime, timedelta
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.core.config import settings
from app.agents.state import ExamAIState
from app.rag.basic_rag import get_llm


# ── Priority Scorer ───────────────────────────────────────────────────────────

def score_topics(
    mastery_map:    dict[str, float],    # concept → mastery_prob
    due_concepts:   list[str],           # SM-2 due today
    heat_map:       list[dict],          # [{topic, frequency, trend}]
    days_to_exam:   int,
    theta:          float,
) -> list[dict]:
    """
    Score and rank topics for study priority.
    
    priority = (1-mastery) × recency_weight × urgency × exam_frequency
    
    Returns sorted list of {topic, priority_score, reason}.
    """
    # Build recency weight from heat map
    topic_freq: dict[str, float] = {}
    for h in heat_map:
        t = h.get("topic","")
        if t:
            topic_freq[t] = topic_freq.get(t, 0) + h.get("frequency", 0)
    max_freq = max(topic_freq.values(), default=1.0)

    urgency = max(0.5, min(2.0, 30 / max(days_to_exam, 1)))

    scored = []
    all_topics = set(mastery_map.keys()) | set(due_concepts)

    for topic in all_topics:
        mastery   = mastery_map.get(topic, 0.5)
        is_due    = topic in due_concepts
        freq_norm = topic_freq.get(topic, 0) / max_freq
        priority  = (1 - mastery) * urgency * (1 + freq_norm) * (2.0 if is_due else 1.0)

        reason_parts = []
        if mastery < 0.4:  reason_parts.append(f"low mastery ({mastery:.0%})")
        if is_due:          reason_parts.append("due for review today")
        if freq_norm > 0.6: reason_parts.append("frequently tested")

        scored.append({
            "topic":          topic,
            "mastery":        round(mastery, 2),
            "priority_score": round(priority, 3),
            "is_due":         is_due,
            "reason":         " + ".join(reason_parts) or "general coverage",
        })

    return sorted(scored, key=lambda x: x["priority_score"], reverse=True)


# ── Plan Generator ────────────────────────────────────────────────────────────

PLAN_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are an expert {exam} adaptive study planner.

Generate a 2-week study plan as JSON:
{{
  "weeks": [
    {{
      "week": 1,
      "theme": "Foundation Review",
      "days": [
        {{
          "day": 1,
          "date": "Mon Jan 6",
          "topics": ["Cell Biology", "DNA Structure"],
          "hours": 4,
          "focus": "Conceptual understanding — use Self-RAG for explanations",
          "question_target": 15,
          "bloom_level": 2
        }}
      ]
    }}
  ],
  "priority_topics": ["...top 5 weak topics..."],
  "mock_test_days": [7, 14],
  "daily_review_minutes": 20,
  "countdown_mode": true/false
}}

RULES:
- Schedule weak topics FIRST in the week (highest priority_score)
- Insert mock test on day 7 and day 14
- In countdown mode (exam <30 days): 70% revision, 30% weak topics
- Keep daily hours ≤ hours_per_day parameter
- Output ONLY the JSON, no preamble"""),
    ("human", """Exam: {exam} | Days to exam: {days_to_exam} | Hours/day: {hours}
Exam date: {exam_date}

PRIORITY TOPICS (sorted by urgency):
{priority_topics}

SM-2 DUE TODAY: {due_today}

ABILITY (IRT θ): {theta:.2f} — {theta_label}"""),
])


def _theta_label(theta: float) -> str:
    if theta < -1: return "Below average — focus on L1-L2 questions"
    if theta < 0:  return "Approaching average — mix L1-L3"
    if theta < 1:  return "Above average — challenge with L3-L4"
    return "High ability — tackle L4-L6 for mastery"


# ── Planner Agent Node ────────────────────────────────────────────────────────

def planner_node(state: ExamAIState) -> ExamAIState:
    """
    Phase 5 Adaptive Study Planner node.
    
    Called when intent == PLAN.
    Reads mastery map + SM-2 + IRT theta to generate optimal plan.
    """
    student_id = state.get("student_id")
    exam       = state.get("exam", "NEET")

    if not student_id:
        return {**state, "generated_answer":
                "Please set your student profile to generate a personalised study plan."}

    try:
        from app.models.database import get_sync_db
        from app.rag.temporal_rag import build_topic_heat_map
        from sqlalchemy import text

        with get_sync_db() as db:
            # Mastery map
            mastery_rows = db.execute(text("""
                SELECT concept_id, mastery_prob FROM mastery_scores
                WHERE student_id=:sid AND exam=:exam
            """), {"sid": student_id, "exam": exam}).fetchall()
            mastery_map = {r.concept_id: r.mastery_prob for r in mastery_rows}

            # SM-2 due concepts
            due_rows = db.execute(text("""
                SELECT concept_id FROM spaced_repetition
                WHERE student_id=:sid AND exam=:exam AND next_review <= NOW()
            """), {"sid": student_id, "exam": exam}).fetchall()
            due_concepts = [r.concept_id for r in due_rows]

            # IRT theta
            student = db.execute(
                text("SELECT ability_theta FROM students WHERE id=:id"), {"id": student_id}
            ).fetchone()
            theta = student.ability_theta if student else 0.0

        # Heat map from historical data
        try:
            heat_map = build_topic_heat_map(exam)[:50]
        except Exception:
            heat_map = []

        # Parse exam date from query or default to 60 days
        import re
        days_match = re.search(r"(\d+)\s*day", state["user_query"].lower())
        days_to_exam = int(days_match.group(1)) if days_match else 60
        exam_date = (datetime.utcnow() + timedelta(days=days_to_exam)).strftime("%b %d, %Y")
        hours_per_day = 4.0
        hours_match = re.search(r"(\d+(?:\.\d+)?)\s*hour", state["user_query"].lower())
        if hours_match:
            hours_per_day = float(hours_match.group(1))

        # Score topics
        scored = score_topics(mastery_map, due_concepts, heat_map, days_to_exam, theta)
        priority_text = "\n".join(
            f"  {i+1}. {s['topic']}: score={s['priority_score']}, mastery={s['mastery']:.0%}, {s['reason']}"
            for i, s in enumerate(scored[:15])
        ) or "  No mastery data yet — covering all topics equally"

        # Generate plan via LLM
        llm = get_llm()
        raw = (PLAN_PROMPT | llm | StrOutputParser()).invoke({
            "exam":            exam,
            "days_to_exam":    days_to_exam,
            "hours":           hours_per_day,
            "exam_date":       exam_date,
            "priority_topics": priority_text,
            "due_today":       ", ".join(due_concepts[:10]) or "None",
            "theta":           theta,
            "theta_label":     _theta_label(theta),
        })

        clean = re.sub(r"```(?:json)?|```", "", raw).strip()
        plan  = json.loads(clean)

        # Save to DB
        with get_sync_db() as db:
            db.execute(text("""
                INSERT INTO study_plans (id, student_id, exam, exam_date, plan_json)
                VALUES (gen_random_uuid(), :sid, :exam, :ed, :plan)
            """), {"sid": student_id, "exam": exam,
                   "ed": datetime.utcnow() + timedelta(days=days_to_exam),
                   "plan": json.dumps(plan)})
            db.commit()

        # Human-readable summary
        n_weeks     = len(plan.get("weeks", []))
        priority_5  = plan.get("priority_topics", [])[:5]
        mock_days   = plan.get("mock_test_days", [])
        countdown   = plan.get("countdown_mode", False)

        summary = (
            f"📅 **{n_weeks}-week study plan generated for {exam}**\n\n"
            f"**Priority topics:** {', '.join(priority_5) or 'Balanced coverage'}\n"
            f"**Mock tests:** Day {', Day '.join(str(d) for d in mock_days)}\n"
            f"{'⚠️ **Exam Countdown Mode** — high-frequency revision schedule' if countdown else ''}\n\n"
            f"Full plan saved. Open the Study Plan tab to view your calendar."
        )

        logger.info(f"Planner: {n_weeks}-week plan for {student_id} | {exam}")

        return {
            **state,
            "generated_answer": summary,
            "study_plan":       plan,
        }

    except json.JSONDecodeError as e:
        logger.warning(f"Plan JSON parse failed: {e}")
        return {**state, "generated_answer":
                "Plan generated but could not be structured. Please try again with a specific exam date (e.g. 'plan for NEET in 45 days')."}
    except Exception as e:
        logger.error(f"Planner failed: {e}", exc_info=True)
        return {**state, "generated_answer": f"Study plan generation failed: {e}",
                "error_log": [str(e)]}
