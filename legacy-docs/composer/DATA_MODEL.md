# NGO Report Composer: Data Model

This page describes the data the service reads and how it is organised into report subjects. The service reads the
Laravel application's MySQL database `ngoaborangebd_db`, **read-only**. It creates no tables of its own.

The model is declared in one file, [`app/semantic/semantic_layer.yaml`](../app/semantic/semantic_layer.yaml). The Python
code does not know the schema. The YAML has three layers:

1. **Tables:** the real MySQL tables, each with a short alias (`n` = `fd_one_forms`). Some aliases are **derived
   tables**: a fixed read-only `SELECT` that cleans or combines raw data first.
2. **Edges:** how the aliases join. The compiler plans the joins automatically from this list.
3. **Entities and fields:** the 9 report subjects (NGO, project, expert, …) and their 92 fields. Each field maps
   words to an SQL expression and has a Bangla and an English label.

See also: [ARCHITECTURE.md](ARCHITECTURE.md) (how a question becomes SQL), [API.md](API.md), and
[examples/](../examples/README.md) (`python -m examples.walkthrough` prints the SQL each question produces).

---

## In two pictures

**Picture 1: what data there is.** The NGO is in the middle. Every application form (project, expert, relief,
donation, fund release, renewal) belongs to one NGO. There are two kinds of place: the NGO's **office**, and
**where a project or relief works** (from the area tables).

![The data in one picture: the NGO (fd_one_forms) in the middle; FD-6 projects with working areas, donors, sector and SDGs; FD-9 experts; FD-8 renewals; FD-7 relief with areas; FC-1 donations with donors; FD-2 fund releases in three tables; geography lookup tables for office and working-area locations](images/data-model-overview.svg)

**Picture 2: how a table becomes a report.** (1) The raw MySQL tables. (2) The YAML gives each table a short
name, cleans messy data in derived tables, says how tables join, and maps words such as "জেলা" to columns.
(3) The report subjects a question can be about. The bottom row follows one real question from its words to the
answer.

![From database table to report: layer 1 database tables, layer 2 semantic layer (aliases, derived tables, joins, fields, values), layer 3 report subjects; worked example "বিভাগ অনুসারে প্রকল্প এলাকা" from words to YAML to SQL to the report](images/data-model-layers.svg)

*Source files: [`images/data-model-overview.svg`](images/data-model-overview.svg),
[`images/data-model-layers.svg`](images/data-model-layers.svg) (plain SVG, edit in any text or vector editor).
The sections below give the details: every table, every derived table and every subject.*

---

## 1. Source tables (MySQL)

Row counts are from the real database when it was profiled (November 2026). The demo database
(`app/db/demo_seed.py`) has the same tables and quirks, with fake data.

```mermaid
erDiagram
    divisions ||--o{ fd_one_forms : "division_id"
    districts ||--o{ fd_one_forms : "district_id"
    upazilas  ||--o{ fd_one_forms : "upozila_id"

    fd_one_forms ||--o{ fd6_forms : "fd_one_form_id"
    fd_one_forms ||--o{ fd9_forms : "fd_one_form_id"
    fd_one_forms ||--o{ fd7_forms : "fd_one_form_id"
    fd_one_forms ||--o{ fc1_forms : "fd_one_form_id"
    fd_one_forms ||--o{ ngo_renew_infos : "fd_one_form_id"

    fd6_forms ||--o{ fd6_form_prokolpo_areas : "fd6_form_id"
    fd6_forms ||--o{ donor_organization_information : "fd6Id"
    fd6_forms ||--o{ s_d_g_development_goals : "fc1_form_id (type fd6)"
    fd6_forms ||--o{ fd2_forms : "fd_six_form_id (text)"
    project_subjects ||--o{ fd6_forms : "subject_id (text, may be a list)"
    donors ||--o{ donor_organization_information : "donor_id"

    fd7_forms ||--o{ fd7_form_prokolpo_areas : "fd7_form_id"
    fd7_forms ||--o{ fd2_form_for_fd7_forms : "fd7_form_id"
    project_subjects ||--o{ fd7_forms : "subject_id"

    fc1_forms ||--o{ donation_receive_details : "fc1_form_id"
    fc1_forms ||--o{ fd2_form_for_fc1_forms : "fc1_form_id"
    project_subjects ||--o{ fc1_forms : "subject_id"
    donors ||--o{ donation_receive_details : "donor_id"

    districts ||--o{ fd6_form_prokolpo_areas : "district_name (id as text)"
    districts ||--o{ fd7_form_prokolpo_areas : "district_name (id as text)"

    fd_one_forms {
        int id PK
        varchar organization_name
        varchar organization_name_ban
        varchar ngo_type "Local or Foreign"
        varchar status "Accepted, Ongoing, Submitted"
        date reg_start_date
        date reg_end_date
        bigint final_registration_number
        varchar gender "head of NGO, mostly NULL"
        int division_id FK
        int district_id FK
        int upozila_id FK
    }
    fd6_forms {
        int id PK
        int fd_one_form_id FK
        varchar ngo_prokolpo_name
        varchar ngo_prokolpo_total_budget "text, commas"
        varchar ngo_prokolpo_start_date "text, mostly M/D/YYYY"
        varchar ngo_prokolpo_end_date
        varchar subject_id "sector id or list"
        varchar status "Accepted, Review, forward"
    }
    fd6_form_prokolpo_areas {
        int id PK
        int fd6_form_id FK
        text division_name "id as text"
        text district_name "id as text"
        text upozila_name "id as text"
        varchar allocated_budget
        varchar number_of_beneficiaries
        varchar prokolpo_year "one row per project year"
    }
    fd9_forms {
        int id PK
        int fd_one_form_id FK
        varchar fd9_foreigner_name
        varchar fd9_nationality_or_citizenship "free text"
        varchar fd9_offered_post
        varchar fd9_extension_date "stay end"
        varchar fd9_passport_expiration_date
    }
    fd7_forms {
        int id PK
        int fd_one_form_id FK
        varchar ngo_prokolpo_name
        varchar status "Accepted = approved"
    }
    fc1_forms {
        int id PK
        int fd_one_form_id FK
        varchar prokolpo_name
        varchar total_amount "text, commas"
    }
    s_d_g_development_goals {
        int id PK
        int fc1_form_id "FD-6 id when type = fd6"
        varchar type "fd6, fd7, fc1"
        longtext goal "3 or JSON list"
    }
    ngo_renew_infos {
        int id PK
        int fd_one_form_id FK
        datetime created_at
        varchar status
    }
```

| Area | Table | Holds | Rows |
|---|---|---|---|
| NGO (FD-1) | `fd_one_forms` | Registered NGOs | 2,834 |
| Geography | `divisions`, `districts`, `upazilas` | Bangla (`bn_name`) and English (`name`) names | lookup |
| Projects (FD-6) | `fd6_forms` | Projects | 2,228 |
| | `fd6_form_prokolpo_areas` | Where projects work, allocation and beneficiaries per place and project year | 10,890 |
| | `donor_organization_information` → `donors` | A project's donors (one row per donor per budget year) | |
| | `project_subjects` | The 37 sectors (English names; Bangla labels are in the YAML) | 37 |
| | `s_d_g_development_goals` | SDGs and targets (`type = 'fd6'`) | 7,554 |
| Experts (FD-9) | `fd9_forms` | Foreign experts | 475 |
| Relief (FD-7) | `fd7_forms`, `fd7_form_prokolpo_areas` | Emergency relief projects and their areas | 766 approved |
| Donations (FC-1) | `fc1_forms`, `donation_receive_details` → `donors` | One-time foreign donations | 1,282 |
| Fund release (FD-2) | `fd2_forms`, `fd2_form_for_fd7_forms`, `fd2_form_for_fc1_forms` | Fund-release requests for FD-6, FD-7 and FC-1 | ~4,900 |
| Renewal (FD-8) | `ngo_renew_infos` | Renewal applications | 21 |
| Parser words only | `countries`, distinct `fd9_offered_post` | Words the parser recognises, loaded at startup (`gazetteer`) | |

**Not used:**
- `fd9_one_forms`: none of its rows match an expert.
- `sub_sector_activities`: 48 projects only.
- `goals`: the SDG names are in the YAML.
- Workflow and log tables (`statuses`, `activity_logs`, notes, letters).

---

## 2. Semantic layer: aliases, derived tables and joins

```mermaid
flowchart LR
    subgraph geo["Geography"]
        dv["dv / ds / uz<br/>NGO office"]
        rgeo["rv / rd / ru<br/>relief area"]
        pgeo["pv / pd / pu<br/>project area"]
    end

    n["n<br/>fd_one_forms"]
    p["p<br/>fd6_forms"]
    e["e<br/>fd9_forms"]
    r["r<br/>fd7_forms"]
    fc["fc<br/>fc1_forms"]
    ps["ps<br/>project_subjects"]

    dn(["dn: first donor"])
    sl(["sl: SDG list"])
    pb(["pb: area totals"])
    al(["al / lv / lu:<br/>district / division / upazila list"])
    sg(["sg: project × SDG"])
    area(["av / ad / au:<br/>project × place"])
    pa(["pa: project × place<br/>approved, de-duplicated"])
    ra(["ra: approved relief<br/>project × area"])
    fx(["fx: first donor"])
    fr(["fr: FD-2, 3 tables combined"])
    fb(["fb: FD-2 total per project"])
    sx(["sx: FD-6 + FD-7 + FC-1<br/>by sector"])
    rn(["rn: registered NGOs<br/>with an end date"])
    rl(["rl: latest renewal application"])

    n --> dv
    p --> n
    e --> n
    fc --> n
    fc --> fx
    p --> dn
    p --> ps
    p --> sl
    p --> pb
    p --> al
    sg --> p
    area --> p
    pa --> p
    pa --> pgeo
    ra --> r
    r --> n
    ra --> rgeo
    fr --> n
    fr --> p
    fr --> fb
    sx --> n
    rn --> n
    rn --> rl
```

Arrows are the `edges` in the YAML and point from the "many" side to the "one" side (an expert → its NGO).
Rounded boxes are derived tables. Following an arrow backwards (project → its SDGs or districts) can return several
rows per project. List reports then use `DISTINCT`, and counts always use `COUNT(DISTINCT key)`.

### Derived tables and why they exist

| Alias | Source | Problem it solves |
|---|---|---|
| `dn` | `donor_organization_information` + `donors` | A project has one donor row per donor per budget year; joining them all would repeat its budget. Shows the first donor only; filtering by donor checks all of them (`filter_expr`) |
| `ra` | FD-7 areas + `fd7_forms` | Approved relief only, one row per project × area; area IDs are stored as text |
| `fx` | `donation_receive_details` + `donors` | First-listed donor of each FC-1 donation |
| `fr` | 3 FD-2 tables (+ FD-7 / FC-1 for names) | One fund-release subject; exact duplicates removed; ids kept unique per source (+10,000,000) |
| `fb` | `fd2_forms` | Total amount released per FD-6 project |
| `sx` | `fd6_forms` + `fd7_forms` (+ areas) + `fc1_forms` + `project_subjects` | Sector expenditure from approved FD-6, approved FD-7 and all FC-1; a list of sector codes becomes "Multiple sectors" |
| `rn` | `fd_one_forms` | Registered NGOs (not cancelled or in process) with a registration end date |
| `rl` | `ngo_renew_infos` | Each NGO's latest renewal application and the number of applications |
| `sg` / `sl` | `s_d_g_development_goals` | `'3'` or `'["3"]'` read as "SDG 3", junk rows dropped; one row per project × SDG for grouping, or one SDG list per project for display |
| `av` / `ad` / `au` / `al` / `lv` / `lu` | FD-6 areas + geography | Project division, district and upazila = where the project works; `al` / `lv` / `lu` = the project's district / division / upazila list (list columns shown via `list_as` when a question filters on a place) |
| `pa` / `pb` | FD-6 areas + `fd6_forms` | Approved projects; one row per project × place. Area rows repeat per project year with the same beneficiaries, and some are duplicate uploads, so allocation = sum of distinct rows and beneficiaries = largest yearly figure. `pb` = per-project totals |

---

## 3. Report subjects (entities)

```mermaid
flowchart TB
    subgraph S["Report subjects (entities)"]
        ngo["ngo<br/>base n"]
        project["project<br/>base p"]
        expert["expert<br/>base e"]
        relief["relief<br/>base ra"]
        donation["donation<br/>base fc"]
        fd2["fd2<br/>base fr"]
        spend["spend<br/>base sx"]
        parea["parea<br/>base pa"]
        renewal["renewal<br/>base rn"]
    end
    project -. "NGO fields via p → n" .-> ngo
    expert -. "e → n" .-> ngo
    relief -. "ra → r → n" .-> ngo
    donation -. "fc → n" .-> ngo
    fd2 -. "fr → n" .-> ngo
    spend -. "sx → n" .-> ngo
    renewal -. "rn → n" .-> ngo
    parea -. "pa → p → n" .-> project
```

| Subject | Base | One counted item | Priority | Fields | Example question |
|---|---|---|---|---|---|
| `ngo` | `n` | NGO | 1 | 13 | এনজিও তালিকা · NGOs by division and type |
| `project` | `p` | FD-6 project (any status) | 2 | 20 | এসডিজি অনুসারে প্রকল্প · জেলা অনুসারে প্রকল্প |
| `expert` | `e` | Foreign expert | 3 | 13 | দেশ অনুসারে বিদেশী বিশেষজ্ঞ |
| `relief` | `ra` | Approved FD-7 project | 4 | 10 | জেলা অনুসারে ত্রাণ বরাদ্দ |
| `donation` | `fc` | FC-1 donation | 5 | 9 | শীর্ষ ১০ দাতা দেশ অনুদানের পরিমাণ অনুসারে |
| `fd2` | `fr` | FD-2 request | 6 | 5 | উৎস অনুসারে অর্থছাড়ের পরিমাণ |
| `spend` | `sx` | Approved project / activity | 7 | 5 | খাত অনুসারে ব্যয় |
| `renewal` | `rn` | Registered NGO with an end date | 8 | 5 | এফডি-৮ নবায়ন তথ্য |
| `parea` | `pa` | Approved FD-6 project with area data | 9 | 10 | বিভাগ অনুসারে প্রকল্প এলাকা |

Every subject can also use the fields of the tables it reaches through the joins: a project report can filter by
NGO type, a relief report by NGO name. When a question names several subjects, the highest priority becomes the
subject; the others are used as fields where possible.

Each entity in the YAML declares:
* `key`: what `COUNT(DISTINCT …)` counts;
* `synonyms`: the words that select it;
* `list_columns`: columns every list shows (default: `name_field`); other list columns appear only when the question mentions their field;
* `default_columns`: the full BA column set (fields here may be shown even with `filter_expr`);
* `summary`: the KPI tiles;
* `insights`: the alerts;
* `date_field` / `expiry_field`: which date time words apply to.

### A field, in YAML

```yaml
project.district:
  entity: project
  label: প্রকল্পের জেলা          # Bangla label
  label_en: Project district     # English label
  expr: ad.name                  # SQL expression (alias ad -> derived table, joins planned automatically)
  filter_expr: "p.id IN (SELECT … WHERE districts.bn_name $cond)"   # filtering: works there (any area)
  type: text                     # text | date | num | money
  synonyms: [জেলা, district, zila, প্রকল্পের জেলা]
```

Field values come from three places:
* `values` / `value_labels` in the YAML: fixed lists such as sectors, SDGs and statuses;
* the database at startup (`gazetteer`): district, country and NGO names;
* value maps for messy free text: `country_map.yaml`, `fd2_year_map.yaml`.

---

## 4. Data rules built into the model

| Problem in the source data | Handled by |
|---|---|
| FD-6 dates are text, mostly `M/D/YYYY` | `{date:col}` template (MySQL and SQLite) |
| Money is text with commas (`'1,23,456'`) | `{num:REPLACE(col, ',', '')}` |
| Geography IDs stored as text; several IDs in one cell | Derived tables join only single IDs; the rest are "Not recorded" |
| Countries and nationalities in free text, mixed spellings | `value_map: country` (`country_map.yaml`) |
| Same FD-2 request stored twice | `fr` groups exact duplicates |
| Project area rows repeated per year / uploaded twice | `pa` de-duplicates; beneficiaries = maximum |
| Sector code list (`'7,5,1'`) | Shown once as "Multiple sectors", money not split |
| NGO Bangla name mostly empty | `COALESCE(organization_name_ban, organization_name)` |
| Renewals rarely recorded in `ngo_renew_infos` | Renewal status from `reg_end_date` |

**Approved only:** relief, project areas and sector expenditure count only approved forms (`status = 'Accepted'`).
The plain project report counts all FD-6 forms. FC-1 has no approval status, so all donations count.

The assumptions checked against the real data are listed in README ("Schema assumptions to verify") and CLAUDE.md
("Known assumptions about the real schema"). Report numbers are checked against independent Python computations from
the raw tables in `tests/` (demo database) and `tests/test_live_db.py` (real database).

## 5. Changing the model

* **New word:** add it to `synonyms` or `values` in the YAML.
* **New column:** add a field (`entity`, `label`, `label_en`, `expr`, `type`).
* **New table:** add an alias under `tables` and its join under `edges`.
* **New report subject:** an `entities` block, its fields, a narrative branch in `app/core/report.py`, demo data and a
  test. `entities.renewal` is a small, complete example.

`SemanticLayer.validate()` checks the YAML when the service starts. Step-by-step instructions are in the "How to…"
section of [CLAUDE.md](../CLAUDE.md).
