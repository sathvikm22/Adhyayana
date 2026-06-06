"""app/core/config.py — All settings for Phase 1-4"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # ── LLM ──────────────────────────────────────────────────────────────────
    openai_api_key:   str = ""           # Optional; not used in recommended setup
    gemini_api_key:   str = ""           # Fallback for tutor (Gemini Flash)
    groq_api_key:     str = ""           # Primary tutor LLM (Groq Llama-3.x — paste in .env)
    groq_model:       str = "llama-3.1-8b-instant"  # fastest recommended Groq model for tutor
    ollama_base_url:  str = "http://localhost:11434" # Local Ollama for HyDE / fallback
    ollama_hyde_model: str = "mistral"   # Small local model for HyDE (hypothesis only)
    ollama_tutor_model: str = "mistral"  # Fallback for tutor if Groq/Gemini unavailable
    use_openai:       bool = False       # Set True only if you want OpenAI in the chain
    tavily_api_key:   str = ""           # Phase 2 CRAG web fallback

    # ── LangSmith tracing ────────────────────────────────────────────────────
    langchain_api_key:        str = ""
    langchain_tracing_v2:     str = "true"
    langchain_project:        str = "examai-engine"
    langchain_endpoint:       str = "https://api.smith.langchain.com"

    # ── Databases ─────────────────────────────────────────────────────────────
    database_url:     str = "postgresql+asyncpg://examai:examai_pass@localhost:5432/examai"
    database_url_sync: str = "postgresql+psycopg2://examai:examai_pass@localhost:5432/examai"
    redis_url:        str = "redis://localhost:6379/0"

    # ── Qdrant ────────────────────────────────────────────────────────────────
    qdrant_url:                       str = "http://localhost:6333"
    qdrant_collection_chunks:         str = "exam_chunks"
    qdrant_collection_parent:         str = "exam_parent_chunks"
    qdrant_collection_images:         str = "exam_page_images"
    qdrant_collection_communities:    str = "exam_communities"
    # Adaptive embedding: small docs → Gemini (3072), large docs → BGE-M3 (1024)
    qdrant_collection_small_docs:     str = "exam_chunks_small"   # Gemini embeddings
    qdrant_collection_large_docs:     str = "exam_chunks_large"   # BGE-M3 embeddings
    small_doc_page_threshold:         int = 100   # < 100 pages → Gemini; >= 100 → BGE-M3
    gemini_embedding_model:            str = "models/gemini-embedding-001"  # v1beta; use gemini-embedding-001 not embedding-001
    gemini_embedding_dim:             int = 3072  # gemini-embedding-001 returns 3072; Qdrant exam_chunks_small must match

    # ── Neo4j ─────────────────────────────────────────────────────────────────
    neo4j_uri:      str = "bolt://localhost:7687"
    neo4j_user:     str = "neo4j"
    neo4j_password: str = "examai_neo4j"

    # ── Embeddings ────────────────────────────────────────────────────────────
    embedding_model:       str = "BAAI/bge-m3"
    embedding_dim:         int = 1024
    embedding_batch_size:  int = 128  # GPU/MPS batch size for encode
    child_chunk_size:      int = 512
    parent_chunk_size:     int = 2048
    # Token-aware chunking (BGE tokenizer). Below this page count we use fast chunker (no tokenizer).
    token_chunk_size:           int = 512
    token_chunk_overlap:        int = 80
    token_chunker_page_threshold: int = 50  # use fast chunker for docs with <= this many pages

    # ── RAG thresholds ────────────────────────────────────────────────────────
    relevance_threshold: float = 0.35  # CRAG: below this use textbook anyway; only web when no chunks (was 0.6, too strict)
    max_rag_iterations:  int   = 3
    # Reranker (after hybrid retrieval)
    reranker_model:       str = "BAAI/bge-reranker-v2-m3"  # or BAAI/bge-reranker-large
    reranker_top_n:       int = 4
    use_adaptive_retrieval: bool = True  # hybrid Gemini + BGE-M3 search + rerank
    use_llm_router: bool = False  # False = keyword-only router (faster tutor); True = LLM-based query classification
    # Tiered retrieval: Redis cache (Tier 3) + BM25 first (keyword) then vector on subset
    use_retrieval_cache: bool = True   # Redis cache for hottest queries
    retrieval_cache_ttl: int = 3600   # seconds (1 hour)
    use_bm25_first: bool = True        # PG full-text search first, then vector search on that subset
    bm25_candidate_limit: int = 50     # max chunk IDs from keyword pass to filter vector search
    reranker_max_passage_chars: int = 2000  # truncate passages before rerank to avoid buffer errors
    use_semantic_cache: bool = True         # match by embedding similarity when exact cache misses
    semantic_cache_similarity_threshold: float = 0.92
    semantic_cache_max_scan: int = 200      # max cache entries to scan for semantic match
    use_query_rewriting: bool = True        # normalize/expand query before cache and retrieval
    adaptive_k_multi_hop: int = 16           # top_k for multi_hop/conceptual; default 10 for factual

    # ── AWS S3 / Glacier (Tier 0 raw PDFs, Tier 1 chunk metadata) ─────────────
    aws_access_key_id:     str = ""
    aws_secret_access_key: str = ""
    aws_region:            str = "us-east-1"
    s3_bucket_raw:         str = ""   # Tier 0: raw PDFs (or use S3 Standard; Glacier via lifecycle)
    s3_bucket_chunks:      str = ""   # Tier 1: chunk JSON + metadata (optional)
    s3_tier0_prefix:       str = "raw/"
    s3_tier1_prefix:       str = "chunks/"

    # ── LLM defaults ─────────────────────────────────────────────────────────
    llm_model:          str = "gpt-4o-mini"
    llm_temperature:    float = 0.0
    llm_max_tokens:     int = 1024
    prefer_gemini_llm:  bool = False  # Deprecated; use GROQ_API_KEY + GEMINI_API_KEY instead

    # ── Celery ────────────────────────────────────────────────────────────────
    celery_broker_url:       str = "redis://localhost:6379/1"
    celery_result_backend:  str = "redis://localhost:6379/2"
    celery_queue_parse:     str = "parse_queue"
    celery_queue_embed:     str = "embed_queue"
    celery_queue_index:     str = "index_queue"
    celery_embed_batch_size: int = 128   # chunks per embed task (GPU-friendly)
    celery_index_batch_size: int = 500   # vectors per Qdrant upsert
    ingestion_start_key_ttl: int = 86400 # Redis TTL for doc start timestamp (seconds)

    # ── Auth (JWT for login) ───────────────────────────────────────────────────
    jwt_secret_key:     str = "examai-change-in-production"
    jwt_algorithm:     str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 days

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
