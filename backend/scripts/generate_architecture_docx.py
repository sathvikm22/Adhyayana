#!/usr/bin/env python3
"""Generate Adhyayana RAG Architecture & Workflow DOCX."""
import os
import sys

# Ensure backend app is on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from docx import Document
    from docx.shared import Pt, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
except ImportError:
    print("Installing python-docx...")
    os.system(f"{sys.executable} -m pip install python-docx -q")
    from docx import Document
    from docx.shared import Pt, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH

def add_heading(doc, text, level=1):
    p = doc.add_heading(text, level=level)
    return p

def add_para(doc, text, bold=False):
    p = doc.add_paragraph()
    run = p.add_run(text)
    if bold:
        run.bold = True
    return p

def add_bullet(doc, text):
    p = doc.add_paragraph(text, style='List Bullet')
    return p

def add_numbered(doc, text):
    p = doc.add_paragraph(text, style='List Number')
    return p

def main():
    doc = Document()
    doc.add_heading('Adhyayana (ExamAI) — RAG Architecture & Workflow', 0)

    # ========== 1. CURRENT ARCHITECTURE ==========
    add_heading(doc, '1. Current System Architecture', level=1)
    add_para(doc, 'Adhyayana is a unified competitive exam preparation platform with a FastAPI backend and React/Vite frontend. The backend implements document ingestion, 12 RAG strategies, an 8-agent LangGraph pipeline (Supervisor, Router, Retriever, Grader, Rewriter, Tutor, Quiz, Analytics, Planner), and optional IRT/DKT/SM-2 analytics.')
    add_para(doc, 'High-level components:')
    add_bullet(doc, 'Frontend: React (Vite) — Dashboard, Tutor chat, Quiz, Plan, Analytics, Agents')
    add_bullet(doc, 'Backend API: FastAPI — REST and WebSocket endpoints on port 8000')
    add_bullet(doc, 'Document ingestion: Celery workers (parse → embed → index queues)')
    add_bullet(doc, 'Vector store: Qdrant (collections for chunks, parent chunks, images, adaptive small/large)')
    add_bullet(doc, 'Relational store: PostgreSQL (examai DB — students, documents, chunks, chat_messages, etc.)')
    add_bullet(doc, 'Cache & broker: Redis (Celery broker + result backend + retrieval cache)')
    add_bullet(doc, 'LLM: OpenAI (GPT-4o-mini) and/or Google Gemini (1.5 Flash, embeddings)')
    add_bullet(doc, 'Optional: Neo4j for knowledge graph and graph RAG')

    add_heading(doc, '1.1 Technology Stack Summary', level=2)
    add_para(doc, 'Qdrant: Vector database for dense (and optionally sparse) embeddings. Collections: exam_chunks, exam_parent_chunks, exam_chunks_small (Gemini 3072-dim), exam_chunks_large (BGE-M3 1024-dim), exam_page_images (ColPali 128-dim), exam_communities.')
    add_para(doc, 'Gemini: Used for (1) small-document embeddings (models/gemini-embedding-001, 3072-dim) when document has < 100 pages; (2) LLM fallback/CAG/agentic flows where configured.')
    add_para(doc, 'PostgreSQL: Stores documents (id, filename, exam, subject, status, file_path, student_id), chunks (id, doc_id, content, exam, subject, chapter, topic, page_start, page_end, qdrant_id, chunk_type), chat_messages, students, quiz_attempts, mastery_scores, spaced_repetition, study_plans.')
    add_para(doc, 'Redis: Celery broker (redis://localhost:6379/1) and result backend (redis://localhost:6379/2); retrieval cache for hottest queries (examai:retrieval:* with TTL).')
    add_para(doc, 'Celery: Async task queue. Three queues — parse_queue (process_document), embed_queue (embed_batch), index_queue (index_batch). Workers can run combined or separate for scale.')

    # ========== 2. FILE INGESTION PIPELINE ==========
    add_heading(doc, '2. RAG File Ingestion Pipeline — Step by Step', level=1)

    add_heading(doc, '2.1 Upload and Enqueue', level=2)
    add_numbered(doc, 'User uploads a PDF via Dashboard → POST /api/upload (file, exam, subject, doc_type, year, chapter).')
    add_numbered(doc, 'Backend saves file to disk: /tmp/examai_uploads/{doc_id}_{filename}.pdf.')
    add_numbered(doc, 'A document row is inserted into PostgreSQL (documents table) with status = "pending", student_id (if logged in).')
    add_numbered(doc, 'process_document.apply_async(...) is called with doc_id, file_path, exam, subject, doc_type, year, chapter; task is sent to parse_queue (Redis).')
    add_para(doc, 'Response returns document id, filename, exam, subject, status=pending, chunk_count=0, page_count=0.')

    add_heading(doc, '2.2 Parse Queue — process_document', level=2)
    add_para(doc, 'Celery worker (parse_queue) picks up the task.')
    add_numbered(doc, 'Document status is set to "processing" in PostgreSQL.')
    add_numbered(doc, 'PDF is parsed: parse_pdf(file_path) — Docling first (if enabled), else PyMuPDF (fitz). For scanned PDFs, OCR (pdf2image + pytesseract) can be used. Output: list of pages (page number + content).')
    add_numbered(doc, 'Images are extracted to /tmp/examai_imgs/{doc_id} for optional ColPali indexing.')
    add_numbered(doc, 'Chunking: If page_count ≤ 50 (token_chunker_page_threshold), chunk_pages_fast (RecursiveCharacterTextSplitter) is used; otherwise chunk_pages_token_aware (BGE-M3 tokenizer, token_chunk_size=512, token_chunk_overlap=80, sentence-boundary aware). Output: child_chunks and parent_chunks.')
    add_numbered(doc, 'Deduplication: deduplicate_chunks_by_hash (SHA256 of content) is applied to child and parent chunks.')
    add_numbered(doc, 'Document size router: If page_count < 100 (small_doc_page_threshold), use_gemini = True and target_collection = exam_chunks_small; else use_gemini = False and target_collection = exam_chunks_large.')
    add_numbered(doc, 'Chunks are batched (celery_embed_batch_size, default 128). For each batch, embed_batch.apply_async(...) is sent to embed_queue with chunk data, doc_meta, use_gemini, target_collection.')
    add_numbered(doc, 'Optional: ColPali image indexing (index_pdf_images) runs after enqueueing; indexes page images into exam_page_images.')

    add_heading(doc, '2.3 Embed Queue — embed_batch', level=2)
    add_para(doc, 'Celery worker (embed_queue) processes each batch.')
    add_numbered(doc, 'If use_gemini and target_collection: embed_texts_gemini(texts) is called (Gemini API, 3072-dim). If Gemini fails or returns wrong count, fallback to BGE-M3 and target_collection = exam_chunks_large.')
    add_numbered(doc, 'Else: embed_texts(texts) — BGE-M3 via FlagEmbedding or sentence-transformers (dense + sparse for legacy exam_chunks; dense-only for adaptive collections).')
    add_numbered(doc, 'For each chunk, a point is built: id (UUID), vector (dense; or dense+sparse for legacy), payload (id, content, exam, subject, chapter, topic, page_start, page_end, doc_name, year, chunk_type, parent_id).')
    add_numbered(doc, 'index_batch.apply_async(...) is called with points_payload, chunk_rows, target_collection, and sent to index_queue.')

    add_heading(doc, '2.4 Index Queue — index_batch', level=2)
    add_numbered(doc, 'Celery worker (index_queue) receives the batch.')
    add_numbered(doc, 'Points are sanitized (NUL removed from strings) and converted to Qdrant PointStruct. Adaptive collections (exam_chunks_small, exam_chunks_large) are dense-only; exam_chunks can have dense+sparse.')
    add_numbered(doc, 'Qdrant: client.upsert(collection_name=target_collection, points=batch) in sub-batches of celery_index_batch_size (default 500).')
    add_numbered(doc, 'PostgreSQL: Bulk INSERT into chunks (id, doc_id, parent_id, qdrant_id, exam, subject, chapter, topic, year, content, page_start, page_end, chunk_type, token_count) ON CONFLICT DO NOTHING.')
    add_numbered(doc, 'If this is the last batch (batch_index == total_batches - 1), document status is set to "done" and chunk_count, page_count are updated. Logs total ingestion time and chunks/s.')

    add_heading(doc, '2.5 Qdrant Collections (Created at Backend Startup)', level=2)
    add_bullet(doc, 'exam_chunks: dense + sparse (embedding_dim from config); payload indexes on exam, subject, chapter, topic, year, chunk_type.')
    add_bullet(doc, 'exam_parent_chunks: dense only (same dim).')
    add_bullet(doc, 'exam_page_images: 128-dim (ColPali).')
    add_bullet(doc, 'exam_communities: dense (embedding_dim).')
    add_bullet(doc, 'exam_chunks_small: 3072-dim (Gemini); for documents < 100 pages.')
    add_bullet(doc, 'exam_chunks_large: 1024-dim (BGE-M3); for documents ≥ 100 pages.')

    # ========== 3. RETRIEVAL PROCESS FOR TUTOR ==========
    add_heading(doc, '3. Tutor Retrieval Process — Step by Step', level=1)

    add_heading(doc, '3.1 API Entry and Graph Invocation', level=2)
    add_numbered(doc, 'User sends a message in the Tutor UI → POST /api/chat (question, exam, subject, chapter, student_id, session_id).')
    add_numbered(doc, 'Backend calls run_graph(question, exam, subject, chapter, student_id, session_id).')
    add_numbered(doc, 'LangGraph state machine runs: START → supervisor → (conditional) router (for DOUBT) → retriever → grade → (conditional) tutor or rewrite → tutor → reflect → (conditional) done or retry → END.')

    add_heading(doc, '3.2 Supervisor Node', level=2)
    add_para(doc, 'Classifies intent from user_query: MOCK_PAPER, QUIZ, PLAN, ANALYTICS, or DOUBT. For tutor chat, intent is typically DOUBT, so the graph routes to "router".')

    add_heading(doc, '3.3 Router Node', level=2)
    add_para(doc, 'classify_query(user_query) determines query_type: factual, conceptual, numerical, multi_hop, or visual (keyword-based or LLM-based if use_llm_router=True). State is updated with query_type.')

    add_heading(doc, '3.4 Retriever Node — Agentic RAG', level=2)
    add_para(doc, 'Calls agentic_rag(question, exam, subject, chapter, session_id). Agentic RAG is an internal LangGraph:')
    add_numbered(doc, 'Classify: query_type → strategy mapping (e.g. factual → hyde_hybrid/crag, conceptual → self_rag/fusion_rag, numerical → cag/hybrid_rag, multi_hop → graph_rag/fusion_rag, visual → multimodal_rag/hybrid_rag). If chapter is set and numerical, primary = cag.')
    add_numbered(doc, 'Retrieve: _dispatch(strategy) runs the chosen RAG strategy (e.g. hybrid_rag, self_rag, graph_rag, cag, multimodal_rag, crag, etc.). Each strategy ultimately uses retrieval (often hybrid_retrieve) and may return generated_answer and sources.')
    add_numbered(doc, 'Grade: rerank_with_cross_encoder(question, chunks, top_k=6); chunks with score > relevance_threshold * 0.4 are kept as graded_chunks.')
    add_numbered(doc, 'If too few pass: Rewrite node rewrites the query (LLM) and escalates to fallback strategy; then loop back to Retrieve. Max iterations = max_rag_iterations (e.g. 3).')
    add_numbered(doc, 'Generate: If strategy already produced an answer, use it; else expand_to_parent(chunks), format context, run EXAM_RAG_PROMPT with LLM.')
    add_numbered(doc, 'Reflect: Score answer quality 1–5; if score ≥ 3 or max iterations, done; else retry with rewrite.')
    add_para(doc, 'Retriever node returns state with retrieved_chunks, rag_strategy_used, generated_answer, has_images, page_thumbnails, confidence.')

    add_heading(doc, '3.5 Hybrid / Adaptive Retrieval (Inside Strategies)', level=2)
    add_para(doc, 'Many strategies call hybrid_retrieve (adaptive_retrieval.py), which implements tiered retrieval:')
    add_numbered(doc, 'Tier 1 — Redis cache: get_cached_chunks(query, exam, subject). If hit, return cached chunks immediately.')
    add_numbered(doc, 'Tier 2 — BM25 first (if use_bm25_first): keyword_search_chunk_ids(query, exam, subject) runs PostgreSQL full-text search on chunks.content; returns list of chunk IDs to restrict vector search.')
    add_numbered(doc, 'Tier 3 — Hybrid KNN: (a) If Gemini API key set, embed query with embed_query_gemini(query); search exam_chunks_small with filter (exam, subject, chapter); (b) embed query with BGE embed_query(query); search exam_chunks_large with same filter. Optionally filter by candidate_chunk_ids from BM25. Merge results, deduplicate by chunk_id.')
    add_numbered(doc, 'Tier 4 — Rerank: rerank(query, passages, top_n=reranker_top_n) using BGE reranker (e.g. bge-reranker-v2-m3). Passages are truncated to reranker_max_passage_chars (2000) to avoid buffer issues.')
    add_numbered(doc, 'Cache result: set_cached_chunks(query, chunks, exam, subject) with TTL (e.g. 3600s). Return ordered list of RetrievedChunk.')

    add_heading(doc, '3.6 Grader Node', level=2)
    add_para(doc, 'Takes state.retrieved_chunks. Runs rerank_with_cross_encoder(user_query, chunks, top_k=6). Keeps chunks with score > relevance_threshold * 0.4. Sets state.graded_chunks and state.max_grade_score.')

    add_heading(doc, '3.7 After Grade — Generate or Rewrite', level=2)
    add_para(doc, 'If at least one chunk passed or max_grade_score > 0.3 or already have generated_answer or iteration_count >= max_rag_iterations → go to tutor (generate). Otherwise → rewrite node (new query + fallback strategy), then back to retriever.')

    add_heading(doc, '3.8 Tutor Node', level=2)
    add_numbered(doc, 'Chunks = graded_chunks or retrieved_chunks. If generated_answer already set (e.g. from Self-RAG/CAG) and no chunks, return that answer.')
    add_numbered(doc, 'Expand context: expand_to_parent(chunks, client, top_n=3) fetches parent chunks from Qdrant for richer context; take up to 5 chunks.')
    add_numbered(doc, 'Format context string from chunks (content, chapter, page range).')
    add_numbered(doc, 'Diagram detection: Optional LLM call to see if question needs a diagram; if yes and has_images, add diagram note to prompt.')
    add_numbered(doc, 'Generate answer: TUTOR_PROMPT with context, question, exam, diagram_note → LLM (get_llm()) → StrOutputParser.')
    add_numbered(doc, 'Follow-up questions: FOLLOWUP_PROMPT to generate 2 follow-up questions (Bloom L1/L2); append to answer.')
    add_numbered(doc, 'Finalize: Build sources list from chunks (content snippet, chapter, topic, page_start, page_end, score, doc_name); set state.generated_answer, sources, related_topics, is_grounded, confidence.')

    add_heading(doc, '3.9 Reflect Node and Exit', level=2)
    add_para(doc, 'Reflect node scores the generated answer 1–5 (LLM JSON). If score ≥ 3 or max iterations → END. Otherwise → rewrite and retry retrieval.')
    add_para(doc, 'On END, chat route persists user and assistant messages to PostgreSQL (chat_messages) if student_id is set, then returns ChatResponse(answer, sources).')

    # ========== 4. DATA FLOW SUMMARY ==========
    add_heading(doc, '4. End-to-End Data Flow Summary', level=1)
    add_para(doc, 'Ingestion: PDF → Disk + PG document (pending) → Redis parse_queue → Parse (PyMuPDF/Docling) → Token-aware or fast chunking → Dedupe → embed_queue → Embed (Gemini or BGE-M3) → index_queue → Qdrant upsert + PG chunks insert → Document status done.')
    add_para(doc, 'Tutor query: User question → POST /api/chat → run_graph → Supervisor (DOUBT) → Router (query_type) → Retriever (agentic_rag: classify → retrieve [Redis cache / BM25 / Gemini+BGE hybrid / rerank] → grade → rewrite loop or generate → reflect) → Grader → Tutor (expand parent, LLM answer, follow-ups) → Reflect → Response + DB chat_messages.')

    # ========== 5. CONFIGURATION REFERENCE ==========
    add_heading(doc, '5. Key Configuration (backend/.env or app/core/config.py)', level=1)
    add_bullet(doc, 'DATABASE_URL, REDIS_URL, QDRANT_URL')
    add_bullet(doc, 'GEMINI_API_KEY, OPENAI_API_KEY')
    add_bullet(doc, 'small_doc_page_threshold=100, gemini_embedding_model, gemini_embedding_dim=3072')
    add_bullet(doc, 'embedding_model (BGE-M3), embedding_dim=1024, token_chunk_size=512, token_chunk_overlap=80')
    add_bullet(doc, 'use_adaptive_retrieval=True, use_bm25_first=True, use_retrieval_cache=True, reranker_top_n=5')
    add_bullet(doc, 'celery_embed_batch_size=128, celery_index_batch_size=500')
    add_bullet(doc, 'relevance_threshold=0.6, max_rag_iterations=3')

    out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '..', 'Adhyayana_RAG_Architecture_Workflow.docx')
    doc.save(out_path)
    print(f"Saved: {out_path}")
    return out_path

if __name__ == '__main__':
    main()
