"""
Builds the context block sent to the LLM from retrieved chunks.

Small-to-big retrieval expands each hit with its neighbouring chunks, so the
same paragraph can appear in several hits. Sending it more than once only
makes the prompt longer (= slower, more expensive) without adding information,
so paragraphs are de-duplicated here, keeping the first occurrence.
"""
from __future__ import annotations

import re
from typing import Iterable

_WS_RE = re.compile(r"\s+")


def _norm(par: str) -> str:
    return _WS_RE.sub(" ", par).strip().lower()


def build_context_text(chunks: Iterable[dict], max_chars: int | None = None) -> str:
    seen: set[str] = set()
    blocks: list[str] = []
    total = 0

    for chunk in chunks:
        text = str(chunk.get("text", "")).strip()
        if not text:
            continue

        kept: list[str] = []
        for paragraph in re.split(r"\n\s*\n", text):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            key = _norm(paragraph)
            if len(key) < 6:
                kept.append(paragraph)
                continue
            if key in seen:
                continue
            seen.add(key)
            kept.append(paragraph)

        # A chunk that only repeated earlier paragraphs adds nothing.
        if not kept or (len(kept) == 1 and kept[0].startswith("[Section:") and len(kept[0]) < 200 and blocks):
            continue

        block = "\n\n".join(kept)
        if max_chars is not None and total + len(block) > max_chars and blocks:
            remaining = max_chars - total
            if remaining > 300:
                blocks.append(block[:remaining].rstrip())
            break
        blocks.append(block)
        total += len(block)

    return "\n\n---\n\n".join(blocks)
