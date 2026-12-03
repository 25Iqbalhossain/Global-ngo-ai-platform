# SaaS architecture

`gateway` remains the single API boundary. Authentication validates the existing bearer token, then resolves `memberships -> tenants` in PlatformDB. Tenant IDs are injected by code into platform queries, not accepted from the browser.

PlatformDB now owns tenants, memberships, connections, tenant agents, semantic-layer versions, usage metering and invitations alongside the pre-existing history/audit data. Existing records use tenant 1. Connection passwords are encrypted; document/vector/Redis tenancy must use the same tenant ID prefix/filter before a shared production index is enabled.

The existing Composer path remains deterministic. Tenant connection support is an onboarding boundary, rather than allowing an LLM to issue SQL.

## Audit and incremental delivery status

The repository already had an additive PlatformDB tenancy foundation, encrypted connection records, an SQLite BYODB demo flow, and tenant filters for conversations, connections, agents, semantic-layer versions and audit rows. The audit identified two gaps to address first: mutable tenant administration was still gated only by legacy global roles, and invitation records existed without an API or secure acceptance path. Phase 1 now enforces membership-role checks for tenant administration and implements invitation creation/acceptance. Phase 2 tests cross-tenant connection invisibility. The remaining phases (tenant document adapters, runnable non-SQLite BYODB execution, quotas/billing, operator console, metrics, and the broader SaaS UI) remain deliberately unclaimed until implemented and integration-tested.
