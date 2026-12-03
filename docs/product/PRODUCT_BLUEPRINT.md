# Product blueprint

**Global NGO Intelligence & Operations Platform**

> An AI-powered intelligence platform that helps NGOs and humanitarian organizations connect existing
> systems, understand organizational knowledge, analyze programmes, generate reports, and create secure
> custom AI agents.

Everything here is design intent. For what exists, see CURRENT_PRODUCT_STATE.md.
Personas, plans and positioning are **hypotheses to validate in pilots**, not research findings.

## 1. Organization model
`Organization (tenant) > Office (headquarters | regional | country) > Department > Project > Team`, plus
`Workspace` as the sharing boundary for agents, connections, documents and reports.

- One table `org_units(id, tenant_id, parent_id, kind, name)`; do not create a table per level.
- Roles: Owner, Admin, Analyst, Member, and custom roles as named permission sets.
- Grants: `(principal, role, scope = tenant | org_unit | workspace | resource)`; deny by default.
- Tenant and workspace selection are server-side state, verified against membership on every request.

## 2. Modules

### A. AI Assistance
- **Persona:** any staff member. **Problem:** answers are spread across manuals, databases and people.
- **Features:** routed chat, explicit agent choice, citations, history, EN/BN/Banglish.
- **Journey:** ask, see which agent and sources were used, follow up, save or share.
- **UI:** Assistant, Chat, History.
- **API:** existing `/ai/chat[/stream]`, `/conversations`; add custom agent ids and feedback.
- **Data:** conversations, messages, feedback.
- **Security:** per-agent permission on every call; retrieved text is untrusted input.
- **Acceptance:** every factual answer shows a source or says it has none; no cross-user or cross-tenant history.

### B. Knowledge Hub
- **Persona:** programme and compliance staff. **Problem:** policies are hard to find and go stale.
- **Features:** collections, upload, versioning, review/expiry dates, document permissions.
- **Journey:** create collection, upload, review extraction, publish, ask.
- **UI:** Collections, Document detail, Upload queue.
- **API:** `/collections`, `/collections/{id}/documents`, ingestion job status.
- **Data:** collections, documents, versions, acl, ingestion_jobs.
- **Security:** mandatory tenant and ACL filter applied by code at retrieval; size/type limits; malware scan; isolated parser worker.
- **Acceptance:** a user without access never receives a chunk, citation or title from a document.

### C. Data Connections
- **Persona:** data or IT officer. **Problem:** programme data sits in separate systems.
- **Features:** add, test, introspect, select tables/columns, rotate credentials, health.
- **Journey:** enter read-only credentials, privilege check, select schema, mark PII, approve.
- **UI:** Connections, Add wizard, Connection health.
- **API:** `/connections` CRUD, `/test`, `/introspect`, `/permissions`.
- **Data:** connections, secrets (key version), schema_snapshots, column_policies.
- **Security:** encrypted secrets, egress allow-list, address pinning, read-only proof, worker isolation.
- **Acceptance:** a writable account is rejected; private and metadata addresses are unreachable.

### D. Semantic Layer
- **Persona:** analyst. **Problem:** raw schemas do not express indicators.
- **Features:** entities, measures, dimensions, joins within one source, synonyms (EN/BN), versioned approval.
- **Journey:** auto-draft from schema, edit, validate against sample questions, a second person approves.
- **UI:** Schema Designer, Version diff, Test bench.
- **API:** `/connections/{id}/semantic` with validate, approve, rollback.
- **Data:** semantic_layers (extend), test_cases.
- **Security:** expressions parsed by SQLGlot; only approved versions are routable.
- **Acceptance:** invalid or unapproved YAML can never produce a query.

### E. Analytics & Reports
- **Persona:** programme manager, M&E officer. **Problem:** reporting is manual and slow.
- **Features:** deterministic questions, charts, accessible tables, saved and scheduled reports, export.
- **Journey:** ask, check the "understood as" chips, view, save, export.
- **UI:** Analytics, Saved reports.
- **API:** existing `/analytics/*` made source-aware; `/reports`.
- **Data:** reports, report_runs.
- **Security:** table/column authorization, row caps, budgets, PII masking.
- **Acceptance:** the same question on the same data gives the same numbers; SQL is inspectable.

### F. AI Agent Studio
- **Persona:** tenant admin or power analyst. **Problem:** each programme needs a different assistant.
- **Features:** templates (analytics, knowledge, web, API, MEAL, donor reporting, finance, hybrid, custom), sources, tools, test, publish, version, rollback.
- **Journey:** choose template, attach approved sources, write instructions, run test set, publish to roles.
- **UI:** existing Agent Builder, plus Test and Versions.
- **API:** existing `/agents/custom`; add versions, evaluate, and orchestrator execution.
- **Data:** tenant_agents, agent_versions, evaluations.
- **Security:** effective permission = caller AND agent AND resource, checked in code. Instructions are data and cannot widen it.
- **Acceptance:** an adversarial prompt cannot read an unlisted source or call an unlisted tool.

### G. Workflow Automation
- **Persona:** operations lead. **Problem:** recurring multi-step reporting.
- **Features:** DAG, conditions, retries, error branches, human approval, schedules, traces.
- **Journey:** build from template, dry run, approve, schedule, inspect trace.
- **UI:** Workflow Builder, Runs, Approvals.
- **API:** `/workflows`, `/runs`, `/approvals`.
- **Data:** workflows, versions, runs, step_runs, approvals.
- **Security:** typed nodes only, no user code; runs with a stored grant re-checked at each step.
- **Acceptance:** a removed user's scheduled run stops; every step is traceable.

### H. MEAL Intelligence
- **Persona:** MEAL officer. **Problem:** indicator tracking against plans is fragmented.
- **Features:** logframe, indicators, targets, disaggregation, data quality flags, feedback log.
- **Journey:** define logframe, map indicators to semantic measures, review variance, annotate.
- **UI:** Logframe, Indicator dashboard.
- **API:** `/meal/frameworks`, `/indicators`, `/observations`.
- **Data:** frameworks, results, indicators, targets, observations.
- **Security:** project-scoped grants; beneficiary-level data minimised; small-group suppression.
- **Acceptance:** every value traces to a source, period and calculation.

### I. Donor & Financial Intelligence
- **Persona:** grants and finance staff. **Problem:** donor reports repeat manual assembly.
- **Features:** grants, budget vs actual, reporting calendar, template-based drafts.
- **Journey:** register grant, map data, generate draft, review, approve, export.
- **UI:** Grants, Report calendar, Draft review.
- **API:** `/grants`, `/donor-reports`.
- **Data:** donors, grants, budget_lines, report_templates.
- **Security:** finance permission; approval before export; figures only from deterministic queries.
- **Acceptance:** no narrative number differs from its source query.

### J. Programme Operations
- **Persona:** project manager. **Problem:** no single view of projects, places and status.
- **Features:** project register, locations, milestones, risks.
- **Journey:** create or import project, link grants and indicators, update status.
- **UI:** Projects, Project detail.
- **API:** `/projects`, `/milestones`, `/risks`.
- **Data:** projects, locations, milestones, risks.
- **Security:** project-scoped access; sensitive locations restricted.
- **Acceptance:** users see only granted projects, including in search and AI answers.

### K. Organization Administration
- **Persona:** owner/admin. **Problem:** access control and accountability.
- **Features:** units, workspaces, members, roles, SSO, audit, retention, export, deletion.
- **Journey:** create org, invite, assign roles, enforce MFA, review audit.
- **UI:** Team, Roles, Audit, Settings, Usage.
- **API:** existing `/members`, `/invites`, `/tenants/*`; add the rest.
- **Data:** tenants, org_units, roles, grants, audit_log.
- **Security:** re-authentication for destructive actions; ownership transfer is explicit.
- **Acceptance:** export and deletion are complete and evidenced.

### L. Integrations
- **Persona:** data/IT officer. **Problem:** data must be copied by hand.
- **Features:** connector catalogue, auth, sync schedule, mapping, run history.
- **Journey:** choose connector, authorise, map fields, test, schedule.
- **UI:** Integrations, Connector detail, Sync runs.
- **API:** `/integrations`, `/syncs`.
- **Data:** connector_instances, credentials, sync_runs, mappings.
- **Security:** least scope, encrypted tokens, egress allow-list, signed webhooks.
- **Acceptance:** listed as "supported" only with a connector and integration tests against a real or official sandbox instance.

Connector order (proposed): CSV/Excel, PostgreSQL, MySQL, KoBoToolbox, DHIS2, custom REST, Google Drive,
SharePoint, IATI. **All are currently unsupported** (SQLite demo only). Contract:
`describe(), test(), discover(), read(cursor)`, run in a worker.

## 3. Surfaces
| Surface | Notes |
|---|---|
| Marketing website | Static, separate deploy, no customer data |
| Customer app | React + Vite; keep the current design system |
| Developer docs | Generated from OpenAPI plus guides |
| Security & Trust Center | Facts and policies only; no certification claims |
| Status page | Hosted outside the product's infrastructure |

App navigation: Dashboard, AI Assistance, Knowledge Hub, Connections, Schema Designer, Analytics, MEAL,
Agent Studio, Workflows, Integrations, Team, Audit, Usage & Billing, Settings.
Quality bar: externalised EN/BN strings, logical CSS properties for later RTL, responsive, WCAG 2.2 AA
target, dark/light, table alternative for every chart, loading/empty/error state on every data view.

## 4. Commercial strategy
### Personas (hypotheses)
Country director; MEAL officer; grants/finance manager; data/IT officer; field programme officer.

### Positioning
Compare against categories, and verify any named competitor before publishing a claim: spreadsheets and
manual reporting; general BI tools; general AI chat assistants; M&E and data-collection platforms; custom builds.
**Candidate differentiators:** deterministic inspectable analytics; works over existing systems; Bangla,
English and Banglish; tenant-controlled agents; private deployment option. Only the first and third exist in code today.

### Plans (structure only; no prices, willingness to pay is unknown)
| | Community | Growth | Enterprise | Private Cloud |
|---|---|---|---|---|
| Hosting | Shared | Shared | Shared or dedicated | Customer-controlled |
| Limits | Low fixed quotas | Higher quotas | Contracted | Capacity based |
| Identity | Password + MFA | + OIDC | + SAML, custom roles | Customer IdP |
| Support | Community | Business hours | Agreed SLA | Agreed SLA |

### Quotas, metering, cost
- Meters: users, connections, documents/storage, queries, rows returned, LLM input/output tokens, tool calls, workflow runs.
- Enforce by atomic reserve-then-settle before execution; append-only `usage_events`, rolled into `usage_metering`.
- Cost per tenant = tokens x provider rate (versioned rate table) + storage + compute estimate. Set prices after pilot measurements.

### Onboarding
Create org, enforce MFA, load sample data, connect one source, approve schema, run first report, invite team.

### Pilot
2-4 organizations, synthetic or explicitly approved data, a signed data agreement, 8-12 weeks. Measure time
to first correct report, answer correctness on an agreed test set, weekly active users, support load.
Exit: no open critical issue and written confirmation that the target workflows work.

### Public launch
Entry gates are the 15 definition-of-done criteria. Sequence: private pilot, invited beta, general availability.

## Production legacy compatibility
Authenticated customer APIs retain their existing routes. Anonymous legacy widget routes are development-only; a future public widget requires a separately approved public corpus, rate limits and isolated sessions. This is a deliberate production compatibility change.


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
