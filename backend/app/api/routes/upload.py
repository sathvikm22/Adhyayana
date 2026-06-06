"""app/api/routes/upload.py — PDF upload and document management"""
import os, uuid, shutil
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from loguru import logger
from app.models.database import get_db, Document
from app.models.schemas import DocumentResponse, DocumentStatusResponse
from app.api.routes.auth import get_current_user_optional

router = APIRouter(prefix="/api", tags=["Upload"])
UPLOAD_DIR = "/tmp/examai_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _archive_raw_pdf(file_path: str, doc_id: str, filename: str) -> None:
    """Tier 0: upload raw PDF to S3 (optional; runs in background)."""
    try:
        from app.storage.s3_tiers import upload_raw_pdf
        upload_raw_pdf(file_path, doc_id, filename)
    except Exception as e:
        from loguru import logger
        logger.debug("Tier 0 archive skipped: {}", str(e))


def _is_student_id_missing(e: Exception) -> bool:
    msg = str(e).lower()
    return "student_id" in msg and ("does not exist" in msg or "undefined" in msg)


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    file:       UploadFile = File(...),
    exam:       str = Form("NEET"),
    subject:    Optional[str] = Form(None),
    doc_type:   str = Form("textbook"),
    year:       Optional[str] = Form(None),  # accept "" from frontend; coerce to int below
    chapter:    Optional[str] = Form(None),
    db:         AsyncSession = Depends(get_db),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    if not file.filename or not file.filename.endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")
    year_int: Optional[int] = None
    if year and str(year).strip():
        try:
            year_int = int(str(year).strip())
        except ValueError:
            year_int = None
    doc_id   = str(uuid.uuid4())
    safe_name = f"{doc_id}_{file.filename}"
    file_path = os.path.join(UPLOAD_DIR, safe_name)
    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    student_id = current_user["id"] if current_user else None
    try:
        doc = Document(
            id=uuid.UUID(doc_id), filename=file.filename,
            student_id=uuid.UUID(student_id) if student_id else None,
            exam=exam, subject=subject or None, doc_type=doc_type,
            year=year_int, status="pending", file_path=file_path,
        )
        db.add(doc)
        await db.commit()
        await db.refresh(doc)
    except (ProgrammingError, Exception) as e:
        if _is_student_id_missing(e):
            await db.rollback()
            await db.execute(
                text("""
                    INSERT INTO documents (id, filename, exam, subject, doc_type, year, status, chunk_count, page_count, file_path, created_at, updated_at)
                    VALUES (:id, :filename, :exam, :subject, :doc_type, :year, 'pending', 0, 0, :file_path, NOW(), NOW())
                """),
                {"id": doc_id, "filename": file.filename, "exam": exam, "subject": subject, "doc_type": doc_type, "year": year_int, "file_path": file_path},
            )
            await db.commit()
            row = (await db.execute(text("SELECT id, filename, exam, subject, status, chunk_count, page_count, created_at FROM documents WHERE id=:id"), {"id": doc_id})).fetchone()
            doc = type("Doc", (), {"id": row.id, "filename": row.filename, "exam": row.exam, "subject": row.subject, "status": row.status, "chunk_count": row.chunk_count, "page_count": row.page_count, "created_at": row.created_at})()
        else:
            raise
    try:
        from tasks.celery_tasks import process_document
        from app.core.config import settings
        process_document.apply_async(
            args=[doc_id, file_path, exam, subject or "", doc_type, year_int or 0, chapter or ""],
            queue=settings.celery_queue_parse,
        )
        logger.info("Upload queued: {} | exam={} | doc_id={}", file.filename, exam, doc_id)
        # Tier 0 (S3/Glacier): archive raw PDF in background
        if getattr(settings, "s3_bucket_raw", ""):
            background_tasks.add_task(_archive_raw_pdf, file_path, doc_id, file.filename)
    except ModuleNotFoundError:
        logger.warning(
            "tasks.celery_tasks not found; document saved but not queued. "
            "Run Celery worker from backend/: celery -A tasks.celery_tasks worker --loglevel=info"
        )
    except Exception as e:
        logger.warning("Could not queue document processing: %s", e)
    return DocumentResponse(
        id=str(doc.id), filename=doc.filename, exam=doc.exam,
        subject=doc.subject, status=doc.status,
        chunk_count=getattr(doc, "chunk_count", 0), page_count=getattr(doc, "page_count", 0),
        created_at=doc.created_at,
    )

@router.get("/documents/{doc_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(doc_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("SELECT id, status, chunk_count, error_msg FROM documents WHERE id=:id"),
                               {"id": doc_id})
    row = result.fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    return DocumentStatusResponse(id=str(row.id), status=row.status,
                                   chunk_count=row.chunk_count, error_msg=row.error_msg)

@router.get("/documents")
async def list_documents(
    exam: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    q = "SELECT id, student_id, filename, exam, subject, status, chunk_count, page_count, created_at FROM documents WHERE 1=1"
    p: dict = {}
    if current_user:
        q += " AND (student_id = :student_id OR student_id IS NULL)"
        p["student_id"] = current_user["id"]
    else:
        q += " AND student_id IS NULL"
    if exam:
        q += " AND exam=:exam"
        p["exam"] = exam
    q += " ORDER BY created_at DESC LIMIT 50"
    try:
        rows = (await db.execute(text(q), p)).fetchall()
    except ProgrammingError as e:
        if _is_student_id_missing(e):
            q_legacy = "SELECT id, filename, exam, subject, status, chunk_count, page_count, created_at FROM documents WHERE 1=1"
            if exam:
                q_legacy += " AND exam=:exam"
            q_legacy += " ORDER BY created_at DESC LIMIT 50"
            rows = (await db.execute(text(q_legacy), {"exam": exam} if exam else {})).fetchall()
        else:
            raise
    return [{"id": str(r.id), "filename": r.filename, "exam": r.exam,
             "subject": r.subject, "status": r.status,
             "chunk_count": r.chunk_count, "page_count": r.page_count,
             "created_at": str(r.created_at)} for r in rows]

@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: Optional[dict] = Depends(get_current_user_optional),
):
    try:
        row = (await db.execute(
            text("SELECT id, file_path, student_id FROM documents WHERE id=:id"),
            {"id": doc_id},
        )).fetchone()
    except ProgrammingError as e:
        if _is_student_id_missing(e):
            row = (await db.execute(
                text("SELECT id, file_path FROM documents WHERE id=:id"),
                {"id": doc_id},
            )).fetchone()
            if row:
                row = type("Row", (), {"id": row.id, "file_path": row.file_path, "student_id": None})()
        else:
            raise
    if not row:
        # Idempotent delete: already missing is success (e.g. already deleted or wrong ID)
        await db.execute(text("DELETE FROM chunks WHERE doc_id=:id"), {"id": doc_id})
        await db.commit()
        return {"message": "Document deleted or not found"}
    if current_user and getattr(row, "student_id", None) and str(row.student_id) != current_user["id"]:
        raise HTTPException(403, "You can only delete your own documents")
    if row.file_path and os.path.exists(row.file_path):
        os.remove(row.file_path)
    await db.execute(text("DELETE FROM chunks WHERE doc_id=:id"), {"id": doc_id})
    await db.execute(text("DELETE FROM documents WHERE id=:id"), {"id": doc_id})
    await db.commit()
    return {"message": "Document deleted"}
