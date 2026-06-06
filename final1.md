## ExamAI Engine – Current Status & Next Implementation Plan

This document analyses the **ExamAI Engine Build Plan** PDF against your current project and lays out:

- What the full system wants to achieve.
- Which pieces you have already implemented (or partially implemented).
- What is still left to build, prioritised.
- For all 12 RAG techniques: which are working today vs what remains.

You can open this file in Word/Google Docs and **Save As `.docx`** if you need a DOCX version.

---

### 1. Big-picture vision from the PDF

The PDF defines **ExamAI Engine** as a complete competitive exam platform with:

- **Inputs**: syllabus PDFs, standard textbooks, 10+ years of past papers, marking schemes.
- **Core features**:
  - Question-answering tutor grounded in uploaded material.
  - Multi-strategy retrieval using **12 RAG techniques**, orchestrated by **LangGraph agents**.
  - **Mock tests & question generation** (Bloom’s levels).
  - **Adaptive testing** using **Item Response Theory (IRT)**.
  - **Deep Knowledge Tracing (DKT)** and **Spaced Repetition (SM-2)**.
  - **Adaptive study plans** using topic mastery, time-to-exam, and temporal topic trends.
  - **Performance analytics** (topic heat maps, mastery radar, temporal RAG).
- **Architecture layers**:
  1. Ingestion & indexing pipeline (PDF → chunks → embeddings → Qdrant + Neo4j + image index).
  2. Multi-strategy retrieval (all 12 RAG techniques).
  3. LangGraph multi-agent orchestration (8 agents + supervisor).
  4. Generation & evaluation (answers, questions, RAGAS).
  5. Frontend + persistence + MLOps.

Your current project already has parts of this (monorepo, ingestion, basic RAG, tutor UI, mind maps). The rest of this document focuses on **what still needs to be implemented** beyond document ingestion, tutor chatbot, and mindmap generation.

---

### 2. Current implementation vs full plan

#### 2.1 What you already have (at a high level)

- **Monorepo & stack (Phase 1 / Step 1)**:
  - `backend` (FastAPI) + `frontend` (React + Vite + Tailwind + shadcn/ui + react-query).
  - Qdrant, Redis, PostgreSQL, Neo4j, Celery wiring exists.
  - `.env` configuration for LLMs (Groq, Gemini), DBs, Qdrant, Redis.

- **Ingestion & basic indexing (Phase 1 / Steps 2–4)** – implemented in your project in some form:
  - Document upload endpoints and background tasks.
  - Chunking logic (child + possibly parent chunks).
  - Qdrant collections for chunks, payload metadata (`exam`, `subject`, etc.).
  - Neo4j graph used for mind map visualisation (concept nodes + relationships).

- **Basic / Hybrid RAG & agentic orchestration (Phase 1 & 2)**:
  - `basic_rag.py`, `hybrid_rag.py`, `self_rag.py`, `crag.py`, `adaptive_rag.py`, `graph_rag.py`, `multimodal_rag.py`, `hyde_rag.py`, `fusion_rag.py`, `agentic_rag.py`, `cag.py`, `long_context_rag.py` all exist in your repo.
  - An **Agentic RAG LangGraph** is wired (`agents/graph.py`, `agents/state.py`, `agents/supervisor.py`, `agents/retriever.py`, etc.) and used by the **tutor** endpoint.
  - We have:
    - **Working tutor chatbot UI** with chat history.
    - **Mind map visualisation** backed by Neo4j and a dedicated `/api/mind-map` endpoint.

So you’ve already covered a big chunk of **LAYER 1**, parts of **LAYER 2**, and some **LangGraph orchestration** for the tutor.

---

### 3. What you still need to implement (beyond ingestion, tutor, mind map)

Below is a **concrete, prioritised list** of remaining work referenced to the PDF sections.

#### 3.1 Retrieval & RAG techniques – gaps and TODOs

Even though you have most `rag/*.py` files, many are still **simplified or not fully wired** exactly as in the PDF. Key missing pieces:

1. **Full Hybrid RAG with BGE-M3 + Qdrant hybrid search (RAG #2)**
   - PDF (Step 6) expects:
     - Use **BAAI/bge-m3** with both dense and sparse vectors.
     - Configure **Qdrant hybrid search** using `prefetch` and built-in **RRF fusion**.
     - Benchmark hybrid vs dense-only on factual questions.
   - In your current project:
     - You have a `hybrid_rag` implementation, but:
       - Confirm it is using **BGE-M3** in true hybrid mode (dense + sparse).
       - Confirm **Qdrant hybrid API** is correctly used as in the PDF code pattern.
       - Add simple **evaluation notebook** or script to compare retrieval quality.

2. **HyDE RAG (RAG #8) – production-quality integration**
   - PDF (Step 7) describes:
     - Generate hypothetical answers for definition/factual questions, embed that instead of the raw query.
     - Use HyDE only for specific query types (short ambiguous definitions).
   - In your current code:
     - `hyde_rag.py` exists, but we simplified/short-circuited some logic in `adaptive_rag` for performance.
   - TODO:
     - Finish and stabilise **`hyde_rag`** implementation.
     - Wire HyDE selectively in the **Router / Adaptive RAG**:
       - For query type **FACTUAL** or **definition/“what is X”**, run HyDE pre-step.
     - Add basic tests / traces to ensure HyDE actually improves recall.

3. **Self-RAG loop (RAG #3) to full spec**
   - PDF (Step 8) expects:
     - 4 nodes: **Retrieve → Grade → Generate → Reflect**, with up to 3 iterations.
     - Reflection node scores answer 1–5; score < 3 triggers query rewrite and another retrieval loop.
   - In your project:
     - `self_rag.py` and Agentic graph exist but:
       - We disabled expensive cross-encoder reranker in `_grade_node` for performance.
       - Reflection / loop depth might be simplified.
   - TODO:
     - Re-introduce the full **Retrieve–Grade–Generate–Reflect** cycle with:
       - **Reflection scoring**.
       - **Max iterations** guard (3).
       - **LangSmith tracing** for analysis.
     - Keep a **lightweight grading mode** for cheap dev runs (config flag).

4. **CRAG – Corrective RAG with web fallback (RAG #4)**
   - PDF (Step 9) requires:
     - Use cross-encoder relevance scoring (`ms-marco-MiniLM-L-6-v2` or similar).
     - If max score < threshold, call **Tavily** (or another web search) and fuse results with textbook chunks.
     - Annotate answer sources as `[FROM_TEXTBOOK]` vs `[FROM_WEB_SEARCH]`.
   - In your repo:
     - There is a `crag.py`, but the **web fallback** and full scoring pipeline may not be complete.
   - TODO:
     - Wire in a **web search tool** (e.g. Tavily) and implement the **fallback path**.
     - Add **source tagging** and logging of CRAG trigger rate.

5. **RAG Fusion – Multi-query parallel retrieval (RAG #9)**
   - PDF (Step 10):
     - Generate multiple query variants, run retrieval for each, and fuse with RRF.
     - Intended especially for **question generation / model solutions**.
   - In your project:
     - `fusion_rag.py` exists; we adjusted it to be synchronous to avoid event-loop issues.
   - TODO:
     - Implement **multi-query generation prompt** (3 varied queries).
     - For long-term, add an **async version** used only in non-LangGraph contexts (e.g. batch jobs).
     - Connect Fusion RAG as the **default retriever** for:
       - Question generation agent.
       - “High-stakes” tutor requests if you want maximum recall.

6. **Graph RAG – full two-stage pipeline (RAG #6)**
   - PDF (Steps 12–13):
     - Entity/relationship extraction from chunks to build Neo4j graph.
     - Two-stage retrieval: vector entry nodes + graph traversal; community detection.
   - In your project:
     - You already have **Neo4j** running and **mind map visualisation**.
     - `graph_rag.py` includes a `get_concept_map` for visualisation and some graph querying.
   - TODO:
     - Implement the **ETL step** that builds the graph automatically from ingested chunks (not just manual seeding).
     - Add **GraphCypherQAChain** or equivalent for:
       - Multi-hop Q&A (2-hop reasoning).
     - For router type **MULTI-HOP**, route to Graph RAG and combine graph results with vector results as described.

7. **Multimodal RAG (RAG #7)**
   - PDF (Step 14):
     - Use **ColPali** to index pages as images in a separate Qdrant collection.
     - When query type is **VISUAL**, retrieve top diagrams/pages, then send to a VLM (LLaMA Vision or GPT-4V).
   - Current state:
     - `multimodal_rag.py` file exists, but the full ColPali + VLM pipeline is most likely **not wired** yet.
   - TODO:
     - Add background job to **render PDF pages as images** and index them with ColPali.
     - Implement a **visual query path** in the LangGraph graph (triggered by router type `visual`).
     - Update frontend tutor to show **diagram + explanation side-by-side** when this path runs.

8. **CAG – Cache-Augmented Generation (RAG #11)**
   - PDF (Step 15):
     - Load entire chapter into context; use Gemini 1.5 / GPT-4o with prefix caching for ultra-fast Q&A.
     - Triggered for **chapter mode** or chapter-scoped derivations.
   - Current state:
     - You have a `cag.py`, but CAG is not yet **exposed in the UI** or fully tuned.
   - TODO:
     - Implement a **“Chapter Study Mode”** in the frontend:
       - Select chapter → backend loads full chapter context and keeps a cached session.
     - Wire CAG into the router as query type **NUMERICAL/FORMULA** or explicit “chapter mode”.

9. **Long-Context RAG (RAG #12)**
   - PDF (Step 16):
     - Map-reduce over entire book to create summaries, then run long-context generation for full papers/reports.
   - Current state:
     - `long_context_rag.py` exists but likely not fully used by any endpoint.
   - TODO:
     - Implement **book-level summary generation** and store summaries per chapter.
     - Add an endpoint and UI for **full mock paper generation** and **syllabus-wide reports**.

10. **Temporal / Version RAG**
    - PDF (Step 17):
      - Stamp all past paper chunks with `{year, frequency, exam}` and apply **temporal weighting**.
      - Detect syllabus changes and deprecated topics.
    - Current state:
      - Past paper ingestion and temporal scoring are not in your current scope yet.
    - TODO:
      - Create ingestion for **past papers + years**.
      - Compute **topic frequency per year** and store in Qdrant metadata.
      - Expose endpoints & UI for **topic heat maps** and “removed topics in new syllabus” queries.

11. **Agentic RAG integration (RAG #10)**
    - PDF (Step 18):
      - Combine Self-RAG, CRAG, Router, and all RAG strategies into one LangGraph loop.
    - Current state:
      - You have an **Agentic graph**, but some high-cost steps (HyDE, cross-encoder grading) were simplified for performance.
    - TODO:
      - Make **two configurations**:
        - **“Demo-fast”** mode: simplified grading & strategies (what you already have).
        - **“Full brain”** mode: implements the exact loop from Step 18 with logging & evaluation.

---

### 4. Features beyond tutor & mind map (product-level)

The PDF describes many user-visible features that you have not fully built yet. Key ones:

1. **Mock Test Engine (Quiz / MockTest pages)**
   - Generate MCQ papers (e.g., 90-question NEET mock) with:
     - Balanced topic distribution based on syllabus.
     - Bloom’s taxonomy control (levels 1–6).
     - Difficulty calibrated via IRT.
   - Required backend pieces:
     - Question Generation Agent (Step 19) with Bloom-specific prompts.
     - Question metadata: `bloom_level`, `marks`, `expected_time`, `topic_tags`, `irt_difficulty`.
     - Endpoint to **generate, store, and serve mock papers**.

2. **IRT-based Adaptive Testing**
   - After each question, update the student’s **ability parameter θ** and choose the next question accordingly.
   - Required:
     - Implement `ml/irt.py` fully (PDF gives code pattern).
     - Store per-question and per-student response data.
     - Wire into quiz endpoints to do **Computer Adaptive Tests** (CAT) instead of fixed papers.

3. **DKT + Mastery Radar**
   - Track concept mastery over time using **Deep Knowledge Tracing**.
   - Required:
     - Integrate `pykt` DKT models.
     - Maintain per-student sequences of (question, concept, correct).
     - Compute and persist `mastery_scores` per concept.
     - Frontend component like `MasteryRadar.tsx` to visualise this.

4. **Spaced Repetition (SM-2)**
   - Generate a daily practice schedule for each user.
   - Required:
     - Implement SM-2 scheduling logic in `ml/sm2.py` (as in PDF).
     - Maintain a **review_queue** table.
     - Show in the dashboard: “Today’s Review” vs “New Questions”.

5. **Adaptive Study Plan Generator**
   - Use DKT, SM-2, topic heat maps, and exam date to build weekly plans.
   - Required:
     - Planner Agent (already scaffolded) must read:
       - Mastery map, review queue, exam date, syllabus coverage.
     - Generate weekly plan JSON and expose it to the **StudyPlan** page.
     - Add re-planning based on new performance data.

6. **Analytics & Topic Heat Maps**
   - PDF expects:
     - Temporal topic heat maps showing frequency per year.
     - Performance analytics reports per student.
   - Required:
     - Implement ingestion of **past papers** with year tags.
     - Topic frequency & difficulty computation.
     - `Analytics` endpoints + frontend charts (`TopicHeatMap`, `MasteryRadar`, etc.).

7. **Full 8-agent LangGraph system**
   - Agents:
     - Supervisor, Router, Retriever, Grader, QuestionGen, Tutor, Analytics, Planner.
   - Required:
     - Connect them exactly as per diagram with shared `ExamAIState`.
     - Ensure **Supervisor** can route intents: DOUBT / QUIZ / PLAN / ANALYTICS / MOCK_TEST.
     - Integrate with your existing FastAPI endpoints (e.g., `/chat`, `/quiz`, `/study-plan`, `/analytics`).

8. **Evaluation & MLOps**
   - RAGAS evaluation, MLflow, Prometheus, Grafana, LangSmith dashboards.
   - Required:
     - Add **RAGAS evaluation scripts** for each RAG strategy.
     - Set up **MLflow** for IRT / DKT / RAG experiments.
     - Add Prometheus metrics endpoints and Grafana dashboards.

9. **Production hardening & A2A Bridge**
   - Turn ExamAI into a **specialist agent** accessible to future projects.
   - Required:
     - Implement MCP-style **AgentCard** interface exposing ExamAI tools.
     - Design a clean API surface so other agents (e.g., a future Teacher Dashboard) can call:
       - Retrieval, QuestionGen, PlanGen, Analytics.

---

### 5. Status of the 12 RAG techniques (working vs pending)

Below is a concise status table for each technique, based on your current repo and our earlier changes.

| # | RAG Technique        | In Code?          | In Production Path?           | Main TODOs |
|---|----------------------|-------------------|--------------------------------|-----------|
| 1 | Basic RAG            | Yes (`basic_rag`) | **Yes** – baseline tutor path | Add RAGAS eval + explicit endpoint for demos. |
| 2 | Hybrid RAG           | Yes (`hybrid_rag`)| Partially – used in agentic flow | Ensure true BGE-M3 hybrid, benchmark vs dense-only, expose as selectable strategy. |
| 3 | Self-RAG             | Yes (`self_rag`)  | Partially – simplified in Agentic RAG | Implement full Retrieve→Grade→Generate→Reflect loop with reflection scoring + LangSmith tracing. |
| 4 | CRAG                 | Yes (`crag`)      | Likely **No/Minimal** in tutor | Add cross-encoder scoring, Tavily/web fallback, source tagging. |
| 5 | Adaptive RAG         | Yes (`adaptive_rag`)| **Yes**, but simplified routing | Re-introduce full 5-type routing with HyDE/Graph/CAG/Multimodal paths. |
| 6 | Graph RAG            | Yes (`graph_rag`) | Partially – used for mind map | Implement automatic graph building from chunks, multi-hop QA, and graph+vector fusion. |
| 7 | Multimodal RAG       | File exists       | Not wired yet                 | Implement ColPali + VLM, visual router path, and frontend image+explanation UI. |
| 8 | HyDE                 | Yes (`hyde_rag`)  | Partially – routing simplified | Complete integration in adaptive router for definition-type queries. |
| 9 | Fusion RAG           | Yes (`fusion_rag`)| Partially – used in Agentic RAG (now synchronous) | Restore multi-query generation and connect for question generation & “hard mode” retrieval. |
|10 | Agentic RAG          | Yes (`agentic_rag` + LangGraph)| **Yes** – main tutor brain | Add “full mode” (with full grading, CRAG, HyDE) alongside current fast mode. |
|11 | CAG                  | Yes (`cag`)       | Not surfaced to UI            | Implement chapter study mode, prefix caching, and UI hooks. |
|12 | Long-Context RAG     | Yes (`long_context_rag`)| Not in current endpoints     | Implement full-book summary pipeline, mock-paper generation, and reports. |

---

### 6. Recommended next steps (practical roadmap)

Given what you already have, a good **next implementation sequence** is:

1. **Stabilise and complete the retrieval layer (RAG-focused)**  
   - Finish **Hybrid RAG** (true BGE-M3 + Qdrant hybrid).  
   - Restore **HyDE** for definition/factual questions.  
   - Implement full **Self-RAG loop** with reflection.  
   - Add **CRAG** with web fallback and source tags.  
   - Finalise **Fusion RAG** for query expansion and question generation.

2. **Upgrade Graph RAG and mind map from “demo” to “engine”**  
   - Build the automatic **graph_builder** from chunks (entities + relationships).  
   - Implement **Graph RAG retrieval** and integrate with the router for multi-hop questions.  
   - Keep your current mind map UI as a visual layer on top.

3. **Introduce multimodal support (diagrams, figures)**  
   - Integrate **ColPali** and Qdrant image collection.  
   - Implement **Multimodal RAG** path and connect to tutor when question type is visual.  

4. **Build the question engine + mock tests**  
   - Implement **QuestionGen Agent** with Bloom’s levels and integrate with retrieval (prefer Fusion RAG).  
   - Create endpoints and UI for **mock test generation and solving**.  

5. **Add IRT, DKT, SM-2, and adaptive plans**  
   - Implement IRT calibration, adaptive test flow.  
   - Integrate DKT for mastery mapping and hook it into analytics and planner.  
   - Implement SM-2 scheduler and daily review queues.  
   - Finish the **Planner Agent** and wire to the study plan UI.

6. **Evaluation & MLOps**  
   - Add RAGAS evaluation pipeline for all major retrieval modes.  
   - Integrate MLflow, Prometheus, and Grafana dashboards as described.  

7. **Multi-project bridge (optional next project)**  
   - When ExamAI is stable, expose its capabilities as an **MCP “ExamAI Agent”** so that other projects can call it.

---

### 7. Summary

From the PDF’s perspective, you have already delivered:

- A working **monorepo**, ingestion system, **basic/hybrid RAG**, a **LangGraph-based tutor**, and **graph-backed mind maps**.

What remains is to:

- **Finish and harden all 12 RAG techniques** exactly as specified.  
- Implement the **question engine, adaptive testing, DKT, SM-2, and study planner** so that the system becomes truly adaptive.  
- Build the **analytics dashboards, evaluation pipelines, and MLOps** to measure performance.  
- Turn ExamAI into a **reusable specialist agent** that future projects can call via a shared agent interface.

This document is your **implementation checklist**: you can now take each section as a mini-project and tick them off as you build.

