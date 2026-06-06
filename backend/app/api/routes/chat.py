"""app/api/routes/chat.py — Chat API with streaming + strategy comparison"""
import hashlib
import json
import uuid
from typing import Optional, List

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from openai import RateLimitError, APIError
from loguru import logger

from app.models.database import get_db
from app.models.schemas import ChatRequest, ChatResponse, SourceChunk
from app.agents.graph import run_graph
from app.rag.adaptive_rag import adaptive_rag_stream, classify_query
from app.rag.basic_rag import basic_rag
from app.rag.hybrid_rag import hybrid_rag
from app.rag.hyde_rag import hyde_rag
from app.rag.self_rag import self_rag
from app.rag.crag import crag
from app.rag.fusion_rag import fusion_rag
from app.api.routes.auth import get_current_user_optional
from app.core.redis import get_redis_client
from app.core.config import settings

router = APIRouter(prefix="/api", tags=["Chat"])

def _to_source(s) -> SourceChunk:
    if isinstance(s, dict):
        return SourceChunk(**{k: s.get(k, v) for k, v in
                               {"content":"","chapter":"","topic":"","page_start":0,"page_end":0,"score":0.0,"doc_name":""}.items()})
    return SourceChunk(content=s.content[:400], chapter=s.chapter, topic=s.topic,
                       page_start=s.page_start, page_end=s.page_end,
                       score=round(s.score,3), doc_name=s.doc_name)

def _chat_cache_key(request: ChatRequest) -> str:
    """
    Stable cache key for chat responses.

    Includes question + exam/subject/chapter so different exam modes don't
    collide. Student/session IDs are intentionally excluded so popular
    questions can be shared across students.
    """
    q = (request.question or request.query or "").strip()
    raw = f"{q}|{request.exam}|{request.subject or ''}|{request.chapter or ''}"
    h = hashlib.md5(raw.encode("utf-8")).hexdigest()
    return f"examai:answer:{h}"


async def _get_cached_chat_response(request: ChatRequest) -> Optional[ChatResponse]:
    if not getattr(settings, "use_retrieval_cache", True):
        # Reuse same flag; if retrieval cache is off, skip answer cache too.
        return None
    client = get_redis_client()
    if not client:
        return None
    try:
        key = _chat_cache_key(request)
        data = await client.get(key)
        if not data:
            return None
        obj = json.loads(data)
        return ChatResponse(**obj)
    except Exception as e:
        logger.debug("Chat answer cache get failed: {}", str(e))
        return None


async def _set_cached_chat_response(request: ChatRequest, response: ChatResponse) -> None:
    if not getattr(settings, "use_retrieval_cache", True):
        return
    client = get_redis_client()
    if not client:
        return
    try:
        key = _chat_cache_key(request)
        ttl = getattr(settings, "retrieval_cache_ttl", 3600)
        # ChatResponse is pydantic; use dict() for safe JSON encoding.
        payload = json.dumps(response.model_dump())
        await client.setex(key, ttl, payload)
    except Exception as e:
        logger.debug("Chat answer cache set failed: {}", str(e))


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Full LangGraph pipeline with all 12 RAG strategies + Redis answer cache."""
    question = (request.question or request.query or "").strip()
    if not question:
        raise HTTPException(400, "question or query is required")
    try:
        # Fast path: cache hit
        cached = await _get_cached_chat_response(request)
        if cached is not None:
            return cached

        # Slow path: run full graph
        state = run_graph(
            question=question,
            exam=request.exam,
            subject=request.subject,
            chapter=request.chapter,
            student_id=request.student_id,
            session_id=request.session_id,
        )
        sources = [_to_source(s) for s in state.get("sources", [])]
        answer = state.get("generated_answer", "")
        # Persist chat for logged-in user
        sid = request.student_id
        session_id = request.session_id or "default"
        if sid:
            try:
                await db.execute(
                    text("""
                        INSERT INTO chat_messages (id, student_id, session_id, role, content, exam)
                        VALUES (:id1, :sid, :sess, 'user', :q, :exam)
                    """),
                    {"id1": str(uuid.uuid4()), "sid": sid, "sess": session_id, "q": question[:10000], "exam": request.exam},
                )
                await db.execute(
                    text("""
                        INSERT INTO chat_messages (id, student_id, session_id, role, content, exam)
                        VALUES (:id2, :sid, :sess, 'assistant', :a, :exam)
                    """),
                    {"id2": str(uuid.uuid4()), "sid": sid, "sess": session_id, "a": answer[:50000], "exam": request.exam},
                )
                await db.commit()
            except Exception as e:
                logger.warning("Chat history save failed: %s", e)

        response = ChatResponse(
            answer=answer,
            query_type=state.get("query_type", "unknown"),
            rag_strategy_used=state.get("rag_strategy_used", "agentic"),
            sources=sources,
            iteration_count=state.get("iteration_count", 1),
            has_diagram=state.get("has_images", False),
            page_thumbnails=state.get("page_thumbnails", []),
            confidence_score=state.get("confidence", 0.0),
            related_topics=state.get("related_topics", []),
        )

        # Store in cache for repeated questions
        await _set_cached_chat_response(request, response)
        return response
    except (RateLimitError, APIError) as e:
        msg = str(e)
        if "quota" in msg.lower() or "429" in msg or "insufficient_quota" in msg:
            logger.warning("OpenAI quota/rate limit: %s", msg)
            raise HTTPException(
                503,
                "AI service limit reached. Add OPENAI_API_KEY with credits or set GEMINI_API_KEY in .env for free fallback.",
            )
        logger.error("Chat API error: %s", msg, exc_info=True)
        raise HTTPException(502, "AI service error. Check your API key and quota.")
    except Exception as e:
        msg = str(e)
        if "429" in msg or "quota" in msg.lower() or "insufficient_quota" in msg.lower():
            logger.warning("Chat failed (quota/rate limit): {}", msg)
            raise HTTPException(
                503,
                "AI service limit reached. Add OPENAI_API_KEY with credits or set GEMINI_API_KEY in .env for fallback.",
            )
        logger.error("Chat error: {}", str(e), exc_info=True)
        raise HTTPException(500, msg)

@router.websocket("/chat/stream")
async def chat_stream(websocket: WebSocket):
    """Streaming chat with per-message strategy metadata."""
    await websocket.accept()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data     = json.loads(raw)
                question = data.get("question","").strip()
                exam     = data.get("exam","NEET")
                subject  = data.get("subject")
                if not question:
                    await websocket.send_json({"type":"error","message":"Empty question"})
                    continue
            except json.JSONDecodeError:
                await websocket.send_json({"type":"error","message":"Invalid JSON"}); continue

            qt = classify_query(question)
            LABELS = {"factual":"HyDE+Hybrid","conceptual":"Self-RAG",
                      "numerical":"Hybrid","multi_hop":"Graph+Fusion","visual":"Multimodal"}
            await websocket.send_json({"type":"meta","query_type":qt,
                "strategy":LABELS.get(qt,"Hybrid"),
                "message":f"Routing to {LABELS.get(qt,'Hybrid')} for {qt} question…"})
            async for token in adaptive_rag_stream(question, exam=exam, subject=subject):
                await websocket.send_json({"type":"token","content":token})
            await websocket.send_json({"type":"done"})
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected")
    except Exception as e:
        logger.error("WS error: %s", e)
        try: await websocket.send_json({"type":"error","message":str(e)})
        except Exception: pass

@router.get("/chat/history")
async def get_chat_history(
    session_id: Optional[str] = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    """Return chat history for the logged-in user (and optional session)."""
    if not current_user:
        raise HTTPException(401, "Sign in to view chat history")
    q = """
        SELECT id, session_id, role, content, exam, created_at
        FROM chat_messages WHERE student_id = :sid
    """
    p: dict = {"sid": current_user["id"]}
    if session_id:
        q += " AND session_id = :sess"
        p["sess"] = session_id
    q += " ORDER BY created_at DESC LIMIT " + str(int(limit))
    rows = (await db.execute(text(q), p)).fetchall()
    return [
        {
            "id": str(r.id),
            "session_id": r.session_id,
            "role": r.role,
            "content": r.content,
            "exam": r.exam,
            "created_at": str(r.created_at),
        }
        for r in rows
    ]


@router.get("/chat/strategies")
async def list_strategies():
    return {"phase":"1-4","strategies":[
        {"id":"basic_rag","name":"Basic RAG","phase":1,"best_for":"Baseline dense retrieval"},
        {"id":"hybrid_rag","name":"Hybrid RAG","phase":2,"best_for":"Terminology, exact keywords"},
        {"id":"hyde_rag","name":"HyDE","phase":2,"best_for":"Factual, definition questions"},
        {"id":"self_rag","name":"Self-RAG","phase":2,"best_for":"Explanation, conceptual"},
        {"id":"crag","name":"CRAG","phase":2,"best_for":"Missing content, web fallback"},
        {"id":"fusion_rag","name":"Fusion RAG","phase":2,"best_for":"Multi-concept, high recall"},
        {"id":"graph_rag","name":"Graph RAG","phase":3,"best_for":"Multi-hop, relationships"},
        {"id":"multimodal_rag","name":"Multimodal RAG","phase":3,"best_for":"Diagrams, visual content"},
        {"id":"cag","name":"CAG","phase":3,"best_for":"Chapter study mode, formulas"},
        {"id":"long_context_rag","name":"Long-Context RAG","phase":3,"best_for":"Full paper generation"},
        {"id":"temporal_rag","name":"Temporal RAG","phase":3,"best_for":"Recent years, trends"},
        {"id":"agentic_rag","name":"Agentic RAG","phase":3,"best_for":"All queries, auto-routing"},
    ]}

@router.post("/chat/compare")
async def compare_strategies(request: ChatRequest):
    """Run same question through all Phase 1-2 strategies (eval only)."""
    q, exam, sub = request.question, request.exam, request.subject
    fns = {
        "basic_rag":  lambda: basic_rag(q,exam=exam,subject=sub),
        "hybrid_rag": lambda: hybrid_rag(q,exam=exam,subject=sub),
        "hyde_rag":   lambda: hyde_rag(q,exam=exam,subject=sub),
        "self_rag":   lambda: self_rag(q,exam=exam,subject=sub),
        "fusion_rag": lambda: fusion_rag(q,exam=exam,subject=sub),
        "crag":       lambda: crag(q,exam=exam,subject=sub),
    }
    results = {}
    for name, fn in fns.items():
        try:
            r = fn()
            results[name] = {"answer":r.answer,"num_sources":len(r.sources),
                             "avg_score":round(sum(s.score for s in r.sources)/max(len(r.sources),1),3),
                             "iterations":r.iteration_count,"extra":r.extra}
        except Exception as e:
            results[name] = {"error":str(e)}
    return {"question":q,"exam":exam,"strategies":results}
