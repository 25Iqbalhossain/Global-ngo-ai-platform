# Repository audit — 2026-12-03

## Baseline reproduced

- The supplied directory is not a Git worktree (`git status` fails), so there is no tracked baseline or commit history.
- Backend test collection fails because the active environment lacks `sqlglot`, although it is declared in `backend/requirements.txt`.
- The frontend dependency tree is present, but PowerShell blocks `npm.ps1`; `npm.cmd run build` is the valid build command.
- Runtime logs reproduce the Knowledge Agent failure: its controller starts with the OpenAI provider and fails with `AuthenticationError: No API key configured for provider 'openai'`.

## Verified findings

1. Built-in lifecycle is a small global `agent_settings` flag store, but missing rows default to enabled in `AgentOrchestrator._enabled`; NGO Agent has `can_disable = False` and the API rejects disabling it. This is implicit always-on behavior.
2. Runtime health is exposed as one combined status; administrative state, configuration readiness, dependency health, and execution state are not separate persisted dimensions.
3. Knowledge health performs dependency checks, but there is no complete provider/index/embedding diagnostic surface or persisted health history.
4. Apify has a provider adapter and mocked coverage, but no approved Actor registry, run lifecycle, dataset pagination/cancellation, or persisted usage/cost records.
5. `/analytics/*` builds the legacy Composer from `ANALYTICS_DATABASE_URL`; the primary Analytics Agent and chatbot are not unified over tenant customer connections.
6. Built-in configuration versioning, rollback, provider/model records, execution history, and resource-level configuration are absent.
7. The control plane uses inline SQLite schema initialization, not Alembic/PostgreSQL migrations.
8. Existing tests provide meaningful SQLite tenant/SQL safety coverage, but no live PostgreSQL/MySQL, OpenSearch, provider, browser E2E, load, or deployment verification.

## Prioritized remediation

### P0 — stabilization

- Make declared dependency and frontend build gates executable.
- Seed explicit persisted lifecycle state for all four built-in agents and enforce it on every dispatch path, including NGO Orchestrator.
- Add structured non-secret Knowledge diagnostics and distinguish disabled, unavailable, incomplete, and degraded states.
- Preserve existing tenant/SQL guard behavior while adding lifecycle regression tests.

### P1 — control plane

- Add migration-backed agent configuration, state transitions, versions, rollback, execution records, health snapshots, provider/model registry, and audit events.
- Record latency, status, tokens, estimated cost, and trace IDs for every execution.
- Add administration APIs and replace the static listing with configuration/monitoring views.

### P2 — data and providers

- Build a unified authorized analytics service over tenant connections.
- Add PostgreSQL/MySQL adapters, schema approval, semantic publication, masking, and AST SQL enforcement.
- Formalize provider adapters and Apify approved-Actor/run controls.

### P3 — product hardening

- Repair knowledge ingestion/reindex/recovery and tenant/document permissions.
- Add bounded orchestration, cancellation/budgets, observability, exports, localization, and Playwright workflows.

## Assessment

This is a development candidate with useful security regression coverage, not a production-ready platform. The first implementation slice is limited to P0 lifecycle correctness and regression coverage; broader changes should follow after the verified baseline is green.
