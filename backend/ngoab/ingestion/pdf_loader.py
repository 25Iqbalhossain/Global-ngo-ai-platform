import re
import gc
from pathlib import Path
from typing import Any, Dict, List

import fitz  # type: ignore

from ngoab.config.settings import settings
from ngoab.ingestion import pdf_structure
from ngoab.ingestion.image_loader import ImageLoader
from ngoab.utils.bangla_normalizer import BanglaNormalizer
from ngoab.utils.logger import logger


class PDFLoader:
    """Loads PDF pages with layout-aware text, tables, links, and OCR fallback."""

    LINK_URI_PATTERN = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>()]+")
    EMAIL_PATTERN = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")

    def __init__(self):
        self.normalizer = BanglaNormalizer()
        self.image_loader = ImageLoader()

    def load(self, file_path: str) -> List[dict]:
        """
        Load a PDF file and return a list of page dicts.

        Returns:
            List of dicts with extracted text and page metadata.
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {file_path}")

        logger.info(f"Loading PDF: {path.name}")
        pages = []
        try:
            with fitz.open(str(path)) as doc:
                ocr_cache: Dict[int, str] = {}
                for page_index, page in enumerate(doc):  # type: ignore
                    page_record = self._extract_page(
                        doc=doc,
                        page=page,
                        page_number=page_index + 1,
                        source_path=path,
                        ocr_cache=ocr_cache,
                    )
                    if page_record is not None:
                        pages.append(page_record)
                    gc.collect()

                pages = self._apply_structure(doc, pages, path.name)
        except Exception as exc:
            logger.error(f"Error reading PDF {file_path}: {exc}")
            raise

        logger.info(f"Extracted {len(pages)} section record(s) from {path.name}")
        return pages

    # ------------------------------------------------------------------
    # Structure recovery (headers/footers, TOC, headings -> breadcrumbs)
    # ------------------------------------------------------------------
    def _apply_structure(self, doc: "fitz.Document", pages: List[dict], name: str) -> List[dict]:
        """Split page records into heading-based section records.

        Never fatal: if anything goes wrong the plain page records are used.
        """
        if not getattr(settings, "pdf_structure_enabled", True) or not pages:
            return pages
        try:
            raw_pages = self._collect_raw_lines(doc)
            structure = pdf_structure.analyze(list(raw_pages.values()))
            views = {
                page_no: pdf_structure.page_view(lines, structure)
                for page_no, lines in raw_pages.items()
            }
            sections = pdf_structure.restructure_pages(pages, views)
            if not sections:
                return pages
            logger.info(
                f"[PDFLoader] {name}: body_font={structure.body_size} "
                f"heading_sizes={structure.size_levels} "
                f"repeated_header_footer_lines={len(structure.repeated_margin_keys)} "
                f"pages={len(pages)} -> sections={len(sections)}"
            )
            return sections
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(f"[PDFLoader] structure recovery skipped for {name}: {exc}")
            return pages

    @staticmethod
    def _collect_raw_lines(doc: "fitz.Document") -> Dict[int, List[pdf_structure.RawLine]]:
        raw: Dict[int, List[pdf_structure.RawLine]] = {}
        for page_index, page in enumerate(doc):  # type: ignore
            page_no = page_index + 1
            height = float(page.rect.height)
            lines: List[pdf_structure.RawLine] = []
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
                    if not spans:
                        continue
                    text = "".join(str(sp.get("text", "")) for sp in line["spans"]).strip()
                    chars = sum(len(str(sp["text"]).strip()) for sp in spans) or 1
                    # dominant size / boldness by character count
                    size = sum(float(sp.get("size", 0)) * len(str(sp["text"]).strip()) for sp in spans) / chars
                    bold_chars = sum(
                        len(str(sp["text"]).strip())
                        for sp in spans
                        if (int(sp.get("flags", 0)) & 16) or "bold" in str(sp.get("font", "")).lower()
                    )
                    bbox = line.get("bbox", (0, 0, 0, 0))
                    lines.append(
                        pdf_structure.RawLine(
                            page=page_no,
                            text=text,
                            size=size,
                            bold=bold_chars >= 0.9 * chars,
                            y0=float(bbox[1]),
                            y1=float(bbox[3]),
                            page_height=height,
                        )
                    )
            raw[page_no] = lines
        return raw

    def load_directory(self, directory: str):
        results = {"indexed": [], "failed": []}
        all_pages = []
        for pdf_file in Path(directory).glob("*.pdf"):
            try:
                pages = self.load(str(pdf_file))
                results["indexed"].append(pdf_file.name)
                all_pages.extend(pages)
            except Exception as exc:
                results["failed"].append({"file": pdf_file.name, "error": str(exc)})
                logger.warning(f"[PDFLoader] Skipped {pdf_file.name}: {exc}")
        return all_pages

    def _extract_page(
        self,
        *,
        doc: fitz.Document,
        page: fitz.Page,
        page_number: int,
        source_path: Path,
        ocr_cache: Dict[int, str],
    ) -> dict | None:
        tables = self._extract_tables(page)
        excluded_regions = [table["bbox"] for table in tables]
        layout_blocks = self._extract_layout_blocks(page, excluded_regions)

        ordered_blocks = layout_blocks + [
            {"kind": "table", "text": table["text"], "y0": table["bbox"].y0}
            for table in tables
            if table["text"]
        ]
        ordered_blocks.sort(key=lambda item: (float(item["y0"]), 0 if item["kind"] != "table" else 1))

        base_text = self._join_block_texts(item["text"] for item in ordered_blocks)
        link_metadata = self._extract_link_metadata(page=page, text=base_text)
        link_text = self._build_link_text_block(link_metadata, base_text)
        combined_text = self._join_block_texts([base_text, link_text])

        if self._should_use_ocr_fallback(
            page=page,
            direct_text=combined_text,
            table_results=tables,
        ):
            logger.info(f"[PDFLoader] Page {page_number}: using OCR fallback")
            ocr_text = self._extract_ocr_fallback(
                doc=doc,
                page=page,
                page_number=page_number,
                source_path=source_path,
                ocr_cache=ocr_cache,
            )
            combined_text = self._merge_text_layers(combined_text, ocr_text)
            link_metadata = self._merge_link_metadata(
                link_metadata,
                self._extract_pattern_metadata(combined_text),
            )
        else:
            native_char_count = len(re.sub(r"\s+", "", combined_text))
            logger.info(
                f"[PDFLoader] Page {page_number}: using native PDF text "
                f"chars={native_char_count}"
            )

        combined_text = self.normalizer.normalize(combined_text)
        if not combined_text and not link_metadata["urls"] and not link_metadata["emails"]:
            return None

        table_like = bool(tables) or self._looks_table_like_text(combined_text)

        return {
            "page": page_number,
            "text": combined_text,
            "source": str(source_path),
            "source_type": "pdf",
            "links": link_metadata["links"],
            "emails": link_metadata["emails"],
            "urls": link_metadata["urls"],
            "table_like": table_like,
        }

    def _extract_layout_blocks(
        self,
        page: fitz.Page,
        excluded_regions: List[fitz.Rect],
    ) -> List[dict[str, Any]]:
        blocks: List[dict[str, Any]] = []

        for block in page.get_text("blocks", sort=True):
            if len(block) < 7:
                continue

            x0, y0, x1, y1, text, _block_no, block_type = block
            if int(block_type) != 0:
                continue

            rect = fitz.Rect(x0, y0, x1, y1)
            if self._overlaps_excluded_region(rect, excluded_regions):
                continue

            cleaned_text = self._clean_text_block(str(text))
            if not cleaned_text:
                continue

            blocks.append({"kind": "text", "text": cleaned_text, "y0": float(y0)})

        return blocks

    def _extract_tables(self, page: fitz.Page) -> List[dict[str, Any]]:
        try:
            finder = page.find_tables()
        except Exception as exc:
            logger.warning(f"Table detection failed on page {page.number + 1}: {exc}")
            return []

        table_entries: List[dict[str, Any]] = []
        for table_index, table in enumerate(getattr(finder, "tables", []) or []):
            rows = table.extract()
            header_names = self._clean_table_row(getattr(getattr(table, "header", None), "names", []) or [])
            rows = [self._clean_table_row(row or []) for row in rows]
            rows = [row for row in rows if any(cell for cell in row)]
            if not rows:
                continue

            if header_names and rows and self._row_matches_header(rows[0], header_names):
                rows = rows[1:]

            table_text = self._serialize_table(
                table_index=table_index + 1,
                header_names=header_names,
                rows=rows,
            )
            if not table_text:
                continue

            table_entries.append(
                {
                    "bbox": fitz.Rect(table.bbox),
                    "text": table_text,
                    "low_quality": self._is_low_quality_table(header_names, rows),
                }
            )

        return table_entries

    def _extract_link_metadata(self, *, page: fitz.Page, text: str) -> dict[str, list]:
        words = page.get_text("words", sort=True)
        collected_links: List[dict[str, str]] = []

        for raw_link in page.get_links():
            uri = str(raw_link.get("uri", "")).strip()
            if not uri:
                continue

            rect = raw_link.get("from")
            anchor_text = ""
            if rect is not None:
                try:
                    anchor_text = self._extract_anchor_text(words, fitz.Rect(rect))
                except Exception:
                    anchor_text = ""

            kind, normalized_value = self._classify_link_target(uri)
            collected_links.append(
                {
                    "kind": kind,
                    "uri": uri,
                    "text": anchor_text or normalized_value,
                }
            )

        pattern_metadata = self._extract_pattern_metadata(text)
        merged = self._merge_link_metadata({"links": collected_links, "emails": [], "urls": []}, pattern_metadata)

        for email in merged["emails"]:
            if not any(link.get("kind") == "email" and self._normalize_email(link.get("uri", "")) == email for link in merged["links"]):
                merged["links"].append(
                    {
                        "kind": "email",
                        "uri": f"mailto:{email}",
                        "text": email,
                    }
                )

        for url in merged["urls"]:
            if not any(link.get("kind") == "url" and self._normalize_url(link.get("uri", "")) == url for link in merged["links"]):
                merged["links"].append(
                    {
                        "kind": "url",
                        "uri": url,
                        "text": url,
                    }
                )

        return merged

    def _extract_pattern_metadata(self, text: str) -> dict[str, list]:
        urls: List[str] = []
        emails: List[str] = []

        for match in self.LINK_URI_PATTERN.findall(text or ""):
            normalized = self._normalize_url(match)
            if normalized:
                urls.append(normalized)

        for match in self.EMAIL_PATTERN.findall(text or ""):
            normalized = self._normalize_email(match)
            if normalized:
                emails.append(normalized)

        return {
            "links": [],
            "emails": self._unique_strings(emails),
            "urls": self._unique_strings(urls),
        }

    def _build_link_text_block(self, metadata: dict[str, list], existing_text: str) -> str:
        existing_lower = existing_text.lower()
        lines: List[str] = []

        for link in metadata.get("links", []):
            if not isinstance(link, dict):
                continue

            kind = str(link.get("kind", "")).lower()
            uri = str(link.get("uri", "")).strip()
            text = str(link.get("text", "")).strip()
            if not uri:
                continue

            rendered_target = (
                self._normalize_email(uri)
                if kind == "email"
                else self._normalize_url(uri)
            )
            if not rendered_target:
                continue
            if rendered_target.lower() in existing_lower:
                continue

            if text and text.lower() not in {rendered_target.lower(), uri.lower()}:
                lines.append(f"{text}: {rendered_target}")
            else:
                lines.append(rendered_target)

        lines = self._unique_strings(lines)
        if not lines:
            return ""
        return "Recovered links\n" + "\n".join(lines)

    def _should_use_ocr_fallback(
        self,
        *,
        page: fitz.Page,
        direct_text: str,
        table_results: List[dict[str, Any]],
    ) -> bool:
        text_char_count = len(re.sub(r"\s+", "", direct_text))
        if text_char_count >= max(1, int(settings.ocr_min_native_text_chars)):
            return False

        has_images = bool(page.get_images(full=True))
        low_quality_table = any(bool(table.get("low_quality")) for table in table_results)
        has_direct_text = bool(direct_text.strip())
        min_chars = max(1, int(settings.ocr_min_native_text_chars))

        return (
            (text_char_count < min_chars and (has_images or not has_direct_text))
            or (low_quality_table and text_char_count < max(min_chars * 3, 240))
        )

    def _extract_ocr_fallback(
        self,
        *,
        doc: fitz.Document,
        page: fitz.Page,
        page_number: int,
        source_path: Path,
        ocr_cache: Dict[int, str],
    ) -> str:
        parts: List[str] = []
        seen_xrefs: set[int] = set()

        for image_index, image_info in enumerate(page.get_images(full=True)):
            xref = int(image_info[0])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)

            cached_text = ocr_cache.get(xref)
            if cached_text is None:
                cached_text = self._ocr_embedded_image(
                    doc=doc,
                    xref=xref,
                    source=f"{source_path}#page={page_number}:image={image_index + 1}",
                )
                ocr_cache[xref] = cached_text

            if cached_text:
                parts.append(cached_text)

        embedded_text = self._join_block_texts(parts)
        embedded_char_count = len(re.sub(r"\s+", "", embedded_text))
        if embedded_char_count >= max(1, int(settings.ocr_min_native_text_chars)):
            logger.info(
                f"[PDFLoader] Page {page_number}: embedded image OCR supplied enough text "
                f"chars={embedded_char_count}"
            )
            return embedded_text

        pixmap = None
        try:
            zoom = max(36, int(settings.ocr_pdf_dpi)) / 72.0
            pixmap = page.get_pixmap(
                matrix=fitz.Matrix(zoom, zoom),
                alpha=False,
            )
            raster_records = self.image_loader.load_bytes(
                pixmap.tobytes("png"),
                source=f"{source_path}#page={page_number}:page_ocr",
            )
        except Exception as exc:
            logger.warning(f"OCR fallback failed on page {page_number}: {exc}")
            return embedded_text
        finally:
            if pixmap is not None:
                del pixmap
            gc.collect()

        page_ocr_text = self._join_block_texts(
            record.get("text", "")
            for record in raster_records
            if isinstance(record, dict)
        )
        page_ocr_char_count = len(re.sub(r"\s+", "", page_ocr_text))
        logger.info(
            f"[PDFLoader] Page {page_number}: page OCR extracted "
            f"chars={page_ocr_char_count}"
        )
        return self._merge_text_layers(embedded_text, page_ocr_text)

    def _ocr_embedded_image(self, *, doc: fitz.Document, xref: int, source: str) -> str:
        try:
            image_payload = doc.extract_image(xref)
            image_bytes = image_payload.get("image")
            if not image_bytes:
                return ""

            image_records = self.image_loader.load_bytes(
                image_bytes=image_bytes,
                source=source,
            )
        except Exception as exc:
            logger.warning(f"Skipping embedded image OCR for {source}: {exc}")
            return ""

        return self._join_block_texts(
            record.get("text", "")
            for record in image_records
            if isinstance(record, dict)
        )

    def _clean_text_block(self, text: str) -> str:
        cleaned_lines = [line.rstrip() for line in text.replace("\r", "\n").splitlines()]
        cleaned_lines = [line for line in cleaned_lines if line.strip()]
        return "\n".join(cleaned_lines).strip()

    def _clean_table_row(self, cells: List[Any]) -> List[str]:
        cleaned: List[str] = []
        for cell in cells:
            value = "" if cell is None else str(cell)
            value = re.sub(r"\s+", " ", value).strip()
            cleaned.append(value)
        return cleaned

    def _serialize_table(
        self,
        *,
        table_index: int,
        header_names: List[str],
        rows: List[List[str]],
    ) -> str:
        if not rows and not any(header_names):
            return ""

        lines = [f"Table {table_index}"]
        normalized_headers = header_names if any(header_names) else []

        if normalized_headers:
            lines.append("Columns: " + " | ".join(normalized_headers))

        for row_index, row in enumerate(rows, start=1):
            pairs: List[str] = []
            for col_index, cell in enumerate(row):
                if not cell:
                    continue

                header = (
                    normalized_headers[col_index]
                    if col_index < len(normalized_headers) and normalized_headers[col_index]
                    else f"Column {col_index + 1}"
                )
                pairs.append(f"{header}: {cell}")

            if pairs:
                lines.append(f"Row {row_index}: " + "; ".join(pairs))

        if len(lines) == 1 and rows:
            lines.extend(" | ".join(cell for cell in row if cell) for row in rows if any(row))

        return "\n".join(line for line in lines if line.strip()).strip()

    def _is_low_quality_table(self, header_names: List[str], rows: List[List[str]]) -> bool:
        if not rows:
            return True

        populated_cells = sum(1 for row in rows for cell in row if cell)
        total_cells = sum(len(row) for row in rows) or 1
        fill_ratio = populated_cells / total_cells
        missing_headers = not header_names or not any(header_names)

        return fill_ratio < 0.45 or (missing_headers and populated_cells < 6)

    def _row_matches_header(self, row: List[str], header_names: List[str]) -> bool:
        normalized_row = [self._normalize_compare_value(cell) for cell in row]
        normalized_header = [self._normalize_compare_value(cell) for cell in header_names]
        return normalized_row[: len(normalized_header)] == normalized_header

    def _normalize_compare_value(self, value: str) -> str:
        return re.sub(r"\s+", " ", value or "").strip().casefold()

    def _extract_anchor_text(self, words: List[tuple], rect: fitz.Rect) -> str:
        anchors: List[tuple[float, float, str]] = []
        for word in words:
            if len(word) < 5:
                continue
            x0, y0, x1, y1, text = word[:5]
            word_rect = fitz.Rect(float(x0), float(y0), float(x1), float(y1))
            if not self._rects_overlap(word_rect, rect):
                continue
            anchors.append((float(y0), float(x0), str(text)))

        anchors.sort(key=lambda item: (item[0], item[1]))
        return re.sub(r"\s+", " ", " ".join(text for _, _, text in anchors)).strip()

    def _classify_link_target(self, uri: str) -> tuple[str, str]:
        normalized_email = self._normalize_email(uri)
        if uri.lower().startswith("mailto:") or normalized_email:
            return "email", normalized_email

        return "url", self._normalize_url(uri)

    def _normalize_url(self, value: str) -> str:
        candidate = str(value or "").strip().rstrip(".,;)")
        if not candidate:
            return ""
        if candidate.lower().startswith("mailto:"):
            return ""
        if candidate.lower().startswith("www."):
            return f"https://{candidate}"
        return candidate

    def _normalize_email(self, value: str) -> str:
        candidate = str(value or "").strip()
        if not candidate:
            return ""
        if candidate.lower().startswith("mailto:"):
            candidate = candidate.split(":", 1)[1]
        candidate = candidate.strip().rstrip(".,;)")
        return candidate if self.EMAIL_PATTERN.fullmatch(candidate) else ""

    def _merge_link_metadata(self, left: dict[str, list], right: dict[str, list]) -> dict[str, list]:
        merged_links: List[dict[str, str]] = []
        seen_link_keys: set[tuple[str, str]] = set()

        for candidate in list(left.get("links", [])) + list(right.get("links", [])):
            if not isinstance(candidate, dict):
                continue

            kind = str(candidate.get("kind", "")).lower()
            uri = str(candidate.get("uri", "")).strip()
            text = str(candidate.get("text", "")).strip()
            if not uri:
                continue

            normalized_uri = (
                self._normalize_email(uri)
                if kind == "email"
                else self._normalize_url(uri)
            )
            if not normalized_uri:
                continue

            key = (kind, normalized_uri.casefold())
            if key in seen_link_keys:
                continue
            seen_link_keys.add(key)

            merged_links.append(
                {
                    "kind": kind or "url",
                    "uri": uri,
                    "text": text or normalized_uri,
                }
            )

        merged_urls = self._unique_strings(
            list(left.get("urls", [])) + list(right.get("urls", []))
        )
        merged_emails = self._unique_strings(
            list(left.get("emails", [])) + list(right.get("emails", []))
        )

        for link in merged_links:
            kind = link.get("kind", "")
            uri = link.get("uri", "")
            if kind == "email":
                email = self._normalize_email(uri)
                if email:
                    merged_emails = self._unique_strings(merged_emails + [email])
            else:
                url = self._normalize_url(uri)
                if url:
                    merged_urls = self._unique_strings(merged_urls + [url])

        return {
            "links": merged_links,
            "emails": merged_emails,
            "urls": merged_urls,
        }

    def _merge_text_layers(self, primary_text: str, secondary_text: str) -> str:
        primary = self.normalizer.normalize(primary_text)
        secondary = self.normalizer.normalize(secondary_text)
        if not primary:
            return secondary
        if not secondary:
            return primary

        primary_lines = {
            re.sub(r"\s+", " ", line).strip().casefold()
            for line in primary.splitlines()
            if line.strip()
        }
        new_lines = [
            line.strip()
            for line in secondary.splitlines()
            if line.strip()
            and re.sub(r"\s+", " ", line).strip().casefold() not in primary_lines
        ]
        if not new_lines:
            return primary

        return f"{primary}\n\n{self.normalizer.normalize(chr(10).join(new_lines))}".strip()

    def _join_block_texts(self, texts: Any) -> str:
        values = [self.normalizer.normalize(str(text)) for text in texts if str(text).strip()]
        values = [value for value in values if value]
        return "\n\n".join(values).strip()

    def _overlaps_excluded_region(self, rect: fitz.Rect, excluded_regions: List[fitz.Rect]) -> bool:
        return any(self._rect_overlap_ratio(rect, other) >= 0.35 for other in excluded_regions)

    def _rect_overlap_ratio(self, left: fitz.Rect, right: fitz.Rect) -> float:
        intersection = left & right
        if intersection.is_empty or left.is_empty:
            return 0.0
        return float(intersection.get_area() / max(left.get_area(), 1))

    def _rects_overlap(self, left: fitz.Rect, right: fitz.Rect) -> bool:
        intersection = left & right
        return not intersection.is_empty

    def _unique_strings(self, values: List[str]) -> List[str]:
        unique: List[str] = []
        seen: set[str] = set()
        for value in values:
            normalized = str(value or "").strip()
            if not normalized:
                continue
            key = normalized.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique.append(normalized)
        return unique

    def _looks_table_like_text(self, text: str) -> bool:
        lines = [re.sub(r"\s+", " ", line).strip() for line in (text or "").splitlines()]
        lines = [line for line in lines if line]
        if len(lines) < 3:
            return False
        if any("|" in line or "\t" in line for line in lines):
            return True

        short_ratio = sum(1 for line in lines if len(line) <= 80) / len(lines)
        numeric_ratio = sum(1 for line in lines if re.search(r"\d", line)) / len(lines)
        colon_ratio = sum(1 for line in lines if ":" in line) / len(lines)
        return short_ratio >= 0.6 and (numeric_ratio >= 0.25 or colon_ratio >= 0.5)
