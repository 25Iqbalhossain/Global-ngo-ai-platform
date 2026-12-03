# Architecture

```
Browser (React SPA, one login)
   │  /api/v1/*  (bearer token)            nginx (frontend container) proxies /api and /ws
   ▼
Gateway (FastAPI, backend/gateway)
   ├─ security: token → Principal(role, permissions)
   ├─ Orchestrator ── IntentClassifier (rules + Composer parse signal + EN/BN/Banglish cues)
   │        ├─ NGO Agent        auto-routes to one specialist (chains only when necessary)
   │        ├─ Knowledge Agent ─► ngoab (OpenSearch hybrid, Redis memory, GPT-4o-mini)
   │        ├─ Analytics Agent ─► composer (rules → spec → sqlglot guard → read-only SQL)
   │        └─ Web Agent       ─► search provider + SSRF-guarded fetch + cited summary
   ├─ PlatformDB (SQLite): conversations, messages, agent_settings, audit_log
   └─ Services container: lazy, throttled start of each subsystem; one failing subsystem never blocks others
```

## Packages

| Package | Role |
|---|---|
| `gateway` | new: app factory, API v1, auth/RBAC, orchestrator, agents, adapters, platform DB |
| `ngoab` | original NGOAB code (renamed from `app`) |
| `composer` | original Composer code (renamed from `app`) |

Run from `backend/`: `uvicorn main:app`. Both originals still start standalone.

## Principles
1. **Isolation** – subsystems start lazily; if OpenSearch/Redis is down, analytics still works and `/health` reports `down` for knowledge only.
2. **Determinism** – analytics never calls an LLM unless the request opts in; every SQL statement passes the sqlglot guard (SELECT-only, allow-listed).
3. **Least privilege** – each agent call re-checks the caller's permission, including inside chains.
4. **No silent rewrites** – anything the platform changes about a question (Banglish bridge, follow-up merge) is returned in `interpreted_as` / `warnings`.
5. **Untrusted web content** – summarised by the LLM under an "untrusted" instruction; extractive fallback without an LLM.

## Roles and permissions

| Role | Permissions |
|---|---|
| admin | ai:chat, knowledge:query, knowledge:manage, analytics:report, web:search, agents:manage, users:manage, system:read |
| analyst | ai:chat, knowledge:query, analytics:report, web:search, system:read |
| user | ai:chat, knowledge:query, web:search |

## Frontend
React 19 + Vite + TypeScript. Sidebar: AI Assistance (3 agent cards → streaming chat), Knowledge Base, Analytics & Reports, Agent Management, Conversation History, User Profile, Settings. Chat streams NDJSON; reports (KPIs, SVG bar chart, group/pivot/list tables, narrative, insights) render inline. Model text is escaped; only http(s) links and bold are allowed.
