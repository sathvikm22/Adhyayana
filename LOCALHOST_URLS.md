# Localhost URLs — Adhyayana / ExamAI

All services the app uses and where to check them. **Document processing (pending → done) needs Redis + Qdrant + Celery worker running.**

---

## Steps to run (copy-paste order)

From the **project root** (`Adhyayana/`):

**1. Start Redis** (one terminal; leave open)
```bash
redis-server
```
If port in use: `redis-cli ping` → `PONG` means it’s already running.

**2. Start Qdrant** (one terminal or background)
```bash
docker run -d --name qdrant-examai -p 6333:6333 qdrant/qdrant
```
Check: http://localhost:6333/dashboard

**3. Start PostgreSQL** (if not already running)
```bash
brew services start postgresql@16
# Or Docker: docker run -d -p 5432:5432 -e POSTGRES_USER=examai -e POSTGRES_PASSWORD=examai_pass -e POSTGRES_DB=examai postgres:16
```

**4. Backend env** (once)
```bash
cd backend
cp .env.example .env
# Edit .env: set OPENAI_API_KEY or GEMINI_API_KEY (for LLM); GEMINI_API_KEY for small-doc embeddings; DB URL if needed
cd ..
```

**5. Start Celery worker** (one terminal; leave open)
```bash
./run_celery_worker.sh
```
You should see: `parse_queue`, `embed_queue`, `index_queue` and `celery@... ready`.

**6. Start Backend API** (one terminal; leave open)
```bash
./run_backend.sh
```
Or: `cd backend && uvicorn app.main:app --reload --port 8000`  
Check: http://localhost:8000/health

**7. Start Frontend** (one terminal; leave open)
```bash
cd frontend && npm run dev
```
Open: http://localhost:8080

**8. Use the app**  
Upload a PDF from the dashboard. Status goes **pending → processing → done**. After that, use the tutor/quiz; retrieval uses **exam_chunks_small** (Gemini) and **exam_chunks_large** (BGE-M3) plus reranker when `USE_ADAPTIVE_RETRIEVAL=true`.

**Optional:** Neo4j (for graph RAG / build-graph): see section “Neo4j” below.

---

**If Qdrant dashboard shows 0 points:** Collections are created by the backend on startup; they stay at 0 until the **Celery worker** has processed at least one uploaded PDF. Start Redis, then run `./run_celery_worker.sh`, then upload a document again.

| Service | URL | Port | What to check |
|--------|-----|------|----------------|
| **Frontend** | http://localhost:8080 | 8080 | App UI (dashboard, upload, tutor) |
| **Backend API** | http://localhost:8000 | 8000 | REST API; health: http://localhost:8000/health |
| **Qdrant** (vector DB) | http://localhost:6333 | 6333 | Dashboard: http://localhost:6333/dashboard — collections, points, search |
| **Redis** | redis://localhost:6379 | 6379 | Celery broker + retrieval cache. UI: Redis Commander http://localhost:8081 (run with `host.docker.internal` for Redis on host). |
| **PostgreSQL** | localhost:5432 | 5432 | DB `examai` (no HTTP; use psql or a GUI) |
| **Neo4j** (optional) | bolt://localhost:7687 | 7687 | Browser UI usually http://localhost:7474 |

## Qdrant (why documents stay "pending")

- **REST API base:** http://localhost:6333  
- **Dashboard (collections, points):** http://localhost:6333/dashboard  
- **Collections used:** `exam_chunks`, `exam_parent_chunks`, `exam_chunks_small` (Gemini), `exam_chunks_large` (BGE-M3), `exam_page_images`, `exam_communities`

If Qdrant is not running, the **Celery worker** (which does PDF → chunks → embed → Qdrant) cannot index, and document status stays **pending**. Start Qdrant (e.g. Docker) and the **Celery worker** (see below).

## Making "pending" → "done"

Document status moves from **pending** to **processing** to **done** only when the **Celery worker** runs. It needs:

1. **Redis** running (broker): `redis-server` or Docker.
2. **Qdrant** running: e.g. `docker run -p 6333:6333 qdrant/qdrant`.
3. **Celery worker** started from project root:
   ```bash
   ./run_celery_worker.sh
   ```
   Or from `backend/`: `celery -A tasks.celery_tasks worker --loglevel=info`

After that, uploads are queued to Redis and the worker processes them, updates the DB, and indexes into Qdrant.

**Speed and large PDFs (500–1000 pages):** The pipeline uses **parse_queue → embed_queue → index_queue**. Run **either** the all-in-one worker **or** the three separate workers, not both (to avoid duplicate nodenames and confusion). Small PDFs (≤50 pages) use fast chunking (no tokenizer) so 30-page docs finish in tens of seconds. See **[INGESTION_SPEED.md](INGESTION_SPEED.md)** for architecture and tuning.

## Run order: frontend + backend

After Redis, Qdrant, and Celery workers are running:

1. **Backend** (from project root): `./run_backend.sh` or `cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`
2. **Frontend**: `cd frontend && npm run dev` (e.g. http://localhost:8080)

Upload in the UI goes: browser → backend `/api/upload` → file saved to disk + document row in PostgreSQL (status `pending`) → task to **parse_queue** → workers process → Qdrant + PostgreSQL updated → status `done`.

## How the PDF is stored (vector DB + PostgreSQL)

- **The raw PDF file** is stored on disk (e.g. `/tmp/examai_uploads/<doc_id>_<filename>.pdf`). Only the **extracted text** is chunked and embedded.
- **Qdrant (vector DB)** stores **chunk embeddings**, not the file itself:
  - **Collections:** `exam_chunks` (child chunks: dense + sparse vectors), `exam_parent_chunks` (parent chunks: dense only).
  - Each **point** = one chunk: a vector (embedding) + **payload** (e.g. `content`, `exam`, `subject`, `chapter`, `topic`, `page_start`, `page_end`, `doc_name`, `year`, `chunk_type`).
- **Where to see it:** Open **http://localhost:6333/dashboard** → select collection `exam_chunks` or `exam_parent_chunks` → you can see point count and browse/search points (each point’s payload shows the text snippet and metadata).
- **PostgreSQL** stores: **documents** table (one row per uploaded file: id, filename, exam, status, file_path, …) and **chunks** table (one row per chunk: id, doc_id, content, exam, subject, page range, qdrant_id, …).

## Neo4j: not used during upload

Neo4j is **not** part of the upload/ingestion pipeline. It is used **later** for:
- **Knowledge graph** (concepts, relationships): built from **already-ingested chunks** when you call **POST /api/quiz/build-graph** (e.g. from the quiz/analytics UI).
- **Graph RAG** and **planner** (e.g. prerequisites): when the tutor or quiz uses graph-based retrieval.

So: upload → parse → chunk → embed → **Qdrant + PostgreSQL** only. Neo4j is populated separately (e.g. “Build graph” in the app) and is optional for upload to work.

## File format: PDF only (for now)

- The **upload API** accepts **only PDFs** (`file.filename.endswith(".pdf")`).
- The **parser** (`app/ingestion/parser.py`) only handles **PDF** (PyMuPDF, or Docling/OCR for PDFs). Chunking and embedding run on the text extracted from those PDFs.
- Other formats (Word, images, etc.) would require new parser support and possibly upload validation changes.

---

## Commands to start each service

Run these in separate terminals (or in background). Order: Redis first, then backend + Celery worker. PostgreSQL and Qdrant can be started anytime.

### 1. Redis (required for Celery — document processing)

**Option A — Homebrew (macOS):**
```bash
# Install if needed
brew install redis

# Start Redis (foreground; leave terminal open)
redis-server
```

**Option B — Docker:**
```bash
docker run -d --name redis-examai -p 6379:6379 redis:7-alpine
```

**Check:** `redis-cli ping` → should print `PONG`.  
If `redis-server` says "Address already in use", Redis is already running (e.g. via `brew services start redis`); just use it, no need to start again.

**Redis databases:** The app uses one Redis instance with three logical DBs: **DB 0** = retrieval cache + app cache, **DB 1** = Celery broker, **DB 2** = Celery results. In Redis Commander/Insight, switch to **DB 0** to see retrieval cache keys.

**Why no cache chunks in Redis?** Retrieval cache keys (`examai:retrieval:*`) are created only when a **RAG/chat or quiz request** runs and **misses** the cache; then the backend stores the result for 1 hour (TTL 3600s). If you have not yet sent any tutor chat or quiz that triggered retrieval (with exam/subject), DB 0 will have no `examai:retrieval:*` keys. Send a few chat or quiz requests, then refresh DB 0 and look for keys matching `examai:retrieval:*`.

---

### 2. PostgreSQL (required for app + document/chunk storage)

**Option A — Homebrew (macOS):**
```bash
# Install if needed
brew install postgresql@16
brew services start postgresql@16

# Create user and DB (once)
createuser -s examai 2>/dev/null || true
createdb -O examai examai 2>/dev/null || true
# If your setup uses password (see backend/.env):
# psql -c "ALTER USER examai WITH PASSWORD 'examai_pass';"
```

**Option B — Docker:**
```bash
docker run -d --name postgres-examai -p 5432:5432 \
  -e POSTGRES_USER=examai -e POSTGRES_PASSWORD=examai_pass -e POSTGRES_DB=examai \
  postgres:16-alpine
```

**Check:** `psql -h localhost -U examai -d examai -c "SELECT 1"` (or use a GUI like pgAdmin).

---

### 3. Qdrant (required for vector search — RAG / document chunks)

**Docker (recommended):**
```bash
docker run -d --name qdrant-examai -p 6333:6333 -p 6334:6334 qdrant/qdrant
```

**Check:** open http://localhost:6333/dashboard — you should see collections. Points will stay 0 until the Celery worker processes uploaded PDFs.

---

### 4. Backend API (FastAPI)

From project root:
```bash
./run_backend.sh
```

Runs at http://localhost:8000. Health: http://localhost:8000/health

---

### 5. Celery worker (required for pending → done)

Start **after** Redis (and ideally Qdrant + PostgreSQL) are running. From project root:
```bash
./run_celery_worker.sh
```

Leave this terminal open. When you upload a PDF, the worker will process it and push points into Qdrant (collections will show non-zero points after a successful run). The pipeline uses **PyMuPDF** by default for parsing so the worker doesn’t crash (Docling/EasyOCR can cause SIGABRT if models are missing). Set `USE_DOCLING=1` in the environment to try Docling first.

---

### 6. Neo4j (optional — knowledge graph)

Only if you use graph features. Use a **single** password you’ll remember (e.g. `examai123`).

**Step 1 — stop and remove any existing Neo4j container (so auth is reset):**
```bash
docker stop neo4j-examai 2>/dev/null; docker rm neo4j-examai 2>/dev/null
```

**Step 2 — start Neo4j with a known password (replace `examai123` if you want):**
```bash
docker run -d --name neo4j-examai -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/examai123 \
  neo4j:5-community
```

**Step 3 — in backend `.env`:**
```bash
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=examai123
```
(Use the same password as in `NEO4J_AUTH`.)

**Step 4 — in Neo4j Browser (http://localhost:7474):**
- Connect URL: `neo4j://localhost:7687`
- Username: `neo4j`
- Password: `examai123` (same as in the docker command)

If you get **“Unauthorized”**: the running Neo4j was started with a different password. Do Step 1 and 2 again with your chosen password, then connect with that same password.

**If port 7474 is already in use:** remove the failed container, then run Neo4j on alternate ports:
```bash
docker rm -f neo4j-examai 2>/dev/null
docker run -d --name neo4j-examai -p 7475:7474 -p 7688:7687 \
  -e NEO4J_AUTH=neo4j/examai123 \
  neo4j:5-community
```
- **Browser UI:** http://localhost:7475  
- **Bolt (use this in the Connect form):** `neo4j://localhost:7688` — **must be 7688**, not 7687 (7687 is a different container).
- In `backend/.env`: `NEO4J_URI=bolt://localhost:7688`

**OIDC/OAuth messages in the browser:** If you see "No SSO providers found" or "SSO provider discovery attempt failed" in the Neo4j Browser console, ignore them. They are from SSO discovery and are normal when using username/password. Use the Connect form (URL, username, password) as above.

---

### 7. Frontend (Vite)

From project root:
```bash
cd frontend && npm run dev
```

Runs at http://localhost:8080.

---

## Quick checks

| Service    | Check |
|-----------|--------|
| **Backend** | http://localhost:8000/health |
| **Qdrant**  | http://localhost:6333/dashboard (collections; points > 0 after worker runs) |
| **Redis**   | `redis-cli ping` → `PONG` |
| **PostgreSQL** | `psql -h localhost -U examai -d examai -c "SELECT 1"` |
