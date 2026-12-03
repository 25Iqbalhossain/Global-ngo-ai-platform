# Report Copilot — Integration Guide

How to add the Report Copilot chat widget to a report or dashboard page, how to give it better data, and how to check it is working.
For the product idea and architecture, see [report-copilot-project-idea.md](report-copilot-project-idea.md). বাংলা version: [integration-guide.bn.md](integration-guide.bn.md).

---

## 1. Quick start (5 minutes)

1. Build the widget once (or use a built copy of `dist/`):
   ```bash
   npm install
   npm run build        # creates dist/report-copilot.js and dist/report-copilot.min.js
   ```
2. Put `report-copilot.min.js` somewhere your report page can load it (same server is easiest).
3. Add one line just before `</body>` of the report page:
   ```html
   <script src="/static/report-copilot.min.js" data-lang="bn"></script>
   ```
4. Open the report. A round button appears at the bottom right. Click it.

That's it. With no other changes the widget reads the largest visible HTML table on the page, works out the column types,
shows a short summary and suggested questions, and answers questions in বাংলা, English or Banglish.

> The first click downloads the analysis engine (DuckDB-WASM, a few MB) from jsDelivr, so the browser needs internet access.
> For offline networks see [§7 Deployment](#7-deployment).

---

## 2. How the widget finds the data

The widget tries three sources, in this order, and uses the first one that has rows:

| Level | You do | Best for | Limits |
| --- | --- | --- | --- |
| **1. Report Context Contract** | Expose `window.__REPORT_CONTEXT__` (§3) | Production reports | A few lines of JS on the page |
| **2. JS variable** | Add `data-rows-var="myRows"` to the script tag | Pages that already keep rows in a global array | Must be on `window` (see note) |
| **3. HTML table** (automatic) | Nothing | Quick pilots, legacy pages | Reads only rows visible in the DOM; guesses types; breaks if the layout changes |

The panel header shows which source was used (`Contract`, `JS data`, `HTML table`) and how many rows it read.
If it shows **0 rows**, see [§9 Troubleshooting](#9-troubleshooting).

**Note on JS variables:** `const` and `let` at the top level of a script are **not** on `window`, so the widget cannot see them.
Either declare with `var`, or add `window.myRows = myRows;`, or (better) use the contract.

**Tables with pagination:** the HTML-table level only sees the current page (e.g. 15 of 300 rows), so answers would be wrong.
Use the contract for paginated or virtualized tables.

---

## 3. Report Context Contract (recommended)

Add this to the report page (anywhere before or after the widget script). Values can be plain properties or getters;
getters are re-read before every question, so answers always follow the current filters.

```html
<script>
window.__REPORT_CONTEXT__ = {
  report_id: "sales_monthly",          // used in the audit log
  title: "Monthly Sales Report",
  as_of: "2026-11-16",                 // the report's "today"; omit to use the real date

  get rows()     { return app.getVisibleRows(); },  // what the user currently sees (after filters)
  get all_rows() { return app.getAllRows(); },      // optional: the whole report, for "সব মিলিয়ে" questions
  get filters()  { return app.getActiveFilters(); },// optional: {region: "Dhaka"}; shown under answers

  schema: {
    order_date: { type: "date",     label: "অর্ডারের তারিখ" },
    region:     { type: "category", label: "অঞ্চল" },
    product:    { type: "category", label: "পণ্য" },
    revenue:    { type: "number",   label: "আয়", unit: "BDT" },
    status:     { type: "category", label: "অবস্থা", values: ["delivered", "pending", "cancelled"] }
  },

  glossary: {
    pending: "এখনও deliver হয়নি এমন order",                         // shown with answers that mention it
    overspent: { text: "খরচ বাজেটের বেশি", sql: '"actual" > "budget"' } // also usable as a filter
  },

  highlight(rowIds) { /* optional: highlight these rows on your page; return how many were shown */ }
};
</script>
```

### Field reference

| Field | Required | Meaning |
| --- | --- | --- |
| `rows` | yes | Array of row objects, one key per column. The rows the user is looking at. |
| `all_rows` | no | All rows of the report. Enables "সব মিলিয়ে / overall" questions while a filter is active. If you give it, give every row a stable `_rid` (its index in `all_rows`) so visible and full answers point to the same rows. |
| `filters` | no | Object of active filters, displayed as "(page-এর active filter অনুযায়ী: …)". |
| `schema` | no, but strongly recommended | Per column: `type`, `label`, `unit`, `values`. Without it types are inferred and the column key is used as the label. |
| `glossary` | no | Domain words. String = explanation shown with answers. `{text, sql}` = also a filter when the word appears in a question. |
| `as_of` | no | Reference date for "আগামী ৩০ দিন", "this month", days-left calculations. If it is older than today, the widget shows a notice. |
| `title`, `report_id` | no | Shown in the panel header and audit log. |
| `highlight(ids)` | no | Called when the user clicks **উৎস / Source**. `ids` are `_rid` values (or row indexes). Without it, the widget tries to find table rows containing the row's label text. |
| `kpis` | no | Extra KPI checks: `[{label, value, sql?}]` (see §5). |

### Column types

| `type` | Use for | Value formats accepted |
| --- | --- | --- |
| `number` | amounts, counts, scores | `1250`, `"১,২৩,৪৫৬"`, `"1.2M"`, `"২ লাখ"`, `"৳ 5,000"`, `"(120)"` |
| `date` | any date | `"2026-11-16"`, `"১৫ জানুয়ারি ২০২৪"`, `"15 Jan 2024"`, `"02/11/2026"` (day first), JS `Date` |
| `category` | few repeating values: region, status, type | any text |
| `text` | names, IDs, free text | any text |

Empty values (`null`, `""`, `"—"`, `"N/A"`, `"নেই"`) count as blank.

### Writing good labels

The rule engine matches question words against **labels, column keys, category values and glossary terms**. So:

- Use the words your users actually say: `label: "অঞ্চল"` for a column named `region` lets users ask "অঞ্চল অনুযায়ী আয়".
- English, Bangla and common Banglish forms of everyday report words (region/অঞ্চল, sales/বিক্রি, expired/মেয়াদোত্তীর্ণ, …) are already linked.
- Put domain jargon in the glossary instead of the code.

---

## 4. Script tag options

| Attribute | Default | Meaning |
| --- | --- | --- |
| `data-lang` | `bn` | UI language (`bn` / `en`). Each answer follows the language of its question. |
| `data-mode` | `rules` | `rules` = no LLM. `auto` = rules first, LLM only for questions the rules don't understand. `llm` = LLM first, rules as fallback. `auto`/`llm` need `data-backend`. |
| `data-backend` | — | Backend URL, e.g. `https://reports.example.gov.bd/copilot`. Also enables the audit log. |
| `data-table` | largest visible table | CSS selector of the table to read, e.g. `#orders`. |
| `data-rows-var` | — | Name of a global array of row objects (level 2). |
| `data-title` | page title | Title shown in the panel header. |
| `data-pii` | auto-detect | Comma-separated columns to mask before anything leaves the browser, e.g. `nid,mobile,address`. |
| `data-duckdb-base` | jsDelivr | Self-hosted folder for the DuckDB-WASM files (§7). |
| `data-duckdb-module` | jsDelivr | Self-hosted URL of the DuckDB-WASM ES module (§7). |
| `data-auto-open` | off | Open the panel when the page loads. |
| `data-manual` | off | Don't start automatically; call `ReportCopilot.init(...)` yourself. |

### JavaScript API

```js
// manual start (with data-manual on the script tag)
ReportCopilot.init({ lang: "bn", mode: "rules", table: "#orders", piiColumns: ["mobile"] });

// after start
window.__reportCopilot.open();
window.__reportCopilot.ask("বিভাগ অনুযায়ী কয়টা করে?");
window.__reportCopilot.refresh();   // re-read the page now (e.g. after loading new data via AJAX)
window.__reportCopilot.close();
```

The widget also re-reads the page automatically before every question, so filter changes are picked up without calling `refresh()`.

---

## 5. KPI cards and report validation

The widget compares numbers shown on KPI cards with what the data says, and warns when they disagree
(for example a hardcoded KPI that was never updated). Warnings appear at the top of the panel and a dot appears on the button.

**Best: declare the check.** The SQL runs on the table `report` (the visible rows):

```html
<div class="kpi" data-kpi data-kpi-sql='SELECT SUM("revenue") AS v FROM report'>
  <div data-kpi-label>মোট আয়</div>
  <div data-kpi-value>৪৩,৪৬,০৮৫</div>
</div>
```

| Attribute | Meaning |
| --- | --- |
| `data-kpi` | Marks a KPI card. |
| `data-kpi-label` (on a child, or as `data-kpi-label="…"` on the card) | The KPI name. |
| `data-kpi-value` (on a child, or as `data-kpi-value="…"`) | The displayed number. |
| `data-kpi-sql` | Exact check. Return one number (alias it `v`). |

**Without attributes**, cards with a class containing `kpi`, `stat`, `metric` or `card` that hold a short label and one number
are picked up automatically, and the label is read like a question ("মেয়াদোত্তীর্ণ" → count of that status, "জরুরি (৩০ দিন)" → items
due in the next 30 days). KPIs whose label can't be understood are skipped, never flagged.

Rounding is allowed for: `1.2M` is accepted for 1,234,567. Percent KPIs are only checked when they have `data-kpi-sql`.

**Other checks run automatically:**

| Check | Example warning |
| --- | --- |
| A number column that is "date − today" computed from a hardcoded date | "দিন বাকি" কলাম … ১৪ দিন পিছিয়ে আছে (সম্ভবত TODAY hardcoded) |
| Contract `as_of` older than today | Report-এর as_of ২ নভেম্বর, আজ ১৬ নভেম্বর |
| CSS variable used but never defined | CSS variable --accent ব্যবহার হয়েছে কিন্তু কোথাও define করা নেই |

---

## 6. What users can ask

| Type | Example | What happens |
| --- | --- | --- |
| Summary | "এই report-এর summary দাও" | 3–5 line overview (also shown when the panel opens) |
| Count / filter | "ঢাকায় কয়টা মেয়াদোত্তীর্ণ?" | "৮টার মধ্যে ৬টা (৭৫%)" |
| Group by | "বিভাগ অনুযায়ী কয়টা করে?", "average revenue by channel" | Grouped list + bar chart |
| Top / bottom N | "সবচেয়ে কম বিক্রি হওয়া ৫টা পণ্য" | Ranked list |
| Compare values | "দেশি না বিদেশি, কোনটায় expire বেশি?" | Counts and rates side by side |
| Compare periods | "কোন region-এ গত মাসে sales সবচেয়ে কমেছে?" | Change per group, biggest first |
| Trend | "গত ১২ মাসে আয়ের trend কী?" | Monthly series + line chart |
| Time window | "আগামী ৩০ দিনে কার মেয়াদ শেষ?" | Matching rows with dates |
| Missing values | "কারা কখনো নবায়ন করেনি?" | Rows where that column is blank, plus what they share |
| Exceeded | "কোন cost head budget ছাড়িয়েছে?" | Rows where actual > budget |
| Anomalies | "অস্বাভাবিক কিছু আছে?" | Blanks, outliers, rare values, duplicates, validation warnings |
| Follow-up | "ওগুলোর মধ্যে বিদেশি কয়টা?", "আর চট্টগ্রামে?" | Builds on the previous answer |
| Whole report | "সব মিলিয়ে কয়টা order?" | Uses `all_rows` instead of the filtered view |

Every answer has buttons: **SQL** (the query behind it), **উৎস / Source** (highlight the rows on the page), **Copy**, **CSV**.

In `rules` mode, questions outside these patterns get "বুঝতে পারিনি" plus suggested questions. Use `auto` mode (§8) to send those to an LLM.

---

## 7. Deployment

### Hosting the widget
Serve `dist/report-copilot.min.js` from your own server or CDN. It has no dependencies and runs inside a Shadow DOM,
so your page's CSS does not affect it and it does not affect your page.

### Offline / air-gapped networks
By default the analysis engine loads from `cdn.jsdelivr.net` (`@duckdb/duckdb-wasm@1.32.0`). To self-host, serve the package's
`dist/` files from your server and point the widget at them:

```html
<script src="/static/report-copilot.min.js"
        data-duckdb-module="/static/duckdb/duckdb-browser.mjs"
        data-duckdb-base="/static/duckdb/"></script>
```

`data-duckdb-base` must contain `duckdb-mvp.wasm`, `duckdb-eh.wasm`, `duckdb-browser-mvp.worker.js` and `duckdb-browser-eh.worker.js`.

> Status: self-hosting is supported in the code but has only been tested end-to-end with the CDN so far. Test it once on your network before rollout.

### Content Security Policy
If your pages use a CSP, allow: `script-src` for the widget and DuckDB module origin, `worker-src blob:`,
and `'wasm-unsafe-eval'` (needed for WebAssembly).

### Data size
Everything runs in the user's browser. Tens of thousands of rows are fine. For very large reports, send the page aggregates
(or a recent window) as `rows` instead of raw records.

---

## 8. Backend and LLM mode (optional)

The widget is fully usable without a backend. Add one when you want the audit log, or LLM help for unusual questions.

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

| Environment variable | Meaning |
| --- | --- |
| `REPORT_COPILOT_LLM=1` | Turn on LLM planning (off by default). Needs an Anthropic credential such as `ANTHROPIC_API_KEY`. |
| `REPORT_COPILOT_MODEL` | Model, default `claude-opus-5-5`. |
| `REPORT_COPILOT_EFFORT` | Effort, default `medium`. |
| `REPORT_COPILOT_PII_COLUMNS` | Extra columns to mask server-side. |
| `REPORT_COPILOT_CORS` | Allowed page origins, comma-separated. |
| `REPORT_COPILOT_AUDIT_LOG` | Path of the JSONL audit log (default `backend/audit.log.jsonl`). |

Then on the page: `data-backend="https://your-server/copilot" data-mode="auto"`.

**What is and isn't sent in LLM mode:**
- Sent: the question, the schema, at most **5 sample rows** (PII masked in the browser and again on the server), active filters, glossary; for wording the answer, at most **30 result rows**.
- Never sent: the full table.
- The LLM only writes SQL; DuckDB computes the numbers in the browser, and every query passes the same read-only check before it runs.
- If the LLM fails, refuses or returns unsafe SQL, the widget answers with the rule engine instead.

**Audit log:** each question is logged with intent, mode, SQL, time taken and user. Put the logged-in user in the
`X-Forwarded-User` header at your reverse proxy / SSO layer.

---

## 9. Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| No button appears | Script path wrong (check the browser console, F12). |
| Header shows **0 rows** / "কোনো table বা data পাওয়া যায়নি" | No `<table>` visible when the panel opened, data is in `const`/`let`, or rendered on canvas. Use the contract or `data-rows-var`. |
| Wrong table read | Set `data-table="#your-table-id"`. |
| Numbers treated as text | Mixed formats in the column (e.g. "N/A", units in some cells). Declare `type: "number"` in the schema. |
| Dates not recognized | Use ISO dates (`2026-11-16`) in the contract, or declare `type: "date"`. Ambiguous `03/04/2026` is read as 3 April. |
| Answers ignore a filter | The filter is applied server-side without changing the DOM or contract. Make `rows` return the filtered rows. |
| Only part of the data is counted | The table is paginated. Use the contract with `rows` / `all_rows`. |
| "বুঝতে পারিনি" for a reasonable question | Add a `label` or glossary word your users use, or enable `auto` mode. Please note the question — it helps extend the rule patterns. |
| Analysis engine never finishes loading | No internet access to jsDelivr, or CSP blocks it. See §7. |
| False KPI warning | Add `data-kpi-sql` to that card with the exact calculation. |

---

## 10. Rollout checklist for a new report

1. Add the script tag and open the report. Does the header show the right source and row count?
2. Read the auto-summary. Does it make sense for this report?
3. Try the suggested questions, then 5–10 real questions from users (বাংলা, English, Banglish). Check **SQL** on a few.
4. Change a filter and ask again. Does the answer change and mention the filter?
5. Click **উৎস / Source**. Are the right rows highlighted?
6. Look at the warnings at the top. Real problems, or a KPI that needs `data-kpi-sql`?
7. If the table is paginated, or types/labels came out wrong: add the contract (§3).
8. Build a test set of 40–50 questions per report with expected answers, as planned in the project doc, and re-run it after changes.

Working examples: `demo/fd8.html` (HTML-table level, no contract) and `demo/sales.html` (full contract, KPI checks, highlight hook).
