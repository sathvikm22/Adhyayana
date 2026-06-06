# What to Do Now — Adhyayana RAG & Storage

## 1. Run the FTS index (BM25-first retrieval)

You must be **in the backend directory** (you already are when the prompt shows `backend %`). Do **not** run `cd backend` again.

```bash
# From backend directory (backend %):
psql "postgresql://examai:examai_pass@localhost:5432/examai" -f scripts/add_chunks_fts_index.sql
```

If you use a different Postgres user/host/db, set `DATABASE_URL` and run:

```bash
psql "$DATABASE_URL" -f scripts/add_chunks_fts_index.sql
```

This creates the GIN index on `chunks.content` so keyword search works.

---

## 2. Restart backend (and Celery if you use it)

- Restart the FastAPI backend so it loads the new retrieval (query rewrite, semantic cache, adaptive K) and optional S3 code.
- If you run Celery workers for ingestion, restart them so new uploads can trigger Tier 0/1 S3 uploads when configured.

---

## 3. Optional: AWS S3 / Glacier (Tier 0 & 1)

To enable archiving of raw PDFs and chunk metadata to S3 (free tier friendly):

1. Create S3 buckets in the **same region as `AWS_REGION`** (e.g. `ap-south-1`): one for raw PDFs (e.g. `examai-raw-docs`) and optionally one for chunk metadata (e.g. `examai-chunks`).
2. Add to `.env` in **backend**:

   ```env
   AWS_ACCESS_KEY_ID=your_key
   AWS_SECRET_ACCESS_KEY=your_secret
   AWS_REGION=us-east-1
   S3_BUCKET_RAW=adhyayana-docs
   # Optional: second bucket or same bucket with prefix for chunk metadata
   S3_BUCKET_CHUNKS=adhyayana-docs
   ```

3. Install dependency (if not already): `pip install boto3`
4. On each upload, the backend will:
   - **Tier 0**: Upload the raw PDF to `s3://S3_BUCKET_RAW/raw/<doc_id>/<filename>` (background task).
   - **Tier 1**: After Celery chunks the document, upload chunk metadata JSON to `s3://S3_BUCKET_CHUNKS/chunks/<doc_id>.json` (optional; only if `S3_BUCKET_CHUNKS` is set).

To use **Glacier** for cold storage, add a lifecycle rule on the bucket to transition objects to Glacier after a set number of days.

---

## 4. Optional: Tune retrieval

In `.env` you can set:

| Variable | Default | Effect |
|----------|---------|--------|
| `USE_QUERY_REWRITING` | true | Normalize query before cache and retrieval. |
| `USE_SEMANTIC_CACHE` | true | Match by embedding similarity when exact cache misses. |
| `SEMANTIC_CACHE_SIMILARITY_THRESHOLD` | 0.92 | Min similarity for semantic cache hit. |
| `USE_BM25_FIRST` | true | Run keyword search before vector search. |
| `USE_RETRIEVAL_CACHE` | true | Use Redis for exact + semantic cache. |
| `ADAPTIVE_K_MULTI_HOP` | 16 | top_k for multi_hop/conceptual queries (factual stays 10). |

---

## 5. Summary of what was added

- **Query rewriting**: Normalized query used for cache key and BM25/vector.
- **Semantic cache**: On exact cache miss, query is embedded and compared to cached embeddings; if similarity ≥ threshold, cached chunks are returned.
- **Adaptive K**: Tutor/agentic path passes `query_type`; multi_hop/conceptual use larger K.
- **Tier 0 (S3)**: Optional upload of raw PDF on document upload (background).
- **Tier 1 (S3)**: Optional upload of chunk metadata after Celery chunking.
- **Tier 2**: Qdrant (unchanged).
- **Tier 3**: Redis exact + semantic retrieval cache (unchanged concept, now with embeddings stored for semantic lookup).

Run step 1 (FTS index) and step 2 (restart) to get the full retrieval pipeline. Configure step 3 only if you want S3/Glacier.
