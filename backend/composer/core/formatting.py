"""Display formatting for reports: digits, lakh/crore grouping, taka, dates, field values.

Bangla (`bn`) is the default. `Loc` bundles the same formatting for one report language so
report.py can render a report in Bangla or English without branching on every value.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .semantic import Entity, Field
from .text import to_bn_digits
from .timeparse import fmt_date_bn, fmt_date_en

MONTHS_BN = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
LANGS = ("bn", "en")


def _group_indian(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def en(x: object, decimals: int = 1) -> str:
    """Number with Indian grouping (1,23,456) and ASCII digits, at most `decimals` fraction digits."""
    if x is None or x == "":
        return "–"
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    neg = v < 0
    v = round(abs(v), decimals)
    ip = int(v)
    frac = f"{v:.{decimals}f}".split(".")[1].rstrip("0") if decimals else ""
    return ("-" if neg else "") + _group_indian(ip) + (f".{frac}" if frac else "")


def bn(x: object, decimals: int = 1) -> str:
    """Number with Indian grouping and Bangla digits, at most `decimals` fraction digits."""
    return to_bn_digits(en(x, decimals))


def _taka(x: object, num, sym: str, crore: str, lakh: str) -> str:
    try:
        v = float(x or 0)
    except (TypeError, ValueError):
        return "–"
    if v >= 1e7:
        return f"{sym} {num(v / 1e7, 1)} {crore}"
    if v >= 1e5:
        return f"{sym} {num(v / 1e5, 1)} {lakh}"
    return f"{sym} {num(round(v), 0)}"


def taka(x: object) -> str:
    return _taka(x, bn, "৳", "কোটি", "লাখ")


def taka_en(x: object) -> str:
    return _taka(x, en, "Tk", "crore", "lakh")


def display(f: Field, v: object, labels: dict[str, dict[str, str]]) -> str:
    if v is None or v == "":
        return "–"
    if f.type == "grain":
        if f.grain == "year":
            return to_bn_digits(v)
        y, m = str(v).split("-")[:2]
        return f"{MONTHS_BN[int(m) - 1]} {to_bn_digits(y)}"
    if f.type == "date":
        return fmt_date_bn(str(v))
    if f.type == "money":
        return taka(v)
    if f.type == "num":
        return bn(v)
    if f.value_labels and str(v) in f.value_labels:
        return f.value_labels[str(v)]
    if f.display and f.display in labels:
        return labels[f.display].get(str(v), str(v))
    return str(v)


def fmt_measure(fn: str, ftype: str | None, v: object) -> str:
    if ftype == "money":
        return taka(v)
    return bn(v, 1 if fn == "avg" else 0) if fn != "count" else bn(v, 0)


@dataclass
class Loc:
    """Formatting and labels for one report language ("bn" or "en").

    `labels` are the Bangla gazetteer label maps (by label_map name), `labels_en` the English
    ones (by field key), `months_en` the English month names from language_bn.yaml.
    """
    lang: str = "bn"
    labels: dict[str, dict[str, str]] = field(default_factory=dict)
    labels_en: dict[str, dict[str, str]] = field(default_factory=dict)
    months_en: list[str] = field(default_factory=list)

    @property
    def en(self) -> bool:
        return self.lang == "en"

    def num(self, x: object, decimals: int = 1) -> str:
        return en(x, decimals) if self.en else bn(x, decimals)

    def money(self, x: object) -> str:
        return taka_en(x) if self.en else taka(x)

    def date(self, iso: object) -> str:
        return fmt_date_en(str(iso)) if self.en else fmt_date_bn(str(iso))

    def measure(self, fn: str, ftype: str | None, v: object) -> str:
        if ftype == "money":
            return self.money(v)
        return self.num(v, 1 if fn == "avg" else 0)

    # -- labels ---------------------------------------------------------
    def field(self, f: Field) -> str:
        return f.label_en if self.en else f.label

    def entity(self, e: Entity) -> str:
        return e.label_en if self.en else e.label

    def plural(self, e: Entity) -> str:
        return e.plural_en if self.en else e.label

    def unit(self, e: Entity) -> str:
        return e.unit_en if self.en else e.unit

    def summary(self, s: dict) -> str:
        return (s.get("label_en") or s["label"]) if self.en else s["label"]

    def value(self, f: Field, v: object) -> str:
        """Label of a stored filter/group value (not numbers or dates)."""
        if not self.en:
            return display(f, v, self.labels)
        k = str(v)
        if k in f.value_labels_en:
            return f.value_labels_en[k]
        return self.labels_en.get(f.key, {}).get(k, k)

    def display(self, f: Field, v: object) -> str:
        if not self.en:
            return display(f, v, self.labels)
        if v is None or v == "":
            return "–"
        if f.type == "grain":
            if f.grain == "year":
                return str(v)
            y, m = str(v).split("-")[:2]
            return f"{self.months_en[int(m) - 1]} {y}"
        if f.type == "date":
            return self.date(v)
        if f.type == "money":
            return self.money(v)
        if f.type == "num":
            return self.num(v)
        return self.value(f, v)
