import re
from typing import Any, List

from ngoab.utils.bangla_normalizer import BanglaNormalizer
from ngoab.utils.logger import logger


class TextCleaner:
    """
    Applies production-safe normalization to extracted document segments.
    Preserves URLs, emails, and metadata needed for indexing/debugging.
    """

    MIN_CHARS = 30
    URL_PATTERN = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>()]+")
    EMAIL_PATTERN = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")

    def __init__(self):
        self.normalizer = BanglaNormalizer()

    def clean(self, documents: List[dict]) -> List[dict]:
        """
        Clean a list of document dicts (each must have a 'text' key).

        Returns cleaned list with empty/too-short segments removed unless they
        carry recoverable links/emails or table-like content.
        """
        cleaned = []
        for doc in documents:
            raw_text = str(doc.get("text", ""))
            text = self._clean_text(raw_text)

            normalized_doc = dict(doc)
            normalized_doc["text"] = text
            normalized_doc["links"] = self._normalize_links(doc.get("links", []))
            normalized_doc["urls"] = self._merge_urls(
                doc.get("urls", []),
                text,
                normalized_doc["links"],
            )
            normalized_doc["emails"] = self._merge_emails(
                doc.get("emails", []),
                text,
                normalized_doc["links"],
            )
            normalized_doc["table_like"] = bool(doc.get("table_like"))

            if self._should_keep(normalized_doc):
                cleaned.append(normalized_doc)

        logger.info(
            f"Cleaned {len(documents)} segments -> {len(cleaned)} kept "
            f"(removed {len(documents) - len(cleaned)} short/empty)."
        )
        return cleaned

    def _clean_text(self, text: str) -> str:
        normalized = self.normalizer.normalize(text)
        normalized = re.sub(r"^\d+\s*$", "", normalized, flags=re.MULTILINE)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        return normalized.strip()

    def _should_keep(self, doc: dict[str, Any]) -> bool:
        text = str(doc.get("text", "")).strip()
        urls = doc.get("urls", [])
        emails = doc.get("emails", [])
        table_like = bool(doc.get("table_like"))

        return bool(
            len(text) >= self.MIN_CHARS
            or (text and table_like)
            or urls
            or emails
        )

    def _normalize_links(self, raw_links: Any) -> list[dict[str, str]]:
        links: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()

        if not isinstance(raw_links, list):
            return links

        for item in raw_links:
            if not isinstance(item, dict):
                continue

            kind = str(item.get("kind", "")).strip().lower() or "url"
            uri = str(item.get("uri", "")).strip()
            text = str(item.get("text", "")).strip()
            if not uri:
                continue

            normalized_uri = self._normalize_email(uri) if kind == "email" else self._normalize_url(uri)
            if not normalized_uri:
                continue

            key = (kind, normalized_uri.casefold())
            if key in seen:
                continue
            seen.add(key)

            links.append(
                {
                    "kind": kind,
                    "uri": uri,
                    "text": text or normalized_uri,
                }
            )

        return links

    def _merge_urls(self, raw_urls: Any, text: str, links: list[dict[str, str]]) -> list[str]:
        values: list[str] = []

        if isinstance(raw_urls, list):
            for item in raw_urls:
                normalized = self._normalize_url(str(item))
                if normalized:
                    values.append(normalized)

        for item in self.URL_PATTERN.findall(text or ""):
            normalized = self._normalize_url(item)
            if normalized:
                values.append(normalized)

        for link in links:
            if link.get("kind") != "email":
                normalized = self._normalize_url(link.get("uri", ""))
                if normalized:
                    values.append(normalized)

        return self._unique_strings(values)

    def _merge_emails(self, raw_emails: Any, text: str, links: list[dict[str, str]]) -> list[str]:
        values: list[str] = []

        if isinstance(raw_emails, list):
            for item in raw_emails:
                normalized = self._normalize_email(str(item))
                if normalized:
                    values.append(normalized)

        for item in self.EMAIL_PATTERN.findall(text or ""):
            normalized = self._normalize_email(item)
            if normalized:
                values.append(normalized)

        for link in links:
            if link.get("kind") == "email":
                normalized = self._normalize_email(link.get("uri", ""))
                if normalized:
                    values.append(normalized)

        return self._unique_strings(values)

    def _normalize_url(self, value: str) -> str:
        candidate = str(value or "").strip().rstrip(".,;)")
        if not candidate or candidate.lower().startswith("mailto:"):
            return ""
        if candidate.lower().startswith("www."):
            return f"https://{candidate}"
        return candidate

    def _normalize_email(self, value: str) -> str:
        candidate = str(value or "").strip()
        if candidate.lower().startswith("mailto:"):
            candidate = candidate.split(":", 1)[1]
        candidate = candidate.strip().rstrip(".,;)")
        return candidate if self.EMAIL_PATTERN.fullmatch(candidate) else ""

    def _unique_strings(self, values: list[str]) -> list[str]:
        unique: list[str] = []
        seen: set[str] = set()
        for value in values:
            normalized = str(value or "").strip()
            if not normalized:
                continue
            key = normalized.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique.append(normalized)
        return unique
