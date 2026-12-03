"""ReportSpec -> parameterised SQL.

Safety model: the SQL text is assembled ONLY from expressions declared in the
semantic layer. Every user-supplied value (names, numbers, dates) is a bound
parameter (:p0, :p1, ...). Never interpolate spec values into the SQL string.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from .dialects import Dialect
from .parser import Group, Measure, ReportSpec
from .semantic import SemanticLayer

ALIAS_RE = re.compile(r"\b([a-z]{1,2})\.[a-z_]")
PARAM_RE = re.compile(r":(p\d+)\b")
FIELD_REF_RE = re.compile(r"\{field:([\w.]+)\}")


@dataclass
class Query:
    sql: str
    params: dict = field(default_factory=dict)

    def inline(self) -> str:
        """SQL with literals substituted, for display/copy only. Never execute this."""
        def lit(m: re.Match) -> str:
            v = self.params[m.group(1)]
            if isinstance(v, (int, float)):
                return str(int(v)) if float(v).is_integer() else str(v)
            return "'" + str(v).replace("'", "''") + "'"
        return PARAM_RE.sub(lit, self.sql)


class Compiler:
    def __init__(self, sem: SemanticLayer):
        self.sem = sem

    # -- expressions -------------------------------------------------------
    def fexpr(self, fk: str, d: Dialect) -> str:
        return self.sem.fields[fk].sql(d)

    def render(self, template: str, d: Dialect) -> str:
        """Render a YAML SQL template: dialect functions (`{today}`, `{date:x}`, ...) plus `{field:key}`,
        which becomes that field's full expression (including its value map).

        Field expressions are spliced in after the dialect pass, so their SQL is never re-rendered."""
        refs: list[str] = []

        def hold(m: re.Match) -> str:
            refs.append(m.group(1))
            return f"__FIELD{len(refs) - 1}__"

        out = d.render(FIELD_REF_RE.sub(hold, template))
        for i, fk in enumerate(refs):
            out = out.replace(f"__FIELD{i}__", self.fexpr(fk, d))
        return out

    def group_expr(self, g: Group, d: Dialect) -> str:
        f = self.sem.fields[g.f]
        if f.type == "grain":
            inner = self.fexpr(g.date_f, d)
            return d.year(inner) if f.grain == "year" else d.month(inner)
        return self.fexpr(g.f, d)

    def measure_expr(self, m: Measure, main: str, d: Dialect) -> str:
        if m.fn == "count":
            return f"COUNT(DISTINCT {self.sem.entities[main].pk})"
        return f"{m.fn.upper()}({self.fexpr(m.f, d)})"

    def measure_label(self, m: Measure, main: str) -> str:
        if m.fn == "count":
            return f"{self.sem.entities[main].label} সংখ্যা"
        word = {"sum": "মোট", "avg": "গড়", "max": "সর্বোচ্চ", "min": "সর্বনিম্ন"}[m.fn]
        return f"{word} {self.sem.fields[m.f].label}"

    # -- joins -------------------------------------------------------------
    def plan_joins(self, main: str, need: list[str]) -> tuple[list[str], bool]:
        start = self.sem.entities[main].alias
        seen: dict[str, tuple[str, str, bool] | None] = {start: None}
        q = deque([start])
        while q:
            a = q.popleft()
            for ed in self.sem.edges:
                for x, y, fan in ((ed.a, ed.b, False), (ed.b, ed.a, True)):
                    if x == a and y not in seen:
                        seen[y] = (a, ed.on, fan)
                        q.append(y)
        order: list[str] = []
        fan_any = False

        def add(al: str) -> None:
            nonlocal fan_any
            if al == start or al in order or al not in seen or seen[al] is None:
                return
            src, _, fan = seen[al]
            add(src)
            order.append(al)
            fan_any = fan_any or fan

        for al in need:
            add(al)
        joins = [f"LEFT JOIN {self.sem.tables[al]} {al} ON {seen[al][1]}" for al in order]
        return joins, fan_any

    # -- where -------------------------------------------------------------
    def where(self, spec: ReportSpec, d: Dialect, params: dict, extra: list[str] | None) -> list[str]:
        w: list[str] = []

        def bind(v) -> str:
            k = f"p{len(params)}"
            params[k] = v
            return f":{k}"

        for fl in spec.filters:
            fe = self.sem.fields[fl.f].filter_expr
            if fe:
                # many-valued field: `$cond` receives only bound placeholders, never values
                tmpl = self.render(fe, d)
                if fl.op in ("in", "notin"):
                    cond = "IN (" + ", ".join(bind(v) for v in fl.vals) + ")"
                    w.append(("NOT " if fl.op == "notin" else "") + tmpl.replace("$cond", cond))
                elif fl.op in (">", "<"):
                    w.append(tmpl.replace("$cond", f"{fl.op} {bind(fl.vals[0])}"))
                continue
            x = self.fexpr(fl.f, d)
            if fl.op == "in":
                w.append(f"{x} = {bind(fl.vals[0])}" if len(fl.vals) == 1 else f"{x} IN ({', '.join(bind(v) for v in fl.vals)})")
            elif fl.op == "notin":
                w.append(f"({x} IS NULL OR {x} NOT IN ({', '.join(bind(v) for v in fl.vals)}))")
            elif fl.op in (">", "<"):
                w.append(f"{x} {fl.op} {bind(fl.vals[0])}")
        if spec.time:
            x = self.fexpr(spec.time.f, d)
            if spec.time.frm:
                w.append(f"{x} >= {bind(spec.time.frm)}")
            if spec.time.to:
                w.append(f"{x} <= {bind(spec.time.to)}")
        for ex in extra or []:
            w.append(self.render(ex, d))
        return w

    # -- main ----------------------------------------------------------------
    def compile(self, spec: ReportSpec, kind: str, d: Dialect, *, extra: list[str] | None = None,
                select: Callable[[Dialect], list[str]] | None = None, max_rows: int = 500) -> Query:
        """kind: list | glist | group | kpi | summary | custom"""
        main, E = spec.main, self.sem.entities[spec.main]
        params: dict = {}
        sel: list[str] = []
        group = order = limit = ""
        where = self.where(spec, d, params, extra)

        if kind in ("list", "glist"):
            exprs = ([self.group_expr(g, d) for g in spec.groups] if kind == "glist" else []) + [self.fexpr(c, d) for c in spec.cols]
            sel = [f"{x} AS c{i}" for i, x in enumerate(exprs)]
            if kind == "glist":
                ng = len(spec.groups)
                order = "ORDER BY " + ", ".join(f"c{i}" for i in range(ng)) + f", c{ng}"
            elif spec.order_by:
                order = f"ORDER BY {self.fexpr(spec.order_by, d)} DESC"
            else:
                order = f"ORDER BY {self.fexpr(E.date_field, d)} {'ASC' if E.list_asc else 'DESC'}"
            limit = f"LIMIT {spec.top if spec.top and kind == 'list' else max_rows}"
        elif kind == "group":
            sel = [f"{self.group_expr(g, d)} AS g{i}" for i, g in enumerate(spec.groups)]
            sel += [f"{self.measure_expr(m, main, d)} AS m{i}" for i, m in enumerate(spec.measures)]
            group = "GROUP BY " + ", ".join(f"g{i}" for i in range(len(spec.groups)))
            grain = any(self.sem.fields[g.f].type == "grain" for g in spec.groups)
            order = "ORDER BY g0" if grain else ("ORDER BY g0, m0 DESC" if len(spec.groups) > 1 else "ORDER BY m0 DESC")
            if spec.top and len(spec.groups) == 1:
                limit = f"LIMIT {int(spec.top)}"
        elif kind == "kpi":
            sel = [f"{self.measure_expr(m, main, d)} AS m{i}" for i, m in enumerate(spec.measures)]
        elif kind == "summary":
            sel = [f"{self.render(s['expr'], d)} AS s{i}" for i, s in enumerate(E.summary)]
        elif kind == "custom":
            assert select is not None
            sel = [self.render(x, d) for x in select(d)]
        else:
            raise ValueError(kind)

        need = [a for a in dict.fromkeys(ALIAS_RE.findall(" ".join(sel + where + [group, order])))
                if a in self.sem.tables and a != E.alias]
        joins, fan = self.plan_joins(main, need)
        distinct = "DISTINCT " if fan and kind in ("list", "glist") else ""
        lines = [f"SELECT {distinct}" + ",\n       ".join(sel), f"FROM {self.sem.tables[E.alias]} {E.alias}", *joins]
        if where:
            lines.append("WHERE " + "\n  AND ".join(where))
        for part in (group, order, limit):
            if part:
                lines.append(part)
        return Query("\n".join(lines), params)
