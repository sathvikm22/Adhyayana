# Retrieval and Storage Tiers

## Retrieval pipeline (full flow)

```
Query
  → Query rewriting (normalize, optional LLM expand)
  → Redis cache (exact key)
  → Semantic cache (embedding similarity; if enabled)
  → BM25 / keyword (PostgreSQL FTS) → candidate chunk IDs
  → Vector search on subset (Qdrant; adaptive K for multi_hop/conceptual)
  → Rerank (BGE; passage truncation)
  → Cache result (exact + embedding for semantic)
  → LLM
```

### Components

| Step | Config | Description |
|------|--------|-------------|
| **Query rewriting** | `USE_QUERY_REWRITING=true` | Normalize query (lowercase, collapse spaces) for consistent cache keys and retrieval. |
| **Exact cache** | `USE_RETRIEVAL_CACHE=true` | Redis: hash(rewritten_query \| exam \| subject) → chunks. |
| **Semantic cache** | `USE_SEMANTIC_CACHE=true` | On exact miss, compare query embedding to cached embeddings; return chunks if similarity ≥ threshold. |
| **BM25 first** | `USE_BM25_FIRST=true` | PostgreSQL full-text search on `chunks.content` → candidate chunk IDs to filter vector search. |
| **Adaptive K** | `ADAPTIVE_K_MULTI_HOP=16` | For multi_hop/conceptual queries, use larger top_k (default 10 for factual). |
| **Rerank** | `RERANKER_TOP_N=5` | BGE reranker; passages truncated to `RERANKER_MAX_PASSAGE_CHARS=2000`. |

### Config summary

- `USE_QUERY_REWRITING=true` — normalize query before cache and retrieval.
- `USE_RETRIEVAL_CACHE=true`, `RETRIEVAL_CACHE_TTL=3600` — Redis cache (Tier 3).
- `USE_SEMANTIC_CACHE=true`, `SEMANTIC_CACHE_SIMILARITY_THRESHOLD=0.92`, `SEMANTIC_CACHE_MAX_SCAN=200`.
- `USE_BM25_FIRST=true`, `BM25_CANDIDATE_LIMIT=50` — keyword pass before vector.
- `ADAPTIVE_K_MULTI_HOP=16` — top_k for multi_hop/conceptual.
- Run `scripts/add_chunks_fts_index.sql` once for BM25-first (see WHAT_TO_DO_NOW.md).

---

## Storage tiers

| Tier | Store | Purpose | Implemented |
|------|--------|---------|-------------|
| **0** | S3 / Glacier | Raw PDFs (cold archive) | Yes: `app/storage/s3_tiers.upload_raw_pdf`; optional on upload. |
| **1** | S3 | Chunk metadata + content preview | Yes: `upload_chunks_metadata`; optional in Celery after chunking. |
| **2** | Qdrant | Precomputed embeddings (vectors) | Yes: current. |
| **3** | Redis | Hottest query results (retrieval cache) | Yes: exact + semantic. |

### AWS (free tier)

- **S3**: 5 GB Standard, 20k GET, 2k PUT/month for 12 months. Then ~$0.023/GB/month.
- **Glacier**: Cheaper archive; add lifecycle rule on bucket to move old objects to Glacier.
- Set in `.env`: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET_RAW` (and optionally `S3_BUCKET_CHUNKS`).

### When to use Tier 0/1

- **Tier 0**: Set `S3_BUCKET_RAW` to archive every uploaded PDF to S3 (optional). Use lifecycle to move to Glacier for cold storage.
- **Tier 1**: Set `S3_BUCKET_CHUNKS` to store chunk metadata JSON per document (optional). Chunks remain in Postgres + Qdrant; S3 is for backup/durability.
