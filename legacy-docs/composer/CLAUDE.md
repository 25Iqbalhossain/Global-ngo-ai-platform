# CLAUDE.md

Guidance for AI coding assistants (Claude Code etc.) working in this repository.

## What this project is

A **text-to-report** service for the NGO Affairs Bureau system (`ngoaborangebd_db`, MySQL, Laravel app). A user types Bangla/English/Banglish ("কক্সবাজারের বিদেশী বিশেষজ্ঞ প্রকল্প অনুসারে") and gets a report: KPI tiles, narrative, insights, chart, table and the generated SQL, in Bangla or English (`lang`). Reports come from a deterministic rule engine; an LLM is only an optional, off-by-default fallback for questions the rules do not understand at all.

## Hard constraints (do not violate)

1. **Rules first; the LLM is an optional, off-by-default fallback.** Parsing and every report the parser understands are rule-based and deterministic ("System 1"). The only LLM path is `app/llm/system2.py` (aaizaql), enabled by `LLM_ENABLED=true`, and `ReportService.decide()` uses it only when System 1 recognised *nothing* and the request has `use_llm` (Enter / "এআই দিয়ে চেষ্টা করুন", never the typing debounce). Do not use the LLM to "improve" understood reports, write narratives, or see data: it gets the question, the YAML-derived schema/docs and rule-compiled examples, never result rows. Do not use aaizaql's `QueryEngine` (own connector bypasses the guard; summarizer sends rows; ChromaDB downloads models). `app/core` must not import aaizaql. aaizaql stays pinned in `requirements-llm.txt`; review the code before bumping it.
2. **User text never becomes SQL code** (System 1). SQL is assembled only from expressions in `app/semantic/semantic_layer.yaml`; every user-derived value goes through `Compiler.where()` → `bind()` as `:pN`. Never use f-strings to put spec values into SQL. `Query.inline()` is for display only and must never be executed (System 2 shows it to the LLM as an example; that is display, not execution).
3. **Read-only.** The service only runs `SELECT`. Do not add write endpoints or DDL. `Database.query` / `query_with_columns` run every statement through `app/db/sqlguard.check` (sqlglot, fail closed); never bypass it, including for LLM SQL. If a new YAML expression is refused, extend the guard only for read-only syntax and add a case to `tests/test_sqlguard.py`.
4. **The YAML is the source of truth.** Domain words, columns, joins, summaries, insights and their English labels belong in YAML, not in Python. Python must stay schema-agnostic. `report.py` narrative templates are the one exception (they index `srow` by summary order, in both languages; keep them in sync when you reorder `summary`).
5. **Self-hosted and open source only.** No paid services by default. A cloud LLM (`LLM_PROVIDER=openai|groq|claude|...`) is the operator's explicit opt-in; the default is local Ollama. Tests use a fake LLM and never call a network model.
6. **Secrets stay secret.** Never print, log or echo `.env` contents, `DATABASE_URL` passwords or `LLM_API_KEY`. To check config, print non-secret fields and `bool(key)` only. LLM error messages shown to users go through `_llm_failure_reason()` (provider messages can contain part of the key). Change `.env` only when the user asks, one line at a time.

Architecture and data flow: `docs/ARCHITECTURE.md`; endpoints: `docs/API.md` (keep both in sync when you change the API or the request flow); tables, derived tables, joins and entities: `docs/DATA_MODEL.md` (update it when you add a table, edge or entity).
Worked examples: `examples/` (runnable, demo DB only). `python -m examples.walkthrough "<question>"` prints every pipeline stage (tokens, time, tags, spec, SQL + params, guard, report); `python -m examples.aaizaql_walkthrough` shows the System 2 fallback with a scripted fake LLM (no network); `examples/README.md` and `examples/AAIZAQL.md` explain them. They call internal APIs (`parser.tok`, `parser.timep`, `compiler.compile`, `System2(..., llm=fake)`): when you change those, run both scripts and update the READMEs' sample output.

## Commands

`make` exists only on Linux/macOS. On Windows (no `make`) use the `python -m` forms, with the venv active (`.\.venv\Scripts\Activate.ps1`).

| Task | make | Any OS |
|---|---|---|
| Install | `make install` | `python -m pip install -r requirements-dev.txt` |
| Optional LLM deps | | `python -m pip install -r requirements-llm.txt` (aaizaql + OpenAI SDK) |
| Demo DB → `data/demo.sqlite` | `make seed` | `python -m scripts.seed_demo` (`--out x.sqlite --seed 7`) |
| Dev server :8000 (UI `/`, Swagger `/docs`) | `make dev` | `python -m uvicorn app.main:app --reload --port 8000` |
| Tests (must stay green) | `make test` | `python -m pytest` |
| Trace one question through the pipeline (demo DB) | | `python -m examples.walkthrough "<question>" [en]` |
| LLM fallback demo (fake LLM, offline; needs aaizaql) | | `python -m examples.aaizaql_walkthrough` |
| Docker | `make up` | `docker compose up -d --build` (`WITH_LLM: "true"` build arg for the LLM deps) |

`python -m pytest` also runs `tests/test_live_db.py` against the real MySQL when `.env` has a MySQL `DATABASE_URL` (skipped otherwise). Shell env vars override `.env`, e.g. `DATABASE_URL=sqlite:///data/demo.sqlite` to force the demo DB.

## Request flow

```
POST /api/report {text, lang, use_llm}
 └ routes.report → Engine.service (ReportService.build)
    ├ Parser.parse(text)                      core/parser.py
    │   ├ Tokenizer.tokenize                  core/text.py      (NFC, ০-৯→0-9, suffix variants, offsets)
    │   ├ TimeParser.parse                    core/timeparse.py (consumes time tokens first; label + label_en)
    │   ├ _lexicon_pass (longest match ≤5)    core/lexicon.py   (YAML words + DB gazetteer, labels_en)
    │   ├ subject = highest-priority entity   (parea 9 > renewal 8 > spend 7 > fd2 6 > donation 5 > relief 4 > expert 3 > project 2 > ngo 1)
    │   ├ resolve ambiguous cands vs subject  ("নারী" → expert.sex or ngo.head_gender)
    │   └ groups / filters / neg / cmp / top / measures / time target / columns / mode
    ├ understood(spec)? ── no ── decide(): "rules" → notice (+ offer AI if LLM_ENABLED)
    │                            "llm"   → System2.answer() → fallback_report()   app/llm/system2.py
    ├ Compiler.compile(spec, kind, dialect)   core/compiler.py  (BFS join planner, :pN params)
    ├ db.query(sql, params)                   db/database.py → db/sqlguard.py (read-only check, cached)
    └ narrative / insights / body JSON        core/report.py (MSG bn/en), core/formatting.py (Loc)
```

Report modes: `list`, `glist` (grouped list = group + "তালিকা"), `group` (1 group → bar/column chart; 2 groups → pivot), `kpi`, `overview` ("সারসংক্ষেপ"/"summary" with no grouping or measure). An LLM answer is always a plain `list` with `engine: "llm"`.

The overview (`ReportService.overview`) composes other questions: KPI tiles = summary items with `overview: {label, label_en}`, alerts = all entities' insights, sections = `overview.sections` in `semantic_layer.yaml`, each an ordinary question re-parsed with the user's filter/time words appended (`filter_phrase`, text only, so values still go through `bind()`). A section's "Details" button runs that same question, so summary and details agree; keep it that way (no section-specific SQL).

## Conventions

* Python 3.11+, type hints, `from __future__ import annotations`, dataclasses for engine types, pydantic only at the API boundary.
* `app/core` must not import FastAPI or aaizaql. Keep it usable as a library and in tests. The fallback contract is `core/fallback.py`; `Engine` imports `app.llm.system2` lazily, only when `LLM_ENABLED`.
* Every string compared in the parser goes through `text.normalize()`. Never compare raw user text.
* Token offsets are Python code-point indices internally. Convert them with `report._js_index` before sending to the browser.
* Display formatting happens on the server through `formatting.Loc` (`ReportService.loc(lang)`): Bangla = ০-৯, ৳ লাখ/কোটি; English = 0-9 with Indian grouping, Tk lakh/crore; both dd-mm-yyyy. The frontend only renders strings.
* Language never affects parsing or SQL (a test asserts identical SQL for `bn`/`en`). Every YAML label needs its English twin (`label_en`, `plural_en`, `unit_en`, `value_labels_en` for Bangla values, summary `label_en`, insight `text_en`, gazetteer `label_col_en`); `tests/test_report_lang.py` fails when one is missing. Fixed report phrases live in `MSG` (bn + en) in `report.py`; UI chrome strings in `UI` in `app.js`.
* The frontend is plain HTML/CSS/JS with no build step and no framework. Keep it that way unless asked.
* Server-produced HTML (`narrative`, insight `html`) may contain only `<b>`. Escape every dynamic value with `html.escape`.
* UI copy defaults to Bangla. Code, comments and identifiers are English.
* Tests must not depend on the developer's `.env` LLM settings: `tests/conftest.py` pins `LLM_*` before imports. Tests that need System 2 pass `llm_enabled=True` and a fake LLM (`tests/test_llm_fallback.py`).

## How to…

**Teach a new word**: add it to `synonyms` / `values` in `semantic_layer.yaml`, or to `language_bn.yaml` for function words. Then add a test in `tests/test_parser.py` that asserts the resulting spec (`main`, `filters`, `groups`, `measures`, `time`).

**Add a field or table**: add the field under `fields` with `label` and `label_en` (plus `value_labels_en` when stored values are Bangla). For a new table, add its alias under `tables` and the relation under `edges` (a→b = many-to-one). Use template functions (`{today}`, `{num:col}`, `{age:col}`, `{add_days:n}`, `{date:col}` for text dates) instead of dialect-specific SQL. A `tables` entry may be a derived table `(SELECT …)`. To normalise messy stored values, put a map file next to the YAML, register it under `value_maps`, and set `value_map: <name>` on the field (compiled to a CASE; literals come only from the file). Summary/insight templates can reuse a field with `{field:<key>}`. For many-valued data (e.g. a project's donors) add `filter_expr` with `$cond`; the compiler fills `$cond` with bound placeholders only. Declare an edge many-to-one only when the right side really has one row per left row, otherwise list queries get `DISTINCT` (MySQL then rejects ORDER BY columns not in the select list). `SemanticLayer.validate()` runs at load and fails fast. New fields automatically reach the LLM's schema description (`describe_schema`). A field `expr` may use `{field:<key>}` to reuse another plain field's expression (e.g. `expert.passport_status` from `expert.passport_expiry`). `expires_as: <date field>` on a field makes "<field> expires in …" target that date ("passport expires" → `expert.passport_expiry`). List tables show only the entity's `list_columns` plus fields the question mentions (`Parser._asked_columns`); a filter-only field (`filter_expr`) needs `list_as: <display field>` to appear (`project.district` → `project.districts`). `amount_field: <money field>` on an entity is what an amount without a field word compares ("১০ লাখের বেশি অনুদান" → `donation.amount`; an amount = a multiplier or a `currency_words` entry in `language_bn.yaml`; without one a bare number adds no filter). `vote: false` on a field keeps its words from choosing the subject (they still work once the subject is named; see `project.sector`). More templates: `{days_to:col}` (days from today, negative = past), `{years_between:a,b}`.

**Add an insight**: add an entry under `entities.<x>.insights` with `where` (a count) or `select` (a single value), `severity` (info|warn|crit), `text` and `text_en` with `{n}` or `{v}` (word English text so it reads right for any count: "Projects ending …: <b>{n}</b>"), an optional `add` phrase (Bangla; appended to the query when the user clicks "দেখুন"), and `skip_if_field`.

**Add a report phrase**: add the key to both `MSG["bn"]` and `MSG["en"]` in `report.py` and use `self.t(L, key, ...)`.

**Add an example** (an example *question* in the UI; the `examples/` folder holds walkthrough scripts, not these): add it to a group under `example_groups` in `language_bn.yaml` (tabs in the UI; `english` holds English-only phrasing). `tests/test_examples.py` requires every example to parse with no `unk` word and build in both languages, so try it first (`POST /api/parse`).

**Add an entity** (see `entities.relief`; `entities.spend` for one that combines several forms): optional `default_measure: <money field>` sums that field instead of counting when the user groups without a measure word; optional `list_order: asc` lists oldest `date_field` first (renewals: expired first); base table alias (a derived `(SELECT …)` may pre-filter, e.g. approved only) under `tables`, joins under `edges`, the `entities` block (key = what `COUNT(DISTINCT …)` should count, priority, summary with `label_en`, insights with `text_en`, `overview:` tiles), fields with English labels, gazetteer entries for DB-loaded values, **a narrative branch in `report.py`** (otherwise the project template is used), demo tables in `app/db/demo_seed.py` (own RNG, mimic real quirks), and a test that compares with a Python computation from raw tables (demo + `test_live_db.py`). If the new fields reuse common words (জেলা, বাজেট, district), set `infer: false` so those words keep inferring the old subjects; run the full suite, since a synonym that exactly matches a plural (e.g. `districts`) can shadow the other subjects' fields.

**Add an overview section**: add `{entity, q, title, title_en, rows?}` under `overview.sections`; `q` must be a question that already works on its own. To show a KPI tile on the overview, add `overview: {label, label_en}` to that summary item.

**English word order**: the parser accepts both orders for comparisons ("৫০ বছরের বেশি" / "older than 50", multipliers inflected or not: "কোটির"), groups ("দেশ ও লিঙ্গ অনুসারে" / "by division and type") and ranking ("শীর্ষ ১০ দাতা মোট বাজেট অনুসারে" / "top 10 donors by total budget": the field after top N is the group; a by/অনুসারে pointing at a measure orders it). Comparison phrases that imply a field ("older than" → age) live in `cmp_field_hints` in `language_bn.yaml`.

**Add a dialect**: add a `Dialect` in `core/dialects.py` and map it in `DIALECTS`. `Database.dialect` detection is in `db/database.py`.

**Debug a misparse**: run `python -m examples.walkthrough "…"`, call `POST /api/parse` with the text, or run in Python:
```python
from app.core.engine import Engine; from app.db.database import Database
e = Engine(Database("sqlite:///data/demo.sqlite"))
s = e.service.parser.parse("…"); [(t.k, t.raw or t.f, t.v) for t in s.tags]
```
Typical causes: a missing suffix in `language_bn.yaml`, the same phrase registered with two kinds (see `kind_priority`), or a value whose field belongs to another entity than the subject.

**Debug the LLM fallback**: `GET /api/health` → `llm: {enabled, ready, provider, error}`. `error` is set when System 2 could not be built (e.g. aaizaql not installed); the service then runs rules-only. A failed call appears in the notice as a short reason (`API key rejected (401)`, `quota exhausted`, `rate limited (429)`, `model not found`, `timed out`, `cannot connect`). To test with a real provider, use a question System 1 does not understand at all (check with `e.service.understood(spec)`; most English words are recognised). Inspect the prompt with a fake LLM that records `complete()` calls (see `tests/test_llm_fallback.py`, or run `python -m examples.aaizaql_walkthrough`).

## Known assumptions about the real schema (verify before relying on numbers)

* NGO `status` is `Accepted`/`Ongoing`/`Submitted`; Ongoing+Submitted = প্রক্রিয়াধীন, Accepted without `reg_end_date` = মেয়াদ অজানা (summary indices 6, 7), else সক্রিয়/মেয়াদোত্তীর্ণ by `reg_end_date`.
* Women-led means `LOWER(fd_one_forms.gender) = 'female'`; the column is NULL for most rows, so the NGO narrative reports coverage (summary index 5).
* `ngo_type` stores `Local`/`Foreign`; `fd9_male_or_female` mixes `MALE`/`FEMALE`/`পুরুষ`/`নারী`.
* `tests/test_live_db.py` checks report numbers against raw SQL on the real DB when `DATABASE_URL` is MySQL.
* `fd9_one_forms` is not joined (0 matches). Expert stay = `fd9_extension_date_new` .. `fd9_extension_date`; `fd9_date_of_appointment` is an application type, not a date.
* An expert's project is the free-text `fd9_name_of_proposed_project_name`, empty for ~97% of rows, so expert reports show very few projects (e.g. 475 experts, 3 projects). That is the data, not a bug.
* `fd6_forms` dates are text, mostly `M/D/YYYY`; always wrap text dates in `{date:col}`. `reg_start_date`/`reg_end_date` are real DATEs.
* `fd9_nationality_or_citizenship` and `country_of_origin` are free text; `app/semantic/country_map.yaml` maps them to `countries` names via `value_map: country`. When `test_every_country_spelling_is_mapped` fails, add the new spelling there (not in Python).
* Sector-wise expenditure (`entities.spend`, base `tables.sx`): UNION of approved FD-6 projects (budget), approved FD-7 relief (sum of area allocations, so it equals the relief report) and all FC-1 donations; sector = `subject_id` → `project_subjects`. These are approved budgets, not audited spending (FD-4.1 has 5 rows). A `subject_id` list ('7,5') becomes 'Multiple sectors' (not split); `subject_id + 0` reads the first id for the join, the CASE overrides it. Bangla sector labels and words live in `fields.spend.sector` (`project_subjects.name_bn` is mostly empty); a new sector fails `test_every_used_sector_has_a_bangla_label`. `default_measure: spend.amount` makes "খাত অনুসারে প্রকল্পের ব্যয়" sum money although "প্রকল্পের ব্যয়" is a source filter.
* Project division / district / upazila (`project.division|district|upazila`) = where the project works (`fd6_form_prokolpo_areas`, any status), as in the Laravel FD-6 report, not the NGO's office; "এনজিওর জেলা" = `ngo.district`. Grouping fans out (tables `av`/`ad`/`au`: a project counts once in each district, and summed budgets repeat per district: money by district = `entities.parea` allocation); filtering uses `filter_expr`. Projects without area rows (~55% in the real DB) show as "Not recorded". `check_project_district_reports` (demo + live) checks it.
* BA report designs (FD-1 NGO list, FD-6 project report, FD-8 renewal dashboard; Laravel source in `notes/Fd6DgController.php`): FD-8 renewal (`entities.renewal`, base `tables.rn`) reads status from `fd_one_forms.reg_end_date` because `ngo_renew_infos` is nearly empty (most expired NGOs have no application: renewal is not recorded, not necessarily overdue). FD-6 project areas (`entities.parea`, base `tables.pa`): approved projects only; area rows repeat per project year and some are duplicate uploads, so one row per project x place with allocation = sum of distinct rows and beneficiaries = max (do not sum beneficiaries over years). SDG = `s_d_g_development_goals` type `fd6` (`project.sdg` groups by fanning out one row per goal, filters with `filter_expr`). `project.sector` shares the YAML anchors `&sector_values` / `&sector_labels` with `spend.sector` and has `vote: false`. "আসন্ন" / "soon" with an expiry phrase = next 90 days; a year in an expiry phrase is the expiry window. `tests/test_ba_reports.py` (demo) and `test_live_db.py` compare these with Python computations from the raw tables.
* FD-2 fund releases (`entities.fd2`, base `tables.fr`): a UNION of the three FD-2 tables with exact duplicates removed by GROUP BY; `parent_key` (parent id + 10,000,000 per source) keeps ids unique without string concatenation (not portable). Aliases must be letters only (`fr`, not `f2`): the join planner finds aliases with `[a-z]{1,2}\.`. Numeric comparisons with a varchar budget need `> 0` first, since `CAST('')` is 0. Project year spellings go into `fd2_year_map.yaml` (`test_every_fd2_year_label_is_mapped`).
* FC-1 donations (`entities.donation`, base `fc1_forms`): no approval status in the data, so all applications count; amount `total_amount` with commas stripped (`{num:REPLACE(col, ',', '')}`: MySQL casts `'1,23,456'` to 1); district = the NGO's; donor / donor country = first-listed donor from `donation_receive_details` → `donors` (derived table `fx`), partial. New FC-1 donor-country spellings go into `country_map.yaml` (`test_every_fc1_donor_country_spelling_is_mapped`).
* Group narratives and the outlier alert ignore the "Not recorded" (NULL) bucket and state its share separately; keep it that way for new report types.
* FD-7 relief (`entities.relief`, base `tables.ra`): approved (`status = 'Accepted'`) project x working area from `fd7_form_prokolpo_areas`, whose `*_name` columns hold geography **IDs as text** (multi-ID cells / `NF` → no district). Count relief where delivered, not at the NGO's address. Beneficiaries are unreliable ("as reported"). `fd_seven_distribution_details` is a cost breakdown without districts. `tests/test_relief.py` (demo) and `test_live_db.py` (MySQL) compare reports with a Python computation from the raw tables.
* Passport expiry (`fd9_passport_expiration_date`, varchar) is ISO for ~75% of rows; `''`/`NF`/text otherwise. An expiry on or before the issue date is a data-entry error and reads as unknown (`expert.passport_expiry`). Passport alerts count only experts whose approved stay is still running; `tests/test_passport.py` and `test_live_db.py` check them against an independent count.
* NGO name falls back to `organization_name`; donors come from `donor_organization_information` → `donors`; position is `fd9_offered_post`.
* English labels for districts/divisions/upazilas/NGO names come from the English DB columns (`label_col_en`); stored Bangla data (e.g. project names) stays Bangla in English reports.
* The demo seed (`app/db/demo_seed.py`) mimics these quirks on purpose; keep it in sync when you find new ones.

When one of these turns out wrong, fix it in YAML and update the README table.

## Don'ts

* Don't add dropdown/filter UIs. The point of the product is that text is the only input. (Output language is `?lang=en`, not a filter; the on-page switch was removed after SQA review.)
* Don't put the example chips, status bar, "যা বুঝেছি" chips or SQL panel back on the page (SQA, 2026-11-17). The page is title + question box + সাবমিট করুন + report, in Nikosh.
* Don't hard-code NGO names, districts or countries in Python. They come from the DB gazetteer.
* Don't widen `MAX_PHRASE` or the combo cap without a reason. The lexicon pass is O(tokens × 5 × variants).
* Don't send result rows, sample data or `.env` values to an LLM, and don't call the LLM from the typing debounce (`use_llm` is false there).
* Don't use aaizaql's `QueryEngine`, ChromaDB/embeddings, or its summarizer.
* Don't commit `.env` or `data/*.sqlite`.
