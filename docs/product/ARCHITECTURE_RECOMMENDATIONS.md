# Architecture recommendations

## Shape
Modular monolith (FastAPI gateway) plus isolated workers for external database, HTTP and document-parsing
work. No further microservices.

```
React app --> FastAPI gateway
               |-- Control plane: identity, organization, authorization, connection manager,
               |                  billing/usage, audit            --> PostgreSQL (SQLite in dev)
               |-- Data plane:    analytics (Composer), semantic layer, knowledge (NGOAB),
               |                  agent runtime (orchestrator), workflow engine, integrations
               |-- Job queue --> workers: db-query | tool-http | ingest   (restricted egress)
```

## Service boundaries (Python packages, called in-process)
| Service | Owns | Rule | Today |
|---|---|---|---|
| Identity | accounts, sessions, MFA, SSO | answers only "who" | ngoab auth |
| Organization | tenants, units, workspaces, invites | | platform_db |
| Authorization | roles, grants | single `authorize(principal, action, resource)` | security.py + route checks |
| Connection manager | sources, secrets, pools | only component that decrypts | byodb.py (SQLite) |
| Semantic layer | definitions, approval | only approved versions leave | storage only |
| Analytics engine | NL to spec to SQL | deterministic; guard mandatory | composer |
| Knowledge | ingestion, retrieval | tenant/ACL filter injected by code | ngoab |
| Agent runtime | routing, agent loading | resolves agents per tenant per request | fixed registry |
| Workflow engine | DAG runs, approvals | typed nodes only | none |
| Integration | connectors, tools | all egress via one guarded client | none |
| Billing and usage | meters, quotas | check before execution | table only |
| Audit | append-only events | no secrets or row data | audit_log |

## Decisions
| ID | Decision | Why | Reversal |
|---|---|---|---|
| AD-01 | Keep modular monolith | Small codebase; boundaries not yet proven | Extract a package behind its interface |
| AD-02 | PostgreSQL for production control plane via repository interface and Alembic | Concurrency, constraints, row-level security as second layer | SQLite stays for development |
| AD-03 | Dynamic agents: `AgentLoader(tenant_id)` merges built-ins with published definitions into a per-request registry | Keeps current orchestrator and fixed agents | Feature flag |
| AD-04 | Effective permission = user AND agent AND resource, enforced at the tool boundary | Prompts can never grant access | none intended |
| AD-05 | Multi-source answers aggregate typed result sets in the application | No cross-database SQL | none intended |
| AD-06 | External tools: GET only, declared host, resolve once and connect to that address, no redirects by default, size/time caps | SSRF and rebinding | Per-method security approval |
| AD-07 | Workflow engine on PostgreSQL job tables first | Avoids new infrastructure | Replace with a workflow service if load requires |
| AD-08 | Default-tenant-only access to shared knowledge/reporting until partitioned | Fail closed | Lift per store once filtered and tested |
| AD-09 | Agent SQL authorization uses the database engine (SQLite authorizer; GRANT-restricted roles plus SQLGlot analysis for servers) | Engine sees aliases, CTEs and views that text checks miss | |

| AD-10 | Disable anonymous legacy chat in production; force legacy Composer auth | Shared private data must not be anonymously reachable | Development compatibility retained; public widget requires separate architecture |

## Threat model (initial; not a formal assessment)
| Threat | Control now | Needed |
|---|---|---|
| Cross-tenant access | Server-side membership; scoped queries | PostgreSQL RLS; knowledge partitioning; per-endpoint tests |
| Privilege escalation | Fixed provisioning; owner protection | Central authorize(); custom-role tests |
| Malicious SQL | SQLGlot SELECT-only; SQLite allow-list, deadline | Column policy; server adapters; worker isolation |
| SSRF / rebinding | Public-address checks | Address pinning, egress firewall |
| Prompt injection | LLM cannot generate custom-agent SQL; summary prompt | Tool-boundary authorization; evaluation set |
| PII disclosure | None | Masking before response and LLM; provider agreement |
| Malicious upload | Type-based extraction | Size limits, scanning, sandboxed parsing |
| Credential theft | Fernet keyring; production key check | KMS, rotation job; MFA; HttpOnly sessions |
| Abuse and cost | Login throttle | Rate limits, quotas, closing anonymous chat |
| Data loss | None | Backups, restore drills, export/delete |

## Reference frameworks
Use OWASP ASVS 5.0, OWASP API Security Top 10, NIST AI RMF and applicable GDPR duties (lawful basis,
minimisation, subject rights, processor agreements, transfers, breach notice) as checklists.
No compliance or certification is claimed; a control-by-control assessment has not been done.


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
