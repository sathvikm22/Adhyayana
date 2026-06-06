"""app/models/database.py — All SQLAlchemy models Phase 1-4 + Phase 5-6"""
from contextlib import contextmanager
from datetime import datetime
from typing import AsyncGenerator, Generator
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Text,
    ForeignKey, JSON, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy import create_engine
import uuid

from app.core.config import settings


# ── Base ──────────────────────────────────────────────────────────────────────
class Base(DeclarativeBase):
    pass


# ── Phase 1 Models ────────────────────────────────────────────────────────────

class Document(Base):
    __tablename__ = "documents"
    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id  = Column(UUID(as_uuid=True), ForeignKey("students.id"), nullable=True, index=True)  # owner; null = legacy/shared
    filename    = Column(String(500), nullable=False)
    exam        = Column(String(50), nullable=False, index=True)
    subject     = Column(String(100), nullable=True, index=True)
    doc_type    = Column(String(50), default="textbook")
    year        = Column(Integer, nullable=True, index=True)
    status      = Column(String(50), default="pending")   # pending|processing|done|error
    chunk_count = Column(Integer, default=0)
    page_count  = Column(Integer, default=0)
    error_msg   = Column(Text, nullable=True)
    file_path   = Column(String(500), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Chunk(Base):
    __tablename__ = "chunks"
    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doc_id      = Column(UUID(as_uuid=True), ForeignKey("documents.id"), index=True)
    parent_id   = Column(UUID(as_uuid=True), nullable=True, index=True)
    qdrant_id   = Column(String(100), nullable=True, index=True)
    exam        = Column(String(50), nullable=False, index=True)
    subject     = Column(String(100), nullable=True, index=True)
    chapter     = Column(String(300), nullable=True, index=True)
    topic       = Column(String(300), nullable=True)
    year        = Column(Integer, nullable=True, index=True)
    content     = Column(Text, nullable=False)
    page_start  = Column(Integer, default=0)
    page_end    = Column(Integer, default=0)
    chunk_type  = Column(String(20), default="child")   # child|parent
    token_count = Column(Integer, default=0)
    created_at  = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (Index("ix_chunks_exam_subject", "exam", "subject"),)


class DocumentImage(Base):
    __tablename__ = "document_images"
    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doc_id      = Column(UUID(as_uuid=True), ForeignKey("documents.id"), index=True)
    page_num    = Column(Integer, nullable=False)
    caption     = Column(Text, nullable=True)
    qdrant_id   = Column(String(100), nullable=True)
    exam        = Column(String(50), nullable=True, index=True)
    subject     = Column(String(100), nullable=True)
    chapter     = Column(String(300), nullable=True)
    created_at  = Column(DateTime, default=datetime.utcnow)


# ── Phase 2+ Models ───────────────────────────────────────────────────────────

class Student(Base):
    __tablename__ = "students"
    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name          = Column(String(200), nullable=True)
    email         = Column(String(300), nullable=True, unique=True)
    password_hash = Column(String(255), nullable=True)   # bcrypt; null for legacy
    exam          = Column(String(50), default="NEET", index=True)
    target_year   = Column(Integer, nullable=True)
    ability_theta = Column(Float, default=0.0)   # IRT ability estimate
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id   = Column(UUID(as_uuid=True), ForeignKey("students.id"), index=True)
    exam         = Column(String(50), nullable=False, index=True)
    subject      = Column(String(100), nullable=True)
    question_id  = Column(String(200), nullable=True)
    question     = Column(Text, nullable=True)
    correct      = Column(Boolean, nullable=False)
    time_taken   = Column(Float, nullable=True)       # seconds
    bloom_level  = Column(Integer, nullable=True)      # 1-6
    irt_difficulty = Column(Float, nullable=True)
    chapter      = Column(String(300), nullable=True, index=True)
    topic        = Column(String(300), nullable=True, index=True)
    year         = Column(Integer, nullable=True)
    created_at   = Column(DateTime, default=datetime.utcnow)


class MasteryScore(Base):
    __tablename__ = "mastery_scores"
    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id    = Column(UUID(as_uuid=True), ForeignKey("students.id"), index=True)
    concept_id    = Column(String(300), nullable=False, index=True)
    exam          = Column(String(50), nullable=False, index=True)
    mastery_prob  = Column(Float, default=0.5)
    attempts      = Column(Integer, default=0)
    correct_count = Column(Integer, default=0)
    last_updated  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (UniqueConstraint("student_id", "concept_id", "exam"),)


# ── Phase 4 Models ────────────────────────────────────────────────────────────

class Question(Base):
    __tablename__ = "questions"
    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    exam            = Column(String(50), nullable=False, index=True)
    subject         = Column(String(100), nullable=True, index=True)
    chapter         = Column(String(300), nullable=True, index=True)
    topic           = Column(String(300), nullable=True)
    question_text   = Column(Text, nullable=False)
    question_type   = Column(String(50), default="mcq")  # mcq|short|numerical|diagram
    options         = Column(JSON, nullable=True)          # {"A":"..","B":"..","C":"..","D":".."}
    correct_answer  = Column(String(10), nullable=True)
    explanation     = Column(Text, nullable=True)
    bloom_level     = Column(Integer, default=1)           # 1-6
    difficulty      = Column(String(20), default="medium") # easy|medium|hard|very_hard
    irt_difficulty  = Column(Float, nullable=True)         # b parameter
    irt_discrimination = Column(Float, nullable=True)      # a parameter
    year            = Column(Integer, nullable=True, index=True)  # past paper year
    marks           = Column(Integer, default=4)
    negative_marks  = Column(Float, default=1.0)
    attempt_count   = Column(Integer, default=0)
    correct_rate    = Column(Float, nullable=True)
    source_chunks   = Column(JSON, nullable=True)          # chunk_ids used
    created_by      = Column(String(50), default="ai")     # ai|teacher
    approved        = Column(Boolean, default=False)
    created_at      = Column(DateTime, default=datetime.utcnow)


class StudyPlan(Base):
    __tablename__ = "study_plans"
    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id    = Column(UUID(as_uuid=True), ForeignKey("students.id"), index=True)
    exam          = Column(String(50), nullable=False)
    exam_date     = Column(DateTime, nullable=True)
    plan_json     = Column(JSON, nullable=False)  # Full week-by-week plan
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SpacedRepetitionCard(Base):
    __tablename__ = "spaced_repetition"
    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id    = Column(UUID(as_uuid=True), ForeignKey("students.id"), index=True)
    concept_id    = Column(String(300), nullable=False)
    exam          = Column(String(50), nullable=False)
    interval      = Column(Integer, default=1)           # days until next review
    easiness      = Column(Float, default=2.5)            # SM-2 EF
    repetitions   = Column(Integer, default=0)
    next_review   = Column(DateTime, default=datetime.utcnow, index=True)
    last_quality  = Column(Integer, nullable=True)        # 0-5 quality score
    __table_args__ = (UniqueConstraint("student_id", "concept_id", "exam"),)


# ── Chat history (per-user tutor queries) ─────────────────────────────────────

class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id  = Column(UUID(as_uuid=True), ForeignKey("students.id"), nullable=False, index=True)
    session_id  = Column(String(100), nullable=False, index=True)
    role        = Column(String(20), nullable=False)   # user | assistant
    content     = Column(Text, nullable=False)
    exam        = Column(String(50), nullable=True, index=True)
    created_at  = Column(DateTime, default=datetime.utcnow)


# ── DB Engine + Session ───────────────────────────────────────────────────────

async_engine = create_async_engine(settings.database_url, echo=False, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)

sync_engine = create_engine(settings.database_url_sync, pool_pre_ping=True)
SyncSessionLocal = sessionmaker(bind=sync_engine)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


@contextmanager
def get_sync_db() -> Generator:
    """Sync session for use in Celery tasks, Phase 5 nodes, and non-async contexts."""
    db = SyncSessionLocal()
    try:
        yield db
    finally:
        db.close()


async def create_all_tables():
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
