"""app/ingestion/image_indexer.py — ColPali image indexing (Step 14)"""
from __future__ import annotations
import io, base64
from typing import Optional
from loguru import logger
from app.core.config import settings

_model, _proc = None, None
def get_colpali():
    global _model, _proc
    if _model is None:
        try:
            from colpali_engine.models import ColPali, ColPaliProcessor
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            _proc  = ColPaliProcessor.from_pretrained("vidore/colpali-v1.2")
            _model = ColPali.from_pretrained("vidore/colpali-v1.2", device_map=device)
            logger.info(f"ColPali loaded on {device}")
        except Exception as e:
            logger.warning(f"ColPali unavailable: {e}")
            return None, None
    return _model, _proc

def embed_images(images: list) -> list[list[float]]:
    model, proc = get_colpali()
    if not model: return []
    import torch
    try:
        batch = proc.process_images(images).to(model.device)
        with torch.no_grad(): embs = model(**batch)
        return embs.mean(dim=1).cpu().float().tolist()
    except Exception as e:
        logger.error(f"ColPali embed failed: {e}"); return []

def pdf_to_images(pdf_path: str, dpi: int = 150, max_pages: int = 300):
    from pdf2image import convert_from_path
    imgs = convert_from_path(pdf_path, dpi=dpi, fmt="RGB", last_page=max_pages)
    return list(enumerate(imgs, 1))

def to_b64(img, quality: int = 70) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()

def index_pdf_images(pdf_path: str, doc_id: str, exam: str, subject: str,
                      chapter: str = "", batch_size: int = 8) -> int:
    from app.ingestion.indexer import get_qdrant_client, setup_collections
    from qdrant_client.models import PointStruct
    import uuid
    setup_collections()
    client  = get_qdrant_client()
    coll    = settings.qdrant_collection_images
    pages   = pdf_to_images(pdf_path)
    indexed = 0
    for start in range(0, len(pages), batch_size):
        batch = pages[start:start+batch_size]
        nums, imgs = zip(*batch)
        embeddings = embed_images(list(imgs))
        if not embeddings: continue
        points = []
        for page_num, img, emb in zip(nums, imgs, embeddings):
            if not emb: continue
            thumb = img.copy(); thumb.thumbnail((400,600))
            points.append(PointStruct(
                id=str(uuid.uuid4()), vector=emb,
                payload={"doc_id":doc_id,"page_num":page_num,"exam":exam,
                         "subject":subject,"chapter":chapter,
                         "thumbnail":to_b64(thumb)[:5000]}))
        if points:
            client.upsert(collection_name=coll, points=points)
            indexed += len(points)
    logger.info(f"Indexed {indexed} page images from {pdf_path}")
    return indexed
