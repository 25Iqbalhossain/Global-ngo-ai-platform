# NGOAB Chat Frontend

Full-page React + Vite + TypeScript chatbot frontend for the NGOAB Agent-Based Knowledge Assistant.

## Stack

- **React 19** + **TypeScript**
- **Vite 8** (dev server with proxy, fast HMR)
- **Tailwind CSS 3**
- **react-markdown** + **remark-gfm** (rich bot responses)

## Quick start

```bash
cd frontend
npm install
npm run dev       # → http://localhost:3000
```

The Vite dev server automatically proxies:
- `/api/*` → `http://localhost:8000` (FastAPI backend)
- `/ws/*`  → `ws://localhost:8000`  (STT WebSocket)

## Environment variables

Copy `.env.example` to `.env` and edit as needed:

```bash
cp .env.example .env
```

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | REST API base path or full URL |
| `VITE_WS_BASE_URL`  | _(same host)_ | WebSocket base URL (empty = derive from `window.location`) |

## Production build

```bash
npm run build     # outputs to dist/
npm run preview   # preview the built app locally
```

## Features

- Full-page chat UI with collapsible sidebar
- Streaming responses from `/api/v1/chat/stream` (falls back to `/api/v1/chat`)
- Markdown rendering for bot replies (tables, code blocks, lists)
- Voice recording via `MediaRecorder` → WebSocket STT (`/ws/stt`)
- Voice playback bubbles
- Session persistence via `localStorage`
- "New conversation" resets session ID
- Responsive — sidebar collapses on mobile
