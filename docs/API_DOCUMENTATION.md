# API (base `/api/v1`, interactive docs at `/docs` when enabled)

Auth: `POST /api/v1/auth/login {username,password}` → `{access_token}`; send `Authorization: Bearer <token>`.
Errors: `{"detail": "..."}` with 400 bad input, 401 no/expired token, 403 permission, 404, 409 conflict, 429 login throttle, 503 subsystem unavailable / agent disabled.

## Chat
| Method & path | Permission | Notes |
|---|---|---|
| `POST /ai/chat` | ai:chat | body `{message, conversation_id?, agent_id="auto", report_lang?, allow_llm_fallback?}` |
| `POST /ai/chat/stream` | ai:chat | NDJSON events: `start`, `routing`, `chunk`, `done` (full response), `error` |
| `GET /agents`, `GET /agents/{id}` | any | status, capabilities, example prompts, `enabled`, `permitted` |
| `PATCH /agents/{id}` `{enabled}` | agents:manage | NGO agent cannot be disabled |
| `POST /agents/{id}/chat[/stream]` | agent's permission | explicit selection; ids: `ngo`, `knowledge`, `analytics`, `web` |

`ChatResponse`: `conversation_id, message_id, status, agent_id, requested_agent, routing{strategy,intent,confidence,reasons,agents_invoked,chain,denied}, answer, language, sources[], analytics?, web?, warnings[], timings_ms`.

## Knowledge
`POST /knowledge/query` (knowledge:query) · `POST /upload` (knowledge:manage) · `GET /documents` · `DELETE /documents/{id}` (knowledge:manage).

## Analytics (analytics:report)
`POST /analytics/report {text,lang}` · `POST /analytics/parse {text,lang}` (no DB access) · `GET /analytics/examples?grouped=true` · `GET /analytics/semantic` · `POST /analytics/reload` (admin).

## Conversations (own only; admin `?all=true`)
`GET /conversations?q=` · `GET|PATCH|DELETE /conversations/{id}`.

## System
`GET /health/live` (no auth) · `GET /health` (per-subsystem, no secrets) · `GET /auth/me` · `GET|POST /users`, `PATCH|DELETE /users/{name}` (users:manage) · `GET /system/info` (system:read) · `GET /audit` (admin).

## Legacy-compatible (unchanged paths)
`POST /api/v1/chat`, `/chat/stream` (field `query`), `/auth/login|logout`, `WS /ws/chat`, and Composer's `/api/report|parse|examples|…` (now authenticated by default).
