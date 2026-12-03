"""Time expression parser (runs before the lexicon pass and consumes its tokens).

Understands:
  ০১-০১-২০২৫ থেকে ৩০-০৬-২০২৫ পর্যন্ত | 2025-01-01 | ২০২৪ সালে | ২০২৩ থেকে ২০২৫ | ২০২৪ বনাম ২০২৫
  গত ৬ মাস | গত বছর | আগামী ৩০ দিন | এই বছর | জানুয়ারি ২০২৫ | ২০২০ সালের পরে | আজ
  "মেয়াদ ... শেষ হবে" / "expiring"  -> future window (default 30 days; "আসন্ন" / "soon" = 90 days;
                                     an explicit range such as a year is used instead)
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from .text import Token, normalize, to_bn_digits


@dataclass
class TimeRange:
    frm: str | None
    to: str | None
    label: str
    label_en: str = ""   # same range in English (report lang=en)
    i0: int = -1
    i1: int = -1
    s: int = 0
    e: int = 0
    future: bool = False
    expiring: bool = False
    compare: bool = False
    implicit: bool = False
    f: str | None = None          # target field, set by the parser


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _shift(d: date, unit: str, n: int) -> date:
    if unit == "d":
        return d + timedelta(days=n)
    if unit == "w":
        return d + timedelta(days=7 * n)
    if unit == "m":
        return _add_months(d, n)
    return _add_months(d, 12 * n)


def _parse_date(t: str) -> str | None:
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$", t)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", t)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def fmt_date_en(iso: str | None) -> str:
    """ISO date -> dd-mm-yyyy with ASCII digits."""
    if not iso:
        return "–"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(iso))
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else str(iso)


def fmt_date_bn(iso: str | None) -> str:
    return to_bn_digits(fmt_date_en(iso))


def _is_year(t: str | None) -> bool:
    return bool(t) and bool(re.match(r"^(19|20)\d{2}$", t))


class TimeParser:
    def __init__(self, lang: dict):
        n = lambda xs: [normalize(x) for x in xs]
        tw = lang["time_words"]
        self.w = {k: n(v) for k, v in tw.items()}
        self.months = {normalize(w): int(m) for m, ws in lang["months"].items() for w in ws}
        self.month_bn = lang["month_names_bn"]
        self.units = {normalize(w): u for u, ws in lang["units"].items() for w in ws}
        self.unit_bn = lang["unit_names_bn"]
        self.month_en = lang["month_names_en"]
        self.unit_en = lang["unit_names_en"]

    def _units_en(self, n: int, u: str) -> str:
        return f"{n} {self.unit_en[u]}{'' if n == 1 else 's'}"

    # -- helpers -------------------------------------------------------
    def _has(self, T: list[Token], i: int, key: str) -> bool:
        return 0 <= i < len(T) and any(v in self.w[key] for v in T[i].vars)

    def _unit(self, T: list[Token], i: int) -> str | None:
        if not (0 <= i < len(T)):
            return None
        return next((self.units[v] for v in T[i].vars if v in self.units), None)

    @staticmethod
    def _n(T: list[Token], i: int) -> str | None:
        return T[i].n if 0 <= i < len(T) else None

    # -- main ----------------------------------------------------------
    def parse(self, T: list[Token], today: date) -> list[TimeRange]:
        R: list[TimeRange] = []
        bn = lambda x: to_bn_digits(x)

        def take(i: int, j: int, r: TimeRange) -> None:
            for k in range(i, j + 1):
                T[k].used = "time"
            r.i0, r.i1 = i, j
            R.append(r)

        i = 0
        while i < len(T):
            if T[i].used:
                i += 1
                continue
            t = T[i].n
            d1 = _parse_date(t)
            if d1:
                j = i + 1
                if self._has(T, j, "range_sep"):
                    j += 1
                d2 = _parse_date(self._n(T, j) or "")
                if d2:
                    k = j + 1 if self._has(T, j + 1, "until") else j
                    take(i, k, TimeRange(d1, d2, f"{fmt_date_bn(d1)} থেকে {fmt_date_bn(d2)}", f"{fmt_date_en(d1)} to {fmt_date_en(d2)}"))
                elif self._has(T, i + 1, "range_sep") or self._has(T, i + 1, "after"):
                    take(i, i + 1, TimeRange(d1, None, f"{fmt_date_bn(d1)} থেকে", f"from {fmt_date_en(d1)}"))
                elif self._has(T, i + 1, "until") or self._has(T, i + 1, "before"):
                    take(i, i + 1, TimeRange(None, d1, f"{fmt_date_bn(d1)} পর্যন্ত", f"until {fmt_date_en(d1)}"))
                else:
                    take(i, i, TimeRange(d1, d1, fmt_date_bn(d1), fmt_date_en(d1)))
                i += 1
                continue

            if self._has(T, i, "past"):
                j, n = i + 1, None
                if re.match(r"^\d+$", self._n(T, j) or ""):
                    n, j = int(T[j].n), j + 1
                u = self._unit(T, j)
                if u:
                    if n is None and u in ("m", "y"):
                        if u == "m":
                            s = _add_months(today.replace(day=1), -1)
                            e = today.replace(day=1) - timedelta(days=1)
                            lbl = f"গত মাস ({self.month_bn[s.month - 1]})"
                            lbl_en = f"last month ({self.month_en[s.month - 1]})"
                        else:
                            s, e = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
                            lbl = f"গত বছর ({bn(s.year)})"
                            lbl_en = f"last year ({s.year})"
                        take(i, j, TimeRange(s.isoformat(), e.isoformat(), lbl, lbl_en))
                    else:
                        n = n or 1
                        take(i, j, TimeRange(_shift(today, u, -n).isoformat(), today.isoformat(), f"গত {bn(n)} {self.unit_bn[u]}", f"last {self._units_en(n, u)}"))
                    i += 1
                    continue

            if self._has(T, i, "future"):
                j, n = i + 1, None
                if re.match(r"^\d+$", self._n(T, j) or ""):
                    n, j = int(T[j].n), j + 1
                u = self._unit(T, j)
                if u:
                    n = n or 1
                    k = j + 1 if self._has(T, j + 1, "within") else j
                    take(i, k, TimeRange(today.isoformat(), _shift(today, u, n).isoformat(), f"আগামী {bn(n)} {self.unit_bn[u]}", f"next {self._units_en(n, u)}", future=True))
                    i += 1
                    continue

            if self._has(T, i, "current"):
                u = self._unit(T, i + 1)
                if u in ("y", "m"):
                    s = date(today.year, 1, 1) if u == "y" else today.replace(day=1)
                    take(i, i + 1, TimeRange(s.isoformat(), today.isoformat(), f"চলতি বছর ({bn(today.year)})" if u == "y" else "চলতি মাস",
                                          f"this year ({today.year})" if u == "y" else "this month"))
                    i += 1
                    continue

            if t in self.months:
                mo, y, start, j = self.months[t], None, i, i
                if _is_year(self._n(T, i + 1)):
                    y, j = int(T[i + 1].n), i + 1
                elif i > 0 and _is_year(self._n(T, i - 1)) and not T[i - 1].used:
                    y, start = int(T[i - 1].n), i - 1
                y = y or today.year
                if j + 1 < len(T) and normalize("মাস") in T[j + 1].vars:
                    j += 1
                last = calendar.monthrange(y, mo)[1]
                take(start, j, TimeRange(f"{y}-{mo:02d}-01", f"{y}-{mo:02d}-{last}", f"{self.month_bn[mo - 1]} {bn(y)}", f"{self.month_en[mo - 1]} {y}"))
                i = j + 1
                continue

            if _is_year(t):
                j = i + 1
                if self._has(T, j, "year_marker"):
                    j += 1
                if self._has(T, j, "range_sep") and _is_year(self._n(T, j + 1)):
                    y2, k = T[j + 1].n, j + 1
                    while self._has(T, k + 1, "year_marker") or self._has(T, k + 1, "until"):
                        k += 1
                    take(i, k, TimeRange(f"{t}-01-01", f"{y2}-12-31", f"{bn(t)}–{bn(y2)}", f"{t}–{y2}"))
                elif self._has(T, j, "compare") and _is_year(self._n(T, j + 1)):
                    a, b = sorted([int(t), int(T[j + 1].n)])
                    take(i, j + 1, TimeRange(f"{a}-01-01", f"{b}-12-31", f"{bn(t)} বনাম {bn(T[j + 1].n)}", f"{t} vs {T[j + 1].n}", compare=True))
                elif self._has(T, j, "after") or self._has(T, j, "range_sep"):
                    take(i, j, TimeRange(f"{int(t) + 1}-01-01", None, f"{bn(t)}-এর পরে", f"after {t}"))
                elif self._has(T, j, "before") or self._has(T, j, "until"):
                    take(i, j, TimeRange(None, f"{t}-12-31", f"{bn(t)} পর্যন্ত", f"until {t}"))
                else:
                    take(i, j - 1, TimeRange(f"{t}-01-01", f"{t}-12-31", f"{bn(t)} সাল", f"year {t}"))
                i += 1
                continue

            if self._has(T, i, "today"):
                take(i, i, TimeRange(today.isoformat(), today.isoformat(), "আজ", "today"))
            i += 1

        # "মেয়াদ ... শেষ হবে" / expiring
        expiring = False
        noun_prefix = normalize("মেয়াদ")
        for i, tok in enumerate(T):
            if tok.used:
                continue
            if self._has(T, i, "expiry_en"):
                tok.used = "time"
                expiring = True
            if self._has(T, i, "expiry_noun") or any(v.startswith(noun_prefix) for v in tok.vars):
                for j in range(i + 1, min(i + 5, len(T))):
                    if self._has(T, j, "expiry_verb") and not T[j].used:
                        T[j].used = "time"
                        expiring = True
                        k = j + 1
                        while self._has(T, k, "expiry_aux"):
                            T[k].used = "time"
                            k += 1
                        break
        # "আসন্ন মেয়াদ শেষ" / "expiring soon": a 90-day window (the NGO / renewal "expiring soon" definition)
        soon = False
        if expiring:
            for i, tok in enumerate(T):
                if not tok.used and self._has(T, i, "expiry_soon"):
                    tok.used = "time"
                    soon = True
        # an explicit range ("২০২৬ সালে মেয়াদ শেষ", "expiring in 2027") is the expiry window; otherwise 30 / 90 days
        if expiring and not R:
            days = 90 if soon else 30
            R.append(TimeRange(today.isoformat(), (today + timedelta(days=days)).isoformat(), f"আগামী {bn(days)} দিন",
                               f"next {days} days", future=True, implicit=True))
        if expiring:
            for r in R:
                r.expiring = True
        for r in R:
            if r.i0 >= 0:
                r.s, r.e = T[r.i0].s, T[r.i1].e
        return R
