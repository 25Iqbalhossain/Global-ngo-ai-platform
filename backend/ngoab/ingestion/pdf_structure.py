"""
Generic, document-agnostic structure recovery for PDFs.

WHY
---
PDF text extraction gives a flat stream of lines. Without structure:
  * the running page header ("Software Requirement Specification - NGOAB") and
    page numbers end up inside every chunk and become every chunk's "section
    title" (135 of 240 chunks of the real SRS had that title), which ruins
    keyword search and makes the LLM context noisy;
  * the table of contents (dotted leaders) is indexed as if it were content;
  * a question about "Duplicate Certificate" cannot be matched to the section
    called "Duplicate Certificate" because no section exists.

WHAT THIS MODULE DOES (no document-specific rules, works for any PDF)
---------------------------------------------------------------------
1. Removes repeated headers / footers / page numbers (text that repeats in the
   top or bottom margin of many pages).
2. Removes table-of-contents lines (text ........ page).
3. Detects headings from typography: larger than the body font, or short
   bold lines. The level comes from the size rank (biggest = level 1).
4. Builds a heading breadcrumb ("Business Flow › (FD8) NGO Renew Registration")
   that the loader stores as ``section_heading`` for every section.

Everything here works on plain ``RawLine`` objects so it can be unit-tested
without a real PDF.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

MARGIN_FRACTION = 0.09          # top / bottom 9 % of the page = margin zone
REPEAT_PAGE_FRACTION = 0.30     # a margin line repeating on 30 % of pages is a header/footer
HEADING_SIZE_RATIO = 1.12       # heading font must be >= 112 % of the body font
MAX_HEADING_CHARS = 160
MAX_BOLD_HEADING_CHARS = 90
MAX_BOLD_HEADING_WORDS = 14
MAX_BREADCRUMB_PARTS = 3
MAX_BREADCRUMB_PART_CHARS = 90
MAX_BREADCRUMB_CHARS = 240
SIZE_CLUSTER_GAP = 1.5          # heading sizes closer than this belong to the same level
COVER_PAGE_MIN_DOC_PAGES = 6    # headings on page 1 of a long document (cover) are not structure

_WS = re.compile(r"\s+")
_DIGITS = re.compile(r"\d+")
_TOC_LINE = re.compile(r"(\.{4,}|…{2,}|(\.\s){4,})\s*\d+\s*$")
_BULLET_START = re.compile(r"^\s*[●•▪◦■□○\-–—*]\s")
# "Figure 6: System Flow", "Table 4", "Fig. 2" are captions, not section headings.
_CAPTION = re.compile(r"^\s*(figure|fig\.?|table|chart|diagram)\s*\d+\b", re.IGNORECASE)
_PAGE_NUMBER = re.compile(r"^\s*(page\s+)?\d{1,4}(\s*(/|of)\s*\d{1,4})?\s*$", re.IGNORECASE)


def norm(text: str) -> str:
    """Whitespace-collapsed, NFC-normalised comparison key for a line."""
    return _WS.sub(" ", unicodedata.normalize("NFC", text or "")).strip()


def margin_key(text: str) -> str:
    """Key that treats 'Page 5' and 'Page 6' as the same repeated footer."""
    return _DIGITS.sub("#", norm(text)).casefold()


@dataclass
class RawLine:
    page: int            # 1-based
    text: str
    size: float
    bold: bool
    y0: float
    y1: float
    page_height: float

    @property
    def in_margin(self) -> bool:
        if self.page_height <= 0:
            return False
        return self.y0 < self.page_height * MARGIN_FRACTION or self.y1 > self.page_height * (1 - MARGIN_FRACTION)


@dataclass
class DocStructure:
    body_size: float = 0.0
    repeated_margin_keys: set[str] = field(default_factory=set)
    # Heading size clusters (hi, lo), biggest first. Authors are rarely exact about
    # sizes (16 / 15 / 14 pt headings that are really one level), so sizes
    # closer than SIZE_CLUSTER_GAP are merged into a single level.
    size_levels: list[tuple[float, float]] = field(default_factory=list)


@dataclass
class PageView:
    """What to do with the lines of one page (all keys are norm()-ed texts)."""
    drop: set[str] = field(default_factory=set)
    headings: dict[str, int] = field(default_factory=dict)   # line text -> level
    # False for pages that have no extractable text lines (scanned pages that
    # were read by OCR): such pages are kept as their own record, not merged.
    has_lines: bool = True


def is_toc_line(text: str) -> bool:
    return bool(_TOC_LINE.search(text or ""))


def _round_size(size: float) -> float:
    return round(size * 2) / 2


def analyze(pages: list[list[RawLine]]) -> DocStructure:
    """Pass 1: body font size, repeated header/footer keys, heading size levels."""
    structure = DocStructure()
    n_pages = len(pages)

    # --- repeated margin lines (headers / footers) ---------------------------
    if n_pages >= 4:
        seen_on: Counter[str] = Counter()
        for lines in pages:
            keys = {margin_key(l.text) for l in lines if l.in_margin and l.text.strip()}
            seen_on.update(keys)
        threshold = max(3, int(n_pages * REPEAT_PAGE_FRACTION))
        structure.repeated_margin_keys = {k for k, c in seen_on.items() if c >= threshold and k}

    # --- body font size = most common size, weighted by characters ------------
    weight: Counter[float] = Counter()
    for lines in pages:
        for l in lines:
            if l.in_margin or not l.text.strip() or is_toc_line(l.text):
                continue
            weight[_round_size(l.size)] += len(l.text.strip())
    if weight:
        structure.body_size = weight.most_common(1)[0][0]

    # --- distinct heading sizes ----------------------------------------------
    sizes: set[float] = set()
    for lines in pages:
        for l in lines:
            if _is_size_heading(l, structure):
                sizes.add(_round_size(l.size))
    structure.size_levels = _cluster_sizes(sorted(sizes, reverse=True))
    return structure


def _cluster_sizes(sizes_desc: list[float]) -> list[tuple[float, float]]:
    clusters: list[tuple[float, float]] = []
    for size in sizes_desc:
        if clusters and clusters[-1][1] - size <= SIZE_CLUSTER_GAP:
            clusters[-1] = (clusters[-1][0], size)
        else:
            clusters.append((size, size))
    return clusters


def _is_size_heading(line: RawLine, structure: DocStructure) -> bool:
    text = line.text.strip()
    if not text or len(text) > MAX_HEADING_CHARS or line.in_margin or is_toc_line(text):
        return False
    if structure.body_size <= 0:
        return False
    if _round_size(line.size) < structure.body_size * HEADING_SIZE_RATIO:
        return False
    return any(ch.isalpha() for ch in text)


def _is_bold_heading(line: RawLine, structure: DocStructure) -> bool:
    text = line.text.strip()
    if not line.bold or not text or line.in_margin or is_toc_line(text):
        return False
    if len(text) > MAX_BOLD_HEADING_CHARS or len(text.split()) > MAX_BOLD_HEADING_WORDS:
        return False
    if _BULLET_START.match(text) or text.endswith((",", ";")) or not any(ch.isalpha() for ch in text):
        return False
    return True


def heading_level(line: RawLine, structure: DocStructure) -> int:
    """0 = body text, 1..n = heading level (1 = biggest)."""
    if _CAPTION.match(line.text or ""):
        return 0
    if _is_size_heading(line, structure):
        size = _round_size(line.size)
        for index, (hi, lo) in enumerate(structure.size_levels):
            if lo <= size <= hi:
                return index + 1
    if _is_bold_heading(line, structure):
        return len(structure.size_levels) + 1
    return 0


def page_view(lines: list[RawLine], structure: DocStructure) -> PageView:
    """Pass 2 (per page): which lines to drop and which are headings."""
    view = PageView(has_lines=bool(lines))
    for l in lines:
        text = norm(l.text)
        if not text:
            continue
        if l.in_margin and (
            margin_key(text) in structure.repeated_margin_keys or _PAGE_NUMBER.match(text)
        ):
            view.drop.add(text)
            continue
        if is_toc_line(text):
            view.drop.add(text)
            continue
        level = heading_level(l, structure)
        if level:
            view.headings[text] = level
    return view


class HeadingTracker:
    """Keeps the current heading path across pages."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def push(self, level: int, text: str) -> None:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, text))

    @property
    def breadcrumb(self) -> str:
        parts = [
            t if len(t) <= MAX_BREADCRUMB_PART_CHARS else t[: MAX_BREADCRUMB_PART_CHARS - 1].rstrip() + "…"
            for _, t in self._stack
        ]
        if len(parts) > MAX_BREADCRUMB_PARTS:
            parts = parts[-MAX_BREADCRUMB_PARTS:]
        crumb = " › ".join(parts)
        if len(crumb) > MAX_BREADCRUMB_CHARS:
            crumb = crumb[-MAX_BREADCRUMB_CHARS:].lstrip()
        return crumb


def restructure_pages(
    page_records: list[dict],
    views: dict[int, PageView],
    max_section_chars: int = 9000,
) -> list[dict]:
    """
    Turn per-page records into per-section records.

    * header/footer/TOC lines are removed,
    * the text is split at detected headings,
    * the same section running over several pages is kept in ONE record
      (split again only if it grows beyond ``max_section_chars``, at a page
      boundary),
    * every record carries ``section_heading`` (breadcrumb), ``page`` and
      ``page_end``.
    """
    tracker = HeadingTracker()
    sections: list[dict] = []
    current: dict | None = None
    n_pages = max((int(r.get("page") or 0) for r in page_records), default=0)

    def start(page: int, template: dict) -> dict:
        return {
            "_lines": [],
            "page": page,
            "page_end": page,
            "section_heading": tracker.breadcrumb,
            "source": template.get("source", ""),
            "source_type": template.get("source_type", "pdf"),
            "links": [],
            "emails": [],
            "urls": [],
        }

    def flush() -> None:
        nonlocal current
        if current and any(l.strip() for l in current["_lines"]):
            current["text"] = "\n".join(current["_lines"]).strip()
            current["table_like"] = False
            del current["_lines"]
            sections.append(current)
        current = None

    for record in page_records:
        page = int(record.get("page") or 0)
        view = views.get(page, PageView())
        if page == 1 and n_pages >= COVER_PAGE_MIN_DOC_PAGES:
            # Cover page of a long document: its big title lines are not a
            # section hierarchy (everything after would nest under them).
            view = PageView(drop=view.drop, headings={}, has_lines=view.has_lines)
        if not view.has_lines:
            flush()                      # OCR / image page: keep it as its own record
        if current is None:
            current = start(page, record)
        elif page != current["page_end"] and sum(len(l) for l in current["_lines"]) > max_section_chars:
            flush()
            current = start(page, record)
        current["page_end"] = page

        for key in ("links", "emails", "urls"):
            for item in record.get(key, []) or []:
                if item not in current[key]:
                    current[key].append(item)

        pending_heading: tuple[int, list[str]] | None = None

        def close_heading() -> None:
            nonlocal pending_heading, current
            if pending_heading is None:
                return
            level, parts = pending_heading
            pending_heading = None
            heading_text = " ".join(parts).strip()
            flush()
            tracker.push(level, heading_text)
            current = start(page, record)
            current["_lines"].append(heading_text)

        for raw in str(record.get("text", "")).splitlines():
            key = norm(raw)
            if not key:
                if pending_heading is None and current is not None:
                    current["_lines"].append("")
                continue
            if key in view.drop:
                continue
            level = view.headings.get(key)
            if level:
                if pending_heading is not None and pending_heading[0] == level:
                    pending_heading[1].append(key)      # wrapped heading line
                else:
                    close_heading()
                    pending_heading = (level, [key])
                continue
            close_heading()
            if current is None:
                current = start(page, record)
            current["_lines"].append(raw.rstrip())
        close_heading()
        if not view.has_lines:
            flush()

    flush()
    return sections
