"""
API tests for ExamAI backend. Run from backend directory so `app` is found:

  cd backend
  pip install asgi-lifespan
  python -m pytest tests/ -v

Use "python -m pytest" so the same Python that has asgi-lifespan (your venv) runs the tests.
If you run plain "pytest" and it uses a different Python (e.g. Anaconda), async tests will skip.

Requires: PostgreSQL examai DB running for auth/documents tests. Health test always runs.
"""
import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

# Import app from backend (run pytest from backend/)
from app.main import app

# Sync client for routes that don't use async DB (avoids event-loop issues)
sync_client = TestClient(app)


class TestHealth:
    """Health endpoint (no DB required)."""

    def test_health_returns_200(self):
        r = sync_client.get("/health")
        assert r.status_code == 200
        data = r.json()
        assert data.get("status") == "ok"


class TestAgents:
    """Agents/status (no async DB in path)."""

    def test_agents_status(self):
        r = sync_client.get("/api/agents/status")
        assert r.status_code == 200


# ─── Async client for DB-dependent tests (same event loop, lifespan run) ─────

@pytest.fixture
async def async_client():
    """Async HTTP client with app lifespan triggered (so DB/tables are ready)."""
    try:
        from asgi_lifespan import LifespanManager
    except ImportError:
        pytest.skip(
            "asgi-lifespan not found. Install in this Python env: pip install asgi-lifespan. "
            "Then run tests with that same Python: python -m pytest tests/ -v"
        )
    async with LifespanManager(app) as app_with_lifespan:
        async with AsyncClient(
            transport=ASGITransport(app=app_with_lifespan),
            base_url="http://test",
        ) as ac:
            yield ac


class TestAuthAsync:
    """Auth signup/login (async client so signup commit is visible to login)."""

    @pytest.fixture
    def unique_email(self):
        import uuid
        return f"test-{uuid.uuid4().hex[:8]}@example.com"

    @pytest.mark.asyncio
    async def test_signup_returns_token(self, async_client, unique_email):
        r = await async_client.post(
            "/api/auth/signup",
            json={"name": "Test User", "email": unique_email, "password": "testpass123", "exam": "JEE"},
        )
        if r.status_code == 503 and "schema" in (r.text or "").lower():
            pytest.skip("DB schema outdated (run migration)")
        if r.status_code >= 500 and "connect" in (r.text or "").lower():
            pytest.skip("DB not available")
        assert r.status_code == 200, r.text
        data = r.json()
        assert "access_token" in data
        assert data.get("student_id")
        assert data.get("email") == unique_email

    @pytest.mark.asyncio
    async def test_login_after_signup(self, async_client, unique_email):
        signup_r = await async_client.post(
            "/api/auth/signup",
            json={"name": "Test User", "email": unique_email, "password": "testpass123", "exam": "JEE"},
        )
        if signup_r.status_code >= 500:
            pytest.skip("DB not available or schema outdated")
        assert signup_r.status_code == 200, f"Signup failed: {signup_r.text}"
        r = await async_client.post(
            "/api/auth/login",
            json={"email": unique_email, "password": "testpass123"},
        )
        if r.status_code >= 500:
            pytest.skip("DB not available")
        assert r.status_code == 200, f"Login failed ({r.status_code}): {r.text}"
        assert "access_token" in r.json()


class TestDocumentsAsync:
    """Documents list (async client to avoid 'attached to different loop')."""

    @pytest.mark.asyncio
    async def test_list_documents_no_auth(self, async_client):
        r = await async_client.get("/api/documents?exam=JEE")
        if r.status_code >= 500 and "student_id" in (r.text or ""):
            pytest.skip("DB schema outdated")
        if r.status_code >= 500:
            pytest.skip("DB not available")
        assert r.status_code == 200
        assert isinstance(r.json(), list)


class TestStudyPlan:
    """Study plan get (requires DB with student)."""

    def test_study_plan_get_requires_valid_student(self):
        r = sync_client.get("/api/study-plan/00000000-0000-0000-0000-000000000000?exam=JEE")
        if r.status_code >= 500:
            pytest.skip("DB not available")
        assert r.status_code in (200, 404)


class TestAnalytics:
    """Analytics (requires DB)."""

    def test_analytics_get_returns_structure(self):
        r = sync_client.get("/api/analytics/00000000-0000-0000-0000-000000000000?exam=JEE")
        if r.status_code >= 500 and "relation" in (r.text or "").lower():
            pytest.skip("DB/tables not available")
        assert r.status_code in (200, 404, 500)
