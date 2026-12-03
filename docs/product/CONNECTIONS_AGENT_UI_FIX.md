# Connections and Agent Studio repair

## Implemented
- Connections page create, test, schema, delete using existing authenticated tenant endpoints.
- Network adapter uses psycopg 3 and PyMySQL, read-only transaction, bounded timeouts and verified TLS. The control plane remains SQLite. For network access set BYODB_ALLOWED_IPS to explicitly approved literal IPs and BYODB_CA_FILE to a readable CA certificate path (mount it in Docker). Certificates must match the literal IP. Use a dedicated database account granted SELECT only. A successful test proves a read-only session, not account-level privilege inspection. PostgreSQL schema is restricted to public. Network query support is intentionally limited to explicit single-table SELECT column lists with optional LIMIT; no wildcard, arbitrary SQL, joins, filters or aggregates. SQLite keeps its existing guarded analytics path. No network database was available for integration verification. Configure outbound network firewall rules independently.
- Agent wizard loads all three database schemas; publish saves latest form before enabling. Only analytics/database templates with saved queries may publish; other runtime types remain unavailable. Workflow labels and REST tools are configuration only. No arbitrary HTTP execution added.
- Web agent and fallback disabled by default; direct web agent run respects setting. Existing provider implementations retained; no Apify integration exists or was added. For existing .env set WEB_AGENT_ENABLED=false, ORCHESTRATOR_WEB_FALLBACK=false and WEB_AGENT_LIVE_SCRAPING_ENABLED=false.
- NGO Intelligence responsive styled form, numeric MEAL indicator inputs, record cards; other modules retain advanced JSON editing. No complete localization redesign.

## Verification
Python gateway compileall passed. Five isolated destination rejection cases passed. Full pytest and frontend build attempted; missing dependencies blocked them. No browser end-to-end test or live database/TLS integration performed. This is a targeted development repair, not production release. Existing security, commercial and orchestration gaps remain. Additional database engines require separate adapters and integration tests.
