# Tenant isolation

- A request's tenant comes from its authenticated membership only.
- Conversation, message, connection and custom-agent lookups include `tenant_id`; foreign IDs are invisible (404).
- New connection credentials are encrypted at rest and omitted from JSON/audit details.
- Production knowledge stores must use `tenant_id` as a mandatory OpenSearch filter/index suffix, Redis prefix, and upload directory prefix. The legacy global knowledge endpoints are retained for backward compatibility and must not be enabled for untrusted multi-tenant document uploads until that adapter is migrated.
- Test cross-tenant resource access for every newly added endpoint before release.
- Users whose active organization is not the default tenant are refused knowledge and default reporting-database access.
- Exception: the legacy public chat routes are anonymous and still reach the default knowledge base.
