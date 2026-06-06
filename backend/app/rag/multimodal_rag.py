"""app/rag/multimodal_rag.py — RAG #7: Multimodal RAG (ColPali + GPT-4V)"""
from __future__ import annotations
from typing import Optional
from loguru import logger
from app.core.config import settings
from app.rag.basic_rag import RetrievedChunk, RAGResult, _format_context, get_llm
from app.rag.hybrid_rag import hybrid_retrieve
from app.ingestion.indexer import get_qdrant_client

_colpali_model = None
_colpali_proc  = None

def get_colpali():
    global _colpali_model, _colpali_proc
    if _colpali_model is None:
        try:
            from colpali_engine.models import ColPali, ColPaliProcessor
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            _colpali_proc  = ColPaliProcessor.from_pretrained("vidore/colpali-v1.2")
            _colpali_model = ColPali.from_pretrained("vidore/colpali-v1.2", device_map=device)
            logger.info(f"ColPali loaded on {device}")
        except Exception as e:
            logger.warning(f"ColPali unavailable: {e}")
            return None, None
    return _colpali_model, _colpali_proc

def embed_text_query_colpali(query: str) -> Optional[list[float]]:
    model, proc = get_colpali()
    if not model:
        return None
    import torch
    try:
        batch = proc.process_queries([query]).to(model.device)
        with torch.no_grad():
            emb = model(**batch)
        return emb.mean(dim=1)[0].cpu().float().tolist()
    except Exception as e:
        logger.error(f"ColPali query embed failed: {e}")
        return None

def retrieve_page_images(query: str, exam: str,
                          subject: Optional[str] = None, top_k: int = 3) -> list[dict]:
    query_emb = embed_text_query_colpali(query)
    if not query_emb:
        return []
    client = get_qdrant_client()
    from qdrant_client.models import Filter, FieldCondition, MatchValue
    must = [FieldCondition(key="exam", match=MatchValue(value=exam))]
    if subject:
        must.append(FieldCondition(key="subject", match=MatchValue(value=subject)))
    try:
        results = client.search(
            collection_name=settings.qdrant_collection_images,
            query_vector=query_emb,
            query_filter=Filter(must=must),
            limit=top_k, with_payload=True,
        )
        return [{"page_num": r.payload.get("page_num",0), "thumbnail": r.payload.get("thumbnail",""),
                 "chapter": r.payload.get("chapter",""), "score": r.score}
                for r in results]
    except Exception as e:
        logger.warning(f"Image retrieval failed: {e}")
        return []

def explain_with_vision(query: str, exam: str, page_images: list[dict], text_context: str = "") -> str:
    if not page_images or not any(p.get("thumbnail") for p in page_images):
        return text_context or "No diagram images found."
    try:
        from langchain_openai import ChatOpenAI
        from langchain_core.messages import HumanMessage
        llm  = ChatOpenAI(model="gpt-4o", temperature=0.2, max_tokens=800,
                          openai_api_key=settings.openai_api_key)
        content = [{"type": "text", "text": f"You are an expert {exam} tutor. The student asks:\n\"{query}\"\n\nExplain the visual content in direct answer to the question.{' Context: ' + text_context[:300] if text_context else ''}"}]
        for p in page_images[:3]:
            thumb = p.get("thumbnail","")
            if thumb:
                content.append({"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{thumb}","detail":"high"}})
        resp = llm.invoke([HumanMessage(content=content)])
        return resp.content
    except Exception as e:
        logger.error(f"GPT-4V failed: {e}")
        return text_context or "Diagram explanation unavailable."

def multimodal_rag(question: str, exam: str = "NEET", subject: Optional[str] = None) -> RAGResult:
    client = get_qdrant_client()
    pages  = retrieve_page_images(question, exam, subject, top_k=3)
    text_chunks = hybrid_retrieve(question, exam=exam, subject=subject, top_k=6, client=client)
    text_context = _format_context(text_chunks[:3]) if text_chunks else ""
    has_images = bool(pages and any(p.get("thumbnail") for p in pages))
    if has_images:
        answer = explain_with_vision(question, exam, pages, text_context)
    else:
        from app.rag.hybrid_rag import hybrid_rag
        result = hybrid_rag(question, exam=exam, subject=subject)
        answer = "Note: No diagrams found in uploaded content.\n\n" + result.answer
    return RAGResult(question=question, answer=answer, sources=text_chunks[:4],
                     rag_strategy="multimodal_rag",
                     extra={"has_images": has_images, "page_count": len(pages),
                            "page_thumbnails": [{"page":p["page_num"],"chapter":p.get("chapter",""),
                                                  "thumbnail":p.get("thumbnail","")[:500]} for p in pages]})
