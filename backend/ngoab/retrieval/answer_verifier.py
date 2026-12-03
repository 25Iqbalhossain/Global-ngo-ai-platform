"""
AnswerVerifier — lightweight post-generation grounding checker.

Problem
-------
Even with strict prompting, LLMs occasionally:
  - Paraphrase numbers   (e.g. "৳ 5,000" → "five thousand taka")
  - Drop qualifiers      (e.g. "Registration Renewal Fee" → "Registration Fee")
  - Invent or rename entities not present in the retrieved context

This module checks the generated answer against the retrieved context
AFTER the LLM call and requests regeneration with even stricter instructions
when the check fails.

Design
------
- No external model calls — pure string matching.
- Stateless; thread-safe.
- Plugs cleanly between ReasoningAgent.run() and the final answer delivery
  in OrchestratorAgent without changing any existing signatures.

Usage
-----
    verifier = AnswerVerifier()
    ok, issues = verifier.verify(query, answer, context_chunks)
    if not ok:
        # re-generate with stricter prompt
        ...
"""
from __future__ import annotations

import re
from typing import List

from ngoab.utils.logger import logger

# ---------------------------------------------------------------------------
# Qualifiers that must never be silently removed from an answer
# ---------------------------------------------------------------------------
_QUALIFIERS_BN: tuple[str, ...] = (
    "নবায়ন",       # renewal
    "বিদেশি",       # foreign
    "বাংলাদেশি",    # bangladeshi
    "পূর্ববর্তী",   # previous
    "অস্থায়ী",     # temporary
    "স্থায়ী",      # permanent
    "বার্ষিক",      # annual
    "নির্বাহী",     # executive
)
_QUALIFIERS_EN: tuple[str, ...] = (
    "renewal",
    "foreign",
    "bangladeshi",
    "previous",
    "temporary",
    "permanent",
    "annual",
    "executive",
)

# Pattern to extract numbers from text (handles Bangla/Arabic/Western digits,
# currency symbols, and common separators).
_NUMBER_RE = re.compile(
    r"[\d\u09E6-\u09EF][,.\d\u09E6-\u09EF]*"   # digit sequences
    r"|[৳$€£¥]\s*[\d\u09E6-\u09EF][,.\d\u09E6-\u09EF]*",   # with currency
    re.UNICODE,
)


class AnswerVerifier:
    """Post-generation faithfulness checker.

    Checks three properties:
    1. **Number faithfulness** — every number in the answer appears verbatim
       in at least one retrieved chunk.
    2. **Qualifier preservation** — no qualifier present in the query is
       silently dropped from the answer.
    3. **Entity name faithfulness** — long noun phrases (≥3 tokens) in the
       answer that look like entity names exist verbatim in the context.

    Returns a (passed: bool, issues: list[str]) tuple.
    """

    def __init__(self, strict: bool = True) -> None:
        self._strict = strict

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def verify(
        self,
        query: str,
        answer: str,
        context_chunks: List[dict],
    ) -> tuple[bool, list[str]]:
        """Verify the answer against the query and retrieved context.

        Parameters
        ----------
        query:
            Original user query.
        answer:
            LLM-generated answer string.
        context_chunks:
            List of retrieved chunk dicts (must have a ``text`` key).

        Returns
        -------
        (passed, issues)
            ``passed`` is True when all checks pass.
            ``issues`` is a list of human-readable failure descriptions.
        """
        if not answer or not context_chunks:
            return True, []

        # Build a single flat context string for substring matching.
        context_text = "\n\n".join(
            str(c.get("text", "")) for c in context_chunks if c.get("text")
        ).lower()

        answer_lower = answer.lower()
        query_lower = query.lower()

        issues: list[str] = []

        # Check 1: number faithfulness
        issues.extend(self._check_numbers(answer, context_text))

        # Check 2: qualifier preservation
        issues.extend(self._check_qualifiers(query_lower, answer_lower))

        # Check 3: entity name faithfulness (English only, Bangla is harder)
        issues.extend(self._check_entities(answer_lower, context_text))

        passed = len(issues) == 0

        if not passed:
            log_fn = logger.warning if self._strict else logger.debug
            log_fn(
                "[AnswerVerifier] Verification FAILED. "
                f"issues={issues} "
                f"answer_preview='{answer[:200]}'"
            )
        else:
            logger.debug("[AnswerVerifier] Verification passed.")

        return passed, issues

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------

    @staticmethod
    def _check_numbers(answer: str, context_text: str) -> list[str]:
        """Every number in the answer must appear verbatim in the context."""
        issues: list[str] = []
        numbers_in_answer = _NUMBER_RE.findall(answer)
        for num in numbers_in_answer:
            # Normalize: remove commas / spaces for matching
            num_norm = re.sub(r"[,\s]", "", num)
            if num_norm and num_norm not in context_text.replace(",", "").replace(" ", ""):
                issues.append(
                    f"Number '{num}' in answer not found verbatim in retrieved context"
                )
        return issues

    @staticmethod
    def _check_qualifiers(query_lower: str, answer_lower: str) -> list[str]:
        """Qualifiers present in the query must appear in the answer."""
        issues: list[str] = []
        for qualifier in _QUALIFIERS_BN:
            if qualifier in query_lower and qualifier not in answer_lower:
                issues.append(
                    f"Bangla qualifier '{qualifier}' present in query but missing from answer"
                )
        for qualifier in _QUALIFIERS_EN:
            if re.search(rf"\b{re.escape(qualifier)}\b", query_lower):
                if not re.search(rf"\b{re.escape(qualifier)}\b", answer_lower):
                    issues.append(
                        f"Qualifier '{qualifier}' present in query but missing from answer"
                    )
        return issues

    @staticmethod
    def _check_entities(answer_lower: str, context_text: str) -> list[str]:
        """Long noun phrases in the answer must exist verbatim in the context.

        Restricted to noun-phrase patterns — verb-containing phrases (e.g.
        "the committee approves registration") are excluded to avoid false
        positives on factually-grounded answers whose wording differs slightly
        from the verbatim context.

        Only flags domain-specific noun phrases (3–5 tokens, minimum 15 chars)
        that contain a known legal/financial domain word and are NOT present
        verbatim in the context.
        """
        issues: list[str] = []

        # Domain-specific noun-phrase anchor words.
        domain_words: frozenset[str] = frozenset({
            "ngo", "registration", "audit", "committee",
            "fee", "report", "certificate", "license",
            "renewal", "foreign", "bangladeshi",
        })

        # Common English verbs — if a phrase contains one, skip it
        # (it's a verb phrase, not a noun phrase entity reference).
        _VERB_INDICATORS: frozenset[str] = frozenset({
            "approves", "requires", "submit", "submits", "provides",
            "includes", "contains", "states", "mentions", "says",
            "must", "should", "shall", "will", "can", "may",
            "is", "are", "was", "were", "has", "have", "had",
            "does", "do", "did", "been", "being",
        })

        # Match 3–5 token lowercase noun-phrase candidates.
        phrases = re.findall(
            r"[a-z][a-z\-]+(?: [a-z][a-z\-]+){2,4}",
            answer_lower,
        )
        for phrase in phrases:
            if len(phrase) < 15:
                continue  # too short to be a meaningful entity name
            if phrase in context_text:
                continue  # present verbatim — fine
            phrase_words = set(phrase.split())
            if phrase_words & _VERB_INDICATORS:
                continue  # skip verb phrases
            if any(dw in phrase_words for dw in domain_words):
                issues.append(
                    f"Entity phrase '{phrase}' in answer not found in retrieved context"
                )
        return issues
