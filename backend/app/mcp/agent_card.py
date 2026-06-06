"""
backend/app/mcp/agent_card.py
───────────────────────────────
Phase 6 — A2A Agent Card

The Agent Card is ExamAI's identity in the multi-agent ecosystem.
It describes capabilities, I/O schemas, and connection info
so other agents (EduAI Pro, Programming Tutor, etc.) can discover
and use ExamAI as a specialist service.

From the build plan:
  "ExamAI exposes a standardized Agent Interface: AgentCard with
   capabilities, input schema, output schema. This follows the A2A
   (Agent-to-Agent) protocol."

Serve this at GET /api/agent-card
The Master Supervisor Agent reads this to decide when to route to ExamAI.
"""
from __future__ import annotations

EXAMAI_AGENT_CARD = {
    "agent_id":   "examai-engine-v1",
    "name":       "ExamAI Engine",
    "version":    "1.0.0",
    "description": (
        "Competitive exam preparation specialist agent. "
        "Provides exam-specific Q&A (12 RAG strategies), question generation "
        "(Bloom's taxonomy, IRT), student mastery tracking (DKT), "
        "and adaptive study planning (SM-2 spaced repetition)."
    ),
    "supported_exams": ["NEET","JEE","UPSC","GATE","CAT","GRE","SSC","Banking PO"],
    "capabilities": [
        {
            "name":        "exam_rag",
            "type":        "knowledge_retrieval",
            "description": "Answer exam questions from uploaded textbooks using 12 adaptive RAG strategies",
            "latency_p50": "1.2s",
            "latency_p95": "3.5s",
        },
        {
            "name":        "question_generation",
            "type":        "content_generation",
            "description": "Generate exam questions at any Bloom's taxonomy level (L1-L6) with IRT calibration",
            "latency_p50": "3s",
            "latency_p95": "8s",
        },
        {
            "name":        "mastery_tracking",
            "type":        "assessment",
            "description": "Track student concept mastery using DKT and IRT across any exam topic",
        },
        {
            "name":        "study_planning",
            "type":        "planning",
            "description": "Generate adaptive study plans using DKT mastery + SM-2 spaced repetition",
        },
        {
            "name":        "paper_generation",
            "type":        "content_generation",
            "description": "Generate full balanced exam papers (90 questions) using Long-Context RAG",
            "latency_p50": "45s",
            "latency_p95": "120s",
        },
    ],
    "tools": [
        "exam_rag",
        "generate_questions",
        "get_mastery_map",
        "topic_heat_map",
        "grade_question",
    ],
    "mcp_endpoint":  "http://localhost:8000/mcp",
    "api_endpoint":  "http://localhost:8000/api",
    "api_docs":      "http://localhost:8000/docs",
    "health_check":  "http://localhost:8000/health",
    "author":        "ExamAI Engine",
    "tags":          ["education","exam-prep","RAG","LangGraph","IRT","DKT"],
}


def get_agent_card() -> dict:
    """Return the agent card for this ExamAI instance."""
    return EXAMAI_AGENT_CARD
