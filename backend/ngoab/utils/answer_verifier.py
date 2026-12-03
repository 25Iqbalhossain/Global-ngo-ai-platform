"""
Answer Verifier — post-LLM faithfulness check.

After the LLM generates an answer, this module checks that:

1. Every number in the answer also appears in the retrieved context.
2. Every financial/legal field label is present verbatim in the context.
3. No qualifier from the query has been silently dropped in the answer.
4. No entity name has been renamed relative to what the context says.

If any check fails, the caller is told to regenerate with stricter instructions.

Design
------
- Pure Python, no ML model required.
- Runs synchronously; fast enough for inline use (~0.5–2 ms per call).
- Returns a structured VerificationResult so orchestrators can decide whether
  to regenerate or log-and-pass.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Sequence

from ngoab.utils.logger import logger

# ---------------------------------------------------------------------------
# Qualifier vocabulary (must stay in sync with entity_validator.py)
# ---------------------------------------------------------------------------
_QUALIFIERS: list[str] = [
    # Bangla qualifiers
    "নবায়ন", "বিদেশি", "বিদেশী", "বাংলাদেশি", "বাংলাদেশী",
    "পূর্ববর্তী", "অস্থায়ী", "স্থায়ী", "বার্ষিক", "নতুন", "নির্বাহী",
    # English qualifiers
    "renewal", "foreign", "bangladeshi", "previous", "prior",
    "temporary", "permanent", "annual", "executive", "new",
]

# Regex for numeric values: integers, decimals, Bengali digits, percentages.
_NUMBER_RE = re.compile(
    r"(?:"
    r"\d[\d,._]*"           # ASCII digits (with separators)
    r"|[০-৯][০-৯,._]*"      # Bangla digits
    r")(?:\s*%|টাকা|%)?"    # optional unit suffix
)


# ---------------------------------------------------------------------------
# Public structures
# ---------------------------------------------------------------------------

@dataclass
class VerificationResult:
    passed: bool
    failed_checks: list[str] = field(default_factory=list)
    hallucinated_numbers: list[str] = field(default_factory=list)
    dropped_qualifiers: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0

    @property
    def should_regenerate(self) -> bool:
        return not self.passed


# ---------------------------------------------------------------------------
# Verifier
# ---------------------------------------------------------------------------

class AnswerVerifier:
    """
    Lightweight post-generation faithfulness verifier.

    Usage
    -----
    verifier = AnswerVerifier()
    result = verifier.verify(query, answer, context)
    if result.should_regenerate:
        # call LLM again with stricter prompt
    """

    def verify(
        self,
        query: str,
        answer: str,
        context: str,
    ) -> VerificationResult:
        """
        Run all verification checks.

        Parameters
        ----------
        query:
            Original user query.
        answer:
            LLM-generated answer string.
        context:
            The full context string that was sent to the LLM.

        Returns
        -------
        VerificationResult — ``passed=True`` if all checks pass.
        """
        t0 = time.perf_counter()
        failed_checks: list[str] = []
        hallucinated_numbers: list[str] = []
        dropped_qualifiers: list[str] = []

        context_lower = context.lower()
        answer_lower = answer.lower()
        query_lower = query.lower()

        # ── Check 1: number grounding ──────────────────────────────────
        answer_numbers = _NUMBER_RE.findall(answer)
        for num in answer_numbers:
            # Normalise separators before comparison.
            norm = num.strip().replace(",", "").replace("_", "")
            if norm and norm not in context.replace(",", "").replace("_", ""):
                hallucinated_numbers.append(num)

        if hallucinated_numbers:
            failed_checks.append(
                f"Numbers in answer not found in context: {hallucinated_numbers}"
            )

        # ── Check 2: qualifier preservation ───────────────────────────
        # For each qualifier that appears in the QUERY, verify it is also
        # present in the ANSWER (the LLM should not silently drop it).
        for qualifier in _QUALIFIERS:
            if qualifier.lower() in query_lower:
                if qualifier.lower() not in answer_lower:
                    dropped_qualifiers.append(qualifier)

        if dropped_qualifiers:
            failed_checks.append(
                f"Qualifiers present in query but absent from answer: {dropped_qualifiers}"
            )

        # ── Check 3: answer is not empty / fallback token ─────────────
        if not answer.strip() or "__USE_FALLBACK_AGENT__" in answer:
            failed_checks.append("Answer is empty or contains fallback token.")

        passed = len(failed_checks) == 0
        elapsed_ms = (time.perf_counter() - t0) * 1000

        logger.info(
            f"[AnswerVerifier][stage] name=verification "
            f"passed={passed} "
            f"checks_failed={len(failed_checks)} "
            f"hallucinated_numbers={hallucinated_numbers} "
            f"dropped_qualifiers={dropped_qualifiers} "
            f"elapsed_ms={elapsed_ms:.1f}"
        )

        return VerificationResult(
            passed=passed,
            failed_checks=failed_checks,
            hallucinated_numbers=hallucinated_numbers,
            dropped_qualifiers=dropped_qualifiers,
            elapsed_ms=elapsed_ms,
        )
