"""Bangla-aware normalisation and tokenisation.

Every string that is compared (user text, lexicon phrases, suffixes) goes
through the same `normalize` so that:
  * Unicode is NFC (precomposed য় U+09DF becomes য + nukta, matching what most keyboards emit)
  * Bangla digits become ASCII digits (২০২৫ -> 2025)
  * zero-width joiners are dropped
  * Latin text is lowercased

Tokens keep offsets into the ORIGINAL text so the UI can highlight / remove spans.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

BN_DIGITS = "০১২৩৪৫৬৭৮৯"
_ZERO_WIDTH = {"‌", "‍"}
TOKEN_RE = re.compile(r'[^\s,।?!()"“”:;|]+')
ASCII_WORD_RE = re.compile(r"^[a-z'\-]+$")
NUM_RE = re.compile(r"^\d+(\.\d+)?$")


def _norm_char(ch: str) -> str:
    c = unicodedata.normalize("NFC", ch)
    if c in BN_DIGITS:
        return str(BN_DIGITS.index(c))
    if c in _ZERO_WIDTH:
        return ""
    return c.lower()


def normalize_with_map(s: str) -> tuple[str, list[int]]:
    """Normalise `s` and return (normalised, map) where map[i] = index in `s` of normalised char i."""
    out: list[str] = []
    mp: list[int] = []
    for i, ch in enumerate(s):
        n = _norm_char(ch)
        mp.extend([i] * len(n))
        out.append(n)
    mp.append(len(s))
    return "".join(out), mp


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", normalize_with_map(str(s))[0]).strip()


def to_bn_digits(s: object) -> str:
    return re.sub(r"\d", lambda m: BN_DIGITS[int(m.group())], str(s))


def is_num(t: str) -> bool:
    return bool(NUM_RE.match(t))


def lev1(a: str, b: str) -> bool:
    """True if edit distance between a and b is <= 1 (used for English typos)."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = j = d = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        d += 1
        if d > 1:
            return False
        if len(a) > len(b):
            i += 1
        elif len(b) > len(a):
            j += 1
        else:
            i += 1
            j += 1
    return d + (len(a) - i) + (len(b) - j) <= 1


@dataclass
class Token:
    n: str                      # normalised text
    s: int                      # start offset in original text
    e: int                      # end offset in original text
    vars: list[str] = field(default_factory=list)   # n + suffix-stripped variants
    used: str | None = None     # set when a parser pass consumes the token


class Tokenizer:
    def __init__(self, suffixes: list[str], compounds: list[str]):
        self.suffixes = [normalize(x) for x in suffixes]
        self.compounds = [normalize(x) for x in compounds]

    def variants(self, n: str) -> list[str]:
        v = [n]
        if ASCII_WORD_RE.match(n):
            if n.endswith("'s"):
                v.append(n[:-2])
            elif n.endswith("s") and len(n) > 3:
                v.append(n[:-1])
            return v
        for s in self.suffixes:
            if n.endswith(s) and len(n) - len(s) >= 2:
                v.append(n[: -len(s)])
        return list(dict.fromkeys(v))

    def tokenize(self, text: str) -> list[Token]:
        out, mp = normalize_with_map(text)
        toks: list[Token] = []
        for m in TOKEN_RE.finditer(out):
            n, s = m.group(), m.start()
            if n.endswith(".") and not re.match(r"^\d+\.\d+$", n):
                n = n[:-1]
            if not n:
                continue
            split = next((c for c in self.compounds if n.endswith(c) and len(n) > len(c) + 1), None)
            if split:
                head = n[: -len(split)].rstrip("-")
                toks.append(Token(head, mp[s], mp[s + len(head)]))
                toks.append(Token(split, mp[s + len(n) - len(split)], mp[s + len(n)]))
            else:
                toks.append(Token(n, mp[s], mp[s + len(n)]))
        for t in toks:
            t.vars = self.variants(t.n)
        return toks
