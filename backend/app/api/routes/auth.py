"""app/api/routes/auth.py — Signup and login for students"""
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, EmailStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.database import get_db
from app.core.auth import hash_password, verify_password, create_access_token, decode_token

router = APIRouter(prefix="/api", tags=["Auth"])


async def get_current_user_optional(
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(None),
) -> Optional[dict]:
    """Return current student from JWT if present, else None."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    student_id = decode_token(token)
    if not student_id:
        return None
    row = (await db.execute(
        text("SELECT id, name, email, exam FROM students WHERE id = :id"),
        {"id": student_id},
    )).fetchone()
    if not row:
        return None
    return {"id": str(row.id), "name": row.name, "email": row.email, "exam": row.exam}


class SignUpBody(BaseModel):
    name: str
    email: EmailStr
    password: str
    exam: Optional[str] = "NEET"


class LoginBody(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    student_id: str
    email: str
    name: Optional[str] = None
    exam: Optional[str] = None


@router.post("/auth/signup", response_model=AuthResponse)
async def signup(body: SignUpBody, db: AsyncSession = Depends(get_db)):
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    try:
        existing = await db.execute(
            text("SELECT id FROM students WHERE email = :email"), {"email": body.email}
        )
        if existing.scalar_one_or_none():
            raise HTTPException(400, "Email already registered")
        student_id = str(uuid.uuid4())
        pw_hash = hash_password(body.password)
        await db.execute(
            text("""
                INSERT INTO students (id, name, email, password_hash, exam)
                VALUES (:id, :name, :email, :pw, :exam)
            """),
            {"id": student_id, "name": body.name, "email": body.email, "pw": pw_hash, "exam": body.exam or "NEET"},
        )
        await db.commit()
    except HTTPException:
        raise
    except Exception as e:
        err = str(e).lower()
        if "password_hash" in err or "column" in err or "does not exist" in err:
            raise HTTPException(
                503,
                "Database schema outdated. Run in examai DB: ALTER TABLE students ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);",
            ) from e
        raise HTTPException(500, f"Signup failed: {e}") from e
    token = create_access_token(student_id)
    return AuthResponse(
        access_token=token,
        student_id=student_id,
        email=body.email,
        name=body.name,
        exam=body.exam or "NEET",
    )


@router.post("/auth/login", response_model=AuthResponse)
async def login(body: LoginBody, db: AsyncSession = Depends(get_db)):
    row = (
        await db.execute(
            text("SELECT id, name, email, password_hash, exam FROM students WHERE email = :email"),
            {"email": body.email},
        )
    ).fetchone()
    if not row:
        raise HTTPException(401, "Invalid email or password")
    sid, name, email, pw_hash, exam = row
    if not pw_hash:
        raise HTTPException(401, "Account has no password set. Use signup or reset.")
    if not verify_password(body.password, pw_hash):
        raise HTTPException(401, "Invalid email or password")
    token = create_access_token(str(sid))
    return AuthResponse(
        access_token=token,
        student_id=str(sid),
        email=email,
        name=name,
        exam=exam,
    )


@router.get("/auth/me", response_model=AuthResponse)
async def me(
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(None),
):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Not authenticated")
    token = authorization[7:].strip()
    student_id = decode_token(token)
    if not student_id:
        raise HTTPException(401, "Invalid or expired token")
    row = (
        await db.execute(
            text("SELECT id, name, email, exam FROM students WHERE id = :id"),
            {"id": student_id},
        )
    ).fetchone()
    if not row:
        raise HTTPException(401, "User not found")
    sid, name, email, exam = row
    return AuthResponse(
        access_token=token,
        student_id=str(sid),
        email=email,
        name=name,
        exam=exam,
    )
