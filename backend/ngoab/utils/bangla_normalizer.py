import re
import unicodedata
from ngoab.utils.logger import logger


class BanglaNormalizer:
    """
    Normalizes Bangla (Bengali) text for consistent processing.
    Handles Unicode normalization, punctuation cleanup, and common OCR artifacts.
    """

    # Common Bangla punctuation and special chars
    BANGLA_DANDA = "।"
    BANGLA_DOUBLE_DANDA = "॥"

    def __init__(self):
        logger.debug("BanglaNormalizer initialized.")

    def normalize(self, text: str) -> str:
        """Full normalization pipeline for Bangla text."""
        if not text or not text.strip():
            return ""

        text = self._unicode_normalize(text)
        text = self._remove_zero_width_chars(text)
        text = self._normalize_whitespace(text)
        text = self._fix_hasanta(text)
        text = self._remove_repeated_punctuation(text)
        text = text.strip()
        return text

    def _unicode_normalize(self, text: str) -> str:
        """Apply NFC Unicode normalization."""
        return unicodedata.normalize("NFC", text)

    def _remove_zero_width_chars(self, text: str) -> str:
        """Remove zero-width non-joiner, joiner and similar invisible chars."""
        zero_width = ["\u200b", "\u200c", "\u200d", "\ufeff", "\u00ad"]
        for char in zero_width:
            text = text.replace(char, "")
        return text

    def _normalize_whitespace(self, text: str) -> str:
        """Collapse multiple spaces/newlines into single space."""
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text

    def _fix_hasanta(self, text: str) -> str:
        """Remove stray hasanta (virama) characters that appear due to OCR errors."""
        # Hasanta is U+09CD; remove if followed by a space or end of string
        text = re.sub(r"্(?=\s|$)", "", text)
        return text

    def _remove_repeated_punctuation(self, text: str) -> str:
        """Collapse repeated Bangla dandas or question marks."""
        text = re.sub(r"(।)\1+", "।", text)
        text = re.sub(r"(॥)\1+", "॥", text)
        text = re.sub(r"(\?)\1+", "?", text)
        text = re.sub(r"(!)\1+", "!", text)
        return text

    def clean_for_embedding(self, text: str) -> str:
        """
        Additional cleaning step before passing to embedding model.
        Removes URLs, emails, and excessive non-Bangla/non-ASCII symbols.
        """
        text = self.normalize(text)
        # Remove URLs
        text = re.sub(r"https?://\S+", "", text)
        # Remove emails
        text = re.sub(r"\S+@\S+\.\S+", "", text)
        # Remove lines that are purely numeric (page numbers etc.)
        text = re.sub(r"^\d+\s*$", "", text, flags=re.MULTILINE)
        text = self._normalize_whitespace(text).strip()
        return text
