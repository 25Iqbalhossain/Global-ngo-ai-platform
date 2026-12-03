# Database Architecture

Nothing was merged, migrated or deleted. Each store keeps its owner and schema.

| Store | Owner | Contents | Access |
|---|---|---|---|
| Auth SQLite (`data/auth/auth.db`) | ngoab (schema unchanged) | users, bcrypt hashes, tokens | gateway reads roles via new helper methods |
| Platform SQLite (`PLATFORM_DB_PATH`) | gateway (new) | conversations, messages (JSON payload of routing/sources/report), agent_settings, audit_log | gateway only |
| OpenSearch | ngoab | document chunks + vectors | Knowledge agent |
| Redis | ngoab | short-term chat memory | Knowledge agent |
| Reporting DB (`ANALYTICS_DATABASE_URL`) | customer | the NGO data being reported on | Composer, **read-only**, sqlglot guard + row cap + timeout |

Notes
- The role column in the auth DB is reused; existing users without a role are treated as least-privileged (`user`), never admin. Promote with the Users page or `PATCH /users/{name}`.
- The platform DB is created on first start; it is safe to delete only if you accept losing history and agent on/off settings.
- Use a DB account with SELECT-only grants for the reporting DB; the guard is defence in depth, not a replacement.
- Back up: auth.db, platform.db, OpenSearch snapshots; Redis is disposable.
