"""
Entity Validator — guards against silent semantic substitution in retrieved chunks.

Problem
-------
A retriever may return a chunk about "Registration Fee" when the user asked
about "Registration Renewal Fee". The entities are semantically similar but
legally and financially distinct. The LLM, given only the chunk, will often
paraphrase the chunk entity as if it answered the query — a substitution error.

Solution
--------
Before context is forwarded to the LLM, this validator:

1. Extracts critical noun phrases from the user query (English + Bangla).
2. For each retrieved chunk, checks whether those noun phrases — including all
   qualifying adjectives and modifiers — appear in the chunk text.
3. Marks chunks with ``exact_match=False`` and applies a score penalty when
   a required qualifier is missing.
4. Detects "strict extraction mode" queries (financial/legal signals) and
   surfaces that flag to the prompt builder so the LLM receives stronger
   grounding instructions.

Design principles
-----------------
- Zero external dependencies beyond the standard library.
- Works on both English and Bangla text.
- Non-destructive: never removes chunks, only annotates them.
- O(n) per chunk; suitable for inline use in the retrieval hot-path.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Sequence

from ngoab.utils.logger import logger


# ---------------------------------------------------------------------------
# Bangla and English qualifier vocabulary
# ---------------------------------------------------------------------------

# Qualifiers whose ABSENCE from the chunk means the chunk entity is only a
# partial match.  Keyed by the canonical qualifier; values are all surface
# forms (including Bangla transliterations / common typos) that count as
# present.
_QUALIFIERS: dict[str, list[str]] = {
    # Renewal / নবায়ন
    "renewal": ["renewal", "নবায়ন", "nobayôn", "nobayan"],
    # Foreign / বিদেশি
    "foreign": ["foreign", "বিদেশি", "বিদেশী", "bideśi"],
    # Bangladeshi / বাংলাদেশি
    "bangladeshi": ["bangladeshi", "bangladesi", "বাংলাদেশি", "বাংলাদেশী"],
    # Previous / পূর্ববর্তী
    "previous": ["previous", "prior", "পূর্ববর্তী", "purba", "পূর্বের"],
    # Temporary / অস্থায়ী
    "temporary": ["temporary", "অস্থায়ী", "অস্থায়ি"],
    # Permanent / স্থায়ী
    "permanent": ["permanent", "স্থায়ী", "স্থায়ি"],
    # Annual / বার্ষিক
    "annual": ["annual", "yearly", "বার্ষিক"],
    # New / নতুন
    "new": ["নতুন", "new", "fresh"],
    # Executive / নির্বাহী
    "executive": ["executive", "নির্বাহী"],
    # Audit / নিরীক্ষা
    "audit": ["audit", "নিরীক্ষা", "audited"],
}

# Tokens that, when present in the query, activate strict-extraction mode.
_STRICT_MODE_SIGNALS: list[str] = [
    # Financial / legal Bengali
    "টাকা", "ভ্যাট", "শতাংশ", "পরিমাণ", "ফি", "চার্জ", "মূল্য",
    # Financial / legal English
    "fee", "vat", "percent", "percentage", "amount", "charge", "price",
    "registration number", "reference number",
    # Contact / identity
    "phone", "email", "id", "nid", "passport",
    # Temporal
    "date", "deadline", "expiry", "expiration",
    # Document identifiers
    "number", "no.", "no:",
]

# Score penalty applied when a required qualifier is missing from the chunk.
_QUALIFIER_MISMATCH_PENALTY: float = 0.25


# ---------------------------------------------------------------------------
# Public data structures
# ---------------------------------------------------------------------------

@dataclass
class ValidationResult:
    """Result of validating one retrieved chunk against the user query."""
    chunk_index: int
    original_score: float
    adjusted_score: float
    exact_match: bool
    missing_qualifiers: list[str] = field(default_factory=list)
    matched_qualifiers: list[str] = field(default_factory=list)


@dataclass
class ValidationReport:
    """Aggregate report for a full candidate list."""
    strict_mode: bool
    results: list[ValidationResult]
    elapsed_ms: float

    @property
    def any_mismatch(self) -> bool:
        return any(not r.exact_match for r in self.results)


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------

class EntityValidator:
    """
    Validates retrieved chunks against the user query.

    Usage
    -----
    validator = EntityValidator()
    report = validator.validate(query, chunks)
    annotated_chunks = validator.annotate(chunks, report)
    """

    def validate(self, query: str, chunks: Sequence[dict]) -> ValidationReport:
        """
        Run entity validation over *chunks* for *query*.

        Parameters
        ----------
        query:
            Raw user query string (English, Bangla, or mixed).
        chunks:
            Sequence of chunk dicts; each must have a ``text`` key.

        Returns
        -------
        ValidationReport with per-chunk results and the strict_mode flag.
        """
        t0 = time.perf_counter()

        query_lower = query.lower()
        strict_mode = self._is_strict_mode(query_lower)
        required_qualifiers = self._required_qualifiers(query_lower, query)

        results: list[ValidationResult] = []
        for idx, chunk in enumerate(chunks):
            chunk_text = str(chunk.get("text", "")).lower()
            original_score = float(chunk.get("score", 0.0))

            missing: list[str] = []
            matched: list[str] = []

            for qualifier_key in required_qualifiers:
                surface_forms = _QUALIFIERS.get(qualifier_key, [qualifier_key])
                found = any(form.lower() in chunk_text for form in surface_forms)
                if found:
                    matched.append(qualifier_key)
                else:
                    missing.append(qualifier_key)

            exact = len(missing) == 0
            penalty = len(missing) * _QUALIFIER_MISMATCH_PENALTY
            adjusted = max(0.0, original_score - penalty)

            results.append(ValidationResult(
                chunk_index=idx,
                original_score=original_score,
                adjusted_score=adjusted,
                exact_match=exact,
                missing_qualifiers=missing,
                matched_qualifiers=matched,
            ))

        elapsed_ms = (time.perf_counter() - t0) * 1000

        mismatch_count = sum(1 for r in results if not r.exact_match)
        logger.info(
            f"[EntityValidator][stage] name=validation "
            f"chunks={len(chunks)} strict_mode={strict_mode} "
            f"required_qualifiers={required_qualifiers} "
            f"mismatches={mismatch_count} elapsed_ms={elapsed_ms:.1f}"
        )

        return ValidationReport(
            strict_mode=strict_mode,
            results=results,
            elapsed_ms=elapsed_ms,
        )

    def annotate(
        self,
        chunks: list[dict],
        report: ValidationReport,
    ) -> list[dict]:
        """
        Return a new list of chunks annotated with validation metadata.

        Each chunk gets three extra keys:
        - ``exact_match``        – bool
        - ``adjusted_score``     – float (penalised if qualifiers missing)
        - ``missing_qualifiers`` – list[str]

        Chunks are re-sorted by ``adjusted_score`` descending so the
        highest-quality (most faithful) chunks arrive first at the LLM.
        The original chunk dicts are never mutated.
        """
        annotated: list[dict] = []
        for result in report.results:
            chunk = dict(chunks[result.chunk_index])  # shallow copy
            chunk["exact_match"] = result.exact_match
            chunk["adjusted_score"] = result.adjusted_score
            chunk["missing_qualifiers"] = result.missing_qualifiers
            # Overwrite score with the penalised value so downstream
            # consumers (budget manager, context formatter) rank faithfully.
            chunk["score"] = result.adjusted_score
            annotated.append(chunk)

        # Re-rank by adjusted score.
        annotated.sort(key=lambda c: float(c.get("adjusted_score", 0.0)), reverse=True)

        mismatches = [c for c in annotated if not c["exact_match"]]
        if mismatches:
            logger.warning(
                f"[EntityValidator] {len(mismatches)} chunk(s) have partial entity matches "
                f"(missing qualifiers). They will be deprioritised in context. "
                f"examples={[c.get('missing_qualifiers') for c in mismatches[:3]]}"
            )

        return annotated

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_strict_mode(query_lower: str) -> bool:
        """Return True when the query contains financial/legal signals."""
        return any(sig in query_lower for sig in _STRICT_MODE_SIGNALS)

    @staticmethod
    def _required_qualifiers(query_lower: str, query_original: str) -> list[str]:
        """
        Extract the set of qualifier keys that the query explicitly uses.

        Only qualifiers that ARE present in the query are considered
        "required" — they must also appear in the chunk.
        """
        required: list[str] = []
        combined = query_lower + " " + query_original  # check both cases
        for key, surface_forms in _QUALIFIERS.items():
            if any(form.lower() in combined for form in surface_forms):
                required.append(key)
        return required
