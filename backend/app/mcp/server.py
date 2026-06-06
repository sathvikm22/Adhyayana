"""
backend/app/mcp/server.py
──────────────────────────
Phase 6 — MCP (Model Context Protocol) Server

This is the bridge to the multi-agent ecosystem.
ExamAI exposes its capabilities as MCP tools that other agents can call.

From the build plan (Step S2):
  "ExamAI exposes a standardized Agent Interface: AgentCard with
   capabilities, input schema, output schema. This follows the A2A
   (Agent-to-Agent) protocol — your future projects plug in as peer agents."

MCP Tools exposed by ExamAI:
  1. exam_rag          → answer any exam question using all 12 strategies
  2. generate_questions → generate questions at specific Bloom's level
  3. get_mastery_map   → return student's DKT mastery profile
  4. grade_question    → IRT-score a generated question
  5. topic_heat_map    → get year-wise topic frequency data

These tools can be called by:
  - EduAI Pro (Project 2) when it needs exam-specific question generation
  - Programming Tutor (Project 3) for assessment calibration
  - The future Master Supervisor Agent that orchestrates all projects

Run the MCP server:
  python -m app.mcp.server
  
  Or mount on FastAPI:
  from app.mcp.server import mcp_app
  app.mount("/mcp", mcp_app)
"""
from __future__ import annotations
import json
from typing import Optional
from loguru import logger

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp import types
    MCP_AVAILABLE = True
except ImportError:
    logger.warning("mcp package not installed — MCP server unavailable")
    MCP_AVAILABLE = False


# ── MCP Tool Definitions ──────────────────────────────────────────────────────

TOOL_DEFINITIONS = [
    {
        "name":        "exam_rag",
        "description": "Answer any exam question using ExamAI's 12-strategy adaptive RAG pipeline.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string",  "description": "The exam question to answer"},
                "exam":     {"type": "string",  "description": "Target exam (NEET/JEE/UPSC/GATE/CAT)"},
                "subject":  {"type": "string",  "description": "Subject filter (optional)"},
                "strategy": {"type": "string",  "description": "Force specific RAG strategy (optional)"},
            },
            "required": ["question", "exam"],
        },
    },
    {
        "name":        "generate_questions",
        "description": "Generate exam questions at a specific Bloom's taxonomy level.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic":       {"type": "string",  "description": "Topic or chapter to generate from"},
                "exam":        {"type": "string",  "description": "Target exam"},
                "bloom_level": {"type": "integer", "description": "Bloom's level 1-6"},
                "n_questions": {"type": "integer", "description": "Number of questions"},
                "difficulty":  {"type": "string",  "description": "easy|medium|hard"},
            },
            "required": ["topic", "exam"],
        },
    },
    {
        "name":        "get_mastery_map",
        "description": "Return a student's DKT mastery profile across all concepts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string", "description": "Student UUID"},
                "exam":       {"type": "string", "description": "Target exam"},
            },
            "required": ["student_id", "exam"],
        },
    },
    {
        "name":        "topic_heat_map",
        "description": "Get year-wise topic frequency data showing what's trending in recent exams.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "exam":    {"type": "string", "description": "Target exam"},
                "subject": {"type": "string", "description": "Subject filter (optional)"},
            },
            "required": ["exam"],
        },
    },
    {
        "name":        "grade_question",
        "description": "Estimate IRT difficulty parameter for a generated question.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_text": {"type": "string",  "description": "The question text"},
                "bloom_level":   {"type": "integer", "description": "Bloom's level"},
                "difficulty":    {"type": "string",  "description": "easy|medium|hard"},
            },
            "required": ["question_text"],
        },
    },
]


# ── Tool Handlers ─────────────────────────────────────────────────────────────

def handle_exam_rag(args: dict) -> str:
    from app.agents.graph import run_graph
    state = run_graph(
        question=args["question"],
        exam=args.get("exam","NEET"),
        subject=args.get("subject"),
    )
    return json.dumps({
        "answer":   state.get("generated_answer",""),
        "strategy": state.get("rag_strategy_used",""),
        "sources":  [{"chapter":s.get("chapter",""),"page_start":s.get("page_start",0)} for s in state.get("sources",[])[:3]],
    })


def handle_generate_questions(args: dict) -> str:
    from app.agents.nodes.question_gen import question_gen_node
    from app.agents.state import ExamAIState
    stub_state: ExamAIState = {
        "user_query": f"Generate {args.get('n_questions',5)} questions about {args['topic']}",
        "exam":       args.get("exam","NEET"),
        "subject":    None,
        "chapter":    args.get("topic",""),
        "student_id": None, "session_id": None,
        "intent": "QUIZ", "query_type": "", "retrieved_chunks": [],
        "relevance_scores": [], "rag_strategy_used": "", "iteration_count": 0,
        "generated_answer": "", "sources": [], "reflection_score": 0,
        "is_grounded": True, "confidence": 0.0, "has_images": False,
        "page_thumbnails": [], "question_set": [], "mastery_map": {},
        "study_plan": {}, "error_log": [], "fallback_used": False,
        "graded_chunks": [], "max_grade_score": 0.0, "related_topics": [],
    }
    result = question_gen_node(stub_state)
    return json.dumps({
        "questions_text": result.get("generated_answer",""),
        "question_set":   result.get("question_set",[]),
    })


def handle_get_mastery(args: dict) -> str:
    from app.models.database import get_sync_db
    from sqlalchemy import text
    with get_sync_db() as db:
        rows = db.execute(text("""
            SELECT concept_id, mastery_prob FROM mastery_scores
            WHERE student_id=:sid AND exam=:exam
        """), {"sid": args["student_id"], "exam": args.get("exam","NEET")}).fetchall()
    mastery = {r.concept_id: round(r.mastery_prob,3) for r in rows}
    return json.dumps({"mastery_map": mastery, "total_concepts": len(mastery)})


def handle_topic_heat_map(args: dict) -> str:
    from app.rag.temporal_rag import build_topic_heat_map
    data = build_topic_heat_map(args["exam"], args.get("subject"))
    return json.dumps({"heat_map": data[:50]})


def handle_grade_question(args: dict) -> str:
    from app.agents.nodes.question_gen import estimate_irt_difficulty
    diff = estimate_irt_difficulty(
        args.get("question_text",""),
        args.get("bloom_level", 1),
        args.get("difficulty","medium"),
    )
    return json.dumps({"irt_difficulty": diff, "difficulty_label": args.get("difficulty","medium")})


HANDLERS = {
    "exam_rag":            handle_exam_rag,
    "generate_questions":  handle_generate_questions,
    "get_mastery_map":     handle_get_mastery,
    "topic_heat_map":      handle_topic_heat_map,
    "grade_question":      handle_grade_question,
}


# ── MCP Server Setup ──────────────────────────────────────────────────────────

def create_mcp_server():
    """Create and configure the MCP server."""
    if not MCP_AVAILABLE:
        raise RuntimeError("mcp package not installed. Run: pip install mcp")

    server = Server("examai-engine")

    @server.list_tools()
    async def list_tools():
        return [types.Tool(**t) for t in TOOL_DEFINITIONS]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict):
        logger.info(f"MCP tool called: {name} | args={list(arguments.keys())}")
        handler = HANDLERS.get(name)
        if not handler:
            raise ValueError(f"Unknown tool: {name}")
        try:
            result = handler(arguments)
            return [types.TextContent(type="text", text=result)]
        except Exception as e:
            logger.error(f"MCP tool {name} failed: {e}")
            return [types.TextContent(type="text", text=json.dumps({"error": str(e)}))]

    return server


async def run_mcp_stdio():
    """Run MCP server over stdio (for Claude Desktop / MCP client integration)."""
    server = create_mcp_server()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(run_mcp_stdio())
