# Setup Guide (local development)

Requirements: Python 3.12+, Node 20+. Optional for the Knowledge agent: OpenSearch 2.x, Redis, OpenAI key.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # set DEFAULT_ADMIN_PASSWORD (+ OPENAI_API_KEY for knowledge)
python -m scripts.composer.seed_demo     # demo reporting DB (data/demo.sqlite)
uvicorn main:app --reload --port 8000

cd ../frontend
cp .env.example .env            # VITE_API_BASE_URL=http://localhost:8000/api/v1
npm install && npm run dev      # http://localhost:5173
```
Minimal run without OpenSearch/Redis/OpenAI: set `KNOWLEDGE_ENABLED=false`; analytics and the UI work, the Knowledge agent shows as disabled.

## Tests
```bash
cd backend && pytest                 # 131 integration tests (gateway), fakes for OpenSearch/Redis/OpenAI/web
pytest tests_legacy                  # ported Composer suite
```
Integration tests cover: auth/RBAC, explicit selection, auto routing, chains, permission isolation, streaming, conversations, health, SQL guard, SSRF guard, login throttle, legacy route compatibility, route-conflict check.

## Smoke checklist on a real host
1. `/api/v1/health` – every enabled subsystem `ok`.
2. Log in, open AI Assistance, ask "foreign experts by country" (analytics).
3. Upload a PDF in Knowledge Base, ask a question about it (knowledge, with citations).
4. With a search provider configured, ask about a recent topic (web, with links).
5. Disable an agent in Agent Management; confirm its card is greyed and calls return 503.
