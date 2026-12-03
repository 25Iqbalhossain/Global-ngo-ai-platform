# Product gap analysis

Priority: **P0** blocks any external pilot, **P1** blocks a paid pilot, **P2** blocks public launch.

| # | Gap | Today | Needed | Pri | Phase |
|---|---|---|---|---|---|
| 1 | Secrets and data in source archive | Historical exposure; absent in current archive | Rotate, remove, secret scanning in CI | P0 | 0 |
| 2 | No version control or CI | Archive only; two existing suites present | Git, protected main, CI running tests/build/audit | P0 | 0 |
| 3 | Anonymous legacy chat | Production blocked in code; tests pending | Widget key with origin allow-list and rate limit, or disable | P0 | 1 |
| 4 | Tenant lifecycle | No create/onboard API or UI | Create org, invite email, accept screen, switcher | P1 | 1 |
| 5 | Control plane on SQLite | Single node | PostgreSQL, migration tool, repository interface | P1 | 1 |
| 6 | Auth hardening | Password only | MFA, session management, OIDC | P1 | 1/9 |
| 7 | PostgreSQL/MySQL BYODB | Stored only | Drivers, read-only privilege check, pooling, egress control, real tests | P1 | 2 |
| 8 | Column permissions and PII | None | Column allow-list, masking before response and LLM | P1 | 2 |
| 9 | Semantic layer | Unused YAML | Schema-validated, approved version drives Composer per connection | P1 | 3 |
| 10 | Dynamic agent runtime | Fixed registry | Tenant agents routed through the orchestrator | P1 | 4 |
| 11 | Quotas and metering | Empty table | Enforced limits before execution | P1 | 4 |
| 12 | Knowledge tenancy | Default tenant only | Tenant filter in index, Redis keys, upload store; document ACL | P1 | 4 |
| 13 | Tools and workflows | JSON only | Safe HTTP executor, DAG engine, approvals, traces | P2 | 5 |
| 14 | NGO connectors | None | Start with CSV/Excel, then KoBoToolbox | P2 | 6 |
| 15 | Frontend completeness | Core pages | Missing pages, i18n, accessibility audit, UI tests | P2 | 7 |
| 16 | Public surfaces and billing | None | Site, docs, trust centre, status, billing | P2 | 8 |
| 17 | Operability | None | Backups with restore drill, export/delete, load test, monitoring | P2 | 9 |
| 18 | Legacy NGOAB test baseline | Missing | Recover the original suites; add AI evaluation set (EN/BN/Banglish) | P1 | 0/9 |

## Definition-of-done scorecard
| Criterion | State |
|---|---|
| 1 Tenant isolation proven | Not met. Targeted tests only; knowledge store unpartitioned |
| 2 PostgreSQL/MySQL BYODB | Not met |
| 3 SQL authorization incl. tables and columns | Tables for SQLite only; columns not met |
| 4 Custom agents through orchestrator | Not met |
| 5 Safe tool registry | Not met |
| 6 Workflow engine tested | Not met |
| 7 Documents tenant and role isolated | Not met |
| 8 Quotas enforced | Not met |
| 9 Backup/restore demonstrated | Not met |
| 10 Critical security issues resolved | Not met. Eight fixed; historical key rotation unverified, legacy boundary tests pending; no external review |
| 11 AI evaluation gates | Not met |
| 12 Load tests documented | Not met |
| 13 Pilot validation | Not met |
| 14 Legal/privacy review | Not met |
| 15 Reproducible clean deployment | Not verified |

**The platform is not launch-ready.**


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
