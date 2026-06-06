"""app/models/schemas.py — All Pydantic schemas Phase 1-4"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum
from pydantic import BaseModel, Field
import uuid


# ── Enums ─────────────────────────────────────────────────────────────────────

class ExamType(str, Enum):
    NEET  = "NEET"
    JEE   = "JEE"
    UPSC  = "UPSC"
    GATE  = "GATE"
    CAT   = "CAT"
    GRE   = "GRE"
    SSC   = "SSC"
    BANK  = "Banking PO"

class DocType(str, Enum):
    TEXTBOOK   = "textbook"
    PAST_PAPER = "past_paper"
    SYLLABUS   = "syllabus"
    NOTES      = "notes"

class BloomLevel(int, Enum):
    REMEMBER   = 1
    UNDERSTAND = 2
    APPLY      = 3
    ANALYZE    = 4
    EVALUATE   = 5
    CREATE     = 6

class QuestionType(str, Enum):
    MCQ        = "mcq"
    SHORT      = "short"
    NUMERICAL  = "numerical"
    DIAGRAM    = "diagram"
    ASSERTION  = "assertion_reason"

class Difficulty(str, Enum):
    EASY      = "easy"
    MEDIUM    = "medium"
    HARD      = "hard"
    VERY_HARD = "very_hard"


# ── Upload ────────────────────────────────────────────────────────────────────

class UploadConfig(BaseModel):
    exam:     ExamType = ExamType.NEET
    subject:  Optional[str] = None
    doc_type: DocType = DocType.TEXTBOOK
    year:     Optional[int] = None
    chapter:  Optional[str] = None

class DocumentResponse(BaseModel):
    id:          str
    filename:    str
    exam:        str
    subject:     Optional[str]
    status:      str
    chunk_count: int
    page_count:  int
    created_at:  datetime
    class Config:
        from_attributes = True

class DocumentStatusResponse(BaseModel):
    id:          str
    status:      str
    chunk_count: int
    error_msg:   Optional[str]


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    question:   Optional[str] = None   # alias: also accept "query" from frontend
    query:      Optional[str] = None
    exam:       str = "NEET"
    subject:    Optional[str] = None
    chapter:    Optional[str] = None     # Phase 3 CAG trigger
    student_id: Optional[str] = None
    session_id: Optional[str] = None
    strategy:   Optional[str] = None     # Force specific strategy

class SourceChunk(BaseModel):
    content:    str
    chapter:    str = ""
    topic:      str = ""
    page_start: int = 0
    page_end:   int = 0
    score:      float = 0.0
    doc_name:   str = ""

class ChatResponse(BaseModel):
    answer:             str
    query_type:         str = "unknown"
    rag_strategy_used:  str = "adaptive"
    sources:            List[SourceChunk] = []
    iteration_count:    int = 1
    has_diagram:        bool = False
    page_thumbnails:    List[Dict[str, Any]] = []
    confidence_score:   float = 0.0
    related_topics:     List[str] = []


# ── Quiz / Question ────────────────────────────────────────────────────────────

class QuestionGenerateRequest(BaseModel):
    exam:           str = "NEET"
    subject:        Optional[str] = None
    chapter:        Optional[str] = None
    bloom_level:    int = 1              # 1-6
    question_type:  str = "mcq"
    n_questions:    int = 5
    difficulty:     str = "medium"

class QuestionSchema(BaseModel):
    id:             str = Field(default_factory=lambda: str(uuid.uuid4()))
    question_text:  str
    question_type:  str = "mcq"
    options:        Optional[Dict[str, str]] = None  # {"A":..,"B":..,"C":..,"D":..}
    correct_answer: Optional[str] = None
    explanation:    str = ""
    bloom_level:    int = 1
    difficulty:     str = "medium"
    chapter:        str = ""
    topic:          str = ""
    marks:          int = 4
    irt_difficulty: Optional[float] = None

class QuizSubmitRequest(BaseModel):
    student_id:  str
    exam:        str
    responses:   List[Dict[str, Any]]   # [{question_id, correct, time_taken, chapter, topic}]

class QuizSubmitResponse(BaseModel):
    score:          int
    total:          int
    percentage:     float
    correct:        int
    incorrect:      int
    time_taken:     float
    updated_theta:  float


# ── Mock Paper ────────────────────────────────────────────────────────────────

class MockPaperRequest(BaseModel):
    exam:        str = "NEET"
    subject:     Optional[str] = None
    n_questions: int = 90
    task_type:   str = "mock_paper"    # mock_paper|gap_analysis|study_guide

class VersionCompareRequest(BaseModel):
    exam:     str = "NEET"
    subject:  Optional[str] = None
    old_year: int = 2023
    new_year: int = 2024


# ── Analytics ─────────────────────────────────────────────────────────────────

class MasteryMapResponse(BaseModel):
    student_id:  str
    exam:        str
    mastery:     Dict[str, float]   # concept_id → mastery_prob
    updated_at:  datetime

class PerformanceResponse(BaseModel):
    student_id:        str
    exam:              str
    total_attempts:    int
    overall_accuracy:  float
    ability_theta:     float
    weak_topics:       List[str]
    strong_topics:     List[str]
    recent_accuracy:   float       # last 20 questions
    by_chapter:        Dict[str, float]
    by_bloom_level:    Dict[str, float]


# ── Study Plan ────────────────────────────────────────────────────────────────

class StudyPlanRequest(BaseModel):
    student_id:  str
    exam:        str = "NEET"
    exam_date:   Optional[str] = None  # ISO date string
    hours_per_day: float = 4.0
    weak_topics: Optional[List[str]] = None

class StudyPlanResponse(BaseModel):
    student_id:  str
    exam:        str
    plan:        Dict[str, Any]    # Full plan JSON
    created_at:  datetime

class ReviewQueueResponse(BaseModel):
    student_id:      str
    due_today:       List[Dict[str, Any]]
    due_count:       int
    new_count:       int


# ── Graph ─────────────────────────────────────────────────────────────────────

class ConceptMapResponse(BaseModel):
    nodes: List[Dict[str, str]]
    edges: List[Dict[str, str]]

class GraphBuildResponse(BaseModel):
    entities:    int
    chapters:    int
    communities: int
    exam:        str
