"""
Glossary-driven query expansion (no LLM call, ~1 ms).

PROBLEM
-------
The knowledge base is a Bangla manual. Users ask in Bangla, English or Banglish:

    "registration fee koto?"          (Banglish)
    "How much is the renewal fee?"    (English)
    "নিবন্ধন ফি কত?"                  (Bangla)

BM25 cannot match Latin letters against Bangla text, and a small multilingual
embedding model is only moderately good at cross-lingual matching. So before
retrieval we detect which portal concepts the question mentions (using the
glossary in ``domain_vocabulary.json``: English words, romanised-Bangla
spellings, Bangla words) and APPEND the matching Bangla manual terms, e.g.

    "registration fee koto?"  ->
    "registration fee koto? নিবন্ধন রেজিস্ট্রেশন FD-1 এনজিও নিবন্ধন নিবন্ধন ফি ভ্যাট মোট পেমেন্ট টাকা ফি"

The original text is always kept, so nothing is lost.

Because the knowledge base mixes Bangla and English documents, every glossary
entry has BOTH a Bangla expansion ("expand") and an English one ("expand_en"):

    "registration kivabe renew korbo"  ->  ... নিবন্ধন নবায়ন ...  +  ... registration renewal FD-8 ...
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ngoab.config.settings import settings
from ngoab.utils.banglish import skeleton
from ngoab.utils.logger import logger
from ngoab.utils.text_utils import (
    bn_stem,
    dedupe_keep_order,
    extract_form_codes,
    has_bangla,
    nfc,
    tokenize,
)

# form code -> glossary id
_FORM_CODE_TO_ID = {
    "fd-1": "fd1",
    "fd-2": "fd2",
    "fd-6": "fd6",
    "fd-7": "fd7",
    "fd-8": "fd8",
    "fd-9": "fd9",
    "fd-9.1": "fd91",
}
_FD_PHRASE_RE = re.compile(r"^fd[\s\-]?\d", re.IGNORECASE)
# A Bangla term that must START a word (entries with "word_start": true). Without
# this, "দেশি এনজিও" (local NGO) would also match inside "বিদেশি এনজিও" (foreign NGO).
_BN_LETTER = "\u0980-\u09ff"
# Banglish / English words whose skeleton is too short to match safely.
_MIN_SKELETON_LEN = 4
_MAX_ENTRIES = 6


@dataclass
class Expansion:
    original: str
    expanded: str
    matched_ids: list[str] = field(default_factory=list)
    scope_hits: int = 0           # glossary hits that are specific to the portal
    form_codes: set[str] = field(default_factory=set)

    @property
    def in_scope_hint(self) -> bool:
        return self.scope_hits > 0 or bool(self.form_codes)


class QueryExpander:
    def __init__(self, vocabulary: dict[str, Any] | None = None):
        vocab = vocabulary if vocabulary is not None else self._load_vocabulary()
        self.vocab = vocab
        self.entries: list[dict[str, Any]] = list(vocab.get("glossary", []))
        self._compile()

    # ------------------------------------------------------------------ load
    @staticmethod
    def _load_vocabulary() -> dict[str, Any]:
        path = Path(settings.domain_vocabulary_path)
        if not path.is_absolute():
            candidates = [Path.cwd() / path, Path(__file__).resolve().parents[2] / path]
        else:
            candidates = [path]
        for candidate in candidates:
            try:
                if candidate.exists():
                    return json.loads(candidate.read_text(encoding="utf-8"))
            except Exception as exc:  # pragma: no cover - defensive
                logger.error(f"[QueryExpander] failed to read {candidate}: {exc}")
        logger.warning("[QueryExpander] domain vocabulary not found; expansion disabled.")
        return {}

    # --------------------------------------------------------------- compile
    def _compile(self) -> None:
        self._phrase_patterns: list[tuple[re.Pattern[str], int, str]] = []   # (regex, weight, entry id)
        self._roman_skeletons: dict[str, list[str]] = {}                     # skeleton -> [entry id]
        self._bn_terms: list[tuple[str, int, str, "re.Pattern[str] | None"]] = []   # (term, weight, entry id, word-start regex)
        self._by_id: dict[str, dict[str, Any]] = {}

        for entry in self.entries:
            eid = entry["id"]
            self._by_id[eid] = entry

            for phrase in entry.get("en", []) + entry.get("roman", []):
                phrase = phrase.strip().lower()
                if not phrase or _FD_PHRASE_RE.match(phrase):
                    continue  # form codes are matched through extract_form_codes()
                pattern = re.compile(r"(?<![a-z0-9])" + re.escape(phrase).replace(r"\ ", r"[\s\-]+") + r"(?![a-z0-9])")
                weight = 2 if " " in phrase else 1
                self._phrase_patterns.append((pattern, weight, eid))

            for phrase in entry.get("roman", []):
                phrase = phrase.strip().lower()
                if " " in phrase or _FD_PHRASE_RE.match(phrase):
                    continue
                sk = skeleton(phrase)
                if len(sk) >= _MIN_SKELETON_LEN:
                    self._roman_skeletons.setdefault(sk, []).append(eid)

            for term in entry.get("bn", []):
                term = nfc(term.strip())
                if not term or _FD_PHRASE_RE.match(term):
                    continue
                if term.startswith("এফডি"):
                    continue
                weight = 3 if " " in term else (2 if len(term) >= 5 else 1)
                start_re = None
                if entry.get("word_start"):
                    start_re = re.compile(rf"(?<![{_BN_LETTER}])" + re.escape(term))
                self._bn_terms.append((term, weight, eid, start_re))

    # ----------------------------------------------------------------- match
    def match(self, query: str) -> tuple[list[str], set[str]]:
        """Return (ordered glossary ids, form codes)."""
        text = nfc(query or "")
        lower = text.lower()
        scores: dict[str, float] = {}

        codes = extract_form_codes(text)
        for code in codes:
            eid = _FORM_CODE_TO_ID.get(code)
            if eid:
                scores[eid] = scores.get(eid, 0) + 10

        for pattern, weight, eid in self._phrase_patterns:
            if pattern.search(lower):
                scores[eid] = scores.get(eid, 0) + weight

        # Banglish spelling variants: compare skeletons of the query's Latin tokens.
        if self._roman_skeletons:
            for tok in tokenize(lower):
                if not tok.isascii() or len(tok) < 4:
                    continue
                for eid in self._roman_skeletons.get(skeleton(tok), []):
                    scores[eid] = scores.get(eid, 0) + 1.5

        # Bangla script terms.
        if has_bangla(text):
            tokens = tokenize(text)
            stems = {bn_stem(t) for t in tokens} | set(tokens)
            for term, weight, eid, start_re in self._bn_terms:
                if " " in term or len(term) >= 4:
                    hit = bool(start_re.search(text)) if start_re is not None else term in text
                    if hit:
                        scores[eid] = scores.get(eid, 0) + weight
                elif term in stems or term in tokens:
                    scores[eid] = scores.get(eid, 0) + weight

        # Longer phrases / form codes first; ties keep glossary order.
        order = {e["id"]: i for i, e in enumerate(self.entries)}
        ranked = sorted(scores, key=lambda i: (-scores[i], order.get(i, 999)))
        return ranked[:_MAX_ENTRIES], codes

    # ---------------------------------------------------------------- expand
    def expand(self, query: str, max_extra_terms: int = 60) -> Expansion:
        original = (query or "").strip()
        if not original or not self.entries:
            return Expansion(original=original, expanded=original)

        ids, codes = self.match(original)
        extra: list[str] = []
        scope_hits = 0
        for eid in ids:
            entry = self._by_id[eid]
            if entry.get("scope", True):
                scope_hits += 1
            # Bangla AND English terms are both appended: the knowledge base mixes
            # Bangla documents (user manual) and English ones (Act / gazette, SRS),
            # and a question can be in either language (or Banglish).
            for key in ("expand", "expand_en"):
                expand = (entry.get(key) or "").strip()
                if expand:
                    extra.extend(expand.split())

        extra = dedupe_keep_order(extra)[:max_extra_terms]
        expanded = f"{original} {' '.join(extra)}".strip() if extra else original
        return Expansion(
            original=original,
            expanded=expanded,
            matched_ids=ids,
            scope_hits=scope_hits,
            form_codes=codes,
        )


_expander: QueryExpander | None = None


def get_query_expander() -> QueryExpander:
    global _expander
    if _expander is None:
        _expander = QueryExpander()
    return _expander
