# Document ingestion — architecture and performance

This doc describes the **redesigned ingestion pipeline** for high-throughput processing of large PDFs (500–1000+ pages) and how to tune it.

---

## Architecture: parse → embed → index

The pipeline is split into three queues so parsing, embedding, and indexing can scale independently:

```
PDF upload → parse_queue → embed_queue → index_queue
                 │              │              │
                 ▼              ▼              ▼
            process_document  embed_batch   index_batch
            (parse, chunk,    (BGE-M3      (Qdrant upsert
             dedupe, push     encode,       + PG insert,
             to embed_queue)  push to       last batch
                             index_queue)  updates doc status)
```

- **parse_queue**: `process_document` — Parse PDF (PyMuPDF), token-aware chunk, dedupe by content hash, push chunk batches to `embed_queue`. Optional ColPali image indexing runs here after enqueueing.
- **embed_queue**: `embed_batch` — Embed one batch with **Gemini** (small docs) or **BGE-M3** (large docs), push to `index_queue`.
- **index_queue**: `index_batch` — Upsert to the chosen Qdrant collection (small or large), bulk insert chunk rows into PostgreSQL. The **last** batch updates document status to `done`.

**Document size router (adaptive embeddings)**  
- **&lt; 100 pages** → Gemini embeddings → `exam_chunks_small` (e.g. 768 dim, configurable).  
- **≥ 100 pages** → BGE-M3 embeddings → `exam_chunks_large` (1024 dim).  

**Query pipeline**  
- Embed query with **both** Gemini and BGE-M3; search `exam_chunks_small` and `exam_chunks_large`; merge results; **rerank** with BGE reranker; send top passages to LLM. See `app/rag/adaptive_retrieval.py` and `app/rag/reranker.py`.

**Benefits**: Embedding can run on GPU-heavy workers; small docs use fast Gemini API; large docs use local BGE-M3; retrieval uses both collections and reranking for better answers.

---

## Features

| Feature | Description |
|--------|-------------|
| **Token-aware chunking** | `app/ingestion/token_chunker.py` uses BGE-M3 tokenizer; chunk size and overlap in tokens (default 512 / 80); best-effort sentence-boundary splits. |
| **Chunk deduplication** | Before embedding, chunks are hashed (SHA256); duplicates within a document are dropped to avoid re-embedding repeated sections. |
| **Batch streaming** | Chunks are sent to the embed queue in batches (default 128). Embedder uses `embedding_batch_size` (default 128) for GPU-friendly encode. |
| **Streaming Qdrant upsert** | Index worker upserts in batches (default 500 points per batch) so vectors are written continuously. |
| **Monitoring** | Logs: pages parsed, chunks (after dedupe), embed throughput (chunks/s), total ingestion time and chunks/s when the document completes. |

---

## Where time is spent

| Step | What happens | Bottleneck? |
|------|------------------------------|-------------|
| Parse | PyMuPDF extracts text + images | Low (seconds per 100 pages) |
| Chunk | Token-aware split + dedupe | Low |
| Embed | BGE-M3 per batch (embed_queue) | **Main cost** |
| Index | Qdrant upsert + PG insert | Low (batched) |
| Image index | ColPali (optional) | Optional |

---

## Running workers

**Option A — Single worker (all queues)**  
Good for development or low volume. From project root:

```bash
./run_celery_worker.sh
```

This runs one worker consuming `parse_queue`, `embed_queue`, and `index_queue` (default concurrency 4).

**Option B — Separate workers (recommended for production)**  
Scale parse / embed / index independently. Run in separate terminals:

```bash
./run_celery_parse_worker.sh   # parse_queue, -c 2
./run_celery_embed_worker.sh   # embed_queue, -c 2 (GPU-friendly)
./run_celery_index_worker.sh   # index_queue, -c 4
```

Upload endpoint is unchanged: it enqueues `process_document` to `parse_queue`.

---

## Configuration (env / config)

In `backend/.env` (or `app/core/config.py`):

| Variable | Default | Description |
|----------|---------|-------------|
| `EMBEDDING_BATCH_SIZE` | 128 | Chunks per encode batch (GPU/MPS). Lower (64) if OOM. |
| `CELERY_EMBED_BATCH_SIZE` | 128 | Chunks per task sent to embed_queue. |
| `CELERY_INDEX_BATCH_SIZE` | 500 | Vectors per Qdrant upsert in index_batch. |
| `TOKEN_CHUNK_SIZE` | 512 | Target chunk size in tokens (token-aware chunker). |
| `TOKEN_CHUNK_OVERLAP` | 80 | Overlap in tokens between consecutive chunks. |
| `CELERY_QUEUE_PARSE` | parse_queue | Queue name for parse worker. |
| `CELERY_QUEUE_EMBED` | embed_queue | Queue name for embed worker. |
| `CELERY_QUEUE_INDEX` | index_queue | Queue name for index worker. |

---

## Target performance (after redesign)

- **30 pages**: &lt; 30 s end-to-end (parse + chunk + embed + index).
- **500 pages**: ~2–4 min.
- **1000 pages**: ~5–8 min.

Actual times depend on hardware (GPU/MPS vs CPU), number of embed workers, and batch sizes.

---

## Tuning for 500–1000 page textbooks

1. **Increase embedding batch size**  
   `EMBEDDING_BATCH_SIZE=128` (or 96 if OOM). Embed worker keeps the model in memory; larger batches improve GPU utilization.

2. **Run dedicated embed workers**  
   Use Option B and give embed workers more resources (e.g. one worker per GPU).

3. **Larger token chunks**  
   `TOKEN_CHUNK_SIZE=768` (or 1024) → fewer chunks per page → less embedding work; retrieval may be coarser.

4. **Optional: FlagEmbedding**  
   `pip install FlagEmbedding` for BGE-M3 dense + sparse and potentially faster encode.

5. **Image indexing**  
   ColPali runs in `process_document` after pushing to embed_queue. For very large books you can skip or limit it in code (e.g. by page count).

6. **Faster embedding models (BGE-M3 is slow)**  
   You can switch the **local** embedder (used for large docs and when Gemini fails) to a faster model via `.env`:

   | Use case | Set in .env | Notes |
   |----------|-------------|--------|
   | **Default** | `EMBEDDING_MODEL=BAAI/bge-m3` `EMBEDDING_DIM=1024` | Best quality, slower on CPU/MPS. |
   | **Faster, good quality** | `EMBEDDING_MODEL=Snowflake/snowflake-arctic-embed-s` `EMBEDDING_DIM=384` | Snowflake Arctic Embed S: 33M params, 384 dim; much faster, strong retrieval. |
   | **Even faster (CPU)** | `EMBEDDING_MODEL=sentence-transformers/static-similarity-mrl-multilingual-v1` `EMBEDDING_DIM=1024` | Static MRL: 100–400× faster on CPU, ~85% of large-model quality. |
   | **Larger / better recall** | `Snowflake/snowflake-arctic-embed-m` (768) or `snowflake-arctic-embed-l` (1024) | Trade speed for quality. |

   If you change `EMBEDDING_MODEL` or `EMBEDDING_DIM`, **restart the Celery worker**. If the dimension changes, delete the `exam_chunks_large` collection in Qdrant (or let the app recreate it on startup if your indexer creates it with the new dimension) and re-upload documents so vectors match the new size.

   **Steps for Snowflake Arctic Embed S (already set in `backend/.env`):**  
   1. From `backend/`: `python scripts/delete_exam_chunks_large.py`  
   2. Restart Celery worker and backend (so the collection is recreated with 384 dim).  
   3. Re-upload a test PDF.  

   **If Qdrant reports "expected dim: 768, got 3072" for exam_chunks_small:** Gemini returns 3072-dim vectors. Delete the small collection so it is recreated with 3072: from `backend/` run `python scripts/delete_exam_chunks_small.py`, then restart backend and Celery.

   **CPU max speed (no collection delete):** In `.env` set `EMBEDDING_MODEL=sentence-transformers/static-similarity-mrl-multilingual-v1` and `EMBEDDING_DIM=1024`; restart worker only.

---

## Idempotency and retries

- Chunk inserts use `ON CONFLICT DO NOTHING`; safe to retry.
- Qdrant upserts are overwrites by point id; safe to retry.
- Document status is set to `done` only by the **last** `index_batch` for that doc (using `batch_index` and `total_batches`). Retries on earlier batches do not change status incorrectly.

---

## Related

- Service URLs and startup: [LOCALHOST_URLS.md](LOCALHOST_URLS.md).
- Token chunker: `backend/app/ingestion/token_chunker.py`.
- Celery tasks and queue routing: `backend/tasks/celery_tasks.py`.
