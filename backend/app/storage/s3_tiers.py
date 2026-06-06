"""app/storage/s3_tiers.py — Tier 0: raw PDFs (S3/Glacier), Tier 1: chunk metadata (S3). AWS free tier friendly.
Requires: pip install boto3. Set AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION, S3_BUCKET_RAW (and optionally S3_BUCKET_CHUNKS) in .env.
Create the buckets in AWS Console (same region as AWS_REGION) before uploading."""
from __future__ import annotations
import json
from typing import Any, Dict, List, Optional

from loguru import logger

from app.core.config import settings


def _s3_client():
    """Lazy boto3 S3 client; returns None if AWS not configured."""
    if not getattr(settings, "aws_access_key_id", None) or not getattr(settings, "aws_secret_access_key", None):
        return None
    try:
        import boto3
        region = getattr(settings, "aws_region", "us-east-1")
        return boto3.client(
            "s3",
            region_name=region,
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
        )
    except Exception as e:
        logger.debug("S3 client init failed: {}", str(e))
        return None


def upload_raw_pdf(
    file_path: str,
    doc_id: str,
    filename: str,
    bucket: Optional[str] = None,
) -> Optional[str]:
    """
    Tier 0: Upload raw PDF to S3. Use lifecycle rule on bucket to move to Glacier if desired.
    Returns S3 URI (s3://bucket/key) or None if disabled/failed.
    """
    b = bucket or getattr(settings, "s3_bucket_raw", "")
    if not b:
        return None
    client = _s3_client()
    if not client:
        return None
    prefix = getattr(settings, "s3_tier0_prefix", "raw/")
    key = f"{prefix}{doc_id}/{filename}"
    try:
        client.upload_file(file_path, b, key)
        uri = f"s3://{b}/{key}"
        logger.info("Tier 0: raw PDF uploaded to {}", uri)
        return uri
    except Exception as e:
        logger.warning("Tier 0 upload failed: {}", str(e))
        return None


def upload_chunks_metadata(
    doc_id: str,
    exam: str,
    subject: str,
    chunks: List[Dict[str, Any]],
    bucket: Optional[str] = None,
) -> Optional[str]:
    """
    Tier 1: Upload chunk metadata + content summary to S3 (optional).
    Returns S3 URI or None.
    """
    b = bucket or getattr(settings, "s3_bucket_chunks", "")
    if not b:
        return None
    client = _s3_client()
    if not client:
        return None
    prefix = getattr(settings, "s3_tier1_prefix", "chunks/")
    key = f"{prefix}{doc_id}.json"
    payload = {
        "doc_id": doc_id,
        "exam": exam,
        "subject": subject,
        "chunk_count": len(chunks),
        "chunks": [
            {
                "id": c.get("id"),
                "content_preview": (c.get("content", "") or "")[:500],
                "page_start": c.get("page_start"),
                "page_end": c.get("page_end"),
                "chunk_type": c.get("chunk_type"),
            }
            for c in chunks[:500]
        ],
    }
    try:
        client.put_object(
            Bucket=b,
            Key=key,
            Body=json.dumps(payload, ensure_ascii=False),
            ContentType="application/json",
        )
        uri = f"s3://{b}/{key}"
        logger.debug("Tier 1: chunk metadata uploaded to {}", uri)
        return uri
    except Exception as e:
        logger.warning("Tier 1 upload failed: {}", str(e))
        return None
