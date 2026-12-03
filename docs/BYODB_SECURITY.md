# BYODB security

Connection hosts are DNS-resolved and private, loopback, link-local and metadata addresses are rejected unless explicitly in `ALLOWED_PRIVATE_DB_HOSTS`. SQL must use Composer's sqlglot guard (one SELECT only, denied file/sleep functions) and must have a row cap/timeout. Use a database user with SELECT-only grants; the guard is defence in depth.

SQLite tests open the database URI in read-only mode and set `PRAGMA query_only`. MySQL/Postgres live tests require their driver and an isolated test instance; the current API does not make arbitrary network probes.

## SQLite sources (current behaviour)
Place files in `TENANT_SQLITE_DIR/<tenant_id>/` and give the file name as `database_name`. Execution is read-only, table allow-listed through SQLite's authorizer, deadline-bound and row-capped. There is no column permission or PII masking. MySQL/PostgreSQL are not executed.

## Upgrade notes
1. Set `SECRETS_KEY`. If secrets were saved under the old default, use `SECRETS_KEY=<new>,development-only-change-me`, then re-create those connections and drop the old key.
2. Move SQLite source files into the tenant folder and re-create their connections.
3. Edit each custom agent to select its tables.
4. Accounts that lose default-tenant `owner` can be given `admin` by an owner through `PATCH /members/{username}`.
