"""SQL dialects. Only date/number helpers differ; everything else is ANSI enough
to run on both MySQL 8 and SQLite 3 (positional GROUP BY aliases, CASE, COUNT DISTINCT)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

_TEMPLATE_RE = re.compile(r"\{(\w+)(?::([^{}]+))?\}")


@dataclass(frozen=True)
class Dialect:
    name: str
    today: str
    year: Callable[[str], str]
    month: Callable[[str], str]
    age: Callable[[str], str]
    add_days: Callable[[str], str]
    num: Callable[[str], str]
    date: Callable[[str], str]
    days_to: Callable[[str], str]          # whole days from today to a date column (negative = past)
    years_between: Callable[[str], str]    # 'a,b': whole years from date column a to date column b

    def render(self, template: str) -> str:
        """Render `{today}`, `{num:col}`, `{age:col}`, `{add_days:n}`, `{year:col}`, `{month:col}`, `{date:col}`,
        `{days_to:col}`, `{years_between:a,b}`."""
        def sub(m: re.Match) -> str:
            fn, arg = m.group(1), m.group(2)
            if fn == "today":
                return self.today
            f = getattr(self, fn, None)
            if not callable(f) or arg is None:
                raise ValueError(f"Unknown template function {{{fn}}} in semantic layer")
            return f(arg.strip())
        return _TEMPLATE_RE.sub(sub, template)


# {date:col} parses a text date column that mixes formats into a real date (NULL when unparseable):
#   YYYY-MM-DD[...]  -> as is
#   D/M/YYYY         -> when the first number is 13-31 (must be day-first)
#   M/D/YYYY         -> otherwise (the majority format in the real fd6_forms)
# Generated SQL must not contain '{', '}' or ':' (template syntax / bind-parameter syntax).

def _mysql_date(x: str) -> str:
    return ("(CASE"
            f" WHEN {x} REGEXP '^[0-9][0-9][0-9][0-9]-[0-9][0-9]?-[0-9][0-9]?' THEN STR_TO_DATE(SUBSTRING_INDEX(TRIM({x}), ' ', 1), '%Y-%m-%d')"
            f" WHEN TRIM({x}) REGEXP '^(1[3-9]|2[0-9]|3[01])/[0-9][0-9]?/[0-9][0-9][0-9][0-9]$' THEN STR_TO_DATE(TRIM({x}), '%d/%m/%Y')"
            f" WHEN TRIM({x}) REGEXP '^[0-9][0-9]?/[0-9][0-9]?/[0-9][0-9][0-9][0-9]$' THEN STR_TO_DATE(TRIM({x}), '%m/%d/%Y')"
            " END)")


def _sqlite_date(x: str) -> str:
    t = f"trim({x})"
    s1 = f"instr({t}, '/')"
    rest = f"substr({t}, {s1} + 1)"
    s2 = f"instr({rest}, '/')"
    a = f"CAST(substr({t}, 1, {s1} - 1) AS INTEGER)"
    b = f"CAST(substr({rest}, 1, {s2} - 1) AS INTEGER)"
    m = f"(CASE WHEN {a} > 12 THEN {b} ELSE {a} END)"
    d = f"(CASE WHEN {a} > 12 THEN {a} ELSE {b} END)"
    iso = f"printf('%s-%02d-%02d', substr({t}, -4), {m}, {d})"
    # same shape rules as MySQL: 1-2 digit day/month, 4 digit year; date(iso) = iso rejects 31/06 etc.
    return ("(CASE"
            f" WHEN {t} GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' THEN substr({t}, 1, 10)"
            f" WHEN {t} GLOB '[0-9]*/[0-9]*/[0-9][0-9][0-9][0-9]' AND {s1} BETWEEN 2 AND 3 AND {s2} BETWEEN 2 AND 3"
            f" AND length({t}) = {s1} + {s2} + 4 AND date({iso}) = {iso} THEN {iso}"
            " END)")


def _two(ab: str) -> list[str]:
    parts = [x.strip() for x in ab.split(",")]
    if len(parts) != 2 or not all(parts):
        raise ValueError(f"{{years_between:a,b}} needs two columns, got {ab!r}")
    return parts


MYSQL = Dialect(
    name="mysql",
    today="CURDATE()",
    year=lambda x: f"YEAR({x})",
    month=lambda x: f"DATE_FORMAT({x}, '%Y-%m')",
    age=lambda x: f"TIMESTAMPDIFF(YEAR, {x}, CURDATE())",
    add_days=lambda n: f"DATE_ADD(CURDATE(), INTERVAL {int(n)} DAY)",
    num=lambda x: f"CAST({x} AS DECIMAL(18,2))",
    date=_mysql_date,
    days_to=lambda x: f"DATEDIFF({x}, CURDATE())",
    years_between=lambda ab: "TIMESTAMPDIFF(YEAR, {}, {})".format(*_two(ab)),
)

SQLITE = Dialect(
    name="sqlite",
    today="date('now')",
    year=lambda x: f"strftime('%Y', {x})",
    month=lambda x: f"strftime('%Y-%m', {x})",
    age=lambda x: f"CAST((julianday('now') - julianday({x})) / 365.25 AS INTEGER)",
    add_days=lambda n: f"date('now', '+{int(n)} day')",
    num=lambda x: f"CAST({x} AS REAL)",
    date=_sqlite_date,
    days_to=lambda x: f"CAST(julianday({x}) - julianday(date('now')) AS INTEGER)",
    years_between=lambda ab: "CAST((julianday({1}) - julianday({0})) / 365.25 AS INTEGER)".format(*_two(ab)),
)

DIALECTS = {"mysql": MYSQL, "sqlite": SQLITE}
