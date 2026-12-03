import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from starlette.websockets import WebSocketState
import json

from ngoab.api.chatbot_controller import ChatbotController, get_controller
from ngoab.api.routes import router
from ngoab.auth.routes import router as auth_router
from ngoab.config.settings import settings
from ngoab.utils.logger import logger

controller = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global controller

    logger.info("Starting up NGOAB Knowledge Assistant API...")

    if not settings.DEFAULT_ADMIN_USERNAME or not settings.DEFAULT_ADMIN_PASSWORD:
        raise RuntimeError(
            "DEFAULT_ADMIN_USERNAME and DEFAULT_ADMIN_PASSWORD are required. "
            "Copy backend/.env.example to backend/.env and set these values."
        )

    # Test mode: skip constructing the real ChatbotController (which loads
    # an embedding model and connects to OpenSearch/Redis) so the test suite
    # can start the app and exercise routes via dependency_overrides without
    # any live infrastructure. Only active when TESTING=true is explicitly
    # set -- normal `uvicorn main:app` runs are completely unaffected.
    if os.getenv("TESTING", "").lower() == "true":
        logger.warning(
            "[Startup] TESTING=true -- skipping real ChatbotController "
            "construction. app.state.controller is None; routes must use "
            "dependency_overrides in tests."
        )
        app.state.controller = None
        yield
        logger.info("NGOAB Knowledge Assistant API (test mode) shut down.")
        return

    controller = await asyncio.to_thread(ChatbotController)
    await controller.setup_async()
    app.state.controller = controller

    logger.info(
        f"Loaded vectors: {controller.total_vectors} "
        f"(Index: {settings.opensearch_index_name} on {settings.opensearch_hosts})"
    )
    logger.info("API is ready.")

    try:
        yield
    finally:
        await controller.shutdown()
        logger.info("NGOAB Knowledge Assistant API shut down.")


app = FastAPI(
    title="NGOAB Knowledge Assistant",
    description=(
        "AI-powered chatbot that reads Bangla documents, "
        "builds a semantic knowledge base, and answers questions with "
        "multi-agent retrieval and LLM reasoning."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

_DEFAULT_CORS_ORIGINS = [
    "http://148.113.167.95:2011",
    "http://148.113.167.95:2012",
    "http://localhost:2011",
    "http://localhost:2012",
    "http://localhost:3000",
    "http://localhost:5173",
    "https://ngoab.orangebd.com/"
]
# Extra origins (your production site / widget host) without touching code:
#   CORS_ORIGINS=https://ngoab.gov.bd,https://e-service.ngoab.gov.bd
_extra_origins = [o.strip() for o in settings.cors_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_DEFAULT_CORS_ORIGINS + _extra_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")


@app.get("/", tags=["Root"])
def root():
    return {
        "message": "NGOAB Knowledge Assistant API",
        "docs": "/docs",
        "health": "/api/v1/health",
        "chat": "/api/v1/chat",
        "upload": "/api/v1/upload",
    }


@app.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket):
    """WebSocket endpoint for real-time text chat."""
    await websocket.accept()
    session_id = websocket.query_params.get("session_id") or None

    async def safe_send(payload: dict) -> None:
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.send_json(payload)

    try:
        while True:
            data = await websocket.receive()

            if data.get("type") == "websocket.disconnect":
                break

            if data.get("text"):
                payload = json.loads(data["text"])
                user_message = payload.get("message", "")
                msg_session = payload.get("session_id") or session_id

                response = await controller.handle(user_message, session_id=msg_session)
                await safe_send({
                    "type": "text",
                    "text": response["answer"] if isinstance(response, dict) else str(response),
                    "sources": response.get("sources", []) if isinstance(response, dict) else [],
                })

    except WebSocketDisconnect:
        logger.info("[ws/chat] client disconnected")
    except Exception as e:
        logger.opt(exception=True).error(f"[ws/chat] error: {e}")
        await safe_send({"type": "error", "text": str(e)})
    finally:
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.close()
