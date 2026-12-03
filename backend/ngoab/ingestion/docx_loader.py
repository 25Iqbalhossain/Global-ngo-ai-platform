from pathlib import Path
from typing import Any, List
import re
import docx
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from ngoab.utils.logger import logger
from ngoab.utils.bangla_normalizer import BanglaNormalizer
import io
import os

# L-1: Allow image captioning to be disabled entirely via env var.
# Set DOCX_IMAGE_CAPTIONING_ENABLED=false for a text-only re-ingest
# path (e.g., when BLIP is not installed or captioning is not needed).
_CAPTIONING_ENABLED: bool = os.environ.get(
    "DOCX_IMAGE_CAPTIONING_ENABLED", "true"
).strip().lower() not in ("false", "0", "no", "off")


# Numbered legal / regulatory clause that opens with a bold title, e.g.
#   "3. Substitution of section 3 of Act No. 43 of 2016.—(1) ..."   (English)
#   "৩। ধারা ৩ এর প্রতিস্থাপন।—(১) ..."                              (Bangla)
# A clause that starts with a quotation mark is a section being substituted or
# inserted INSIDE an amending clause, so it becomes a nested heading.
_LEGAL_CLAUSE = re.compile(r"^[\u201c\"\u2018']?\s*[0-9\u09e6-\u09ef]+[A-Za-z\u0995-\u09b9]?\s*[.\u0964]\s*\S")
_QUOTE_CHARS = "\u201c\"\u2018'"


def _legal_clause_heading(paragraph) -> tuple[int, str] | None:
    """(level, title) when the paragraph starts with a bold numbered clause title."""
    lead = ""
    for run in paragraph.runs:
        text = run.text or ""
        if not text:
            continue
        if run.bold:
            lead += text
        elif not text.strip() or all(ch in _QUOTE_CHARS for ch in text.strip()):
            lead += text          # whitespace or an opening quotation mark before the bold title
        else:
            break
    lead = lead.strip()
    if not lead or len(lead) > 220 or not _LEGAL_CLAUSE.match(lead):
        return None
    quoted = lead[0] in _QUOTE_CHARS
    title = lead.lstrip(_QUOTE_CHARS + " ")
    title = re.sub(r"\s+", " ", title)
    # a bold "(1)" that opens the first sub-section belongs to the body, not the title
    title = re.sub(r"[\s.\-\u2014\u2013:\u0964]*\([0-9\u09e6-\u09ef]+\)$", "", title)
    title = re.sub(r"[\s.\-\u2014\u2013:\u0964]+$", "", title)
    title = re.sub(r"^([0-9\u09e6-\u09ef]+[A-Za-z\u0995-\u09b9]?[.\u0964])(?=\S)", r"\1 ", title)
    if len(title) < 4:
        return None
    return (3 if quoted else 2), title


def humanize_document_name(file_name: str) -> str:
    """'Bangladesh_Gazette__Extra__December_11__2025.docx' -> 'Bangladesh Gazette Extra December 11 2025'"""
    stem = Path(file_name).stem
    return re.sub(r"[\s_\-]+", " ", stem).strip()


class DocxLoader:
    """Loads and extracts text from DOCX documents."""

    def __init__(self):
        self.normalizer = BanglaNormalizer()
        self._image_loader: Any | None = None
        self._captioner = None

    def load(self, file_path: str, display_name: str | None = None) -> List[dict]:
        """
        Load a DOCX file and return paragraph/table/OCR-image records.

        display_name: the user-facing file name (e.g. the original upload name).
            Uploads are first written to a temp file such as "tmp96fhegid.docx";
            without display_name that random name would become the top
            breadcrumb of every chunk ("tmp96fhegid › 9. Project Approval ...")
            and leak into the index, the LLM context and the fallback replies.

        Returns:
            List of dicts: [{"paragraph": int, "text": str, "source": str}, ...]
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"DOCX not found: {file_path}")

        logger.info(f"Loading DOCX: {path.name}")
        records = []
        image_count = 0
        image_ocr_count = 0
        shown_name = (display_name or "").strip() or path.name
        document_stage = self._infer_document_stage(shown_name)
        project_name = self._infer_project_name(shown_name)
        try:
            doc = docx.Document(str(path))
            
            # Heading breadcrumb: "<guide title> › <current sub-heading>".
            # The manual repeats generic headings ("ধাপ ১: সংস্থার বিবরণ" exists in
            # both FD-1 and FD-8, "আবেদনের তালিকা ও স্ট্যাটাস" in many sections).
            # Prefixing the Heading-1 guide title makes each chunk's
            # section_title unique and searchable ("FD-8 ফরম ... › ধাপ ১ ...").
            # Documents without any "Heading 1" (a gazette, a plain letter ...)
            # use their humanised file name as the top breadcrumb element so
            # every chunk still says which document it belongs to.
            default_h1 = humanize_document_name(shown_name)
            current_h1 = default_h1
            current_sub = ""
            legal_parent = ""       # level-2 legal clause currently open
            current_heading = ""
            current_section_blocks = []

            def _compose_heading() -> str:
                if current_h1 and current_sub and current_sub != current_h1:
                    heading = f"{current_h1} › {current_sub}"
                else:
                    heading = current_sub or current_h1
                # keep the most specific end of very long breadcrumbs
                return heading if len(heading) <= 240 else "…" + heading[-239:]

            def flush_section():
                if not current_section_blocks:
                    return
                section_text = "\n\n".join(current_section_blocks)

                records.append({
                    "text": section_text,
                    "source": str(path),
                    "source_type": "docx",
                    "content_type": "text",
                    "section_heading": current_heading,
                    "guide_title": current_h1,
                    "document_stage": document_stage,
                    "project_name": project_name,
                })
                current_section_blocks.clear()

            last_text = ""
            for i, block in enumerate(self._iter_document_blocks(doc)):
                raw_text = self._block_text(block)
                cleaned = self.normalizer.normalize(raw_text)

                heading_level = 0  # 0 = body text
                legal_heading = None
                if isinstance(block, Paragraph):
                    style_name = block.style.name if block.style else ""
                    if style_name and style_name.startswith("Heading"):
                        digits = "".join(ch for ch in style_name if ch.isdigit())
                        heading_level = int(digits) if digits else 2
                    else:
                        legal_heading = _legal_clause_heading(block)
                        text_runs = [r for r in block.runs if r.text.strip()]
                        if legal_heading is None and text_runs and all(r.bold for r in text_runs) and len(cleaned) < 120:
                            heading_level = 9  # bold short line: treat as a minor heading

                if cleaned.strip():
                    if legal_heading is not None:
                        # A numbered legal clause starts a new section. The whole
                        # paragraph (title AND its first sub-section text) stays
                        # in the section body.
                        flush_section()
                        level, title = legal_heading
                        if level == 2:
                            legal_parent = title
                            current_sub = title
                        else:
                            current_sub = f"{legal_parent} › {title}" if legal_parent else title
                        current_heading = _compose_heading()
                        current_section_blocks.append(cleaned)
                    elif heading_level:
                        flush_section()
                        if heading_level == 1:
                            current_h1 = cleaned
                            current_sub = ""
                        else:
                            current_sub = cleaned
                        legal_parent = ""
                        current_heading = _compose_heading()
                        # keep the heading text inside the section body as well
                        current_section_blocks.append(cleaned)
                    else:
                        current_section_blocks.append(cleaned)
                    last_text = cleaned

                for image_bytes in self._extract_block_images(block):
                    image_count += 1
                    image_source = f"{path}#image-{image_count}"
                    image_records = self._ocr_image_bytes(
                        image_bytes=image_bytes,
                        source=image_source,
                        context_text=last_text
                    )
                    for image_record in image_records:
                        image_record.update(
                            {
                                "paragraph": i + 1,
                                "source": str(path),
                                "source_type": "docx",
                                "content_type": "image",
                                "image_source": image_source,
                                "image_index": image_count,
                                "section_heading": current_heading,
                                "document_stage": document_stage,
                                "project_name": project_name,
                            }
                        )
                        records.append(image_record)
                        image_ocr_count += 1
            
            flush_section()
        except Exception as e:
            logger.error(f"Error reading DOCX {file_path}: {e}")
            raise

        logger.info(
            f"Extracted {len(records)} DOCX record(s) from {path.name} "
            f"(images_found={image_count}, images_ocr_embeddable={image_ocr_count})"
        )
        return records

    def _iter_document_blocks(self, document: DocxDocument):
        """Yield paragraphs and tables in the order they appear in the DOCX body."""
        for child in document.element.body.iterchildren():
            if child.tag.endswith("}p"):
                yield Paragraph(child, document)
            elif child.tag.endswith("}tbl"):
                yield Table(child, document)

    @staticmethod
    def _block_text(block) -> str:
        if isinstance(block, Paragraph):
            return block.text

        if isinstance(block, Table):
            rows: list[str] = []
            for row in block.rows:
                cells = [" ".join(cell.text.split()) for cell in row.cells]
                row_text = " | ".join(cell for cell in cells if cell)
                if row_text:
                    rows.append(row_text)
            return "\n".join(rows)

        return ""

    def _extract_block_images(self, block) -> list[bytes]:
        if isinstance(block, Paragraph):
            return self._extract_paragraph_images(block)

        if isinstance(block, Table):
            images: list[bytes] = []
            for row in block.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        images.extend(self._extract_paragraph_images(paragraph))
            return images

        return []

    @staticmethod
    def _extract_paragraph_images(paragraph: Paragraph) -> list[bytes]:
        images: list[bytes] = []
        relationship_attr = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"

        for element in paragraph._p.iter():
            if not element.tag.endswith("}blip"):
                continue

            relationship_id = element.attrib.get(relationship_attr)
            if not relationship_id:
                continue

            try:
                image_part = paragraph.part.related_parts[relationship_id]
                images.append(image_part.blob)
            except Exception as exc:
                logger.warning(
                    f"Skipping unsupported/corrupt embedded DOCX image: {exc}"
                )

        return images

    def _ocr_image_bytes(self, image_bytes: bytes, source: str, context_text: str = "") -> list[dict]:
        try:
            image_loader = self._get_image_loader()
            records = image_loader.load_bytes(image_bytes, source=source)
        except Exception as exc:
            logger.warning(f"Skipping DOCX embedded image OCR for {source}: {exc}")
            records = []

        caption = ""
        # L-1: Skip captioning entirely if disabled via env flag (text-only re-ingest).
        if _CAPTIONING_ENABLED:
            try:
                import torch
                from transformers import pipeline
                from PIL import Image
                if self._captioner is None:
                    # L-1: Explicitly choose GPU (device=0) when CUDA is
                    # available to avoid defaulting to CPU silently.
                    _device = 0 if torch.cuda.is_available() else -1
                    logger.info(
                        f"[DocxLoader] Initialising image captioner on "
                        f"{'GPU (device=0)' if _device == 0 else 'CPU (device=-1)'}."
                    )
                    self._captioner = pipeline(
                        "image-to-text",
                        model="Salesforce/blip-image-captioning-base",
                        device=_device,
                    )
                image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
                caption_out = self._captioner(image, max_new_tokens=40)
                if caption_out and isinstance(caption_out, list):
                    caption = caption_out[0].get("generated_text", "")
            except Exception as e:
                logger.warning(f"Image captioning failed: {e}")
        else:
            logger.debug("[DocxLoader] Image captioning disabled (DOCX_IMAGE_CAPTIONING_ENABLED=false).")

        if not records:
            records = [{"page": 1, "text": "", "source": source, "source_type": "image"}]

        final_records = []
        for record in records:
            img_text = str(record.get("text", "")).strip()
            parts = []
            if context_text:
                parts.append(f"Context: {context_text[:300]}")
            if caption:
                parts.append(f"Image Caption: {caption}")
            if img_text:
                parts.append(f"OCR Text: {img_text}")
            
            record["text"] = " | ".join(parts)
            if record["text"].strip():
                final_records.append(record)

        return final_records

    def _get_image_loader(self) -> Any:
        if self._image_loader is None:
            from ngoab.ingestion.image_loader import ImageLoader

            self._image_loader = ImageLoader()
        return self._image_loader

    @staticmethod
    def _infer_document_stage(filename: str) -> str:
        normalized = filename.lower()
        if "tor" in normalized or "terms of reference" in normalized:
            return "terms_of_reference"
        if "srs" in normalized:
            return "requirements_design"
        if "fd" in normalized or "ফড" in normalized or "এফডি" in filename:
            return "requirements_design"
        if "sop" in normalized or "takeover" in normalized or "handover" in normalized:
            return "takeover_operations"
        if "manual" in normalized or "নির্দেশিকা" in filename:
            return "user_manual"
        return "general"

    @staticmethod
    def _infer_project_name(filename: str) -> str:
        normalized = filename.lower()
        if "ngoab" in normalized or "ngo" in normalized or "এনজিও" in filename:
            return "NGOAB"
        return ""

    def load_directory(self, directory: str) -> List[dict]:
        """Load all DOCX files in a directory."""
        dir_path = Path(directory)
        all_paragraphs = []
        docx_files = list(dir_path.glob("*.docx"))
        logger.info(f"Found {len(docx_files)} DOCX file(s) in {directory}")
        for docx_file in docx_files:
            try:
                paragraphs = self.load(str(docx_file))
                all_paragraphs.extend(paragraphs)
            except Exception as e:
                logger.warning(f"Skipping {docx_file.name}: {e}")
        return all_paragraphs
