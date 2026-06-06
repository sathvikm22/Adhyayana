"""app/rag/long_context_rag.py — RAG #12: Long-Context Map-Reduce"""
from __future__ import annotations
import json
from typing import Optional, Literal
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import RAGResult, get_llm

MAP_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "Create an exam-focused chapter summary as JSON:\n{{\"chapter\":\"...\",\"key_concepts\":[...],\"exam_importance\":\"high|medium|low\",\"typical_questions\":N,\"summary\":\"...\"}}\nOutput ONLY JSON."),
    ("human", "Exam: {exam}\nChapter: {chapter}\nContent:\n{content}"),
])
REDUCE_PAPER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """Generate a balanced {n_questions}-question {exam} mock paper from the chapter summaries.
Requirements: Distribute questions by importance/typical_questions. MCQs have 4 options (A-D) with ONE correct. Include [CHAPTER][BLOOM][DIFFICULTY] tags.
End with ANSWER KEY section.
Format: Q1. [CHAPTER: X][BLOOM: L1][DIFFICULTY: easy]\nQuestion text?\nA) ...\nB) ...\nC) ... ✓\nD) ..."""),
    ("human", "Exam: {exam}\nTotal questions: {n_questions}\n\nChapter Summaries:\n{summaries}"),
])
REDUCE_ANALYSIS_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert {exam} curriculum analyst. Answer the task based on chapter summaries. Be specific and actionable."),
    ("human", "Task: {task}\n\nChapter Summaries:\n{summaries}"),
])

def _get_cached_summary(chapter: str, exam: str) -> Optional[dict]:
    try:
        import redis; r = redis.from_url(settings.redis_url)
        val = r.get(f"csum:{exam}:{chapter}")
        return json.loads(val) if val else None
    except Exception:
        return None

def _cache_summary(chapter: str, exam: str, summary: dict):
    try:
        import redis; r = redis.from_url(settings.redis_url)
        r.setex(f"csum:{exam}:{chapter}", 604_800, json.dumps(summary))
    except Exception:
        pass

def _generate_chapter_summary(chapter: str, exam: str, text: str) -> dict:
    llm = get_llm()
    try:
        raw   = (MAP_PROMPT | llm | StrOutputParser()).invoke(
            {"exam": exam, "chapter": chapter, "content": text[:12000]})
        clean = raw.strip().strip("```json").strip("```").strip()
        return json.loads(clean)
    except Exception:
        return {"chapter": chapter, "key_concepts": [], "exam_importance": "medium",
                "typical_questions": 2, "summary": f"{chapter} — summary unavailable"}

def map_chapters(exam: str, subject: Optional[str] = None) -> list[dict]:
    from app.models.database import get_sync_db
    from sqlalchemy import text
    with get_sync_db() as db:
        q = "SELECT chapter, array_agg(content ORDER BY page_start) AS texts FROM chunks WHERE exam = :exam"
        p: dict = {"exam": exam}
        if subject:
            # Case-insensitive subject filter so "Physics" / "physics" both match
            q += " AND LOWER(TRIM(subject)) = LOWER(TRIM(:sub))"
            p["sub"] = subject.strip()
        q += " GROUP BY chapter ORDER BY chapter"
        rows = db.execute(text(q), p).fetchall()
    summaries = []
    for row in rows:
        ch = row.chapter or "General"
        cached = _get_cached_summary(ch, exam)
        if cached:
            summaries.append(cached)
        else:
            ct = "\n\n".join(row.texts[:20])
            s  = _generate_chapter_summary(ch, exam, ct)
            _cache_summary(ch, exam, s)
            summaries.append(s)
    return summaries

def _fmt_summaries(summaries: list[dict]) -> str:
    return "\n\n".join(
        f"CHAPTER: {s.get('chapter','?')}\n  Importance: {s.get('exam_importance','medium')}\n"
        f"  Typical Qs: {s.get('typical_questions',2)}\n  Concepts: {', '.join(s.get('key_concepts',[])[:6])}\n"
        f"  Summary: {s.get('summary','')}"
        for s in summaries
    )

def long_context_rag(task: str, task_type: str = "mock_paper",
                     exam: str = "NEET", subject: Optional[str] = None,
                     n_questions: int = 90) -> RAGResult:
    summaries = map_chapters(exam, subject)
    if not summaries:
        return RAGResult(question=task, answer="No content found. Upload textbook chapters first.",
                         sources=[], rag_strategy="long_context_rag")
    stext = _fmt_summaries(summaries)
    if task_type == "mock_paper":
        llm = get_llm()
        answer = (REDUCE_PAPER_PROMPT | llm | StrOutputParser()).invoke(
            {"exam": exam, "n_questions": n_questions, "summaries": stext})
    else:
        llm = get_llm()
        answer = (REDUCE_ANALYSIS_PROMPT | llm | StrOutputParser()).invoke(
            {"exam": exam, "task": task, "summaries": stext})
    return RAGResult(question=task, answer=answer, sources=[], rag_strategy="long_context_rag",
                     extra={"chapters": len(summaries), "task_type": task_type})
