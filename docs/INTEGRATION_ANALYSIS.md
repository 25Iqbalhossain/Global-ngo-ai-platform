# Integration Analysis

## 1. What was integrated

| | NGOAB Knowledge Assistant | NGO Report Composer |
|---|---|---|
| Purpose | RAG answers from documents (manuals, laws, forms) | Statistics / reports from the reporting database |
| Backend | FastAPI, package `app` | FastAPI, package `app` |
| Method | OpenSearch hybrid retrieval + Redis memory + GPT-4o-mini | Deterministic rule-based NL→SQL, YAML semantic layer, sqlglot read-only guard |
| Languages | Bangla / English / Banglish | Bangla / English (very little romanised Bangla) |
| Auth | Bearer tokens in a SQLite auth DB (single role) | None |
| Frontend | React+Vite admin dashboard (upload/dashboard) | Static JS app |
| Data | OpenSearch, Redis, auth SQLite | Reporting DB (MySQL/SQLite), read-only |

## 2. Conflicts found and how they were resolved

| Conflict | Resolution |
|---|---|
| Both projects use the Python package name `app` | Renamed to `ngoab` and `composer` (imports rewritten); original standalone entries kept (`ngoab/standalone.py`, `composer/main.py`). Tests of both projects were ported and still pass at their baseline. |
| Different dependency pins (fastapi 0.111 vs ≥0.115, pydantic) | One `requirements.txt`; both suites re-run on it. |
| Env var collisions (`LLM_MAX_RETRIES`, `DATABASE_URL`, `CORS_ORIGINS`, `LOG_LEVEL`) | One `.env`. Composer reads `ANALYTICS_*` first and falls back to the old names. |
| Two frontends | One React app. Composer's report rendering was re-implemented in React (`ReportView`). |
| Composer had no auth | Gateway enforces bearer auth + RBAC. Legacy `/api/*` Composer routes now need a token (`LEGACY_COMPOSER_REQUIRES_AUTH=true`, can be set false for old integrations). |
| NGOAB had a single role | Roles added in the gateway (`admin`, `analyst`, `user`) on top of the **unchanged** auth DB schema. |
| Composer cannot read romanised Bangla | Gateway-side Banglish→English vocabulary bridge; the rewrite is disclosed (`interpreted_as`, warnings). |

## 3. Decisions (deliberately non-destructive)

- No code from either project was deleted; changes inside them are small and listed below.
- **Databases are not merged** (see DATABASE_ARCHITECTURE.md).
- Analytics stays deterministic; the LLM fallback in Composer is opt-in per request and still passes through the SQL guard.
- Web search is off by default (`WEB_SEARCH_PROVIDER=none`).

## 4. Edits made inside the legacy code

| File | Change | Why |
|---|---|---|
| `ngoab/auth/database.py` | role helpers; token-expiry check fixed | RBAC; expired tokens were not rejected |
| `ngoab/auth/routes.py` | login throttle (5 failures / 300 s → 429) | brute-force protection |
| `ngoab/agents/web_agent.py`, `ngoab/utils/url_safety.py` | SSRF guard on URL fetch | fetched user-supplied URLs unchecked |
| `ngoab/config/settings.py` | default config paths `ngoab/config/...` | package rename |
| `composer/config.py` | `ANALYTICS_*` aliases | env collisions |

## 5. Known limitations / honest findings

- NGOAB's own suite has **29 failures that pre-exist** (recorded in `baseline/ngoab_failed.txt`); they are unchanged, not introduced.
- The old **Operations page** called Apify endpoints that do not exist in the backend; it is kept in the source but not linked.
- The knowledge pipeline (OpenSearch/Redis/OpenAI), live web search and Docker images were **not run end-to-end** in the build environment (no services, no internet). They are covered by fakes / mock transports in tests; run the smoke checklist in SETUP_GUIDE.md on a real host.
- SSRF guard validates DNS before fetching; a DNS-rebinding race remains as residual risk. Prefer egress filtering at the network level.
- The "share %" column in group tables is carried over from Composer's computation; for distinct-count measures it can exceed 100% (same behaviour as the original Composer UI).
