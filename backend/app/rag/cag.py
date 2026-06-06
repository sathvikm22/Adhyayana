"""app/rag/cag.py — RAG #11: Cache-Augmented Generation"""
from __future__ import annotations
from typing import Optional
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import RAGResult

_sessions: dict[str, dict] = {}

def load_chapter_content(chapter: str, exam: str, subject: Optional[str] = None) -> str:
    from app.models.database import get_sync_db
    from sqlalchemy import text
    with get_sync_db() as db:
        q = "SELECT content, page_start FROM chunks WHERE chapter = :ch AND exam = :ex"
        params: dict = {"ch": chapter, "ex": exam}
        if subject:
            q += " AND subject = :sub"
            params["sub"] = subject
        q += " ORDER BY page_start LIMIT 200"
        rows = db.execute(text(q), params).fetchall()
    if not rows:
        return ""
    text_parts = [f"[p.{r.page_start}] {r.content}" for r in rows]
    full = "\n\n".join(text_parts)
    max_chars = 100_000
    if len(full) > max_chars:
        full = full[:max_chars]
        logger.warning(f"CAG chapter '{chapter}' truncated to {max_chars} chars")
    logger.info(f"CAG loaded '{chapter}': {len(rows)} chunks, {len(full)} chars")
    return full

def cag(question: str, chapter: str, exam: str = "NEET",
        subject: Optional[str] = None, session_id: str = "default") -> RAGResult:
    key = f"{session_id}:{chapter}:{exam}"
    if key not in _sessions:
        ct = load_chapter_content(chapter, exam, subject)
        _sessions[key] = {"chapter": chapter, "exam": exam, "text": ct,
                           "history": [], "calls": 0}
    sess     = _sessions[key]
    cache_hit = sess["calls"] > 0
    ct        = sess["text"]
    if not ct:
        from app.rag.hybrid_rag import hybrid_rag
        r = hybrid_rag(question, exam=exam, subject=subject)
        r.rag_strategy = "cag_fallback"
        return r
    # Try Gemini first, fall back to GPT-4o
    answer = ""
    if settings.gemini_api_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=settings.gemini_api_key)
            model = genai.GenerativeModel("gemini-1.5-flash",
                system_instruction=f"You are an expert {exam} tutor studying '{chapter}'. Answer using ONLY the provided content. Cite page numbers.")
            hist_text = ""
            for t in sess["history"][-4:]:
                hist_text += f"Student: {t['q']}\nTutor: {t['a']}\n\n"
            prompt = f"CHAPTER: {chapter}\n{'='*40}\n{ct}\n{'='*40}\n{hist_text}Student: {question}"
            resp   = model.generate_content(prompt)
            answer = resp.text
        except Exception as e:
            logger.warning(f"Gemini failed: {e}")
    if not answer:
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
        llm = ChatOpenAI(model="gpt-4o", temperature=0.2, max_tokens=800,
                         openai_api_key=settings.openai_api_key)
        sys_msg = f"You are an expert {exam} tutor for chapter '{chapter}'. Use ONLY the content below.\n\nCHAPTER CONTENT:\n{ct}"
        msgs = [SystemMessage(content=sys_msg)]
        for t in sess["history"][-4:]:
            msgs += [HumanMessage(content=t["q"]), AIMessage(content=t["a"])]
        msgs.append(HumanMessage(content=question))
        answer = llm.invoke(msgs).content
    sess["history"].append({"q": question, "a": answer})
    sess["calls"] += 1
    return RAGResult(question=question, answer=answer, sources=[], rag_strategy="cag",
                     extra={"chapter": chapter, "cache_hit": cache_hit, "calls": sess["calls"],
                            "approx_tokens": len(ct)//4})
