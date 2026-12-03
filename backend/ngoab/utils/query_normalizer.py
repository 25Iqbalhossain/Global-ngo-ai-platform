from __future__ import annotations

import re


class QueryNormalizer:
    """
    Production-grade normalization layer.

    Handles:
    - acronym expansion
    - typo normalization
    - leadership aliases
    - project aliases
    """

    ACRONYM_MAP = {
        "llm": "large language model",
        "rag": "retrieval augmented generation",
        "okr": "objectives and key results",
        "vp": "vice president",
        "md": "md managing director",
        "ceo": "ceo chief executive officer",
        "cfo": "cfo chief financial officer",
        "coo": "coo chief operating officer",
        "cto": "cto chief technology officer",
        "cio": "cio chief information officer",
        "cmo": "cmo chief marketing officer",
        "cso": "cso chief strategy officer",
        "cta": "cta chief technology advisor",
    }

    LEADERSHIP_ALIASES = {
        "sam": "sam altman",
        "shamim sir": "shamim",
        "hafez sir": "hafez",
        "hafiz sir": "hafez",
        "hafix sir": "hafez",
        "hafix": "hafez",
        "hafiz": "hafez",
        "hafej": "hafez",
        "managing dir": "managing director",
        "managing director md": "managing director",
    }

    PROJECT_ALIASES = {
        "apollo": "apollo platform migration",
        "nova": "nova orchestration initiative",
    }

    TYPO_MAP = {
        "retrival": "retrieval",
        "orchastrator": "orchestrator",
        "orginization": "organization",
    }

    HONORIFIC_PATTERN = re.compile(r"\b(sir|mr|mrs|ms)\b", re.IGNORECASE)

    def normalize(self, query: str) -> str:
        normalized = str(query or "").lower().strip()

        normalized = self._normalize_typos(normalized)
        normalized = self._expand_acronyms(normalized)
        normalized = self._expand_aliases(normalized)
        normalized = self._strip_honorifics(normalized)

        normalized = re.sub(r"\s+", " ", normalized)

        return normalized

    def _normalize_typos(self, text: str) -> str:
        for typo, correct in self.TYPO_MAP.items():
            text = text.replace(typo, correct)
        return text

    def _expand_acronyms(self, text: str) -> str:
        for acronym, expanded in self.ACRONYM_MAP.items():
            text = re.sub(
                rf"\b{re.escape(acronym)}\b",
                expanded,
                text,
            )
        return text

    def _expand_aliases(self, text: str) -> str:
        alias_map = {
            **self.LEADERSHIP_ALIASES,
            **self.PROJECT_ALIASES,
        }

        for alias, canonical in alias_map.items():
            text = re.sub(
                rf"\b{re.escape(alias)}\b",
                canonical,
                text,
            )
        return text

    def _strip_honorifics(self, text: str) -> str:
        return self.HONORIFIC_PATTERN.sub(" ", text)
