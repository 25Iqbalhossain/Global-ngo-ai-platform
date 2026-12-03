# Current product state

Audit date: 2026-12-03. Based on reading the code and running it, not on earlier documentation.
State described includes inherited Phase 1 security fixes and a new production legacy-boundary patch. Historical findings below are not independently reproduced in this environment.

## Status labels
| Code | Meaning |
|---|---|
| **IT** | Historical label: implemented with an automated test; current execution unverified |
| **IU** | Implemented but incompletely tested |
| **P** | Partially implemented |
| **C** | Configuration only (stored or settable, nothing executes it) |
| **N** | Not implemented |
| **F** | Future recommendation |

## Verification environment
Current environment: Python 3.11, Node 22.16.0. Python and npm dependencies are incomplete. No OpenSearch, Redis, LLM,
MySQL, PostgreSQL, Docker run or outbound web search was exercised.

## Baseline of the received archive
| Check | Result |
|---|---|
| Automated tests | Two existing suites plus fixtures are present; three new legacy-boundary tests added. Pytest stops at collection: missing sqlglot. Original legacy suites absent. |
| `scripts/ngoab/test_heading_chunking.py` | Historical report only; not rerun. |
| Frontend `npm run build` | Blocked: missing vite/client and node type definitions |
| Frontend `npm run lint` | Historical report only; not rerun |
| `npm audit` | Historical report only; current audit not verified |
| Python dependency audit | Not run |

## Historical defects reported and addressed in inherited Phase 1 code (not rerun)
1. Any account without a membership became **owner** of the default tenant.
2. A SQLite "connection" accepted any server path. Combined with 1, a lowest-role user queried the
   platform's own auth database (users and password-hash column).
3. A removed member was re-added as default-tenant owner on the next request.
4. A tenant admin could demote or remove the organization owner.
5. Table selection in agent configuration was stored but not enforced.
6. Any other tenant's users reached the shared knowledge base and default reporting database.
7. No query deadline on agent SQL; production accepted a publicly known default encryption key.
8. Private database hosts returned HTTP 500 instead of a client error.

## Historical sensitive material report (not present in current archive)
| Path | Content | Action |
|---|---|---|
| `backend/.env` | Populated, non-placeholder `OPENAI_API_KEY`; admin password identical to the example file | **Rotate the key; change the password** |
| `backend/data/auth/auth.db` | 1 user with password hash, 2 token hashes | Do not distribute |
| `backend/data/platform/platform.db` | 8 conversations, 20 messages, audit rows | Treat as real user data |
| `backend/data/uploads/upload_records.db` | Empty table | Do not distribute |
| `backend/logs/app.log` | ~3,300 lines of runtime log | Review, then delete |
| `frontend/dist/` | Build output | Rebuild rather than ship |

Current archive contains no populated .env, auth/platform/upload DB or runtime log at the listed paths. A demo SQLite database remains. No private-key/OpenAI-key pattern matches in a limited text scan; not a comprehensive secret audit. Rotate previously exposed credentials if the historical report is accurate. No `.git` directory was included.

## Feature inventory
| Area | Feature | Status | Evidence / limit |
|---|---|---|---|
| Identity | Username/password, bearer tokens, bcrypt | IU | Login and rejection tested; expiry and logout not |
| | Login throttle | IU | In-memory, per (user, IP); resets on restart; per process |
| | MFA, OIDC, SAML | N | |
| Tenancy | Tenants, memberships, safe provisioning | IU | |
| | Organization switching (API) | IU | Per user, not per session; no UI |
| | Organization creation API / onboarding | N | `create_tenant` is internal only |
| | Offices, departments, projects, teams, workspaces | N | |
| | Invitations | IU | Token returned to inviter; no email delivery or accept page |
| Authorization | Platform roles admin/analyst/user | IU | Global, not per tenant |
| | Membership roles owner/admin/analyst/member | IU | |
| | Custom roles, resource-level permissions | N | Agents have an `allowed_roles` list only |
| Analytics | Composer deterministic NL to SQL, SQL guard | IU | One report path and guard cases; parser coverage not measured |
| | Composer LLM fallback | IU | Not run |
| | Banglish bridge | IU | |
| Knowledge | Upload, ingestion, hybrid retrieval, grounded answers | IU | Not run here (no services) |
| | Tenant/role document isolation | P | Restricted to default tenant; no per-document ACL |
| Web | Search providers, URL safety | P | SSRF check tested; live search not; DNS rebinding race remains |
| Orchestration | Fixed agents, intent routing, chains, history | IU | Analytics route and history tested |
| Custom agents | Create, update, publish, role visibility | IU | |
| | Execution in the orchestrator | N | Separate preview endpoints only |
| | Instructions, collections, examples, language | C | Never read at runtime |
| | REST/OpenAPI tools, workflow steps, relationships | C | Nothing executes them |
| BYODB | SQLite sources: tenant folder, table allow-list, deadline, row cap | IU | |
| | Multi-source templates, no cross-DB joins | IU | Denial tested; successful multi-source run not |
| | LLM summary of results | IU | Sends result rows to the LLM provider; **no PII masking** |
| | PostgreSQL / MySQL connections | C | Stored only. No PostgreSQL driver in requirements |
| | Credential encryption (Fernet keyring) | IU | Production key check tested; rotation and re-encryption not |
| | Column permissions, PII masking, pooling | N | PII is only *flagged* by three column-name substrings |
| | Semantic layer versions and "approve" flag | C | YAML not validated; nothing consumes it |
| Platform DB | SQLite | IU | PostgreSQL control plane: N |
| Usage / billing | `usage_metering` table, plan field | C | Never written; no quotas |
| Audit | Tenant-scoped log and endpoint | IU | Mutable table; logins not recorded there; no UI |
| Frontend | Assistant, chat, knowledge, analytics, agents, history, profile, settings | IU | Build only; no UI tests |
| | Connections (list only), Team, Agent Builder | P | No add-connection or accept-invite screen |
| | Dark/light theme | IU | |
| | Bengali | P | Report language and some content; UI strings not localised |
| | RTL, WCAG 2.2 AA | N | Not assessed; few ARIA attributes |
| | Schema designer, MEAL, workflows, integrations, usage pages | N | |
| Integrations | KoBoToolbox, DHIS2, IATI, Google Drive, SharePoint, CSV/Excel data sources, custom REST | N | |
| Public surfaces | Marketing site, developer docs site, trust centre, status page | N | |
| Operations | Dockerfiles and compose | IU | Not built here |
| | Backup/restore, tenant export/deletion, retention, load tests, CI | N | |

## Open risks not fixed here
- Legacy public HTTP chat routes are now unmounted in production and the WebSocket is rejected before accept; runtime tests blocked. Development retains anonymous access by default. Production also forces legacy Composer authentication.
- `/knowledge/query` and legacy chat accept a client-chosen session id (possible memory cross-read).
- Uploads have no application size limit; nginx allows 5050 MB and the file is read into memory.
- Upload and chat errors can return internal exception text.
- CORS defaults include two plain-HTTP public IP origins.
- Tokens are kept in browser `localStorage`.
- Platform admins are operators over all accounts; agent enable/disable is platform-wide.
- A reused username can still see the earlier account's conversations.

## Current audit limits
The current run inspected architecture and core gateway code, routes, frontend route map, test fixtures, Docker configuration and archive inventory. Not every legacy file or UI component was behaviorally reviewed. No live service tests were performed. All prior IT labels are downgraded to IU pending execution.


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
