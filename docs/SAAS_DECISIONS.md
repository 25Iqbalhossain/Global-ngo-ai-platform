# SaaS decisions

1. The gateway platform database is the tenancy authority. A validated bearer token resolves a username, then a server-side membership resolves the active tenant; no tenant header is accepted.
2. Existing installations are retained in tenant `1` (`default`). Schema startup uses additive, idempotent `ALTER TABLE ... ADD COLUMN tenant_id DEFAULT 1`; it neither moves nor deletes records.
3. Every new tenant resource method requires `tenant_id` and returns 404 for an ID outside that tenant. Credentials are deliberately excluded from every response.
4. Connection secrets use a Fernet keyring (`SECRETS_KEY`). The first key encrypts and all comma-separated keys decrypt, so rotation is deploy-first and non-destructive.
5. BYODB starts with SQLite demo support. MySQL/Postgres configuration is stored securely but network probing is intentionally disabled until a deployment installs the matching driver and uses a read-only account.
6. Custom agents are data records and cannot modify gateway guardrails. Their source IDs are validated within the same tenant before creation.
7. Tenant membership administration is authorized from `memberships.role` on every request. Invitation tokens are random, SHA-256 hashed at rest, expiry-checked, single-use, and never written to audit data. The raw token is returned only by the create-invitation response so a delivery provider can send it.
8. Advanced-agent drafts retain their existing `connection_ids` compatibility field and add a versioned declarative `config` JSON payload for table selection, relationships, query templates, API-tool definitions and workflow steps. These records do not execute arbitrary code or alter platform guardrails.
9. Cross-database questions are not represented as a SQL join. The preview endpoint executes one guarded read-only query against one authorized source at a time; a future federation layer must aggregate typed result sets at application level.
10. Accounts are provisioned into the default tenant at most once, with `admin -> owner`, `analyst -> analyst`, `user -> member`. Removal is final. Wrongly persisted `owner` rows from earlier releases are downgraded at startup and on use.
11. The active organization is server-side state (`active_tenant`). `POST /tenants/switch` accepts a tenant id only as a selection among the caller's own memberships. It is per user, so it affects all of that user's sessions.
12. Until knowledge and reporting stores are partitioned, `knowledge:*` and `analytics:report` apply only in the default tenant.
13. SQLite sources must be files inside `TENANT_SQLITE_DIR/<tenant_id>/`. This intentionally breaks connections that pointed elsewhere.
14. Agent SQL may read only the tables in `selected_tables` for that connection (none selected means no table access). Views need the view and its base tables selected. Recursive CTEs are refused. Raw SQL preview requires owner, admin or analyst.
15. Production refuses to start without a `SECRETS_KEY` of at least 32 characters in first position.
