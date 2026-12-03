# Feature roadmap

Each phase ends with: phase tests, full regression, frontend build, docs, decision records, risk report.
No dates are given: team size and capacity are unknown.

| Phase | Scope | Exit criteria | State |
|---|---|---|---|
| 0 Baseline | Audit, product docs, tests, remove secrets, Git + CI | Clean repo, green CI | Audit refreshed; runtime tests blocked; rotation and CI open |
| 1 SaaS foundation | Safe membership, ownership, switching; org create/onboard; UI; legacy widget lock-down; PostgreSQL control plane; MFA | Isolation suite green on SQLite and PostgreSQL | Inherited security slice plus production legacy lockdown patch; runtime verification pending |
| 2 Production BYODB | PostgreSQL/MySQL adapters in a worker, privilege check, egress, pooling, column policy, masking, budgets | Real-database integration tests incl. hostile SQL | Open |
| 3 Semantic analytics | Validated, approved per-source layers drive Composer | Golden questions pass per source | Open |
| 4 Agent runtime | Tenant agents in orchestrator, knowledge tenancy, quotas | Adversarial prompt suite passes | Open |
| 5 Tools and workflows | GET-only tool registry, OpenAPI import, weather reference, DAG, approvals, traces | SSRF/rebinding suite; recovery tests | Open |
| 6 NGO intelligence | MEAL, donor/finance, CSV/Excel, KoBoToolbox | Connector integration tests | Open |
| 7 Frontend | Remaining pages, i18n, accessibility | UI tests; WCAG review | Open |
| 8 Public and commercial | Site, docs, trust, status, billing | Billing reconciles with usage events | Open |
| 9 Hardening and pilot | External test, backup drill, load test, legal review, pilot | Definition of done | Open |

## Next actions, in order
1. Rotate the exposed API key and admin password; delete databases and logs from any shared archive.
2. Put the repository in Git with CI (tests, build, lint, dependency audit, secret scan).
3. Restore the missing original test suites from wherever they live.
4. Verify production legacy lockdown; migrate any deployed widget to a separate public-data boundary before enabling it.
5. Phase 1 remainder: control-plane repository interface and PostgreSQL migrations.
6. Phase 2: PostgreSQL adapter first, with a real server in CI.


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
