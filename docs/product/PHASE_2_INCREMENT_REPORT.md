# Phase 2 incremental delivery — SQLite authorization foundation

This archive extends the Phase 1 follow-up. It is a complete source snapshot, not a completed global SaaS product.

## Implemented changes
- SQLite authorizer enforces explicit per-connection, per-table column grants for base reads, including expressions and filters. Production fails closed for legacy table-only agents; development preserves the table-only API behavior when no policy is provided.
- Agent create/update validates that grants refer to assigned connections and selected tables. Agent Builder exposes column checkboxes and restores saved draft configuration rather than retaining the previous draft's permissions.
- Parameterized SQLite schema introspection; bounded query configuration; GitHub Actions backend regression and frontend build jobs.
- Seven new regression cases. Existing legacy route production boundary remains intact.

## Verification
- Python AST syntax validation passed (160 files).
- Six isolated SQLite authorization checks passed with SQLGlot replaced by a no-op in that isolated harness only. This does not verify SQL parsing, end-to-end authorization, or the production application.
- Full pytest collection blocked: sqlglot absent. Frontend build blocked: vite/client and node type definitions absent. CI is configured, not executed here.

## Operational decisions and remaining gaps
- Production legacy agents require explicit column review before accessing source data. COUNT(*) or other column-free table reads may be denied under explicit column policies; no implicit wildcard grant exists.
- Column authorization is not PII masking. Sensitive column labels are advisory; authorized data may still include PII. Do not use sensitive real data or enable LLM summaries for such data before governance controls are implemented.
- PostgreSQL/MySQL BYODB network execution, control-plane PostgreSQL migration, dynamic orchestrator, safe HTTP tool runtime, workflow DAG, document isolation, quota enforcement, billing, NGO modules, backup/restore and pilot validation remain incomplete or unimplemented. Do not launch globally on this snapshot.
- Run `pip install -r backend/requirements.txt`, then from backend `python -m pytest -q`; from frontend `npm ci && npm run build`. Use isolated test data only.
