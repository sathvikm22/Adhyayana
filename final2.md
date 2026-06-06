## ExamAI Tutor – End-to-End RAG Architecture (Current Design)

This document explains, in detail, how the **RAG (Retrieval-Augmented Generation) stack for the Tutor** is structured across all tiers – storage (S3 / file system), vector DB (**Qdrant**), cache (**Redis**), relational DB (**PostgreSQL / DB layer**), and graph DB (**Neo4j**) – and how ingestion, chunking, embeddings, retrieval, and the LangGraph-based tutor orchestration work together.

This is written so you can paste it into Word/Google Docs and save as **`final2.docx`**.

---

### 1. High-Level Layers – How Data Flows Through the System

The tutor pipeline follows the layered architecture from the ExamAI build plan, adapted to your current implementation:

1. **Upload & Storage Layer (S3 / file system)**  
   - Handles **raw PDFs** (syllabus, textbooks, past papers) uploaded by the user.
   - Files are stored either in:
     - A cloud object store (e.g. S3 / compatible storage), or
     - Local disk (during development) under a project-specific folder.
   - The only responsibility here is **durable storage of raw documents** with metadata like:
     - `owner_id`, `exam`, `subject`, `original_filename`, and a generated `document_id`.

2. **Ingestion & Indexing Layer (Parsing → Chunking → Embedding → Indexes)**  
   - Background workers (Celery) read new uploads from the DB/queue and:
     - Parse them into **clean text + images**.
     - Chunk text into **hierarchical chunks**.
     - Embed chunks into vectors and index them in **Qdrant**.
     - Build/update the **Neo4j knowledge graph** with concepts and relationships.
   - All intermediate artifacts and metadata are recorded in **PostgreSQL** tables.

3. **Multi-Strategy Retrieval Layer (Qdrant + Neo4j + caches)**  
   - The tutor doesn’t hit just “one” database; it uses:
     - **Qdrant** for dense + hybrid semantic retrieval.
     - **Neo4j** for knowledge-graph / mind-map style retrieval (Graph RAG).
     - **Redis** for caching frequent queries and session state (especially reflective loops and repeated questions).
   - Different RAG strategies (Basic RAG, Hybrid, HyDE, Fusion, Agentic, Graph, etc.) re-use these stores with different retrieval patterns.

4. **LangGraph Agentic Layer (Tutor Brain)**  
   - A **LangGraph state machine** orchestrates:
     - Router → Retriever → Grader → Rewriter → Tutor.
   - It decides:
     - Which RAG strategy to use (basic / hybrid / graph / etc.).
     - Whether to re-retrieve, rewrite the query, or answer directly.
     - How to format the final answer and attach citations, related topics, etc.

5. **Generation & Evaluation Layer (LLMs + tracing)**  
   - LLM calls (Groq-first, then Gemini) generate:
     - Hypothetical HyDE documents.
     - Answers to student questions.
     - Feedback / reflection scores.
   - Tracing (via LangSmith, logs) gives you visibility into which documents and strategies were used.

6. **Frontend Tutor Layer (React / Vite)**  
   - The Tutor page manages:
     - Chat UI and history.
     - Making API calls to `/api/chat` and related endpoints.
     - Linking to mind maps from Neo4j (via `/api/mind-map`).
   - It is architecturally thin – most intelligence is in the backend layers above.

---

### 2. Storage & Data Tiers – Why We Use Each (S3, Qdrant, Redis, DB, Neo4j)

#### 2.1 S3 / File Storage – Raw Document Archive (Why 2 buckets?)

**Role:**

- Long-term storage for:
  - Uploaded PDFs (textbooks, syllabus, past papers).
  - Associated assets like extracted images (if you later push them to S3).

**Why needed:**

- You should always be able to:
  - Re-run ingestion with improved chunking/embeddings without asking the user to re-upload.
  - Inspect original files for debugging, legal/compliance, or re-indexing.

**Why 2 buckets (or 2 logical stores):**

- In the full design there are effectively **two S3-style buckets / stores**:
  - **Bucket A – Raw uploads**  
    - Stores **original PDFs** exactly as the student uploaded them.  
    - Used as the **source of truth** if you want to re‑run ingestion later with improved parsers/chunkers or for audit/debugging.
  - **Bucket B – Derived assets (optional / later)**  
    - Stores **processed artifacts** such as:
      - Rendered **page images** for multimodal RAG (ColPali).
      - Extracted figures/diagrams saved as standalone images.
      - Possibly cleaned Markdown/JSON exports.
    - Separating this keeps raw uploads clean and lets you lifecycle‑manage heavy assets (e.g. delete/rebuild them without touching user originals).

In your **current codebase**, S3/file storage is primarily used as:

- **Write path during ingestion**:
  - When a user uploads, the file is saved (locally or to “Bucket A”), then ingestion reads from that path.
- **Not yet used directly at retrieval time**:
  - The tutor **does not call S3 during answering**; it works entirely off:
    - Parsed text stored in Postgres tables.
    - Chunk vectors stored in Qdrant.
    - Graph nodes/edges in Neo4j.
  - S3 is therefore acting today as a **long-term archive and re‑ingestion source**, and will become more important once you add multimodal RAG (when Bucket B’s page images are retrieved for diagram questions).

**Typical metadata tracked in DB alongside S3 path:**

- `id` (document_id), `owner_id` (user), `exam`, `subject`, `source_path` (S3 or disk path), `uploaded_at`, `status`.

#### 2.2 Qdrant – Vector + Hybrid Retrieval Brain

**Role:**

- Main **vector store** for all textual chunks from the ingested documents.
- Supports:
  - Dense semantic similarity.
  - Sparse lexical (BM25-like) via BGE-M3.
  - Hybrid search and RRF fusion.

**Why Qdrant:**

- Fast approximate nearest neighbor (ANN) search.
- Supports **hybrid dense + sparse** queries natively (perfect for exam keywords).
- Strong metadata filter support (exam/subject/chapter/owner).
- Open-source and easy to run locally with Docker.

**Collections:**

- `exam_chunks`:
  - Stores **child chunks** (paragraph-level).
  - Vectors: BGE-M3 dense (1024-d).
  - Sparse store: lexical weights for hybrid search.
  - Payload metadata:
    - `exam`, `subject`, `chapter`, `topic`, `page_range`, `owner_id`, `year`, `chunk_type`, etc.

- `exam_parent_chunks` (optional / planned):
  - Stores **parent chunks** (section-level).
  - Used for parent-doc retrieval (retrieve parent, then drill down to children).

**How tutor uses Qdrant:**

- For each query, one of the RAG strategies (Basic, Hybrid, HyDE, Fusion) runs a Qdrant search:
  - Distinguish:
    - **Basic RAG:** simple dense vector search on `exam_chunks`.
    - **Hybrid RAG:** dense + sparse fused.
    - **Fusion RAG:** multiple query variants, each retrieving from Qdrant, then merged.

#### 2.3 Redis – Caching & Fast Session State

**Role:**

- In-memory cache used for:
  - Storing **hot query results** (e.g., frequently asked questions like “What is Ohm’s Law?”).
  - Caching **intermediate LangGraph state** or partial retrievals when loops happen frequently.
  - Backing Celery queues / fast pub-sub for background tasks.

**Why Redis:**

- Very low latency, good fit for:
  - Rate-limiting.
  - Temporary session memories.
  - “Last N conversations” snapshotting for fast warm-start of tutor sessions.

**Tutor examples:**

- Cache combinations of `(user_id, exam, normalized_question)` → top retrieved chunks/answer.
- Reduce repeated vector DB calls when many students ask the same conceptual doubts.

#### 2.4 Relational DB (PostgreSQL / DB25 Layer)

**Role:**

- Authoritative **system-of-record** for:
  - Users, sessions, uploaded documents.
  - Parsed document text pages.
  - Chunk metadata (structured form).
  - Quiz questions, attempts, scores.
  - Future IRT/DKT/SM-2 statistics (mastery maps, schedules).

**Why needed:**

- Vector DBs are not ideal for:
  - Complex relational queries.
  - Transactional operations (user profiles, permissions).
  - Long-term analytics and ML training data (question responses, exam attempts).

**Typical tables relevant to tutor RAG:**

- `documents` – one per uploaded file.
- `document_pages` – text per page (for re-chunking).
- `chunks` – row per chunk with references to documents, parent chunks, etc.
- `chat_sessions` – sessions per user (for conversation history).
- `chat_messages` – timestamped messages (user + assistant) with context references.

The tutor UI’s **chat history** feature relies on this DB layer to reload earlier conversations when the user refreshes.

#### 2.5 Neo4j – Knowledge Graph & Mind Maps

**Role:**

- Graph database storing:
  - **Concept nodes** (chapters, topics, subtopics, formulas, entities, etc.).
  - **Relationships**: `REQUIRES`, `PART_OF`, `DERIVES_FROM`, `PRODUCES`, etc.

**Why needed:**

- Certain exam questions are:
  - Multi-hop (“How does glycolysis connect to Krebs cycle?”).
  - Relationship or path-focused (“Compare valence bond theory with molecular orbital theory”).
- A pure vector store loses **explicit structure**, whereas a graph:
  - Captures dependencies and transitions across topics.
  - Enables mind maps and adaptive study plans using prerequisites.

**Current use in your project:**

- Neo4j is used to:
  - Generate **mind maps** via `/api/mind-map` (using `get_concept_map` in `graph_rag.py`).
  - Potentially support future Graph RAG retrieval in the tutor.

---

### 3. Models and APIs – What Runs Where and When

This section summarises **which models/APIs are used**, at which stage, and why.

#### 3.1 LLMs for generation and control (Tutor, HyDE, Self-RAG, Agentic loop)

- **Primary provider: Groq (ChatGroq)**
  - Model (configurable in `.env`, typically): `llama-3.3-70b-versatile`.
  - Used for:
    - Main **answer generation** in Basic/Hybrid/Agentic RAG.
    - HyDE hypothetical answer generation (when enabled).
    - Router / Grader / Reflector prompts when they use an LLM judge.
  - Why: Fast, high-quality reasoning at low latency and cost, without draining OpenAI quota.

- **Fallback provider: Google Gemini (ChatGoogleGenerativeAI)**
  - Model: `gemini-1.5-flash`.
  - Used when:
    - Groq is not configured or temporarily failing.
    - You explicitly want long-context or CAG-style interactions (planned).
  - Why: Huge context window and cost-effective for longer passages and chapter-level interactions.

- **Optional local fallback: Ollama (ChatOllama)**
  - Models: local models like `mistral` (only if you enable it).
  - Intended as a **last-resort offline backup**, currently disabled in your main priority flow to avoid “Ollama not running” errors.

**LLM priority logic for tutor flows (from `basic_rag.get_llm`)**:

1. Try **Groq** (if `GROQ_API_KEY` and `langchain-groq` are available).  
2. If not, try **Gemini** (if `GEMINI_API_KEY` and `langchain-google-genai` are available).  
3. If both missing, raise an explicit error instead of silently falling back.

#### 3.2 Embedding model(s)

- **BAAI/bge-m3** (via `FlagEmbedding` / sentence-transformers)
  - Used for:
    - Embedding **chunks** during ingestion.
    - Embedding **questions** at query time (`embed_query`).
  - Output:
    - Dense vectors: 1024-d semantic embedding.
    - Sparse lexical weights: for hybrid text + keyword retrieval.
  - Why:
    - Excellent performance on multilingual and exam-style content.
    - Built-in support for hybrid dense+sparse, which Qdrant can consume directly.

#### 3.3 Future/optional models

- **ColPali** (planned for Multimodal RAG)
  - Used to embed **page images** and provide visual retrieval for diagrams.
- **Cross-encoder (e.g., ms-marco-MiniLM-L-6-v2 / BGE reranker)**
  - For high-precision **CRAG** grading and reranking of retrieved chunks.
- **DKT / IRT / SM-2 models**
  - For analytics, mastery tracking, and adaptive scheduling (outside tutor core but sharing the same data).

---

### 4. Ingestion Pipeline – From PDF to Chunk Indexes

The ingestion pipeline follows the plan from **Phase 1** of the PDF, with some adaptations:

#### 3.1 Upload & Task Trigger

1. Student uploads PDFs (syllabus, textbooks, past papers) from the **Upload** page.
2. Backend:
   - Saves the raw file to disk/S3.
   - Inserts a record in `documents`.
   - Enqueues a **Celery task** to process that document asynchronously (so your laptop UI does not freeze).

#### 3.2 Parsing (Docling / PDF parsers)

Inside the Celery ingestion task:

1. Determine the **PDF type**:
   - If digital/text-based → Docling / PyPDF path.
   - If scanned/image-heavy → Tesseract OCR path.

2. For each page:
   - Extract **structured text** preserving:
     - Headings, paragraphs, tables, figure captions.
   - Optionally extract **embedded images** (e.g., textbook diagrams) and save them in an image store.

3. Store:
   - The page text in a `document_pages` table with metadata: `page_number`, `chapter_guess`, `subject`, `exam`.
   - Image metadata for potential multimodal indexing.

#### 3.3 Chunking – Hierarchical, Semantic

Chunking is handled with two goals:

1. **Semantic boundaries** – not cutting sentences/sections arbitrarily.
2. **Hierarchies** – capturing both fine-grained and coarse-grained context.

Steps:

1. For each page or section:
   - Use a **SemanticChunker** (LangChain experimental or custom) that:
     - Splits based on headings, paragraphs, sections, and semantic similarity.
   - Generate:
     - **Child chunks** (~512 tokens) – paragraphs or sub-sections.
     - **Parent chunks** (~2048 tokens) – full sections or combined pages.

2. Store chunk metadata:
   - `exam`, `subject`, `chapter`, `topic`, `page_range`, `difficulty_hint`, `year_tags`, etc.
   - Maintain **parent-child links**:
     - Each child chunk has `parent_id` referencing its parent chunk row.

3. Insert into:
   - `chunks` table in Postgres.
   - Later, embed & index in Qdrant.

#### 3.4 Embedding – BGE-M3 and Potential Variants

The main embedding model is **BAAI/bge-m3**:

- Produces:
  - Dense embedding: high-dimensional semantic vector.
  - Sparse lexical weights: token-wise weights for hybrid search.

Embedding workflow:

1. For each child chunk:
   - Call the BGE-M3 model (via `FlagEmbedding` or `sentence-transformers`).
   - Get:
     - `dense_vec` (list of floats).
     - `lexical_weights` (token → weight mapping).

2. For each parent chunk:
   - Optionally embed separately for parent-doc retrieval.

3. Store embeddings in Qdrant:
   - `dense` vector field for semantic search.
   - `sparse` vector field encoding lexical weights.

#### 3.5 Indexing – Qdrant & Neo4j

- **Qdrant**:
  - Insert each chunk as a point:
    - `id` (chunk_id).
    - `vector` (dense).
    - `sparse_vector` (lexical).
    - `payload` (metadata, owner_id, exam, subject, etc.).

- **Neo4j**:
  - For graph-based use-cases (mind maps, Graph RAG), additional ETL scripts:
    - Extract **key concepts** from chunks using an NER/LLM pass.
    - Insert nodes and relationships:
      - e.g., `(Concept {name: "Ray Optics"})-[:REQUIRES]->(Concept {name: "Geometrical Optics"})`.

---

### 5. Retrieval & RAG Strategies – How Queries Are Answered

When a student asks a doubt in the tutor, the process is:

#### 4.1 Tutor Entry – LangGraph Supervisor & Router

1. Frontend sends:  
   `POST /api/chat` or WebSocket message with **user query + metadata** (exam, subject, current document context).
2. Backend wraps this into an **ExamAIState** and enters the **LangGraph**:
   - `supervisor` node:
     - Determines **intent**: DOUBT (tutor), QUIZ, PLAN, ANALYTICS, etc.
     - For tutoring, routes to the **Router Agent**.
   - `router` node:
     - Classifies query into types:
       - FACTUAL, CONCEPTUAL, NUMERICAL, MULTI-HOP, VISUAL.
     - This classification determines which **RAG strategy** to use.

#### 4.2 Retrieval Nodes – Basic / Hybrid / HyDE / Fusion / Graph

Depending on query type and configuration:

1. **Basic RAG (RAG #1)**:
   - Embed the raw question with BGE-M3.
   - Run dense search in Qdrant `exam_chunks`.
   - Get top-k chunks + metadata, filter by exam/subject/owner.

2. **Hybrid RAG (RAG #2)**:
   - Get both dense + sparse query vectors from BGE-M3.
   - Use Qdrant **hybrid search** with fusion (dense + sparse).
   - Good for terms like “Article 370” or “Bohr’s model” where exact phrases matter.

3. **HyDE RAG (RAG #8)**:
   - First use LLM to generate an **ideal hypothetical answer** to the question.
   - Embed this synthetic answer and use it as the query vector.
   - Often improves recall when the question is vague or short.

4. **RAG Fusion (RAG #9)**:
   - Generate multiple **query variants** (e.g., 3 rephrasings).
   - Run retrieval for each variant.
   - Combine results using **Reciprocal Rank Fusion (RRF)** so chunks appearing in multiple result sets are prioritized.

5. **Graph RAG (RAG #6)** (planned/partial):
   - For multi-hop / relational questions:
     - Identify entry concepts via Qdrant.
     - Use Neo4j to traverse relationships 1–2 hops.
   - Combine graph results + vector results for the final context set.

6. **Multimodal RAG (RAG #7)** (future extension):
   - For diagram questions:
     - Use ColPali to retrieve relevant **page images**.
     - Pass images to a vision LLM (e.g., LLaMA Vision, GPT-4V).

#### 4.3 Grading, Rewriting, and Agentic Loop

Once candidate chunks are retrieved:

1. **Grader Agent**:
   - Scores each chunk for relevance to the query (either via LLM or cross-encoder).
   - Filters out low-scoring chunks.
   - Detects if **retrieval quality is too low**:
     - If yes, can trigger:
       - **CRAG** (web fallback for fresh syllabus updates).
       - **query rewrite** via Rewriter node.

2. **Rewriter Node**:
   - Takes the question + poor retrieval context.
   - Produces a **better retrieval query** (more specific).
   - Loops back to the Retriever node (max iterations to avoid infinite loops).

3. **Self-RAG (RAG #3)**:
   - After answer generation, a Reflection step can:
     - Score answer groundedness.
     - Re-trigger retrieval if answer isn’t fully supported by context.

4. **Agentic RAG (RAG #10)**:
   - Puts everything above into one state machine:
     - Router → Retrieve → Grade → (Generate or Rewrite) → optional Reflect.
   - Provides strong guardrails against hallucination and low-quality answers.

#### 4.4 Answer Generation & Formatting

1. **Answer Node / Tutor Agent**:
   - LLM (Groq-first, then Gemini) generates answer using:
     - Retrieved chunks in the prompt.
     - System instructions: “Answer ONLY from context; if not found, say you don’t know; always cite sources.”
   - Adds:
     - Inline citations: `(NCERT Class 11 Biology, Ch. 8, p. 123)`.
     - Optional list of **related topics** or follow-up questions.

2. **Post-processing**:
   - Attach metadata:
     - Which RAG strategy was used.
     - Which sources contributed.
   - Save:
     - Chat messages and answer in DB for history & analytics.

3. **Frontend Display**:
   - Tutor UI renders:
     - Streaming or full answer text.
     - Timestamps.
     - Original question and answer thread, with possible source badges.

---

### 6. Tutor User Experience – What Happens On Each Turn

From the student’s perspective, every message goes through this loop:

1. **User asks a question in Tutor UI**.
2. **Backend**:
   - Gets current user session, exam, subject, and optionally active document.
   - Invokes **LangGraph** with these in `ExamAIState`.
3. **Router**:
   - Classifies question type → picks best RAG strategy.
4. **Retriever**:
   - Uses BGE-M3 embeddings and Qdrant (and sometimes Neo4j / Redis) to assemble the context.
5. **Agentic loop**:
   - Grades, possibly rewrites.
   - Ensures retrieval quality is acceptable.
6. **LLM answer generation**:
   - Produces a grounded explanation with citations.
7. **Storage & analytics**:
   - Saves the full interaction to DB for:
     - Future context.
     - Performance analytics and ML (IRT / DKT / SM-2) later.
8. **Frontend**:
   - Shows answer, timestamp, and updates chat history.

---

### 7. Why This Architecture Is Strong For Exams

- **S3 / File storage**: Safely archives raw content so you can **re-index and improve** retrieval in the future without losing data.
- **Qdrant**: Powerful, scalable hybrid semantic retrieval tuned for **keyword-heavy exam content**.
- **Redis**: Keeps **latency low** and supports high-traffic scenarios by caching repeated doubts and state.
- **PostgreSQL**: Reliable backbone for **user data, attempts, analytics, and ML training data**, enabling IRT, DKT, and SM-2.
- **Neo4j**: Captures **explicit conceptual relationships**, used for mind maps and, eventually, Graph RAG and adaptive study planning.
- **LangGraph**: Gives you a **transparent, debuggable, and controllable** multi-agent RAG brain instead of fragile single prompts.
- **LLMs (Groq + Gemini)**: Provide the actual language reasoning, but in a **guard-railed, retrieval-augmented** manner so answers stay grounded in the uploaded content.

Together, these layers form a **robust, interview-ready RAG architecture**: from raw PDFs to intelligent, explainable, and analytics-ready tutoring.

