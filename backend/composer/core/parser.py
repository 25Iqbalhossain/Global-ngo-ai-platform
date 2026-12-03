"""Text -> ReportSpec. Deterministic, rule-based, no ML.

Pipeline
  1. tokenize (normalise, keep offsets, suffix variants)
  2. time pass       -> TimeRange(s), consumes tokens
  3. lexicon pass    -> longest-match phrases (<= 5 tokens) become Tags
  4. subject         -> highest-priority entity mentioned (expert > project > ngo)
  5. resolution      -> ambiguous words resolved against the subject
                        (e.g. "নারী" = expert.sex for experts, head gender for NGOs)
  6. structure       -> groups, filters (+ negation), comparisons, top-N, measures,
                        time target field, explicit columns, report mode
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .lexicon import Entry, Lexicon
from .semantic import SemanticLayer
from .text import ASCII_WORD_RE, Tokenizer, is_num, lev1, normalize, to_bn_digits
from .timeparse import TimeParser, TimeRange

MAX_PHRASE = 5


@dataclass
class Tag:
    k: str
    i0: int
    i1: int
    s: int
    e: int
    cands: list[Entry] = field(default_factory=list)
    raw: str = ""
    f: str | None = None       # resolved field
    v: object = None           # resolved value / number
    label: str | None = None
    ref: bool = False          # entity word used as a field of the subject
    neg: bool = False
    ok: bool = False
    fuzzy: str | None = None


@dataclass
class Filter:
    f: str
    op: str                    # in | notin | > | <
    vals: list
    labels: list[str]
    tags: list[Tag]


@dataclass
class Group:
    f: str
    tag: Tag | None = None
    via: Tag | None = None
    date_f: str | None = None  # for time.year / time.month
    auto: bool = False


@dataclass
class Measure:
    fn: str                    # count | sum | avg | max | min
    f: str | None = None
    tag: Tag | None = None


@dataclass
class ReportSpec:
    text: str
    main: str
    mode: str = "list"         # list | glist | group | kpi | overview
    filters: list[Filter] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)
    measures: list[Measure] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)   # explicitly requested
    cols: list[str] = field(default_factory=list)      # final list columns
    time: TimeRange | None = None
    top: int | None = None
    most: bool = False
    list_intent: bool = False
    overview: bool = False      # "সারসংক্ষেপ" / "summary": management overview (see ReportService.overview)
    order_by: str | None = None
    subject_inferred: bool = False
    tags: list[Tag] = field(default_factory=list)
    times: list[TimeRange] = field(default_factory=list)


class Parser:
    def __init__(self, sem: SemanticLayer, lex: Lexicon):
        self.sem, self.lex = sem, lex
        L = sem.lang
        self.tok = Tokenizer(L["suffixes"], L["compounds"])
        self.timep = TimeParser(L)
        self.priority = L["kind_priority"]
        self.mult = {normalize(k): v for k, v in L["multipliers"].items()}
        self.units = {normalize(w) for ws in L["units"].values() for w in ws}
        # "টাকা" next to a number makes it an amount (compared with the subject's amount_field)
        self.currency = {normalize(w) for w in L.get("currency_words") or []}
        # comparison phrases that imply a field ("older than 50" -> expert.age); see language_bn.yaml
        self.cmp_hints = {normalize(k): v for k, v in (L.get("cmp_field_hints") or {}).items()}

    # ------------------------------------------------------------------
    def parse(self, text: str, today: date | None = None) -> ReportSpec:
        today = today or date.today()
        sem, F, ENT = self.sem, self.sem.fields, self.sem.entities
        T = self.tok.tokenize(text)
        times = self.timep.parse(T, today)
        tags = self._lexicon_pass(text, T)

        # ---- subject entity ------------------------------------------
        def nxt(idx):
            return next((tags[j] for j in range(idx + 1, len(tags)) if tags[j].k != "stop"), None)

        def prv(idx):
            return next((tags[j] for j in range(idx - 1, -1, -1) if tags[j].k != "stop"), None)

        ents = [t for t in tags if t.k == "entity"]
        non_group = []
        for t in ents:
            idx = tags.index(t)
            n, p = nxt(idx), prv(idx)
            grouped = (n and n.k == "group" and n.cands[0].dir == "prev") or (p and p.k == "group" and p.cands[0].dir == "next")
            if not grouped:
                non_group.append(t)
        pool = [t.cands[0].ent for t in (non_group or ents)]
        inferred = False
        if pool:
            main = max(pool, key=lambda e: ENT[e].priority)
        else:
            inferred = True
            votes: dict[str, int] = {}
            for t in tags:
                if t.k in ("value", "field"):
                    es = {F[c.f].entity for c in t.cands if F[c.f].entity and F[c.f].vote}
                    if len(es) > 1:   # a shared word does not vote for opt-in subjects (entities.<x>.infer: false)
                        es = {x for x in es if ENT[x].infer}
                    if len(es) == 1:
                        e = es.pop()
                        votes[e] = votes.get(e, 0) + 1
            main = max(votes, key=lambda e: ENT[e].priority) if votes else "ngo"
        E = ENT[main]

        def pick(cands: list[Entry]) -> Entry | None:
            for pref in (main, "ngo", None):
                c = next((x for x in cands if x.f in F and F[x.f].entity == pref), None)
                if c:
                    return c
            return None

        def unk(t: Tag) -> None:
            t.k, t.raw = "unk", text[t.s:t.e]

        # ---- resolve ambiguous fields / values ---------------------------
        for idx, t in enumerate(tags):
            if t.k == "field":
                c = pick(t.cands)
                if c:
                    t.f = c.f
                else:
                    unk(t)
            elif t.k == "entity":
                ek = t.cands[0].ent
                if ek != main and ek in E.refs:
                    t.f, t.ref = E.refs[ek], True
            elif t.k == "value":
                n = tags[idx + 1] if idx + 1 < len(tags) else None
                if n and n.k == "field":            # "ঢাকা বিভাগ" vs "ঢাকা জেলা"
                    fs = [c.f for c in n.cands]
                    both = [c for c in t.cands if c.f in fs]
                    # several fields take this value + field word ("স্বাস্থ্য খাত"): prefer the subject's
                    c2 = next((c for c in both if F[c.f].entity == main), both[0] if both else None)
                    if c2:
                        t.cands = [c2]
                        n.k, n.f = "qual", c2.f
                c = pick(t.cands)
                if c:
                    t.f, t.v, t.label = c.f, c.v, c.label
                else:
                    unk(t)

        spec = ReportSpec(text=text, main=main, tags=tags, times=times, subject_inferred=inferred)
        fieldish = lambda t: t.k in ("field", "entity") and t.f is not None
        used: set[int] = set()

        def run_of(idx: int) -> list[int]:
            run = [idx]
            j = idx - 1
            while j >= 1 and tags[j].k == "conj" and fieldish(tags[j - 1]):
                run.insert(0, j - 1)
                j -= 2
            j = idx + 1
            while j + 1 < len(tags) and tags[j].k == "conj" and fieldish(tags[j + 1]):
                run.append(j + 1)
                j += 2
            return run

        # ---- ranking: "top 10 districts by number of NGOs", "শীর্ষ ১০ দাতা মোট বাজেট অনুসারে" ----
        # A categorical field right after "top [N]" is what gets ranked (the group); a "by"/"অনুসারে"
        # that points at a measure (agg word or numeric field) then names the ranking measure, not a group.
        rank_group: Tag | None = None
        for idx, t in enumerate(tags):
            if t.k != "top":
                continue
            j = idx + 1
            while j < len(tags) and tags[j].k in ("num", "stop"):
                j += 1
            if j < len(tags) and fieldish(tags[j]) and not F[tags[j].f].numeric and F[tags[j].f].type not in ("date",):
                rank_group = tags[j]
            break

        def measure_like(k: int) -> bool:
            return 0 <= k < len(tags) and (tags[k].k == "agg" or (fieldish(tags[k]) and F[tags[k].f].numeric))

        # ---- groups ------------------------------------------------------
        for idx, t in enumerate(tags):
            if t.k != "group":
                continue
            direction = t.cands[0].dir
            step = -1 if direction == "prev" else 1
            j = idx + step
            while 0 <= j < len(tags) and tags[j].k == "stop":
                j += step
            if rank_group is not None and measure_like(j):
                t.k = "op"                                  # "by <measure>" orders the ranking
                continue
            if 0 <= j < len(tags) and fieldish(tags[j]):
                # "দেশ ও লিঙ্গ অনুসারে" (run before) / "by division and type" (run after)
                members = run_of(j) if direction == "prev" else [r for r in run_of(j) if r >= j]
                for r in members:
                    if fieldish(tags[r]):
                        spec.groups.append(Group(tags[r].f, tags[r], t))
                        used.add(r)
                t.ok = True
            elif 0 <= j < len(tags) and tags[j].k == "entity" and tags[j].cands[0].ent == main:
                spec.groups.append(Group(E.name_field, tags[j], t))
                t.ok = True
            if not t.ok:
                unk(t)
        if rank_group is not None and rank_group.f not in {g.f for g in spec.groups}:
            spec.groups.insert(0, Group(rank_group.f, rank_group))
            used.add(tags.index(rank_group))
        seen = set()
        spec.groups = [g for g in spec.groups if not (g.f in seen or seen.add(g.f))][:2]

        # ---- filters from values (+ negation) ----------------------------
        for idx, t in enumerate(tags):
            if t.k != "neg":
                continue
            j = idx - 1
            while j >= 0 and tags[j].k in ("value", "conj", "stop", "qual"):
                if tags[j].k == "value":
                    tags[j].neg = True
                j -= 1
            if j == idx - 1:                              # "except China" (negation first)
                k = idx + 1
                while k < len(tags) and tags[k].k in ("value", "conj"):
                    if tags[k].k == "value":
                        tags[k].neg = True
                    k += 1
        by_field: dict[str, list[Tag]] = {}
        for t in tags:
            if t.k == "value":
                by_field.setdefault(t.f, []).append(t)
        for fk, ts in by_field.items():
            for neg in (False, True):
                part = [t for t in ts if t.neg == neg]
                if part:
                    spec.filters.append(Filter(
                        fk, "notin" if neg else "in",
                        list(dict.fromkeys(t.v for t in part)),
                        list(dict.fromkeys(t.label for t in part)), part))

        # ---- numeric comparisons: "৫০ বছরের বেশি বয়সী", "১০ কোটির বেশি বাজেট" ---
        def numeric_idx() -> list[int]:
            return [i for i, t in enumerate(tags) if fieldish(t) and F[t.f].numeric and i not in used]

        def mult_of(raw: str) -> float | None:
            """Multiplier for "কোটি", also inflected ("কোটির", "লাখের")."""
            return next((self.mult[v] for v in self.tok.variants(normalize(raw)) if v in self.mult), None)

        def unit_or_mult(k: int) -> bool:
            if tags[k].k != "unk":
                return False
            vs = self.tok.variants(normalize(tags[k].raw))
            return mult_of(tags[k].raw) is not None or any(v in self.units for v in vs)

        def currency(k: int) -> bool:
            return any(v in self.currency for v in self.tok.variants(normalize(text[tags[k].s:tags[k].e])))

        for idx, t in enumerate(tags):
            if t.k != "cmp":
                continue
            # Bangla order: number before the comparison ("৫০ বছরের বেশি", "১০ কোটির বেশি")
            j, mult, num, money = idx - 1, 1, None, False
            while j >= 0 and (tags[j].k == "stop" or unit_or_mult(j) or (tags[j].k == "unk" and currency(j))):
                money = money or currency(j)
                if tags[j].k == "unk":
                    m = mult_of(tags[j].raw)
                    mult, money = m or mult, money or m is not None
                    tags[j].k = "op"
                j -= 1
            if j >= 0 and tags[j].k == "num":
                num = tags[j]
            else:
                money = False
                # English order: comparison before the number ("older than 50", "budget over 10 crore")
                j = idx + 1
                while j < len(tags) and tags[j].k == "stop":
                    j += 1
                if j < len(tags) and tags[j].k == "num":
                    num, k = tags[j], j + 1
                    while k < len(tags) and (unit_or_mult(k) or (tags[k].k in ("stop", "unk") and currency(k))):
                        m = mult_of(tags[k].raw) if tags[k].k == "unk" else None
                        mult, money = m or mult, money or m is not None or currency(k)
                        if tags[k].k == "unk":
                            tags[k].k = "op"
                        k += 1
            if num is None:
                continue
            cands = sorted(numeric_idx(), key=lambda i: abs(i - idx))
            hint = self.cmp_hints.get(normalize(text[t.s:t.e]))
            if cands and abs(cands[0] - idx) <= 5:
                c_tag = tags[cands[0]]
                field_key = c_tag.f
                used.add(cands[0])
            elif hint in F and F[hint].entity in (main, None):
                c_tag, field_key = None, hint               # "older than 50" implies age
            elif money and E.amount_field:
                c_tag, field_key = None, E.amount_field     # "১০ লাখের বেশি অনুদান": an amount with no field word
            else:
                continue
            op = t.cands[0].op
            val = num.v * mult
            spec.filters.append(Filter(field_key, op, [val], [f"{op} {_bn_num(val)}"], [x for x in (num, t, c_tag) if x]))
            num.k = "value"

        # ---- top N / most -------------------------------------------------
        for idx, t in enumerate(tags):
            if t.k != "top":
                continue
            n = tags[idx + 1] if idx + 1 < len(tags) else None
            p = tags[idx - 1] if idx > 0 else None
            if n and n.k == "num":
                spec.top, n.k = int(n.v), "op"
            elif p and p.k == "num":
                spec.top, p.k = int(p.v), "op"
            else:
                spec.top = 10
        spec.most = any(t.k == "most" for t in tags)

        # ---- measures ----------------------------------------------------
        for idx, t in enumerate(tags):
            if t.k != "agg":
                continue
            fn = t.cands[0].fn
            if fn == "count":
                spec.measures.append(Measure("count", tag=t))
                continue
            cands = sorted(numeric_idx(), key=lambda i: abs(i - idx))
            if cands and abs(cands[0] - idx) <= 4:
                spec.measures.append(Measure(fn, tags[cands[0]].f, t))
                used.add(cands[0])
            elif fn == "sum":
                spec.measures.append(Measure("count", tag=t))   # "মোট এনজিও" = count
            else:
                unk(t)
        # "মোট এনজিও কতটি": two words for the same measure -> one measure
        seen_m: set = set()
        spec.measures = [m for m in spec.measures if not ((m.fn, m.f) in seen_m or seen_m.add((m.fn, m.f)))]

        # ---- time target field ----------------------------------------------
        date_tags = [i for i, t in enumerate(tags) if fieldish(t) and F[t.f].type == "date" and i not in used]
        if times:
            r = times[-1]
            if r.future or r.expiring:
                dt = next((i for i in date_tags if re.search(r"expiry|stay_to|\.end$", tags[i].f)), None)
                tf = tags[dt].f if dt is not None else E.expiry_field
                if dt is None:
                    # "passport expires in …": a field whose expiry is another date field (YAML `expires_as`)
                    via = next((i for i, x in enumerate(tags) if fieldish(x) and F[x.f].expires_as and i not in used), None)
                    if via is not None:
                        tf = F[tags[via].f].expires_as
                        used.add(via)
            elif date_tags:
                dt = min(date_tags, key=lambda i: abs(tags[i].i0 - r.i0))
                tf = tags[dt].f
            else:
                dt, tf = None, E.date_field
            if dt is not None:
                used.add(dt)
            r.f = tf
            spec.time = r
        for g in spec.groups:
            if F[g.f].type == "grain":
                dt = next((i for i in date_tags if i not in used), None)
                g.date_f = spec.time.f if spec.time else (tags[dt].f if dt is not None else E.date_field)
                if dt is not None:
                    used.add(dt)
        if spec.time and spec.time.compare and not spec.groups:
            spec.groups.append(Group("time.year", date_f=spec.time.f, auto=True))

        # ---- explicit columns ------------------------------------------------
        spec.list_intent = any(t.k == "list" for t in tags)
        spec.overview = any(t.k == "overview" for t in tags)
        filtered = {fl.f for fl in spec.filters}
        col_idx = [i for i, t in enumerate(tags)
                   if fieldish(t) and i not in used and F[t.f].type != "grain" and t.f not in filtered]
        explicit = [i for i in col_idx
                    if (len(run_of(i)) > 1 if (tags[i].ref or F[tags[i].f].type == "date") else True)]
        spec.columns = list(dict.fromkeys(tags[i].f for i in explicit))

        if spec.groups and not spec.measures:
            nf = next((c for c in spec.columns if F[c].numeric), None)
            if nf:
                spec.measures.append(Measure("sum", nf))
                spec.columns = [c for c in spec.columns if c != nf]

        # ---- mode ------------------------------------------------------------
        # a bare "summary" (no grouping, measure or list) is the management overview
        if spec.overview and not spec.groups and not spec.measures and not spec.list_intent and not spec.columns:
            spec.mode = "overview"
            return spec
        if spec.groups and spec.list_intent and not spec.measures:
            spec.mode = "glist"
        elif spec.groups:
            spec.mode = "group"
            if not spec.measures:
                spec.measures.append(Measure("sum", E.default_measure) if E.default_measure else Measure("count"))
        elif spec.measures:
            spec.mode = "kpi"
        else:
            spec.mode = "list"

        if spec.mode in ("list", "glist"):
            nf = next((c for c in spec.columns if F[c].numeric), None)
            if spec.top and nf:
                spec.order_by = nf
            only_order = spec.order_by and all(c == spec.order_by for c in spec.columns)
            if spec.columns and not only_order:
                cols = list(spec.columns)
                if E.name_field not in cols:
                    cols.insert(0, E.name_field)
                spec.cols = cols
            else:
                spec.cols = self._asked_columns(spec, E, [tags[i].f for i in col_idx])
            if spec.mode == "glist":
                gf = {g.f for g in spec.groups}
                spec.cols = [c for c in spec.cols if c not in gf]
        return spec

    def _asked_columns(self, spec: ReportSpec, E, mentioned: list[str]) -> list[str]:
        """List columns when the user named no column list: the entity's base columns (name etc.) plus
        only the fields the question mentions (filters, comparisons, time window, ranking field, a lone
        field word such as "পাসপোর্টের মেয়াদ"). A field that cannot be selected without multiplying rows
        (filter_expr) shows its `list_as` twin or is skipped."""
        F = self.sem.fields
        cols = list(E.list_columns)
        asked = [fl.f for fl in spec.filters] + mentioned
        if spec.time and spec.time.f:
            asked.append(spec.time.f)
        if spec.order_by:
            asked.append(spec.order_by)
        for f in asked:
            fd = F.get(f)
            if fd is None or fd.type == "grain":
                continue
            if f not in E.default_columns and fd.filter_expr:
                f = fd.list_as
                if not f:
                    continue
            if f not in cols:
                cols.append(f)
        return cols

    # ------------------------------------------------------------------
    def _lexicon_pass(self, text: str, T) -> list[Tag]:
        lex = self.lex
        tags: list[Tag] = []
        i = 0
        while i < len(T):
            if T[i].used:
                i += 1
                continue
            hit = None
            for L in range(min(MAX_PHRASE, len(T) - i), 0, -1):
                if any(T[k].used for k in range(i, i + L)):
                    continue
                combos = [""]
                for k in range(i, i + L):
                    combos = [f"{c} {v}" if c else v for c in combos for v in T[k].vars][:96]
                c = next((c for c in combos if c in lex.map), None)
                if c:
                    hit = (L, lex.map[c], None)
                    break
            if not hit and ASCII_WORD_RE.match(T[i].n) and len(T[i].n) >= 5:
                fz = next((k for k in lex.ascii_keys if lev1(k, T[i].n)), None)
                if fz:
                    hit = (1, lex.map[fz], fz)
            if hit:
                L, entries, fz = hit
                kinds = {e.k for e in entries}
                k = next(x for x in self.priority if x in kinds)
                tg = Tag(k, i, i + L - 1, T[i].s, T[i + L - 1].e, [e for e in entries if e.k == k], fuzzy=fz)
                for j in range(i, i + L):
                    T[j].used = k
                tags.append(tg)
                i += L
            else:
                t = T[i]
                if is_num(t.n):
                    v = float(t.n)
                    tags.append(Tag("num", i, i, t.s, t.e, v=int(v) if v.is_integer() else v))
                    t.used = "num"
                else:
                    tags.append(Tag("unk", i, i, t.s, t.e, raw=text[t.s:t.e]))
                i += 1
        return tags


def _bn_num(x: float) -> str:
    from .formatting import bn
    return bn(x)
