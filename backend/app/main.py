"""ExamAI Engine — FastAPI entry point (Phase 1–6 unified)"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from app.core.config import settings
from app.models.database import create_all_tables
from app.ingestion.indexer import setup_collections


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("ExamAI Engine starting (Phase 1–6 unified)...")
    if settings.langchain_api_key:
        os.environ["LANGCHAIN_TRACING_V2"] = settings.langchain_tracing_v2
        os.environ["LANGCHAIN_API_KEY"] = settings.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langchain_project
        os.environ["LANGCHAIN_ENDPOINT"] = settings.langchain_endpoint
        logger.info(f"LangSmith: {settings.langchain_project}")
    try:
        await create_all_tables()
        logger.info("Database tables ready")
    except Exception as e:
        logger.warning(f"Database not available (set DATABASE_URL in .env): {e}")
    try:
        setup_collections()
        logger.info("Qdrant collections ready")
    except Exception as e:
        logger.warning(f"Qdrant not available (set QDRANT_URL in .env): {e}")
    # Preload embedding model so first tutor request doesn't wait 30s+ for model load
    try:
        from app.ingestion.embedder import get_model
        get_model()
        logger.info("Embedding model preloaded (tutor first-request will be fast)")
    except Exception as e:
        logger.warning("Embedding model preload skipped: {}", str(e))
    # Preload reranker so first quiz/tutor call doesn't wait for CrossEncoder download
    try:
        from app.rag.reranker import _get_reranker
        _get_reranker()
        logger.info("Reranker preloaded (first retrieval+rerank will be fast)")
    except Exception as e:
        logger.warning("Reranker preload skipped: {}", str(e))
    try:
        from app.agents.graph import get_graph
        get_graph()
        logger.info("LangGraph Phase 5 — 8-agent graph ready")
    except Exception as e:
        logger.warning(f"LangGraph pre-warm failed: {e}")
    yield
    logger.info("ExamAI Engine shutting down")


app = FastAPI(
    title="ExamAI Engine",
    description="Competitive exam prep — 12 RAG strategies · 8 LangGraph agents · IRT · DKT · SM-2",
    version="5.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8080", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app)
    logger.info("Prometheus metrics at /metrics")
except ImportError:
    pass

from app.api.routes import upload, chat, quiz, analytics, study_plan, agents, graph, auth
app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(chat.router)
app.include_router(quiz.router)
app.include_router(analytics.router)
app.include_router(study_plan.router)
app.include_router(agents.router)
app.include_router(graph.router)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "phase": "1-6",
        "rag_strategies": 12,
        "agents": 8,
        "ml_models": ["IRT", "DKT/BKT", "SM-2", "Bloom"],
        "langsmith": bool(settings.langchain_api_key),
        "neo4j": bool(settings.neo4j_uri),
        "gemini": bool(settings.gemini_api_key),
    }
