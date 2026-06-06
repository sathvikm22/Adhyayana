#!/usr/bin/env python3
"""Generate Page1-2_Working.docx — full technical document for publishing: databases, API models, ingestion, chunking, retrieval."""
import os
import sys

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
    return doc.add_heading(text, level=level)


def add_para(doc, text, bold=False):
    p = doc.add_paragraph()
    run = p.add_run(text)
    if bold:
        run.bold = True
    return p


def add_bullet(doc, text):
    return doc.add_paragraph(text, style="List Bullet")


def add_numbered(doc, text):
    return doc.add_paragraph(text, style="List Number")


def main():
    doc = Document()
    doc.add_heading("Adhyayana (ExamAI) — Page 1–2 Working: System Architecture & Data Flow", 0)
    add_para(doc, "Full technical specification for publishing: databases, API models, file ingestion, chunking, retrieval, and tutor pipeline.", bold=True)

    # ─── 1. DATABASES ─────────────────────────────────────────────────────────
    add_heading(doc, "1. Databases", level=1)

    add_heading(doc, "1.1 PostgreSQL (examai)", level=2)
    add_para(doc, "Primary relational store for documents, chunks, users, chat history, and analytics.")

    add_para(doc, "documents", bold=True)
    add_bullet(doc, "id (UUID, PK), student_id (UUID, FK→students), filename, exam, subject, doc_type, year, status (pending|processing|done|error), chunk_count, page_count, error_msg, file_path, created_at, updated_at.")
    add_bullet(doc, "Stores every uploaded PDF metadata. status drives UI; file_path points to local /tmp/examai_uploads or is used for Tier 0 S3 key.")

    add_para(doc, "chunks", bold=True)
    add_bullet(doc, "id (UUID, PK), doc_id (FK→documents), parent_id, qdrant_id, exam, subject, chapter, topic, year, content (TEXT), page_start, page_end, chunk_type (child|parent), token_count, created_at.")
    add_bullet(doc, "One row per text chunk. content is used for PostgreSQL full-text search (BM25-first retrieval). GIN index: to_tsvector('english', content).")

    add_para(doc, "students", bold=True)
    add_bullet(doc, "id, name, email, password_hash, exam, target_year, ability_theta (IRT), created_at, updated_at.")

    add_para(doc, "chat_messages", bold=True)
    add_bullet(doc, "id, student_id, session_id, role (user|assistant), content, exam, created_at. Persisted after each tutor reply when user is logged in.")

    add_para(doc, "Other tables", bold=True)
    add_bullet(doc, "document_images (doc_id, page_num, caption, qdrant_id, exam, subject, chapter). quiz_attempts, mastery_scores, questions, study_plans, spaced_repetition.")

    add_heading(doc, "1.2 Redis", level=2)
    add_bullet(doc, "Celery broker (queue 1) and result backend (queue 2).")
    add_bullet(doc, "Retrieval cache (Tier 3): keys examai:retrieval:<hash>, value = JSON { chunks, optional embedding }. TTL 3600s. Used for exact and semantic cache (embedding similarity).")

    add_heading(doc, "1.3 Qdrant (vector DB)", level=2)
    add_bullet(doc, "exam_chunks — legacy dense (+ optional sparse); payload: id, content, exam, subject, chapter, topic, page_start, page_end, doc_name.")
    add_bullet(doc, "exam_parent_chunks — parent-level chunks, same schema.")
    add_bullet(doc, "exam_chunks_small — 3072-dim (Gemini); documents < 100 pages.")
    add_bullet(doc, "exam_chunks_large — 1024-dim (BGE-M3 / sentence-transformers); documents ≥ 100 pages.")
    add_bullet(doc, "exam_page_images — 128-dim (ColPali), optional. exam_communities — community embeddings.")

    add_heading(doc, "1.4 AWS S3 (Tier 0 & Tier 1)", level=2)
    add_bullet(doc, "Tier 0 (raw PDFs): bucket s3_bucket_raw, prefix raw/<doc_id>/<filename>. One object per uploaded PDF. Optional lifecycle to Glacier.")
    add_bullet(doc, "Tier 1 (chunk metadata): bucket s3_bucket_chunks, prefix chunks/<doc_id>.json. JSON: doc_id, exam, subject, chunk_count, chunks[] with id, content_preview, page_start, page_end.")

    # ─── 2. API MODELS (Pydantic) ──────────────────────────────────────────────
    add_heading(doc, "2. API Models (Pydantic Schemas)", level=1)

    add_heading(doc, "2.1 Upload & Documents", level=2)
    add_bullet(doc, "DocumentResponse: id, filename, exam, subject, status, chunk_count, page_count, created_at.")
    add_bullet(doc, "DocumentStatusResponse: id, status, chunk_count, error_msg.")
    add_bullet(doc, "Upload: POST /api/upload — Form: file, exam, subject, doc_type, year, chapter.")

    add_heading(doc, "2.2 Chat (Tutor)", level=2)
    add_bullet(doc, "ChatRequest: question (or query), exam, subject, chapter, student_id, session_id, strategy (optional).")
    add_bullet(doc, "ChatResponse: answer, query_type, rag_strategy_used, sources (List[SourceChunk]), iteration_count, has_diagram, page_thumbnails, confidence_score, related_topics.")
    add_bullet(doc, "SourceChunk: content, chapter, topic, page_start, page_end, score, doc_name.")

    add_heading(doc, "2.3 Quiz & Study", level=2)
    add_bullet(doc, "QuestionGenerateRequest, QuestionSchema, QuizSubmitRequest, QuizSubmitResponse; MockPaperRequest; StudyPlan-related schemas.")

    # ─── 3. FILE INGESTION — LAYER BY LAYER ─────────────────────────────────────
    add_heading(doc, "3. File Ingestion — Layer by Layer", level=1)

    add_heading(doc, "3.1 Layer 1: Upload (API)", level=2)
    add_numbered(doc, "User selects PDF → POST /api/upload (file, exam, subject, doc_type, year, chapter).")
    add_numbered(doc, "Backend saves file to disk: /tmp/examai_uploads/{doc_id}_{filename}.pdf.")
    add_numbered(doc, "INSERT into PostgreSQL documents (id, filename, exam, subject, status=pending, file_path, …).")
    add_numbered(doc, "process_document.apply_async(…) → Celery parse_queue (Redis).")
    add_numbered(doc, "If S3_BUCKET_RAW set: background_tasks.add_task(_archive_raw_pdf) → Tier 0: upload raw PDF to S3 raw/<doc_id>/<filename>.")
    add_numbered(doc, "Response: DocumentResponse with id, status=pending.")

    add_heading(doc, "3.2 Layer 2: Parse (Celery parse_queue)", level=2)
    add_numbered(doc, "process_document task: UPDATE documents SET status='processing'.")
    add_numbered(doc, "parse_pdf(file_path): PyMuPDF (fitz) or Docling; output list of { page, content }. Optional OCR for scanned PDFs.")
    add_numbered(doc, "Images extracted to /tmp/examai_imgs/{doc_id} for optional ColPali indexing.")
    add_numbered(doc, "Chunking: page_count ≤ 50 → chunk_pages_fast (RecursiveCharacterTextSplitter); else chunk_pages_token_aware (BGE tokenizer, size 512, overlap 80). Output: child_chunks, parent_chunks.")
    add_numbered(doc, "Deduplicate by SHA256(content). Router: page_count < 100 → use_gemini, target_collection = exam_chunks_small; else exam_chunks_large.")
    add_numbered(doc, "If S3_BUCKET_CHUNKS set: upload_chunks_metadata(doc_id, exam, subject, child_chunks + parent_chunks) → Tier 1 JSON to S3.")
    add_numbered(doc, "For each batch of chunks (batch_size 128): embed_batch.apply_async(…) → embed_queue.")

    add_heading(doc, "3.3 Layer 3: Embed (Celery embed_queue)", level=2)
    add_numbered(doc, "embed_batch: If use_gemini, embed_texts_gemini(texts) → 3072-dim; on failure fallback to BGE and exam_chunks_large.")
    add_numbered(doc, "Else: embed_texts (BGE-M3 or sentence-transformers) → dense (and optional sparse for legacy collection).")
    add_numbered(doc, "Build points: id (chunk UUID), vector, payload (id, content, exam, subject, chapter, topic, page_start, page_end, doc_name, chunk_type, parent_id).")
    add_numbered(doc, "index_batch.apply_async(points_payload, …) → index_queue.")

    add_heading(doc, "3.4 Layer 4: Index (Celery index_queue)", level=2)
    add_numbered(doc, "index_batch: Sanitize payload (remove NUL). client.upsert(collection_name, points) in batches of 500.")
    add_numbered(doc, "INSERT into PostgreSQL chunks (id, doc_id, content, exam, subject, chapter, topic, page_start, page_end, chunk_type, …) ON CONFLICT DO NOTHING.")
    add_numbered(doc, "Last batch: UPDATE documents SET status='done', chunk_count, page_count.")

    # ─── 4. RETRIEVAL PIPELINE ─────────────────────────────────────────────────
    add_heading(doc, "4. Retrieval Pipeline (Tutor Query → Context)", level=1)

    add_heading(doc, "4.1 Order of Operations", level=2)
    add_numbered(doc, "Query rewriting: normalize (lowercase, collapse spaces) for stable cache keys and BM25.")
    add_numbered(doc, "Exact cache: Redis get_cached_chunks(rewritten_query, exam, subject). If hit → return chunks.")
    add_numbered(doc, "Semantic cache: embed query (BGE); get_cached_chunks_semantic(embedding); if similarity ≥ 0.92 to a cached query → return its chunks.")
    add_numbered(doc, "BM25 first: keyword_search_chunk_ids(rewritten_query, exam, subject) → PostgreSQL FTS on chunks.content → list of chunk IDs (candidate_chunk_ids).")
    add_numbered(doc, "Vector search: Qdrant search exam_chunks_small (Gemini vector) and exam_chunks_large (BGE vector), filter by exam/subject and optionally by candidate_chunk_ids. Adaptive K: multi_hop/conceptual use larger top_k.")
    add_numbered(doc, "Merge and deduplicate by chunk_id. Rerank: BGE reranker (passages truncated to 2000 chars). Take top rerank_top_n.")
    add_numbered(doc, "Cache result: set_cached_chunks(rewritten_query, chunks, exam, subject, query_embedding) for future exact and semantic hits.")

    add_heading(doc, "4.2 Where Retrieval Is Used", level=2)
    add_bullet(doc, "Agentic RAG (tutor path): classify_query → strategy (hyde_hybrid, self_rag, graph_rag, cag, crag, hybrid_rag, …) → _dispatch(strategy) → each strategy calls hybrid_retrieve or its own retrieval; hybrid_retrieve implements the pipeline above.")

    # ─── 5. TUTOR FLOW (LangGraph) ─────────────────────────────────────────────
    add_heading(doc, "5. Tutor Flow — Step by Step", level=1)

    add_heading(doc, "5.1 API Entry", level=2)
    add_numbered(doc, "POST /api/chat (ChatRequest) → run_graph(question, exam, subject, chapter, student_id, session_id).")

    add_heading(doc, "5.2 Graph Nodes", level=2)
    add_numbered(doc, "Supervisor: intent = MOCK_PAPER | QUIZ | PLAN | ANALYTICS | DOUBT. For chat, usually DOUBT → route to router.")
    add_numbered(doc, "Router: classify_query(user_query, use_llm=False by default) → query_type = factual | conceptual | numerical | multi_hop | visual.")
    add_numbered(doc, "Retriever: agentic_rag(question, exam, subject, chapter). Internal: classify → retrieve (e.g. hyde_rag, hybrid_rag) → grade (cross-encoder) → rewrite loop or generate → returns sources, generated_answer.")
    add_numbered(doc, "Grader: rerank_with_cross_encoder(user_query, retrieved_chunks, top_k=6); keep chunks above threshold; sets graded_chunks, max_grade_score.")
    add_numbered(doc, "after_grade: if graded_chunks or max_score > 0.3 or generated_answer or max iterations → tutor; else rewrite → retriever.")
    add_numbered(doc, "Tutor: expand_to_parent(chunks), _format_context, TUTOR_PROMPT + get_llm() → answer; FOLLOWUP_PROMPT → 2 follow-up questions; _finalize_answer → sources, generated_answer.")
    add_numbered(doc, "Reflect: score 1–5; if ≥ 3 or max iterations → END. Else retry with rewrite.")

    add_heading(doc, "5.3 Response", level=2)
    add_numbered(doc, "Chat route: state.generated_answer, state.sources → ChatResponse. If student_id set, INSERT user and assistant messages into chat_messages.")

    # ─── 6. CONFIGURATION & DEPLOYMENT ─────────────────────────────────────────
    add_heading(doc, "6. Configuration & Deployment Notes", level=1)
    add_bullet(doc, "DATABASE_URL, DATABASE_URL_SYNC, REDIS_URL, QDRANT_URL.")
    add_bullet(doc, "OPENAI_API_KEY, GEMINI_API_KEY. PREFER_GEMINI_LLM=true to use Gemini for chat when OpenAI quota exceeded.")
    add_bullet(doc, "AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION, S3_BUCKET_RAW, S3_BUCKET_CHUNKS for Tier 0/1.")
    add_bullet(doc, "use_bm25_first, bm25_candidate_limit, use_retrieval_cache, use_semantic_cache, retrieval_cache_ttl.")
    add_bullet(doc, "Run scripts/add_chunks_fts_index.sql once for BM25. Celery: parse_queue, embed_queue, index_queue.")

    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..")
    out_path = os.path.join(out_dir, "Page1-2_Working.docx")
    doc.save(out_path)
    print(f"Saved: {out_path}")
    return out_path


if __name__ == "__main__":
    main()
