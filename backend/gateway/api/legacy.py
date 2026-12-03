"""Backward-compatible routes of the two original projects, mounted in the unified app.

NGOAB (unchanged paths):   POST /api/v1/chat, POST /api/v1/chat/stream, /api/v1/auth/login|logout, WS /ws/chat
                           (+ /api/v1/upload, /documents  -> see v1_knowledge.py, now role-checked)
Composer (unchanged paths): GET /api/health|examples|semantic, POST /api/parse|report, POST /api/admin/reload
                           -> now require a signed-in analytics-capable user (LEGACY_COMPOSER_REQUIRES_AUTH).
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from composer.api import routes as composer_routes
from composer.config import get_settings as composer_get_settings
from gateway.security import require
from ngoab.api import routes as ngoab_routes
from ngoab.api.chatbot_controller import get_controller
from ngoab.auth.routes import router as auth_router
from ngoab.utils.logger import logger


def _only(router: APIRouter, keep: set[str] | None = None, drop: set[str] | None = None) -> APIRouter:
    out = APIRouter()
    for r in router.routes:
        path = getattr(r, "path", "")
        if (keep is not None and path not in keep) or (drop is not None and path in drop):
            continue
        out.routes.append(r)
    return out


def mount_legacy(app: FastAPI, *, composer_requires_auth: bool, public_chat_enabled: bool = True) -> None:
    services = lambda request: request.app.state.services      # noqa: E731

    async def controller_dep(request: Request):
        return await services(request).get_controller()

    async def engine_dep(request: Request):
        return await services(request).get_engine()

    async def composer_settings_dep(request: Request):
        s = services(request).composer_settings
        return s or composer_get_settings()

    app.dependency_overrides[get_controller] = controller_dep
    app.dependency_overrides[composer_routes.engine] = engine_dep
    app.dependency_overrides[composer_routes.settings] = composer_settings_dep

    # --- NGOAB: public chat widget API + auth (login/logout) ---
    if public_chat_enabled:
        app.include_router(_only(ngoab_routes.router, keep={"/chat", "/chat/stream"}), prefix="/api/v1", tags=["Legacy NGOAB"])
    app.include_router(auth_router, prefix="/api/v1")

    # --- Composer ---
    app.include_router(_only(composer_routes.router, keep={"/api/health"}), tags=["Legacy Composer"])
    deps = [Depends(require("analytics:report"))] if composer_requires_auth else []
    app.include_router(_only(composer_routes.router, drop={"/api/health"}), dependencies=deps, tags=["Legacy Composer"])

    @app.websocket("/ws/chat")
    async def ws_chat(websocket: WebSocket):
        """Original NGOAB widget socket, same protocol and still public: send {"message","session_id"}, receive {"type":"text","text","sources"}."""
        if not public_chat_enabled:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        session_id = websocket.query_params.get("session_id") or None

        async def safe_send(payload: dict) -> None:
            if websocket.client_state == WebSocketState.CONNECTED:
                await websocket.send_json(payload)

        try:
            controller = await websocket.app.state.services.get_controller()
            while True:
                data = await websocket.receive()
                if data.get("type") == "websocket.disconnect":
                    break
                if data.get("text"):
                    payload = json.loads(data["text"])
                    response = await controller.handle(str(payload.get("message", ""))[:2000],
                                                       session_id=payload.get("session_id") or session_id)
                    await safe_send({"type": "text", "text": response["answer"] if isinstance(response, dict) else str(response),
                                     "sources": response.get("sources", []) if isinstance(response, dict) else []})
        except WebSocketDisconnect:
            logger.info("[ws/chat] client disconnected")
        except Exception as exc:
            logger.opt(exception=True).error(f"[ws/chat] error: {exc}")
            await safe_send({"type": "error", "text": "Service error"})
        finally:
            if websocket.client_state == WebSocketState.CONNECTED:
                await websocket.close()
