# Deployment Guide

```bash
cp backend/.env.example backend/.env     # edit: APP_ENV=production, strong DEFAULT_ADMIN_PASSWORD, OPENAI_API_KEY, ANALYTICS_DATABASE_URL
docker compose up -d --build
```
- UI: `http://<host>:8080` (nginx serves the SPA and proxies `/api` and `/ws` to the backend).
- Services: `backend` (healthcheck `/api/v1/health/live`), `frontend`, `redis`, `opensearch` (single node, security plugin disabled → keep it on the internal Docker network only; never publish 9200).
- Volumes: `platform_data` (auth DB, platform DB, uploads), `redis_data`, `os_data`.

## Production checklist
- `APP_ENV=production` (refuses placeholder admin passwords). Put TLS in front (reverse proxy / load balancer).
- Set `PLATFORM_CORS_ORIGINS` to your real origin; wildcard is never accepted.
- Point `ANALYTICS_DATABASE_URL` to a **read-only** DB user.
- Leave `WEB_SEARCH_PROVIDER=none` unless needed; restrict container egress when enabling it.
- Back up `platform_data` and OpenSearch snapshots. Monitor `/api/v1/health`.
- The first start with an empty auth DB creates the admin from `DEFAULT_ADMIN_*`; existing users keep their data.

## Not verified in the build environment
The compose file passed a YAML syntax check only; images were not built and OpenSearch/Redis/OpenAI were not reachable. Build and run the smoke checklist (SETUP_GUIDE.md) before go-live. The embedding model downloads on first start unless `EMBEDDING_ALLOW_DOWNLOAD=false` and a cache is mounted.
