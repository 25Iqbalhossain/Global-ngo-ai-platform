# Admin Dashboard — NGOAB Knowledge Assistant

React + Vite admin panel for the NGOAB Knowledge Assistant. Provides login, document management (upload / delete), and a live chat interface backed by the FastAPI backend.

---

## Prerequisites

- **Node.js** 20+
- Backend running at `http://localhost:8000` (see root `README.md`)

---

## Setup

```powershell
cd frontend/admin-dashboard

# Copy environment template
Copy-Item .env.example .env

# Install dependencies
npm install
```

### Environment file (`.env`)

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend API base URL — must be an absolute URL for local dev |
| `VITE_HTTP_TIMEOUT_MS` | `1800000` | Request timeout in milliseconds (must be 10000–3600000) |
| `VITE_ENABLE_API_DEBUG` | `false` | Log every API request/response to the browser console |

---

## Running Locally

```powershell
npm run dev
```

Open the URL shown in the terminal — usually **http://localhost:5173**.

Log in with the `DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD` you set in `backend/.env`.

---

## Building for Production

```powershell
npm run build
```

Static files are output to `dist/`. Serve them with any static file server or reverse proxy (e.g. Nginx). Point the proxy at `VITE_API_BASE_URL` for API calls.

### Nginx example snippet

```nginx
server {
    listen 80;
    root /var/www/ngoab-dashboard/dist;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

---

## Tech Stack

| Library | Purpose |
|---|---|
| React 18 | UI framework |
| Vite | Build tool + dev server |
| TypeScript | Type safety |
| Tailwind CSS | Utility-first styling |
| React Router | Client-side routing |
| Axios | HTTP client |

---

## Available Scripts

| Script | Description |
|---|---|
| `npm run dev` | Start Vite dev server with HMR |
| `npm run build` | Production build (output → `dist/`) |
| `npm run preview` | Preview the production build locally |
| `npm run lint` | Run ESLint |
