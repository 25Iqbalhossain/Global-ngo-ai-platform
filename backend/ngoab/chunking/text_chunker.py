import re
from pathlib import Path
from typing import Any, List

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ngoab.config.settings import settings
from ngoab.utils.logger import logger


class TextChunker:
    """
    Splits document text into overlapping chunks suitable for embedding.
    Uses a page-aware PDF chunking path and a generic recursive splitter for
    non-PDF content.
    """

    HEADING_MAX_CHARS = 90

    def __init__(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ):
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap

        self.pdf_chunk_size = max(self.chunk_size, 500)
        self.pdf_chunk_overlap = min(
            max(self.chunk_overlap, 80),
            max(80, self.pdf_chunk_size // 3),
        )
        self.pdf_max_chunk_size = max(1000, self.pdf_chunk_size + 200)
        self.pdf_min_chunk_size = max(220, self.pdf_chunk_size // 2)
        self.pdf_tiny_chunk_size = max(140, self.pdf_chunk_size // 3)

        # Bangla danda (।) added as a natural sentence boundary.
        self.generic_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            separators=["।", "\n\n", "\n", ".", "!", "?", " ", ""],
            length_function=len,
        )
        self.pdf_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.pdf_max_chunk_size,
            chunk_overlap=0,
            separators=["\n\n", "\n", "। ", ". ", "! ", "? ", "; ", ", ", " ", ""],
            length_function=len,
        )
        logger.debug(
            "TextChunker ready: "
            f"chunk_size={self.chunk_size}, overlap={self.chunk_overlap}, "
            f"pdf_chunk_size={self.pdf_chunk_size}, pdf_overlap={self.pdf_chunk_overlap}"
        )

    def chunk(self, documents: List[dict]) -> List[dict]:
        """
        Split each document dict into multiple chunk dicts.

        Always uses the block-aware chunker (heading/list/table detection +
        minimum chunk size merging) regardless of source type, since it
        produces properly sized, context-preserving chunks for DOCX and other
        non-PDF sources too — not just PDFs.

        Args:
            documents: List of dicts with at least a 'text' key.

        Returns:
            List of chunk dicts with added 'chunk_index' and 'chunk_id' fields
            and preserved metadata.
        """
        all_chunks: list[dict[str, Any]] = []
        for doc in documents:
            text = doc.get("text", "")
            if not isinstance(text, str) or not text.strip():
                continue

            all_chunks.extend(self._chunk_pdf_document(doc))

        self._assign_chunk_ids(all_chunks)
        logger.info(
            f"Chunked {len(documents)} document(s) -> {len(all_chunks)} chunk(s)."
        )
        return all_chunks


    def _chunk_pdf_document(self, doc: dict) -> list[dict[str, Any]]:
        page_text = self._normalize_pdf_text(str(doc.get("text", "")))
        if not page_text:
            return []

        blocks = self._extract_semantic_blocks(page_text)
        if not blocks:
            return []

        assembled = self._assemble_pdf_chunks(blocks)
        merged = self._merge_small_pdf_chunks(assembled)

        chunks: list[dict[str, Any]] = []
        previous_text = ""
        for idx, text in enumerate(merged):
            normalized = self._add_overlap(previous_text, text).strip()
            if not normalized:
                continue

            section_title = self._extract_section_title(normalized)
            is_table = bool(doc.get("table_like")) or self._looks_like_table_text(normalized)
            chunk = dict(doc)
            
            # Use provided section heading if available, fallback to extracted title
            heading = doc.get("section_heading") or section_title
            
            if heading and not normalized.startswith(f"[Section: {heading}]"):
                chunk["text"] = f"[Section: {heading}]\n{normalized}"
            else:
                chunk["text"] = normalized
                
            chunk["chunk_index"] = idx
            chunk["table_like"] = is_table
            chunk["section_title"] = heading
            chunk["heading_aware"] = bool(heading)
            chunk["content_type"] = self._content_type(normalized, is_table)

            # Small-to-big context window. +/-1 chunk (3-chunk window) is enough
            # to keep neighbouring steps together; the old +/-2 window made every
            # retrieved chunk ~5x larger, so the LLM prompt was mostly duplicated
            # text and answers were slow. Neighbouring chunks of the same section
            # are de-duplicated again at prompt-build time.
            if "parent_section_text" not in chunk:
                window = merged[max(0, idx - 1): idx + 2]
                chunk["parent_section_text"] = "\n\n".join(w.strip() for w in window if w and w.strip())

            chunks.append(chunk)
            previous_text = normalized

        return chunks

    def _is_pdf_document(self, doc: dict) -> bool:
        return str(doc.get("source_type", "")).lower() == "pdf" and doc.get("page") is not None

    def _normalize_pdf_text(self, text: str) -> str:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        normalized = re.sub(r"[ \t]+\n", "\n", normalized)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        return normalized.strip()

    def _extract_semantic_blocks(self, text: str) -> list[dict[str, str]]:
        raw_blocks = [
            block.strip()
            for block in re.split(r"\n\s*\n+", text)
            if block and block.strip()
        ]

        blocks: list[dict[str, str]] = []
        for raw_block in raw_blocks:
            lines = [self._normalize_line(line) for line in raw_block.splitlines()]
            lines = [line for line in lines if line]
            if not lines:
                continue

            kind = self._classify_block(lines)
            normalized = self._normalize_block_text(kind, lines)
            if normalized:
                blocks.append({"kind": kind, "text": normalized})

        return blocks

    def _normalize_line(self, line: str) -> str:
        return re.sub(r"\s+", " ", line).strip()

    def _classify_block(self, lines: list[str]) -> str:
        if self._looks_like_heading_block(lines):
            return "heading"

        bullet_lines = sum(1 for line in lines if re.match(r"^([•●◦▪■□\-*]|[0-9]+[.)])\s*", line))
        if bullet_lines >= max(1, len(lines) // 2):
            return "list"

        if self._looks_like_table_block(lines):
            return "table"

        return "paragraph"

    def _looks_like_heading_block(self, lines: list[str]) -> bool:
        if not lines or sum(len(line) for line in lines) > 120 or len(lines) > 3:
            return False
        return all(self._looks_like_heading_line(line) for line in lines)

    def _looks_like_heading_line(self, line: str) -> bool:
        stripped = line.strip(" -–—:\t")
        if not stripped or len(stripped) > self.HEADING_MAX_CHARS:
            return False
        if re.search(r"[.!?।]$", stripped):
            return False
        words = re.findall(r"\w+", stripped)
        if not words or len(words) > 10:
            return False
        return True

    def _looks_like_table_block(self, lines: list[str]) -> bool:
        if len(lines) < 3:
            return False

        if any("|" in line or "\t" in line for line in lines):
            return True

        if any(re.search(r"\S {2,}\S", line) for line in lines):
            return True

        short_ratio = sum(1 for line in lines if len(line) <= 55) / len(lines)
        low_punctuation_ratio = sum(
            1 for line in lines if not re.search(r"[.!?।:;]$", line)
        ) / len(lines)
        heading_like_ratio = sum(
            1 for line in lines if self._looks_like_heading_line(line)
        ) / len(lines)
        numeric_line_count = sum(1 for line in lines if re.search(r"\d", line))

        return (
            short_ratio >= 0.75
            and low_punctuation_ratio >= 0.70
            and (heading_like_ratio >= 0.60 or numeric_line_count > 0)
        )

    def _looks_like_table_text(self, text: str) -> bool:
        lines = [self._normalize_line(line) for line in text.splitlines()]
        lines = [line for line in lines if line]
        return self._looks_like_table_block(lines)

    def _normalize_block_text(self, kind: str, lines: list[str]) -> str:
        if kind in {"heading", "table", "list"}:
            return "\n".join(lines).strip()

        if len(lines) >= 2 and self._looks_like_heading_line(lines[0]):
            return f"{lines[0]}\n\n{' '.join(lines[1:]).strip()}".strip()

        return " ".join(lines).strip()

    def _assemble_pdf_chunks(self, blocks: list[dict[str, str]]) -> list[str]:
        chunks: list[str] = []
        current: list[dict[str, str]] = []

        for block in blocks:
            candidate = self._join_blocks(current + [block]) if current else block["text"]
            must_keep_growing = (
                bool(current)
                and (
                    len(self._join_blocks(current)) < self.pdf_min_chunk_size
                    or self._is_low_value_chunk(self._join_blocks(current))
                )
            )

            if current and len(candidate) > self.pdf_max_chunk_size and not must_keep_growing:
                chunks.extend(self._split_large_pdf_text(self._join_blocks(current), current))
                current = [block]
                continue

            current.append(block)
            current_text = self._join_blocks(current)
            if (
                len(current_text) >= self.pdf_chunk_size
                and block["kind"] != "heading"
                and not self._is_low_value_chunk(current_text)
            ):
                chunks.extend(self._split_large_pdf_text(current_text, current))
                current = []

        if current:
            chunks.extend(self._split_large_pdf_text(self._join_blocks(current), current))

        return [chunk.strip() for chunk in chunks if chunk and chunk.strip()]

    def _split_large_pdf_text(self, text: str, blocks: list[dict[str, str]]) -> list[str]:
        stripped = text.strip()
        if not stripped:
            return []

        if len(stripped) <= self.pdf_max_chunk_size:
            return [stripped]

        if any(block["kind"] in {"table", "list"} for block in blocks):
            return self._split_table_like_text(stripped)

        return [chunk.strip() for chunk in self.pdf_splitter.split_text(stripped) if chunk.strip()]

    def _split_table_like_text(self, text: str) -> list[str]:
        lines = [self._normalize_line(line) for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return []

        chunks: list[str] = []
        current: list[str] = []

        for line in lines:
            candidate_lines = current + [line]
            candidate_text = "\n".join(candidate_lines)
            if current and len(candidate_text) > self.pdf_max_chunk_size:
                chunks.append("\n".join(current).strip())
                overlap_lines = current[-2:] if len(current) > 2 else current[-1:]
                current = [line] if not overlap_lines else overlap_lines + [line]
                continue
            current.append(line)

        if current:
            chunks.append("\n".join(current).strip())

        return [chunk for chunk in chunks if chunk]

    def _merge_small_pdf_chunks(self, chunks: list[str]) -> list[str]:
        queue = [chunk.strip() for chunk in chunks if chunk and chunk.strip()]
        if not queue:
            return []

        # Prefer forward merges for heading-only or table-header-only fragments.
        i = 0
        while i < len(queue) - 1:
            current = queue[i]
            merged = f"{current}\n\n{queue[i + 1]}".strip()
            if (
                self._is_low_value_chunk(current)
                and len(merged) <= self.pdf_max_chunk_size + self.pdf_chunk_overlap
            ):
                queue[i + 1] = merged
                del queue[i]
                continue
            i += 1

        merged_chunks: list[str] = []
        for chunk in queue:
            if (
                merged_chunks
                and (
                    len(chunk) < self.pdf_tiny_chunk_size
                    or self._is_low_value_chunk(chunk)
                    or len(merged_chunks[-1]) < self.pdf_tiny_chunk_size
                )
            ):
                candidate = f"{merged_chunks[-1]}\n\n{chunk}".strip()
                if len(candidate) <= self.pdf_max_chunk_size + self.pdf_chunk_overlap:
                    merged_chunks[-1] = candidate
                    continue

            merged_chunks.append(chunk)

        return merged_chunks

    def _is_low_value_chunk(self, text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return True
        if len(stripped) >= self.pdf_min_chunk_size:
            return False

        lines = [self._normalize_line(line) for line in stripped.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return True

        if len(lines) <= 4 and all(self._looks_like_heading_line(line) for line in lines):
            return True

        word_count = len(re.findall(r"\w+", stripped))
        if word_count <= 10 and not re.search(r"[.!?।]", stripped):
            return True

        return False

    def _add_overlap(self, previous_text: str, current_text: str) -> str:
        stripped = current_text.strip()
        if not previous_text or not stripped:
            return stripped

        overlap_prefix = self._overlap_suffix(previous_text)
        if not overlap_prefix:
            return stripped
        if stripped.startswith(overlap_prefix):
            return stripped

        return f"{overlap_prefix}\n{stripped}".strip()

    def _overlap_suffix(self, text: str) -> str:
        stripped = text.strip()
        if not stripped:
            return ""

        if len(stripped) <= self.pdf_chunk_overlap:
            return stripped

        start = max(0, len(stripped) - self.pdf_chunk_overlap)
        while start < len(stripped) and not stripped[start].isspace():
            start += 1
        overlap = stripped[start:].strip()
        return overlap or stripped[-self.pdf_chunk_overlap :].strip()

    def _join_blocks(self, blocks: list[dict[str, str]]) -> str:
        return "\n\n".join(block["text"] for block in blocks if block.get("text")).strip()

    def _extract_section_title(self, text: str) -> str:
        lines = [self._normalize_line(line) for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return ""

        candidate = lines[0]
        return candidate if self._looks_like_heading_line(candidate) else ""

    def _content_type(self, text: str, table_like: bool) -> str:
        if table_like:
            return "table"
        if self._extract_section_title(text):
            return "section"
        if re.search(r"^([*\-]|[0-9]+[.)])\s+", text, flags=re.MULTILINE):
            return "list"
        return "paragraph"

    def _assign_chunk_ids(self, chunks: list[dict[str, Any]]) -> None:
        source_chunk_counts: dict[str, int] = {}
        page_chunk_counts: dict[tuple[str, int], int] = {}

        for chunk in chunks:
            source_name = Path(str(chunk.get("source", "document"))).name
            page_number = self._coerce_int(chunk.get("page"))

            if page_number is not None:
                key = (source_name, page_number)
                page_index = page_chunk_counts.get(key, 0)
                chunk["chunk_id"] = f"{source_name}::p{page_number}::c{page_index}"
                page_chunk_counts[key] = page_index + 1
            else:
                source_index = source_chunk_counts.get(source_name, 0)
                chunk["chunk_id"] = f"{source_name}::c{source_index}"
                source_chunk_counts[source_name] = source_index + 1

    def _coerce_int(self, value: Any) -> int | None:
        try:
            return None if value is None else int(value)
        except (TypeError, ValueError):
            return None
