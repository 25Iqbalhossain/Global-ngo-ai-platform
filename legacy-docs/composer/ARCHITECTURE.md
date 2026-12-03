# NGO Report Composer: System Architecture

This document describes how the service is built and how a question becomes a report. For endpoint
details and `curl` examples see [API.md](API.md). Tables, joins and report subjects: [DATA_MODEL.md](DATA_MODEL.md).
For setup see the [README](../README.md). For runnable worked
examples (one question traced through every stage, and the LLM fallback with a fake LLM) see [examples/](../examples/README.md).

---

## 1. What the system does

A user types a question in Bangla, English or Banglish, for example
`কক্সবাজারের বিদেশী বিশেষজ্ঞ প্রকল্প অনুসারে` or `top 10 donors by total budget`. The service
answers with a complete, ready-to-render report: KPI tiles, a written narrative, alerts, a chart or
table, and the SQL that produced it. The report can be written in Bangla or English.

Design principles:

| Principle | How it is enforced |
|---|---|
| **Deterministic** | Reports come from a rule-based parser and a semantic layer, not from a model. The same question always gives the same SQL. |
| **User text never becomes SQL code** | SQL is assembled only from expressions declared in YAML; every user value is a bound parameter (`:p0`). |
| **Read-only** | Every statement passes a sqlglot guard (one `SELECT`, no writes, no unsafe functions) and runs in a read-only DB session with a timeout. |
| **YAML is the source of truth** | Words, columns, joins, summaries, alerts, English labels and overview sections live in YAML. Python is schema-agnostic. |
| **LLM only as an opt-in fallback** | Off by default. Used only when the rules understand nothing and the user asks for it. |

---

## 2. Component overview

![System architecture: clients, FastAPI app, engine (parser, compiler, report service), YAML configuration, data access with the read-only guard, and the optional LLM fallback](images/system-architecture.svg)

*Solid boxes and arrows are always used; dashed ones only when `LLM_ENABLED=true`. Source:
[`images/system-architecture.svg`](images/system-architecture.svg) (plain SVG, edit in any text or vector editor).*

### Modules

| Layer | Module | Responsibility |
|---|---|---|
| HTTP | `app/main.py` | App factory, CORS, static frontend, UTF-8 JSON responses, startup (builds the `Engine`) |
| HTTP | `app/api/routes.py`, `schemas.py` | Endpoints and request/response models (pydantic only here) |
| Config | `app/config.py` | Settings from environment / `.env` |
| Engine | `app/core/engine.py` | Loads YAML, builds the lexicon from the DB, creates `ReportService`, optional fallback; atomic hot reload |
| Engine | `app/core/text.py` | Unicode NFC, Bangla digits → ASCII, tokenizer with character offsets, suffix variants (`ঢাকার` → `ঢাকা`) |
| Engine | `app/core/timeparse.py` | Dates, ranges, relative time (`গত ৬ মাস`, `next 30 days`), expiry phrases; Bangla + English labels |
| Engine | `app/core/lexicon.py` | Phrase → meaning table from YAML words and the DB gazetteer (districts, countries, NGO names, …) |
| Engine | `app/core/parser.py` | Text → `ReportSpec` (subject, filters, groups, measures, time, top-N, mode) |
| Engine | `app/core/compiler.py` | `ReportSpec` → parameterised SQL; join planner over declared edges |
| Engine | `app/core/dialects.py` | MySQL / SQLite rendering of template functions (`{today}`, `{date:col}`, …) |
| Engine | `app/core/report.py` | Orchestration: run queries, build KPIs, narrative, alerts, body, overview; System 1/2 decision |
| Engine | `app/core/formatting.py` | `Loc`: numbers (Indian grouping), taka lakh/crore, dates and labels in Bangla or English |
| Engine | `app/core/semantic.py` | Typed YAML loading and fail-fast validation |
| Engine | `app/core/fallback.py` | Interface for the optional fallback (core never imports an LLM library) |
| Data | `app/db/database.py` | SQLAlchemy engine; read-only session; every statement → guard |
| Data | `app/db/sqlguard.py` | sqlglot structural check, cached per SQL text |
| Optional | `app/llm/system2.py` | LLM fallback built from aaizaql's provider, generator, validator and self-corrector |
| UI | `frontend/` | Renders the JSON; language toggle, example tabs, AI button; no framework, no build step |

---

## 3. Startup

```mermaid
sequenceDiagram
    participant U as uvicorn
    participant M as main.create_app
    participant E as Engine
    participant S as SemanticLayer
    participant L as Lexicon
    participant D as Database (+ guard)

    U->>M: lifespan start
    M->>E: Engine(Database(DATABASE_URL), settings)
    E->>S: load semantic_layer.yaml, language_bn.yaml, value maps
    S-->>E: validated (fails fast on unknown fields, missing labels, bad sections)
    E->>L: build(sem, db.raw)
    L->>D: gazetteer SELECTs (districts, countries, NGO names, positions, donors)
    D-->>L: rows (a failing gazetteer only logs a warning)
    E->>E: ReportService(...); fallback = System2 if LLM_ENABLED else None
```

`POST /api/admin/reload` repeats the same steps and swaps the new objects in under a lock, so
in-flight requests keep a consistent view. New NGOs or districts in the DB become recognisable words
after a reload, without a restart.

---

## 4. Request data flow

![Request data flow for POST /api/report: understand the question (steps 1-5), decide what was understood, then compile, guard, execute, shape and respond (steps 6-10), with the management-summary and optional LLM branches](images/data-flow.svg)

*The grey text traces one real question, "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন", through every step. Source:
[`images/data-flow.svg`](images/data-flow.svg). The sequence diagrams below show the same flow per call.*

To see these steps for any question on the demo database, run `python -m examples.walkthrough "<question>"`. It prints
the tokens, time range, tags, spec, SQL with bound parameters, the guard check and the final report
([examples/README.md](../examples/README.md)).

### 4.1 `POST /api/report` (rule-based, System 1)

```mermaid
sequenceDiagram
    participant C as Client
    participant R as routes.report
    participant RS as ReportService.build
    participant P as Parser
    participant CO as Compiler
    participant D as Database
    participant G as sqlguard
    participant DB as MySQL / SQLite

    C->>R: {text, lang, use_llm}
    R->>RS: build(text, max_rows, lang, use_llm)
    RS->>P: parse(text)
    Note over P: tokenize → time → lexicon (longest match ≤ 5 tokens)<br/>→ subject → filters / groups / measures / ranking → mode
    P-->>RS: ReportSpec
    alt nothing understood
        RS-->>C: notice (or System 2, see 4.3)
    else mode == overview
        RS->>RS: overview() (see 4.2)
    else list / glist / group / kpi
        RS->>CO: compile(spec, mode) and compile(spec, "summary")
        CO-->>RS: SQL with :p0, :p1 … + params
        RS->>D: query(sql, params)
        D->>G: check(sql)  (one read-only SELECT?)
        G-->>D: ok (cached)
        D->>DB: execute (read-only session, timeout)
        DB-->>RS: rows
        RS->>CO: insight queries (counts / single values)
        RS->>RS: KPIs, narrative, insights, body via Loc(lang)
        RS-->>C: report JSON (+ SQL shown in MySQL and executed dialect)
    end
```

Step by step:

1. **Normalise and tokenize** (`text.py`): NFC, Bangla digits to ASCII, split compounds (`দেশভিত্তিক` → `দেশ` + `ভিত্তিক`), keep code-point offsets for highlighting.
2. **Time** (`timeparse.py`) consumes date tokens first: `০১-০১-২০২৫ থেকে ৩০-০৬-২০২৫`, `২০২৪ সালে`, `last 6 months`, `২০২৪ বনাম ২০২৫`, `expiring`.
3. **Lexicon pass**: longest phrase match (up to 5 tokens) against YAML words and DB values, with suffix variants and one-letter typo tolerance for English words.
4. **Subject**: the highest-priority entity mentioned (FD-6 project area 9 > FD-8 renewal 8 > sector expenditure 7 > FD-2 6 > FC-1 donation 5 > FD-7 relief 4 > expert 3 > project 2 > NGO 1), or inferred from field votes (words shared by several subjects do not vote for opt-in subjects such as relief).
5. **Resolution**: ambiguous words are resolved against the subject (`নারী` → expert sex or NGO head gender; `ঢাকা জেলা` vs `ঢাকা বিভাগ`).
6. **Spec**: filters (with negation `বাদে`/`except`), comparisons in both word orders (`৫০ বছরের বেশি`, `older than 50`, `১০ কোটির বেশি`), groups (`অনুসারে`, `by … and …`), ranking (`top 10 donors by total budget`), measures (`কতজন`, `গড়`, `মোট`), time target field, columns, mode.
7. **Compile**: the join planner finds a path over declared edges; every value is bound; fan-out joins add `DISTINCT`.
8. **Execute**: through `Database.query` → `sqlguard.check` → read-only session.
9. **Shape**: `Loc(lang)` formats numbers, money, dates and labels; the narrative contains only `<b>` and escaped values.

### 4.2 Management summary (overview)

A question that is only a summary word (`সারসংক্ষেপ`, `summary`, `overview`, `dashboard`) plus optional
filters/period is answered by composing other questions:

```mermaid
flowchart TD
    Q["ঢাকা জেলার সারসংক্ষেপ"] --> FP["filter_phrase(): user's filter/time words as text<br/>→ 'ঢাকা জেলার'"]
    Q --> SC["overview_scope(): entities named, else all"]
    SC --> K["per entity: parse('এনজিও ঢাকা জেলার') → summary SQL<br/>→ KPI tiles marked overview:, narrative, insights"]
    FP --> K
    FP --> SEC["per overview.sections item:<br/>parse(section.q + ' ' + filter_phrase) → normal report SQL"]
    SEC --> B["body.type = overview<br/>sections: title, subtitle, meta, question, body, more"]
    K --> OUT["one JSON report"]
    B --> OUT
    B -. "Details button = POST /api/report {text: section.question}" .-> FULL["full report, same numbers"]
```

Because a section is an ordinary question, its **Details** report is exactly the same query with more
rows, so the summary and the details always agree. User values still travel only as bound parameters:
the overview re-parses text, it never builds SQL from it.

### 4.3 Optional LLM fallback (System 2)

```mermaid
flowchart TD
    A["ReportService.build"] --> U{"System 1 understood<br/>anything?"}
    U -- yes --> RULES["rule-based report (always)"]
    U -- no --> D{"LLM_ENABLED<br/>and use_llm<br/>and text not empty?"}
    D -- no --> N["notice (+ 'Try with AI' offer if enabled)"]
    D -- yes --> S2["System2.answer(question)"]
    S2 --> PI["prompt-injection check"]
    PI --> GEN["SQLGenerator: question + YAML schema/docs<br/>+ examples compiled by System 1"]
    GEN --> LLM["LLM provider"]
    LLM --> V["aaizaql SQLValidator"]
    V --> EX["GuardedConnector → Database.query_with_columns<br/>→ sqlguard → read-only session, row cap"]
    EX -- "DB error" --> COR["SelfCorrector: send error back to LLM<br/>(max LLM_MAX_RETRIES)"]
    COR --> V
    EX -- "guard refusal" --> STOP["final: not retried"]
    EX -- rows --> REP["fallback_report: list, marked 'AI-generated (verify)'"]
```

What the LLM receives: the question, a schema/documentation text generated from
`semantic_layer.yaml`, and few-shot SQL examples written by the rule engine. **It never receives result
rows.** The UI only sends `use_llm: true` on Enter or the "Try with AI" button, never while typing.

Which aaizaql parts are used and why, with six offline scenarios (rules answer, typing, LLM answer, self-correction,
refused `DELETE`, prompt injection): [examples/AAIZAQL.md](../examples/AAIZAQL.md) and `python -m examples.aaizaql_walkthrough`.

---

## 5. Configuration as data (YAML)

| File | Contains |
|---|---|
| `semantic_layer.yaml` | `tables` (aliases, derived tables), `edges` (joins), `entities` (subject, key, summary KPIs, insights, `overview:` tiles), `fields` (SQL expression, type, synonyms, values, Bangla/English labels), `value_maps`, `gazetteer` (DB-loaded words), `overview.sections` |
| `language_bn.yaml` | Function words (group, aggregate, top, comparison, negation, list, overview, stop), suffixes, months, units, multipliers, time words, `cmp_field_hints`, aliases, `example_groups` |
| `country_map.yaml` | Free-text nationality spellings → canonical country names (compiled into a SQL `CASE`) |

`SemanticLayer.validate()` checks references (fields, entities, value maps, overview sections, comparison
hints) at load and refuses to start on errors. Tests check that every label has an English twin and
that every UI example parses with no unknown word.

Which MySQL tables these aliases, derived tables and joins point to, and what each report subject
counts, is in [DATA_MODEL.md](DATA_MODEL.md) (with two pictures at the top).

---

## 6. Security model

| Threat | Control |
|---|---|
| SQL injection via the question | SQL text comes only from YAML expressions; every user value is a bound parameter. `Query.inline()` (literals inlined) is for display only and never executed. |
| A bug or YAML mistake producing a write | `sqlguard.check` on every statement: exactly one `SELECT`/`WITH`/`UNION`; no `INSERT/UPDATE/DELETE/DROP/CREATE/ALTER/SET/PRAGMA/CALL`, no `SELECT … INTO`, no `FOR UPDATE`; denied functions (`SLEEP`, `BENCHMARK`, `LOAD_FILE`, `load_extension`, …). Unparseable SQL is refused. |
| Expensive queries | MySQL session `MAX_EXECUTION_TIME` (`QUERY_TIMEOUT_MS`), `MAX_ROWS` cap, 500-character input limit. |
| Writes at the DB level | Session `SET SESSION TRANSACTION READ ONLY`; use a `SELECT`-only DB user. |
| XSS through report text | Server HTML (`narrative`, insight `html`) contains only `<b>`; all dynamic values escaped. The UI escapes everything else. |
| LLM-written SQL | Same guard, read-only session and timeout, plus a row cap; a guard refusal is final; prompt-injection screening; no data rows sent to the LLM. |
| Secrets | `LLM_API_KEY` and DB passwords never appear in responses or logs; provider error messages are reduced to a safe category. |
| Admin | `/api/admin/reload` requires `X-Admin-Token` and is disabled when `ADMIN_TOKEN` is empty. |

---

## 7. Deployment

```mermaid
flowchart LR
    B["Browser / Laravel admin"] -- HTTPS --> RP["Nginx / Caddy (TLS)"]
    RP -- "http://127.0.0.1:8000" --> APP["uvicorn app.main:app<br/>--workers 2"]
    APP -- "read-only user, utf8mb4" --> MY[("MySQL ngoaborangebd_db")]
    APP -. "optional" .-> OL["Ollama (local)<br/>or cloud LLM"]
```

* Run manually (`python -m uvicorn …`), with `make`, or with Docker (`docker compose up -d --build`;
  `WITH_LLM` build argument for the optional LLM packages). See the README.
* The app is stateless apart from the in-memory lexicon; scale with uvicorn workers or replicas. Each
  worker builds its own lexicon at start-up.
* `GET /api/health` reports DB connectivity, dialect, lexicon size and LLM status; the Docker image uses
  it as a health check.

---

## 8. Performance (measured)

| Request | Database | Queries | Time |
|---|---|---|---|
| Grouped report (e.g. top 10 donors) | real MySQL | 4 | ~0.1 s |
| Management summary, all entities or one district | real MySQL | 19 | ~0.5 s |
| Grouped report, first run of a new question shape | demo SQLite | 4–5 | ~0.1–0.25 s |

The sqlglot guard parses each distinct SQL text once (LRU cache of 1,024), so repeated question shapes
cost almost nothing extra.

---

## 9. Testing

| Suite | Checks |
|---|---|
| `test_text.py`, `test_parser.py`, `test_compiler.py` | Tokenizer, parsing rules, SQL generation in both dialects |
| `test_api.py` | Endpoint shapes, limits, admin token, UTF-8 JSON |
| `test_report_lang.py` | English reports: no Bangla chrome, identical SQL in both languages, label coverage |
| `test_examples.py` | Every UI example parses fully and builds in both languages; ranking, word order, overview consistency |
| `test_sqlguard.py` | Attacks refused; every generated query accepted |
| `test_llm_fallback.py` | System 2 with a scripted fake LLM: refusals, self-correction, row cap, no data sent |
| `test_schema_quirks.py` | Demo data quirks mirror the real schema |
| `test_live_db.py` | Report numbers vs hand-written SQL on the real MySQL (runs when `DATABASE_URL` is MySQL) |

Run with `python -m pytest`.
