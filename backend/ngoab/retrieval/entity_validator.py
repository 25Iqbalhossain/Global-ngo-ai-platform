"""
EntityValidator — lightweight post-retrieval grounding guard.

Problem
-------
Semantic similarity search sometimes returns chunks that are *related* but
contain a DIFFERENT entity than the one in the user's query.  Classic
failure modes for this domain:

    Query:   "Registration Renewal Fee"
    Context: chunk about "Registration Fee"       ← wrong entity
             chunk about "Foreign NGO"             ← fine
             chunk about "Previous Audit Report"   ← wrong entity

These substitutions silently propagate into the LLM answer and surface as
hallucinations.  This validator catches them BEFORE the context reaches the
LLM and either marks the score down or surfaces a warning.

Design
------
- Pure Python, zero external dependencies (no model calls, no network).
- O(n × p) where n = candidate chunks, p = protected noun-phrase pairs.
- Thread-safe (stateless methods).
- All thresholds are configurable via constructor arguments so they can be
  tuned per-deployment without code changes.

Integration
-----------
Called from OrchestratorAgent **after** reranking but **before** building
the context string sent to the LLM.  Chunks are annotated with two extra
fields:

    chunk["exact_match"]   bool  — True if all query entities matched
    chunk["entity_score"]  float — original score × penalty if not exact

If ``strict=True`` the validator also logs a WARNING for each substitution.
"""
from __future__ import annotations

import re
from typing import List

from ngoab.utils.logger import logger


# ---------------------------------------------------------------------------
# Protected noun-phrase pairs (query → disallowed partial match in context)
# These are the critical entity pairs where a partial semantic match must
# be flagged.  Extend the list when new domain-specific pairs emerge.
#
# Each entry is: (query_entity, wrong_entity, mode)
# mode = "symmetric" — wrong if chunk has wrong_entity and lacks query_entity
# mode = "add_qualifier" — query lacks a qualifier that chunk adds wrongly
# mode = "remove_qualifier" — query has qualifier that chunk strips
# ---------------------------------------------------------------------------
_PROTECTED_PAIRS: list[tuple[str, str, str]] = [
    # Query uses "renewal fee" → chunk only has plain "fee" = wrong entity dropped qualifier
    ("registration renewal fee", "registration fee", "remove_qualifier"),
    # Query uses plain "fee" → chunk has "renewal fee" = chunk adds wrong qualifier
    ("registration fee", "registration renewal fee", "add_qualifier"),
    # Cross-type NGO swaps
    ("foreign ngo", "bangladeshi ngo", "symmetric"),
    ("bangladeshi ngo", "foreign ngo", "symmetric"),
    # Audit report qualifier swap
    ("previous audit report", "audit report", "remove_qualifier"),
    ("audit report", "previous audit report", "add_qualifier"),
    # Executive committee qualifier swap
    ("previous executive committee", "executive committee", "remove_qualifier"),
    ("executive committee", "previous executive committee", "add_qualifier"),
    # Bangla qualifier pairs (transliterations matched as substrings)
    ("নবায়ন", "নবায়", "symmetric"),   # নবায়ন (renewal) ≠ truncated form
    ("বিদেশি", "বাংলাদেশি", "symmetric"),
    ("বাংলাদেশি", "বিদেশি", "symmetric"),
    ("পূর্ববর্তী", "পূর্ব", "symmetric"),  # পূর্ববর্তী (previous) ≠ পূর্ব (east/former)
    ("অস্থায়ী", "স্থায়ী", "symmetric"),   # temporary ≠ permanent
    ("স্থায়ী", "অস্থায়ী", "symmetric"),
    ("বার্ষিক", "মাসিক", "symmetric"),    # annual ≠ monthly
]

# Score multiplier applied to a chunk that fails entity validation.
# 0.5 halves the score so the chunk sinks in ranking without being removed
# (the LLM might still use it as supporting context).
_DEFAULT_PENALTY: float = 0.5

# Qualifiers whose removal from a context chunk signals a potential
# entity substitution.  If the query contains a qualifier and the top chunk
# does NOT contain it, the chunk is flagged.
_BANGLA_QUALIFIERS: frozenset[str] = frozenset([
    "নবায়ন", "বিদেশি", "বাংলাদেশি", "পূর্ববর্তী",
    "অস্থায়ী", "স্থায়ী", "বার্ষিক", "নির্বাহী",
])
_ENGLISH_QUALIFIERS: frozenset[str] = frozenset([
    "renewal", "foreign", "bangladeshi", "previous",
    "temporary", "permanent", "annual", "executive",
])


class EntityValidator:
    """Post-retrieval entity consistency checker.

    Parameters
    ----------
    score_penalty:
        Multiplier (0 < penalty ≤ 1) applied to the ``score`` field of a
        chunk that fails entity validation.  Default 0.5.
    strict:
        When True, emit a WARNING log for every substitution detected.
        When False, only DEBUG-level logs are emitted.
    """

    def __init__(
        self,
        score_penalty: float = _DEFAULT_PENALTY,
        strict: bool = True,
    ) -> None:
        self._penalty = max(0.01, min(1.0, float(score_penalty)))
        self._strict = strict

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def validate(
        self,
        query: str,
        chunks: List[dict],
    ) -> List[dict]:
        """Validate retrieved chunks against the user query.

        For each chunk, two new fields are added:
            ``exact_match``  (bool)  — False if a protected substitution is
                                       detected or a required qualifier is missing.
            ``entity_score`` (float) — original score × penalty when not exact.

        The original ``score`` field is updated in-place with the penalised
        value so downstream ranking still works correctly.

        Parameters
        ----------
        query:
            The user's query string (possibly Bangla or mixed).
        chunks:
            List of retrieved chunk dicts (each must have a ``text`` key and
            a numeric ``score`` key).

        Returns
        -------
        The same list with added / modified fields.  Order is preserved.
        """
        if not chunks:
            return chunks

        query_lower = query.lower().strip()
        query_terms = self._tokenize(query_lower)
        query_qualifiers = self._extract_qualifiers(query_lower)

        annotated: list[dict] = []
        for chunk in chunks:
            result = dict(chunk)  # shallow copy — never mutate caller's data
            chunk_text = str(result.get("text", "")).lower()
            chunk_terms = self._tokenize(chunk_text)

            is_exact, reason = self._check_entity_match(
                query_lower=query_lower,
                query_terms=query_terms,
                query_qualifiers=query_qualifiers,
                chunk_text=chunk_text,
                chunk_terms=chunk_terms,
            )

            original_score = float(result.get("score", 0.0))
            if is_exact:
                result["exact_match"] = True
                result["entity_score"] = original_score
            else:
                penalised_score = original_score * self._penalty
                result["exact_match"] = False
                result["entity_score"] = penalised_score
                result["score"] = penalised_score

                log_fn = logger.warning if self._strict else logger.debug
                log_fn(
                    "[EntityValidator] Substitution detected. "
                    f"reason='{reason}' "
                    f"original_score={original_score:.4f} "
                    f"penalised_score={penalised_score:.4f} "
                    f"chunk_preview='{chunk_text[:120]}'"
                )

            annotated.append(result)

        return annotated

    def is_strict_mode_query(self, query: str) -> bool:
        """Return True if the query contains financial / legal signals.

        When True the caller should select the STRICT_QA_PROMPT_TEMPLATE
        and enforce copy-verbatim extraction rules.
        """
        return _detect_strict_signals(query)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_entity_match(
        self,
        query_lower: str,
        query_terms: set[str],
        query_qualifiers: set[str],
        chunk_text: str,
        chunk_terms: set[str],
    ) -> tuple[bool, str]:
        """Return (is_exact, reason_if_not_exact)."""

        # 1. Protected pair check
        for query_entity, wrong_entity, mode in _PROTECTED_PAIRS:
            if query_entity not in query_lower:
                continue  # pair not relevant to this query

            if mode == "symmetric":
                # Flag only when chunk has wrong_entity AND lacks query_entity.
                if wrong_entity in chunk_text and query_entity not in chunk_text:
                    return (
                        False,
                        f"protected pair (symmetric): query has '{query_entity}' "
                        f"but chunk has '{wrong_entity}' and lacks '{query_entity}'",
                    )

            elif mode == "add_qualifier":
                # Query uses the simple form; chunk adds a qualifier that makes
                # it a different entity (e.g. query='audit report', chunk has
                # 'previous audit report').  Flag only when the qualified form
                # is present in the chunk AND the simple form does NOT appear
                # independently (i.e. only as part of the qualified phrase).
                #
                # Guard: if the query itself contains the qualified form,
                # the query is actually asking about the qualified form and
                # this pair is not relevant (e.g. query has "previous audit report"
                # which also contains "audit report" as substring).
                if wrong_entity in query_lower:
                    continue  # query is using the qualified form — not our concern
                if wrong_entity in chunk_text:
                    # Check if query_entity appears outside the qualified phrase
                    chunk_without_qualified = chunk_text.replace(wrong_entity, "")
                    if query_entity not in chunk_without_qualified:
                        return (
                            False,
                            f"protected pair (add_qualifier): query has '{query_entity}' "
                            f"but chunk only has the qualified form '{wrong_entity}'",
                        )

            elif mode == "remove_qualifier":
                # Query uses the qualified form; chunk strips the qualifier.
                # Flag only when the stripped entity appears in the chunk
                # OUTSIDE of any occurrence of the qualified (correct) entity.
                # Without this check, "audit report" inside "previous audit report"
                # would false-trigger for a query about "previous audit report".
                if query_entity not in chunk_text:
                    # Qualified form absent — check if stripped form present
                    if wrong_entity in chunk_text:
                        return (
                            False,
                            f"protected pair (remove_qualifier): query has '{query_entity}' "
                            f"but chunk only has the stripped form '{wrong_entity}'",
                        )

        # 2. Qualifier preservation check: if the query uses a qualifier
        #    (e.g. "renewal", "foreign", "previous") and the chunk does NOT
        #    contain it, flag the missing qualifier.
        for qualifier in query_qualifiers:
            if qualifier not in chunk_text:
                return (
                    False,
                    f"missing qualifier in chunk: '{qualifier}' present in query but absent from chunk",
                )

        return True, ""

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        """Tokenize text into a set of lowercased word tokens."""
        return set(re.findall(r"[\w\u0980-\u09FF]+", text.lower()))

    @staticmethod
    def _extract_qualifiers(query_lower: str) -> set[str]:
        """Extract qualifiers present in the query (Bangla + English)."""
        found: set[str] = set()
        for q in _BANGLA_QUALIFIERS:
            if q in query_lower:
                found.add(q)
        words = set(re.findall(r"\b\w+\b", query_lower))
        for q in _ENGLISH_QUALIFIERS:
            if q in words:
                found.add(q)
        return found


# ---------------------------------------------------------------------------
# Strict-mode signal detection (standalone function — reusable)
# ---------------------------------------------------------------------------

_STRICT_SIGNALS_EN: frozenset[str] = frozenset([
    "fee", "vat", "percent", "percentage", "registration number",
    "phone", "email", "id", "reference number", "date", "amount",
    "taka", "tk", "bdt", "cost", "price", "charge", "rate",
])
_STRICT_SIGNALS_BN: frozenset[str] = frozenset([
    "টাকা", "ভ্যাট", "শতাংশ", "ফি", "নম্বর", "তারিখ",
    "ফোন", "ইমেইল", "আইডি", "রেফারেন্স",
])


def _detect_strict_signals(query: str) -> bool:
    """Return True when the query contains financial / legal trigger words."""
    q = query.lower()
    # Bangla signals — substring match is sufficient
    for sig in _STRICT_SIGNALS_BN:
        if sig in q:
            return True
    # English signals — whole-word match to avoid false positives
    words = set(re.findall(r"\b\w+\b", q))
    for sig in _STRICT_SIGNALS_EN:
        # Multi-word signals (e.g. "registration number") need substring
        if " " in sig:
            if sig in q:
                return True
        elif sig in words:
            return True
    return False
