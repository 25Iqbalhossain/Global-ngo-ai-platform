# How the project works: a worked example

This folder explains the project by following **one question** through the whole system.
`walkthrough.py` runs every stage and prints what it produces, using the demo database (fake data, no MySQL, no AI).

```bash
python -m scripts.seed_demo                                  # once: builds data/demo.sqlite
python -m examples.walkthrough                               # default question
python -m examples.walkthrough "জেলা অনুসারে প্রকল্প"            # your own question
python -m examples.walkthrough "renewal dashboard" en        # English report
python -m examples.aaizaql_walkthrough                       # the optional LLM fallback (fake LLM, offline)
```

## The idea in one paragraph

A user types a question in Bangla, English or Banglish. A **rule engine** (no AI) reads it word by word, using only the
words listed in two YAML files, and turns it into a small structured "spec" (subject, filters, grouping, measure, time).
A **compiler** turns the spec into SQL, using only SQL expressions written in the YAML. Values the user typed never become
SQL code; they are sent as bound parameters (`:p0`). A **guard** checks that the SQL is one read-only `SELECT` before it
runs. The result is turned into a **report**: KPI tiles, a narrative sentence, alerts, a chart or table, in Bangla or English.

```
 "২০২৫ সালে ঢাকা বিভাগের বিদেশি এনজিও জেলা অনুসারে"
        │
        ▼  1  semantic_layer.yaml + language_bn.yaml  (all words, columns, joins, labels)
        ▼  2  Tokenizer        core/text.py        বিভাগের → বিভাগ, ২০২৫ → 2025
        ▼  3  TimeParser       core/timeparse.py   "২০২৫ সালে" → 2025-01-01 .. 2025-12-31
        ▼  4  Parser           core/parser.py      words → value / field / group ; subject = ngo
        ▼  5  ReportSpec       mode=group, filters: division=ঢাকা, type=Foreign, group: district
        ▼  6  Compiler         core/compiler.py    SELECT … WHERE dv.bn_name = :p0 …
        ▼  7  sqlguard         db/sqlguard.py      only one read-only SELECT, else refused
        ▼  8  ReportService    core/report.py      KPI tiles, narrative, insights, chart, table
        ▼
   JSON → web UI (frontend/) or any API client
```

## The default question, stage by stage

Question: **২০২৫ সালে ঢাকা বিভাগের বিদেশি এনজিও জেলা অনুসারে** ("foreign NGOs in Dhaka division registered in 2025, by district").
This is shortened output from `python -m examples.walkthrough`.

**2. Tokens.** The text is normalised. Bangla digits become ASCII, and each word gets suffix-stripped variants, so
"বিভাগের" can match the YAML word "বিভাগ".

```
'২০২৫'     ['2025']
'বিভাগের'  ['বিভাগের', 'বিভাগ', 'বিভাগে']
```

**3. Time.** Date words are read first and marked as used: `২০২৫ সাল = 2025-01-01 .. 2025-12-31`.

**4. Words → tags.** The parser looks up the longest phrases in the YAML. A value followed by its field word
("ঢাকা বিভাগ") tells it that ঢাকা means the division here, not the district.

```
'ঢাকা'          value   ngo.division = 'ঢাকা'
'বিভাগের'       qual    ngo.division
'বিদেশি এনজিও'  value   ngo.type = 'Foreign'
'জেলা'          field   ngo.district
'অনুসারে'       group
subject = ngo
```

**5. Spec.** This is everything the system understood. You can see it in the UI under "যা বুঝেছি" (understood as), or
through `POST /api/parse`.

```
mode: group   filters: division = ঢাকা, type = Foreign   groups: district   measure: count   time: 2025 on ngo.reg_date
```

**6. SQL.** Every column, join and expression comes from the YAML. The joins are found automatically. The user's values
appear only as `:p0`..`:p3`.

```sql
SELECT ds.bn_name AS g0, COUNT(DISTINCT n.id) AS m0
FROM fd_one_forms n
LEFT JOIN districts ds ON ds.id = n.district_id
LEFT JOIN divisions dv ON dv.id = n.division_id
WHERE dv.bn_name = :p0 AND n.ngo_type = :p1 AND n.reg_start_date >= :p2 AND n.reg_start_date <= :p3
GROUP BY g0 ORDER BY m0 DESC
-- params: {'p0': 'ঢাকা', 'p1': 'Foreign', 'p2': '2025-01-01', 'p3': '2025-12-31'}
```

**7. Guard.** `sqlguard` parses the SQL and allows only a single `SELECT`. It refuses
`DELETE FROM fd_one_forms` ("only SELECT is allowed") and `SELECT 1; DROP TABLE …` ("exactly one statement allowed").

**8. Report.** The same spec also produces the summary SQL (KPI tiles) and the insight queries. The numbers are
formatted for the chosen language: ০-৯ and ৳ লাখ/কোটি in Bangla, or 0-9 and Tk lakh/crore in English.

```
narrative: বিভাগ: ঢাকা, ধরন: বিদেশি, নিবন্ধনের তারিখ: ২০২৫ সাল শর্তে মোট ২টি এনজিও; …
           জেলা অনুসারে শীর্ষে ঢাকা (২, মোটের ১০০%)।
```

## Where things live

| Folder / file | What it does |
|---|---|
| `app/semantic/semantic_layer.yaml` | Subjects (entities), fields (word → SQL expression), tables, joins, KPI tiles, alerts, English labels |
| `app/semantic/language_bn.yaml` | Function words: suffixes, "অনুসারে", time words, numbers, example questions |
| `app/core/` | The engine (tokenizer, time parser, parser, compiler, report). It has no web or AI code |
| `app/db/` | Database access, the read-only guard, the demo data generator |
| `app/api/`, `app/main.py` | FastAPI endpoints (`/api/report`, `/api/parse`, …) |
| `app/llm/` | Optional AI fallback, off by default, used only for questions the rules do not understand |
| `frontend/` | Plain HTML/CSS/JS UI that renders the report JSON |
| `tests/` | Parser and report tests; report numbers are checked against Python computations from raw tables |

## Try it yourself: teach it something new

Most changes are **YAML only**. For example, to let users type "রেজিস্ট্রেশন নং" for the registration number, add
the word to the field's `synonyms` in `semantic_layer.yaml`:

```yaml
ngo.reg_no: {entity: ngo, label: নিবন্ধন নং, …, synonyms: [নিবন্ধন নম্বর, নিবন্ধন নং, রেজিস্ট্রেশন নং, …]}
```

Then check how the parser reads it:

```bash
python -m examples.walkthrough "এনজিও তালিকা রেজিস্ট্রেশন নং সহ"
```

Bigger changes, such as a new field, a new report subject or a new KPI tile, follow the same pattern. They are
described step by step in the "How to…" section of [`CLAUDE.md`](../CLAUDE.md) (add a field, add an insight, add an
entity, add an example). The FD-8 renewal report (`entities.renewal` in the YAML, its narrative branch in
`core/report.py`, its test in `tests/test_ba_reports.py`) is a recent, small, complete example.

## The optional AI fallback (aaizaql)

For questions the rules do not understand at all, an LLM can be switched on as a fallback. It is off by default.
[`AAIZAQL.md`](AAIZAQL.md) explains which parts of aaizaql are used and why, what the LLM sees, and the safety
checks. `python -m examples.aaizaql_walkthrough` runs six scenarios offline with a scripted fake LLM.

More docs: `docs/ARCHITECTURE.md` (diagrams, data flow), `docs/API.md` (endpoints with curl).
