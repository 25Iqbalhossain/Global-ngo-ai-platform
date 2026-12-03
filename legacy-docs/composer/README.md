# NGO Report Composer

Type a question in Bangla, English or Banglish and get a report: KPI tiles, a written summary, insights, a chart and a table, plus the SQL that produced them.

```
"কক্সবাজারের এনজিওতে কর্মরত বিদেশী বিশেষজ্ঞদের তালিকা, প্রকল্প অনুসারে"
        │  rule-based parser (LLM only as optional fallback)
        ▼
{subject: expert, filter: district = কক্সবাজার, group: project, mode: grouped list}
        │  compiler + semantic layer
        ▼
SELECT ... FROM fd9_forms e LEFT JOIN fd_one_forms n ... WHERE ds.bn_name = :p0 ORDER BY c0
        │  MySQL / SQLite
        ▼
summary tiles · narrative · insights · grouped table
```

There are no dropdowns, and reports do not come from an AI model. The system is deterministic: a semantic layer (YAML) maps words to columns of `ngoaborangebd_db`, a parser turns text into a report spec, and a compiler turns the spec into parameterised SQL. An LLM can optionally be switched on as a fallback for questions the parser does not understand at all ([see below](#optional-llm-fallback-system-1--system-2)); it is off by default.

**Documentation:** [examples/](examples/README.md) (start here: one question followed through every stage, runnable with `python -m examples.walkthrough`) ·
[examples/AAIZAQL.md](examples/AAIZAQL.md) (how the optional LLM fallback uses aaizaql; offline demo `python -m examples.aaizaql_walkthrough`) ·
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (components, data flow, security, deployment) ·
[docs/DATA_MODEL.md](docs/DATA_MODEL.md) (tables, joins, report subjects, with diagrams) ·
[docs/API.md](docs/API.md) (every endpoint with `curl` examples and response reference).

---

## Quick start

Needs **Python 3.11+**. Three ways to run it: [manually](#run-manually-without-docker-or-make) (any OS),
with [`make`](#with-make-linux--macos) (Linux/macOS), or with [Docker](#docker).

* UI: <http://127.0.0.1:8000>
* API docs (Swagger): <http://127.0.0.1:8000/docs>

The demo database is **fictional** (invented NGOs, people and figures) but uses the real table and column names, so every generated SQL statement also runs on the production schema.

### Run manually (without Docker or make)

**Windows (PowerShell)**

```powershell
cd D:\ngo-report-composer
py -3.12 -m venv .venv                     # or: python -m venv .venv
.\.venv\Scripts\Activate.ps1               # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env                # first time only; then edit .env
python -m scripts.seed_demo                # creates data\demo.sqlite (demo data; skip for MySQL)
python -m uvicorn app.main:app --reload --port 8000
```

In `cmd.exe` activate with `.venv\Scripts\activate.bat` and copy with `copy .env.example .env`.

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env                       # first time only; then edit .env
python -m scripts.seed_demo                # creates data/demo.sqlite (demo data; skip for MySQL)
python -m uvicorn app.main:app --reload --port 8000
```

Open <http://127.0.0.1:8000>. Stop with `Ctrl+C`. Next time only activate the venv and run the last line.

| Task | Command (venv active) |
|---|---|
| Run tests | `python -m pytest` |
| Recreate the demo DB | `python -m scripts.seed_demo` |
| Serve on the network, no autoreload | `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2` |
| Use the real MySQL DB | set `DATABASE_URL` in `.env` ([below](#connecting-to-the-real-database-mysql)), restart |
| Enable the optional LLM fallback | `python -m pip install -r requirements-llm.txt`, set `LLM_ENABLED=true` in `.env` ([below](#optional-llm-fallback-system-1--system-2)), restart |

`.env` is read at start-up, so restart the server after changing it. Variables set in the shell override `.env`
(PowerShell: `$env:DATABASE_URL="sqlite:///data/demo.sqlite"`).

### With make (Linux / macOS)

```bash
python3 -m venv .venv && source .venv/bin/activate
make install          # pip install -r requirements-dev.txt
cp .env.example .env
make dev              # seeds data/demo.sqlite, then serves http://127.0.0.1:8000
make test
```

### Docker

```bash
cp .env.example .env      # set DATABASE_URL if you want real data
make up                   # docker compose up -d --build  → 127.0.0.1:8000
```

The image seeds the demo SQLite at build time. Point `DATABASE_URL` to MySQL to use real data.
The LLM fallback is not installed in the image by default; set `WITH_LLM: "true"` under `build.args` in
`docker-compose.yml` (or `docker build --build-arg WITH_LLM=true .`) before using `LLM_ENABLED=true`.
From inside the container a host Ollama is `LLM_BASE_URL=http://host.docker.internal:11434` (with the
`extra_hosts` line in `docker-compose.yml`).

---

## Configuration (`.env`)

All settings come from environment variables or `.env` (template: `.env.example`). Restart after changing them.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/demo.sqlite` | SQLAlchemy URL. MySQL: `mysql+pymysql://user:pass@host:3306/ngoaborangebd_db?charset=utf8mb4` |
| `MAX_ROWS` | `500` | row cap for list reports |
| `QUERY_TIMEOUT_MS` | `8000` | MySQL `MAX_EXECUTION_TIME` per statement |
| `CORS_ORIGINS` | `*` | comma-separated origins allowed to call the API |
| `ADMIN_TOKEN` | empty | enables `POST /api/admin/reload` (header `X-Admin-Token`) |
| `SERVE_FRONTEND` | `true` | serve `frontend/` at `/` |
| `LOG_LEVEL` | `INFO` | Python log level (also applies to aaizaql's logs) |
| `LLM_ENABLED` | `false` | optional LLM fallback ([below](#optional-llm-fallback-system-1--system-2)) |
| `LLM_PROVIDER` | `ollama` | `ollama` · `openai` · `groq` · `claude` · `gemini` · `mistral` · `deepseek` · `perplexity` |
| `LLM_MODEL` | empty | empty = aaizaql's default for the provider (ollama: `llama3`, openai: `gpt-4o`) |
| `LLM_API_KEY` | empty | cloud providers only; never logged or shown in errors |
| `LLM_BASE_URL` | `http://localhost:11434` | Ollama server |
| `LLM_TIMEOUT_SECONDS` | `30` | per LLM call |
| `LLM_MAX_RETRIES` | `2` | self-correction rounds after a database error |
| `LLM_MAX_ROWS` | `200` | row cap around LLM-written SQL |
| `LLM_EXAMPLES` | `3` | few-shot examples per prompt |

The report language (বাংলা / English) is not a server setting: each request chooses it (`lang`), and the UI remembers the reader's choice.

---

## Connecting to the real database (MySQL)

1. Create a **read-only** user:
   ```sql
   CREATE USER 'report_ro'@'%' IDENTIFIED BY '…';
   GRANT SELECT ON ngoaborangebd_db.* TO 'report_ro'@'%';
   ```
2. In `.env`:
   ```
   DATABASE_URL=mysql+pymysql://report_ro:…@127.0.0.1:3306/ngoaborangebd_db?charset=utf8mb4
   ```
   `charset=utf8mb4` is required because some derived fields compare Bangla string literals.
3. Each connection runs `SET SESSION MAX_EXECUTION_TIME` (`QUERY_TIMEOUT_MS`) and `SET SESSION TRANSACTION READ ONLY`.
4. **Check the assumptions** in the next section against real data before trusting the numbers.

### Schema assumptions to verify

Run `python -m pytest` (or `make test`) with `DATABASE_URL` pointing at MySQL to check these against real data (`tests/test_live_db.py`; skipped otherwise). Which tables are used and how they join: [docs/DATA_MODEL.md](docs/DATA_MODEL.md).

| Area | Assumption | Where to change |
|---|---|---|
| NGO status | Verified: `status` is `Accepted`/`Ongoing`/`Submitted` (no `cancelled` yet, still handled). Ongoing+Submitted = প্রক্রিয়াধীন; Accepted without `reg_end_date` = মেয়াদ অজানা; otherwise সক্রিয়/মেয়াদোত্তীর্ণ by `reg_end_date` | `fields.ngo.status`, `entities.ngo.summary` |
| Women-led NGO | `LOWER(fd_one_forms.gender) = 'female'` (gender of the head). Verified on real DB: stored lowercase and filled for only 35 of 2,834 NGOs, so the narrative states the coverage | `fields.ngo.head_gender`, `entities.ngo.summary` |
| Expert sex | `fd9_male_or_female` mixes `MALE`/`FEMALE`, `পুরুষ`/`নারী` and blanks (verified on real DB); normalised to Male/Female | `fields.expert.sex`, `entities.expert.summary` |
| NGO type values | `ngo_type` stores `Local` / `Foreign` (verified on real DB) | `fields.ngo.type.values` |
| Expert stay / visa | Verified: `fd9_one_forms` matches 0 experts, so it is not joined. The approved period comes from `fd9_forms.fd9_extension_date_new` (start) .. `fd9_extension_date` (end) | `fields.expert.appointment`, `expert.stay_to`, expert insights |
| Expert application type | Verified: `fd9_date_of_appointment` is not a date; it holds `NEW`/`EXTENTION`/`REPLACE`/`ONGOING`/`নতুন` | `fields.expert.app_type` |
| Expert position | Verified: `fd9_offered_post_name` is mostly empty/junk; `fd9_offered_post` holds the designations | `fields.expert.position`, `gazetteer` |
| Expert ↔ project | `fd9_name_of_proposed_project_name` is free text, not an FK to `fd6_forms` | `fields.expert.project` |
| Dates | Verified: `fd_one_forms.reg_*` are real `DATE` columns; `fd6_forms` dates are text, mostly `M/D/YYYY` with some `D/M/YYYY`, ISO and junk. Text dates go through `{date:col}` (ISO, else D/M when the first number > 12, else M/D; junk → NULL). `1/7/2024` reads as 7 Jan | `{date:}` in `core/dialects.py`; project fields |
| NGO name | Verified: `organization_name_ban` is empty for 2,797 of 2,834; falls back to `organization_name` | `fields.ngo.name`, `gazetteer` |
| Project donor | Verified: `fd6_forms.donor_organization_name` is always NULL. Donors: `donor_organization_information` (per project × donor × budget year) → `donors.name`. Filter = any donor (`filter_expr`); column/grouping = first-listed donor (derived table `dn`) | `fields.project.donor`, `tables.dn` |
| Nationality / origin | Verified: free text (`American`, `USA`, `আমেরিকান`, `Deutsch`, form labels …). Normalised to `countries.country_name_english` by `app/semantic/country_map.yaml` (case, trailing punctuation and both Unicode forms of য়/ড়/ঢ় ignored; junk → empty; unknown spellings pass through and fail `tests/test_live_db.py`). Before: 19 of 475 experts matched a country; now 435 (40 have no usable value) | `country_map.yaml`, `value_map: country` on `expert.country`, `ngo.origin` |
| Sector-wise expenditure | Verified: sector = `subject_id` (varchar) on `fd6_forms`, `fd7_forms`, `fc1_forms` → `project_subjects` (37 sectors). Combined in `tables.sx`: approved FD-6 projects (budget, `status = 'Accepted'`: 2,139 of 2,228), approved FD-7 relief (sum of area allocations, same as the relief report) and all FC-1 donations (amount, commas stripped): 4,252 items, Tk 25,891.6 crore. These are approved / proposed budgets: actual spending by sector (FD-4.1 audit) has only 5 rows. Cells listing several sectors ('7,5,1') show once as "Multiple sectors" (money not split); in the real DB those are all unapproved applications except 2 FC-1 rows. 121 items have no sector. `project_subjects.name_bn` is empty or English for 23 of 37, so Bangla labels live in `fields.spend.sector` (`test_every_used_sector_has_a_bangla_label`) | `tables.sx`, `entities.spend`, `fields.spend.*` |
| FD-8 registration renewal | Verified: `ngo_renew_infos` has ~21 rows, so renewal status comes from `fd_one_forms.reg_end_date` (registered NGOs with an end date: 2,664). Expired 2,216, of which 2,210 have no renewal application in the system: renewals are probably done outside the system and the end date is not updated. Expiring soon = within 90 days, urgent = 30 days (the BA design does not define them). Last renewal = latest `ngo_renew_infos.created_at` | `tables.rn`, `tables.rl`, `entities.renewal` |
| FD-6 project areas | Verified: `fd6_form_prokolpo_areas` (IDs as text) covers 953 of 2,139 approved projects. Rows repeat per project year with the same beneficiaries (1,630 of 1,892 repeated places) and 580 groups are exact duplicate uploads, so: one row per project x place, allocation = sum of distinct yearly rows, beneficiaries = largest yearly figure (3.87 crore instead of 7.2 crore summed). The men / women / children split is filled on 138 of 10,890 rows (none for approved projects) | `tables.pa`, `tables.pb`, `entities.parea` |
| FD-6 SDG and main sector | Verified: SDGs in `s_d_g_development_goals` (type `fd6`, `fc1_form_id` = FD-6 id; goal `'3'` or `'["3"]'`), 1,442 of 2,139 approved projects have one. Main sector = `subject_id` → `project_subjects` (same words as sector expenditure). Sub-sectors (`sub_sector_activities`) cover 48 projects and are not included | `tables.sg`, `tables.sl`, `fields.project.sdg`, `fields.project.sector` |
| Project district | Project division / district / upazila = the project's working areas (`fd6_form_prokolpo_areas`), like the Laravel FD-6 report; 1,001 of 2,228 projects have area rows, the rest show as "Not recorded". A project in several districts counts in each. "এনজিওর জেলা অনুসারে প্রকল্প" groups by the NGO's office district | `fields.project.district`, `tables.ad` |
| FD-1 registration number | `final_registration_number` (certificate number, 2,800 rows) first, then `registration_number_given_by_admin`; founding date `primary_organization_date` is filled for 26 NGOs | `fields.ngo.reg_no`, `fields.ngo.founded` |
| FD-2 fund releases | Verified: FD-2s live in three tables (`fd2_forms` for FD-6 projects 3,175, `fd2_form_for_fd7_forms` 927, `fd2_form_for_fc1_forms` 979) and are combined in `tables.fr`. 206 exact duplicates (same source, parent, amount, year label, release text) are removed. Amount = proposed release (BDT). No usable status (`Review` for every FD-6 FD-2). Project year (`১ম বছর` …) is free text with ~400 concatenated labels, cleaned by `fd2_year_map.yaml` (unreadable → "Not recorded"). Release dates exist for 1,807 of 4,875, so figures by year are partial. FC-1 FD-2s take the NGO from the FC-1 application (their own `fd_one_form_id` matches in 2 of 979). 305 FD-6 projects' FD-2s add up to more than the approved budget (+5%): flagged as an alert. Last-year achievements are empty in 99.9% of `fd2_all_form_last_year_details`: not used | `tables.fr`, `tables.fb`, `entities.fd2`, `fd2_year_map.yaml` |
| FC-1 donations | Verified: one row per `fc1_forms` application (1,282). No approval status exists (`status` NULL for 1,280, `dg_approval` always 0), so all count. Amount = `total_amount` (varchar: commas such as `1,23,456`, which MySQL would cast to 1, are stripped; `NF` → 0); the BDT / foreign-currency columns are empty. `ngo_district` is always empty, so district = the NGO's registered district. Donors are only in `donation_receive_details` → `donors` (534 of 1,282 applications; a new donor row per line, names as typed, some are addresses), so donor and donor-country figures use the first-listed donor and are partial (~63% of the amount has no donor). Donor country goes through `country_map.yaml`. Approval years 2919/2924 and a 1900 start date read as unknown | `tables.fc`, `tables.fx`, `entities.donation`, `fields.donation.*` |
| FD-7 relief | Verified: relief is counted per working area in `fd7_form_prokolpo_areas` (2,247 rows), only for `fd7_forms.status = 'Accepted'` (831 of 850). Its `division_name` / `district_name` / `upozila_name` hold **IDs as text** (all valid; division consistent 2,190/2,190, upazila 2,111/2,151). Area budgets add up to the project cost. Relief is counted where it is delivered (only 100 of 1,845 areas are in the NGO's own district). A cell with several IDs (`1,2`) or `NF` has no district ("Not recorded"). About 65 approved projects have no area rows and are not in district reports. Beneficiaries per area are unreliable (median 0, one area 19.8 million) and are labelled "as reported". `fd_seven_distribution_details` is a cost breakdown, district empty in 2,746 of 2,827 rows: not used | `tables.ra`, `entities.relief`, `fields.relief.*` |
| Passport expiry | Verified: `fd9_passport_expiration_date` is varchar; ISO for 358 of 475, else empty / `NF` / a Bangla text date. 15 expiries are on or before the issue date (one says 1935, 14 equal the issue date) and are read as unknown. Alerts count only experts whose approved stay is still running (a passport that expired after the stay ended needs no action) | `fields.expert.passport_expiry`, `expert.passport_status`, expert insights |
| `countries` table | Verified: 575 rows with duplicates (South Korea ×6, Wales/Zambia/Zimbabwe ×3); South Korea has ISO code `KP` (North Korea's). Harmless for reports, worth fixing at the source | — |

All of these live in `app/semantic/semantic_layer.yaml`. No Python changes are needed.

---

## What you can type

| Pattern | Example | Becomes |
|---|---|---|
| Subject | বিশেষজ্ঞ, এনজিও, প্রকল্প, experts | which table the report is about |
| Value | ঢাকার, কক্সবাজার, চীনা, নারী, সক্রিয়, USAID | `WHERE field = value` |
| Qualified value | ঢাকা **জেলার** / ঢাকা **বিভাগের** | picks district vs division |
| Negation | চীন ও ভারত **বাদে** | `NOT IN (...)` |
| Grouping | দেশ **অনুসারে**, **by** position, **কোন** দেশ, জেলা**ভিত্তিক** | `GROUP BY` + bar chart |
| Two groups | জেলা ও লিঙ্গ অনুসারে | pivot table with heat shading |
| Time bucket | বছর অনুসারে, মাস অনুসারে | `GROUP BY YEAR(date)` + column chart |
| Measure | কতজন, গড় বয়স, মোট বাজেট, সর্বোচ্চ | `COUNT / AVG / SUM / MAX` |
| Comparison | ৫০ বছরের **বেশি** বয়সী, ১০ কোটির বেশি বাজেট | `age > 50`, `budget > 100000000` |
| Top N | শীর্ষ ৫, top 10 | `ORDER BY … DESC LIMIT n` |
| Ranking | শীর্ষ ১০ দাতা মোট বাজেট অনুসারে, top 10 districts by number of NGOs | group by the ranked field, order by the measure |
| English word order | experts older than 50, budget over 10 crore, NGOs by division and type | same as the Bangla forms |
| Date range | ০১-০১-২০২৫ থেকে ৩০-০৬-২০২৫, ২০২৪ সালে, ২০২৩ থেকে ২০২৫ | `date BETWEEN` |
| Relative time | গত ৬ মাস, গত বছর, এই বছর, জানুয়ারি ২০২৫ | computed range |
| Year comparison | ২০২৪ বনাম ২০২৫ | range + group by year |
| Expiry | আগামী ৬০ দিনে মেয়াদ শেষ হবে | window on the subject's expiry field |
| Sector-wise expenditure | খাত অনুসারে ব্যয়, খাত ও উৎস অনুসারে ব্যয়, স্বাস্থ্য খাতে জেলা অনুসারে ব্যয়, খাত অনুসারে ত্রাণের ব্যয়, শিক্ষা খাতের ব্যয় তালিকা, sector wise expenditure, expenditure by sector and year | Approved budget by sector across FD-6 projects, FD-7 relief and FC-1 donations; by source, NGO district, approval year |
| FD-8 renewal (BA design) | এফডি-৮ নবায়ন তথ্য, নবায়ন অবস্থা অনুসারে নিবন্ধন নবায়ন, আসন্ন মেয়াদ শেষ নিবন্ধন নবায়ন, renewal dashboard, renewals expiring soon | Expired / expiring in 90 days / urgent (30 days), days to expiry, last renewal application |
| FD-6 project report (BA design) | প্রকল্প তালিকা, বিভাগ অনুসারে প্রকল্প এলাকা, কক্সবাজারের প্রকল্প এলাকা, এসডিজি অনুসারে প্রকল্প, এসডিজি ৩ প্রকল্প, মূল খাত অনুসারে প্রকল্প, স্বাস্থ্য খাতের প্রকল্প, projects by SDG | Where projects work (division / district / upazila), area allocation, beneficiaries, SDG, main sector |
| FD-2 fund releases | উৎস অনুসারে অর্থছাড়ের পরিমাণ, জেলা অনুসারে অর্থছাড়ের পরিমাণ, ত্রাণের অর্থছাড় তালিকা, FD-2 releases by project year, fund release by district | FD-2 release requests by source (FD-6 / FD-7 / FC-1), NGO district, project year, release year |
| FC-1 donations | শীর্ষ ১০ দাতা দেশ অনুদানের পরিমাণ অনুসারে, জেলা অনুসারে এককালীন অনুদানের পরিমাণ, বছর অনুসারে অনুদানের পরিমাণ, top 10 donor countries by donation amount, donations from USA | one-time foreign donations by donor country, NGO district, year |
| FD-7 relief | জেলা অনুসারে ত্রাণ বরাদ্দ, শীর্ষ ১০ জেলা ত্রাণ বরাদ্দ অনুসারে, কক্সবাজারের ত্রাণ প্রকল্প তালিকা, relief by district, top 10 districts by relief budget, relief projects in Cox's Bazar by upazila | approved FD-7 relief by working area (district, upazila, year) |
| Passport | পাসপোর্টের অবস্থা অনুসারে, আগামী ৯০ দিনে পাসপোর্টের মেয়াদ শেষ হবে, experts whose passport expires in the next 90 days, expired passport | passport expiry date / status (valid, expired, unknown) |
| Columns | বিশেষজ্ঞদের নাম, দেশ ও পাসপোর্ট | only those columns |
| List intent + group | …তালিকা, প্রকল্প অনুসারে | grouped list (like form report ৩৩) |
| Management summary | সারসংক্ষেপ, ঢাকা জেলার সারসংক্ষেপ, summary 2025, NGO summary | one-page overview (below) |

The parser strips inflections (ঢাকার → ঢাকা, বিশেষজ্ঞদের → বিশেষজ্ঞ, এনজিওতে → এনজিও), splits compounds (দেশভিত্তিক), handles Bangla digits, and tolerates one-letter typos in English words (chittagng → Chattogram).

The page ("অ্যানালিটিক রিপোর্ট", font Nikosh, self-hosted in `frontend/assets/fonts/`) has only the question box, a **সাবমিট করুন** button (Enter does the same) and the report. It colours every recognised word and puts a dotted underline under words it did not understand. The example chips, status bar, "যা বুঝেছি" chips and SQL panel were removed after SQA review (2026-11-17); the API still returns `chips` and `sql`.

A list table shows only what the question asks for: the entity's `list_columns` (name, reg. no.) plus the fields the question mentions (filters, comparisons, time window, ranking field, a field word such as "পাসপোর্টের মেয়াদ"). "দেশি এনজিওর তালিকা" → reg. no., name, type. Naming columns ("এনজিওর নাম, জেলা ও বাজেট") lists exactly those.

Reports are in Bangla; open the page with `?lang=en` for English. It changes only how the report is written; a question can be typed in Bangla, English or Banglish either way.

---

### Management summary (overview)

"সারসংক্ষেপ", "summary", "overview" or "dashboard", optionally with filters or a period
("ঢাকা জেলার সারসংক্ষেপ", "২০২৫ সালের সারসংক্ষেপ", "foreign expert summary"), returns one page:

* **KPI tiles** across NGOs, projects, foreign experts, FD-7 relief, FC-1 donations, FD-2 fund releases and sector expenditure (summary items marked `overview:` in `semantic_layer.yaml`);
* a **narrative** per entity and every entity's **alerts** (insights);
* **analysis sections** from `overview.sections` in `semantic_layer.yaml`: registration status, local vs foreign
  NGOs by division, registration trend, project budget by year, top donors, top districts by beneficiaries,
  experts' top countries, stay validity and positions.

Each section is an ordinary question answered by the same rule engine, with the user's filters and period
appended. Its **বিস্তারিত / Details** button opens that question as a full report, so the summary and the
details always agree (`tests/test_examples.py` checks this). Naming an entity ("NGO summary") limits the page
to it. Groups with no stored value appear as "উল্লেখ নেই / Not recorded" (e.g. project budget with no donor). That bucket is shown in tables and charts, but the narrative never calls it the leader or an outlier; it states its share separately ("44% has no recorded donor").

To add a section, add a line under `overview.sections` with `entity`, `q` (any question the parser understands),
`title`, `title_en` and optional `rows`.

Example questions in the UI are grouped into tabs (সারসংক্ষেপ, ব্যবস্থাপনা বিশ্লেষণ, বিস্তারিত তালিকা, English)
from `example_groups` in `language_bn.yaml`. Every example must parse with no unknown word and build without
error in both languages (`tests/test_examples.py`).

---

## API

All endpoints are JSON. Swagger UI is at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | DB connectivity, dialect, lexicon size, `llm: {enabled, ready, provider, error}` |
| `GET` | `/api/examples` | example queries (from `language_bn.yaml`); `?grouped=true` returns the groups shown as tabs |
| `GET` | `/api/semantic` | every entity/field, its words and its MySQL expression |
| `POST` | `/api/parse` | `{text, lang?}` → spec, highlighted tokens, chips (no DB access) |
| `POST` | `/api/report` | `{text, lang?, use_llm?}` → full report (below); `lang` = `bn` (default) or `en`; `use_llm` allows the LLM fallback for this request |
| `POST` | `/api/admin/reload` | reload YAML + rebuild lexicon from DB; header `X-Admin-Token` |

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"}'

# same question, English report
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন", "lang":"en"}'
```

PowerShell: `Invoke-RestMethod http://127.0.0.1:8000/api/report -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes('{"text":"foreign experts by country","lang":"en"}'))`

**Report language.** `lang` only changes how the report is written (titles, chips, KPIs, narrative,
insights, table headers, values, numbers, dates, Tk lakh/crore). Parsing and SQL are identical, so a
Bangla question can produce an English report. English labels live next to the Bangla ones in
`semantic_layer.yaml` (`label_en`, `plural_en`, `value_labels_en`, `text_en`, gazetteer `label_col_en`);
`tests/test_report_lang.py` fails if one is missing. The UI shows Bangla reports; `/?lang=en` shows English ones.

Response (abridged):

```jsonc
{
  "text": "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন",
  "lang": "bn",
  "spec": {"subject": "expert", "mode": "group", "groups": [{"field": "expert.country"}],
           "measures": [{"fn": "count", "label": "বিদেশী বিশেষজ্ঞ সংখ্যা"}], "filters": [], "time": null,
           "unknown_words": []},
  "echo":  [{"start": 0, "end": 3, "kind": "field", "text": "দেশ"}, ...],   // UTF-16 offsets
  "chips": [{"kind": "group", "label": "গ্রুপ", "value": "দেশ", "spans": [[0, 3], [4, 11]]}, ...],
  "title": "দেশ অনুসারে বিদেশী বিশেষজ্ঞ সংখ্যা",
  "meta":  "কোনো শর্ত নেই, সব রেকর্ড",
  "kpis":  [{"label": "এনজিও", "value": "৭৫", "hero": false}, ...],
  "narrative": "মোট <b>২০৯ জন</b> বিদেশী বিশেষজ্ঞ পাওয়া গেছে, …",   // only <b>; values escaped
  "insights": [{"severity": "warn", "html": "…", "add": "আগামী ৩০ দিনে অবস্থানের মেয়াদ শেষ হবে"}],
  "body": {"type": "group", "rows": [{"label": "যুক্তরাজ্য", "values": [22], "display": ["২২"], "share": 10.5}, ...]},
  "sql":  {"executed_dialect": "sqlite", "mysql": [{"label": "মূল প্রশ্ন", "sql": "SELECT …"}], "executed": [...]},
  "error": null,
  "notice": null,
  "engine": "rules",          // "llm" when the optional fallback answered
  "llm_available": false      // true when LLM_ENABLED: the UI then offers "এআই দিয়ে চেষ্টা করুন"
}
```

With `"lang": "en"` the same report reads `"title": "Number of foreign experts by Country"`,
`"kpis": [{"label": "NGOs", "value": "75"}, …]`, `"narrative": "<b>209 foreign experts</b> found, …"`, values like
`Tk 1,355.2 crore` and dates as `dd-mm-yyyy` with ASCII digits.

`body.type` is one of `group`, `pivot`, `list`, `glist`, `none` (KPI-only, or nothing understood). When no word in the text is recognised (only function words, `তালিকা`, or unknown words), no SQL is run: `notice` holds a message in the report language, `chips`, `kpis`, `insights` and `sql.executed` are empty, and `body.type` is `none` (unless the LLM fallback is enabled and `use_llm` is true; then `engine` is `"llm"` and `body` is a `list`). Every display string is already formatted in the report language (Bangla: ০-৯, লাখ/কোটি; English: 0-9, lakh/crore; both dd-mm-yyyy), so another client (mobile app, Laravel Blade view) can render the response without extra logic.

To call the API from the existing Laravel admin, set `CORS_ORIGINS` to the admin's origin. You can also host `frontend/` anywhere and set `window.NGO_API_BASE = 'https://reports-api.example'` before `app.js` loads.

---

## Project structure

```
ngo-report-composer/
├── app/
│   ├── main.py                 FastAPI app factory, CORS, static frontend
│   ├── config.py               settings from env / .env
│   ├── api/
│   │   ├── routes.py           /api/* endpoints
│   │   └── schemas.py          request/response models
│   ├── core/                   the engine (pure Python, no web code)
│   │   ├── text.py             normalisation (NFC, Bangla digits), tokenizer, suffix variants
│   │   ├── timeparse.py        dates, ranges, relative time, "মেয়াদ শেষ হবে"
│   │   ├── lexicon.py          phrase → meaning table (YAML + DB gazetteer)
│   │   ├── parser.py           text → ReportSpec
│   │   ├── compiler.py         ReportSpec → parameterised SQL, join planner
│   │   ├── dialects.py         MySQL / SQLite date & number functions
│   │   ├── report.py           runs queries, builds narrative/insights/body JSON (bn/en), System 1/2 decision
│   │   ├── fallback.py         interface for the optional fallback (core never imports an LLM library)
│   │   ├── formatting.py       Bangla/English number, taka, date and label display (Loc)
│   │   ├── semantic.py         YAML loader + validation
│   │   └── engine.py           wiring + hot reload
│   ├── llm/
│   │   └── system2.py          optional LLM fallback built from aaizaql parts (LLM_ENABLED)
│   ├── db/
│   │   ├── database.py         SQLAlchemy read-only query layer
│   │   ├── sqlguard.py         sqlglot check: one read-only SELECT, no unsafe functions
│   │   └── demo_seed.py        fictional demo data generator
│   └── semantic/
│       ├── semantic_layer.yaml entities, fields, joins, summaries, insights, gazetteer (+ English labels)
│       ├── country_map.yaml    free-text nationality spellings → country names
│       └── language_bn.yaml    function words, suffixes, months, units, aliases, examples
├── frontend/                   plain HTML + CSS + JS, no build step
│   ├── index.html
│   └── assets/{app.js,styles.css}
├── docs/
│   ├── ARCHITECTURE.md         components, data flow, security, deployment
│   ├── DATA_MODEL.md           source tables, aliases / derived tables, joins, entities (diagrams)
│   └── API.md                  endpoints, curl examples, response reference
├── examples/                   walkthrough.py + README: how one question becomes a report (python -m examples.walkthrough);
│                               aaizaql_walkthrough.py + AAIZAQL.md: how the optional LLM fallback works
├── scripts/seed_demo.py        python -m scripts.seed_demo
├── tests/                      pytest (python -m pytest)
│   ├── test_text.py, test_parser.py, test_compiler.py, test_api.py, test_schema_quirks.py
│   ├── test_report_lang.py     English reports, label coverage, same SQL in both languages
│   ├── test_sqlguard.py        read-only guard: attacks refused, all generated SQL accepted
│   ├── test_llm_fallback.py    System 2 with a fake LLM (no network)
│   └── test_live_db.py         numbers vs hand-written SQL on the real MySQL (skipped without it)
├── requirements.txt            runtime
├── requirements-dev.txt        runtime + pytest
├── requirements-llm.txt        optional: aaizaql (pinned) + OpenAI SDK
├── Dockerfile, docker-compose.yml, Makefile, .env.example
├── README.md
└── CLAUDE.md                   guide for AI coding assistants working on this repo
```

---

## Extending (usually YAML only)

To see how a question is read before changing anything, run `python -m examples.walkthrough "<question>"` (see [examples/](examples/README.md)).

**Add a synonym.** Append it to the field's `synonyms` (or to a value list) in `semantic_layer.yaml`, then call `/api/admin/reload` or restart. Example: make "নাগরিক" mean nationality by adding it to `expert.country.synonyms`.

**Add a field.**
```yaml
fields:
  expert.marital:
    entity: expert
    label: বৈবাহিক অবস্থা
    label_en: Marital status
    expr: e.fd9_marital_status
    type: text
    synonyms: [বৈবাহিক অবস্থা, marital status]
    values: {Married: [বিবাহিত, married], Single: [অবিবাহিত, single]}
    value_labels: {Married: বিবাহিত, Single: অবিবাহিত}
    value_labels_en: {Married: Married, Single: Single}   # needed when a stored value is Bangla
```
Every label needs its English twin (`label_en`; `value_labels_en` for Bangla values; `text_en` on insights; `label_en` on summaries; `label_col_en` on a gazetteer with an English column). `tests/test_report_lang.py` fails when one is missing.
If the field needs a new table, add its alias under `tables` and a join under `edges`. The join planner finds the path automatically.

**Load values from the DB** (so names are recognised without listing them): add a `gazetteer` entry with the SQL to run.

**Add an insight**: add it under the entity's `insights`, either as a `where` list (count rows that match) or as a `select` (a single value), with `text` (Bangla) and `text_en` (English).

**Add an entity** (FD-7 relief, `entities.relief`, is a worked example): add an `entities` entry with its table alias, key, name/date/expiry fields, default columns and summary measures, then add its fields.

Every new phrase should get a test in `tests/test_parser.py`. New YAML expressions are also checked by the read-only guard; `tests/test_sqlguard.py` compiles every example in both dialects.

---

## Optional LLM fallback (System 1 / System 2)

Off by default. The rule-based engine is **System 1**: fast, deterministic, always tried first. When it
recognises nothing in a question and the user presses Enter or "এআই দিয়ে চেষ্টা করুন / Try with AI",
**System 2** ([aaizaql](https://pypi.org/project/aaizaql/0.2.3/)) asks an LLM to write SQL. Questions
System 1 understands never reach the LLM, and nothing is sent while typing.

```bash
python -m pip install -r requirements-llm.txt   # aaizaql 0.2.3 (pinned, reviewed) + OpenAI SDK
```

**Ollama** (local, private, free):

```bash
ollama pull llama3.1:8b
```
```ini
# .env
LLM_ENABLED=true
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b
```

**OpenAI** (paid API; receives the question, the schema description and example SQL, never data rows):

```ini
# .env
LLM_ENABLED=true
LLM_PROVIDER=openai
LLM_API_KEY=sk-...           # platform.openai.com → API keys; billing must be active
LLM_MODEL=                   # empty = gpt-4o
```

aaizaql 0.2.3 sends `max_tokens` and `temperature`; some newer OpenAI models reject those, so test before
switching away from `gpt-4o` / `gpt-4o-mini`. Other cloud providers work the same way but need their SDK
(`pip install groq`, `anthropic`, `google-genai`, `mistralai`).

Restart the server, then check `GET /api/health` → `"llm": {"enabled": true, "ready": true, "provider": "openai/gpt-4o"}`.
To try it, type something the rule parser does not recognise at all and press Enter (or "এআই দিয়ে চেষ্টা করুন").
If the call fails, the notice says why without exposing the key: `API key rejected (401): check LLM_API_KEY`,
`quota exhausted`, `rate limited (429)`, `model not found`, `timed out`, `cannot connect`.

How it is wired (`app/llm/system2.py`): aaizaql's providers, `SQLGenerator`, `SQLValidator` and
`SelfCorrector` are used, but not its `QueryEngine`:

* every LLM statement, including self-correction retries, runs through our `Database` →
  `sqlguard` → read-only session, wrapped in a row cap (`LLM_MAX_ROWS`); a guard refusal is final, not "corrected";
* the LLM sees the question, a schema/doc text generated from `semantic_layer.yaml`, and few-shot
  examples compiled by the rule engine. It never sees result rows (aaizaql's summarizer is not used);
* no ChromaDB/embeddings: retrieval is a static, offline context;
* the report is marked "AI-generated (verify)", shows the executed SQL, and `engine: "llm"` in the API.

`GET /api/health` shows `llm: {enabled, ready, provider, error}`. If the LLM setup is broken the service
keeps running rule-based only. With `LLM_ENABLED=false` aaizaql is not even imported.

Step-by-step explanation with six offline scenarios (fake LLM, no key needed): [examples/AAIZAQL.md](examples/AAIZAQL.md),
`python -m examples.aaizaql_walkthrough`.

Tests never call a real model: `tests/conftest.py` overrides the `LLM_*` values from your `.env`, and
`tests/test_llm_fallback.py` uses a scripted fake LLM.

---

## Security model

* User text never reaches SQL as code (System 1). The SQL text is assembled only from expressions declared in the YAML; every value (names, numbers, dates) is a bound parameter (`:p0`).
* With the optional LLM fallback on, an LLM writes SQL for questions System 1 did not understand. That SQL gets the same guard, read-only session and timeout, plus a row cap; a refusal is final. Questions are checked for prompt-injection patterns first, and result rows are never sent to the LLM.
* The DB session is read-only and has a statement timeout. Use a `SELECT`-only DB user anyway.
* Every statement is parsed with sqlglot before execution (`app/db/sqlguard.py`): exactly one `SELECT`/`WITH`/`UNION`, no write/DDL/`SET`/`PRAGMA`/`CALL`/`INTO`/`FOR UPDATE`, no `SLEEP`/`LOAD_FILE`/`load_extension`-style functions. Anything it cannot parse is refused (fail closed); verdicts are cached by SQL text.
* Input is limited to 500 characters; list results are capped at `MAX_ROWS`.
* The narrative and insight HTML contain only `<b>` tags; all dynamic values are escaped on the server.
* `/api/admin/reload` is disabled unless `ADMIN_TOKEN` is set.

---

## Limitations

* The parser understands what the YAML and gazetteer declare. It does not guess. Unknown words are shown to the user rather than silently dropped.
* "ঢাকার" on its own matches the division first. Write "ঢাকা জেলার" for the district.
* One subject per query. Questions that need sub-queries ("NGOs whose expert count grew more than 10%") need a predefined insight or a new report type.
* Bangla stemming is a suffix list, not a full morphological analyser. Add suffixes in `language_bn.yaml` when you find a missing inflection.
* English reports translate labels, numbers and dates, not stored data: a project name saved in Bangla stays Bangla.
* LLM answers (when enabled) are not deterministic, depend on the model, and come back as a plain table (no KPIs, chart or narrative). They are marked "AI-generated (verify)". aaizaql is alpha software; keep it pinned.
