"""tasks/celery_tasks.py — Async PDF ingestion pipeline (parse → embed → index).

Architecture:
  parse_queue:  process_document (parse, token-aware chunk, dedupe, push to embed_queue)
  embed_queue:  embed_batch (embed chunk batch, push to index_queue)
  index_queue:  index_batch (Qdrant upsert + PG insert; last batch updates doc status)

Run workers:
  celery -A tasks.celery_tasks worker -Q parse_queue -c 2
  celery -A tasks.celery_tasks worker -Q embed_queue -c 2
  celery -A tasks.celery_tasks worker -Q index_queue -c 4
"""
import os
import time
import uuid
from typing import Any

from celery import Celery
from loguru import logger

from app.core.config import settings

celery_app = Celery(
    "examai",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.task_serializer = "json"
celery_app.conf.result_serializer = "json"
celery_app.conf.accept_content = ["json"]
celery_app.conf.timezone = "UTC"

# Queue routing: separate parse / embed / index for scaling
celery_app.conf.task_routes = {
    "process_document": {"queue": settings.celery_queue_parse},
    "embed_batch": {"queue": settings.celery_queue_embed},
    "index_batch": {"queue": settings.celery_queue_index},
}
from kombu import Queue
celery_app.conf.task_queues = (
    Queue(settings.celery_queue_parse),
    Queue(settings.celery_queue_embed),
    Queue(settings.celery_queue_index),
)
celery_app.conf.task_default_queue = settings.celery_queue_parse


def _sanitize_nul(obj: Any) -> Any:
    """Remove NUL (0x00) from strings so JSON/Qdrant/DB accept them. Recurse into dicts and lists."""
    if isinstance(obj, str):
        return obj.replace("\x00", " ")
    if isinstance(obj, dict):
        return {k: _sanitize_nul(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_nul(v) for v in obj]
    return obj


def _get_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine(settings.database_url_sync)
    return sessionmaker(bind=engine)()


def _update_doc_status(doc_id: str, status: str, error: str = None, chunk_count: int = 0, page_count: int = 0):
    from sqlalchemy import text as sqlt
    with _get_session() as db:
        db.execute(sqlt("""
            UPDATE documents SET status=:s, error_msg=:e,
            chunk_count=:cc, page_count=:pc, updated_at=NOW()
            WHERE id=:id
        """), {"s": status, "e": error, "cc": chunk_count, "pc": page_count, "id": doc_id})
        db.commit()


@celery_app.task(bind=True, name="process_document", max_retries=3)
def process_document(
    self,
    doc_id: str,
    file_path: str,
    exam: str,
    subject: str,
    doc_type: str,
    year: int,
    chapter: str,
):
    """
    Parse PDF, token-aware chunk, dedupe, then push chunk batches to embed_queue.
    Does not embed or index; embed_batch and index_batch do that.
    """
    from tasks.celery_tasks import embed_batch

    try:
        _update_doc_status(doc_id, "processing")
        start_time = time.time()

        from app.ingestion.parser import parse_pdf
        from app.ingestion.token_chunker import chunk_pages_token_aware, deduplicate_chunks_by_hash

        img_dir = f"/tmp/examai_imgs/{doc_id}"
        os.makedirs(img_dir, exist_ok=True)
        pages, images = parse_pdf(file_path, output_dir=img_dir)
        if not pages:
            _update_doc_status(doc_id, "error", "No text extracted from PDF")
            return

        page_count = len(pages)
        doc_name = os.path.basename(file_path)
        year_val = year if year else None

        # Fast path: small docs use RecursiveCharacterTextSplitter (~<1s). Large docs use token-aware.
        threshold = getattr(settings, "token_chunker_page_threshold", 50)
        if page_count <= threshold:
            from app.ingestion.chunker import chunk_pages_fast
            child_chunks, parent_chunks = chunk_pages_fast(
                pages, exam=exam, subject=subject, chapter=chapter or "",
                year=year_val, doc_id=doc_id, doc_name=doc_name,
            )
        else:
            child_chunks, parent_chunks = chunk_pages_token_aware(
                pages, exam=exam, subject=subject, chapter=chapter or "",
                year=year_val, doc_id=doc_id, doc_name=doc_name,
            )
        child_chunks = deduplicate_chunks_by_hash(child_chunks)
        parent_chunks = deduplicate_chunks_by_hash(parent_chunks)

        total_chunks = len(child_chunks) + len(parent_chunks)
        # Document size router: small docs → Gemini + collection_small_docs; large → BGE-M3 + collection_large_docs
        threshold = getattr(settings, "small_doc_page_threshold", 100)
        use_gemini = page_count < threshold
        target_collection = (
            getattr(settings, "qdrant_collection_small_docs", "exam_chunks_small")
            if use_gemini
            else getattr(settings, "qdrant_collection_large_docs", "exam_chunks_large")
        )
        logger.info(
            f"[{doc_id}] Parsed {page_count} pages | "
            f"{len(child_chunks)} child + {len(parent_chunks)} parent chunks (after dedupe) | "
            f"router={'Gemini→' + target_collection if use_gemini else 'BGE-M3→' + target_collection}"
        )

        # Tier 1 (S3): optional upload of chunk metadata for cold storage
        if getattr(settings, "s3_bucket_chunks", ""):
            try:
                from app.storage.s3_tiers import upload_chunks_metadata
                all_chunks = child_chunks + parent_chunks
                upload_chunks_metadata(doc_id, exam, subject or "", all_chunks)
            except Exception as s3_e:
                logger.debug("[%s] Tier 1 S3 upload skipped: %s", doc_id, s3_e)

        doc_meta = {
            "doc_name": doc_name,
            "exam": exam,
            "subject": subject or "",
            "chapter": chapter or "",
            "year": year_val or 0,
        }
        batch_size = getattr(settings, "celery_embed_batch_size", 128)
        n_child_batches = (len(child_chunks) + batch_size - 1) // batch_size if child_chunks else 0
        n_parent_batches = (len(parent_chunks) + batch_size - 1) // batch_size if parent_chunks else 0
        total_batches = n_child_batches + n_parent_batches
        batch_index = 0

        for start in range(0, len(child_chunks), batch_size):
            batch = child_chunks[start : start + batch_size]
            embed_batch.apply_async(
                args=[
                    doc_id,
                    batch_index,
                    total_batches,
                    "child",
                    [{
                        "id": c["id"], "content": c["content"], "parent_id": c.get("parent_id"),
                        "page_start": c.get("page_start", 0), "page_end": c.get("page_end", 0),
                        "topic": c.get("topic", ""), "token_count": c.get("token_count", 0),
                    } for c in batch],
                    doc_meta,
                    page_count,
                    total_chunks,
                    start_time,
                    use_gemini,
                    target_collection,
                ],
                queue=settings.celery_queue_embed,
            )
            batch_index += 1

        for start in range(0, len(parent_chunks), batch_size):
            batch = parent_chunks[start : start + batch_size]
            embed_batch.apply_async(
                args=[
                    doc_id,
                    batch_index,
                    total_batches,
                    "parent",
                    [{
                        "id": p["id"], "content": p["content"], "parent_id": None,
                        "page_start": p.get("page_start", 0), "page_end": p.get("page_end", 0),
                        "topic": p.get("topic", ""), "token_count": p.get("token_count", 0),
                    } for p in batch],
                    doc_meta,
                    page_count,
                    total_chunks,
                    start_time,
                    use_gemini,
                    target_collection,
                ],
                queue=settings.celery_queue_embed,
            )
            batch_index += 1

        # Optional: image indexing (best-effort, non-blocking)
        try:
            from app.ingestion.image_indexer import index_pdf_images
            indexed = index_pdf_images(file_path, doc_id, exam, subject or "", chapter=chapter or "", batch_size=8)
            logger.info(f"[{doc_id}] ColPali indexed {indexed} pages")
        except Exception as img_e:
            logger.warning(f"[{doc_id}] Image indexing skipped: {img_e}")

        parse_elapsed = time.time() - start_time
        logger.info(f"[{doc_id}] Parse+chunk done in {parse_elapsed:.1f}s | {total_batches} batches to embed_queue")

    except Exception as e:
        logger.error("[%s] Parse failed: %s" % (doc_id, str(e)), exc_info=True)
        _update_doc_status(doc_id, "error", str(e)[:500])
        raise self.retry(exc=e, countdown=60)


@celery_app.task(bind=True, name="embed_batch", max_retries=3)
def embed_batch(
    self,
    doc_id: str,
    batch_index: int,
    total_batches: int,
    chunk_type: str,
    chunk_batch: list[dict],
    doc_meta: dict,
    page_count: int,
    total_chunk_count: int,
    start_time: float,
    use_gemini: bool = False,
    target_collection: str = "",
):
    """Embed one batch: Gemini for small docs, BGE-M3 for large; push to index_queue."""
    from app.ingestion.embedder import embed_texts
    from app.ingestion.gemini_embedder import embed_texts_gemini
    from tasks.celery_tasks import index_batch

    if not chunk_batch:
        return

    try:
        texts = [c["content"] for c in chunk_batch]
        t0 = time.time()
        use_gemini_final = use_gemini and target_collection
        if use_gemini_final:
            vectors = embed_texts_gemini(texts)
            if len(vectors) != len(texts):
                # Gemini failed or returned wrong count → fall back to BGE-M3 so doc still gets indexed
                logger.warning(
                    f"[{doc_id}] Gemini returned {len(vectors)} vectors for {len(texts)} chunks; falling back to BGE-M3 → exam_chunks_large"
                )
                use_gemini_final = False
                target_collection = getattr(settings, "qdrant_collection_large_docs", "exam_chunks_large")
                coll = target_collection
                embs = embed_texts(texts, show_progress=False)
            else:
                embs = [type("E", (), {"dense_vector": v, "sparse_indices": [], "sparse_values": []})() for v in vectors]
        else:
            embs = embed_texts(texts, show_progress=False)
        if use_gemini_final and not embs:
            logger.warning(f"[{doc_id}] Gemini produced no embeddings; falling back to BGE-M3 → exam_chunks_large")
            use_gemini_final = False
            target_collection = getattr(settings, "qdrant_collection_large_docs", "exam_chunks_large")
            coll = target_collection
            embs = embed_texts(texts, show_progress=False)
        elapsed = time.time() - t0
        throughput = len(texts) / elapsed if elapsed > 0 else 0
        logger.info(
            f"[{doc_id}] embed_batch {batch_index + 1}/{total_batches} ({chunk_type}) "
            f"| {'Gemini' if use_gemini_final else 'BGE-M3'} | {len(texts)} chunks in {elapsed:.2f}s | {throughput:.1f} chunks/s"
        )

        exam = doc_meta.get("exam", "")
        subject = doc_meta.get("subject", "")
        chapter = doc_meta.get("chapter", "")
        doc_name = doc_meta.get("doc_name", "")
        year = doc_meta.get("year", 0)

        points_payload: list[dict] = []
        chunk_rows: list[dict] = []
        if not use_gemini_final:
            coll = target_collection or (
            settings.qdrant_collection_chunks if chunk_type == "child" else settings.qdrant_collection_parent
            )
        else:
            coll = target_collection

        for c, emb in zip(chunk_batch, embs):
            dense = getattr(emb, "dense_vector", emb) if not isinstance(emb, list) else emb
            if not dense:
                continue
            qid = str(uuid.uuid4())
            payload = {
                "id": str(c["id"]),
                "content": c["content"],
                "exam": exam,
                "subject": subject,
                "chapter": chapter,
                "topic": c.get("topic", ""),
                "page_start": c.get("page_start", 0),
                "page_end": c.get("page_end", 0),
                "doc_name": doc_name,
                "year": year,
                "chunk_type": chunk_type,
                "parent_id": c.get("parent_id"),
            }
            if chunk_type == "parent":
                payload["parent_id"] = None
            if use_gemini_final:
                point = {"id": qid, "vector": {"dense": dense}, "payload": payload}
            else:
                point = {
                    "id": qid,
                    "vector": {
                        "dense": dense,
                        "sparse": {"indices": getattr(emb, "sparse_indices", [0]), "values": getattr(emb, "sparse_values", [0.0])},
                    },
                    "payload": payload,
                }
            points_payload.append(point)
            chunk_rows.append({
                "id": c["id"],
                "qdrant_id": qid,
                "parent_id": c.get("parent_id"),
                "content": c["content"],
                "page_start": c.get("page_start", 0),
                "page_end": c.get("page_end", 0),
                "topic": c.get("topic", ""),
                "token_count": c.get("token_count", 0),
            })

        index_batch.apply_async(
            args=[
                doc_id,
                batch_index,
                total_batches,
                chunk_type,
                points_payload,
                chunk_rows,
                doc_meta,
                page_count,
                total_chunk_count,
                start_time,
                coll,
            ],
            queue=settings.celery_queue_index,
        )

    except Exception as e:
        logger.error(
            "[%s] embed_batch %s failed: %s" % (doc_id, batch_index, str(e)),
            exc_info=True,
        )
        raise self.retry(exc=e, countdown=30)


@celery_app.task(bind=True, name="index_batch", max_retries=3)
def index_batch(
    self,
    doc_id: str,
    batch_index: int,
    total_batches: int,
    chunk_type: str,
    points_payload: list[dict],
    chunk_rows: list[dict],
    doc_meta: dict,
    page_count: int,
    total_chunk_count: int,
    start_time: float,
    target_collection: str = "",
):
    """Upsert vectors to Qdrant and insert chunk rows into PostgreSQL. Last batch updates doc status."""
    from app.ingestion.indexer import get_qdrant_client
    from qdrant_client.models import PointStruct, SparseVector
    from sqlalchemy import text as sqlt

    if not points_payload and not chunk_rows:
        if batch_index == total_batches - 1:
            _update_doc_status(doc_id, "done", chunk_count=total_chunk_count, page_count=page_count)
        return

    try:
        client = get_qdrant_client()
        index_batch_size = getattr(settings, "celery_index_batch_size", 500)
        collection = target_collection or (
            settings.qdrant_collection_chunks if chunk_type == "child" else settings.qdrant_collection_parent
        )

        points = []
        for p in points_payload:
            vid = p["id"]
            vec = p["vector"]
            dense = vec["dense"]
            sparse = vec.get("sparse", {})
            payload = _sanitize_nul(p["payload"])  # PDF text can contain NUL; JSON/Qdrant reject it
            # Adaptive collections (small_docs, large_docs) are dense-only; legacy exam_chunks can have sparse
            if (
                chunk_type == "child"
                and sparse
                and sparse.get("indices")
                and collection == settings.qdrant_collection_chunks
            ):
                points.append(
                    PointStruct(
                        id=vid,
                        vector={
                            "dense": dense,
                            "sparse": SparseVector(
                                indices=sparse.get("indices", [0]),
                                values=sparse.get("values", [0.0]),
                            ),
                        },
                        payload=payload,
                    )
                )
            else:
                points.append(
                    PointStruct(id=vid, vector={"dense": dense}, payload=payload)
                )

        for i in range(0, len(points), index_batch_size):
            batch = points[i : i + index_batch_size]
            client.upsert(collection_name=collection, points=batch)

        with _get_session() as db:
            BULK = 80
            for start in range(0, len(chunk_rows), BULK):
                batch = chunk_rows[start : start + BULK]
                values = ", ".join(
                    f"(:id_{i}, :doc_id_{i}, :parent_id_{i}, :qid_{i}, :exam_{i}, :sub_{i}, :ch_{i}, :topic_{i}, :year_{i}, :content_{i}, :ps_{i}, :pe_{i}, :ct_{i}, :tc_{i})"
                    for i in range(len(batch))
                )
                params: dict[str, Any] = {}
                for i, row in enumerate(batch):
                    params[f"id_{i}"] = row["id"]
                    params[f"doc_id_{i}"] = doc_id
                    params[f"parent_id_{i}"] = row.get("parent_id")
                    params[f"qid_{i}"] = row.get("qdrant_id", "")
                    params[f"exam_{i}"] = _sanitize_nul(doc_meta.get("exam", ""))
                    params[f"sub_{i}"] = _sanitize_nul(doc_meta.get("subject", ""))
                    params[f"ch_{i}"] = _sanitize_nul(doc_meta.get("chapter", ""))
                    params[f"topic_{i}"] = _sanitize_nul(row.get("topic", ""))
                    params[f"year_{i}"] = doc_meta.get("year", 0)
                    params[f"content_{i}"] = _sanitize_nul(row["content"])
                    params[f"ps_{i}"] = row.get("page_start", 0)
                    params[f"pe_{i}"] = row.get("page_end", 0)
                    params[f"ct_{i}"] = chunk_type
                    params[f"tc_{i}"] = row.get("token_count", 0)
                db.execute(
                    sqlt(f"""
                        INSERT INTO chunks (id, doc_id, parent_id, qdrant_id, exam, subject,
                            chapter, topic, year, content, page_start, page_end,
                            chunk_type, token_count)
                        VALUES {values}
                        ON CONFLICT DO NOTHING
                    """),
                    params,
                )
            db.commit()

        is_last = batch_index == total_batches - 1
        if is_last:
            _update_doc_status(doc_id, "done", chunk_count=total_chunk_count, page_count=page_count)
            total_elapsed = time.time() - start_time
            logger.info(
                f"[{doc_id}] Ingestion complete | {page_count} pages | {total_chunk_count} chunks | "
                f"{total_elapsed:.1f}s total ({total_chunk_count / total_elapsed:.1f} chunks/s)"
            )

    except Exception as e:
        err_msg = str(e)
        # Dimension mismatch will never succeed; do not retry, log clear fix
        if "dimension" in err_msg.lower() or "expected dim" in err_msg:
            logger.error(
                "[%s] index_batch %s failed (Qdrant dimension mismatch): %s"
                % (doc_id, batch_index, err_msg),
                exc_info=True,
            )
            logger.error(
                "Fix: cd backend && python scripts/delete_exam_chunks_small.py "
                "(or delete_exam_chunks_large.py if using large collection), then restart backend and Celery."
            )
            raise
        logger.error(
            "[%s] index_batch %s failed: %s" % (doc_id, batch_index, err_msg),
            exc_info=True,
        )
        raise self.retry(exc=e, countdown=30)
