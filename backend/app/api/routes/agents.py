"""
backend/app/api/routes/agents.py
──────────────────────────────────
Phase 5-6: Agent management and evaluation endpoints

New routes:
  GET  /api/agents/status         — all agent status + graph info
  POST /api/agents/run-eval       — trigger RAGAS evaluation
  GET  /api/agents/graph-viz      — LangGraph visualization (Mermaid)
  GET  /api/agent-card            — A2A agent card
  GET  /api/agents/langsmith-link — link to LangSmith traces
"""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.database import get_db
from loguru import logger

router = APIRouter(prefix="/api", tags=["Agents"])


@router.get("/agents/status")
async def get_agent_status():
    """Return Phase 5 agent graph status and all 12 RAG strategies."""
    try:
        from app.agents.graph import get_graph
        graph = get_graph()
        nodes = list(graph.nodes) if hasattr(graph, "nodes") else ["supervisor","router","retriever","grade","rewrite","tutor","reflect","quiz_gen","mock_paper","analytics","planner"]
        return {
            "phase":    "5",
            "status":   "operational",
            "agents":   nodes,
            "rag_strategies": 12,
            "strategy_list": [
                "basic_rag","hybrid_rag","self_rag","crag","adaptive_rag",
                "graph_rag","multimodal_rag","hyde_rag","fusion_rag",
                "agentic_rag","cag","long_context_rag",
            ],
            "ml_models": ["IRT (Rasch 1PL)", "SM-2", "BKT", "Bloom's Classifier"],
        }
    except Exception as e:
        return {"status": "degraded", "error": str(e)}


@router.get("/agents/graph-viz")
async def get_graph_visualization():
    """Return LangGraph as Mermaid diagram for documentation."""
    mermaid = """graph TD
    START([User Message]) --> supervisor[Supervisor Agent]
    supervisor -->|DOUBT| router[Router Agent]
    supervisor -->|QUIZ| quiz_gen[Question Gen Agent]
    supervisor -->|MOCK_PAPER| mock_paper[Long-Context RAG]
    supervisor -->|ANALYTICS| analytics[Analytics Agent]
    supervisor -->|PLAN| planner[Planner Agent]
    router --> retriever[Retriever Agent \\n12 RAG strategies]
    retriever --> grade[Grader Agent \\ncross-encoder]
    grade -->|good chunks| tutor[Tutor Agent]
    grade -->|bad chunks| rewrite[Rewriter Agent]
    rewrite --> retriever
    tutor --> reflect{Reflection ≥3?}
    reflect -->|yes| END([Response])
    reflect -->|no| rewrite
    quiz_gen --> END
    mock_paper --> END
    analytics --> END
    planner --> END

    style supervisor fill:#3b82f6,color:#fff
    style retriever fill:#8b5cf6,color:#fff
    style tutor fill:#10b981,color:#fff
    style grade fill:#f59e0b,color:#fff
    style analytics fill:#ef4444,color:#fff
    style planner fill:#06b6d4,color:#fff"""
    return {"mermaid": mermaid}


@router.post("/agents/run-eval")
async def run_evaluation(
    exam:        str = "NEET",
    n_questions: int = 10,
    strategies:  Optional[str] = None,   # comma-separated
    background_tasks: BackgroundTasks = BackgroundTasks(),
):
    """
    Trigger RAGAS evaluation in the background.
    Results logged to MLflow.
    """
    from app.evaluation.ragas_eval import run_full_evaluation

    strat_list = [s.strip() for s in strategies.split(",")] if strategies else None

    def _run():
        try:
            results = run_full_evaluation(
                exam=exam, n_questions=n_questions,
                strategies=strat_list, log_mlflow=True,
            )
            logger.info(f"Eval complete: {results.get('summary','')}")
        except Exception as e:
            logger.error(f"Eval failed: {e}", exc_info=True)

    background_tasks.add_task(_run)
    return {
        "status":      "evaluation started",
        "exam":        exam,
        "n_questions": n_questions,
        "mlflow_ui":   "http://localhost:5001",
        "message":     "Results will be logged to MLflow. Check http://localhost:5001",
    }


@router.get("/agents/run-eval-sync")
async def run_evaluation_sync(exam: str = "NEET", n_questions: int = 5):
    """Synchronous eval (small n_questions only — use async for large runs)."""
    from app.evaluation.ragas_eval import run_full_evaluation
    try:
        results = run_full_evaluation(exam=exam, n_questions=n_questions, log_mlflow=False)
        return results
    except Exception as e:
        raise HTTPException(500, str(e))


@router.get("/agent-card")
async def get_agent_card():
    """A2A Agent Card — describes ExamAI's capabilities for other agents."""
    from app.mcp.agent_card import get_agent_card
    return get_agent_card()


@router.get("/agents/langsmith-link")
async def get_langsmith_link():
    """Return the LangSmith project URL for trace inspection."""
    from app.core.config import settings
    project = settings.langchain_project or "examai-engine"
    return {
        "project":     project,
        "traces_url":  f"https://smith.langchain.com/projects/{project}",
        "message":     "All LangGraph node executions are traced here",
    }


@router.get("/agents/mcp-tools")
async def list_mcp_tools():
    """List all MCP tools available for A2A integration."""
    from app.mcp.server import TOOL_DEFINITIONS
    return {"tools": TOOL_DEFINITIONS, "mcp_endpoint": "http://localhost:8000/mcp"}
