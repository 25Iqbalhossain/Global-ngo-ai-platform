"""Orchestrates parse -> compile -> execute -> shape a JSON report for the UI.

The report language (`lang`: "bn" | "en") only changes how the result is rendered. Parsing and
SQL do not depend on it, so a Bangla question can produce an English report and vice versa.
"""
from __future__ import annotations

import html
import logging
import statistics
from dataclasses import replace
from datetime import date
from typing import Callable

from .compiler import Compiler, Query
from .dialects import MYSQL, Dialect
from .fallback import Fallback, FallbackAnswer, FallbackError
from .formatting import LANGS, Loc
from .lexicon import Lexicon
from .parser import Measure, Parser, ReportSpec
from .semantic import SemanticLayer
from .text import to_bn_digits

log = logging.getLogger(__name__)
esc = html.escape
ECHO_CLASS = {"entity": "entity", "field": "field", "qual": "field", "value": "value", "group": "group",
              "agg": "agg", "top": "agg", "most": "agg", "cmp": "op", "neg": "op", "time": "time",
              "num": "op", "op": "op", "conj": "stop", "stop": "stop", "list": "stop", "unk": "unk", "overview": "agg"}
# tag kinds that make a request meaningful on their own (see ReportService.understood)
CONTENT_KINDS = frozenset({"entity", "field", "qual", "value", "group", "agg", "top", "most", "overview"})

# Fixed UI phrases per report language. Domain words (entities, fields, values, summaries,
# insights) come from semantic_layer.yaml (label / label_en ...), not from here.
MSG: dict[str, dict[str, str]] = {
    "bn": {
        "mode.list": "তালিকা", "mode.glist": "গ্রুপ করা তালিকা", "mode.group": "গ্রুপ ও পরিমাপ", "mode.kpi": "একক সংখ্যা",
        "mode.overview": "ব্যবস্থাপনা সারসংক্ষেপ", "ov.title": "ব্যবস্থাপনা সারসংক্ষেপ", "ov.all": "সব {e}",
        "ov.period": "সময়", "ov.scope": "বিষয়", "na": "উল্লেখ নেই", "ov.sql": "সারসংক্ষেপ: {x}", "ov.list_and": " ও ",
        "agg.sum": "মোট", "agg.avg": "গড়", "agg.max": "সর্বোচ্চ", "agg.min": "সর্বনিম্ন",
        "count": "{e} সংখ্যা",
        "chip.subject": "বিষয়", "chip.inferred": " (অনুমান)", "chip.except": "বাদে: ", "chip.group": "গ্রুপ",
        "chip.measure": "পরিমাপ", "chip.limit": "সীমা", "chip.top": "শীর্ষ {n}", "chip.columns": "কলাম",
        "chip.mode": "রিপোর্টের ধরন",
        "f.in": "{l}: {v}", "f.notin": "{l}: {v} বাদে", "f.cmp": "{l} {v}", "f.time": "{l}: {v}",
        "title.group": "{g} অনুসারে {m}", "title.glist": "{g} অনুসারে {e}দের তালিকা", "title.list": "{e} তালিকা",
        "title.top": "শীর্ষ {n}: {t}", "and": " ও ", "meta.none": "কোনো শর্ত নেই, সব রেকর্ড",
        "not.title": "প্রশ্নটি বোঝা যায়নি",
        "not.empty": "একটি প্রশ্ন লিখুন, অথবা উপরের উদাহরণগুলোর একটি বেছে নিন।",
        "not.text": "এই লেখার কোনো শব্দ চেনা যায়নি, তাই রিপোর্ট তৈরি করা হয়নি। কী দেখতে চান ({s}) এবং কোন শর্তে "
                    "(জেলা, দেশ, সময় ইত্যাদি) তা লিখুন, অথবা উদাহরণগুলোর একটি চেষ্টা করুন।",
        "sql.main": "মূল প্রশ্ন", "sql.summary": "সারাংশ", "sql.insight": "ইনসাইট: {id}",
        "outlier": "{names} গড়ের চেয়ে ২ স্ট্যান্ডার্ড ডেভিয়েশনের বেশি উপরে।",
        "ai.title": "এআই-তৈরি উত্তর (যাচাই করুন)", "ai.meta": "{src} · {n}টি সারি{t}", "ai.trunc": " (প্রথম অংশ)",
        "ai.rows": "সারি", "ai.chip": "উৎস", "ai.chip.v": "এআই (এলএলএম) · {src}", "ai.sql": "এআই (এলএলএম)",
        "ai.mode": "এআই উত্তর",
        "ai.narr": "নিয়মভিত্তিক পার্সার প্রশ্নটি বোঝেনি, তাই এলএলএম ({src}) SQL লিখেছে এবং তা রিড-অনলি যাচাইয়ের পর চালানো হয়েছে। "
                   "ফলাফলে <b>{n}টি সারি</b>{c}।",
        "ai.fixed": " (ডাটাবেস ত্রুটির পর এলএলএম SQL সংশোধন করেছে)",
        "ai.warn": "এই উত্তর এলএলএম-এর লেখা SQL থেকে, নিয়মভিত্তিক রিপোর্ট থেকে নয়। সংখ্যা ব্যবহারের আগে নিচের SQL দেখে নিন।",
        "ai.failed": " এআই দিয়েও উত্তর পাওয়া যায়নি: {e}।",
        "ai.offer": " এলএলএম চালু আছে: Enter চাপুন বা \"এআই দিয়ে চেষ্টা করুন\" বোতাম ব্যবহার করুন।",
    },
    "en": {
        "mode.list": "List", "mode.glist": "Grouped list", "mode.group": "Group & measure", "mode.kpi": "Single number",
        "mode.overview": "Management summary", "ov.title": "Management summary", "ov.all": "All {e}",
        "ov.period": "Period", "ov.scope": "Scope", "na": "Not recorded", "ov.sql": "Summary: {x}", "ov.list_and": " and ",
        "agg.sum": "Total", "agg.avg": "Average", "agg.max": "Maximum", "agg.min": "Minimum",
        "count": "Number of {e}",
        "chip.subject": "Subject", "chip.inferred": " (inferred)", "chip.except": "except: ", "chip.group": "Group by",
        "chip.measure": "Measure", "chip.limit": "Limit", "chip.top": "Top {n}", "chip.columns": "Columns",
        "chip.mode": "Report type",
        "f.in": "{l}: {v}", "f.notin": "{l}: except {v}", "f.cmp": "{l} {v}", "f.time": "{l}: {v}",
        "title.group": "{m} by {g}", "title.glist": "List of {e} by {g}", "title.list": "List of {e}",
        "title.top": "Top {n}: {t}", "and": " and ", "meta.none": "No conditions, all records",
        "not.title": "Could not understand the question",
        "not.empty": "Type a question, or pick one of the examples above.",
        "not.text": "None of the words in this text were recognised, so no report was built. Say what you want "
                    "to see ({s}) and under which conditions (district, country, time, ...), or try one of the examples.",
        "sql.main": "Main query", "sql.summary": "Summary", "sql.insight": "Insight: {id}",
        "outlier": "{names}: more than 2 standard deviations above the mean.",
        "ai.title": "AI-generated answer (verify)", "ai.meta": "{src} · {n} rows{t}", "ai.trunc": " (first part)",
        "ai.rows": "Rows", "ai.chip": "Source", "ai.chip.v": "AI (LLM) · {src}", "ai.sql": "AI (LLM)",
        "ai.mode": "AI answer",
        "ai.narr": "The rule-based parser did not understand this question, so an LLM ({src}) wrote the SQL, which ran "
                   "after the read-only check. The result has <b>{n} rows</b>{c}.",
        "ai.fixed": " (the LLM corrected its SQL after a database error)",
        "ai.warn": "This answer comes from LLM-written SQL, not from the rule-based report. Check the SQL below before using the numbers.",
        "ai.failed": " The AI fallback could not answer either: {e}.",
        "ai.offer": " The LLM is enabled: press Enter or use the \"Try with AI\" button.",
    },
}


def _js_index(text: str, i: int) -> int:
    """Python code-point offset -> JavaScript UTF-16 offset."""
    return len(text[:i].encode("utf-16-le")) // 2


class ReportService:
    def __init__(self, sem: SemanticLayer, lex: Lexicon, run: Callable[[str, dict], list[tuple]], exec_dialect: Dialect,
                 fallback: Fallback | None = None):
        self.sem, self.lex = sem, lex
        self.parser = Parser(sem, lex)
        self.compiler = Compiler(sem)
        self.run = run
        self.d = exec_dialect
        self.fallback = fallback      # optional "System 2" (LLM); see decide() and app/llm/system2.py

    def loc(self, lang: str = "bn") -> Loc:
        if lang not in LANGS:
            raise ValueError(f"unsupported report language {lang!r}")
        return Loc(lang, self.lex.labels, self.lex.labels_en, self.sem.lang.get("month_names_en") or [])

    @staticmethod
    def t(L: Loc, key: str, **kw) -> str:
        s = MSG[L.lang][key]
        return s.format(**kw) if kw else s

    # ------------------------------------------------------------------
    def parse_only(self, text: str, lang: str = "bn") -> dict:
        L = self.loc(lang)
        spec = self.parser.parse(text)
        return {"text": text, "lang": lang, "spec": self.spec_json(spec, L), "echo": self.echo(text, spec),
                "chips": self.chips(text, spec, L)}

    def build(self, text: str, max_rows: int = 500, lang: str = "bn", use_llm: bool = False) -> dict:
        L = self.loc(lang)
        spec = self.parser.parse(text)
        sem, C = self.sem, self.compiler
        E = sem.entities[spec.main]
        sqls: list[tuple[str, Query, Query]] = []

        def q(label: str, kind: str, **kw) -> list[tuple]:
            qe = C.compile(spec, kind, self.d, max_rows=max_rows, **kw)
            qm = qe if self.d.name == "mysql" else C.compile(spec, kind, MYSQL, max_rows=max_rows, **kw)
            sqls.append((label, qm, qe))
            return self.run(qe.sql, qe.params)

        out = {"text": text, "lang": lang, "spec": self.spec_json(spec, L), "echo": self.echo(text, spec),
               "chips": self.chips(text, spec, L)}
        out["notice"] = None
        out["engine"], out["llm_available"] = "rules", self.fallback is not None
        if not self.understood(spec):
            # Nothing in the text maps to the semantic layer: say so instead of
            # silently running the inferred subject's unfiltered list ...
            notice = self.not_understood_notice(text, L)
            if self.decide(text, spec, use_llm) == "llm":
                # ... unless System 2 is enabled and the caller allowed it for this request.
                try:
                    return self.fallback_report(out, self.fallback.answer(text), L)
                except FallbackError as exc:
                    log.info("fallback could not answer %r: %s", text, exc)
                    notice += self.t(L, "ai.failed", e=str(exc))
            elif self.fallback is not None and text.strip():
                notice += self.t(L, "ai.offer")
            out.update(chips=[], title=self.t(L, "not.title"), meta="", kpis=[], narrative="", insights=[],
                       body={"type": "none"}, error=None, notice=notice,
                       sql={"executed_dialect": self.d.name, "mysql": [], "executed": []})
            return out
        if spec.mode == "overview":
            return self.overview(text, spec, out, L, max_rows)
        title, meta = self.title(spec, L)
        out["title"], out["meta"] = title, meta
        try:
            rows = q(self.t(L, "sql.main"), spec.mode)
            srow = (q(self.t(L, "sql.summary"), "summary") or [[None] * len(E.summary)])[0]
            out["kpis"] = self.kpis(spec, srow, rows, L)
            out["narrative"] = self.narrative(spec, srow, rows, L)
            out["insights"] = self.insights(spec, rows, q, L)
            out["body"] = self.body(spec, rows, L)
            out["error"] = None
        except Exception as exc:  # surface DB errors to the UI instead of a 500
            log.exception("report failed for %r", text)
            out.update(kpis=[], narrative="", insights=[], body={"type": "none"}, error=str(exc))
        out["sql"] = {
            "executed_dialect": self.d.name,
            "mysql": [{"label": l, "sql": m.inline()} for l, m, _ in sqls],
            "executed": [{"label": l, "sql": e.inline()} for l, _, e in sqls],
        }
        return out

    # -- management overview ("সারসংক্ষেপ" / "summary") ------------------------------
    def overview(self, text: str, spec: ReportSpec, out: dict, L: Loc, max_rows: int = 500) -> dict:
        """One page across entities: KPI tiles (summary items marked `overview:`), a narrative per
        entity, every entity's insights, and the YAML `overview.sections` (ordinary questions answered
        by this engine). The user's filters/time are appended to every section question as text, so each
        section is exactly the report its "details" button opens."""
        sqls: list[tuple[str, Query, Query]] = []

        def runner(sp: ReportSpec):
            def q(label: str, kind: str, **kw) -> list[tuple]:
                qe = self.compiler.compile(sp, kind, self.d, max_rows=max_rows, **kw)
                qm = qe if self.d.name == "mysql" else self.compiler.compile(sp, kind, MYSQL, max_rows=max_rows, **kw)
                sqls.append((label, qm, qe))
                return self.run(qe.sql, qe.params)
            return q

        scope = self.overview_scope(spec)
        extra = self.filter_phrase(text, spec)
        ents = [self.sem.entities[k] for k in scope]
        kpis, narr, insights, sections = [], [], [], []
        error = None
        try:
            for E in ents:
                es = self.parser.parse(f"{E.synonyms[0]} {extra}".strip())
                q = runner(es)
                srow = (q(self.t(L, "ov.sql", x=L.plural(E)), "summary") or [[None] * len(E.summary)])[0]
                for i, sm in enumerate(E.summary):
                    ov = sm.get("overview")
                    if ov:
                        v = srow[i]
                        kpis.append({"label": ov["label_en"] if L.en else ov["label"],
                                     "value": L.money(v) if sm.get("type") == "money" else L.num(v, 0), "unit": "", "hero": False})
                narr.append(self.narrative(es, srow, [], L, with_pre=False))
                insights += self.insights(es, [], q, L)
            for sec in self.sem.overview.get("sections", []):
                if sec["entity"] not in scope:
                    continue
                question = f"{sec['q']} {extra}".strip()
                ss = self.parser.parse(question)
                rows = runner(ss)(sec["title_en"] if L.en else sec["title"], ss.mode)
                cap = int(sec.get("rows", 10))
                grain = bool(ss.groups) and self.sem.fields[ss.groups[0].f].type == "grain"
                if len(ss.groups) != 1:
                    shown = rows                                 # pivot: body() limits its own columns
                else:
                    shown = rows[-cap:] if grain else rows[:cap]  # trends: most recent periods
                sub, meta = self.title(ss, L)
                sections.append({"title": sec["title_en"] if L.en else sec["title"], "subtitle": sub, "meta": meta,
                                 "question": question, "body": self.body(ss, shown, L), "more": len(rows) - len(shown)})
        except Exception as exc:  # surface DB errors to the UI instead of a 500
            log.exception("overview failed for %r", text)
            error = str(exc)

        names = [L.plural(E) for E in ents]
        plurals = names[0] if len(names) == 1 else ", ".join(names[:-1]) + self.t(L, "ov.list_and") + names[-1]
        parts = self.describe_filters(replace(spec, time=None), L)
        if spec.time:
            parts.append(f"{self.t(L, 'ov.period')}: {self.time_label(spec, L)}")
        chips = [{"kind": "entity", "label": self.t(L, "ov.scope"), "value": plurals, "spans": []}]
        chips += [c for c in self.chips(text, spec, L) if c["kind"] == "value"]
        if spec.time:
            chips.append({"kind": "time", "label": self.t(L, "ov.period"), "value": self.time_label(spec, L),
                          "spans": [] if spec.time.implicit else [[_js_index(text, spec.time.s), _js_index(text, spec.time.e)]]})
        chips.append({"kind": "field", "label": self.t(L, "chip.mode"), "value": self.t(L, "mode.overview"), "spans": []})
        out.update(
            chips=chips, title=self.t(L, "ov.title"),
            meta=" · ".join(parts) if parts else self.t(L, "ov.all", e=plurals),
            kpis=kpis if not error else [], narrative=" ".join(narr) if not error else "",
            insights=insights if not error else [],
            body={"type": "overview", "sections": sections} if not error else {"type": "none"}, error=error,
            sql={"executed_dialect": self.d.name,
                 "mysql": [{"label": l, "sql": m.inline()} for l, m, _ in sqls],
                 "executed": [{"label": l, "sql": e.inline()} for l, _, e in sqls]},
        )
        return out

    def overview_scope(self, spec: ReportSpec) -> list[str]:
        """Entities the overview covers: the ones named in the question ("এনজিও সারসংক্ষেপ"), else all."""
        named = [t.cands[0].ent for t in spec.tags if t.k == "entity" and not t.ref]
        named = list(dict.fromkeys(named))
        return named or list(self.sem.entities)

    @staticmethod
    def filter_phrase(text: str, spec: ReportSpec) -> str:
        """The user's own filter and time words, as text ("ঢাকা জেলার", "চীন ও ভারত বাদে", "২০২৫ সালে"),
        to append to each overview question. Re-parsing keeps everything on the normal, bound-parameter path."""
        keep = [(t.s, t.e) for t in spec.tags if (t.k == "value" and t.f) or t.k in ("qual", "neg")]
        keep += [(r.s, r.e) for r in spec.times if r.e > r.s]
        for t in spec.tags:                      # "চীন ও ভারত": keep a conjunction between kept words
            if t.k == "conj" and any(e <= t.s for _, e in keep) and any(s0 >= t.e for s0, _ in keep):
                keep.append((t.s, t.e))
        return " ".join(text[s0:e] for s0, e in sorted(set(keep)))

    # -- System 1 / System 2 decision -------------------------------------------
    def decide(self, text: str, spec: ReportSpec, use_llm: bool) -> str:
        """"rules" (System 1: fast, deterministic) unless all of these hold, then "llm" (System 2):
        a fallback is configured (LLM_ENABLED), the caller allowed it on this request (Enter / button,
        never while typing), the text is not empty, and System 1 recognised nothing in it."""
        if self.fallback is None or not use_llm or not text.strip() or self.understood(spec):
            return "rules"
        return "llm"

    def fallback_report(self, out: dict, ans: FallbackAnswer, L: Loc) -> dict:
        """Shape a System 2 answer like a list report. Values are shown as returned (no YAML labels)."""
        n = len(ans.rows)
        src = ans.source
        numeric = [bool(ans.rows) and all(isinstance(r[i], (int, float)) or r[i] is None for r in ans.rows)
                   for i in range(len(ans.columns))]
        out.update(
            engine="llm",
            chips=[{"kind": "agg", "label": self.t(L, "ai.chip"), "value": self.t(L, "ai.chip.v", src=src), "spans": []},
                   {"kind": "field", "label": self.t(L, "chip.mode"), "value": self.t(L, "ai.mode"), "spans": []}],
            title=self.t(L, "ai.title"),
            meta=self.t(L, "ai.meta", src=src, n=L.num(n, 0), t=self.t(L, "ai.trunc") if ans.truncated else ""),
            kpis=[{"label": self.t(L, "ai.rows"), "value": L.num(n, 0), "unit": "", "hero": True}],
            narrative=self.t(L, "ai.narr", src=esc(src), n=L.num(n, 0), c=self.t(L, "ai.fixed") if ans.corrected else ""),
            insights=[{"severity": "warn", "html": esc(self.t(L, "ai.warn")), "add": None}],
            body={"type": "list", "columns": [{"label": c, "numeric": numeric[i]} for i, c in enumerate(ans.columns)],
                  "rows": [[self._cell(v, L) for v in r] for r in ans.rows], "total": n},
            error=None, notice=None,
            sql={"executed_dialect": self.d.name,
                 "mysql": [{"label": self.t(L, "ai.sql"), "sql": ans.sql}] if self.d.name == "mysql" else [],
                 "executed": [{"label": self.t(L, "ai.sql"), "sql": ans.sql}]},
        )
        return out

    @staticmethod
    def _cell(v: object, L: Loc) -> str:
        if v is None or v == "":
            return "–"
        if isinstance(v, bool):
            return str(v)
        if isinstance(v, int):
            return str(v) if L.en else to_bn_digits(v)
        if isinstance(v, float):
            return L.num(v, 2)
        if hasattr(v, "isoformat"):
            return L.date(v.isoformat())
        return str(v)

    # ------------------------------------------------------------------
    @staticmethod
    def understood(spec: ReportSpec) -> bool:
        """True when at least one token carries meaning (entity, field, value, group, measure, top
        or a time range). Function words, conjunctions, "তালিকা" or a bare comparison alone don't."""
        return bool(spec.times) or any(t.k in CONTENT_KINDS for t in spec.tags)

    def not_understood_notice(self, text: str, L: Loc | None = None) -> str:
        L = L or self.loc()
        if not text.strip():
            return self.t(L, "not.empty")
        subjects = ", ".join(L.entity(E) for E in self.sem.entities.values())
        return self.t(L, "not.text", s=subjects)

    def measure_label(self, m: Measure, main: str, L: Loc) -> str:
        if m.fn == "count":
            return self.t(L, "count", e=L.plural(self.sem.entities[main]))
        fl = L.field(self.sem.fields[m.f])
        if L.en and fl[1:2].islower():   # "Total budget", not "Total Budget"; keeps "NGO ..." as is
            fl = fl[0].lower() + fl[1:]
        return f"{self.t(L, 'agg.' + m.fn)} {fl}"

    def spec_json(self, spec: ReportSpec, L: Loc | None = None) -> dict:
        L = L or self.loc()
        return {
            "subject": spec.main, "subject_inferred": spec.subject_inferred, "mode": spec.mode,
            "filters": [{"field": f.f, "op": f.op, "values": f.vals, "labels": self.filter_labels(f, L)} for f in spec.filters],
            "groups": [{"field": g.f, "date_field": g.date_f} for g in spec.groups],
            "measures": [{"fn": m.fn, "field": m.f, "label": self.measure_label(m, spec.main, L)} for m in spec.measures],
            "time": ({"field": spec.time.f, "from": spec.time.frm, "to": spec.time.to, "label": self.time_label(spec, L)} if spec.time else None),
            "columns": spec.cols if spec.mode in ("list", "glist") else [],
            "top": spec.top, "order_by": spec.order_by,
            "unknown_words": [t.raw for t in spec.tags if t.k == "unk"],
        }

    def echo(self, text: str, spec: ReportSpec) -> list[dict]:
        items = [(t.s, t.e, t.k) for t in spec.tags] + [(r.s, r.e, "time") for r in spec.times if r.e > r.s]
        items.sort()
        out, last, seen = [], -1, set()
        for s, e, k in items:
            if s < last or (s, e) in seen or e <= s:
                continue
            seen.add((s, e))
            out.append({"start": _js_index(text, s), "end": _js_index(text, e), "kind": ECHO_CLASS.get(k, "stop"), "text": text[s:e]})
            last = e
        return out

    # -- labels in the report language -----------------------------------
    def filter_labels(self, fl, L: Loc) -> list[str]:
        if fl.op in (">", "<"):
            return [f"{fl.op} {L.num(fl.vals[0])}"]
        if not L.en:
            return [str(x) for x in fl.labels]
        F = self.sem.fields[fl.f]
        return list(dict.fromkeys(L.value(F, v) for v in fl.vals))

    @staticmethod
    def time_label(spec: ReportSpec, L: Loc) -> str:
        r = spec.time
        return (r.label_en or r.label) if L.en else r.label

    def chips(self, text: str, spec: ReportSpec, L: Loc | None = None) -> list[dict]:
        L = L or self.loc()
        F, E, t = self.sem.fields, self.sem.entities[spec.main], self.t
        span = lambda ts: [[_js_index(text, x.s), _js_index(text, x.e)] for x in ts if x is not None]
        ch = [{"kind": "entity", "label": t(L, "chip.subject"),
               "value": L.entity(E) + (t(L, "chip.inferred") if spec.subject_inferred else ""), "spans": []}]
        for fl in spec.filters:
            labels = self.filter_labels(fl, L)
            v = (t(L, "chip.except") if fl.op == "notin" else "") + (" / " if fl.op == "in" else ", ").join(labels)
            ch.append({"kind": "value", "label": L.field(F[fl.f]), "value": v, "spans": span(fl.tags)})
        if spec.time:
            ch.append({"kind": "time", "label": L.field(F[spec.time.f]), "value": self.time_label(spec, L),
                       "spans": [] if spec.time.implicit else [[_js_index(text, spec.time.s), _js_index(text, spec.time.e)]]})
        for g in spec.groups:
            ch.append({"kind": "group", "label": t(L, "chip.group"), "value": L.field(F[g.f]), "spans": span([g.tag, g.via])})
        if spec.mode not in ("list", "glist"):
            for m in spec.measures:
                ch.append({"kind": "agg", "label": t(L, "chip.measure"), "value": self.measure_label(m, spec.main, L), "spans": span([m.tag])})
        if spec.top:
            ch.append({"kind": "agg", "label": t(L, "chip.limit"), "value": t(L, "chip.top", n=L.num(spec.top)), "spans": []})
        if spec.columns and spec.mode in ("list", "glist"):
            ch.append({"kind": "field", "label": t(L, "chip.columns"), "value": ", ".join(L.field(F[c]) for c in spec.columns), "spans": []})
        ch.append({"kind": "field", "label": t(L, "chip.mode"), "value": t(L, "mode." + spec.mode), "spans": []})
        return ch

    def describe_filters(self, spec: ReportSpec, L: Loc | None = None) -> list[str]:
        L = L or self.loc()
        F, parts = self.sem.fields, []
        for fl in spec.filters:
            lab, vals = L.field(F[fl.f]), self.filter_labels(fl, L)
            if fl.op == "in":
                parts.append(self.t(L, "f.in", l=lab, v=" / ".join(vals)))
            elif fl.op == "notin":
                parts.append(self.t(L, "f.notin", l=lab, v=", ".join(vals)))
            else:
                parts.append(self.t(L, "f.cmp", l=lab, v=vals[0]))
        if spec.time:
            parts.append(self.t(L, "f.time", l=L.field(F[spec.time.f]), v=self.time_label(spec, L)))
        return parts

    def title(self, spec: ReportSpec, L: Loc | None = None) -> tuple[str, str]:
        L = L or self.loc()
        E, F = self.sem.entities[spec.main], self.sem.fields
        measures = ", ".join(self.measure_label(m, spec.main, L) for m in spec.measures)
        if spec.mode in ("group", "glist"):
            g = self.t(L, "and").join(L.field(F[x.f]) for x in spec.groups)
            if spec.mode == "glist":
                t = self.t(L, "title.glist", g=g, e=L.plural(E))
            else:
                t = self.t(L, "title.group", g=g, m=measures)
        elif spec.mode == "kpi":
            t = measures
        else:
            t = self.t(L, "title.list", e=L.plural(E))
        if spec.top and spec.mode != "kpi":
            t = self.t(L, "title.top", n=L.num(spec.top), t=t)
        f = self.describe_filters(spec, L)
        return t, (" · ".join(f) if f else self.t(L, "meta.none"))

    # ------------------------------------------------------------------
    def kpis(self, spec: ReportSpec, srow, rows, L: Loc | None = None) -> list[dict]:
        L = L or self.loc()
        E, F = self.sem.entities[spec.main], self.sem.fields
        out = []
        if spec.mode == "kpi":
            for i, m in enumerate(spec.measures):
                v = rows[0][i] if rows else 0
                ft = F[m.f].type if m.f else None
                out.append({"label": self.measure_label(m, spec.main, L), "value": L.measure(m.fn, ft, v),
                            "unit": L.unit(E) if m.fn == "count" else "", "hero": True})
        for i, s in enumerate(E.summary):
            v = srow[i]
            out.append({"label": L.summary(s), "value": L.money(v) if s.get("type") == "money" else L.num(v, 0), "unit": "", "hero": False})
        return out

    def _total(self, spec: ReportSpec, srow) -> float:
        E = self.sem.entities[spec.main]
        idx = next((i for i, s in enumerate(E.summary) if s.get("total")), 0)
        return srow[idx] or 0

    def narrative(self, spec: ReportSpec, srow, rows, L: Loc | None = None, with_pre: bool = True) -> str:
        """Returns limited HTML (<b> only); every dynamic value is escaped.

        Templates index `srow` by the order of entities.<x>.summary in semantic_layer.yaml. Every entity
        needs its own branch here (the last `else` is the project template)."""
        L = L or self.loc()
        E, F = self.sem.entities[spec.main], self.sem.fields
        n = lambda v: L.num(v, 0)
        pl = lambda v, one, many: one if v == 1 else many    # English singular/plural
        f = self.describe_filters(spec, L) if with_pre else []
        if L.en:
            pre = f"Filters ({esc('; '.join(f))}): " if f else ""
        else:
            pre = f"{esc(', '.join(f))} শর্তে " if f else ""
        if not self._total(spec, srow):
            if L.en:
                return f"{pre}{'n' if pre else 'N'}o {esc(L.plural(E))} found. Try relaxing the conditions."
            return f"{pre}কোনো {E.label} পাওয়া যায়নি। শর্ত কিছুটা শিথিল করে দেখুন।"
        s = srow
        if spec.main == "expert":
            if L.en:
                txt = (f"{pre}<b>{n(s[5])} {pl(s[5], 'foreign expert', 'foreign experts')}</b> found, in "
                       f"{n(s[1])} {pl(s[1], 'project', 'projects')} of {n(s[0])} {pl(s[0], 'NGO', 'NGOs')}, "
                       f"from {n(s[2])} {pl(s[2], 'country', 'countries')} (male {n(s[3])}, female {n(s[4])}).")
            else:
                txt = f"{pre}মোট <b>{n(s[5])} জন</b> বিদেশী বিশেষজ্ঞ পাওয়া গেছে, {n(s[0])}টি এনজিওর {n(s[1])}টি প্রকল্পে, {n(s[2])}টি দেশ থেকে (পুরুষ {n(s[3])}, নারী {n(s[4])})।"
        elif spec.main == "ngo":
            partial = (s[5] or 0) < (s[0] or 0)   # s[5] = NGOs whose head gender is recorded
            # s[6] = applications in process, s[7] = registered but no reg_end_date; mention only when present
            if L.en:
                cov = f" (head's gender recorded for {n(s[5])})" if partial else ""
                rest = [f"{w} {n(v)}" for w, v in (("in process", s[6]), ("expiry unknown", s[7]), ("cancelled", s[8])) if v]
                rest_txt = ", " + ", ".join(rest) if rest else ""
                txt = (f"{pre}<b>{n(s[0])} {pl(s[0], 'NGO', 'NGOs')}</b> in total: {n(s[1])} active, {n(s[2])} expired{rest_txt}. "
                       f"Foreign NGOs: {n(s[3])}; women-led: {n(s[4])}{cov}.")
            else:
                cov = f" (প্রধানের লিঙ্গ উল্লেখ আছে {n(s[5])}টিতে)" if partial else ""
                rest = [f"{w} {n(v)}টি" for w, v in (("প্রক্রিয়াধীন", s[6]), ("মেয়াদ অজানা", s[7]), ("নিবন্ধন বাতিল", s[8])) if v]
                rest_txt = ", " + ", ".join(rest) if rest else ""
                txt = (f"{pre}মোট <b>{n(s[0])}টি</b> এনজিও; এর মধ্যে সক্রিয় {n(s[1])}টি, মেয়াদোত্তীর্ণ {n(s[2])}টি{rest_txt}। "
                       f"বিদেশি এনজিও {n(s[3])}টি, নারী নেতৃত্বাধীন {n(s[4])}টি{cov}।")
        elif spec.main == "parea":
            # s: 0 projects, 1 NGOs, 2 area allocation, 3 beneficiaries (as reported), 4 districts, 5 upazilas, 6 with a split
            if L.en:
                txt = (f"{pre}<b>{n(s[0])} approved FD-6 {pl(s[0], 'project', 'projects')}</b> of {n(s[1])} "
                       f"{pl(s[1], 'NGO', 'NGOs')} work in {n(s[4])} {pl(s[4], 'district', 'districts')} and {n(s[5])} "
                       f"{pl(s[5], 'upazila', 'upazilas')}; area allocation {L.money(s[2])}, beneficiaries as reported {n(s[3])} "
                       f"(men / women / children split given for {n(s[6])}). Only projects with area data are counted.")
            else:
                txt = (f"{pre}{n(s[1])}টি এনজিওর <b>{n(s[0])}টি</b> অনুমোদিত এফডি-৬ প্রকল্প {n(s[4])}টি জেলা ও {n(s[5])}টি উপজেলায় কাজ করছে; "
                       f"এলাকায় মোট বরাদ্দ {L.money(s[2])}, উপকারভোগী (তথ্য অনুযায়ী) {n(s[3])} জন (নারী/পুরুষ/শিশু বিভাজন আছে {n(s[6])}টিতে)। "
                       f"শুধু এলাকার তথ্য থাকা প্রকল্প গোনা হয়েছে।")
        elif spec.main == "renewal":
            # s: 0 expired, 1 expiring in 90 days, 2 urgent (30 days), 3 records, 4 with renewal application, 5 expired without one
            if L.en:
                txt = (f"{pre}Of <b>{n(s[3])} registered {pl(s[3], 'NGO', 'NGOs')}</b> with a registration end date, "
                       f"<b>{n(s[0])}</b> {pl(s[0], 'has', 'have')} expired and {n(s[1])} expire within 90 days "
                       f"({n(s[2])} within 30 days, urgent). Renewal applications in the system: {n(s[4])}; "
                       f"expired with no application: {n(s[5])}.")
            else:
                txt = (f"{pre}নিবন্ধনের মেয়াদ উল্লেখ থাকা <b>{n(s[3])}টি</b> নিবন্ধিত এনজিওর মধ্যে <b>{n(s[0])}টির</b> মেয়াদ উত্তীর্ণ, "
                       f"{n(s[1])}টির মেয়াদ আগামী ৯০ দিনে শেষ হবে (জরুরি, ৩০ দিনে: {n(s[2])}টি)। সিস্টেমে নবায়ন আবেদন আছে {n(s[4])}টির; "
                       f"মেয়াদোত্তীর্ণ কিন্তু আবেদন নেই {n(s[5])}টি।")
        elif spec.main == "spend":
            # s: 0 projects/activities, 1 NGOs, 2 amount, 3 sectors, 4 multiple sectors, 5 sector not recorded
            if L.en:
                txt = (f"{pre}<b>{L.money(s[2])}</b> of approved / proposed expenditure in <b>{n(s[3])} "
                       f"{pl(s[3], 'sector', 'sectors')}</b>, across {n(s[0])} approved {pl(s[0], 'project or activity', 'projects and activities')} "
                       f"(FD-6 projects, FD-7 relief, FC-1 donations) of {n(s[1])} {pl(s[1], 'NGO', 'NGOs')}. "
                       f"Figures are budgets, not audited spending.")
            else:
                txt = (f"{pre}{n(s[1])}টি এনজিওর {n(s[0])}টি অনুমোদিত প্রকল্প/কার্যক্রমে (এফডি-৬ প্রকল্প, এফডি-৭ ত্রাণ, এফসি-১ অনুদান) "
                       f"<b>{n(s[3])}টি খাতে</b> মোট অনুমোদিত/প্রস্তাবিত ব্যয় <b>{L.money(s[2])}</b>। হিসাবটি বাজেট অনুযায়ী, নিরীক্ষিত প্রকৃত ব্যয় নয়।")
        elif spec.main == "fd2":
            # s: 0 FD-2 requests, 1 NGOs, 2 amount requested, 3 projects/activities, 4 with release date
            if L.en:
                txt = (f"{pre}<b>{n(s[0])} FD-2 fund-release {pl(s[0], 'request', 'requests')}</b> from {n(s[1])} "
                       f"{pl(s[1], 'NGO', 'NGOs')} for {n(s[3])} {pl(s[3], 'project or activity', 'projects and activities')}, "
                       f"total requested {L.money(s[2])} (exact duplicates removed). Release date recorded for {n(s[4])}.")
            else:
                txt = (f"{pre}{n(s[1])}টি এনজিওর {n(s[3])}টি প্রকল্প/কার্যক্রমের <b>{n(s[0])}টি</b> এফডি-২ অর্থছাড়ের আবেদন, "
                       f"মোট প্রস্তাবিত অর্থছাড় {L.money(s[2])} (হুবহু একই আবেদন একবার গোনা হয়েছে)। অর্থছাড়ের তারিখ আছে {n(s[4])}টিতে।")
        elif spec.main == "donation":
            # s: 0 applications, 1 NGOs, 2 amount, 3 beneficiaries (as reported), 4 donor countries, 5 ongoing
            if L.en:
                txt = (f"{pre}<b>{n(s[0])} FC-1 one-time {pl(s[0], 'donation', 'donations')}</b> to {n(s[1])} "
                       f"{pl(s[1], 'NGO', 'NGOs')}, total {L.money(s[2])}, from donors in {n(s[4])} "
                       f"{pl(s[4], 'country', 'countries')} (where recorded); beneficiaries as reported {n(s[3])}. "
                       f"Projects still running: {n(s[5])}.")
            else:
                txt = (f"{pre}{n(s[1])}টি এনজিওর <b>{n(s[0])}টি</b> এককালীন বৈদেশিক অনুদান (এফসি-১), মোট {L.money(s[2])}; "
                       f"দাতা {n(s[4])}টি দেশের (যেখানে উল্লেখ আছে), উপকারভোগী (তথ্য অনুযায়ী) {n(s[3])} জন। চলমান প্রকল্প {n(s[5])}টি।")
        elif spec.main == "relief":
            # s: 0 projects, 1 NGOs, 2 allocation, 3 beneficiaries (as reported), 4 districts, 5 ongoing
            if L.en:
                txt = (f"{pre}<b>{n(s[0])} approved FD-7 relief {pl(s[0], 'project', 'projects')}</b> of {n(s[1])} "
                       f"{pl(s[1], 'NGO', 'NGOs')} in {n(s[4])} {pl(s[4], 'district', 'districts')}, allocation "
                       f"{L.money(s[2])}, beneficiaries as reported {n(s[3])}. Currently ongoing: {n(s[5])}.")
            else:
                txt = (f"{pre}{n(s[1])}টি এনজিওর <b>{n(s[0])}টি</b> অনুমোদিত এফডি-৭ ত্রাণ প্রকল্প, {n(s[4])}টি জেলায়; "
                       f"মোট বরাদ্দ {L.money(s[2])}, উপকারভোগী (তথ্য অনুযায়ী) {n(s[3])} জন। বর্তমানে চলমান {n(s[5])}টি।")
        else:
            if L.en:
                txt = (f"{pre}<b>{n(s[0])} {pl(s[0], 'project', 'projects')}</b> of {n(s[1])} {pl(s[1], 'NGO', 'NGOs')}, "
                       f"total budget {L.money(s[2])}, beneficiaries {n(s[3])}. Currently ongoing: {n(s[4])}.")
            else:
                txt = f"{pre}{n(s[1])}টি এনজিওর <b>{n(s[0])}টি</b> প্রকল্প, মোট বাজেট {L.money(s[2])}, উপকারভোগী {n(s[3])} জন। বর্তমানে চলমান {n(s[4])}টি।"

        if spec.mode == "group" and rows:
            g, m = spec.groups[0], spec.measures[0]
            gf = F[g.f]
            ft = F[m.f].type if m.f else None
            fmt = lambda v: L.measure(m.fn, ft, v)
            lab = lambda v: esc(self.group_label(gf, v, L))
            ml = esc(self.measure_label(m, spec.main, L))
            ng = len(spec.groups)
            vals = [float(r[ng] or 0) for r in rows]
            tot = sum(vals)
            if gf.type == "grain" and len(rows) > 1:
                last, prev = vals[-1], vals[-2]
                peak = max(range(len(rows)), key=lambda i: vals[i])
                ch = (last - prev) / prev * 100 if prev else 0
                cur = str(rows[-1][0]).startswith(str(date.today().year))
                if L.en:
                    txt += (f" {ml} went from {fmt(prev)} in {lab(rows[-2][0])} to {fmt(last)} in {lab(rows[-1][0])}, "
                            f"{'up' if ch >= 0 else 'down'} {L.num(abs(ch))}%{' (current period still incomplete)' if cur else ''}. "
                            f"The peak was {lab(rows[peak][0])} ({fmt(vals[peak])}).")
                else:
                    txt += (f" {lab(rows[-2][0])} থেকে {lab(rows[-1][0])}-এ {ml} {fmt(prev)} থেকে {fmt(last)}, "
                            f"অর্থাৎ {L.num(abs(ch))}% {'বেড়েছে' if ch >= 0 else 'কমেছে'}{' (চলতি সময়কাল এখনো অসম্পূর্ণ)' if cur else ''}। "
                            f"সর্বোচ্চ ছিল {lab(rows[peak][0])}-এ ({fmt(vals[peak])})।")
            elif gf.type != "grain" and ng == 1 and m.fn != "avg" and tot:
                # "Not recorded" is missing data, not a competitor: rank only real values, state its share apart
                known = [(r, v) for r, v in zip(rows, vals) if r[0] not in (None, "")]
                unknown = tot - sum(v for _, v in known)
                if known:
                    (top_row, top_v), top3 = known[0], sum(v for _, v in known[:3])
                    p1, p3, pu = top_v / tot * 100, top3 / tot * 100, unknown / tot * 100
                    if L.en:
                        txt += f" By {esc(L.field(gf))}, <b>{lab(top_row[0])}</b> leads ({fmt(top_v)}, {L.num(p1)}% of the total)."
                        if len(known) > 3:
                            txt += f" The top 3 together make up {L.num(p3)}%{', so it is fairly concentrated' if p3 > 60 else ''}."
                        if pu >= 1:
                            txt += f" {L.num(pu)}% has no recorded {esc(' '.join(w if w.isupper() else w.lower() for w in L.field(gf).split()))}."   # keep acronyms (SDG)
                    else:
                        txt += f" {esc(L.field(gf))} অনুসারে শীর্ষে <b>{lab(top_row[0])}</b> ({fmt(top_v)}, মোটের {L.num(p1)}%)।"
                        if len(known) > 3:
                            txt += f" শীর্ষ ৩টি মিলে {L.num(p3)}%{', অর্থাৎ বেশ কেন্দ্রীভূত' if p3 > 60 else ''}।"
                        if pu >= 1:
                            txt += f" মোটের {L.num(pu)}%-এর {esc(L.field(gf))} উল্লেখ নেই।"
            elif m.fn == "avg":
                if L.en:
                    txt += f" Highest {ml}: {lab(rows[0][0])} ({fmt(vals[0])})."
                else:
                    txt += f" সর্বোচ্চ {ml}: {lab(rows[0][0])} ({fmt(vals[0])})।"
        return txt

    def insights(self, spec: ReportSpec, rows, q, L: Loc | None = None) -> list[dict]:
        L = L or self.loc()
        E, F = self.sem.entities[spec.main], self.sem.fields
        touched = {fl.f for fl in spec.filters} | ({spec.time.f} if spec.time else set())
        out = []
        for ins in E.insights:
            if touched & set(ins.get("skip_if_field", [])):
                continue
            text = (ins.get("text_en") or ins["text"]) if L.en else ins["text"]
            label = self.t(L, "sql.insight", id=ins["id"])
            if "select" in ins:
                r = q(label, "custom", select=lambda d, s=ins["select"]: [s])
                v = r[0][0] if r else None
                if v:
                    shown = L.money(v) if ins.get("format") == "money" else L.num(v)
                    out.append({"severity": ins["severity"], "html": text.replace("{v}", esc(shown)), "add": ins.get("add")})
            else:
                r = q(label, "custom", extra=ins["where"], select=lambda d: [f"COUNT(DISTINCT {E.pk})"])
                n = r[0][0] if r else 0
                if n:
                    out.append({"severity": ins["severity"], "html": text.replace("{n}", L.num(n, 0)), "add": ins.get("add")})
        # statistical outliers in a single categorical grouping
        if spec.mode == "group" and len(spec.groups) == 1 and F[spec.groups[0].f].type != "grain" and len(rows) > 4 and spec.measures[0].fn != "avg":
            known = [r for r in rows if r[0] not in (None, "")]      # missing values are not an outlier
            vals = [float(r[1] or 0) for r in known]
            mean, sd = (statistics.fmean(vals), statistics.pstdev(vals)) if len(vals) > 4 else (0, 0)
            hi = [r for r in known if sd and (float(r[1] or 0) - mean) / sd > 2]
            if hi:
                names = ", ".join(f"<b>{esc(self.group_label(F[spec.groups[0].f], r[0], L))}</b>" for r in hi)
                out.append({"severity": "info", "html": self.t(L, "outlier", names=names), "add": None})
        return out

    def group_label(self, f, v, L: Loc) -> str:
        """A group key with no stored value is a real bucket (e.g. budget of projects with no donor
        recorded): name it instead of showing a bare dash."""
        return self.t(L, "na") if v is None or v == "" else L.display(f, v)

    # ------------------------------------------------------------------
    def body(self, spec: ReportSpec, rows, L: Loc | None = None) -> dict:
        L = L or self.loc()
        F = self.sem.fields
        if spec.mode == "kpi":
            return {"type": "none"}
        if spec.mode == "group":
            ms = spec.measures
            mlabels = [{"label": self.measure_label(m, spec.main, L), "money": bool(m.f and F[m.f].type == "money")} for m in ms]
            if len(spec.groups) == 1:
                g = spec.groups[0]
                gf = F[g.f]
                tot = sum(float(r[1] or 0) for r in rows)
                this_year, this_month = str(date.today().year), date.today().isoformat()[:7]
                return {
                    "type": "group", "group_label": L.field(gf), "grain": gf.grain, "measures": mlabels,
                    "show_share": ms[0].fn != "avg",
                    "rows": [{
                        "key": r[0], "label": self.group_label(gf, r[0], L),
                        "values": [float(v or 0) for v in r[1:]],
                        "display": [L.measure(m.fn, F[m.f].type if m.f else None, r[1 + i]) for i, m in enumerate(ms)],
                        "share": (float(r[1] or 0) / tot * 100) if tot else 0,
                        "partial": str(r[0]) in (this_year, this_month),
                    } for r in rows],
                }
            g0, g1 = spec.groups
            totals: dict = {}
            for r in rows:
                totals[r[1]] = totals.get(r[1], 0) + float(r[2] or 0)
            cols = sorted(totals, key=lambda c: -totals[c])[:10]
            cell = {(r[0], r[1]): float(r[2] or 0) for r in rows}
            mx = max(cell.values(), default=0)
            fm = lambda v: L.measure(ms[0].fn, F[ms[0].f].type if ms[0].f else None, v)
            rkeys = list(dict.fromkeys(r[0] for r in rows))
            return {
                "type": "pivot", "row_label": L.field(F[g0.f]), "col_label": L.field(F[g1.f]), "measure": mlabels[0]["label"],
                "cols": [self.group_label(F[g1.f], c, L) for c in cols], "truncated": len(totals) > 10,
                "rows": [{
                    "label": self.group_label(F[g0.f], rk, L),
                    "cells": [{"v": cell.get((rk, c), 0), "d": fm(cell[(rk, c)]) if (rk, c) in cell else "", "heat": (cell.get((rk, c), 0) / mx) if mx else 0} for c in cols],
                    "total": fm(sum(cell.get((rk, c), 0) for c in totals)),
                } for rk in rkeys],
            }
        # list / glist
        ng = len(spec.groups) if spec.mode == "glist" else 0
        columns = [{"label": L.field(F[c]), "numeric": F[c].numeric} for c in spec.cols]
        fields = ([F[g.f] for g in spec.groups] if ng else []) + [F[c] for c in spec.cols]
        disp_rows = [[L.display(fields[i], v) for i, v in enumerate(r)] for r in rows]
        if not ng:
            return {"type": "list", "columns": columns, "rows": disp_rows, "total": len(rows)}
        groups, current = [], None
        for r in disp_rows:
            key = tuple(r[:ng])
            if current is None or current["key"] != key:
                current = {"key": key, "header": " · ".join(f"{L.field(fields[i])}: {r[i]}" for i in range(ng)), "rows": []}
                groups.append(current)
            current["rows"].append(r[ng:])
        for gr in groups:
            gr["count"] = len(gr["rows"])
            gr.pop("key")
        return {"type": "glist", "columns": columns, "groups": groups, "total": len(rows), "unit": L.unit(self.sem.entities[spec.main])}
