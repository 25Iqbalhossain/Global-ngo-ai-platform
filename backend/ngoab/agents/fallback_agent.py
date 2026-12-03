"""
FallbackAgent - polished, deterministic "I can't answer that" replies.

No LLM call: the old fallback made a second (and sometimes third) OpenAI round
trip just to say "sorry", which added 2-5 s exactly when the user already had
bad news. Messages now come from the localized registry in
language_detector.py and are returned instantly, in the user's style
(Bangla script / English / Banglish).

kind:
  "out_of_scope"  the question is not about the NGOAB portal
  "no_info"       about NGOAB, but the manual has no answer (suggests nearby topics)
  "no_context"    retrieval found nothing at all
"""
from __future__ import annotations

import re

from ngoab.utils.language_detector import detect_language, get_fallback_message, reply_style

_RELATED_HEADING = {
    "bangla": "- {t}",
    "english": "- {t}",
    "banglish": "- {t}",
}
_STEP_PREFIX = re.compile(r"^\s*(\d+|[০-৯]+)[.)।]\s*")


def clean_section_title(title: str) -> str:
    """'4. FD-8 ফরম ... › ধাপ ১: সংস্থার বিবরণ' -> 'FD-8 ফরম ... › ধাপ ১: সংস্থার বিবরণ' (short)."""
    t = (title or "").strip()
    t = _STEP_PREFIX.sub("", t)
    if len(t) > 90:
        t = t[:87].rstrip() + "..."
    return t


def related_titles_from_chunks(chunks: list[dict], limit: int = 3) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for chunk in chunks or []:
        raw = str(chunk.get("section_title") or chunk.get("section_heading") or "").strip()
        title = clean_section_title(raw)
        key = title.lower()
        if not title or key in seen:
            continue
        seen.add(key)
        out.append(title)
        if len(out) >= limit:
            break
    return out


class FallbackAgent:
    def __init__(self, llm=None, retriever=None):
        self.llm = llm            # not used; kept for constructor compatibility
        self.retriever = retriever

    async def handle(
        self,
        query: str,
        session_id: str | None = None,
        memory_context: str = "",
        retrieved_context: str = "",
        kind: str = "no_info",
        lang: str | None = None,
        related_titles: list[str] | None = None,
    ) -> str:
        lang = lang or detect_language(query) or "english"
        return self.message(kind=kind, lang=lang, related_titles=related_titles)

    @staticmethod
    def message(kind: str, lang: str, related_titles: list[str] | None = None) -> str:
        style = reply_style(lang)
        if kind == "out_of_scope":
            return get_fallback_message(style, "out_of_domain")
        if kind == "no_context":
            return get_fallback_message(style, "no_context")
        if related_titles:
            block = "\n".join(_RELATED_HEADING[style].format(t=t) for t in related_titles[:3])
            return get_fallback_message(style, "no_info_related").replace("{related}", block)
        return get_fallback_message(style, "no_info")
