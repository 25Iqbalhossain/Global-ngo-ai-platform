from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ngoab.ingestion.docx_loader import DocxLoader
from ngoab.ingestion.image_loader import ImageLoader
from ngoab.ingestion.pdf_loader import PDFLoader
from ngoab.ingestion.pptx_loader import PPTXLoader

from ngoab.uploads.exceptions import UploadValidationError
from ngoab.utils.logger import logger


@dataclass(slots=True)
class ExtractedUploadDocument:
    source_type: str
    text: str
    segments: list[dict] | None = None


@lru_cache(maxsize=1)
def get_pdf_loader() -> PDFLoader:
    return PDFLoader()


@lru_cache(maxsize=1)
def get_docx_loader() -> DocxLoader:
    return DocxLoader()


@lru_cache(maxsize=1)
def get_pptx_loader() -> PPTXLoader:
    return PPTXLoader()


def extract_uploaded_document(file_name: str, content: bytes) -> ExtractedUploadDocument:
    if not file_name:
        raise UploadValidationError("No file name provided")

    suffix = Path(file_name).suffix.lower()
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            temp_path = tmp.name

        if suffix == ".pdf":
            pages = get_pdf_loader().load(temp_path)
            segments = [
                {
                    **page,
                    "source": file_name,
                    "source_type": "pdf",
                }
                for page in pages
            ]
            return ExtractedUploadDocument(
                source_type="pdf",
                text="\n".join(page.get("text", "") for page in pages if page.get("text", "").strip()),
                segments=segments,
            )

        if suffix == ".docx":
            paragraphs = get_docx_loader().load(temp_path, display_name=file_name)
            segments = [
                {
                    **paragraph,
                    "source": file_name,
                    "source_type": "docx",
                    "page": None,
                }
                for paragraph in paragraphs
            ]
            return ExtractedUploadDocument(
                source_type="docx",
                text="\n".join(
                    paragraph.get("text", "")
                    for paragraph in paragraphs
                    if paragraph.get("text", "").strip()
                ),
                segments=segments,
            )

        if suffix == ".pptx":
            slides = get_pptx_loader().load(temp_path)
            return ExtractedUploadDocument(
                source_type="pptx",
                text="\n\n".join(slide.get("text", "") for slide in slides if slide.get("text")),
            )

        if suffix in ImageLoader.SUPPORTED_EXTENSIONS:
            pages = get_pdf_loader().image_loader.load(temp_path)
            return ExtractedUploadDocument(
                source_type="image",
                text="\n".join(page.get("text", "") for page in pages if page.get("text", "").strip()),
            )

        if suffix == ".txt":
            return ExtractedUploadDocument(
                source_type="upload",
                text=content.decode("utf-8", errors="ignore"),
            )

        raise UploadValidationError("Unsupported file type")
    except UploadValidationError:
        raise
    except Exception as exc:
        raise UploadValidationError(f"Could not extract text from uploaded document: {exc}") from exc
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception as exc:
                logger.warning(f"Failed to delete temporary uploaded file: {exc}")
