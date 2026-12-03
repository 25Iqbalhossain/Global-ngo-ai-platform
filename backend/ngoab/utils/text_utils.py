"""
Shared, Bangla-aware text helpers used by retrieval, language detection and
query expansion.

WHY THIS FILE EXISTS
--------------------
Python's ``\\w`` does NOT match Bengali vowel signs (matras) or the hasanta
(they are Unicode category Mc / Mn, not "alphanumeric"). So
``re.findall(r"\\w+", "নিবন্ধন")`` returns ``['ন', 'বন', 'ধন']`` - every Bangla word
gets shattered into meaningless fragments. Anything that tokenised Bangla with
``\\w+`` (keyword affinity, typo repair, topic extraction ...) silently
degraded. Everything in the project that needs word tokens should use
``tokenize()`` from this module instead.
"""
from __future__ import annotations

import re
import unicodedata

# A "word" = run of ASCII letters/digits and Bengali-block characters
# (letters, vowel signs, hasanta, Bengali digits, etc.).
_WORD_RE = re.compile(r"[A-Za-z0-9\u0980-\u09FF]+")
_BANGLA_CHAR_RE = re.compile(r"[\u0980-\u09FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")

_BN_DIGIT_MAP = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

# --------------------------------------------------------------------------
# Stop-words (question words / fillers). Kept deliberately small & safe.
# --------------------------------------------------------------------------
_EN_STOPWORDS = frozenset(
    """
    a an the is are was were be been being am do does did done doing have has had
    i me my mine we our you your he she it its they them their this that these those
    what which who whom whose when where why how can could should would will shall may might must
    to of in on at for from by with about as into than then so if or and but not no yes
    please tell me explain show give provide need want know like get got let us
    there here also just very much many some any more most such own same too
    """.split()
)

_BN_STOPWORDS = frozenset(
    """
    কি কী কত কেন কিভাবে কীভাবে কোথায় কখন কোন কোনো কারা কে কার কাকে
    এই এটি এটা ওই ওটা সেই এর তার তাদের আমার আমি আমরা আপনি আপনার আপনারা তুমি তোমার
    ও এবং বা না নয় নি নাই হ্যাঁ
    করতে করা করে করব করবো করি করুন করেন কর হবে হয় হয়ে হলে হচ্ছে হলো হয়েছে
    জন্য থেকে সাথে সঙ্গে মধ্যে ভিতরে পর পরে আগে
    একটি একটা কিছু সব সকল যে যা যেন তবে তাহলে অথবা
    আছে নেই থাকে থাকবে দিন দিয়ে দেন দেওয়া নিয়ে নেওয়া পারি পারে পারেন পারবো পারব
    বলুন বলো বলেন জানতে জানান জানাই চাই চান চাইছি সম্পর্কে বিষয়ে ব্যাপারে
    """.split()
)

# Light Bangla suffix stripping (longest first). Only used for *matching*,
# never for anything shown to the user.
_BN_SUFFIXES = tuple(
    sorted(
        [
            "গুলোর", "গুলির", "গুলো", "গুলি", "দেরকে", "দের", "েরা", "ের", "টির", "টার", "টি", "টা",
            "কে", "রা", "তে", "েতে", "য়ে", "ে", "র", "ি", "ও", "এ",
        ],
        key=len,
        reverse=True,
    )
)

# Romanised (Banglish) question words. Their Bangla-script forms (কি, কত, কেন ...)
# are already stop-words above; without these, "ngo ki?" keeps the meaningless
# token "ki" as a content term in overlap scoring.
BANGLISH_QUESTION_WORDS = frozenset(
    """
    ki kii koto kotota kothay kothaye kothai kobe kokhon keno kon konta konti kara kake
    """.split()
)

STOPWORDS = _EN_STOPWORDS | _BN_STOPWORDS | BANGLISH_QUESTION_WORDS


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def bn_to_en_digits(text: str) -> str:
    """'৫০,০০০' -> '50,000' (for matching only)."""
    return (text or "").translate(_BN_DIGIT_MAP)


def has_bangla(text: str) -> bool:
    return bool(_BANGLA_CHAR_RE.search(text or ""))


def count_bangla(text: str) -> int:
    return len(_BANGLA_CHAR_RE.findall(text or ""))


def count_latin(text: str) -> int:
    return len(_LATIN_CHAR_RE.findall(text or ""))


def tokenize(text: str, min_len: int = 1) -> list[str]:
    """Bangla-safe tokeniser. Lower-cases Latin, converts Bangla digits."""
    if not text:
        return []
    cleaned = bn_to_en_digits(nfc(text)).lower()
    return [t for t in _WORD_RE.findall(cleaned) if len(t) >= min_len]


def bn_stem(token: str) -> str:
    """Very light suffix stripping so 'নিবন্ধনের' matches 'নিবন্ধন'."""
    if not token or not _BANGLA_CHAR_RE.search(token):
        return token
    for suffix in _BN_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 2:
            return token[: -len(suffix)]
    return token


def en_stem(token: str) -> str:
    """Tiny English plural / -ing stemmer (matching only)."""
    if not token or _BANGLA_CHAR_RE.search(token) or len(token) < 4:
        return token
    for suffix in ("ing", "ies", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return token


def stem(token: str) -> str:
    return bn_stem(token) if _BANGLA_CHAR_RE.search(token) else en_stem(token)


def content_terms(text: str, min_len: int = 2) -> set[str]:
    """Stemmed, stop-word-free term set used for lexical overlap scoring."""
    out: set[str] = set()
    for tok in tokenize(text, min_len=1):
        if tok in STOPWORDS:
            continue
        # single digits matter ("step 3", "ধাপ ৩"); single letters do not
        if len(tok) < min_len and not tok.isdigit():
            continue
        out.add(stem(tok))
    return out


# FD-1, fd 6, FD-9.1, "এফডি ১" ... -> canonical "fd-1" / "fd-9.1"
_FD_LATIN_RE = re.compile(r"\bfd[\s\-_]*([0-9]{1,2}(?:\.[0-9])?)\b", re.IGNORECASE)
_FD_BANGLA_RE = re.compile(r"এফডি[\s\-_]*([০-৯0-9]{1,2}(?:[.][০-৯0-9])?)")


def extract_form_codes(text: str) -> set[str]:
    """Return canonical form codes mentioned in text, e.g. {'fd-1', 'fd-9.1'}."""
    if not text:
        return set()
    # The manual writes "এফডি–১" with an EN DASH; users type "-", "_" or a space.
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    codes: set[str] = set()
    for m in _FD_LATIN_RE.finditer(text):
        codes.add(f"fd-{m.group(1)}")
    for m in _FD_BANGLA_RE.finditer(text):
        codes.add(f"fd-{bn_to_en_digits(m.group(1))}")
    return codes


def dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item.strip())
    return out


def document_label(source: str) -> str:
    """'/data/raw/docx/Bangladesh_Gazette__Extra__December_11__2025.docx' -> 'Bangladesh Gazette Extra December 11 2025'

    Used as the [Document: ...] tag in front of every excerpt sent to the LLM.
    Web sources (URLs) and empty values give an empty label."""
    if not source or "://" in source:
        return ""
    name = source.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"#.*$", "", name)
    name = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name)
    return re.sub(r"[\s_\-]+", " ", name).strip()
