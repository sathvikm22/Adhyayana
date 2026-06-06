"""app/ingestion/parser.py — PDF parsing with Docling + PyMuPDF + OCR"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Optional
from loguru import logger


def is_scanned_pdf(pdf_path: str) -> bool:
    """Return True if PDF has no extractable text (likely scanned)."""
    try:
        import fitz
        doc = fitz.open(pdf_path)
        text_pages = sum(1 for p in doc if len(p.get_text().strip()) > 50)
        doc.close()
        return text_pages < len(doc) * 0.3
    except Exception:
        return False


def parse_with_docling(pdf_path: str) -> list[dict]:
    """Parse digital PDF using Docling (preserves tables, captions, equations)."""
    try:
        from docling.document_converter import DocumentConverter
        converter = DocumentConverter()
        result    = converter.convert(pdf_path)
        doc       = result.document
        pages     = []
        for page_num, page in enumerate(doc.pages, start=1):
            pages.append({
                "page":    page_num,
                "content": page.export_to_markdown(),
                "method":  "docling",
            })
        logger.info(f"Docling parsed {len(pages)} pages from {pdf_path}")
        return pages
    except Exception as e:
        logger.warning(f"Docling failed: {e}. Falling back to PyMuPDF.")
        return parse_with_pymupdf(pdf_path)


def parse_with_pymupdf(pdf_path: str) -> list[dict]:
    """Parse PDF with PyMuPDF — fallback parser."""
    import fitz
    doc   = fitz.open(pdf_path)
    pages = []
    for page_num, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        if text:
            pages.append({"page": page_num, "content": text, "method": "pymupdf"})
    doc.close()
    logger.info(f"PyMuPDF parsed {len(pages)} pages from {pdf_path}")
    return pages


def parse_with_ocr(pdf_path: str) -> list[dict]:
    """OCR fallback for scanned PDFs using Tesseract via pytesseract."""
    try:
        from pdf2image import convert_from_path
        import pytesseract
        images = convert_from_path(pdf_path, dpi=300)
        pages  = []
        for page_num, img in enumerate(images, start=1):
            text = pytesseract.image_to_string(img, lang="eng")
            if text.strip():
                pages.append({"page": page_num, "content": text.strip(), "method": "ocr"})
        logger.info(f"OCR parsed {len(pages)} pages from {pdf_path}")
        return pages
    except Exception as e:
        logger.error(f"OCR failed: {e}")
        return []


def extract_images_pymupdf(pdf_path: str, output_dir: str) -> list[dict]:
    """Extract embedded images from PDF with captions."""
    import fitz
    os.makedirs(output_dir, exist_ok=True)
    doc     = fitz.open(pdf_path)
    images  = []
    for page_num, page in enumerate(doc, start=1):
        for img_index, img in enumerate(page.get_images()):
            xref = img[0]
            base_img = doc.extract_image(xref)
            ext      = base_img["ext"]
            img_path = os.path.join(output_dir, f"page{page_num}_img{img_index}.{ext}")
            with open(img_path, "wb") as f:
                f.write(base_img["image"])
            # Attempt to find caption from surrounding text
            text   = page.get_text()
            caption = ""
            for line in text.split("\n"):
                if "figure" in line.lower() or "fig." in line.lower():
                    caption = line.strip()
                    break
            images.append({
                "page":    page_num,
                "path":    img_path,
                "caption": caption,
                "ext":     ext,
            })
    doc.close()
    return images


def parse_pdf(pdf_path: str, output_dir: Optional[str] = None) -> tuple[list[dict], list[dict]]:
    """
    Main parser router.
    Returns: (pages, images)
      pages  = [{page, content, method}]
      images = [{page, path, caption}]
    Uses PyMuPDF by default to avoid Docling/EasyOCR crashes (SIGABRT when model missing).
    Set USE_DOCLING=1 to try Docling first for digital PDFs.
    """
    if is_scanned_pdf(pdf_path):
        logger.info(f"Scanned PDF detected → OCR: {pdf_path}")
        pages = parse_with_ocr(pdf_path)
    elif os.environ.get("USE_DOCLING") == "1":
        pages = parse_with_docling(pdf_path)
    else:
        # Prefer PyMuPDF: reliable and avoids Docling/EasyOCR SIGABRT when .EasyOCR model is missing
        pages = parse_with_pymupdf(pdf_path)

    images = []
    if output_dir:
        try:
            images = extract_images_pymupdf(pdf_path, output_dir)
            logger.info(f"Extracted {len(images)} images")
        except Exception as e:
            logger.warning(f"Image extraction failed: {e}")

    return pages, images
