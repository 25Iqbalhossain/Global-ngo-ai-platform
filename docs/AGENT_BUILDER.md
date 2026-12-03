# Agent Builder

Tenant administrators create an Analytics, Knowledge, Web or Hybrid draft at `POST /api/v1/agents/custom`, binding only connection IDs owned by their tenant. They then publish it at `/publish`. Allowed membership roles are checked when agents are listed. Instructions are bounded input only: they never grant permissions, bypass SQL validation, or add sources.

The schema endpoint marks conventional PII column names (`nid`, `phone`, `email`) and deliberately returns no samples. A production semantic-layer approval workflow should persist reviewed YAML in `semantic_layers` before the connection is routable.

## Advanced draft configuration

The builder supports Analytics, Knowledge, Web Research, Database Assistant, API Integration, Hybrid and Custom draft types. A draft can bind up to twenty tenant-owned connections, nominate a default connection, and store table selections, logical relationships, SQL templates, REST/OpenAPI-tool definitions and declarative workflow steps. The initial runtime endpoint is intentionally limited to a published agent's explicitly authorized SQLite source: `POST /api/v1/agents/custom/{id}/query`. It applies the existing SQLGlot SELECT-only guard, read-only SQLite URI, timeout and row cap. It never issues cross-database joins.

API-tool and workflow definitions are configuration records in this increment; outbound tool execution and automatic question-to-connection routing are not enabled yet.

Tables must be selected per connection before an agent can read them. See SAAS_DECISIONS.md 13-14.
