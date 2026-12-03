# Phase 0–9 incremental delivery status

This is not a launch-ready release. Earlier architecture and APIs remain in place. The new operational module is an additive SQLite development slice; it does not imply enterprise readiness.

| Phase | New or inherited implementation | Remaining gates |
|---|---|---|
| 0 | Repository audit, CI configuration, product docs | Full CI, secret rotation evidence |
| 1 | Authenticated organization creation; tenant-scoped operational records; transaction rollback for in-memory DB | PostgreSQL control plane, resource-level workspace access, MFA/SSO, full isolation tests |
| 2 | Existing SQLite table/column guard; atomic monthly query attempt quotas for custom SQLite agent executions | PostgreSQL/MySQL runtime, pooling, egress, PII, production workers and integration tests |
| 3 | Bounded semantic YAML structural validation | Source schema validation, approved semantic model wired into Composer |
| 4 | Existing published custom-agent saved template analytics with quota enforcement | Actual dynamic orchestrator routing, knowledge isolation, AI evaluations |
| 5 | Local deterministic DAG with constant/sum/threshold nodes, cycle rejection, stored execution traces | HTTP tool registry, OpenAPI, human approval, branching, recovery, external integration tests |
| 6 | Programme, workspace and donor record storage and MEAL actual/target calculation | Full domain model, financial calculations, tested NGO connectors |
| 7 | Authenticated intelligence page with list/create/run, limited Bengali heading | Production frontend build, full localization, accessibility and complete UX |
| 8 | Public preview page and query usage quotas | Separate public/trust/status surfaces, payments, cost accounting and commercial validation |
| 9 | SQLite backup utility; synthetic backup readback; added isolated tests | Full regressions, independent audit, load testing, legal review, live pilot, full-stack recovery |

## Verification
- Four isolated tests passed using `cd backend && PYTHONPATH=. pytest --noconftest -q tests/test_operations_increment.py`. This bypasses the existing global application fixture and does not verify HTTP routes.
- Full regression failed during import: missing sqlglot.
- Frontend build failed: missing vite/client and node type definitions.
- SQLite backup was created from a synthetic control plane and read back successfully. Not a production disaster recovery drill; other stores are not backed up.
- No live external integrations, deployment, customers, payments or independent audits were tested.

## Decisions and limits
- Quotas are illustrative development policy, not validated prices: free/community 100, growth 2,000, enterprise/private_cloud 10,000 query attempts per UTC month. Failed attempts after reservation are counted. Only custom SQLite source queries are covered.
- Workflow nodes are pure deterministic arithmetic/comparison; no shell, HTTP or arbitrary expression execution. Workspaces are records, not authorization boundaries. Programme/donor records are generic metadata, not complete domain applications. All tenant members can read these records; avoid beneficiary PII. Public page accurately labels this a development preview.
- No external network adapters are enabled without driver, privilege and network verification. No claims of compliance or certification.
