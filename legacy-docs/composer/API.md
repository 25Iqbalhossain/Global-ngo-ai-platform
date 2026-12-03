# NGO Report Composer: API Reference

REST API for turning a Bangla / English / Banglish question into a ready-to-render report. All examples
below were run against the demo database (`python -m scripts.seed_demo`); numbers on the real database
differ. Architecture and data flow: [ARCHITECTURE.md](ARCHITECTURE.md); tables and subjects: [DATA_MODEL.md](DATA_MODEL.md). Runnable worked examples that show what
happens behind these endpoints: [examples/](../examples/README.md).

* **Base URL:** `http://127.0.0.1:8000` (local). Behind a proxy use your HTTPS origin.
* **Interactive docs:** Swagger UI at `/docs`, OpenAPI schema at `/openapi.json`.
* **Format:** JSON in and out, UTF-8. Responses carry `Content-Type: application/json; charset=utf-8`.
* **Authentication:** none for report endpoints (put the service on an internal network or behind your
  gateway). `POST /api/admin/reload` needs the `X-Admin-Token` header.
* **CORS:** origins from `CORS_ORIGINS` (default `*`); methods `GET`, `POST`.

## Contents

1. [Endpoints at a glance](#1-endpoints-at-a-glance)
2. [Sending Bangla text with curl (read this on Windows)](#2-sending-bangla-text-with-curl)
3. [GET /api/health](#3-get-apihealth)
4. [GET /api/examples](#4-get-apiexamples)
5. [GET /api/semantic](#5-get-apisemantic)
6. [POST /api/parse](#6-post-apiparse)
7. [POST /api/report](#7-post-apireport)
8. [POST /api/admin/reload](#8-post-apiadminreload)
9. [Report response reference](#9-report-response-reference)
10. [Errors and limits](#10-errors-and-limits)
11. [Client examples (JavaScript, PHP/Laravel, Python)](#11-client-examples)

---

## 1. Endpoints at a glance

| Method | Path | Purpose | DB access |
|---|---|---|---|
| `GET` | `/api/health` | Liveness, DB connectivity, dialect, lexicon size, LLM status | `SELECT 1` |
| `GET` | `/api/examples` | Example questions (flat list, or `?grouped=true` for UI tabs) | no |
| `GET` | `/api/semantic` | Every entity and field: words understood and the MySQL expression behind them | no |
| `POST` | `/api/parse` | How a question is understood (spec, highlighted tokens, chips). No SQL is run | no |
| `POST` | `/api/report` | Parse, compile, execute and return the full report | yes (read-only) |
| `POST` | `/api/admin/reload` | Reload YAML and rebuild the lexicon from the DB | yes (gazetteer) |

---

## 2. Sending Bangla text with curl

The JSON body must reach the server as UTF-8.

**Linux / macOS (bash, zsh):** inline JSON works:

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"}'
```

**Windows:** inline Bangla on the command line is **not** sent as UTF-8 by Git Bash or `cmd.exe`; the
server receives `?????` and the question is not understood. Put the body in a UTF-8 file and send it
with `--data-binary`:

```bash
# request.json (saved as UTF-8):  {"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন","lang":"en"}
curl.exe -s -X POST http://127.0.0.1:8000/api/report ^
  -H "Content-Type: application/json; charset=utf-8" ^
  --data-binary @request.json
```

(`^` continues a line in `cmd.exe`; use `` ` `` in PowerShell or `\` in Git Bash. In Windows PowerShell 5.1
`curl` is an alias of `Invoke-WebRequest`, so call `curl.exe` explicitly.)

**Windows PowerShell:** encode the body as UTF-8 bytes:

```powershell
$body = @{ text = "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"; lang = "en" } | ConvertTo-Json -Compress
Invoke-RestMethod http://127.0.0.1:8000/api/report -Method Post `
  -ContentType "application/json; charset=utf-8" `
  -Body ([Text.Encoding]::UTF8.GetBytes($body))
```

Save `.ps1` files containing Bangla as UTF-8 with BOM so PowerShell 5.1 reads them correctly.

English questions (`"text":"top 10 donors by total budget"`) work inline everywhere.

The remaining examples use bash syntax; on Windows send the same JSON with `--data-binary @file.json`.

---

## 3. GET /api/health

Service status. Use it for load-balancer and container health checks.

```bash
curl -s http://127.0.0.1:8000/api/health
```

```json
{
  "status": "ok",
  "db": true,
  "dialect": "sqlite",
  "lexicon_phrases": 994,
  "llm": {"enabled": false, "ready": false, "provider": null, "error": null}
}
```

| Field | Type | Meaning |
|---|---|---|
| `status` | string | Always `"ok"` when the process answers |
| `db` | bool | `SELECT 1` succeeded |
| `dialect` | string | `mysql` or `sqlite` |
| `lexicon_phrases` | int | Phrases the parser knows (YAML words + DB gazetteer) |
| `llm.enabled` | bool | `LLM_ENABLED=true` in the configuration |
| `llm.ready` | bool | The fallback was built (package installed, provider configured) |
| `llm.provider` | string \| null | e.g. `"openai/gpt-4o"`, `"ollama/llama3.1:8b"` |
| `llm.error` | string \| null | Why the fallback could not be built; the service then runs rule-based only |

---

## 4. GET /api/examples

Example questions, as shown in the UI.

```bash
curl -s http://127.0.0.1:8000/api/examples                 # flat list (45 items)
curl -s "http://127.0.0.1:8000/api/examples?grouped=true"   # groups (UI tabs)
```

| Query parameter | Type | Default | Meaning |
|---|---|---|---|
| `grouped` | bool | `false` | Return the groups instead of a flat list |

Grouped response (items abridged):

```json
[
  {"id": "summary",  "label": "সারসংক্ষেপ",          "label_en": "Summary",             "items": ["সারসংক্ষেপ", "ঢাকা জেলার সারসংক্ষেপ", "…"]},
  {"id": "analysis", "label": "ব্যবস্থাপনা বিশ্লেষণ",     "label_en": "Management analysis", "items": ["শীর্ষ ১০ দাতা মোট বাজেট অনুসারে", "…"]},
  {"id": "details",  "label": "বিস্তারিত তালিকা",        "label_en": "Detailed lists",      "items": ["আগামী ৬০ দিনে অবস্থানের মেয়াদ শেষ হবে এমন বিশেষজ্ঞ", "…"]},
  {"id": "english",  "label": "English",             "label_en": "English",             "items": ["management summary", "top 10 donors by total budget", "…"]}
]
```

Groups come from `example_groups` in `app/semantic/language_bn.yaml`.

---

## 5. GET /api/semantic

What the parser understands and which SQL each word maps to (useful for analysts and for debugging).

```bash
curl -s http://127.0.0.1:8000/api/semantic
```

Response (abridged):

```json
{
  "entities": {
    "expert": {"label": "বিদেশী বিশেষজ্ঞ", "table": "fd9_forms",
               "synonyms": ["বিদেশী বিশেষজ্ঞ", "বিশেষজ্ঞ", "foreign expert", "experts", "…"]}
  },
  "fields": {
    "expert.sex": {
      "entity": "expert", "label": "লিঙ্গ", "type": "text",
      "synonyms": ["লিঙ্গ", "sex", "gender"],
      "values": {"Male": "পুরুষ", "Female": "নারী"},
      "sql_mysql": "CASE WHEN UPPER(e.fd9_male_or_female) IN ('MALE', 'M', 'পুরুষ') THEN 'Male' WHEN … END"
    }
  }
}
```

The table aliases in `sql_mysql` (`e`, `n`, `p`, `pa`, …), the tables behind them and what each entity
counts are explained in [DATA_MODEL.md](DATA_MODEL.md) (with two pictures at the top).

---

## 6. POST /api/parse

Shows how a question is understood. No SQL is executed. Use it to debug a misunderstood question or to
build an "understood as" preview.

Locally, `python -m examples.walkthrough "<question>"` prints the same understanding step by step (tokens, time,
tags, spec), plus the generated SQL and the final report ([examples/README.md](../examples/README.md)).

### Request

```json
{"text": "ঢাকার নারী বিশেষজ্ঞ", "lang": "en"}
```

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `text` | string (≤ 500 chars) | yes | | The question, in Bangla, English or Banglish |
| `lang` | `"bn"` \| `"en"` | no | `"bn"` | Language of labels in `chips` and `spec` |
| `use_llm` | bool | no | `false` | Ignored by `/api/parse` |

```bash
curl -s -X POST http://127.0.0.1:8000/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"text":"ঢাকার নারী বিশেষজ্ঞ","lang":"en"}'
```

### Response

```json
{
  "text": "ঢাকার নারী বিশেষজ্ঞ",
  "lang": "en",
  "spec": {
    "subject": "expert", "subject_inferred": false, "mode": "list",
    "filters": [
      {"field": "ngo.division", "op": "in", "values": ["ঢাকা"],  "labels": ["Dhaka"]},
      {"field": "expert.sex",   "op": "in", "values": ["Female"], "labels": ["Female"]}
    ],
    "groups": [], "measures": [], "time": null,
    "columns": ["expert.name", "expert.country", "expert.passport", "expert.age", "…"],
    "top": null, "order_by": null, "unknown_words": []
  },
  "echo": [
    {"start": 0,  "end": 5,  "kind": "value",  "text": "ঢাকার"},
    {"start": 6,  "end": 10, "kind": "value",  "text": "নারী"},
    {"start": 11, "end": 19, "kind": "entity", "text": "বিশেষজ্ঞ"}
  ],
  "chips": [
    {"kind": "entity", "label": "Subject",     "value": "Foreign expert", "spans": []},
    {"kind": "value",  "label": "Division",    "value": "Dhaka",          "spans": [[0, 5]]},
    {"kind": "value",  "label": "Sex",         "value": "Female",         "spans": [[6, 10]]},
    {"kind": "field",  "label": "Report type", "value": "List",           "spans": []}
  ]
}
```

`spec`, `echo` and `chips` are described in [section 9](#9-report-response-reference).

---

## 7. POST /api/report

Parses the question, compiles parameterised SQL, runs it read-only and returns a complete report.

### Request

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `text` | string (≤ 500 chars) | yes | | The question |
| `lang` | `"bn"` \| `"en"` | no | `"bn"` | **Report** language (titles, labels, numbers, dates, narrative). Does not affect parsing or SQL. |
| `use_llm` | bool | no | `false` | Allow the optional LLM fallback for this request. Only used when `LLM_ENABLED=true` **and** the rules understood nothing. |

The HTTP status is `200` for every report, including "not understood" (`notice`) and database errors
(`error`). Validation problems return `422` (see [section 10](#10-errors-and-limits)).

### 7.1 Grouped report (bar chart + table), Bangla

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন"}'
```

```jsonc
{
  "text": "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন",
  "lang": "bn",
  "spec": {"subject": "expert", "mode": "group",
           "groups": [{"field": "expert.country", "date_field": null}],
           "measures": [{"fn": "count", "field": null, "label": "বিদেশী বিশেষজ্ঞ সংখ্যা"}], "…": "…"},
  "echo": [{"start": 0, "end": 3, "kind": "field", "text": "দেশ"},
           {"start": 4, "end": 11, "kind": "group", "text": "অনুসারে"},
           {"start": 12, "end": 27, "kind": "entity", "text": "বিদেশী বিশেষজ্ঞ"}, "…"],
  "chips": [{"kind": "entity", "label": "বিষয়", "value": "বিদেশী বিশেষজ্ঞ", "spans": []},
            {"kind": "group", "label": "গ্রুপ", "value": "দেশ", "spans": [[0, 3], [4, 11]]}, "…"],
  "title": "দেশ অনুসারে বিদেশী বিশেষজ্ঞ সংখ্যা",
  "meta": "কোনো শর্ত নেই, সব রেকর্ড",
  "kpis": [{"label": "এনজিও", "value": "৮০", "unit": "", "hero": false},
           {"label": "প্রকল্প", "value": "১০৮", "unit": "", "hero": false}, "…"],
  "narrative": "মোট <b>২০৬ জন</b> বিদেশী বিশেষজ্ঞ পাওয়া গেছে, ৮০টি এনজিওর ১০৮টি প্রকল্পে, ২২টি দেশ থেকে (পুরুষ ১২৭, নারী ৭২)। দেশ অনুসারে শীর্ষে <b>জাপান</b> (২৩, মোটের ১১.২%)। শীর্ষ ৩টি মিলে ২৯.১%।",
  "insights": [
    {"severity": "warn", "html": "<b>৫ জনের</b> অনুমোদিত মেয়াদ আগামী ৩০ দিনের মধ্যে শেষ হবে।", "add": "আগামী ৩০ দিনে অবস্থানের মেয়াদ শেষ হবে"},
    {"severity": "crit", "html": "<b>১০৭ জনের</b> অনুমোদিত মেয়াদ শেষ হয়ে গেছে। নবায়ন বা প্রস্থান যাচাই দরকার।", "add": "অবস্থানের মেয়াদোত্তীর্ণ"}, "…"
  ],
  "body": {
    "type": "group", "group_label": "দেশ", "grain": null, "show_share": true,
    "measures": [{"label": "বিদেশী বিশেষজ্ঞ সংখ্যা", "money": false}],
    "rows": [
      {"key": "Japan", "label": "জাপান", "values": [23.0], "display": ["২৩"], "share": 11.17, "partial": false},
      {"key": "United Kingdom", "label": "যুক্তরাজ্য", "values": [19.0], "display": ["১৯"], "share": 9.22, "partial": false}, "…"
    ]
  },
  "sql": {"executed_dialect": "sqlite",
          "mysql":    [{"label": "মূল প্রশ্ন", "sql": "SELECT … FROM fd9_forms e GROUP BY g0 ORDER BY m0 DESC"},
                       {"label": "সারাংশ", "sql": "SELECT COUNT(DISTINCT e.fd_one_form_id) AS s0, …"}, "…"],
          "executed": ["… same, in the executing dialect …"]},
  "error": null,
  "notice": null,
  "engine": "rules",
  "llm_available": false
}
```

### 7.2 Same question, English report

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন","lang":"en"}'
```

Only presentation changes; `spec` and the SQL are identical:

```jsonc
{
  "title": "Number of foreign experts by Country",
  "meta": "No conditions, all records",
  "kpis": [{"label": "NGOs", "value": "80"}, {"label": "Projects", "value": "108"}, {"label": "Countries", "value": "22"}, "…"],
  "narrative": "<b>206 foreign experts</b> found, in 108 projects of 80 NGOs, from 22 countries (male 127, female 72). By Country, <b>Japan</b> leads (23, 11.2% of the total). The top 3 together make up 29.1%.",
  "insights": [{"severity": "crit", "html": "Experts past their approved stay: <b>107</b>. Check for renewal or departure.", "add": "অবস্থানের মেয়াদোত্তীর্ণ"}, "…"],
  "body": {"type": "group", "group_label": "Country",
           "rows": [{"key": "Japan", "label": "Japan", "values": [23.0], "display": ["23"], "share": 11.17}, "…"]},
  "sql": {"mysql": [{"label": "Main query", "sql": "…"}, {"label": "Summary", "sql": "…"}]}
}
```

### 7.3 Ranking (top N)

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"top 5 donors by total budget","lang":"en"}'
```

```jsonc
{
  "title": "Top 5: Total budget by Donor",
  "spec": {"subject": "project", "subject_inferred": true, "mode": "group", "top": 5,
           "groups": [{"field": "project.donor"}], "measures": [{"fn": "sum", "field": "project.budget", "label": "Total budget"}]},
  "body": {"type": "group", "group_label": "Donor", "measures": [{"label": "Total budget", "money": true}],
           "rows": [{"key": null, "label": "Not recorded", "values": [3294087717.0], "display": ["Tk 329.4 crore"], "share": 37.9},
                    {"key": "JICA", "label": "JICA", "values": [1564236494.0], "display": ["Tk 156.4 crore"], "share": 18.0}, "…"]},
  "narrative": "<b>191 projects</b> of 103 NGOs, total budget Tk 1,478.5 crore, … By Donor, <b>JICA</b> leads (Tk 167.9 crore, 17.8% of the total). The top 3 together make up 49.7%. 35.5% has no recorded donor."
}
```

A group key with no stored value (`key: null`) is a real bucket, labelled "উল্লেখ নেই / Not recorded". It stays in `body.rows`, but the narrative ranks only real values and reports the unrecorded share separately, and it is never flagged as an outlier.

Bangla form: `{"text":"শীর্ষ ৫ দাতা মোট বাজেট অনুসারে"}`.

### 7.4 Two groups (pivot table)

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"NGOs by division and type","lang":"en"}'
```

```jsonc
{
  "title": "Number of NGOs by Division and Type",
  "body": {
    "type": "pivot", "row_label": "Division", "col_label": "Type", "measure": "Number of NGOs",
    "cols": ["Local", "Foreign"], "truncated": false,
    "rows": [
      {"label": "Khulna",     "cells": [{"v": 10.0, "d": "10", "heat": 0.25},  {"v": 2.0, "d": "2", "heat": 0.05}],  "total": "12"},
      {"label": "Chattogram", "cells": [{"v": 31.0, "d": "31", "heat": 0.775}, {"v": 9.0, "d": "9", "heat": 0.225}], "total": "40"}, "…"
    ]
  }
}
```

### 7.5 List with filters

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"experts older than 50 from Japan","lang":"en"}'
```

```jsonc
{
  "title": "List of foreign experts",
  "meta": "Country: Japan · Age > 50",
  "spec": {"mode": "list", "filters": [
    {"field": "expert.country", "op": "in", "values": ["Japan"], "labels": ["Japan"]},
    {"field": "expert.age", "op": ">", "values": [50], "labels": ["> 50"]}]},
  "narrative": "Filters (Country: Japan; Age &gt; 50): <b>12 foreign experts</b> found, in 12 projects of 11 NGOs, from 1 country (male 3, female 7).",
  "body": {
    "type": "list", "total": 12,
    "columns": [{"label": "Expert name", "numeric": false}, {"label": "Country", "numeric": false},
                {"label": "Passport no.", "numeric": false}, {"label": "Age", "numeric": true}, "…"],
    "rows": [["Takeshi Sato", "Japan", "JP2175443", "55", "–", "Engineer", "Unnoyon Sangstha", "ক্ষুদ্রঋণ প্রকল্প (চট্টগ্রাম) - ৩", "New", "01-12-2026", "01-08-2028"], "…"]
  }
}
```

### 7.6 Grouped list

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d "{\"text\":\"list of foreign experts in Cox's Bazar by project\",\"lang\":\"en\"}"
```

```jsonc
{
  "title": "List of foreign experts by Project",
  "meta": "District: Cox's Bazar",
  "body": {
    "type": "glist", "total": 23, "unit": "",
    "columns": [{"label": "Expert name", "numeric": false}, "…"],
    "groups": [
      {"header": "Project: কৃষি উন্নয়ন প্রকল্প (কক্সবাজার)", "count": 1,
       "rows": [["Alex Moretti", "Denmark", "DK3451452", "48", "Male", "M&E Specialist", "Mati Development Centre", "New", "24-05-2025", "24-05-2027"]]}, "…"
    ]
  }
}
```

### 7.7 Single number (KPI)

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"মোট এনজিও কতটি","lang":"en"}'
```

```jsonc
{
  "title": "Number of NGOs",
  "spec": {"mode": "kpi", "measures": [{"fn": "count", "field": null, "label": "Number of NGOs"}]},
  "kpis": [{"label": "Number of NGOs", "value": "140", "unit": "", "hero": true},
           {"label": "Total NGOs", "value": "140", "hero": false},
           {"label": "Active", "value": "102", "hero": false}, "…"],
  "body": {"type": "none"}
}
```

`hero: true` marks the answer to the question; the other tiles are the subject's summary.

### 7.8 Management summary (overview)

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"ঢাকা জেলার সারসংক্ষেপ","lang":"en"}'
```

Other forms: `"সারসংক্ষেপ"`, `"management summary"`, `"summary 2025"`, `"NGO summary"`,
`"চীন ও ভারত বাদে বিশেষজ্ঞ সারসংক্ষেপ"`.

```jsonc
{
  "title": "Management summary",
  "meta": "District: Dhaka",
  "spec": {"mode": "overview", "filters": [{"field": "ngo.district", "op": "in", "values": ["ঢাকা"], "labels": ["Dhaka"]}]},
  "chips": [{"kind": "entity", "label": "Scope", "value": "NGOs, projects and foreign experts", "spans": []},
            {"kind": "value", "label": "District", "value": "Dhaka", "spans": [[0, 4]]},
            {"kind": "field", "label": "Report type", "value": "Management summary", "spans": []}],
  "kpis": [{"label": "Total NGOs", "value": "45"}, {"label": "Active NGOs", "value": "35"}, {"label": "Expired NGOs", "value": "2"},
           {"label": "Foreign NGOs", "value": "15"}, {"label": "Total projects", "value": "60"},
           {"label": "Total project budget", "value": "Tk 461.5 crore"}, "… (10 tiles)"],
  "narrative": "<b>45 NGOs</b> in total: 35 active, 2 expired, in process 2. … <b>60 projects</b> of 30 NGOs, total budget Tk 461.5 crore … <b>67 foreign experts</b> found, …",
  "insights": ["… alerts of all three entities …"],
  "body": {
    "type": "overview",
    "sections": [
      {"title": "Registration status",
       "subtitle": "Number of NGOs by Registration status",
       "meta": "District: Dhaka",
       "question": "নিবন্ধন অবস্থা অনুসারে এনজিও ঢাকা জেলার",
       "body": {"type": "group", "rows": [{"key": "সক্রিয়", "label": "Active", "values": [35.0], "display": ["35"]}, "…"]},
       "more": 0},
      {"title": "Local and foreign NGOs by division", "question": "বিভাগ ও ধরন অনুসারে এনজিও ঢাকা জেলার",
       "body": {"type": "pivot", "…": "…"}, "more": 0},
      "… 9 sections in total …"
    ]
  },
  "sql": {"executed": ["… 19 statements …"]}
}
```

To open a section in full ("Details"), send its `question` as a new report request:

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"নিবন্ধন অবস্থা অনুসারে এনজিও ঢাকা জেলার","lang":"en"}'
```

The full report runs the same query, so its numbers equal the section's.

### 7.9 Not understood, and the optional LLM fallback

```bash
curl -s -X POST http://127.0.0.1:8000/api/report \
  -H 'Content-Type: application/json' \
  -d '{"text":"asdkjh qwe","lang":"en","use_llm":true}'
```

With `LLM_ENABLED=false` (default), no SQL runs:

```json
{
  "title": "Could not understand the question",
  "meta": "", "chips": [], "kpis": [], "narrative": "", "insights": [],
  "body": {"type": "none"},
  "sql": {"executed_dialect": "sqlite", "mysql": [], "executed": []},
  "error": null,
  "notice": "None of the words in this text were recognised, so no report was built. Say what you want to see (NGO, Project, Foreign expert) and under which conditions (district, country, time, ...), or try one of the examples.",
  "engine": "rules",
  "llm_available": false
}
```

With `LLM_ENABLED=true`:

* `use_llm: false` → the same notice, plus a sentence offering the AI fallback; `llm_available: true`.
* `use_llm: true` → the LLM writes SQL, which runs through the read-only guard. The response has
  `"engine": "llm"`, `"title": "AI-generated answer (verify)"`, a warning insight, and a plain `list` body
  whose columns are the SQL's result columns.
* If the LLM call fails, `notice` explains why without exposing secrets, for example
  `… The AI fallback could not answer either: LLM unavailable (openai/gpt-4o: API key rejected (401): check LLM_API_KEY).`

Questions the rules understand never reach the LLM, whatever `use_llm` says.

How the fallback works inside (aaizaql parts, what the LLM sees, refusals, self-correction), with an offline demo using
a fake LLM: [examples/AAIZAQL.md](../examples/AAIZAQL.md), `python -m examples.aaizaql_walkthrough`.

---

## 8. POST /api/admin/reload

Reloads the YAML files and rebuilds the lexicon from the database (new NGOs, districts, donors, positions
become recognisable). Requests in flight finish on the old configuration.

```bash
curl -s -X POST http://127.0.0.1:8000/api/admin/reload -H 'X-Admin-Token: <ADMIN_TOKEN>'
```

| Status | Body | When |
|---|---|---|
| `200` | `{"status":"reloaded","lexicon_phrases":994}` | Token matches |
| `403` | `{"detail":"admin token required"}` | Missing or wrong token, or `ADMIN_TOKEN` not set on the server |

---

## 9. Report response reference

### 9.1 Top-level fields (`POST /api/report`)

| Field | Type | Meaning |
|---|---|---|
| `text` | string | The question as received |
| `lang` | `bn` \| `en` | Report language |
| `spec` | object | How the question was understood (9.2) |
| `echo` | array | Recognised words with UTF-16 offsets into `text`, for highlighting (9.3) |
| `chips` | array | "Understood as" summary (9.4) |
| `title` | string | Report title |
| `meta` | string | Conditions in plain words, or "No conditions, all records" |
| `kpis` | array | `{label, value, unit, hero}`; `value` is already formatted |
| `narrative` | string | Short written summary. HTML limited to `<b>`; all values escaped |
| `insights` | array | Alerts `{severity, html, add}` (9.5) |
| `body` | object | Main content; `body.type` selects the shape (9.6) |
| `sql` | object | `{executed_dialect, mysql: [{label, sql}], executed: [{label, sql}]}`. SQL is shown with literals inlined for reading; it is **not** the executed text (that uses bound parameters) |
| `error` | string \| null | Database error message; the report body is then empty |
| `notice` | string \| null | Set when nothing in the question was understood |
| `engine` | `rules` \| `llm` | Which system answered |
| `llm_available` | bool | The LLM fallback is configured on the server |

### 9.2 `spec`

| Field | Meaning |
|---|---|
| `subject` | `ngo`, `project`, `expert`, `relief` (FD-7), `donation` (FC-1), `fd2` (FD-2 fund release), `spend` (sector-wise expenditure), `renewal` (FD-8 registration renewal) or `parea` (FD-6 project areas) |
| `subject_inferred` | `true` when no subject word was given and it was inferred from other words |
| `mode` | `list`, `glist`, `group`, `kpi` or `overview` |
| `filters` | `[{field, op, values, labels}]`; `op` is `in`, `notin`, `>` or `<` |
| `groups` | `[{field, date_field}]`; `time.year` / `time.month` group on `date_field` |
| `measures` | `[{fn, field, label}]`; `fn` is `count`, `sum`, `avg`, `max` or `min` |
| `time` | `{field, from, to, label}` or `null`; dates ISO `YYYY-MM-DD` |
| `columns` | Columns of a list report |
| `top` | N of "top N", or `null` |
| `order_by` | Field a list is sorted by, or `null` |
| `unknown_words` | Words that were not understood |

### 9.3 `echo[].kind`

`entity`, `field`, `value`, `group`, `agg` (measures, top, summary words), `time`, `op` (comparisons,
negation, numbers), `stop` (function words), `unk` (not understood). Offsets are UTF-16 code units, the
same as JavaScript string indices.

### 9.4 `chips[]`

`{kind, label, value, spans}`. `spans` are `[start, end]` UTF-16 offsets of the words behind the chip;
removing those ranges from `text` removes that condition (the UI's × button does this).

### 9.5 `insights[]`

| Field | Meaning |
|---|---|
| `severity` | `info`, `warn` or `crit` |
| `html` | Alert text, `<b>` only |
| `add` | Optional phrase (Bangla); appending it to the question opens the matching list ("দেখুন / View") |

### 9.6 `body` by type

| `type` | Fields |
|---|---|
| `group` | `group_label`, `grain` (`year`/`month`/`null`), `measures: [{label, money}]`, `show_share`, `rows: [{key, label, values, display, share, partial}]`. `partial` marks the current, incomplete year/month |
| `pivot` | `row_label`, `col_label`, `measure`, `cols` (top 10 columns), `truncated`, `rows: [{label, cells: [{v, d, heat}], total}]`; `heat` is 0–1 |
| `list` | `columns: [{label, numeric}]`, `rows: [[string, …]]`, `total` |
| `glist` | `columns`, `groups: [{header, count, rows}]`, `total`, `unit` |
| `overview` | `sections: [{title, subtitle, meta, question, body, more}]`; each `body` is a `group`, `pivot` or `list`; `more` = rows not shown (open `question` for all) |
| `none` | KPI-only answers, or nothing understood |

All display strings (`display`, `label`, `d`, `total`, list cells) are formatted in the report language:
Bangla uses ০-৯ and ৳ লাখ/কোটি; English uses 0-9 and Tk lakh/crore; both use Indian digit grouping and
`dd-mm-yyyy`. Raw numbers are in `values` / `v`.

---

## 10. Errors and limits

| Situation | HTTP | Body |
|---|---|---|
| Missing `text` | 422 | `{"detail":[{"type":"missing","loc":["body","text"],"msg":"Field required",…}]}` |
| `text` longer than 500 characters | 422 | `{"detail":[{"type":"string_too_long",…,"ctx":{"max_length":500}}]}` |
| `lang` not `bn`/`en` | 422 | `{"detail":[{"type":"literal_error","loc":["body","lang"],"msg":"Input should be 'bn' or 'en'",…}]}` |
| Admin token missing or wrong | 403 | `{"detail":"admin token required"}` |
| Nothing understood | 200 | `notice` set, `body.type = "none"`, no SQL run |
| Database error (e.g. timeout) | 200 | `error` set to the database message, empty KPIs/body |

Limits:

| Limit | Value | Setting |
|---|---|---|
| Question length | 500 characters | fixed |
| Rows in a list report | 500 | `MAX_ROWS` |
| Statement time (MySQL) | 8,000 ms | `QUERY_TIMEOUT_MS` |
| Rows in an AI answer | 200 | `LLM_MAX_ROWS` |
| LLM call time | 30 s | `LLM_TIMEOUT_SECONDS` |

---

## 11. Client examples

### JavaScript (browser or Node 18+)

```js
const res = await fetch("http://127.0.0.1:8000/api/report", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ text: "দেশ অনুসারে বিদেশী বিশেষজ্ঞ কতজন", lang: "en" }),
});
const report = await res.json();
if (report.notice) console.log(report.notice);
else console.log(report.title, report.kpis);
```

### PHP / Laravel (HTTP client)

```php
use Illuminate\Support\Facades\Http;

$report = Http::timeout(30)
    ->post(config('services.ngo_reports.url') . '/api/report', [
        'text' => 'ঢাকা জেলার সারসংক্ষেপ',
        'lang' => 'bn',
    ])
    ->throw()
    ->json();

// $report['title'], $report['kpis'], $report['body']['sections'] …
// narrative and insights[].html contain only <b>; render them with {!! !!}, everything else with {{ }}.
```

If the Laravel admin calls the API from the browser instead, set `CORS_ORIGINS` to the admin's origin.

### Python

```python
import requests

r = requests.post("http://127.0.0.1:8000/api/report",
                  json={"text": "top 10 districts by number of NGOs", "lang": "en"}, timeout=30)
r.raise_for_status()
rep = r.json()
for row in rep["body"]["rows"]:
    print(row["label"], row["display"][0])
```
