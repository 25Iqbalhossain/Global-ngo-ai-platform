"""Step-by-step walkthrough: how one typed question becomes a report.

Run from the project root (venv active):

    python -m scripts.seed_demo                       # once: builds data/demo.sqlite (fake data, no MySQL needed)
    python -m examples.walkthrough                    # default question
    python -m examples.walkthrough "জেলা অনুসারে প্রকল্প"   # any question
    python -m examples.walkthrough "NGO list" en      # English report

It prints every stage of the pipeline that POST /api/report runs (see examples/README.md):
  1 semantic layer  2 tokens  3 time  4 words -> tags  5 report spec  6 SQL  7 safety check + rows  8 final report
It always uses the demo SQLite DB, never the real MySQL, and never calls an LLM.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from composer.core.engine import Engine
from composer.db.database import Database
from composer.db.sqlguard import UnsafeSQL, check

DEMO = Path("data/demo.sqlite")
QUESTION = "২০২৫ সালে ঢাকা বিভাগের বিদেশি এনজিও জেলা অনুসারে"


def step(n: int, title: str) -> None:
    print(f"\n{'=' * 78}\n {n}. {title}\n{'=' * 78}")


def main() -> None:
    text = sys.argv[1] if len(sys.argv) > 1 else QUESTION
    lang = sys.argv[2] if len(sys.argv) > 2 else "bn"
    if not DEMO.exists():
        sys.exit("data/demo.sqlite not found: run `python -m scripts.seed_demo` first")
    engine = Engine(Database(f"sqlite:///{DEMO}"))
    svc, sem = engine.service, engine.sem
    print(f"Question: {text}   (report language: {lang})")

    step(1, "Semantic layer (app/semantic/semantic_layer.yaml): the only source of words, columns and joins")
    print(f"{len(sem.entities)} subjects (entities): {', '.join(f'{k}(priority {e.priority})' for k, e in sem.entities.items())}")
    print(f"{len(sem.fields)} fields, {len(sem.tables)} table aliases. Example field:")
    f = sem.fields["ngo.district"]
    print(f"  ngo.district -> label '{f.label}' / '{f.label_en}', SQL expression `{f.expr}`, words {f.synonyms}")

    step(2, "Tokenizer (core/text.py): normalise, Bangla digits -> 0-9, strip suffixes (ঢাকার -> ঢাকা)")
    tokens = svc.parser.tok.tokenize(text)
    for t in tokens:
        print(f"  {text[t.s:t.e]!r:22} variants {t.vars}")

    step(3, "Time parser (core/timeparse.py): consumes date words first")
    times = svc.parser.timep.parse(tokens, date.today())
    print("  " + ("; ".join(f"{r.label} = {r.frm} .. {r.to}" for r in times) if times else "no time words"))

    step(4, "Lexicon + subject (core/parser.py): every word -> entity / field / value / group / stop / unknown")
    spec = svc.parser.parse(text)
    for t in spec.tags:
        what = t.f or (t.cands[0].ent if t.cands and getattr(t.cands[0], "ent", None) else "")
        val = f" = {t.v!r}" if t.v is not None else ""
        print(f"  {text[t.s:t.e]!r:22} {t.k:8} {what}{val}")
    print(f"  subject = {spec.main}  ({'inferred from field words' if spec.subject_inferred else 'named in the text'})")

    step(5, "Report spec: what the parser understood (deterministic, no AI)")
    print(f"  mode     : {spec.mode}   (list | glist | group | kpi | overview)")
    print(f"  filters  : {[(x.f, x.op, x.vals) for x in spec.filters]}")
    print(f"  groups   : {[g.f for g in spec.groups]}")
    print(f"  measures : {[(m.fn, m.f) for m in spec.measures]}")
    print(f"  time     : {(spec.time.label, spec.time.frm, spec.time.to, getattr(spec.time, 'f', None)) if spec.time else None}")
    if spec.mode == "list":
        print(f"  columns  : {spec.cols}")
    if not svc.understood(spec):
        print("\n  Not understood by the rules -> the user gets a notice (and an optional, off-by-default AI fallback).")
        return

    step(6, "Compiler (core/compiler.py): SQL only from YAML expressions; user values become :p0, :p1 ...")
    kind = spec.mode if spec.mode in ("list", "glist", "group", "kpi") else "list"
    q = svc.compiler.compile(spec, kind, svc.d, max_rows=10)
    print(q.sql)
    print(f"  bound parameters: {q.params}")

    step(7, "Safety (db/sqlguard.py) + database: only one read-only SELECT may run")
    check(q.sql, engine.db.dialect)
    print("  sqlguard: OK (read-only SELECT)")
    for bad in ("DELETE FROM fd_one_forms", "SELECT 1; DROP TABLE fd_one_forms"):
        try:
            check(bad, engine.db.dialect)
        except UnsafeSQL as e:
            print(f"  sqlguard refuses {bad!r}: {e}")
    rows = engine.db.query(q.sql, q.params)
    print(f"  first rows ({len(rows)} shown, max 10):")
    for r in rows[:10]:
        print("   ", r)

    step(8, "Report (core/report.py): KPI tiles, narrative, insights, chart/table, formatted for the language")
    r = svc.build(text, lang=lang)
    if r.get("error"):
        print("  error:", r["error"])
        return
    print("  KPI tiles :", ", ".join(f"{k['label']}={k['value']}" for k in r["kpis"]))
    print("  narrative :", r["narrative"])
    for i in r.get("insights", []):
        print("  insight   :", i.get("html"))
    body = r.get("body") or {}
    print(f"  body      : {body.get('type', '?')} with {len(body.get('rows') or [])} rows; "
          f"{len(r.get('sql') or [])} SQL statements shown in the UI")
    print("\nThe web UI (http://localhost:8000) renders exactly this JSON. Try:  curl -X POST localhost:8000/api/report "
          "-H 'Content-Type: application/json' -d '{\"text\": \"...\", \"lang\": \"bn\"}'")


if __name__ == "__main__":
    main()
