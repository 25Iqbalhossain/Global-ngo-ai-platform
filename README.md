# Global NGO Intelligence Platform

Global NGO Intelligence Platform is a FastAPI and React application for organization-scoped knowledge retrieval, analytics, web research, weather intelligence, and Mother Agent orchestration.

## Repository layout

- `backend/` — FastAPI API, agents, orchestration, integrations, and tests.
- `frontend/` — React, TypeScript, and Vite application.
- `docs/` — architecture, deployment, security, and product documentation.
- `docker-compose.yml` — local multi-service deployment.

## Prerequisites

- Python 3.12 or newer
- Node.js 20 or newer
- PostgreSQL for production deployments
- Redis and OpenSearch for the relevant agent features

## Local development

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env # Windows
# cp .env.example .env  # macOS/Linux
uvicorn main:app --reload --port 8000
```

Configure `backend/.env` with a strong local administrator password and the integrations you intend to use. Never commit populated environment files or credentials.

### Frontend

```bash
cd frontend
npm install
copy .env.example .env # Windows
# cp .env.example .env  # macOS/Linux
npm run dev
```

The frontend is available at `http://localhost:5173` and expects the API at `http://localhost:8000/api/v1` unless `VITE_API_BASE_URL` is changed.

## Docker

```bash
docker compose up -d --build
```

Review the deployment documentation before using Docker in a shared or production environment.

## Verification

```bash
cd frontend
npm run build
npm run lint

cd ../backend
pytest
```

Live provider integrations such as Apify, weather providers, OpenSearch, and customer databases require separately configured credentials and infrastructure. Mocked tests do not prove live-provider availability.

## Security notes

- Keep secrets in environment variables or an approved secret manager.
- Use read-only database credentials for analytics connections.
- Do not commit `.env` files, credentials, local databases, uploads, logs, or build artifacts.
- Backend authorization remains the source of truth for tenant and resource access.

## Documentation

Start with:

- [Architecture](docs/ARCHITECTURE.md)
- [Setup guide](docs/SETUP_GUIDE.md)
- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [API documentation](docs/API_DOCUMENTATION.md)
- [Frontend information architecture](docs/frontend/INFORMATION_ARCHITECTURE.md)
- [Frontend design system](docs/frontend/DESIGN_SYSTEM.md)

This repository is a development/release candidate unless the documented production acceptance tests and external integration checks have been completed.
