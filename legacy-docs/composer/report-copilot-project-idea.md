# Report Copilot — Analytical Chatbot প্রজেক্ট আইডিয়া

Nov 16, 2026 · Ibrahim Khalil

## সারসংক্ষেপ

Report Copilot একটা domain-agnostic chat widget, যেটা যেকোনো report বা dashboard page-এ বসানো যায়: sales, finance, HR, inventory, real estate, healthcare operations, NGO বা সরকারি report। Page-এ যে data এখন দেখা যাচ্ছে, সেটা নিয়েই user বাংলা, English বা Banglish-এ প্রশ্ন করে summary, তুলনা, trend আর anomaly জানতে পারবে। আলাদা করে DB connect করতে হয় না, আর প্রতিটা report-এর জন্য আলাদা code লিখতে হয় না।

মূল নীতি চারটা:

- **Page-ই data source:** report-এ যা render হয়ে আছে, chatbot সেটাই পড়ে। ফলে user-এর permission নিজে থেকেই মানা হয়।
- **Domain-agnostic:** engine কোনো domain জানে না। Column, type আর glossary দেখে সে report বোঝে, তাই একই widget sales dashboard আর HR report-এ একইভাবে চলে।
- **LLM হিসাব করবে না:** LLM শুধু প্রশ্ন বুঝে SQL plan করবে। হিসাব করবে DuckDB, তাই সংখ্যা সবসময় সঠিক থাকবে।
- **প্রতিটা উত্তরের উৎস দেখানো:** কোন row বা cell থেকে সংখ্যাটা এসেছে, সেটা page-এ highlight হবে।

## সমস্যা ও লক্ষ্য

Report আর dashboard ডেটা দেখায়, কিন্তু অর্থ বের করার কাজটা user-কেই করতে হয়। এখনকার সমস্যাগুলো:

- কোনো একটা প্রশ্নের উত্তর পেতে কয়েকটা filter চাপতে হয়, নাহলে CSV নামিয়ে Excel-এ হিসাব করতে হয়
- নতুন প্রশ্ন আসলে (যেমন "কোন region-এ গত মাসে sales সবচেয়ে কমেছে?") নতুন report বানাতে developer লাগে
- উর্ধ্বতন কর্মকর্তারা চান দু-তিন লাইনের summary, table নয়
- Dashboard-এর ভুল (hardcoded KPI, পুরোনো date) কেউ ধরতে পারে না

**লক্ষ্য:**

1. যেকোনো report page-এ এক লাইনের `<script>` tag দিয়ে chat চালু করা
2. বাংলা, English ও Banglish প্রশ্নের সঠিক ও যাচাইযোগ্য উত্তর দেওয়া
3. Page-এ যা দেখা যাচ্ছে আর data-তে যা আছে, দুটো না মিললে সেটা flag করা
4. খরচ বা data policy-র কারণে LLM ব্যবহার করা না গেলেও কাজ চালানোর মতো একটা mode থাকা

## Use cases ও sample প্রশ্ন

প্রশ্নগুলো মূলত আট ধরনের intent-এ পড়ে। প্রতিটা intent-এর জন্য একটা করে SQL pattern থাকবে।

| Intent | Sample প্রশ্ন | SQL pattern |
| --- | --- | --- |
| Summary | "এই report-এর ৫ লাইনের summary দাও" | আগে থেকে হিসাব করা stats + narrative |
| Count / filter | "কয়টা order এখনও pending?" | `COUNT(*) WHERE …` |
| Group by | "Department অনুযায়ী headcount কত?" | `GROUP BY` |
| Top / bottom N | "সবচেয়ে কম বিক্রি হওয়া ৫টা product" | `ORDER BY … LIMIT N` |
| Compare | "এই মাস vs গত মাস, কোথায় সবচেয়ে বেশি বদলেছে?" | `GROUP BY` + difference / ratio |
| Trend | "গত ১২ মাসে expense-এর trend কী?" | `GROUP BY month(date)` |
| Time window | "আগামী ৩০ দিনে কোন contract শেষ হচ্ছে?" | `WHERE date BETWEEN as_of AND as_of + N` |
| Anomaly / pattern | "অস্বাভাবিক কিছু আছে?" | null check, z-score, বিরল combination |

একই engine বিভিন্ন domain-এ কীভাবে কাজে লাগবে:

| Domain | Report-এর উদাহরণ | Sample প্রশ্ন |
| --- | --- | --- |
| Retail / sales | Sales dashboard, POS report | "কোন store-এ stockout সবচেয়ে বেশি?" |
| Finance | P&L, expense report | "কোন cost head budget ছাড়িয়েছে?" |
| HR | Attendance, headcount | "কোন team-এ absenteeism বেড়েছে?" |
| Real estate | Listing, lead report | "কোন area-তে listing সবচেয়ে বেশি দিন পড়ে আছে?" |
| NGO / সরকারি | নিবন্ধন, নবায়ন report | "কোন বিভাগে মেয়াদোত্তীর্ণ বেশি?" |
| Healthcare ops | Bed occupancy, appointment | "কোন দিনে no-show সবচেয়ে বেশি?" |
| Education | Result, enrollment | "কোন subject-এ pass rate কমেছে?" |

ব্যবহারকারী তিন ধরনের:

- **Operations user:** দৈনিক কাজে দ্রুত উত্তর, যেমন আজ কোন item-এ follow-up দরকার
- **Manager / executive:** সংক্ষিপ্ত summary আর তুলনা
- **Analyst:** গভীর প্রশ্ন, যেগুলোর উত্তর page-এর বাইরের data থেকে আসে

## System architecture

```mermaid
flowchart TB
    subgraph Browser["Browser: report page-এর ভেতরে"]
        A["<b>Report page</b><br/>Page-এর JS data ও active filter<br/>HTML table, KPI card, chart<br/>__REPORT_CONTEXT__ contract"]
        B["<b>Context Extractor</b><br/>Contract → JS runtime → DOM fallback<br/>বাংলা digit ও date normalize<br/>ফল: rows + schema + filter"]
        C["<b>Analysis Engine</b><br/>Planner: rule engine বা LLM<br/>SQL validate → DuckDB-WASM execute<br/>Narrate + provenance"]
        D["<b>Chat UI</b><br/>Auto-summary, suggested chips<br/>প্রশ্ন: বাংলা / English / Banglish<br/>উত্তর + table/chart + highlight"]
        A -- extract --> B
        B --> C
        D -- প্রশ্ন --> C
        C -- উত্তর --> D
    end
    E["<b>Backend (FastAPI)</b><br/>NL-to-SQL (AaizaQL), read-only DB<br/>PII masking, audit log"]
    C <-- "page-এ নেই এমন data" --> E
```

প্রশ্ন Chat UI থেকে Analysis Engine-এ যায়, আর Engine হিসাব করে Context Extractor-এর দেওয়া data দিয়ে। শুধু page-এ নেই এমন data লাগলে backend-এ যায়।

## Data extraction ও Report Context Contract

Data নেওয়ার তিনটা স্তর আছে। প্রথমটা পাওয়া গেলে সেটাই ব্যবহার হবে, না হলে পরেরটা।

1. **Report Context Contract (সবচেয়ে ভালো):** page নিজেই `window.__REPORT_CONTEXT__` দিয়ে data, schema আর filter expose করে
2. **JS runtime access:** page-এর data variable বা chart instance থেকে সরাসরি পড়া
3. **DOM parse (fallback):** HTML table, KPI card, PDF text থেকে parse করা

| Source | কীভাবে extract হবে |
| --- | --- |
| HTML table | DOM parse করে `{columns, rows}` JSON |
| KPI card | `data-kpi` attribute, না থাকলে label + number heuristic |
| Chart | `Chart.instances` (Chart.js), `echarts.getInstanceByDom().getOption()`, `Highcharts.charts` |
| Active filter | URL params, filter form-এর state |
| PDF / manual report | pdf.js দিয়ে text ও table extraction |
| Canvas / অচেনা | Screenshot থেকে vision model (শেষ উপায়) |

**Contract-এর গঠন:**

```javascript
window.__REPORT_CONTEXT__ = {
  report_id: "sales_monthly",
  title: "Monthly Sales Report",
  domain: "retail",                         // optional hint
  as_of: "2026-11-16",
  get rows()     { return app.getVisibleRows(); },   // user যা দেখছে
  get all_rows() { return app.getAllRows(); },       // সব data
  get filters()  { return app.getActiveFilters(); },
  schema: {
    region:  { type: "category", label: "অঞ্চল" },
    revenue: { type: "number",   unit: "BDT", label: "আয়" },
    status:  { type: "category", values: ["active", "churned"] },
    order_date: { type: "date" }
  },
  glossary: {
    churned: "৯০ দিনে কোনো order নেই এমন customer"
  },
  source_query_id: "q_sales_monthly"        // page-এর বাইরের প্রশ্নের জন্য
};
```

`schema` আর `glossary`-ই এই design-কে universal করে। Domain-এর সব জ্ঞান (কোন column কী, unit কী, jargon-এর অর্থ) এখানে থাকে, engine-এর code-এ নয়। নতুন domain যোগ করতে শুধু contract লিখতে হয়।

**কিছু জরুরি কৌশলগত বিষয়:**

- **Contract না থাকলে schema inference:** column-এর type (number, date, category, text) value দেখে নিজে বের করা হবে। Header-কে label হিসেবে ধরা হবে, আর কম unique value থাকলে category ধরা হবে
- **Locale handling:** বাংলা digit (০-৯ থেকে 0-9), বাংলা ও English মাসের নাম থেকে ISO date, আর ১,২৩,৪৫৬ বা 1.2M ধরনের number format normalize করা
- `const` বা `let` দিয়ে declare করা variable `window`-এ attach হয় না। একই page-এর `<script>` সেগুলো নাম ধরে পড়তে পারে, কিন্তু `window.X` দিয়ে পাবে না
- Browser extension-এর content script isolated world-এ চলে। MV3-তে `chrome.scripting.executeScript({world: "MAIN"})` দিয়ে inject করতে হবে
- Power BI, Metabase, Looker Studio-র মতো tool-এর জন্য আলাদা adapter (যেমন "Export data" বা তাদের embed API) সবচেয়ে নির্ভরযোগ্য হবে

## Analysis engine

LLM প্রশ্ন বোঝে আর উত্তর লেখে, কিন্তু কোনো সংখ্যা নিজে হিসাব করে না। প্রতিটা প্রশ্ন পাঁচ ধাপে যায়:

1. **Load:** extract করা rows DuckDB-WASM-এ table হিসেবে load হয় (যেমন `report`)। Derived column যোগ হয়, যেমন `days_left = due_date - as_of`
2. **Plan:** LLM পায় প্রশ্ন, schema, কয়েকটা sample row আর active filter। সে ফেরত দেয় intent আর SQL
3. **Validate:** SQL parse করে দেখা হয় শুধু `SELECT` আছে কিনা, আর column নামগুলো schema-তে আছে কিনা। ভুল হলে error সহ একবার retry
4. **Execute:** DuckDB query চালায়, আসল result আসে
5. **Narrate:** LLM result থেকে বাংলা বা English-এ উত্তর লেখে। সাথে যায় কোন row থেকে সংখ্যা এসেছে সেই তালিকা (provenance)

**Routing: page-এর ভেতরে নাকি বাইরে?**

| প্রশ্নের ধরন | কোথায় চলবে | উদাহরণ |
| --- | --- | --- |
| Filter করা data-র ওপর | `rows` (user যা দেখছে) | "এখানে কয়টা expired?" |
| পুরো report-এর ওপর | `all_rows` | "সব মিলিয়ে কয়টা?" |
| Page-এ নেই এমন data | Backend NL-to-SQL, `source_query_id` ধরে, user-এর permission-এর ভেতরে | "গত ৫ বছরের trend" |

তৃতীয় সারিটাই এই product-এর আসল পার্থক্য। এখানে AaizaQL-এর NL-to-SQL engine সরাসরি ব্যবহার করা যাবে।

**Report validation:** page-এর KPI (DOM) আর raw data থেকে হিসাব করা সংখ্যা না মিললে engine সেটা flag করবে। তারিখ আর আজকের দিনের অমিল (hardcoded `as_of`) ধরাও এর অংশ।

## Chat UI ও features

UI হবে ডান দিকে নিচে একটা floating button, যেটা ক্লিক করলে পাশে একটা chat panel খোলে। Report-এ আগে থেকে "এনালেটিক্যাল রিপোর্ট" ধরনের tab থাকলে সেটাকেই পুরো chat আর insight panel বানানো যায়।

| Feature | কী করে | Phase |
| --- | --- | --- |
| Auto-summary | Panel খুললেই ৩-৫ লাইনের summary | P1 |
| Suggested questions | Column দেখে ৫-৬টা প্রশ্নের chip | P1 |
| Answer + table/chart | উত্তরের সাথে ছোট table বা bar chart | P1 |
| Filter-aware context | Active filter মাথায় রেখে উত্তর | P1 |
| Provenance highlight | উত্তরে ক্লিক করলে page-এর সংশ্লিষ্ট row highlight | P2 |
| "Show SQL" | উত্তরের পেছনের query দেখা (analyst-দের জন্য) | P2 |
| Export | উত্তর CSV বা text হিসেবে copy | P2 |
| Report validation alert | KPI আর data-র অমিল হলে সতর্কতা | P2 |
| Follow-up memory | আগের প্রশ্নের context ধরে ("ওগুলোর মধ্যে বিদেশি কয়টা?") | P2 |
| Scheduled insight | "এই সপ্তাহে কী বদলেছে" ধরনের digest | P4 |

## LLM ছাড়া mode

অনেক client (সরকারি, bank, healthcare) data policy-র কারণে external LLM ব্যবহার করতে দেয় না, আর কেউ কেউ খরচ নিয়ে চিন্তিত। তাই planner দুই ধরনের হবে: rule-based engine আর LLM। Deployment config দিয়ে ঠিক হবে কোনটা চলবে, বাকি pipeline একই থাকবে।

**কীভাবে কাজ করবে:**

1. **Normalize:** বাংলা digit আর বাংলা/Banglish/English শব্দের বানান এক রূপে আনা ("বিক্রি" / "bikri" / "sales")
2. **Intent detect:** keyword আর regex pattern দিয়ে আটটা intent-এর একটা চেনা ("কয়টা" = count, "অনুযায়ী" = group by, "সবচেয়ে" = top N)। এই pattern সব domain-এ একই
3. **Entity match:** প্রশ্নের শব্দ schema-র column label, glossary আর column-এর আসল value-এর সাথে fuzzy match করা
4. **SQL template:** intent + entity দিয়ে template ভর্তি করে DuckDB-তে চালানো
5. **NLG template:** result generic sentence template-এ বসানো ("{group} অনুযায়ী সবচেয়ে বেশি {label}: {top} ({value} {unit})")

Summary-এর জন্য আগে থেকে stats হিসাব করা থাকবে: total, শতকরা হার, সবচেয়ে বড় গ্রুপ, null-এর সংখ্যা, z-score outlier।

**Trade-off:** উত্তর deterministic আর খরচ শূন্য। কিন্তু আগে থেকে না ভাবা প্রশ্ন আসলে "বুঝতে পারিনি" বলবে, সাথে suggested question দেখাবে। কোন প্রশ্ন বোঝা যায়নি সেটা log করে নতুন pattern যোগ করা হবে।

Deployment option তিনটা: LLM off (শুধু rule engine), hosted LLM (client-এর নিজের API key), আর self-hosted LLM। Client নিজের policy অনুযায়ী বেছে নেবে।

## Security ও privacy

Sensitive data (সরকারি, financial, health)-এর ক্ষেত্রে মূল নিয়ম: raw row কখনো browser-এর বাইরে যাবে না, যদি না সেটা ইচ্ছা করে চালু করা হয়।

- **Permission:** chatbot শুধু সেটাই দেখে যা user page-এ দেখছে। Backend deep-dive চলবে user-এর নিজের session আর role দিয়ে
- **Data minimization:** LLM পাবে শুধু schema, ৩-৫টা sample row আর query result। পুরো table পাঠানো হবে না
- **PII masking:** পাঠানোর আগে NID, phone, ব্যক্তির নাম mask করা (কোন column mask হবে সেটা config-এ ঠিক করা)
- **SQL safety:** শুধু `SELECT` মানা হবে। Backend-এ read-only DB user আর query timeout
- **Audit log:** কে কী জিজ্ঞেস করল, কোন SQL চলল, সব log হবে
- **Prompt injection:** page-এর text (যেমন customer বা product-এর নাম) শুধু data হিসেবে যাবে, instruction হিসেবে নয়

## উদাহরণ: FD-8 নবায়ন ড্যাশবোর্ড

একটা বাস্তব report-এ engine কী করবে তার উদাহরণ হিসেবে একটা NGO নবায়ন ড্যাশবোর্ড নেওয়া হলো। এতে ২৫টা record, ৭টা filter, ৪টা KPI card আর একটা table আছে। Raw data আছে `DATA` const-এ, filter করা data `filtered`-এ, filter state `SEL`-এ। Sales বা HR report-এও প্রক্রিয়া হুবহু একই, শুধু schema আর glossary আলাদা।

**Data থেকে হিসাব করা sample উত্তর** (as_of ২ নভেম্বর ২০২৬):

| প্রশ্ন | উত্তর |
| --- | --- |
| বিভাগ অনুযায়ী কয়টা করে? | ঢাকা ৮, চট্টগ্রাম ৫, সিলেট ৩, রাজশাহী/খুলনা/ময়মনসিংহ/বরিশাল ২টা করে, রংপুর ১ |
| ঢাকায় কয়টা মেয়াদোত্তীর্ণ? | ৮টার মধ্যে ৬টা |
| দেশি না বিদেশি, কোনটায় expire বেশি? | বিদেশি ৫/৮ (৬২.৫%), দেশি ১১/১৭ (৬৪.৭%), প্রায় সমান |
| কারা কখনো নবায়ন করেনি? | ৩টা: ব্র্যাক উন্নয়ন প্রকল্প, শিক্ষা সম্প্রসারণ ট্রাস্ট, নদী রক্ষা কমিটি। তিনটাই বিদেশি, তিনটাই ১০ বছরের বিশেষ মেয়াদে |
| সবচেয়ে বেশি দিন ধরে expired কোনটা? | গ্রামীণ উন্নয়ন সংস্থা, ১৫ জানুয়ারি ২০২৪ থেকে (১০২২ দিন) |
| ৩০ দিনের মধ্যে কার মেয়াদ শেষ? | প্রান্তিক উন্নয়ন সংস্থা (২০ নভেম্বর), মানব উন্নয়ন ইনস্টিটিউট (২৮ নভেম্বর) |

**Report validation-এ যা ধরা পড়েছে:**

- "জরুরি (৩০ দিন)" KPI-তে লেখা ৩, আসল সংখ্যা ২। KPI HTML-এ hardcoded, আর page load-এ `updateKPIs()` call হয় না
- `TODAY` hardcoded করা ২ নভেম্বর। ১৬ নভেম্বরে "দিন বাকি" কলাম ১৪ দিন পিছিয়ে আছে
- `status` data-তে hardcoded, expiry থেকে হিসাব হয় না। সময় গেলে stale হবে
- "বিশেষ" badge-এ `var(--accent)` ব্যবহার হয়েছে, কিন্তু variable-টা define করা নেই

**Auto-summary যেমন হবে:** "২৫টার মধ্যে ১৬টা মেয়াদোত্তীর্ণ (৬৪%)। ঢাকা বিভাগে সবচেয়ে বেশি (৬টা)। ৩টা বিদেশি এনজিও কখনো নবায়ন করেনি। ২টার মেয়াদ ৩০ দিনের মধ্যে শেষ হচ্ছে।"

## Tech stack

পুরো stack open-source আর self-hosted।

| Layer | Tool | কেন |
| --- | --- | --- |
| Widget | Vanilla JS বা Preact, Shadow DOM-এ | ছোট bundle; host page-এর CSS-এর সাথে সংঘর্ষ হয় না |
| In-browser query | DuckDB-WASM | Browser-এই SQL, data বাইরে যায় না |
| Chart (উত্তরে) | Chart.js বা ছোট SVG renderer | হালকা |
| PDF | pdf.js | Manual report পড়ার জন্য |
| Backend | FastAPI | LLM proxy, NL-to-SQL, PII masking, audit log |
| Deep-dive SQL | AaizaQL বা একই ধরনের engine | Page-এর বাইরের প্রশ্ন |
| Rule engine | Python বা JS-এ intent pattern + SQL/NLG template | LLM ছাড়া mode |
| Extension (পরে) | Chrome MV3 | যেকোনো tab-এর report |

## Roadmap

```mermaid
flowchart LR
    P1["<b>P1 · MVP</b><br/>Widget + DuckDB-WASM<br/>Table/KPI extraction<br/>Rule-based intent<br/>Pilot: ২টা domain-এর report"]
    P2["<b>P2 · Trust</b><br/>Chart extraction<br/>Context Contract<br/>Provenance, Show SQL<br/>Report validation"]
    P3["<b>P3 · Deep-dive</b><br/>Backend NL-to-SQL<br/>Browser extension<br/>PDF report<br/>LLM plug-in (optional)"]
    P4["<b>P4 · Proactive</b><br/>Anomaly detection<br/>সাপ্তাহিক insight<br/>Multi-report তুলনা<br/>BI tool adapter"]
    P1 --> P2 --> P3 --> P4
```

P1 LLM ছাড়াই চলে, তাই যেকোনো client-এর কাছে policy-র বাধা ছাড়াই demo দেখানো যাবে। Universal হওয়াটা প্রমাণ করতে pilot হবে দুটো আলাদা domain-এর report-এ। প্রতিটা phase-এর সময়সীমা team capacity দেখে ঠিক করতে হবে।

## Success metrics, risks ও next steps

**Success metrics** (target এখনও ঠিক হয়নি, pilot-এর পর ঠিক হবে):

- Answer accuracy: একটা test set-এর প্রশ্নে সঠিক উত্তরের হার
- Coverage: কত শতাংশ প্রশ্ন "বুঝতে পারিনি" ছাড়া উত্তর পায়
- Latency: প্রশ্ন থেকে উত্তর পর্যন্ত সময়
- Adoption: প্রতি সপ্তাহে কতজন user আর কয়টা প্রশ্ন

**Risks:**

| Risk | প্রতিকার |
| --- | --- |
| DOM scraping ভেঙে যায় (page-এর layout বদলালে) | Report Context Contract আর popular BI tool-এর adapter |
| Domain jargon engine বোঝে না | Contract-এর `glossary`, আর বোঝা যায়নি এমন শব্দ log করা |
| LLM ভুল SQL লেখে | Schema validation, একবার retry, "Show SQL" |
| Rule engine-এ Banglish বানানের বৈচিত্র্য | Synonym dictionary + fuzzy match |
| বড় data (লক্ষ row) browser-এ ধীর | Page-এ শুধু aggregate, বাকিটা backend-এ |
| PII বাইরে যাওয়া | Masking, data minimization, audit log |

**Next steps:**

- [ ] Report Context Contract-এর spec লেখা (schema, glossary, filter, version)
- [ ] দুটো আলাদা domain-এর report-এ P1 prototype (যেমন FD-8 আর একটা sales dashboard)
- [ ] প্রতিটা pilot report-এর জন্য ৪০-৫০টা প্রশ্নের test set (বাংলা, English, Banglish)
- [ ] Product হিসেবে প্রথম target ঠিক করা: নিজেদের client project-এ embed, নাকি আলাদা SaaS widget
