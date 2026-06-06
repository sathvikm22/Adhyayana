# Adhyayana (ExamAI Engine)

Adaptive exam-prep platform for competitive exams (NEET, JEE, UPSC, GATE). Students upload textbook PDFs, ask doubts through a RAG-backed tutor, generate Bloom's-level quizzes and mock papers, and track mastery with IRT + spaced repetition.

Built as a full-stack system design project: async ingestion pipeline, multi-strategy retrieval, LangGraph agent orchestration, and a React frontend.

**Repo:** https://github.com/sathvikm22/Adhyayana

---

## Problem

Competitive exam prep involves large PDF corpora, mixed question types (factual, numerical, conceptual, diagram-based), and the need to adapt to individual weak areas. A single retrieval strategy and a single embedding model do not cover all of this well.

## Approach

Split the problem into three layers:

1. **Ingestion** — parse PDFs asynchronously, chunk with parent/child hierarchy, embed with model routing by document size, index into Qdrant + PostgreSQL.
2. **Retrieval** — tiered cache → BM25 keyword filter → dual-vector search (Gemini for small docs, BGE-M3 for large) → rerank → strategy-specific RAG.
3. **Orchestration** — 8-node LangGraph routes user intent (doubt, quiz, mock paper, analytics, study plan) and picks the right RAG path per query type.

```mermaid
flowchart LR
  subgraph ingest [Ingestion]
    PDF[PDF Upload] --> Celery[Celery Workers]
    Celery --> PG[(PostgreSQL)]
    Celery --> QD[(Qdrant)]
    Celery --> S3[(S3 Tier 0/1)]
  end

  subgraph tutor [Tutor Path]
    Q[User Query] --> LG[LangGraph 8-Agent]
    LG --> AR[Agentic RAG]
    AR --> Cache[(Redis Cache)]
    AR --> BM25[PG Full-Text]
    AR --> Vec[Hybrid Vector Search]
    Vec --> LLM[Groq / Gemini]
  end

  PDF --> Q
```

---

## Tech Stack

| Layer | Choices |
|-------|---------|
| API | FastAPI, Pydantic, SQLAlchemy (async + sync) |
| Frontend | React 18, Vite, TanStack Query, Zustand, Tailwind, Recharts |
| Task queue | Celery + Redis (3 queues: parse, embed, index) |
| Vector DB | Qdrant (dense + sparse hybrid, multiple collections) |
| Relational DB | PostgreSQL (`examai` DB — documents, chunks, users, quiz attempts, mastery) |
| Graph DB | Neo4j (concept/relationship extraction from chunks) |
| Cache | Redis — Celery broker, retrieval cache, chat answer cache, chapter summaries |
| Object storage | AWS S3 (optional Tier 0 raw PDFs, Tier 1 chunk metadata) |
| Orchestration | LangChain + LangGraph |
| LLMs | Groq (primary), Gemini (fallback + small-doc embeddings), Ollama (local fallback) |
| Embeddings | BGE-M3 (1024-d dense + sparse), Gemini embedding-001 (3072-d), optional Snowflake Arctic |
| ML | IRT (Rasch 1PL), SM-2 spaced repetition, Bloom taxonomy classifier, DKT scaffold |
| Observability | LangSmith (optional), Prometheus `/metrics`, MLflow + RAGAS eval hooks |

---

## What Is Implemented

### 1. PDF Ingestion Pipeline

- `POST /api/upload` — accepts PDF + metadata (exam, subject, chapter, year, doc_type)
- Celery 3-stage pipeline: **parse → embed → index** on separate queues
- Parsing via PyMuPDF/Docling; token-aware chunking for large docs (>50 pages)
- Parent/child chunks (512 / 2048 tokens) with SHA256 dedup within a document
- Adaptive embedding: docs < 100 pages → Gemini 3072-d (`exam_chunks_small`); larger docs → BGE-M3 1024-d (`exam_chunks_large`)
- Qdrant upsert + PostgreSQL bulk insert; optional ColPali image indexing for diagram queries
- Optional S3 Tier 0 (raw PDF) and Tier 1 (chunk metadata JSON)
- Per-user document ownership via JWT auth

### 2. Tutor Bot (12 RAG Strategies)

Routed through an **Agentic RAG** sub-graph inside the main LangGraph:

| Strategy | File | Used for |
|----------|------|----------|
| Hybrid RAG | `hybrid_rag.py` | Factual, numerical (default) |
| Self-RAG | `self_rag.py` | Conceptual |
| HyDE | `hyde_rag.py` | Factual streaming path |
| CRAG | `crag.py` | Low-relevance fallback (optional Tavily web) |
| Fusion RAG | `fusion_rag.py` | Multi-hop (chosen over Graph RAG for latency) |
| Graph RAG | `graph_rag.py` | Neo4j traversal (available, not default hot path) |
| Multimodal RAG | `multimodal_rag.py` | Diagram / visual queries (ColPali + optional GPT-4o) |
| CAG | `cag.py` | Chapter-focused numerical/formula queries |
| Long-Context RAG | `long_context_rag.py` | Mock papers (map-reduce over chapter summaries) |
| Temporal RAG | `temporal_rag.py` | Year/syllabus comparison, topic heatmaps |
| Basic RAG | `basic_rag.py` | Baseline dense retrieval |
| Adaptive retrieval | `adaptive_retrieval.py` | Tiered: Redis → BM25 → dual-vector → rerank |

**Tiered retrieval pipeline:** query rewrite → Redis exact cache → semantic cache (cosine ≥ 0.92) → PostgreSQL FTS (BM25) → Qdrant vector search on candidate subset → BGE reranker.

**Endpoints:** `POST /api/chat`, `WS /api/chat/stream`, chat history persisted per user.

### 3. LangGraph Agent Orchestration (8 agents)

Main graph (`app/agents/graph.py`):

```
Supervisor → Router → Retriever → Grade → (Rewrite loop) → Tutor → Reflect
           ↘ Quiz Gen
           ↘ Mock Paper (long-context RAG)
           ↘ Analytics
           ↘ Planner (Neo4j prerequisites)
```

Intent detection is keyword-based (fast path). Query classification defaults to rule-based (`use_llm_router=false`).

### 4. Quiz & Mock Paper Generation

- `POST /api/quiz/generate-questions` — Bloom-level MCQs with IRT difficulty estimates
- `POST /api/quiz/generate-paper` — full mock paper via long-context map-reduce
- `POST /api/quiz/build-graph` — background Neo4j knowledge graph build from chunks
- `GET /api/quiz/concept-map/{concept}` — concept map for mind-map UI
- `POST /api/quiz/submit` — record attempts, update IRT θ and SM-2 cards
- Bloom levels: Remember → Create (6 levels) with level-specific generation prompts

### 5. Analytics & Adaptive Learning

- IRT (Rasch 1PL) — updates student ability θ per quiz submission
- SM-2 spaced repetition — review queue with due-today concepts
- Mastery map per concept (`exam:chapter:topic`)
- Analytics dashboard: chapter accuracy bars, weak/strong topics, review queue
- Study plan generation with Neo4j prerequisite ordering

### 6. Auth & Multi-Tenancy

- JWT signup/login (`/api/auth/signup`, `/api/auth/login`)
- Documents, chat history, quiz attempts scoped to `student_id`
- Protected frontend routes

### 7. Frontend (React)

| Route | Page | Status |
|-------|------|--------|
| `/` | Dashboard — PDF upload, document library | Done |
| `/tutor` | RAG tutor chat with strategy badges | Done |
| `/quiz` | Question gen + mock paper + self-eval submit | Done |
| `/analytics` | Performance charts, mastery, review queue | Done |
| `/mind-map` | Neo4j concept map visualization | Done |
| `/plan` | Adaptive study plan | Built, not in sidebar nav |
| `/login`, `/signup` | Auth | Done |
| Agents page | Graph viz, RAGAS eval, agent card | Built, route removed from nav |

### 8. Observability & Evaluation

- Prometheus metrics at `/metrics`
- LangSmith tracing when `LANGCHAIN_API_KEY` is set
- RAGAS evaluation endpoint (`POST /api/agents/run-eval`)
- MLflow tracker scaffold for experiment logging
- MCP server (`app/mcp/server.py`) exposing tools for agent-to-agent integration

### 9. Tests

- `backend/tests/test_api.py` — health, agents status, auth signup/login, documents (requires PostgreSQL)
- Frontend vitest setup (minimal example tests)

---

## Partially Implemented / Known Gaps

| Area | Current state |
|------|---------------|
| **DKT (Deep Knowledge Tracing)** | Code scaffold in `app/ml/dkt.py`; `pykt` not in requirements. Falls back to BKT heuristic. Needs training data. |
| **ColPali multimodal** | `colpali-engine` omitted from requirements (build issues). Image RAG degrades gracefully when missing. |
| **FlagEmbedding sparse vectors** | Optional install; code falls back to dense-only via sentence-transformers. |
| **Document-level dedup** | Same PDF uploaded twice creates duplicate chunks. Only within-doc SHA256 dedup exists. |
| **Graph RAG in hot path** | Implemented but Fusion RAG used for multi-hop to keep latency down. |
| **Cross-encoder grading in agentic loop** | Skipped in grade step for demo speed; uses retrieval scores instead. |
| **MCP server** | Implemented as standalone module; not mounted on main FastAPI app by default. |
| **MLflow production tracking** | Scaffold only; not wired to live traffic. |
| **Study Plan page** | Backend + `PlanPage.tsx` exist; sidebar nav entry removed (accessible at `/plan`). |
| **AWS S3** | Optional — ingestion works without buckets configured. |
| **CI/CD** | No GitHub Actions pipeline yet. |
| **Docker Compose** | Services documented individually; no single compose file for full stack. |

---

## Future Work

1. Document content-hash dedup at upload time
2. Train DKT/AKT on accumulated quiz response data (10k+ interactions)
3. Docker Compose for Postgres + Qdrant + Redis + Neo4j + workers
4. Cross-encoder grading in the agentic RAG loop (config flag)
5. Re-enable Graph RAG for multi-hop with latency budget / caching
6. Full ColPali + vision LLM path for scanned textbook diagrams
7. GitHub Actions CI (lint, pytest, frontend build)
8. Rate limiting and API key rotation for production deploy
9. Glacier lifecycle on S3 Tier 0 for cost optimization at scale

---

## Project Structure

```
Adhyayana/
├── backend/
│   ├── app/
│   │   ├── api/routes/     # upload, chat, quiz, analytics, study_plan, auth, agents
│   │   ├── agents/         # LangGraph graph + node implementations
│   │   ├── rag/            # 12 RAG strategy modules
│   │   ├── ingestion/      # parser, chunker, embedder, indexer, graph_builder
│   │   ├── ml/             # IRT, SM-2, Bloom, DKT
│   │   ├── storage/        # S3 tier helpers
│   │   ├── evaluation/     # RAGAS, MLflow
│   │   └── mcp/            # MCP server + agent card
│   ├── tasks/              # Celery tasks (parse, embed, index)
│   └── tests/
├── frontend/               # React + Vite SPA
├── run_backend.sh
├── run_frontend.sh
├── run_celery_*.sh         # Per-queue Celery workers
├── SETUP.md                # Database and migration details
├── TESTING.md              # Manual test checklist
└── RETRIEVAL_AND_STORAGE_TIERS.md
```

---

## Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL (database: `examai`)
- Redis
- Qdrant
- Neo4j 5 (optional, for knowledge graph / mind maps)
- API keys: `GROQ_API_KEY` (recommended), `GEMINI_API_KEY` (fallback + embeddings)

---

## Local Setup

### 1. Clone and configure

```bash
git clone https://github.com/sathvikm22/Adhyayana.git
cd Adhyayana
```

Create `backend/.env` (never commit this file):

```env
DATABASE_URL=postgresql+asyncpg://examai:examai_pass@localhost:5432/examai
DATABASE_URL_SYNC=postgresql+psycopg2://examai:examai_pass@localhost:5432/examai
QDRANT_URL=http://localhost:6333
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=examai_neo4j
GROQ_API_KEY=your_groq_key
GEMINI_API_KEY=your_gemini_key
JWT_SECRET_KEY=change-me-in-production
```

### 2. Start infrastructure

```bash
# Neo4j (optional)
docker run --name examai-neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/examai_neo4j neo4j:5

# Ensure Postgres, Redis, Qdrant are running on default ports
```

### 3. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Tables are auto-created on first startup.

### 4. Celery workers (required for PDF ingestion)

```bash
# From project root, in separate terminals:
./run_celery_parse_worker.sh
./run_celery_embed_worker.sh
./run_celery_index_worker.sh
```

### 5. Frontend

```bash
cd frontend
npm install
npm run dev
# → http://localhost:8080 (proxies /api to :8000)
```

### 6. Verify

```bash
curl http://localhost:8000/health
# {"status":"ok","rag_strategies":12,"agents":8,...}
```

See [SETUP.md](./SETUP.md) for database migrations and [TESTING.md](./TESTING.md) for page-by-page manual tests.

---

## API Overview

| Area | Endpoints |
|------|-----------|
| Auth | `POST /api/auth/signup`, `POST /api/auth/login` |
| Upload | `POST /api/upload`, `GET /api/documents`, `DELETE /api/documents/{id}` |
| Chat | `POST /api/chat`, `WS /api/chat/stream`, `GET /api/chat/history` |
| Quiz | `POST /api/quiz/generate-questions`, `generate-paper`, `build-graph`, `submit` |
| Analytics | `GET /api/analytics/{id}`, `.../mastery`, `.../review-queue` |
| Study plan | `POST /api/study-plan/generate`, `GET /api/study-plan/{student_id}` |
| Agents | `GET /api/agents/status`, `graph-viz`, `agent-card`, `POST run-eval` |
| Health | `GET /health`, `GET /metrics` |

---

## Design Decisions (Interview Notes)

**Why dual embedding spaces?** Small textbooks (< 100 pages) fit Gemini's 3072-d space with higher semantic quality. Large corpora need BGE-M3's efficient 1024-d + sparse hybrid at scale.

**Why Redis for four things?** Separate logical uses (Celery transport, retrieval cache, answer cache, chapter summaries) on different DB indices. Same instance, different key namespaces — keeps infra simple for a demo, partitionable in production.

**Why Fusion over Graph RAG for multi-hop?** Neo4j traversal adds 200–500ms+ per hop. Fusion RAG (multi-query recall) gives acceptable recall at lower p99 latency for live tutor chat.

**Why Celery with 3 queues?** Parse (CPU), embed (GPU/MPS), and index (I/O to Qdrant/Postgres) have different resource profiles. Independent scaling per stage.

**Why Groq primary?** Sub-second LLM latency for interactive tutor. Gemini as zero-cost fallback and embedding provider.

---

## Push to GitHub

Remote is already configured as `https://github.com/sathvikm22/Adhyayana.git`.

### First-time push (or re-push after local changes)

```bash
# 1. Go to project root
cd ~/Projects/Adhyayana

# 2. Verify remote
git remote -v
# Should show: origin  https://github.com/sathvikm22/Adhyayana.git

# 3. Check what will be committed — do NOT commit .env or secrets
git status
git diff

# 4. Stage files (excludes .env via .gitignore)
git add .
git add -u   # picks up deletions (e.g. backend/.env removal)

# 5. Review staged files one more time
git status

# 6. Commit
git commit -m "Add README, UI updates, and RAG pipeline improvements"

# 7. Push to main
git push -u origin main
```

### If the remote repo is empty and push is rejected

```bash
git branch -M main
git push -u origin main
```

### If you need to set the remote manually

```bash
git remote add origin https://github.com/sathvikm22/Adhyayana.git
# or if origin exists but points elsewhere:
git remote set-url origin https://github.com/sathvikm22/Adhyayana.git
```

### Before pushing — checklist

- [ ] `backend/.env` is **not** staged (contains API keys)
- [ ] No `node_modules/`, `.venv/`, or `dump.rdb` in staged files
- [ ] `git log --oneline` looks correct

---

## License

Personal portfolio / interview project. Not licensed for commercial use unless stated otherwise.
